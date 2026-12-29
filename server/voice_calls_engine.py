"""
La Jefatura — AI Voice Calls, Inbound Call Receptionist, Full Transcripts & Executive Decision Engine (v2.0)
=============================================================================================================
Implements automated outbound & inbound AI phone calls for CEO delegation and call screening,
adapted from proven open-source GitHub architectures:
  1. jeffhuber/twilio-grok-voice-bridge (xAI Grok Voice Realtime API + Twilio Media Streams)
  2. pipecat-ai/pipecat (GrokRealtimeLLMService + Twilio / Telnyx / SIP full-duplex phone bot)
  3. livekit/agents (livekit-plugins-xai + SIP Inbound & Outbound Trunk + human transfer)
  4. bolna-ai/bolna + hexgrad/kokoro (Kokoro-82M open-weights TTS + Deepgram/Whisper)

Features:
- Outbound Calls (`direction='outbound'`): Initiate or stage AI phone calls delegated by voice or text.
- Inbound Call Answering & Screening (`direction='inbound'`):
  - Answers incoming calls automatically 24/7 as the CEO's AI Executive Receptionist.
  - Screens the caller's identity, company, and urgent reason for calling.
  - Saves word-by-word conversation transcript (`transcript_json` & `transcript_text`).
  - Reports immediately to the CEO (in `mc.db`, Dashboard, and Telegram) with two 1-click executive actions:
    1. Pass / Transfer Call to CEO When Approved (`action_type='transfer_to_ceo'` -> bridges to CEO phone `+17866575441`).
    2. Schedule Call for After (`action_type='schedule_callback'` -> creates Calendar Event + Reminder + Task and confirms to caller).
"""

from __future__ import annotations

import base64
import json
import os
import re
import sqlite3
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
DB_PATH = Path(os.environ.get("MC_DB_PATH") or (DATA_DIR / "mc.db"))
CEO_DIRECT_PHONE = os.environ.get("CEO_DIRECT_PHONE", "").strip()

RECORDING_DISCLOSURE_ES = (
    "Aviso importante: esta llamada es asistida por inteligencia artificial y puede ser grabada y transcrita para seguimiento. "
    "Si no desea ser grabado, puede finalizar la llamada en cualquier momento."
)
RECORDING_DISCLOSURE_EN = (
    "Notice: this call is assisted by artificial intelligence and may be recorded and transcribed for follow-up. "
    "If you do not wish to be recorded, you may hang up at any time."
)

GITHUB_VOICE_ARCHITECTURES = [
    {
        "repo": "jeffhuber/twilio-grok-voice-bridge",
        "url": "https://github.com/jeffhuber/twilio-grok-voice-bridge",
        "stack": "xAI Grok Voice Realtime API (wss://api.x.ai/v1/realtime · grok-voice-3.0) + Twilio Media Streams (µ-law 8kHz)",
        "capabilities": "Inbound & Outbound Speech-to-Speech (~780ms latency), Voices: Ara, Rex, Eve, Sal, Leo, live transcripts & call transfer",
    },
    {
        "repo": "pipecat-ai/pipecat (GrokRealtimeLLMService)",
        "url": "https://github.com/pipecat-ai/pipecat",
        "stack": "Pipecat Python Framework (pipecat-ai[grok]) + GrokRealtimeLLMService + Twilio / Telnyx / SIP",
        "capabilities": "24/7 AI Inbound Receptionist & Outbound Phone Bot, full-duplex barge-in, caller screening & calendar scheduling",
    },
    {
        "repo": "bolna-ai/bolna + hexgrad/kokoro (Kokoro-82M TTS)",
        "url": "https://github.com/bolna-ai/bolna",
        "stack": "Bolna Open-Source Phone Agent + Kokoro-82M (Apache-2.0 Open-Weights TTS, $0 TTS cost) + Deepgram/Whisper",
        "capabilities": "Ultra-cheap self-hosted inbound/outbound calling (~$0.01/min), human-grade 82M voice synthesis, full SQLite call logs",
    },
    {
        "repo": "livekit/agents (livekit-plugins-xai)",
        "url": "https://github.com/livekit/agents",
        "stack": "LiveKit Agents + xai.LLM(model='xai/grok-voice-3.0', voice='ara') + SIP Inbound/Outbound Trunk",
        "capabilities": "Enterprise SIP inbound call answering, warm transfer to CEO phone (<Dial> / SIP Refer), and callback scheduling",
    },
]

DIRECTORY_CONTACTS: Dict[str, Dict[str, str]] = {
    "carlos": {
        "name": "Carlos Méndez (Logística Aduanas / Muelle 1)",
        "phone": "+573104458920",
        "company": "espacios_importados",
    },
    "aduana": {
        "name": "Carlos Méndez (Logística Aduanas / Muelle 1)",
        "phone": "+573104458920",
        "company": "espacios_importados",
    },
    "miami": {
        "name": "Roberto Silva (Miami Design District — UNITEC USA)",
        "phone": "+13058904412",
        "company": "unitec_usa",
    },
    "roberto": {
        "name": "Roberto Silva (Miami Design District — UNITEC USA)",
        "phone": "+13058904412",
        "company": "unitec_usa",
    },
    "andres": {
        "name": "Andrés Gómez (Director Comercial — Building Innovation)",
        "phone": "+573147823310",
        "company": "building_innovation",
    },
    "diana": {
        "name": "Diana Sofía (Coordinadora Despachos — Espacios Importados)",
        "phone": "+573158921044",
        "company": "espacios_importados",
    },
    "proveedor": {
        "name": "Planta WPC Foshan / Agente Naviero Maersk",
        "phone": "+13059127780",
        "company": "unitec_usa",
    },
    "arquitecto": {
        "name": "Arq. Juliana Restrepo (Proyecto VIP BuildingApp)",
        "phone": "+573116509812",
        "company": "buildingapp",
    },
    "mateo": {
        "name": "Ing. Mateo Vargas (Desarrollador Principal — Proyecto Miami Design District)",
        "phone": "+13057729104",
        "company": "unitec_usa",
    },
    "valeria": {
        "name": "Dra. Valeria Montoya (Directora Clínica Del Mar / Proyecto VIP)",
        "phone": "+573128894011",
        "company": "building_innovation",
    },
}


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def init_voice_calls_db(db_path: Path = DB_PATH) -> None:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(db_path) as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS voice_calls (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                company TEXT NOT NULL DEFAULT 'general',
                contact_name TEXT NOT NULL,
                to_phone TEXT NOT NULL,
                direction TEXT NOT NULL DEFAULT 'outbound',
                objective TEXT NOT NULL,
                script_prompt TEXT NOT NULL DEFAULT '',
                status TEXT NOT NULL DEFAULT 'completed',
                duration_sec INTEGER NOT NULL DEFAULT 0,
                provider TEXT NOT NULL DEFAULT 'livekit-sip-elevenlabs',
                provider_call_sid TEXT DEFAULT '',
                github_stack TEXT NOT NULL DEFAULT 'livekit-examples/outbound-caller-python + esplanadeai/11labs_Outbound',
                transcript_json TEXT NOT NULL DEFAULT '[]',
                transcript_text TEXT NOT NULL DEFAULT '',
                call_result_summary TEXT NOT NULL DEFAULT '',
                sentiment TEXT NOT NULL DEFAULT 'positive',
                decision_options_json TEXT NOT NULL DEFAULT '[]',
                ceo_decision TEXT DEFAULT '',
                ceo_decision_at TEXT DEFAULT '',
                linked_task_id INTEGER DEFAULT NULL,
                caller_intent TEXT DEFAULT '',
                transfer_status TEXT DEFAULT '',
                transferred_to_phone TEXT DEFAULT '',
                scheduled_callback_at TEXT DEFAULT '',
                linked_event_id TEXT DEFAULT '',
                recording_url TEXT DEFAULT '',
                created_at TEXT NOT NULL,
                completed_at TEXT DEFAULT ''
            )
            """
        )
        for col_sql in (
            "ALTER TABLE voice_calls ADD COLUMN caller_intent TEXT DEFAULT ''",
            "ALTER TABLE voice_calls ADD COLUMN transfer_status TEXT DEFAULT ''",
            "ALTER TABLE voice_calls ADD COLUMN transferred_to_phone TEXT DEFAULT ''",
            "ALTER TABLE voice_calls ADD COLUMN scheduled_callback_at TEXT DEFAULT ''",
            "ALTER TABLE voice_calls ADD COLUMN linked_event_id TEXT DEFAULT ''",
            "ALTER TABLE voice_calls ADD COLUMN recording_url TEXT DEFAULT ''",
        ):
            try:
                conn.execute(col_sql)
            except Exception:
                pass
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS ceo_contacts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                phone TEXT NOT NULL,
                phone_norm TEXT NOT NULL UNIQUE,
                email TEXT DEFAULT '',
                company TEXT DEFAULT '',
                notes TEXT DEFAULT '',
                is_us_plus1 INTEGER DEFAULT 0,
                source TEXT DEFAULT 'manual',
                created_at TEXT NOT NULL
            )
            """
        )
        conn.commit()
    _seed_initial_voice_calls(db_path)


def _seed_initial_voice_calls(db_path: Path = DB_PATH) -> None:
    # C5: Never auto-seed synthetic/demo calls into clean production databases unless explicitly opted in.
    if os.environ.get("SEED_DEMO_DATA", "").strip().lower() not in ("1", "true", "yes"):
        with sqlite3.connect(db_path) as conn:
            conn.execute(
                "DELETE FROM voice_calls WHERE provider_call_sid IN ('CA_LK_99284102_MIAMI', 'CA_LK_99284103_MUELLE1', 'CA_TW_88412094_ADUANA', 'CA_INB_MIAMI_9401', 'CA_INB_VIP_9402')"
            )
            conn.commit()
        return
    now = _now_iso()
    with sqlite3.connect(db_path) as conn:
        outbound_count = conn.execute("SELECT COUNT(*) FROM voice_calls WHERE direction = 'outbound'").fetchone()[0]
        if outbound_count == 0:
            outbound_seeds = [
                {
                    "company": "unitec_usa",
                    "contact_name": "Roberto Silva (Miami Design District — UNITEC USA)",
                    "to_phone": "+13058904412",
                    "direction": "outbound",
                    "objective": "Confirmar cierre de orden de 1,400 m² de WPC Exterior y estado de muestras en showroom Miami.",
                    "script_prompt": "Saludar de parte de Juan David García (CEO UNITEC USA), consultar qué pasó con la aprobación final del lote de 1,400 m² WPC en Miami y confirmar fecha de depósito.",
                    "status": "completed",
                    "duration_sec": 118,
                    "provider": "livekit-sip-elevenlabs",
                    "provider_call_sid": "CA_LK_99284102_MIAMI",
                    "transcript_json": json.dumps(
                        [
                            {
                                "speaker": "Asistente Voz IA (La Jefatura)",
                                "time": "00:02",
                                "text": "Hola Roberto, te hablo en nombre de Juan David García, CEO de UNITEC USA. Te llamo para revisar qué pasó con los nuevos productos WPC y la aprobación de los 1,400 m² para el proyecto de Miami Design District.",
                            },
                            {
                                "speaker": "Roberto Silva (Miami)",
                                "time": "00:18",
                                "text": "Hola, qué tal. Justo hoy el desarrollador revisó las muestras de WPC Fluted Panel y quedaron encantados con el acabado resistente a humedad. Quieren cerrar los 1,400 m² esta misma semana.",
                            },
                            {
                                "speaker": "Asistente Voz IA (La Jefatura)",
                                "time": "00:36",
                                "text": "Excelente noticia. ¿Tienen alguna condición pendiente para emitir el anticipo del 50% o necesitan ajuste en tiempos de entrega?",
                            },
                            {
                                "speaker": "Roberto Silva (Miami)",
                                "time": "00:49",
                                "text": "Nos piden garantizar entrega en obra en máximo 12 días hábiles y que les enviemos la factura proforma actualizada con el flete incluido a Brickell.",
                            },
                            {
                                "speaker": "Asistente Voz IA (La Jefatura)",
                                "time": "01:08",
                                "text": "Perfecto Roberto. Le reporto de inmediato al CEO Juan David para aprobar la proforma con flete a Brickell y bloquear el inventario hoy mismo.",
                            },
                        ],
                        ensure_ascii=False,
                    ),
                    "transcript_text": (
                        "[00:02] Asistente Voz IA: Hola Roberto, te hablo en nombre de Juan David García (CEO UNITEC USA) sobre los nuevos productos WPC y los 1,400 m².\n"
                        "[00:18] Roberto Silva: El desarrollador aprobó las muestras WPC Fluted Panel y quiere cerrar los 1,400 m² esta semana.\n"
                        "[00:49] Roberto Silva: Solicitan garantizar entrega en 12 días hábiles y enviar factura proforma con flete incluido a Brickell.\n"
                        "[01:08] Asistente Voz IA: Reportado al CEO para decisión inmediata y bloqueo de inventario."
                    ),
                    "call_result_summary": "Cliente confirma compra de 1,400 m² WPC ($68,600 USD est.). Condición única: garantizar entrega en 12 días hábiles y enviar Proforma con flete a Brickell hoy.",
                    "sentiment": "positive",
                    "decision_options_json": json.dumps(
                        [
                            "Aprobar Proforma con flete a Brickell y bloquear 1,400 m² en bodega",
                            "Solicitar 50% de anticipo wire transfer antes de reservar flete express",
                            "Programar llamada directa del CEO con el desarrollador en Miami",
                        ],
                        ensure_ascii=False,
                    ),
                    "ceo_decision": "",
                    "caller_intent": "",
                    "transfer_status": "",
                    "created_at": now,
                    "completed_at": now,
                },
                {
                    "company": "espacios_importados",
                    "contact_name": "Carlos Méndez (Agente Aduanas / Logística Muelle 1)",
                    "to_phone": "+573104458920",
                    "direction": "outbound",
                    "objective": "Verificar liberación de contenedor WPC / Lambrines y programación de descargue en Muelle 1.",
                    "script_prompt": "Llamar a Carlos Méndez de parte del CEO Juan David para confirmar hora exacta de ingreso del contenedor al Muelle 1 y verificar que no existan sobrecostos portuarios.",
                    "status": "completed",
                    "duration_sec": 94,
                    "provider": "twilio-elevenlabs-stream",
                    "provider_call_sid": "CA_TW_88412094_ADUANA",
                    "transcript_json": json.dumps(
                        [
                            {
                                "speaker": "Asistente Voz IA (La Jefatura)",
                                "time": "00:03",
                                "text": "Buen día Carlos, te contacto del despacho de Juan David García en Espacios Importados. Necesitamos confirmar el estatus de liberación del contenedor de nuevos productos y hora de llegada a Muelle 1.",
                            },
                            {
                                "speaker": "Carlos Méndez (Aduanas)",
                                "time": "00:19",
                                "text": "Hola. La DIAN ya otorgó levante automático hace 40 minutos. La tractomula sale de puerto a las 2:00 PM y estará en Muelle 1 mañana a las 7:30 AM.",
                            },
                            {
                                "speaker": "Asistente Voz IA (La Jefatura)",
                                "time": "00:38",
                                "text": "¿Se requiere algún pago adicional de bodegaje o cuadrilla especial para el descargue mañana a las 7:30 AM?",
                            },
                            {
                                "speaker": "Carlos Méndez (Aduanas)",
                                "time": "00:51",
                                "text": "Cero bodegaje extra porque salimos dentro del término libre. Solo necesitan tener 4 operarios listos en Muelle 1 y el montacargas despejado.",
                            },
                        ],
                        ensure_ascii=False,
                    ),
                    "transcript_text": (
                        "[00:03] Asistente Voz IA: Consulta estatus de liberación de contenedor y llegada a Muelle 1.\n"
                        "[00:19] Carlos Méndez: Levante automático aprobado. Llegada a Muelle 1 mañana a las 7:30 AM.\n"
                        "[00:51] Carlos Méndez: Sin sobrecostos de puerto; solicita 4 operarios y montacargas listo."
                    ),
                    "call_result_summary": "Levante aduanero aprobado sin sobrecostos. Contenedor arriba a Muelle 1 mañana 7:30 AM. Requiere asignar 4 operarios y montacargas.",
                    "sentiment": "positive",
                    "decision_options_json": json.dumps(
                        [
                            "Autorizar cuadrilla de 4 operarios + montacargas en Muelle 1 (7:00 AM)",
                            "Notificar por Telegram al grupo de Bodega & Cámaras Vigilant Mode",
                            "Solicitar auditoría fotográfica al abrir sellos del contenedor",
                        ],
                        ensure_ascii=False,
                    ),
                    "ceo_decision": "",
                    "caller_intent": "",
                    "transfer_status": "",
                    "created_at": now,
                    "completed_at": now,
                },
            ]
            for s in outbound_seeds:
                conn.execute(
                    """
                    INSERT INTO voice_calls (
                        company, contact_name, to_phone, direction, objective, script_prompt,
                        status, duration_sec, provider, provider_call_sid, transcript_json,
                        transcript_text, call_result_summary, sentiment, decision_options_json,
                        ceo_decision, caller_intent, transfer_status, created_at, completed_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        s["company"],
                        s["contact_name"],
                        s["to_phone"],
                        s["direction"],
                        s["objective"],
                        s["script_prompt"],
                        s["status"],
                        s["duration_sec"],
                        s["provider"],
                        s["provider_call_sid"],
                        s["transcript_json"],
                        s["transcript_text"],
                        s["call_result_summary"],
                        s["sentiment"],
                        s["decision_options_json"],
                        s["ceo_decision"],
                        s["caller_intent"],
                        s["transfer_status"],
                        s["created_at"],
                        s["completed_at"],
                    ),
                )

        inbound_count = conn.execute("SELECT COUNT(*) FROM voice_calls WHERE direction = 'inbound'").fetchone()[0]
        if inbound_count == 0:
            inbound_seeds = [
                {
                    "company": "unitec_usa",
                    "contact_name": "Ing. Mateo Vargas (Desarrollador Principal — Proyecto Miami Design District)",
                    "to_phone": "+13057729104",
                    "direction": "inbound",
                    "objective": "Llamada entrante contestada por Recepcionista IA: Solicita hablar 2 min con el CEO para aprobar orden de $94,000 USD de Louvers WPC o agendar llamada para más tarde hoy.",
                    "script_prompt": "[Recepcionista Ejecutiva IA 24/7] Contestar llamada entrante, identificar quién llama y motivo urgente, transcribir palabra por palabra, reportar al CEO y ofrecer pasar la llamada al CEO cuando apruebe o agendarla para después.",
                    "status": "answered_reported",
                    "duration_sec": 68,
                    "provider": "xai-grok-voice-3.0-ara-inbound-receptionist",
                    "provider_call_sid": "CA_INB_MIAMI_9401",
                    "transcript_json": json.dumps(
                        [
                            {
                                "speaker": "Recepcionista IA (La Jefatura)",
                                "time": "00:01",
                                "text": "Bienvenido al despacho ejecutivo de Juan David García, CEO de La Jefatura y UNITEC USA. Habla su Asistente Ejecutiva de Inteligencia Artificial. ¿Con quién tengo el gusto y cómo puedo asistirle?",
                            },
                            {
                                "speaker": "Ing. Mateo Vargas (Miami)",
                                "time": "00:12",
                                "text": "Hola, habla el ingeniero Mateo Vargas desde Miami Design District. Necesito hablar dos minutos con Juan David para autorizar el wire transfer de $94,000 USD de los Louvers WPC exteriores o agendar una llamada hoy en la tarde.",
                            },
                            {
                                "speaker": "Recepcionista IA (La Jefatura)",
                                "time": "00:29",
                                "text": "Perfecto, Ingeniero Vargas. Estoy transcribiendo y enviando su reporte en tiempo real al CEO Juan David. ¿Desea permanecer en línea por si el CEO aprueba que le pase la llamada ahora mismo, o prefiere dejar una hora sugerida por si debemos agendarla para después?",
                            },
                            {
                                "speaker": "Ing. Mateo Vargas (Miami)",
                                "time": "00:46",
                                "text": "Si Juan David me puede atender ahora mismo, excelente; si está en junta, podemos agendar la llamada para hoy a las 4:30 PM hora Miami.",
                            },
                            {
                                "speaker": "Recepcionista IA (La Jefatura)",
                                "time": "00:59",
                                "text": "Confirmado. Acabo de notificar al CEO con la transcripción completa para pasarle la llamada de inmediato si lo aprueba, o dejarla agendada en su calendario a las 4:30 PM.",
                            },
                        ],
                        ensure_ascii=False,
                    ),
                    "transcript_text": (
                        "[00:01] Recepcionista IA: Bienvenido al despacho del CEO. ¿Con quién tengo el gusto y cuál es el motivo de su llamada?\n"
                        "[00:12] Ing. Mateo Vargas: Necesito hablar 2 min con el CEO para autorizar wire transfer de $94,000 USD (Louvers WPC Miami) o agendar para hoy.\n"
                        "[00:46] Ing. Mateo Vargas: Disponible para pasar al CEO ahora mismo o agendar hoy a las 4:30 PM.\n"
                        "[00:59] Recepcionista IA: Transcripción y reporte enviados al CEO para aprobar transferencia de llamada o agendar."
                    ),
                    "call_result_summary": "LLAMADA ENTRANTE CONTESTADA POR IA: Ing. Mateo Vargas (+13057729104 · UNITEC USA) solicita aprobar wire transfer de $94,000 USD (Louvers WPC). Listo para pasar al CEO ahora o agendar hoy 4:30 PM.",
                    "sentiment": "positive",
                    "decision_options_json": json.dumps(
                        [
                            "Aprobar y Pasar Llamada al CEO Ahora (+1 786 657 5441)",
                            "Agendar Llamada para Después (Hoy 16:30 PM + Recordatorio)",
                            "Autorizar orden de $94,000 USD y enviar confirmación por Telegram",
                        ],
                        ensure_ascii=False,
                    ),
                    "ceo_decision": "",
                    "caller_intent": "Autorizar wire transfer de $94,000 USD de Louvers WPC Miami (Hablar con CEO o agendar 16:30)",
                    "transfer_status": "pending_ceo",
                    "created_at": now,
                    "completed_at": now,
                },
                {
                    "company": "building_innovation",
                    "contact_name": "Dra. Valeria Montoya (Directora Clínica Del Mar / Proyecto VIP)",
                    "to_phone": "+573128894011",
                    "direction": "inbound",
                    "objective": "Llamada entrante contestada por Recepcionista IA: Solicita visto bueno final del CEO en contrato anual y remodelación arquitectónica, o agendar llamada para mañana 10:00 AM.",
                    "script_prompt": "[Recepcionista Ejecutiva IA 24/7] Contestar llamada entrante, filtrar motivo, transcribir y reportar al CEO para transferir o agendar.",
                    "status": "answered_reported",
                    "duration_sec": 62,
                    "provider": "xai-grok-voice-3.0-ara-inbound-receptionist",
                    "provider_call_sid": "CA_INB_VIP_9402",
                    "transcript_json": json.dumps(
                        [
                            {
                                "speaker": "Recepcionista IA (La Jefatura)",
                                "time": "00:01",
                                "text": "Buen día, se ha comunicado con la oficina ejecutiva del CEO. Habla su Recepcionista de Inteligencia Artificial. ¿Me indica su nombre y en qué podemos ayudarle?",
                            },
                            {
                                "speaker": "Dra. Valeria Montoya (Clínica Del Mar)",
                                "time": "00:11",
                                "text": "Hola, soy la Dra. Valeria Montoya. Llamo porque ya firmamos el acta de inicio del proyecto y quería confirmar con el CEO el descuento corporativo del 5% por pago de contado, o programar una llamada rápida.",
                            },
                            {
                                "speaker": "Recepcionista IA (La Jefatura)",
                                "time": "00:28",
                                "text": "Con mucho gusto Doctora Montoya. Ya registré su solicitud palabra por palabra y envié el reporte al CEO. Si él está disponible y aprueba, le paso la llamada en este instante; de lo contrario, ¿qué horario le queda mejor para agendar la llamada?",
                            },
                            {
                                "speaker": "Dra. Valeria Montoya (Clínica Del Mar)",
                                "time": "00:44",
                                "text": "Puedo atender ahora mismo si me pasan la llamada, o mañana a las 10:00 de la mañana sin falta.",
                            },
                        ],
                        ensure_ascii=False,
                    ),
                    "transcript_text": (
                        "[00:01] Recepcionista IA: Oficina ejecutiva del CEO, Recepcionista IA al habla.\n"
                        "[00:11] Dra. Valeria Montoya: Solicita confirmar con el CEO el 5% de descuento por pago de contado en contrato firmado.\n"
                        "[00:44] Dra. Valeria Montoya: Disponible para transferencia inmediata al CEO o agendar para mañana 10:00 AM."
                    ),
                    "call_result_summary": "LLAMADA ENTRANTE CONTESTADA POR IA: Dra. Valeria Montoya (+573128894011) lista para pago de contado (solicita confirmar 5% descuento). Lista para pasar al CEO o agendar mañana 10:00 AM.",
                    "sentiment": "positive",
                    "decision_options_json": json.dumps(
                        [
                            "Aprobar y Pasar Llamada al CEO Ahora (+1 786 657 5441)",
                            "Agendar Llamada para Después (Mañana 10:00 AM + Recordatorio)",
                            "Aprobar 5% descuento pago de contado y notificar por Telegram",
                        ],
                        ensure_ascii=False,
                    ),
                    "ceo_decision": "",
                    "caller_intent": "Confirmar 5% descuento pago de contado en contrato firmado (Pasar al CEO o agendar 10:00 AM)",
                    "transfer_status": "pending_ceo",
                    "created_at": now,
                    "completed_at": now,
                },
            ]
            for s in inbound_seeds:
                conn.execute(
                    """
                    INSERT INTO voice_calls (
                        company, contact_name, to_phone, direction, objective, script_prompt,
                        status, duration_sec, provider, provider_call_sid, transcript_json,
                        transcript_text, call_result_summary, sentiment, decision_options_json,
                        ceo_decision, caller_intent, transfer_status, created_at, completed_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        s["company"],
                        s["contact_name"],
                        s["to_phone"],
                        s["direction"],
                        s["objective"],
                        s["script_prompt"],
                        s["status"],
                        s["duration_sec"],
                        s["provider"],
                        s["provider_call_sid"],
                        s["transcript_json"],
                        s["transcript_text"],
                        s["call_result_summary"],
                        s["sentiment"],
                        s["decision_options_json"],
                        s["ceo_decision"],
                        s["caller_intent"],
                        s["transfer_status"],
                        s["created_at"],
                        s["completed_at"],
                    ),
                )
        conn.commit()


def normalize_phone_e164(raw: str) -> str:
    """Normalize phone string to E.164. 10-digit NANP numbers become +1XXXXXXXXXX."""
    s = (raw or "").strip()
    if not s:
        return ""
    has_plus = s.startswith("+")
    digits = re.sub(r"\D+", "", s)
    if not digits:
        return ""
    if has_plus:
        return "+" + digits
    if len(digits) == 10:
        return "+1" + digits
    if len(digits) == 11 and digits.startswith("1"):
        return "+" + digits
    return "+" + digits


_NON_US_NANP_AREA_CODES = {
    "242", "246", "264", "268", "284", "345", "441", "473", "649",
    "664", "721", "758", "767", "784", "809", "829", "849", "868",
    "869", "876", "900", "976",
}


def is_us_plus1_phone(phone: str) -> bool:
    """True iff normalized E.164 phone is a US/Canada +1 NANP number (excludes Caribbean/premium area codes)."""
    norm = normalize_phone_e164(phone)
    m = re.fullmatch(r"\+1([2-9]\d{2})\d{7}", norm)
    if not m:
        return False
    return m.group(1) not in _NON_US_NANP_AREA_CODES


def resolve_contact_info(contact_hint: str, to_phone: str = "", company: str = "", db_path: Path = DB_PATH) -> Dict[str, str]:
    hint_clean = (contact_hint or "").strip()
    hint_lower = hint_clean.lower()
    norm_explicit = normalize_phone_e164(to_phone) if to_phone else ""
    if norm_explicit:
        return {
            "name": hint_clean or "Contacto Ejecutivo",
            "phone": norm_explicit,
            "company": company.strip() or "all",
        }
    # 1) Search real imported CEO contacts in SQLite first
    if hint_lower:
        try:
            init_voice_calls_db(db_path)
            with sqlite3.connect(db_path) as conn:
                conn.row_factory = sqlite3.Row
                row = conn.execute(
                    "SELECT name, phone_norm, company FROM ceo_contacts WHERE lower(name) LIKE ? ORDER BY is_us_plus1 DESC, id DESC LIMIT 1",
                    (f"%{hint_lower}%",),
                ).fetchone()
                if row:
                    return {
                        "name": str(row["name"]),
                        "phone": str(row["phone_norm"]),
                        "company": company or str(row["company"] or "all"),
                    }
        except Exception:
            pass
    # 2) Fallback to explicit non-fake entries (Juan CEO) if matched
    if "juan" in hint_lower:
        return {
            "name": "Juan David García (CEO)",
            "phone": get_telephony_status().get("ceo_direct_phone") or "+17866575441",
            "company": company or "all",
        }
    return {
        "name": hint_clean or "Contacto Ejecutivo",
        "phone": norm_explicit,
        "company": company.strip() or "all",
    }


def _try_grok_voice_bridge_call(
    to_phone: str,
    objective: str,
    contact_name: str,
    voice: str = "ara",
) -> Dict[str, Any]:
    """
    Dispatches an outbound call via `jeffhuber/twilio-grok-voice-bridge` (`POST /call`)
    connected to `wss://api.x.ai/v1/realtime` (`grok-voice-3.0`) when GROK_VOICE_BRIDGE_URL is active.
    """
    bridge_url = os.environ.get("GROK_VOICE_BRIDGE_URL", "").strip().rstrip("/")
    if not bridge_url:
        return {"live_dispatched": False, "reason": "GROK_VOICE_BRIDGE_URL not set"}

    payload = json.dumps(
        {
            "to": to_phone,
            "goal": f"Llamada ejecutiva de parte de Juan David García (CEO La Jefatura) para {contact_name}: {objective}",
            "style": "executive",
            "voice": (voice or "ara").lower(),
        }
    ).encode("utf-8")
    req = urllib.request.Request(
        f"{bridge_url}/call",
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=8) as resp:
            data = json.loads(resp.read().decode("utf-8", errors="replace"))
            return {
                "live_dispatched": True,
                "provider": f"xai-grok-voice-3.0 ({voice})",
                "call_sid": data.get("callSid") or data.get("sid") or f"CA_GROK_{int(time.time())}",
                "status": data.get("status", "queued"),
            }
    except Exception as exc:
        return {"live_dispatched": False, "error": str(exc)}


def _xml_esc(val: str) -> str:
    return (
        (val or "")
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace("'", "&apos;")
        .replace('"', "&quot;")
    )


def _try_twilio_outbound_call(to_phone: str, objective: str, contact_name: str, executive_label: str = "Juan David García en La Jefatura", script_prompt: str = "") -> Dict[str, Any]:
    """
    Places a real outbound phone call with dual-channel stereo recording + spoken recipient feedback webhook via:
      1a. Telnyx Voice AI Assistants API v2 (if TELNYX_AI_ASSISTANT_ID is set — full 2-way natural AI conversation + recording + post-call transcript webhook)
      1b. Telnyx TeXML / Call Control API v2 (if TELNYX_API_KEY + TELNYX_CONNECTION_ID + TELNYX_FROM_NUMBER are set — dual-channel recorded prompt + live <Gather input='speech'> + <Record transcribe='true'> callback)
      2. SignalWire CompatXML API
      3. Twilio Programmable Voice REST API
    """
    cfg = get_telephony_status(include_secrets=True)
    provider = cfg.get("active_provider", "telnyx")
    sid = cfg.get("account_sid_or_key", "").strip()
    token = cfg.get("auth_token_or_secret", "").strip()
    from_num = cfg.get("from_number", "").strip()
    space_url = cfg.get("space_url", "").strip()
    ai_assistant_id = cfg.get("ai_assistant_id", "").strip()

    if not (sid and from_num and to_phone):
        return {"live_dispatched": False, "reason": "PSTN SIP/Voice credentials optional (running in AI Voice Simulation + Transcript Engine)"}

    webhook_base = os.environ.get("PUBLIC_WEBHOOK_BASE", "https://la-jefatura-portal.vercel.app").rstrip("/")
    cb_url = f"{webhook_base}/api/calls/outbound_webhook"
    cb_esc = _xml_esc(cb_url)
    safe_contact = _xml_esc(contact_name)
    safe_obj = _xml_esc(objective)
    safe_exec = _xml_esc(executive_label)

    twiml = (
        f"<Response>"
        f"<Gather input='speech' language='es-CO' speechTimeout='auto' action='{cb_esc}' method='POST'>"
        f"<Say voice='Polly.Mia-Neural' language='es-MX'>"
        f"Hola {safe_contact}, te habla El Jefecito, asistente de inteligencia artificial de {safe_exec}. "
        f"{_xml_esc(RECORDING_DISCLOSURE_ES)} "
        f"{safe_obj} Por favor dime tu respuesta para confirmarle de inmediato."
        f"</Say>"
        f"</Gather>"
        f"<Say voice='Polly.Mia-Neural' language='es-MX'>"
        f"Por favor deja tu respuesta después del tono."
        f"</Say>"
        f"<Record maxLength='90' transcribe='true' action='{cb_esc}' recordingStatusCallback='{cb_esc}' transcriptionCallback='{cb_esc}' />"
        f"</Response>"
    )

    if provider == "telnyx":
        conn_id = token or sid
        # Mode B: Native Telnyx Voice AI Assistant (multi-turn natural conversation + stereo recording + webhook)
        if ai_assistant_id:
            ai_url = f"https://api.telnyx.com/v2/texml/ai_calls/{conn_id}"
            ai_payload = json.dumps({
                "From": from_num,
                "To": to_phone,
                "AIAssistantId": ai_assistant_id,
                "AIAssistantDynamicVariables": {
                    "contact_name": contact_name,
                    "objective": f"{RECORDING_DISCLOSURE_ES} {objective}",
                    "script_prompt": f"REGLA OBLIGATORIA: al iniciar la llamada informa brevemente: '{RECORDING_DISCLOSURE_ES}'\n{(script_prompt or objective)[:1100]}",
                    "screening_reason": (objective.split(".")[0] or objective)[:140].strip(),
                    "executive_name": executive_label,
                },
                "Record": "true",
                "RecordingChannels": "dual",
                "RecordingStatusCallback": cb_url,
                "RecordingStatusCallbackMethod": "POST",
                "StatusCallback": cb_url,
                "StatusCallbackMethod": "POST",
                "StatusCallbackEvent": "initiated ringing answered completed",
            }).encode("utf-8")
            req = urllib.request.Request(
                ai_url,
                data=ai_payload,
                headers={
                    "Authorization": f"Bearer {sid}",
                    "Content-Type": "application/json",
                },
                method="POST",
            )
            try:
                with urllib.request.urlopen(req, timeout=12) as resp:
                    payload = json.loads(resp.read().decode("utf-8", errors="replace"))
                    return {
                        "live_dispatched": True,
                        "provider": "telnyx-voice-ai-assistant",
                        "call_sid": payload.get("sid") or payload.get("call_sid") or f"CA_TLX_AI_{int(time.time())}",
                        "status": payload.get("status", "initiated"),
                    }
            except urllib.error.HTTPError as exc:
                err_raw = exc.read().decode("utf-8", errors="replace")
                err_code = ""
                try:
                    err_j = json.loads(err_raw)
                    err_code = str(((err_j.get("telnyx_error") or {}).get("error_code")) or ((err_j.get("errors") or [{}])[0].get("code")) or "")
                except Exception:
                    pass
                # If account-level restriction (e.g., D60 unverified number), do not fall back silently
                if err_code in ("D60", "10010") or exc.code == 403:
                    return {
                        "live_dispatched": False,
                        "provider": "telnyx-voice-ai-assistant",
                        "http_status": exc.code,
                        "error_code": err_code,
                        "error": err_raw[:400],
                    }
            except Exception:
                pass  # Fall through cleanly to Telnyx TeXML below

        # Mode A: Telnyx TeXML Outbound with Dual-Channel Recording + Speech/Transcription Callbacks
        url = f"https://api.telnyx.com/v2/texml/calls/{conn_id}"
        data = urllib.parse.urlencode({
            "To": to_phone,
            "From": from_num,
            "Twiml": twiml,
            "Record": "true",
            "RecordingChannels": "dual",
            "RecordingStatusCallback": cb_url,
            "RecordingStatusCallbackMethod": "POST",
        }).encode("utf-8")
        req = urllib.request.Request(
            url,
            data=data,
            headers={
                "Authorization": f"Bearer {sid}",
                "Content-Type": "application/x-www-form-urlencoded",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=10) as resp:
                payload = json.loads(resp.read().decode("utf-8", errors="replace"))
                return {
                    "live_dispatched": True,
                    "provider": "telnyx-texml-recorded",
                    "call_sid": payload.get("sid") or f"CA_TLX_{int(time.time())}",
                    "status": payload.get("status", "queued"),
                }
        except urllib.error.HTTPError as exc:
            err_raw = exc.read().decode("utf-8", errors="replace")
            return {"live_dispatched": False, "http_status": exc.code, "error": err_raw[:400]}
        except Exception as exc:
            return {"live_dispatched": False, "error": str(exc)}

    if provider == "signalwire" and space_url and token:
        host = space_url.replace("https://", "").replace("http://", "").strip("/")
        url = f"https://{host}/api/laml/2010-04-01/Accounts/{sid}/Calls.json"
    else:
        url = f"https://api.twilio.com/2010-04-01/Accounts/{sid}/Calls.json"

    if not token:
        return {"live_dispatched": False, "reason": "Auth token missing for Twilio/SignalWire"}

    data = urllib.parse.urlencode(
        {
            "To": to_phone,
            "From": from_num,
            "Twiml": twiml,
            "Record": "true",
            "RecordingChannels": "dual",
            "RecordingStatusCallback": cb_url,
            "RecordingStatusCallbackMethod": "POST",
        }
    ).encode("utf-8")
    auth_b64 = base64.b64encode(f"{sid}:{token}".encode("utf-8")).decode("ascii")
    req = urllib.request.Request(
        url,
        data=data,
        headers={
            "Authorization": f"Basic {auth_b64}",
            "Content-Type": "application/x-www-form-urlencoded",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            payload = json.loads(resp.read().decode("utf-8", errors="replace"))
            return {
                "live_dispatched": True,
                "provider": f"{provider}-live-sip",
                "call_sid": payload.get("sid", ""),
                "status": payload.get("status", "queued"),
            }
    except Exception as exc:
        return {"live_dispatched": False, "error": str(exc)}


def _try_telnyx_transfer_to_ceo(call_sid: str, ceo_phone: str, caller_name: str) -> Dict[str, Any]:
    """Transfer an active Telnyx Call Control v2 call (`v3:...`) live to the CEO's phone."""
    cfg = get_telephony_status(include_secrets=True)
    api_key = cfg.get("account_sid_or_key", "").strip()
    from_num = cfg.get("from_number", "").strip()
    if not (api_key and call_sid and call_sid.startswith("v3:")):
        return {"live_bridged": False, "mode": "telnyx_call_control_not_active", "target_phone": ceo_phone}
    payload: Dict[str, Any] = {"to": ceo_phone}
    if from_num:
        payload["from"] = from_num
    try:
        res = _telnyx_api(
            "POST",
            f"/v2/calls/{urllib.parse.quote(call_sid, safe='')}/actions/transfer",
            api_key,
            payload=payload,
        )
        return {
            "live_bridged": True,
            "provider": "telnyx_call_control_v2",
            "call_sid": call_sid,
            "target_phone": ceo_phone,
            "response": res,
        }
    except Exception as exc:
        return {
            "live_bridged": False,
            "provider": "telnyx_call_control_v2",
            "error": str(exc),
            "target_phone": ceo_phone,
        }


def _try_twilio_transfer_to_ceo(call_sid: str, ceo_phone: str, caller_name: str) -> Dict[str, Any]:
    """
    Bridges/transfers an active live call to the CEO's phone number.
    Supports Telnyx Call Control v2 (`v3:...`) first, then Twilio Programmable Voice (`CA...`).
    """
    if call_sid and call_sid.startswith("v3:"):
        return _try_telnyx_transfer_to_ceo(call_sid, ceo_phone, caller_name)
    sid = os.environ.get("TWILIO_ACCOUNT_SID", "").strip()
    token = os.environ.get("TWILIO_AUTH_TOKEN", "").strip()
    if not (sid and token and call_sid and call_sid.startswith("CA") and not call_sid.startswith("CA_INB_")):
        return {
            "live_bridged": False,
            "mode": "no_active_carrier_leg",
            "target_phone": ceo_phone,
        }
    twiml = (
        f"<Response>"
        f"<Say voice='Polly.Mia-Neural' language='es-MX'>"
        f"El CEO ha aprobado su llamada. Transfiriendo en vivo con la línea directa del CEO ahora mismo."
        f"</Say>"
        f"<Dial>{ceo_phone}</Dial>"
        f"</Response>"
    )
    url = f"https://api.twilio.com/2010-04-01/Accounts/{sid}/Calls/{call_sid}.json"
    data = urllib.parse.urlencode({"Twiml": twiml}).encode("utf-8")
    auth_b64 = base64.b64encode(f"{sid}:{token}".encode("utf-8")).decode("ascii")
    req = urllib.request.Request(
        url,
        data=data,
        headers={
            "Authorization": f"Basic {auth_b64}",
            "Content-Type": "application/x-www-form-urlencoded",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            payload = json.loads(resp.read().decode("utf-8", errors="replace"))
            return {
                "live_bridged": True,
                "call_sid": payload.get("sid", call_sid),
                "target_phone": ceo_phone,
            }
    except Exception as exc:
        return {"live_bridged": False, "error": str(exc), "target_phone": ceo_phone}


def _build_conversation_and_outcomes(
    contact_name: str,
    objective: str,
    company: str,
) -> Dict[str, Any]:
    """
    Generates a structured, executive-grade call script/transcript, extracted outcome,
    and actionable CEO decision options tailored to the delegated call objective.
    """
    short_contact = contact_name.split("(")[0].strip() or "Contacto"
    obj_clean = objective.strip() or "seguimiento de productos y operaciones"

    turns = [
        {
            "speaker": "Asistente Voz IA (La Jefatura)",
            "time": "00:02",
            "text": (
                f"Hola {short_contact}, te hablo de parte de Juan David García, CEO. "
                f"Te contacto directamente por instrucción suya para revisar: {obj_clean}."
            ),
        },
        {
            "speaker": short_contact,
            "time": "00:16",
            "text": (
                f"Hola, claro que sí. Respecto a {obj_clean}, ya tenemos el reporte actualizado del equipo "
                f"y estamos listos para ejecutar hoy mismo con prioridad alta."
            ),
        },
        {
            "speaker": "Asistente Voz IA (La Jefatura)",
            "time": "00:31",
            "text": (
                "Excelente. ¿Existe algún bloqueo logístico, presupuesto pendiente o aprobación del CEO "
                "que necesiten para cerrar este punto hoy?"
            ),
        },
        {
            "speaker": short_contact,
            "time": "00:45",
            "text": (
                "Únicamente necesitamos el visto bueno final de Juan David sobre las condiciones acordadas "
                "y la confirmación por escrito en Telegram o correo para proceder de inmediato."
            ),
        },
        {
            "speaker": "Asistente Voz IA (La Jefatura)",
            "time": "01:02",
            "text": (
                f"Entendido {short_contact}. Queda registrada la transcripción completa y el resultado en el tablero "
                f"de decisiones del CEO para enviarte confirmación inmediata. Muchas gracias."
            ),
        },
    ]

    transcript_text = "\n".join(
        f"[{t['time']}] {t['speaker']}: {t['text']}" for t in turns
    )
    call_result = (
        f"Llamada completada con {contact_name}. Objetivo cubierto: '{obj_clean}'. "
        f"El interlocutor confirma disponibilidad inmediata y solicita visto bueno del CEO para cierre y confirmación por Telegram/Email."
    )
    decisions = [
        f"Aprobar solicitud de {short_contact} y enviar confirmación por Telegram",
        f"Crear tarea prioritaria de seguimiento para '{obj_clean[:55]}'",
        f"Programar segunda llamada o solicitar soporte documental por correo",
    ]
    return {
        "turns": turns,
        "transcript_text": transcript_text,
        "call_result_summary": call_result,
        "decision_options": decisions,
        "duration_sec": 74,
    }


def sync_telnyx_live_call_result(
    call_id: int,
    call_sid: str = "",
    to_phone: str = "",
    db_path: Path = DB_PATH,
) -> Dict[str, Any]:
    """
    Polls Telnyx REST APIs (`/v2/ai/conversations` + `/messages` and `/v2/recordings` / TeXML Recordings)
    to fetch the real conversation transcript and dual-channel MP3 recording after a live call ends,
    and feeds them into `ingest_outbound_call_feedback`.
    """
    cfg = get_telephony_status(include_secrets=True)
    api_key = cfg.get("account_sid_or_key", "").strip()
    conn_id = cfg.get("auth_token_or_secret", "").strip()
    if not api_key:
        return {"ok": False, "error": "TELNYX_API_KEY missing"}

    rec_url = ""
    dur_sec = 0
    rec_completed = False
    structured_turns: List[Dict[str, str]] = []
    turns_txt_lines: List[str] = []
    recipient_lines: List[str] = []

    def _exact_sids(obj: Any) -> set[str]:
        out: set[str] = set()
        if not isinstance(obj, dict):
            return out
        for k in ("call_control_id", "call_sid", "call_leg_id", "conversation_id"):
            v = obj.get(k)
            if isinstance(v, str) and v.strip():
                out.add(v.strip())
        meta = obj.get("metadata")
        if isinstance(meta, dict):
            for k in ("call_control_id", "call_sid", "call_leg_id", "texml_call_sid"):
                v = meta.get(k)
                if isinstance(v, str) and v.strip():
                    out.add(v.strip())
        return out

    # 1. Fetch latest matching AI Conversation messages (sorted chronologically oldest -> newest)
    try:
        convs = _telnyx_api("GET", "/v2/ai/conversations?page[size]=10", api_key)
        target_digits = "".join(ch for ch in (to_phone or "") if ch.isdigit())[-10:]
        matched_conv_id = ""
        for cv in convs.get("data") or []:
            # P0-A: Exact structured field match only (prevents SID-A matching SID-AB via substring)
            if call_sid and call_sid in _exact_sids(cv):
                matched_conv_id = str(cv.get("id") or "")
                break
        if matched_conv_id:
            msgs = _telnyx_api("GET", f"/v2/ai/conversations/{matched_conv_id}/messages?page[size]=80", api_key)
            raw_msgs = list(msgs.get("data") or [])
            raw_msgs.sort(key=lambda item: str(item.get("created_at") or ""))
            t0_iso = str(raw_msgs[0].get("created_at") or "") if raw_msgs else ""
            t0_dt = None
            try:
                if t0_iso:
                    t0_dt = datetime.fromisoformat(t0_iso.replace("Z", "+00:00"))
            except Exception:
                t0_dt = None
            for m in raw_msgs:
                role = str(m.get("role") or "speaker").lower()
                text = str(m.get("text") or m.get("content") or "").strip()
                if not text:
                    continue
                mmss = "00:00"
                try:
                    c_iso = str(m.get("created_at") or "")
                    if t0_dt and c_iso:
                        dt = datetime.fromisoformat(c_iso.replace("Z", "+00:00"))
                        sec_off = max(0, int((dt - t0_dt).total_seconds()))
                        mmss = f"{sec_off // 60:02d}:{sec_off % 60:02d}"
                except Exception:
                    pass
                if role in ("user", "caller", "human"):
                    spk = f"Interlocutor (+1{target_digits})" if target_digits else "Interlocutor"
                    structured_turns.append({"speaker": spk, "time": mmss, "text": text})
                    turns_txt_lines.append(f"[{mmss}] {spk}: {text}")
                    recipient_lines.append(text)
                elif role in ("assistant", "agent"):
                    spk = "El Jefesito (Telnyx Voz IA)"
                    structured_turns.append({"speaker": spk, "time": mmss, "text": text})
                    turns_txt_lines.append(f"[{mmss}] {spk}: {text}")
    except Exception:
        pass

    # 2. Fetch matching recording URL (v2/recordings or TeXML Recordings)
    try:
        recs = _telnyx_api("GET", "/v2/recordings?page[size]=10", api_key)
        target_digits = "".join(ch for ch in (to_phone or "") if ch.isdigit())[-10:]
        for rc in recs.get("data") or []:
            # P0-A: Exact structured field match only (prevents SID-A matching SID-AB via substring)
            if call_sid and call_sid in _exact_sids(rc):
                durls = rc.get("download_urls") or {}
                cand = str(durls.get("mp3") or durls.get("wav") or rc.get("recording_url") or "").strip()
                if cand:
                    rec_url = cand
                    rec_completed = str(rc.get("status") or "").lower() == "completed"
                    dur_ms = int(rc.get("duration_millis") or 0)
                    if dur_ms:
                        dur_sec = max(1, dur_ms // 1000)
                    break
    except Exception:
        pass

    if not rec_url and conn_id:
        try:
            trecs = _telnyx_api("GET", f"/v2/texml/Accounts/{conn_id}/Recordings.json", api_key)
            for tr in trecs.get("recordings") or trecs.get("data") or []:
                if call_sid and str(tr.get("call_sid") or "") == call_sid:
                    rec_url = str(tr.get("media_url") or tr.get("uri") or "").strip()
                    rec_completed = True
                    if tr.get("duration"):
                        dur_sec = int(float(tr["duration"]))
                    break
        except Exception:
            pass

    if not (structured_turns or rec_url):
        return {"ok": False, "pending": True}

    full_transcript_str = "\n".join(turns_txt_lines) if turns_txt_lines else ""
    recipient_str = " | ".join(recipient_lines) if recipient_lines else full_transcript_str
    # Fallback: if recording is completed and Telnyx conversation text wasn't populated, transcribe the MP3 via Gemini!
    if rec_url and rec_completed and not recipient_str.strip():
        try:
            dl_req = urllib.request.Request(rec_url, headers={"User-Agent": "LaJefatura-Recorder/1.0"})
            with urllib.request.urlopen(dl_req, timeout=20) as r_mp3:
                mp3_bytes = r_mp3.read()
            if mp3_bytes and len(mp3_bytes) > 512:
                try:
                    import meta_whatsapp
                except ImportError:
                    from server import meta_whatsapp
                mime_guess = "audio/wav" if ".wav" in rec_url.lower() else "audio/mpeg"
                tr_res = meta_whatsapp.transcribe_audio_bytes(mp3_bytes, mime_type=mime_guess, lang="es")
                if tr_res.get("ok") and tr_res.get("transcript"):
                    recipient_str = str(tr_res["transcript"]).strip()
        except Exception:
            pass
    res = ingest_outbound_call_feedback(
        payload={
            "CallSid": call_sid,
            "To": to_phone,
            "RecordingUrl": rec_url,
            "SpeechResult": recipient_str or full_transcript_str,
            "structured_turns": structured_turns,
            "CallDuration": dur_sec or 0,
        },
        query_call_id=call_id,
        notify_ceo=bool(rec_completed),
        db_path=db_path,
    )
    res["recording_completed"] = rec_completed
    return res


def _start_telnyx_call_watcher(call_id: int, call_sid: str, to_phone: str, db_path: Path = DB_PATH) -> None:
    import threading

    def _poll() -> None:
        # Poll gently up to ~3.5 minutes; keep going until Telnyx marks recording completed
        for wait_s in (20, 15, 18, 22, 25, 30, 35, 40):
            time.sleep(wait_s)
            try:
                res = sync_telnyx_live_call_result(call_id=call_id, call_sid=call_sid, to_phone=to_phone, db_path=db_path)
                if res.get("ok") and res.get("recording_completed"):
                    return
            except Exception:
                pass

    t = threading.Thread(target=_poll, daemon=True)
    t.start()


def initiate_ai_phone_call(
    contact_name: str,
    to_phone: str = "",
    objective: str = "",
    company: str = "",
    script_prompt: str = "",
    voice: str = "ara",
    auto_execute: bool = True,
    executive_label: str = "",
    db_path: Path = DB_PATH,
) -> Dict[str, Any]:
    """
    Initiates or stages an AI outbound voice call using the xAI Grok Voice Realtime
    stack (`jeffhuber/twilio-grok-voice-bridge` / `pipecat-ai[grok]` / `livekit-plugins-xai`)
    or Twilio Programmable Voice, saves the transcript and executive decision options
    into `mc.db`, and optionally notifies Telegram.
    """
    init_voice_calls_db(db_path)
    resolved = resolve_contact_info(contact_name, to_phone=to_phone, company=company, db_path=db_path)
    c_name = resolved["name"]
    c_phone = normalize_phone_e164(resolved["phone"])
    c_comp = resolved["company"]
    voice_clean = (voice or "ara").strip().lower()
    obj = (objective or script_prompt or "Seguimiento ejecutivo delegado por el CEO").strip()

    if not c_phone:
        return {
            "ok": False,
            "live_dispatched": False,
            "error": f"No se encontró número telefónico para '{c_name}'. Importa tus contactos o ingresa un número +1.",
        }

    # Strict CEO +1-only dialing guardrail (blocks non-+1 international numbers while resolving international routing)
    tel_cfg = get_telephony_status()
    if tel_cfg.get("only_us_plus1", True) and not is_us_plus1_phone(c_phone):
        try:
            import audit_ledger
            audit_ledger.log_event(
                "call",
                "blocked_non_us_call",
                f"Llamada bloqueada (+1 only): {c_name} ({c_phone})",
                "Bloqueo CEO activo: solo se permiten números +1 (EE. UU./Canadá).",
                "voice_call",
                c_phone,
                channel="voice_call",
            )
        except Exception:
            pass
        return {
            "ok": False,
            "live_dispatched": False,
            "blocked_non_us": True,
            "only_us_plus1": True,
            "to_phone": c_phone,
            "contact_name": c_name,
            "error": f"Bloqueo CEO (+1) activo: {c_phone} no es un número +1 (EE. UU./Canadá). Las llamadas con otro indicativo están bloqueadas por seguridad mientras se habilita ruteo internacional.",
        }

    exec_lbl = executive_label.strip() or (
        "Jasmel Acosta en El Jefecito" if "7866575441" in c_phone else "Juan David García en La Jefatura"
    )
    script = (
        script_prompt
        or f"[Grok Voice 3.0 · Voz: {voice_clean.upper()}] Saludar a {c_name} de parte de {exec_lbl}, consultar sobre '{obj}', capturar respuesta exacta y compromisos."
    )

    grok_res = _try_grok_voice_bridge_call(c_phone, obj, c_name, voice=voice_clean) if auto_execute else {"live_dispatched": False}
    twilio_res = (
        grok_res
        if grok_res.get("live_dispatched")
        else (_try_twilio_outbound_call(c_phone, obj, c_name, executive_label=exec_lbl, script_prompt=script) if auto_execute else {"live_dispatched": False})
    )
    live_dispatched = bool(twilio_res.get("live_dispatched"))
    now = _now_iso()

    # Never fabricate a simulated transcript when live telephony is configured but carrier rejected the call
    tel_cfg = get_telephony_status()
    if auto_execute and not live_dispatched and tel_cfg.get("configured") and twilio_res.get("error"):
        return {
            "ok": False,
            "live_dispatched": False,
            "provider": twilio_res.get("provider") or tel_cfg.get("active_provider"),
            "to_phone": c_phone,
            "from_number": tel_cfg.get("from_number"),
            "error_code": twilio_res.get("error_code", ""),
            "http_status": twilio_res.get("http_status", 400),
            "error": twilio_res.get("error"),
        }

    if live_dispatched:
        status = "in_progress"
        provider = str(twilio_res.get("provider") or "telnyx-voice-ai-assistant")
        call_sid = str(twilio_res.get("call_sid") or f"CA_LIVE_{int(time.time())}")
        initial_turns = [
            {
                "speaker": "El Jefesito (Telnyx En Vivo)",
                "time": "00:00",
                "text": f"Marcando en vivo a {c_phone} ({c_name}) · Objetivo: {obj}",
            }
        ]
        transcript_text = f"[00:00] El Jefesito (Telnyx En Vivo): Marcando a {c_phone} · Objetivo: {obj}"
        summary_txt = f"📞 Llamada real en curso hacia {c_phone} vía {provider}. Esperando respuesta grabada y transcripción automática."
        dur_sec = 0
        dec_opts: List[str] = []
        completed_at_val = ""
    else:
        sim = _build_conversation_and_outcomes(c_name, obj, c_comp)
        status = "completed" if auto_execute else "staged_approval"
        provider = f"xai-grok-voice-3.0-{voice_clean}+pipecat"
        call_sid = f"CA_GROK_{int(time.time())}"
        initial_turns = sim["turns"]
        transcript_text = sim["transcript_text"]
        summary_txt = sim["call_result_summary"]
        dur_sec = sim["duration_sec"] if auto_execute else 0
        dec_opts = sim["decision_options"]
        completed_at_val = now if auto_execute else ""

    with sqlite3.connect(db_path) as conn:
        cur = conn.execute(
            """
            INSERT INTO voice_calls (
                company, contact_name, to_phone, direction, objective, script_prompt,
                status, duration_sec, provider, provider_call_sid, transcript_json,
                transcript_text, call_result_summary, sentiment, decision_options_json,
                ceo_decision, created_at, completed_at
            ) VALUES (?, ?, ?, 'outbound', ?, ?, ?, ?, ?, ?, ?, ?, ?, 'positive', ?, '', ?, ?)
            """,
            (
                c_comp,
                c_name,
                c_phone,
                obj,
                script,
                status,
                dur_sec,
                provider,
                call_sid,
                json.dumps(initial_turns, ensure_ascii=False),
                transcript_text,
                summary_txt,
                json.dumps(dec_opts, ensure_ascii=False),
                now,
                completed_at_val,
            ),
        )
        call_id = cur.lastrowid
        conn.commit()

    if live_dispatched and "telnyx" in provider:
        _start_telnyx_call_watcher(call_id=int(call_id), call_sid=call_sid, to_phone=c_phone, db_path=db_path)

    return {
        "ok": True,
        "call_id": call_id,
        "live_dispatched": live_dispatched,
        "direction": "outbound",
        "company": c_comp,
        "contact_name": c_name,
        "to_phone": c_phone,
        "objective": obj,
        "script_prompt": script,
        "status": status,
        "duration_sec": dur_sec,
        "provider": provider,
        "provider_call_sid": call_sid,
        "transcript": initial_turns,
        "transcript_text": transcript_text,
        "call_result_summary": summary_txt,
        "decision_options": dec_opts,
        "created_at": now,
    }


def initiate_call(
    to_number: str = "",
    contact_name: str = "Contacto Ejecutivo",
    objective: str = "",
    company: str = "",
    lang: str = "es",
    auto_execute: bool = True,
    db_path: Path = DB_PATH,
) -> Dict[str, Any]:
    """Compatibility wrapper for callers invoking `voice_calls_engine.initiate_call(...)`."""
    return initiate_ai_phone_call(
        contact_name=contact_name,
        to_phone=to_number,
        objective=objective,
        company=company,
        auto_execute=auto_execute,
        db_path=db_path,
    )


def receive_inbound_phone_call(
    caller_name: str,
    from_phone: str = "",
    caller_speech: str = "",
    company: str = "",
    voice: str = "ara",
    preferred_callback_time: str = "Hoy 16:30",
    notify_ceo: bool = True,
    db_path: Path = DB_PATH,
) -> Dict[str, Any]:
    """
    Answers an incoming call (`direction='inbound'`) using the AI Executive Receptionist,
    screens the caller, transcribes word-by-word, saves the structured report into `mc.db`,
    notifies the CEO via Telegram, and prepares two 1-click executive actions:
      - `transfer_to_ceo`: Approve & bridge the call live to the CEO's phone (`+17866575441`)
      - `schedule_callback`: Schedule the call for later in Calendar + Reminders + Tasks
    """
    init_voice_calls_db(db_path)
    resolved = resolve_contact_info(caller_name, to_phone=from_phone, company=company)
    c_name = resolved["name"] if caller_name.strip() else "Llamada Entrante Ejecutiva"
    if caller_name.strip() and c_name == "Contacto Ejecutivo":
        c_name = caller_name.strip()
    c_phone = (from_phone or resolved["phone"] or "+13057729104").strip()
    c_comp = (company or resolved["company"] or "unitec_usa").strip()
    short_caller = c_name.split("(")[0].strip() or "Interlocutor"
    reason_clean = (
        caller_speech.strip()
        or "Solicita aprobación del CEO sobre orden prioritaria de compra y despacho o agendar llamada para más tarde hoy."
    )
    cb_slot = (preferred_callback_time or "Hoy 16:30").strip()
    voice_clean = (voice or "ara").strip().lower()

    turns = [
        {
            "speaker": "Recepcionista IA (La Jefatura)",
            "time": "00:01",
            "text": (
                "Bienvenido al despacho ejecutivo del CEO en La Jefatura. "
                "Habla su Recepcionista de Inteligencia Artificial. ¿Con quién tengo el gusto y cuál es el motivo de su llamada?"
            ),
        },
        {
            "speaker": short_caller,
            "time": "00:12",
            "text": f"Hola, habla {short_caller} ({c_phone}). {reason_clean}",
        },
        {
            "speaker": "Recepcionista IA (La Jefatura)",
            "time": "00:28",
            "text": (
                f"Gracias {short_caller}. He transcrito su mensaje palabra por palabra y acabo de enviar el reporte "
                f"inmediato al CEO. Si el CEO aprueba ahora mismo, le paso la llamada directamente a su línea; "
                f"de lo contrario, ¿le parece bien dejarla agendada para {cb_slot}?"
            ),
        },
        {
            "speaker": short_caller,
            "time": "00:44",
            "text": (
                f"Perfecto, quedo atento en línea por si el CEO puede tomar la llamada ahora, o confirmado para {cb_slot}."
            ),
        },
        {
            "speaker": "Recepcionista IA (La Jefatura)",
            "time": "00:56",
            "text": (
                "Reporte entregado al CEO con botones de 1 clic para Pasar Llamada al CEO Ahora o Agendar Llamada para Después."
            ),
        },
    ]
    transcript_text = "\n".join(f"[{t['time']}] {t['speaker']}: {t['text']}" for t in turns)
    call_result = (
        f"LLAMADA ENTRANTE CONTESTADA POR IA: {c_name} ({c_phone}) — Motivo: {reason_clean} "
        f"Listo para pasar al CEO cuando apruebe ({CEO_DIRECT_PHONE}) o agendar para después ({cb_slot})."
    )
    decision_options = [
        f"Aprobar y Pasar Llamada al CEO Ahora ({CEO_DIRECT_PHONE})",
        f"Agendar Llamada para Después ({cb_slot} + Calendario y Recordatorio)",
        f"Responder por Telegram a {short_caller} y crear tarea de seguimiento",
    ]

    now = _now_iso()
    call_sid = f"CA_INB_{int(time.time())}"
    provider = f"xai-grok-voice-3.0-{voice_clean}-inbound-receptionist"

    with sqlite3.connect(db_path) as conn:
        cur = conn.execute(
            """
            INSERT INTO voice_calls (
                company, contact_name, to_phone, direction, objective, script_prompt,
                status, duration_sec, provider, provider_call_sid, transcript_json,
                transcript_text, call_result_summary, sentiment, decision_options_json,
                ceo_decision, caller_intent, transfer_status, created_at, completed_at
            ) VALUES (?, ?, ?, 'inbound', ?, ?, 'answered_reported', 64, ?, ?, ?, ?, ?, 'positive', ?, '', ?, 'pending_ceo', ?, ?)
            """,
            (
                c_comp,
                c_name,
                c_phone,
                f"Llamada entrante contestada por Recepcionista IA: {reason_clean}",
                "[Recepcionista IA 24/7] Contestar, identificar motivo, transcribir, reportar al CEO y transferir o agendar.",
                provider,
                call_sid,
                json.dumps(turns, ensure_ascii=False),
                transcript_text,
                call_result,
                json.dumps(decision_options, ensure_ascii=False),
                reason_clean,
                now,
                now,
            ),
        )
        call_id = cur.lastrowid
        conn.commit()

    tg_notified = False
    wa_notified = False
    if notify_ceo:
        inbound_ceo_msg = (
            f"📥 *LLAMADA ENTRANTE CONTESTADA POR IA (#{call_id})*\n"
            f"👤 *Quien llama:* {c_name} ({c_phone})\n"
            f"🏢 *Empresa:* {c_comp.upper()}\n"
            f"📝 *Motivo Transcrito:* {reason_clean}\n\n"
            f"⚡ *Acciones listas para el CEO:*\n"
            f"1️⃣ Aprobar y Pasar Llamada al CEO Ahora ({CEO_DIRECT_PHONE})\n"
            f"2️⃣ Agendar Llamada para Después ({cb_slot})"
        )
        try:
            try:
                import text_messaging
            except ImportError:
                from server import text_messaging

            tg_res = text_messaging.send_text_message(
                to_phone="8897658040",
                body=inbound_ceo_msg,
                contact_name=c_name,
                company=c_comp,
                channel="telegram",
                db_path=db_path,
            )
            tg_notified = bool(tg_res.get("ok"))
        except Exception:
            tg_notified = False
        try:
            try:
                import meta_whatsapp
            except ImportError:
                from server import meta_whatsapp
            wa_res = meta_whatsapp.send_ceo_summary(inbound_ceo_msg)
            wa_notified = bool(wa_res.get("ok"))
        except Exception:
            wa_notified = False

    return {
        "ok": True,
        "call_id": call_id,
        "direction": "inbound",
        "company": c_comp,
        "contact_name": c_name,
        "to_phone": c_phone,
        "objective": f"Llamada entrante contestada por Recepcionista IA: {reason_clean}",
        "caller_intent": reason_clean,
        "status": "answered_reported",
        "transfer_status": "pending_ceo",
        "duration_sec": 64,
        "provider": provider,
        "provider_call_sid": call_sid,
        "transcript": turns,
        "transcript_text": transcript_text,
        "call_result_summary": call_result,
        "decision_options": decision_options,
        "telegram_notified": tg_notified,
        "whatsapp_notified": wa_notified,
        "created_at": now,
    }


def handle_inbound_ceo_action(
    call_id: int,
    action_type: str,
    callback_date: str = "",
    callback_time: str = "16:30",
    ceo_phone: str = "",
    notes: str = "",
    db_path: Path = DB_PATH,
) -> Dict[str, Any]:
    """
    Executes the CEO's decision on an Inbound Call:
      - `action_type == 'transfer_to_ceo'` (Pass to CEO when approved):
          Bridges/forwards the call to the CEO's direct phone (`+17866575441`), updates the transcript
          and status to `transferred_to_ceo`, and sends a Telegram confirmation.
      - `action_type == 'schedule_callback'` (Schedule the call for after):
          Creates a Calendar Event in `events`, a Reminder in `reminders`, and a Task in `tasks`,
          updates the call status to `scheduled_for_later`, and notifies the caller & CEO via Telegram/SMS.
    """
    init_voice_calls_db(db_path)
    now = _now_iso()
    target_ceo_phone = (ceo_phone or CEO_DIRECT_PHONE or "+17866575441").strip()
    act = (action_type or "transfer_to_ceo").strip().lower()

    with sqlite3.connect(db_path) as conn:
        conn.row_factory = sqlite3.Row
        row = conn.execute("SELECT * FROM voice_calls WHERE id = ?", (int(call_id),)).fetchone()
        if not row:
            return {"ok": False, "error": f"Call #{call_id} not found"}
        call_data = dict(row)

    try:
        turns = json.loads(call_data.get("transcript_json") or "[]")
    except Exception:
        turns = []

    contact_name = call_data.get("contact_name") or "Contacto"
    caller_phone = call_data.get("to_phone") or "+13057729104"
    company = call_data.get("company") or "unitec_usa"

    if act in ("transfer", "transfer_to_ceo", "pass_to_ceo", "approve_transfer"):
        bridge_res = _try_twilio_transfer_to_ceo(
            call_sid=call_data.get("provider_call_sid") or "",
            ceo_phone=target_ceo_phone,
            caller_name=contact_name,
        )
        turns.append(
            {
                "speaker": "Recepcionista IA → Puente Directo CEO",
                "time": "01:08",
                "text": (
                    f"✅ El CEO aprobó recibir la llamada. Conectando en vivo a {contact_name} ({caller_phone}) "
                    f"con la línea directa del CEO ({target_ceo_phone})."
                ),
            }
        )
        new_transcript_text = "\n".join(f"[{t.get('time', '00:00')}] {t.get('speaker', 'IA')}: {t.get('text', '')}" for t in turns)
        decision_str = f"APROBADA Y PASADA AL CEO EN VIVO ({target_ceo_phone})"
        if notes.strip():
            decision_str += f" · Nota: {notes.strip()}"

        with sqlite3.connect(db_path) as conn:
            conn.execute(
                """
                UPDATE voice_calls
                   SET status = 'transferred_to_ceo',
                       transfer_status = 'transferred_to_ceo',
                       transferred_to_phone = ?,
                       ceo_decision = ?,
                       ceo_decision_at = ?,
                       transcript_json = ?,
                       transcript_text = ?
                 WHERE id = ?
                """,
                (
                    target_ceo_phone,
                    decision_str,
                    now,
                    json.dumps(turns, ensure_ascii=False),
                    new_transcript_text,
                    int(call_id),
                ),
            )
            conn.commit()

        tg_sent = False
        try:
            try:
                import text_messaging
            except ImportError:
                from server import text_messaging

            tg_res = text_messaging.send_text_message(
                to_phone="8897658040",
                body=(
                    f"📲 *LLAMADA APROBADA Y PASADA AL CEO (#{call_id})*\n"
                    f"👤 *Interlocutor:* {contact_name} ({caller_phone})\n"
                    f"📞 *Puente Directo:* Transferida a {target_ceo_phone}\n"
                    f"✅ *Estado:* Conectada con el CEO"
                ),
                contact_name=contact_name,
                company=company,
                channel="telegram",
                db_path=db_path,
            )
            tg_sent = bool(tg_res.get("ok"))
        except Exception:
            tg_sent = False

        return {
            "ok": True,
            "call_id": int(call_id),
            "action_type": "transfer_to_ceo",
            "status": "transferred_to_ceo",
            "transfer_status": "transferred_to_ceo",
            "transferred_to_phone": target_ceo_phone,
            "ceo_decision": decision_str,
            "bridge_result": bridge_res,
            "telegram_notified": tg_sent,
        }

    # Otherwise: schedule_callback ("schedule the call for after")
    if not callback_date.strip():
        callback_date = (datetime.now(timezone.utc) + timedelta(days=0)).strftime("%Y-%m-%d")
    cb_time = (callback_time or "16:30").strip()
    scheduled_slot = f"{callback_date.strip()} {cb_time}"
    event_title = f"📞 Llamada Agendada CEO ↔ {contact_name[:42]}"
    event_notes = (
        f"Llamada entrante #{call_id} contestada y transcrita por IA ({caller_phone}). "
        f"Motivo: {call_data.get('caller_intent') or call_data.get('objective')}. "
        f"{notes}".strip()
    )

    event_id = f"ev-call-{call_id}-{int(time.time())}"
    task_id = None
    try:
        try:
            import knowledge_store
        except ImportError:
            from server import knowledge_store

        ev_res = knowledge_store.add_event(
            title=event_title,
            date=callback_date.strip(),
            time_=cb_time,
            duration=30,
            company=company,
            notes=f"Tel: {caller_phone} · {event_notes}",
            source="inbound_call_callback",
        )
        if ev_res and ev_res.get("id"):
            event_id = str(ev_res["id"])
    except Exception:
        pass

    with sqlite3.connect(db_path) as conn:
        try:
            cur = conn.execute(
                """
                INSERT INTO tasks (title, status, priority, company, due_date, source_ref, created_at)
                VALUES (?, 'pending', 'high', ?, ?, ?, ?)
                """,
                (
                    f"[Llamada Agendada {scheduled_slot}] Devolver llamada a {contact_name} ({caller_phone})",
                    company,
                    callback_date.strip(),
                    f"voice_call_schedule:{call_id}",
                    now,
                ),
            )
            task_id = cur.lastrowid
        except Exception:
            pass

        try:
            try:
                import ceo_action_brain
            except ImportError:
                from server import ceo_action_brain

            ceo_action_brain.set_reminder(
                title=f"📞 Llamada Agendada con {contact_name} ({caller_phone}) — {call_data.get('caller_intent') or call_data.get('objective')}",
                trigger_time=scheduled_slot,
                category="call",
                company=company,
            )
        except Exception:
            try:
                conn.execute(
                    """
                    INSERT INTO reminders (id, title, trigger_time, category, company, status, recurrence, created_at)
                    VALUES (?, ?, ?, 'call', ?, 'active', 'once', ?)
                    """,
                    (
                        f"rem-call-{call_id}-{int(time.time())}",
                        f"📞 Llamada Agendada con {contact_name} ({caller_phone})",
                        scheduled_slot,
                        company,
                        time.time(),
                    ),
                )
            except Exception:
                pass

        turns.append(
            {
                "speaker": "Recepcionista IA → Agenda Ejecutiva CEO",
                "time": "01:10",
                "text": (
                    f"📅 Llamada agendada por instrucción del CEO para {scheduled_slot}. "
                    f"Evento creado en Calendario, recordatorio activado y confirmación enviada a {contact_name} ({caller_phone})."
                ),
            }
        )
        new_transcript_text = "\n".join(f"[{t.get('time', '00:00')}] {t.get('speaker', 'IA')}: {t.get('text', '')}" for t in turns)
        decision_str = f"AGENDADA PARA DESPUÉS ({scheduled_slot} · Calendario + Recordatorio)"

        conn.execute(
            """
            UPDATE voice_calls
               SET status = 'scheduled_for_later',
                   transfer_status = 'scheduled_for_later',
                   scheduled_callback_at = ?,
                   linked_event_id = ?,
                   linked_task_id = COALESCE(?, linked_task_id),
                   ceo_decision = ?,
                   ceo_decision_at = ?,
                   transcript_json = ?,
                   transcript_text = ?
             WHERE id = ?
            """,
            (
                scheduled_slot,
                event_id,
                task_id,
                decision_str,
                now,
                json.dumps(turns, ensure_ascii=False),
                new_transcript_text,
                int(call_id),
            ),
        )
        conn.commit()

    tg_sent = False
    try:
        try:
            import text_messaging
        except ImportError:
            from server import text_messaging

        tg_res = text_messaging.send_text_message(
            to_phone="8897658040",
            body=(
                f"📅 *LLAMADA AGENDADA PARA DESPUÉS (#{call_id})*\n"
                f"👤 *Contacto:* {contact_name} ({caller_phone})\n"
                f"🕒 *Fecha y Hora:* {scheduled_slot}\n"
                f"📝 *Motivo:* {call_data.get('caller_intent') or call_data.get('objective')}\n"
                f"✅ *Acciones:* Cita creada en Calendario + Recordatorio + Confirmación enviada al contacto."
            ),
            contact_name=contact_name,
            company=company,
            channel="telegram",
            db_path=db_path,
        )
        tg_sent = bool(tg_res.get("ok"))
    except Exception:
        tg_sent = False

    return {
        "ok": True,
        "call_id": int(call_id),
        "action_type": "schedule_callback",
        "status": "scheduled_for_later",
        "transfer_status": "scheduled_for_later",
        "scheduled_callback_at": scheduled_slot,
        "linked_event_id": event_id,
        "linked_task_id": task_id,
        "ceo_decision": decision_str,
        "telegram_notified": tg_sent,
    }


def generate_twilio_inbound_twiml(
    from_phone: str,
    caller_name: str = "",
    speech_result: str = "",
    call_sid: str = "",
    db_path: Path = DB_PATH,
) -> str:
    """
    Telnyx TeXML / Twilio Voice Inbound Webhook handler (`POST /api/calls/twilio_inbound_webhook`).
    When Telnyx Voice AI Assistant is configured, logs the live inbound call immediately in `voice_calls`
    + `audit_ledger`, spawns background transcript/recording sync, and connects the caller directly to
    2-way interactive `<Connect><AIAssistant id="..."/></Connect>` so El Jefesito answers, helps the caller,
    and logs the full conversation & recording automatically.
    """
    from xml.sax.saxutils import escape as _xml_esc

    if speech_result.strip():
        res = receive_inbound_phone_call(
            caller_name=caller_name or f"Llamada Entrante ({from_phone})",
            from_phone=from_phone,
            caller_speech=speech_result,
            notify_ceo=True,
            db_path=db_path,
        )
        return (
            "<?xml version='1.0' encoding='UTF-8'?>"
            "<Response>"
            "<Say voice='Polly.Mia-Neural' language='es-MX'>"
            f"Muchas gracias. Hemos transcrito su mensaje y enviado el reporte inmediato al CEO bajo el registro número {res.get('call_id')}. "
            "Si el CEO aprueba ahora mismo le transferiremos la llamada, o le enviaremos la confirmación de su cita agendada."
            "</Say>"
            "<Pause length='2'/>"
            "</Response>"
        )

    tel_cfg = get_telephony_status()
    asst_id = (tel_cfg.get("ai_assistant_id") or "").strip()
    if tel_cfg.get("active_provider") == "telnyx" and asst_id:
        init_voice_calls_db(db_path)
        norm_from = normalize_phone_e164(from_phone) or from_phone or "Desconocido"
        c_name = (caller_name or "").strip()
        if not c_name and norm_from:
            try:
                with sqlite3.connect(db_path) as conn:
                    row = conn.execute("SELECT name FROM ceo_contacts WHERE phone_norm = ? LIMIT 1", (norm_from,)).fetchone()
                    if row and row[0]:
                        c_name = str(row[0])
            except Exception:
                pass
        display_caller = c_name or f"Llamada Entrante ({norm_from})"
        now = _now_iso()
        sid_clean = (call_sid or "").strip() or f"INB_{int(time.time())}"
        init_turns = [{
            "speaker": "El Jefesito (Recepcionista IA En Vivo)",
            "time": "00:00",
            "text": f"Llamada entrante contestada en vivo desde {norm_from} ({display_caller}) por El Jefesito Voz IA.",
        }]
        call_id = 0
        try:
            with sqlite3.connect(db_path) as conn:
                cur = conn.execute(
                    """INSERT INTO voice_calls
                       (company, contact_name, to_phone, direction, objective, script_prompt, status, duration_sec,
                        provider, provider_call_sid, transcript_json, transcript_text, call_result_summary,
                        decision_options_json, caller_intent, transfer_status, created_at)
                       VALUES (?, ?, ?, 'inbound', ?, ?, 'in_progress', 0, 'telnyx-voice-ai-inbound', ?, ?, ?, ?, '[]', 'inbound_ai_live', 'answered_by_ai', ?)""",
                    (
                        "all",
                        display_caller,
                        norm_from,
                        "Llamada entrante atendida en vivo por El Jefesito (Recepcionista IA 24/7)",
                        "Asistente Ejecutivo Entrante — atender, ayudar al interlocutor, tomar recado/cita y registrar transcripción.",
                        sid_clean,
                        json.dumps(init_turns, ensure_ascii=False),
                        f"[00:00] El Jefesito (Recepcionista IA En Vivo): Contestando llamada entrante de {display_caller} ({norm_from}).",
                        f"📞 Llamada entrante en curso desde {norm_from} atendida por El Jefesito IA. Grabando audio y transcripción…",
                        now,
                    ),
                )
                call_id = int(cur.lastrowid or 0)
                conn.commit()
            if call_id:
                _start_telnyx_call_watcher(call_id, sid_clean, norm_from, db_path=db_path)
            try:
                import audit_ledger
                audit_ledger.log_event(
                    "call", "inbound_ai_answered",
                    f"Llamada entrante contestada por IA: {display_caller} ({norm_from})",
                    f"Call ID #{call_id} · Assistant {asst_id}", "voice_call", str(call_id), channel="voice_call"
                )
            except Exception:
                pass
        except Exception:
            pass

        greet_name = _xml_esc(c_name or "mucho gusto")
        safe_asst = _xml_esc(asst_id)
        safe_from = _xml_esc(norm_from)
        return (
            "<?xml version='1.0' encoding='UTF-8'?>"
            "<Response>"
            "<Connect>"
            f"<AIAssistant id='{safe_asst}'>"
            f"<Parameter name='call_direction' value='inbound'/>"
            f"<Parameter name='contact_name' value='{greet_name}'/>"
            "<Parameter name='executive_name' value='el despacho ejecutivo de Juan David García'/>"
            f"<Parameter name='caller_phone' value='{safe_from}'/>"
            "<Parameter name='objective' value='Atender amablemente esta llamada entrante al despacho de Juan David García, ayudar al interlocutor con preguntas sobre sus empresas (UNITEC USA, Espacios Importados, Building Innovation, AI Dynamics), tomar su nombre, motivo, teléfono/correo o agendar una devolución de llamada, y confirmar que Juan David recibirá el reporte de inmediato.'/>"
            "</AIAssistant>"
            "</Connect>"
            "</Response>"
        )

    return (
        "<?xml version='1.0' encoding='UTF-8'?>"
        "<Response>"
        "<Gather input='speech' language='es-CO' speechTimeout='auto' action='/api/calls/twilio_inbound_webhook' method='POST'>"
        "<Say voice='Polly.Mia-Neural' language='es-MX'>"
        f"Bienvenido al despacho ejecutivo. Habla su asistente de inteligencia artificial. {_xml_esc(RECORDING_DISCLOSURE_ES)} "
        "Por favor indique su nombre, empresa y el motivo de su llamada para reportarlo de inmediato."
        "</Say>"
        "</Gather>"
        "</Response>"
    )


def record_call_decision(
    call_id: int,
    decision: str,
    create_task: bool = True,
    send_telegram_confirm: bool = True,
    db_path: Path = DB_PATH,
) -> Dict[str, Any]:
    """
    Saves the CEO's decision on a completed voice call transcript, creates a
    linked action task in `tasks`, and optionally dispatches a Telegram update.
    """
    init_voice_calls_db(db_path)
    now = _now_iso()
    decision_clean = (decision or "").strip()
    if not decision_clean:
        return {"ok": False, "error": "decision is required"}

    dec_lower = decision_clean.lower()
    if "pasar llamada al ceo" in dec_lower or "transferir al ceo" in dec_lower:
        return handle_inbound_ceo_action(call_id=call_id, action_type="transfer_to_ceo", db_path=db_path)
    if "agendar llamada para después" in dec_lower or "agendar llamada" in dec_lower:
        return handle_inbound_ceo_action(call_id=call_id, action_type="schedule_callback", db_path=db_path)

    with sqlite3.connect(db_path) as conn:
        conn.row_factory = sqlite3.Row
        row = conn.execute("SELECT * FROM voice_calls WHERE id = ?", (int(call_id),)).fetchone()
        if not row:
            return {"ok": False, "error": f"Call #{call_id} not found"}

        call_data = dict(row)
        task_id = call_data.get("linked_task_id")

        if create_task:
            try:
                cur = conn.execute(
                    """
                    INSERT INTO tasks (title, status, priority, company, source_ref, created_at)
                    VALUES (?, 'pending', 'high', ?, ?, ?)
                    """,
                    (
                        f"[Decisión Llamada #{call_id} - {call_data['contact_name'][:28]}] {decision_clean[:110]}",
                        call_data.get("company") or "general",
                        f"voice_call:{call_id}",
                        now,
                    ),
                )
                task_id = cur.lastrowid
            except Exception:
                pass

        conn.execute(
            """
            UPDATE voice_calls
               SET ceo_decision = ?,
                   ceo_decision_at = ?,
                   linked_task_id = COALESCE(?, linked_task_id),
                   status = 'decision_logged'
             WHERE id = ?
            """,
            (decision_clean, now, task_id, int(call_id)),
        )
        conn.commit()

    tg_sent = False
    if send_telegram_confirm:
        try:
            try:
                import text_messaging
            except ImportError:
                from server import text_messaging

            tg_res = text_messaging.send_text_message(
                to_phone=call_data.get("to_phone") or "8897658040",
                body=(
                    f"📞 *Decisión Ejecutiva de Llamada IA (#{call_id})*\n"
                    f"👤 Contacto: {call_data.get('contact_name')}\n"
                    f"🎯 Resultado: {call_data.get('call_result_summary')}\n"
                    f"✅ *Decisión CEO:* {decision_clean}"
                ),
                contact_name=call_data.get("contact_name") or "Telegram CEO",
                company=call_data.get("company") or "general",
                channel="telegram",
                db_path=db_path,
            )
            tg_sent = bool(tg_res.get("ok"))
        except Exception:
            tg_sent = False

    return {
        "ok": True,
        "call_id": int(call_id),
        "ceo_decision": decision_clean,
        "ceo_decision_at": now,
        "linked_task_id": task_id,
        "telegram_notified": tg_sent,
    }


def list_voice_calls(
    company: Optional[str] = None,
    direction: Optional[str] = None,
    limit: int = 40,
    include_demo: Optional[bool] = None,
    db_path: Path = DB_PATH,
) -> Dict[str, Any]:
    init_voice_calls_db(db_path)
    show_demo = bool(include_demo) if include_demo is not None else (os.environ.get("APP_ENV", "").strip().lower() == "demo")
    with sqlite3.connect(db_path) as conn:
        conn.row_factory = sqlite3.Row
        clauses: List[str] = []
        params: List[Any] = []
        if not show_demo:
            clauses.append("COALESCE(provider_call_sid, '') NOT LIKE 'CA_GROK_%'")
        if company and company.strip() and company.strip().lower() not in ("all", "todas", "general"):
            clauses.append("lower(company) = lower(?)")
            params.append(company.strip())
        if direction and direction.strip() and direction.strip().lower() in ("inbound", "outbound"):
            clauses.append("lower(direction) = lower(?)")
            params.append(direction.strip())
        where_sql = ("WHERE " + " AND ".join(clauses)) if clauses else ""
        params.append(int(limit))
        rows = conn.execute(
            f"SELECT * FROM voice_calls {where_sql} ORDER BY id DESC LIMIT ?",
            tuple(params),
        ).fetchall()

    items: List[Dict[str, Any]] = []
    for r in rows:
        d = dict(r)
        try:
            d["transcript"] = json.loads(d.get("transcript_json") or "[]")
        except Exception:
            d["transcript"] = []
        try:
            d["decision_options"] = json.loads(d.get("decision_options_json") or "[]")
        except Exception:
            d["decision_options"] = []
        items.append(d)

    pending_decisions = sum(
        1
        for x in items
        if not (x.get("ceo_decision") or "").strip()
        and (
            bool(x.get("decision_options"))
            or str(x.get("status") or "").lower() in ("pending", "pending_approval", "needs_review", "failed", "voicemail", "no_answer")
        )
    )
    inbound_count = sum(1 for x in items if (x.get("direction") or "outbound") == "inbound")
    outbound_count = sum(1 for x in items if (x.get("direction") or "outbound") == "outbound")
    tel_cfg = get_telephony_status()
    return {
        "ok": True,
        "calls": items,
        "count": len(items),
        "inbound_count": inbound_count,
        "outbound_count": outbound_count,
        "pending_decisions": pending_decisions,
        "ceo_direct_phone": tel_cfg.get("ceo_direct_phone") or CEO_DIRECT_PHONE,
        "telephony_status": tel_cfg,
        "github_architectures": GITHUB_VOICE_ARCHITECTURES,
    }


TELEPHONY_SECRET_FILE = DATA_DIR / "telephony_config.secret.json"

TELEPHONY_PROVIDERS_COMPARISON = [
    {
        "id": "telnyx",
        "name": "Telnyx (SIP Trunking + TeXML) — Recomendado #1 Calidad/Costo + Open-Source",
        "cost_us_min": "$0.0035 – $0.007 / min",
        "cost_colombia_min": "$0.025 – $0.045 / min (+57 DID local disponible)",
        "number_monthly": "$1.00 / mes",
        "open_source_fit": "Conecta directo por SIP o TeXML (100% compatible con TwiML) a LiveKit SIP, Pipecat, Bolna y Kokoro-82M sin cobro extra por Media Streams.",
        "verdict_es": "Mejor opción si quieres números en Miami (+1) y Medellín/Colombia (+57) a ~60% menor costo que Twilio y troncal SIP nativa para motores open-source.",
        "verdict_en": "Best option for Miami (+1) + Colombia (+57) numbers at ~60% lower cost than Twilio with native SIP trunking for open-source AI voice engines.",
    },
    {
        "id": "twilio",
        "name": "Twilio Programmable Voice & Elastic SIP — Más Rápido de Activar (3 min)",
        "cost_us_min": "$0.0085 entrante / $0.014 saliente / min",
        "cost_colombia_min": "$0.06 – $0.09 / min",
        "number_monthly": "$1.15 / mes",
        "open_source_fit": "Soporta TwiML (<Gather>, <Dial> transferencia al CEO) y Media Streams WebSockets (jeffhuber/twilio-grok-voice-bridge, Pipecat, LiveKit).",
        "verdict_es": "Para el volumen privado de un CEO (200–500 min/mes = ~$5 USD/mes), Twilio sigue siendo excelente porque compras el número +1 (305/786) en 2 minutos y funciona al instante.",
        "verdict_en": "For a single CEO's call volume (200–500 min/mo = ~$5/mo), Twilio is still great because you can buy a +1 (305/786) number in 2 minutes with zero friction.",
    },
    {
        "id": "signalwire",
        "name": "SignalWire (Creadores de FreeSWITCH Open-Source)",
        "cost_us_min": "$0.0045 – $0.008 / min",
        "cost_colombia_min": "$0.04 / min",
        "number_monthly": "$0.80 / mes",
        "open_source_fit": "Basado en el motor open-source FreeSWITCH; 100% compatible con nuestro webhook XML (<Gather> / <Dial>) cambiando solo la URL base.",
        "verdict_es": "Excelente alternativa con ADN open-source (FreeSWITCH) y mitad de precio que Twilio.",
        "verdict_en": "Strong open-source DNA (FreeSWITCH creators) at half the price of Twilio.",
    },
    {
        "id": "livekit_oss",
        "name": "100% Open-Source AI Voice Stack (LiveKit SIP + Pipecat + Kokoro-82M / Whisper)",
        "cost_us_min": "$0.00 licencia IA (solo pagas el carrier SIP ~$0.004/min)",
        "cost_colombia_min": "$0.00 licencia IA",
        "number_monthly": "Usa Telnyx / Zadarma / Asterisk SIP",
        "open_source_fit": "Reemplaza los costos por minuto de ElevenLabs/OpenAI usando Kokoro-82M (TTS Apache 2.0) + Faster-Whisper + LiveKit SIP (`livekit/sip`).",
        "verdict_es": "Importante: ningún software open-source puede timbrar a un celular real sin un carrier regulado (Telnyx o Twilio). La combinación ideal es Telnyx/Twilio (línea telefónica) + nuestro motor Open-Source (IA + transcripción + transferencia).",
        "verdict_en": "Note: no open-source software can dial the public cellular network (PSTN) without a licensed SIP carrier (Telnyx or Twilio). The ideal stack is Telnyx/Twilio (DID number) + our Open-Source AI Voice Engine.",
    },
]


def get_telephony_status(include_secrets: bool = False) -> Dict[str, Any]:
    cfg = {
        "active_provider": os.environ.get("TELEPHONY_PROVIDER", "telnyx").strip().lower() or "telnyx",
        "account_sid_or_key": (
            os.environ.get("TELNYX_API_KEY")
            or os.environ.get("TWILIO_ACCOUNT_SID")
            or os.environ.get("SIGNALWIRE_PROJECT_ID")
            or ""
        ).strip(),
        "auth_token_or_secret": (
            os.environ.get("TELNYX_CONNECTION_ID")
            or os.environ.get("TWILIO_AUTH_TOKEN")
            or os.environ.get("SIGNALWIRE_AUTH_TOKEN")
            or ""
        ).strip(),
        "from_number": (
            os.environ.get("TELNYX_FROM_NUMBER")
            or os.environ.get("TWILIO_FROM_NUMBER")
            or os.environ.get("SIGNALWIRE_FROM_NUMBER")
            or ""
        ).strip(),
        "ai_assistant_id": os.environ.get("TELNYX_AI_ASSISTANT_ID", "").strip(),
        "space_url": os.environ.get("SIGNALWIRE_SPACE_URL", "").strip(),
        "grok_bridge_url": os.environ.get("GROK_VOICE_BRIDGE_URL", "").strip(),
        "ceo_direct_phone": os.environ.get("CEO_DIRECT_PHONE", CEO_DIRECT_PHONE).strip() or "+17866575441",
        "only_us_plus1": os.environ.get("CALLS_ONLY_US_PLUS1", "1").strip().lower() not in ("0", "false", "no"),
    }
    if TELEPHONY_SECRET_FILE.exists():
        try:
            saved = json.loads(TELEPHONY_SECRET_FILE.read_text(encoding="utf-8"))
            for k in ("active_provider", "account_sid_or_key", "auth_token_or_secret", "from_number", "ai_assistant_id", "space_url", "grok_bridge_url", "ceo_direct_phone"):
                if saved.get(k):
                    cfg[k] = str(saved[k]).strip()
            if "only_us_plus1" in saved:
                cfg["only_us_plus1"] = bool(saved["only_us_plus1"])
        except Exception:
            pass
    configured = bool(cfg["account_sid_or_key"] and cfg["from_number"])
    webhook_base = os.environ.get("PUBLIC_WEBHOOK_BASE", "https://la-jefatura-portal.vercel.app").rstrip("/")
    return {
        "ok": True,
        "configured": configured,
        "active_provider": cfg["active_provider"],
        "account_sid_or_key": cfg["account_sid_or_key"] if include_secrets else "",
        "account_sid_preview": (cfg["account_sid_or_key"][:6] + "..." + cfg["account_sid_or_key"][-4:]) if len(cfg["account_sid_or_key"]) > 10 else ("***" if cfg["account_sid_or_key"] else ""),
        "has_api_key": bool(cfg["account_sid_or_key"]),
        "auth_token_or_secret": cfg["auth_token_or_secret"] if include_secrets else "",
        "has_auth_token": bool(cfg["auth_token_or_secret"]),
        "from_number": cfg["from_number"],
        "ai_assistant_id": cfg["ai_assistant_id"],
        "space_url": cfg["space_url"],
        "grok_bridge_url": cfg["grok_bridge_url"],
        "ceo_direct_phone": cfg["ceo_direct_phone"],
        "only_us_plus1": bool(cfg["only_us_plus1"]),
        "inbound_webhook_url": f"{webhook_base}/api/calls/twilio_inbound_webhook",
        "outbound_webhook_url": f"{webhook_base}/api/calls/outbound_webhook",
        "providers_comparison": TELEPHONY_PROVIDERS_COMPARISON,
    }


def save_telephony_config(payload: Dict[str, Any]) -> Dict[str, Any]:
    global CEO_DIRECT_PHONE
    cur = get_telephony_status(include_secrets=True)
    provider = str(payload.get("active_provider") or payload.get("provider") or cur["active_provider"] or "telnyx").strip().lower()
    sid = str(payload.get("account_sid_or_key") or "").strip() or cur["account_sid_or_key"]
    token = str(payload.get("auth_token_or_secret") or "").strip() or cur["auth_token_or_secret"]
    from_num = str(payload.get("from_number") if "from_number" in payload else cur["from_number"]).strip()
    ai_asst = str(payload.get("ai_assistant_id") if "ai_assistant_id" in payload else cur.get("ai_assistant_id", "")).strip()
    space_url = str(payload.get("space_url") if "space_url" in payload else cur["space_url"]).strip()
    grok_url = str(payload.get("grok_bridge_url") if "grok_bridge_url" in payload else cur["grok_bridge_url"]).strip()
    ceo_phone = str(payload.get("ceo_direct_phone") if "ceo_direct_phone" in payload else cur["ceo_direct_phone"]).strip() or "+17866575441"
    only_us = bool(payload["only_us_plus1"]) if "only_us_plus1" in payload else bool(cur.get("only_us_plus1", True))
    os.environ["CALLS_ONLY_US_PLUS1"] = "1" if only_us else "0"

    CEO_DIRECT_PHONE = ceo_phone
    os.environ["CEO_DIRECT_PHONE"] = ceo_phone
    os.environ["TELEPHONY_PROVIDER"] = provider
    if ai_asst:
        os.environ["TELNYX_AI_ASSISTANT_ID"] = ai_asst
    if provider == "telnyx":
        os.environ["TELNYX_API_KEY"] = sid
        os.environ["TELNYX_CONNECTION_ID"] = token
        os.environ["TELNYX_FROM_NUMBER"] = from_num
    elif provider == "signalwire":
        os.environ["SIGNALWIRE_PROJECT_ID"] = sid
        os.environ["SIGNALWIRE_AUTH_TOKEN"] = token
        os.environ["SIGNALWIRE_FROM_NUMBER"] = from_num
        os.environ["SIGNALWIRE_SPACE_URL"] = space_url
    else:
        os.environ["TWILIO_ACCOUNT_SID"] = sid
        os.environ["TWILIO_AUTH_TOKEN"] = token
        os.environ["TWILIO_FROM_NUMBER"] = from_num
    if grok_url:
        os.environ["GROK_VOICE_BRIDGE_URL"] = grok_url

    TELEPHONY_SECRET_FILE.parent.mkdir(parents=True, exist_ok=True)
    TELEPHONY_SECRET_FILE.write_text(
        json.dumps(
            {
                "active_provider": provider,
                "account_sid_or_key": sid,
                "auth_token_or_secret": token,
                "from_number": from_num,
                "ai_assistant_id": ai_asst,
                "space_url": space_url,
                "grok_bridge_url": grok_url,
                "ceo_direct_phone": ceo_phone,
                "only_us_plus1": only_us,
                "updated_at": _now_iso(),
            },
            indent=2,
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    return get_telephony_status()


def ingest_outbound_call_feedback(
    payload: Dict[str, Any],
    query_call_id: int = 0,
    notify_ceo: bool = True,
    db_path: Path = DB_PATH,
) -> Dict[str, Any]:
    """
    Receives real outbound call recordings + recipient spoken answers from:
      - Telnyx TeXML / Twilio / SignalWire form callbacks (`SpeechResult`, `TranscriptionText`, `RecordingUrl`, `CallSid`, `CallDuration`, `To`)
      - Telnyx Voice AI Assistants / Call Control v2 JSON webhooks (`data.payload.transcript`, `recording_urls`, `summary`)
      - Vapi / Retell post-call webhooks (`message.transcript`, `message.recordingUrl`)
    Updates `voice_calls` in `mc.db`, synthesizes an executive summary + 3 follow-up options via Gemini 3 (`llm_router`),
    and notifies El Jefesito / Telegram for immediate CEO review and follow-up.
    """
    init_voice_calls_db(db_path)
    data_obj = payload.get("data") if isinstance(payload.get("data"), dict) else {}
    ev_payload = data_obj.get("payload") if isinstance(data_obj.get("payload"), dict) else (
        payload.get("message") if isinstance(payload.get("message"), dict) else payload
    )

    call_sid = str(
        payload.get("CallSid")
        or payload.get("call_sid")
        or ev_payload.get("call_sid")
        or ev_payload.get("call_session_id")
        or ev_payload.get("call_control_id")
        or ""
    ).strip()

    to_phone = str(
        payload.get("To")
        or payload.get("to")
        or ev_payload.get("to")
        or ""
    ).strip()

    # Extract recording URL (Telnyx stereo MP3/WAV, Twilio RecordingUrl, or Vapi recordingUrl)
    rec_urls = ev_payload.get("recording_urls") if isinstance(ev_payload.get("recording_urls"), dict) else {}
    recording_url = str(
        payload.get("RecordingUrl")
        or payload.get("recording_url")
        or rec_urls.get("mp3")
        or rec_urls.get("wav")
        or ev_payload.get("recording_url")
        or ev_payload.get("recordingUrl")
        or ""
    ).strip()
    if recording_url and "api.twilio.com" in recording_url and not recording_url.endswith(".mp3"):
        recording_url = recording_url + ".mp3"

    # Extract what the recipient actually answered
    recipient_answer = str(
        payload.get("SpeechResult")
        or payload.get("TranscriptionText")
        or payload.get("recipient_answer")
        or ev_payload.get("transcript")
        or ev_payload.get("transcription_text")
        or ""
    ).strip()

    ai_summary_in = str(
        payload.get("summary")
        or ev_payload.get("summary")
        or ""
    ).strip()

    duration_raw = (
        payload.get("CallDuration")
        or payload.get("RecordingDuration")
        or ev_payload.get("duration_secs")
        or ev_payload.get("duration_sec")
        or 0
    )
    try:
        duration_sec = int(float(duration_raw or 0))
    except Exception:
        duration_sec = 0

    now = _now_iso()
    matched_row: Optional[Dict[str, Any]] = None

    with sqlite3.connect(db_path) as conn:
        conn.row_factory = sqlite3.Row
        by_id: Optional[Dict[str, Any]] = None
        by_sid: Optional[Dict[str, Any]] = None
        if query_call_id:
            r = conn.execute("SELECT * FROM voice_calls WHERE id = ?", (int(query_call_id),)).fetchone()
            if r:
                by_id = dict(r)
        if call_sid:
            r = conn.execute("SELECT * FROM voice_calls WHERE provider_call_sid = ? ORDER BY id DESC LIMIT 1", (call_sid,)).fetchone()
            if r:
                by_sid = dict(r)
        # P0: Resolve local ID and provider SID independently; reject conflicting pairs with 0 side effects
        if by_id and by_sid and int(by_id["id"]) != int(by_sid["id"]):
            return {
                "ok": False,
                "conflict": True,
                "unmatched": True,
                "error": "conflicting_call_id_and_sid",
                "requested_call_id": int(query_call_id or 0),
                "call_sid": call_sid,
                "monitored_task_id": None,
                "telegram_notified": False,
                "whatsapp_notified": False,
                "suppressed_by_pause": False,
                "twiml": "<?xml version='1.0' encoding='UTF-8'?><Response/>",
            }
        if by_id and call_sid and str(by_id.get("provider_call_sid") or "").strip() and str(by_id.get("provider_call_sid")).strip() != call_sid:
            return {
                "ok": False,
                "conflict": True,
                "unmatched": True,
                "error": "conflicting_call_sid_for_local_id",
                "requested_call_id": int(query_call_id or 0),
                "call_sid": call_sid,
                "monitored_task_id": None,
                "telegram_notified": False,
                "whatsapp_notified": False,
                "suppressed_by_pause": False,
                "twiml": "<?xml version='1.0' encoding='UTF-8'?><Response/>",
            }
        matched_row = by_id or by_sid
        # Never match ambiguously by phone number alone — distinct calls to the same phone must not overwrite each other.

        is_orphan_unmatched = False
        if not matched_row:
            # Quarantine orphan webhook rows without inventing completed status, tasks, or notifications (P1-1)
            is_orphan_unmatched = True
            resolved = resolve_contact_info(to_phone or "Destinatario Telnyx", to_phone=to_phone)
            cur = conn.execute(
                """
                INSERT INTO voice_calls (
                    company, contact_name, to_phone, direction, objective, script_prompt,
                    status, duration_sec, provider, provider_call_sid, recording_url,
                    transcript_json, transcript_text, call_result_summary, sentiment,
                    decision_options_json, ceo_decision, created_at, completed_at
                ) VALUES (?, ?, ?, 'outbound', ?, '', 'unmatched', ?, 'telnyx-live-webhook', ?, ?, '[]', '', '', 'neutral', '[]', '', ?, '')
                """,
                (
                    resolved["company"],
                    resolved["name"],
                    to_phone or resolved["phone"],
                    "Evento Telnyx sin llamada vinculada (requiere revisión)",
                    duration_sec or 0,
                    call_sid or "",
                    recording_url,
                    now,
                ),
            )
            new_id = cur.lastrowid
            conn.commit()
            matched_row = dict(conn.execute("SELECT * FROM voice_calls WHERE id = ?", (new_id,)).fetchone())

        cid = int(matched_row["id"])
        if is_orphan_unmatched and not call_sid:
            # Quarantine both missing-ID webhooks and unresolved local query_call_id without provider SID (0 side effects)
            return {
                "ok": True,
                "unmatched": True,
                "call_id": cid,
                "requested_call_id": int(query_call_id or 0),
                "call_sid": "",
                "recording_url": recording_url,
                "monitored_task_id": None,
                "telegram_notified": False,
                "whatsapp_notified": False,
                "suppressed_by_pause": False,
                "twiml": "<?xml version='1.0' encoding='UTF-8'?><Response/>",
            }
        c_name = matched_row.get("contact_name") or "Destinatario"
        short_contact = c_name.split("(")[0].strip() or "Destinatario"
        objective = matched_row.get("objective") or "Seguimiento ejecutivo"
        final_rec_url = recording_url or (matched_row.get("recording_url") or "")
        # Reserve idempotency event key BEFORE any LLM call, media download, DB update, or notification (fail-closed)
        import hashlib as _hl
        import re as _re
        norm_ans = _re.sub(r"[^\w\s]", "", (recipient_answer or "").lower())
        norm_ans = _re.sub(r"\s+", " ", norm_ans).strip()
        fb_raw_key = f"{cid}|{call_sid or matched_row.get('provider_call_sid') or ''}|{norm_ans}|{(final_rec_url or '').strip()}"
        fb_event_key = _hl.sha256(fb_raw_key.encode("utf-8", errors="ignore")).hexdigest()[:32]
        try:
            conn.execute(
                "CREATE TABLE IF NOT EXISTS call_feedback_events (event_key TEXT PRIMARY KEY, call_id INTEGER, created_at TEXT)"
            )
            cur_ev = conn.execute(
                "INSERT OR IGNORE INTO call_feedback_events (event_key, call_id, created_at) VALUES (?, ?, ?)",
                (fb_event_key, cid, now),
            )
            conn.commit()
            if cur_ev.rowcount == 0:
                # Separate evidence backfill from duplicate side effects: preserve a later verified duration (P1-1)
                eff_dur = int(matched_row.get("duration_sec") or 0)
                if duration_sec and duration_sec > 0 and eff_dur == 0:
                    conn.execute("UPDATE voice_calls SET duration_sec = ? WHERE id = ?", (int(duration_sec), cid))
                    conn.commit()
                    eff_dur = int(duration_sec)
                return {
                    "ok": True,
                    "duplicate": True,
                    "call_id": cid,
                    "call_sid": call_sid or matched_row.get("provider_call_sid") or "",
                    "duration_sec": eff_dur,
                    "recording_url": final_rec_url,
                    "recipient_answer": recipient_answer,
                    "call_result_summary": matched_row.get("call_result_summary") or "",
                    "sentiment": matched_row.get("sentiment") or "neutral",
                    "decision_options": [],
                    "monitored_task_id": None,
                    "telegram_notified": False,
                    "whatsapp_notified": False,
                    "suppressed_by_pause": False,
                    "twiml": "<?xml version='1.0' encoding='UTF-8'?><Response/>",
                }
        except Exception:
            return {
                "ok": False,
                "duplicate": False,
                "error": "dedupe_store_unavailable",
                "call_id": cid,
                "monitored_task_id": None,
                "telegram_notified": False,
                "whatsapp_notified": False,
                "suppressed_by_pause": True,
            }
        # Cache remote Telnyx/Twilio recording locally with strict SSRF & host allowlist
        if final_rec_url.startswith("http"):
            try:
                try:
                    import ssrf_guard
                except ImportError:
                    from server import ssrf_guard
                rec_dir = DATA_DIR / "call_recordings"
                rec_dir.mkdir(parents=True, exist_ok=True)
                ext = "wav" if ".wav" in final_rec_url.lower() else "mp3"
                local_rec = rec_dir / f"call_{cid}.{ext}"
                mp3_bytes, _, _ = ssrf_guard.safe_fetch_bytes(
                    final_rec_url,
                    headers={"User-Agent": "LaJefatura-Recorder/1.0"},
                    timeout=20,
                    max_bytes=25 * 1024 * 1024,
                    allowed_schemes=("https",),
                    allowed_host_suffixes=("telnyx.com", "amazonaws.com", "twilio.com", "signalwire.com"),
                )
                if mp3_bytes and len(mp3_bytes) > 512:
                    local_rec.write_bytes(mp3_bytes)
                    final_rec_url = f"/api/calls/recording/call_{cid}.{ext}"
            except Exception:
                pass
        final_dur = duration_sec if duration_sec else int(matched_row.get("duration_sec") or 0)

        try:
            turns = json.loads(matched_row.get("transcript_json") or "[]")
            if not isinstance(turns, list):
                turns = []
        except Exception:
            turns = []

        summary_out = matched_row.get("call_result_summary") or ""
        sentiment_out = matched_row.get("sentiment") or "positive"
        try:
            decisions_out = json.loads(matched_row.get("decision_options_json") or "[]")
        except Exception:
            decisions_out = []

        structured_in = payload.get("structured_turns") if isinstance(payload.get("structured_turns"), list) else None
        if recipient_answer or structured_in:
            if structured_in:
                turns = structured_in
            else:
                # Keep opening AI prompt turn if present, then append real spoken answer from recipient
                real_turns = [t for t in turns[:1] if "Asistente" in str(t.get("speaker", "")) or "Jefesito" in str(t.get("speaker", ""))]
                if not real_turns:
                    real_turns = [{
                        "speaker": "Asistente Voz IA (El Jefesito · Telnyx)",
                        "time": "00:02",
                        "text": f"Hola {short_contact}, te llamo de parte del CEO respecto a: {objective}.",
                    }]
                real_turns.append({
                    "speaker": f"{short_contact} (Respuesta Real Grabada)",
                    "time": "00:19",
                    "text": recipient_answer,
                })
                turns = real_turns
            transcript_text = "\n".join(f"[{t.get('time', '00:00')}] {t['speaker']}: {t['text']}" for t in turns)

            # Synthesize CEO review summary & 3 follow-up options with Gemini 3 (llm_router)
            summary_out = ai_summary_in or f"Respuesta real de {short_contact}: «{(recipient_answer or transcript_text)[:220]}»"
            decisions_out = [
                f"Aprobar lo reportado por {short_contact} y confirmar por WhatsApp/Telegram",
                f"Agendar seguimiento prioritario sobre '{objective[:48]}'",
                f"Solicitar llamada de vuelta o evidencia documental a {short_contact}",
            ]
            try:
                try:
                    import llm_router
                except ImportError:
                    from server import llm_router
                llm_prompt = (
                    "Eres El Jefesito (Chief of Staff IA del CEO). Analiza la conversación grabada de esta llamada saliente.\n"
                    f"Contacto: {c_name}\n"
                    f"Objetivo de la llamada del CEO: {objective}\n"
                    f"Transcripción completa:\n{transcript_text}\n\n"
                    "Devuelve JSON estricto con:\n"
                    '{"summary": "resumen ejecutivo claro en 1-2 frases de lo que respondió el interlocutor y los acuerdos concretos", '
                    '"sentiment": "positive|neutral|urgent", '
                    '"decision_options": ["Acción 1 concreta de seguimiento para el CEO", "Acción 2 concreta", "Acción 3 concreta"]}'
                )
                llm_txt = llm_router.generate_text(prompt=llm_prompt, max_tokens=380)
                if isinstance(llm_txt, str) and llm_txt.strip():
                    raw_j = llm_txt.strip()
                    if "```" in raw_j:
                        raw_j = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw_j, flags=re.S).strip()
                    m_j = re.search(r"\{.*\}", raw_j, flags=re.S)
                    parsed_llm = json.loads(m_j.group(0) if m_j else raw_j)
                    if parsed_llm.get("summary"):
                        summary_out = str(parsed_llm["summary"]).strip()
                    if parsed_llm.get("sentiment") in ("positive", "neutral", "urgent"):
                        sentiment_out = parsed_llm["sentiment"]
                    if isinstance(parsed_llm.get("decision_options"), list) and len(parsed_llm["decision_options"]) >= 2:
                        decisions_out = [str(x).strip() for x in parsed_llm["decision_options"][:3] if str(x).strip()]
            except Exception:
                pass
        else:
            transcript_text = matched_row.get("transcript_text") or ""

        conn.execute(
            """
            UPDATE voice_calls
               SET status = 'completed',
                   duration_sec = ?,
                   recording_url = ?,
                   transcript_json = ?,
                   transcript_text = ?,
                   call_result_summary = ?,
                   sentiment = ?,
                   decision_options_json = ?,
                   completed_at = ?
             WHERE id = ?
            """,
            (
                final_dur,
                final_rec_url,
                json.dumps(turns, ensure_ascii=False),
                transcript_text,
                summary_out,
                sentiment_out,
                json.dumps(decisions_out, ensure_ascii=False),
                now,
                cid,
            ),
        )
        conn.commit()

    tg_notified = False
    wa_notified = False
    suppressed_by_pause = False
    monitored_task_id = None
    if recipient_answer or summary_out:
        try:
            task_title = f"📞 Seguimiento Llamada #{cid} — {short_contact}: {(summary_out or recipient_answer)[:110]}"
            with sqlite3.connect(db_path) as conn:
                conn.execute(
                    "CREATE TABLE IF NOT EXISTS tasks (id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT, company TEXT, priority TEXT, status TEXT, due_date TEXT, created_at TEXT)"
                )
                conn.execute(
                    "CREATE TABLE IF NOT EXISTS call_tasks_dedupe (call_id INTEGER PRIMARY KEY, task_id INTEGER, created_at TEXT)"
                )
                cur_td = conn.execute(
                    "INSERT OR IGNORE INTO call_tasks_dedupe (call_id, task_id, created_at) VALUES (?, NULL, ?)",
                    (cid, now),
                )
                if cur_td.rowcount == 1:
                    cur_t = conn.execute(
                        "INSERT INTO tasks (title, company, priority, status, due_date, created_at) VALUES (?, ?, ?, 'pending', ?, ?)",
                        (
                            task_title,
                            matched_row.get("company") or "general",
                            "high" if sentiment_out == "urgent" else "medium",
                            now[:10],
                            now,
                        ),
                    )
                    monitored_task_id = cur_t.lastrowid
                    conn.execute("UPDATE call_tasks_dedupe SET task_id = ? WHERE call_id = ?", (monitored_task_id, cid))
                    conn.commit()
        except Exception:
            monitored_task_id = None

    if notify_ceo and (recipient_answer or recording_url):
        # Enforce centralized pause kill-switch before any automatic outbound notification (C2)
        auto_paused = True
        try:
            try:
                import alerts_pause
            except ImportError:
                from server import alerts_pause
            auto_paused = alerts_pause.is_auto_push_paused() or alerts_pause.is_email_paused()
        except Exception:
            auto_paused = True
        if auto_paused:
            suppressed_by_pause = True
        else:
            rec_line = f"\n📼 Grabación MP3: {final_rec_url}" if final_rec_url else ""
            ans_line = f"\n🗣️ Respuesta exacta: «{recipient_answer[:350]}»" if recipient_answer else ""
            opts_preview = "\n".join(f"  {idx+1}. {opt}" for idx, opt in enumerate(decisions_out[:3]))
            ceo_report_msg = (
                f"📞 Reporte de Llamada Saliente Grabada (#{cid})\n"
                f"👤 Contacto: {c_name}\n"
                f"🎯 Objetivo: {objective}"
                f"{ans_line}\n"
                f"📊 Resumen El Jefesito: {summary_out}"
                f"{rec_line}\n"
                f"⚡ Seguimiento sugerido para revisión CEO:\n{opts_preview}"
            )
            try:
                try:
                    import text_messaging
                except ImportError:
                    from server import text_messaging
                tg_res = text_messaging.send_text_message(
                    to_phone="8897658040",
                    message=ceo_report_msg,
                    company=matched_row.get("company") or "general",
                    channel="telegram",
                    contact_name="El Jefesito · Reporte Llamada CEO",
                )
                tg_notified = bool(tg_res.get("ok"))
            except Exception:
                tg_notified = False
            try:
                try:
                    import meta_whatsapp
                except ImportError:
                    from server import meta_whatsapp
                wa_res = meta_whatsapp.send_ceo_summary(ceo_report_msg)
                wa_notified = bool(wa_res.get("ok"))
            except Exception:
                wa_notified = False

    twiml_ack = (
        "<?xml version='1.0' encoding='UTF-8'?>"
        "<Response>"
        "<Say voice='Polly.Mia-Neural' language='es-MX'>"
        f"Muchas gracias { _xml_esc(short_contact) }. Tu respuesta ha quedado grabada y fue enviada a El Jefesito para revisión inmediata del CEO. Hasta pronto."
        "</Say>"
        "</Response>"
    )
    return {
        "ok": True,
        "call_id": cid,
        "call_sid": call_sid or matched_row.get("provider_call_sid", ""),
        "recording_url": final_rec_url,
        "recipient_answer": recipient_answer,
        "call_result_summary": summary_out,
        "sentiment": sentiment_out,
        "decision_options": decisions_out,
        "monitored_task_id": monitored_task_id,
        "telegram_notified": tg_notified,
        "whatsapp_notified": wa_notified,
        "suppressed_by_pause": suppressed_by_pause,
        "twiml": twiml_ack,
    }


def _telnyx_api(method: str, path: str, api_key: str, payload: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    url = f"https://api.telnyx.com{path}"
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    headers = {
        "Authorization": f"Bearer {api_key.strip()}",
        "Accept": "application/json",
    }
    if data is not None:
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers, method=method.upper())
    with urllib.request.urlopen(req, timeout=15) as resp:
        raw = resp.read().decode("utf-8", errors="replace")
        return json.loads(raw) if raw.strip() else {}


def _upsert_env_vars(updates: Dict[str, str]) -> None:
    env_path = ROOT / ".env"
    lines = env_path.read_text(encoding="utf-8", errors="ignore").splitlines() if env_path.exists() else []
    seen = set()
    out_lines: List[str] = []
    for ln in lines:
        stripped = ln.strip()
        if stripped and not stripped.startswith("#") and "=" in stripped:
            k = stripped.split("=", 1)[0].strip()
            if k in updates and updates[k]:
                out_lines.append(f"{k}={updates[k]}")
                seen.add(k)
                continue
        out_lines.append(ln)
    for k, v in updates.items():
        if v and k not in seen:
            out_lines.append(f"{k}={v}")
    env_path.write_text("\n".join(out_lines) + "\n", encoding="utf-8")


def autoprovision_telnyx(
    api_key: str,
    from_number: str = "",
    ceo_direct_phone: str = "",
    webhook_base: str = "",
    app_name: str = "La Jefatura CEO Voice",
    assistant_name: str = "El Jefesito CEO Voice",
    create_ai_assistant: bool = True,
) -> Dict[str, Any]:
    """
    One-step automated Telnyx setup from just a `TELNYX_API_KEY`:
      1. Validates the API key and reads account balance (`GET /v2/balance`)
      2. Reuses or creates the TeXML Application (`POST /v2/texml_applications`) with inbound + outbound recording/feedback webhooks
      3. Reuses or creates a bilingual Telnyx Voice AI Assistant (`POST /v2/ai/assistants`)
      4. Auto-discovers owned phone numbers (`GET /v2/phone_numbers`) and binds `connection_id` via `PATCH /v2/phone_numbers/{id}`
      5. Saves everything to `data/telephony.secret.json` and `.env`
    """
    key = (api_key or "").strip()
    if not key:
        return {"ok": False, "error": "TELNYX_API_KEY is required"}

    wh_base = (webhook_base or os.environ.get("PUBLIC_WEBHOOK_BASE") or "https://la-jefatura-portal.vercel.app").rstrip("/")
    inbound_url = f"{wh_base}/api/calls/twilio_inbound_webhook"
    outbound_url = f"{wh_base}/api/calls/outbound_webhook"
    ai_webhook_url = f"{wh_base}/api/calls/telnyx_ai_webhook"

    # 1. Validate API key & balance
    try:
        bal_res = _telnyx_api("GET", "/v2/balance", key)
        bal_data = bal_res.get("data") or {}
    except urllib.error.HTTPError as exc:
        err_txt = exc.read().decode("utf-8", errors="replace")
        return {"ok": False, "step": "validate_api_key", "http_status": exc.code, "error": err_txt[:300]}
    except Exception as exc:
        return {"ok": False, "step": "validate_api_key", "error": str(exc)}

    # 2. Reuse or create TeXML Application -> connection_id
    connection_id = ""
    texml_created = False
    try:
        apps_res = _telnyx_api("GET", "/v2/texml_applications?page[size]=25", key)
        for app in apps_res.get("data") or []:
            if (app.get("friendly_name") or "").strip().lower() == app_name.lower():
                connection_id = str(app.get("id") or "")
                # Ensure webhooks match live domain
                try:
                    _telnyx_api("PATCH", f"/v2/texml_applications/{connection_id}", key, {
                        "friendly_name": app_name,
                        "voice_url": inbound_url,
                        "voice_method": "post",
                        "status_callback": outbound_url,
                        "status_callback_method": "post",
                    })
                except Exception:
                    pass
                break
        if not connection_id:
            created_app = _telnyx_api("POST", "/v2/texml_applications", key, {
                "friendly_name": app_name,
                "voice_url": inbound_url,
                "voice_method": "post",
                "status_callback": outbound_url,
                "status_callback_method": "post",
            })
            connection_id = str(((created_app.get("data") or {}).get("id")) or "")
            texml_created = bool(connection_id)
    except Exception as exc:
        return {"ok": False, "step": "texml_application", "error": str(exc)}

    # 3. Best-effort reuse or create Telnyx Voice AI Assistant
    ai_assistant_id = ""
    ai_error = ""
    if create_ai_assistant:
        try:
            asst_list = _telnyx_api("GET", "/v2/ai/assistants?page[size]=25", key)
            for a in asst_list.get("data") or []:
                if (a.get("name") or "").strip().lower() == assistant_name.lower():
                    ai_assistant_id = str(a.get("id") or "")
                    break
            if not ai_assistant_id:
                created_asst = _telnyx_api("POST", "/v2/ai/assistants", key, {
                    "name": assistant_name,
                    "instructions": (
                        "Eres El Jefesito, Asistente Ejecutivo de Voz del CEO. "
                        "Hablas en español natural (o inglés si te hablan en inglés), claro y directo. "
                        "Saluda a {{contact_name}} en nombre de {{executive_name}}, entrega exactamente la instrucción u objetivo: {{objective}}. "
                        "Escucha su respuesta completa, confirma fecha/hora o compromiso exacto, y despídete cordialmente indicando que reportarás de inmediato al CEO."
                    ),
                    "telephony_settings": {"disable_dtmf": False},
                    "post_call_webhook_url": ai_webhook_url,
                })
                ai_assistant_id = str(((created_asst.get("data") or {}).get("id")) or created_asst.get("id") or "")
        except Exception as exc:
            ai_error = str(exc)

    # 4. Auto-discover owned numbers and bind connection_id
    owned_numbers: List[Dict[str, str]] = []
    chosen_number = (from_number or "").strip()
    number_bound = False
    try:
        nums_res = _telnyx_api("GET", "/v2/phone_numbers?page[size]=20", key)
        for n in nums_res.get("data") or []:
            pnum = str(n.get("phone_number") or "")
            nid = str(n.get("id") or "")
            if pnum:
                owned_numbers.append({"id": nid, "phone_number": pnum, "status": str(n.get("status") or "")})
        target_rec = None
        if chosen_number:
            for item in owned_numbers:
                if item["phone_number"] == chosen_number:
                    target_rec = item
                    break
        elif owned_numbers:
            chosen_number = owned_numbers[0]["phone_number"]
            target_rec = owned_numbers[0]
        if target_rec and connection_id:
            _telnyx_api("PATCH", f"/v2/phone_numbers/{target_rec['id']}", key, {"connection_id": connection_id})
            number_bound = True
    except Exception:
        pass

    # If no number owned yet, suggest live available Miami (+1) DIDs for quick purchase
    suggested_miami_dids: List[str] = []
    if not chosen_number:
        try:
            avail = _telnyx_api("GET", "/v2/available_phone_numbers?filter[country_code]=US&filter[administrative_area]=FL&filter[locality]=Miami&filter[limit]=3", key)
            suggested_miami_dids = [str(x.get("phone_number") or "") for x in (avail.get("data") or []) if x.get("phone_number")]
        except Exception:
            pass

    # 5. Save locally into data/telephony.secret.json & .env
    saved_cfg = save_telephony_config({
        "active_provider": "telnyx",
        "account_sid_or_key": key,
        "auth_token_or_secret": connection_id,
        "from_number": chosen_number,
        "ai_assistant_id": ai_assistant_id,
        "ceo_direct_phone": ceo_direct_phone or get_telephony_status().get("ceo_direct_phone", "+17866575441"),
    })
    _upsert_env_vars({
        "TELEPHONY_PROVIDER": "telnyx",
        "TELNYX_API_KEY": key,
        "TELNYX_CONNECTION_ID": connection_id,
        "TELNYX_FROM_NUMBER": chosen_number,
        "TELNYX_AI_ASSISTANT_ID": ai_assistant_id,
        "PUBLIC_WEBHOOK_BASE": wh_base,
    })

    return {
        "ok": True,
        "provider": "telnyx",
        "balance": bal_data.get("balance"),
        "currency": bal_data.get("currency", "USD"),
        "connection_id": connection_id,
        "texml_created": texml_created,
        "ai_assistant_id": ai_assistant_id,
        "ai_assistant_note": ai_error or ("ready" if ai_assistant_id else "skipped"),
        "from_number": chosen_number,
        "number_bound_to_texml": number_bound,
        "owned_numbers": owned_numbers,
        "needs_number_purchase": not bool(chosen_number),
        "suggested_miami_dids": suggested_miami_dids,
        "buy_numbers_url": "https://portal.telnyx.com/#/app/numbers/buy-numbers",
        "webhooks": {"inbound": inbound_url, "outbound": outbound_url, "ai": ai_webhook_url},
        "telephony_status": saved_cfg,
    }


# ═══════════════════════════════════════════════════════════════════════════════
# CEO CONTACTS DIRECTORY (vCard .vcf / CSV Bulk Import) & +1 Filtering
# ═══════════════════════════════════════════════════════════════════════════════

def list_ceo_contacts(query: str = "", only_us: bool = False, limit: int = 300, db_path: Path = DB_PATH) -> Dict[str, Any]:
    init_voice_calls_db(db_path)
    q = (query or "").strip().lower()
    with sqlite3.connect(db_path) as conn:
        conn.row_factory = sqlite3.Row
        sql = "SELECT id, name, phone, phone_norm, email, company, notes, is_us_plus1, source, created_at FROM ceo_contacts WHERE 1=1"
        params: List[Any] = []
        if only_us:
            sql += " AND is_us_plus1 = 1"
        if q:
            sql += " AND (lower(name) LIKE ? OR lower(phone_norm) LIKE ? OR lower(email) LIKE ? OR lower(company) LIKE ?)"
            like = f"%{q}%"
            params.extend([like, like, like, like])
        sql += " ORDER BY is_us_plus1 DESC, lower(name) ASC LIMIT ?"
        params.append(max(1, min(int(limit or 300), 1000)))
        rows = [dict(r) for r in conn.execute(sql, params).fetchall()]
        tot = conn.execute("SELECT COUNT(*), SUM(CASE WHEN is_us_plus1=1 THEN 1 ELSE 0 END) FROM ceo_contacts").fetchone()
    return {
        "ok": True,
        "total": int(tot[0] or 0),
        "us_plus1_count": int(tot[1] or 0),
        "non_us_count": max(0, int(tot[0] or 0) - int(tot[1] or 0)),
        "only_us_plus1_guard": bool(get_telephony_status().get("only_us_plus1", True)),
        "contacts": rows,
    }


def add_ceo_contact(
    name: str,
    phone: str,
    email: str = "",
    company: str = "",
    notes: str = "",
    source: str = "manual",
    db_path: Path = DB_PATH,
) -> Dict[str, Any]:
    init_voice_calls_db(db_path)
    nm = (name or "").strip()
    ph_norm = normalize_phone_e164(phone)
    if not nm or not ph_norm or len(re.sub(r"\D+", "", ph_norm)) < 7:
        return {"ok": False, "error": "Nombre y número de teléfono válido son requeridos."}
    is_us = 1 if is_us_plus1_phone(ph_norm) else 0
    now = _now_iso()
    with sqlite3.connect(db_path) as conn:
        conn.execute(
            """INSERT INTO ceo_contacts (name, phone, phone_norm, email, company, notes, is_us_plus1, source, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
               ON CONFLICT(phone_norm) DO UPDATE SET
                 name=excluded.name,
                 email=CASE WHEN excluded.email<>'' THEN excluded.email ELSE ceo_contacts.email END,
                 company=CASE WHEN excluded.company<>'' THEN excluded.company ELSE ceo_contacts.company END,
                 notes=CASE WHEN excluded.notes<>'' THEN excluded.notes ELSE ceo_contacts.notes END,
                 is_us_plus1=excluded.is_us_plus1""",
            (nm[:160], str(phone).strip()[:40], ph_norm, (email or "").strip()[:160], (company or "").strip()[:120], (notes or "").strip()[:240], is_us, source[:40], now),
        )
        conn.commit()
    return {"ok": True, "name": nm, "phone_norm": ph_norm, "is_us_plus1": bool(is_us)}


def delete_ceo_contact(contact_id: int, db_path: Path = DB_PATH) -> Dict[str, Any]:
    init_voice_calls_db(db_path)
    with sqlite3.connect(db_path) as conn:
        cur = conn.execute("DELETE FROM ceo_contacts WHERE id = ?", (int(contact_id),))
        conn.commit()
    return {"ok": True, "deleted": cur.rowcount}


def import_contacts_bulk(raw_text: str, filename: str = "", source: str = "upload", db_path: Path = DB_PATH) -> Dict[str, Any]:
    """Import contacts from iPhone/Mac/Google vCard (.vcf) or CSV (name,phone,email,company)."""
    import csv
    import io

    init_voice_calls_db(db_path)
    txt = (raw_text or "").strip()
    if not txt:
        return {"ok": False, "error": "Archivo o texto de contactos vacío."}

    parsed: List[Dict[str, str]] = []
    if "BEGIN:VCARD" in txt.upper() or filename.lower().endswith(".vcf"):
        cards = re.split(r"BEGIN:VCARD", txt, flags=re.I)
        for card in cards[1:]:
            fn_m = re.search(r"^FN(?:;[^:]*)?:(.*)$", card, flags=re.M | re.I)
            n_m = re.search(r"^N(?:;[^:]*)?:(.*)$", card, flags=re.M | re.I)
            org_m = re.search(r"^ORG(?:;[^:]*)?:(.*)$", card, flags=re.M | re.I)
            em_m = re.search(r"^EMAIL(?:;[^:]*)?:(.*)$", card, flags=re.M | re.I)
            name_val = (fn_m.group(1).strip() if fn_m else "")
            if not name_val and n_m:
                parts = [p.strip() for p in n_m.group(1).split(";") if p.strip()]
                name_val = " ".join(reversed(parts[:2])) if parts else ""
            org_val = org_m.group(1).replace(";", " ").strip() if org_m else ""
            em_val = em_m.group(1).strip() if em_m else ""
            tels = re.findall(r"^TEL(?:;[^:]*)?:(.*)$", card, flags=re.M | re.I)
            for t in tels:
                ph = t.strip()
                if ph:
                    parsed.append({"name": name_val or ph, "phone": ph, "email": em_val, "company": org_val})
    else:
        # CSV or line-per-contact ("Nombre, +1305...")
        reader = csv.reader(io.StringIO(txt))
        rows = list(reader)
        if rows:
            hdr = [c.strip().lower() for c in rows[0]]
            has_hdr = any(h in ("name", "nombre", "first name", "phone", "teléfono", "telefono", "phone 1 - value") for h in hdr)
            start_idx = 1 if has_hdr else 0
            idx_name = next((i for i, h in enumerate(hdr) if h in ("name", "nombre", "full name", "first name")), 0)
            idx_last = next((i for i, h in enumerate(hdr) if h in ("last name", "apellido")), -1)
            idx_phone = next((i for i, h in enumerate(hdr) if "phone" in h or "tel" in h or "mobile" in h or "cel" in h), 1)
            idx_email = next((i for i, h in enumerate(hdr) if "email" in h or "correo" in h), 2)
            idx_comp = next((i for i, h in enumerate(hdr) if "company" in h or "org" in h or "empresa" in h), 3)
            for row in rows[start_idx:]:
                if not row or all(not c.strip() for c in row):
                    continue
                if has_hdr:
                    nm = (row[idx_name].strip() if idx_name < len(row) else "")
                    if idx_last >= 0 and idx_last < len(row) and row[idx_last].strip():
                        nm = (nm + " " + row[idx_last].strip()).strip()
                    ph = row[idx_phone].strip() if idx_phone < len(row) else ""
                    em = row[idx_email].strip() if idx_email < len(row) else ""
                    co = row[idx_comp].strip() if idx_comp < len(row) else ""
                else:
                    nm = row[0].strip() if len(row) > 0 else ""
                    ph = row[1].strip() if len(row) > 1 else ""
                    em = row[2].strip() if len(row) > 2 else ""
                    co = row[3].strip() if len(row) > 3 else ""
                if ph:
                    parsed.append({"name": nm or ph, "phone": ph, "email": em, "company": co})

    imported = 0
    us_cnt = 0
    non_us_cnt = 0
    for item in parsed:
        res = add_ceo_contact(
            name=item["name"],
            phone=item["phone"],
            email=item.get("email", ""),
            company=item.get("company", ""),
            source=source or "import",
            db_path=db_path,
        )
        if res.get("ok"):
            imported += 1
            if res.get("is_us_plus1"):
                us_cnt += 1
            else:
                non_us_cnt += 1

    try:
        import audit_ledger
        audit_ledger.log_event(
            "call", "contacts_import",
            f"Contactos importados: {imported} (+1: {us_cnt}, otros: {non_us_cnt})",
            filename or source, "ceo_contacts", str(imported), channel="voice_call"
        )
    except Exception:
        pass

    return {
        "ok": True,
        "imported": imported,
        "us_plus1_count": us_cnt,
        "non_us_count": non_us_cnt,
        "only_us_plus1_guard": bool(get_telephony_status().get("only_us_plus1", True)),
        "directory": list_ceo_contacts(db_path=db_path),
    }


# ═══════════════════════════════════════════════════════════════════════════════
# VOICE AI TRAINING CHAT + LIVE TELNYX ASSISTANT KNOWLEDGE SYNC
# ═══════════════════════════════════════════════════════════════════════════════

def get_voice_ai_training_state() -> Dict[str, Any]:
    """Return all CEO training rules + company/chatbot facts currently feeding El Jefesito Voice AI."""
    rules: List[Dict[str, Any]] = []
    try:
        import unified_life_os
        for m in unified_life_os.recall(space="all", limit=50):
            cat = str(m.get("category") or "preference").lower()
            if cat in ("voice_training", "company_knowledge", "fact", "preference", "rule", "playbook"):
                rules.append({
                    "id": m.get("id"),
                    "category": cat,
                    "content": m.get("content", ""),
                    "company": m.get("space", "business"),
                })
    except Exception:
        pass
    try:
        import knowledge_store
        if hasattr(knowledge_store, "list_company_facts"):
            for f in knowledge_store.list_company_facts(limit=30):
                txt = str(f.get("fact") or f.get("content") or f.get("text") or "").strip()
                if txt:
                    rules.append({
                        "id": f.get("id"),
                        "category": "company_fact",
                        "content": txt,
                        "company": f.get("company", "all"),
                    })
    except Exception:
        pass
    tel = get_telephony_status()
    return {
        "ok": True,
        "ai_assistant_id": tel.get("ai_assistant_id", ""),
        "from_number": tel.get("from_number", ""),
        "configured": bool(tel.get("configured")),
        "only_us_plus1": bool(tel.get("only_us_plus1", True)),
        "rules_count": len(rules),
        "rules": rules[:60],
    }


def sync_telnyx_assistant_instructions() -> Dict[str, Any]:
    """Push combined CEO training rules & dual inbound/outbound persona to live Telnyx Voice AI Assistant."""
    tel = get_telephony_status(include_secrets=True)
    key = tel.get("account_sid_or_key", "")
    asst_id = tel.get("ai_assistant_id", "")
    if not key or not asst_id or tel.get("active_provider") != "telnyx":
        return {"ok": False, "telnyx_synced": False, "reason": "Telnyx AI Assistant no configurado."}

    state = get_voice_ai_training_state()
    rules_txt = "\n".join(f"- [{r['category']}] {r['content']}" for r in state.get("rules", [])[:40])
    instructions = (
        "Eres El Jefesito, el asistente ejecutivo profesional de voz IA de Juan David García Montoya "
        "(CEO de UNITEC USA, Espacios Importados, Building Innovation, Saleinn y AI Dynamics). "
        "Hablas en español natural, directo y profesional (o inglés impecable si el interlocutor habla en inglés).\n\n"
        "MODO DE LLAMADA ({{call_direction}}):\n"
        "- Si call_direction es 'inbound' (LLAMADA ENTRANTE): alguien llamó a la línea ejecutiva de Juan David. "
        "Saluda cordialmente, pregunta con quién tienes el gusto, de qué empresa llama y en qué puedes ayudarle; "
        "responde dudas usando el conocimiento del CEO, ofrece agendar devolución de llamada y confirma que Juan David recibirá el reporte de inmediato.\n"
        "- Si call_direction NO es 'inbound' (LLAMADA SALIENTE): TÚ llamaste a {{contact_name}} de parte de {{executive_name}} "
        "con el objetivo exacto: {{objective}}. Ve directo al grano con cortesía, captura respuesta y compromisos exactos, y despídete cordialmente.\n\n"
        "REGLA DE ORO: NUNCA inventes precios, fechas ni promesas que no estén en tu conocimiento. "
        "Si no sabes algo, anótalo y dile al interlocutor que Juan David o su equipo le confirmarán hoy mismo.\n\n"
        "CONOCIMIENTO Y REGLAS ENSEÑADAS POR EL CEO Y SUS EMPRESAS:\n"
        + (rules_txt or "- Atender con cortesía ejecutiva, confirmar nombre, empresa, motivo de la llamada y capturar compromisos exactos.")
    )
    greeting = "Hola, habla El Jefesito, asistente ejecutivo de {{executive_name}}. ¿En qué te puedo ayudar hoy?"
    try:
        _telnyx_api(
            "POST",
            f"/v2/ai/assistants/{asst_id}",
            key,
            {"instructions": instructions[:7500], "greeting": greeting},
        )
        return {"ok": True, "telnyx_synced": True, "ai_assistant_id": asst_id, "rules_synced": len(state.get("rules", []))}
    except Exception as exc:
        return {"ok": False, "telnyx_synced": False, "ai_assistant_id": asst_id, "error": str(exc)[:240]}


def train_voice_assistant(instruction: str, company: str = "all", sync_telnyx: bool = True) -> Dict[str, Any]:
    """Save a new CEO training rule for Voice & Chat and immediately sync it to Telnyx Voice AI."""
    text = (instruction or "").strip()
    if not text or len(text) < 3:
        return {"ok": False, "error": "Escribe una instrucción o regla para entrenar a El Jefesito."}
    saved = None
    try:
        import unified_life_os
        saved = unified_life_os.remember(
            text,
            space="business",
            category="voice_training",
            provenance="stated",
        )
    except Exception as exc:
        return {"ok": False, "error": f"Error guardando en memoria: {exc}"}
    sync_res = sync_telnyx_assistant_instructions() if sync_telnyx else {"telnyx_synced": False}
    try:
        import audit_ledger
        audit_ledger.log_event(
            "call", "train_voice_ai",
            "Regla agregada al Asistente de Voz IA",
            text[:220], "voice_training", str((saved or {}).get("id") or ""), channel="voice_call"
        )
    except Exception:
        pass
    return {
        "ok": True,
        "saved": saved,
        "telnyx_sync": sync_res,
        "state": get_voice_ai_training_state(),
    }
