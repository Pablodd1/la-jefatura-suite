"""
La Jefatura Suite — Self-Hosted WhatsApp Multi-Device Connector (@whiskeysockets/baileys)
100% Independent of Meta Cloud API / Graph API and Green-API.

Capabilities:
  1. Connects via standard WhatsApp Linked Devices (`scripts/wa_multidevice_bridge.js`)
     using an 8-character Pairing Code or QR Code stored in persistent `data/wa_multidevice_auth/`.
  2. Selectable Chat & Group Watchlist (`wa_watchlist` table in `mc.db`):
     - The CEO chooses which 1:1 contacts or group chats to monitor (`enabled=1`).
     - Supports `auto_draft=1` (pre-drafts reply in CEO voice in `comms_brain`) and
       `auto_task=1` (extracts actionable requests directly into `knowledge_store` tasks).
  3. Incoming Voice-Note Transcription via Gemini (`transcribe_audio_bytes`).
  4. Anti-Ban Human-Paced Outbound Queue (`data/wa_outbound_queue.jsonl`):
     - Simulates human typing presence (`2.2–4.5s`), enforces `18s` minimum cooldown,
       and caps at `12` messages/hour.
     - Returns an explicit `whatsapp_multidevice_not_paired` error if the companion
       device is not currently connected (zero fake sandbox receipts, zero Meta Graph calls).
"""

import base64
import json
import os
import re
import shutil
import sqlite3
import subprocess
import time
import urllib.request

import comms_brain
import knowledge_store

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
_PROD_DIR = "/root/.openclaw/workspace/mission-control"
DB = os.environ.get("MC_DB_PATH") or (
    os.path.join(_PROD_DIR, "mc.db") if os.path.isdir(_PROD_DIR)
    else os.path.join(ROOT, "data", "mc.db")
)
os.makedirs(os.path.dirname(DB), exist_ok=True)

BRIDGE_CFG_FILE = os.path.join(ROOT, "data", "wa_bridge_config.json")
MD_STATE_FILE = os.path.join(ROOT, "data", "wa_multidevice_state.json")
MD_AUTH_DIR = os.path.join(ROOT, "data", "wa_multidevice_auth")
OUTBOX_FILE = os.path.join(ROOT, "data", "wa_outbound_queue.jsonl")

SCHEMA = """
CREATE TABLE IF NOT EXISTS wa_watchlist (
    chat_id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    kind TEXT DEFAULT 'direct',       -- 'direct' | 'group'
    company TEXT DEFAULT 'all',
    enabled INT DEFAULT 1,
    auto_draft INT DEFAULT 1,
    auto_task INT DEFAULT 1,
    notes TEXT DEFAULT '',
    last_msg_ts REAL DEFAULT 0,
    last_msg_preview TEXT DEFAULT '',
    updated_ts REAL
);
CREATE TABLE IF NOT EXISTS wa_webhook_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts REAL,
    chat_id TEXT,
    sender TEXT,
    text TEXT,
    matched_watchlist INT,
    draft_id INT,
    task_id TEXT,
    raw_json TEXT
);
"""

DEFAULT_WATCHLIST = [
    {
        "chat_id": "wa-grp-unitec-logistica",
        "name": "Grupo Dirección & Logística — UNITEC USA / Miami",
        "kind": "group",
        "company": "unitec",
        "enabled": 1,
        "auto_draft": 1,
        "auto_task": 1,
        "notes": "Contenedores WPC/PVC, despachos Miami y leads de Recepcionista IA",
        "last_msg_preview": "",
    },
    {
        "chat_id": "wa-grp-espacios-muelles",
        "name": "Grupo Muelles 1–4 y Planta Pick-In — Espacios Importados",
        "kind": "group",
        "company": "espacios",
        "enabled": 1,
        "auto_draft": 1,
        "auto_task": 1,
        "notes": "Coordinación de Muelles 1-4, Planta Pick-In y despachos Colombia",
        "last_msg_preview": "",
    },
    {
        "chat_id": "wa-grp-building-app",
        "name": "Grupo Producto & Marketing — Building Innovation (BuildingApp.us)",
        "kind": "group",
        "company": "building",
        "enabled": 1,
        "auto_draft": 1,
        "auto_task": 1,
        "notes": "Renders IA, miembros registrados y campañas GA4",
        "last_msg_preview": "",
    },
]

_SCHEMA_DONE = False
_LAST_DB_PATH = None


def _db():
    global _SCHEMA_DONE, _LAST_DB_PATH
    c = sqlite3.connect(DB, timeout=30.0)
    c.execute("PRAGMA busy_timeout=30000")
    if not _SCHEMA_DONE or _LAST_DB_PATH != DB:
        try:
            c.execute("PRAGMA journal_mode=WAL")
        except Exception:
            pass
        c.executescript(SCHEMA)
        _SCHEMA_DONE = True
        _LAST_DB_PATH = DB
    return c


def load_config() -> dict:
    cfg = {
        "provider": "baileys_multidevice",
        "target_phone": os.environ.get("JUAN_WA_PHONE", "17866575441"),
        "anti_ban_min_cooldown_sec": 18,
        "anti_ban_max_per_hour": 12,
    }
    if os.path.isfile(BRIDGE_CFG_FILE):
        try:
            saved = json.load(open(BRIDGE_CFG_FILE, encoding="utf-8"))
            for k, v in saved.items():
                if v is not None and v != "":
                    cfg[k] = v
        except Exception:
            pass
    return cfg


def save_config(payload: dict) -> dict:
    cfg = load_config()
    for k in ("target_phone", "anti_ban_min_cooldown_sec", "anti_ban_max_per_hour"):
        if k in payload and payload[k] is not None and str(payload[k]).strip() != "":
            cfg[k] = payload[k]
    os.makedirs(os.path.dirname(BRIDGE_CFG_FILE), exist_ok=True)
    with open(BRIDGE_CFG_FILE, "w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=2, ensure_ascii=False)
    return get_status()


def _read_md_state() -> dict:
    if os.path.isfile(MD_STATE_FILE):
        try:
            return json.load(open(MD_STATE_FILE, encoding="utf-8"))
        except Exception:
            return {}
    return {}


def is_multidevice_connected() -> bool:
    return _read_md_state().get("connection") == "connected"


def ensure_seeded():
    c = _db()
    c.executescript(SCHEMA)
    wcols = {r[1] for r in c.execute("PRAGMA table_info(wa_webhook_log)")}
    for col, ddl in [
        ("msg_id", "ALTER TABLE wa_webhook_log ADD COLUMN msg_id TEXT DEFAULT ''"),
        ("followup_id", "ALTER TABLE wa_webhook_log ADD COLUMN followup_id TEXT DEFAULT ''"),
    ]:
        if col not in wcols:
            c.execute(ddl)
            c.commit()
    seed_demo = os.environ.get("SEED_DEMO_DATA", "").strip().lower() in ("1", "true", "yes")
    if not seed_demo:
        demo_ids = [item["chat_id"] for item in DEFAULT_WATCHLIST]
        c.execute(f"DELETE FROM wa_watchlist WHERE chat_id IN ({','.join('?' for _ in demo_ids)})", demo_ids)
        c.commit()
    n = c.execute("SELECT COUNT(*) FROM wa_watchlist").fetchone()[0]
    if n == 0 and seed_demo:
        now = time.time()
        for item in DEFAULT_WATCHLIST:
            c.execute(
                "INSERT OR IGNORE INTO wa_watchlist(chat_id,name,kind,company,enabled,auto_draft,auto_task,notes,last_msg_ts,last_msg_preview,updated_ts) "
                "VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                (
                    item["chat_id"], item["name"], item["kind"], item["company"],
                    item["enabled"], item["auto_draft"], item["auto_task"],
                    item["notes"], 0, item["last_msg_preview"], now,
                ),
            )
        c.commit()
    c.close()


def list_watchlist() -> list:
    ensure_seeded()
    c = _db()
    rows = c.execute(
        "SELECT chat_id,name,kind,company,enabled,auto_draft,auto_task,notes,last_msg_ts,last_msg_preview "
        "FROM wa_watchlist ORDER BY kind DESC, updated_ts DESC"
    ).fetchall()
    c.close()
    return [
        {
            "chat_id": r[0],
            "name": r[1],
            "kind": r[2],
            "company": r[3],
            "enabled": bool(r[4]),
            "auto_draft": bool(r[5]),
            "auto_task": bool(r[6]),
            "notes": r[7] or "",
            "last_msg_ts": r[8],
            "last_msg_preview": r[9] or "",
        }
        for r in rows
    ]


def upsert_watchlist(item: dict) -> dict:
    ensure_seeded()
    chat_id = str(item.get("chat_id") or "").strip()
    name = str(item.get("name") or chat_id).strip()
    if not chat_id:
        return {"ok": False, "error": "chat_id required"}
    kind = item.get("kind") if item.get("kind") in ("direct", "group") else (
        "group" if ("@g.us" in chat_id or "grp" in chat_id.lower() or "grupo" in name.lower()) else "direct"
    )
    company = str(item.get("company") or "all")
    enabled = 1 if item.get("enabled", True) else 0
    auto_draft = 1 if item.get("auto_draft", True) else 0
    auto_task = 1 if item.get("auto_task", True) else 0
    notes = str(item.get("notes") or "")
    now = time.time()
    c = _db()
    existing = c.execute("SELECT last_msg_ts, last_msg_preview FROM wa_watchlist WHERE chat_id=?", (chat_id,)).fetchone()
    last_ts = existing[0] if existing else now
    last_prev = item.get("last_msg_preview") or (existing[1] if existing else "")
    c.execute(
        "INSERT OR REPLACE INTO wa_watchlist(chat_id,name,kind,company,enabled,auto_draft,auto_task,notes,last_msg_ts,last_msg_preview,updated_ts) "
        "VALUES(?,?,?,?,?,?,?,?,?,?,?)",
        (chat_id, name, kind, company, enabled, auto_draft, auto_task, notes, last_ts, last_prev, now),
    )
    c.commit()
    c.close()
    return {"ok": True, "watchlist": list_watchlist()}


def delete_watchlist(chat_id: str) -> dict:
    c = _db()
    c.execute("DELETE FROM wa_watchlist WHERE chat_id=?", (chat_id,))
    c.commit()
    c.close()
    return {"ok": True, "watchlist": list_watchlist()}


def verify_webhook(qs: dict) -> tuple[int, str]:
    """Verify Meta/WhatsApp webhook challenge using configured META_WA_VERIFY_TOKEN (fail-closed)."""
    import hmac as _hmac_wh
    expected = (os.environ.get("META_WA_VERIFY_TOKEN") or "").strip()
    mode = (qs.get("hub.mode") or [""])[0]
    token = (qs.get("hub.verify_token") or [""])[0]
    challenge = (qs.get("hub.challenge") or [""])[0]
    if expected and mode == "subscribe" and token and _hmac_wh.compare_digest(token, expected):
        return 200, str(challenge)
    return 403, "forbidden"


def _match_watched_chat(chat_id: str, sender_name: str = "") -> dict | None:
    ensure_seeded()
    c = _db()
    row = c.execute(
        "SELECT chat_id,name,kind,company,enabled,auto_draft,auto_task FROM wa_watchlist WHERE chat_id=?",
        (chat_id,),
    ).fetchone()
    if not row and sender_name:
        row = c.execute(
            "SELECT chat_id,name,kind,company,enabled,auto_draft,auto_task FROM wa_watchlist WHERE LOWER(name) LIKE ?",
            (f"%{sender_name.lower()[:24]}%",),
        ).fetchone()
    c.close()
    if not row:
        return None
    return {
        "chat_id": row[0],
        "name": row[1],
        "kind": row[2],
        "company": row[3],
        "enabled": bool(row[4]),
        "auto_draft": bool(row[5]),
        "auto_task": bool(row[6]),
    }


def _should_extract_task(text: str) -> bool:
    t = (text or "").lower()
    return bool(re.search(
        r"\b(necesitamos|por favor|please|urgente|aprobar|autoriza|confirmar|reagendar|enviar|firmar|pendiente|hoy|mañana|jueves|viernes|factura|contrato|cotizaci[oó]n|muelle|contenedor)\b|\?",
        t,
    ))


def ingest_message(chat_id: str, sender: str, text: str, kind: str = "direct",
                   company: str = "all", force_monitor: bool = False, raw_payload: dict | None = None) -> dict:
    """Processes an incoming WhatsApp 1:1 or Group message from the Baileys Multi-Device bridge."""
    ensure_seeded()
    watch = _match_watched_chat(chat_id, sender)
    if not watch and force_monitor:
        upsert_watchlist({
            "chat_id": chat_id,
            "name": sender or chat_id,
            "kind": kind,
            "company": company,
            "enabled": True,
            "auto_draft": True,
            "auto_task": True,
            "last_msg_preview": text[:140],
        })
        watch = _match_watched_chat(chat_id, sender)

    now = time.time()
    matched = bool(watch and watch.get("enabled"))
    draft_id = None
    task_id = None
    followup_id = None
    errors = []
    raw_msg_id = str((raw_payload or {}).get("id") or (raw_payload or {}).get("message_id") or "").strip()
    if raw_msg_id:
        c_chk = _db()
        try:
            prev = c_chk.execute(
                "SELECT matched_watchlist, draft_id, task_id, followup_id FROM wa_webhook_log WHERE chat_id=? AND msg_id=? LIMIT 1",
                (chat_id, raw_msg_id),
            ).fetchone()
            if prev:
                return {
                    "ok": True,
                    "duplicate": True,
                    "monitored": bool(prev[0]),
                    "chat_id": watch["chat_id"] if watch else chat_id,
                    "chat_name": watch["name"] if watch else sender,
                    "kind": watch["kind"] if watch else kind,
                    "draft_id": prev[1],
                    "task_id": prev[2] or None,
                    "followup_id": prev[3] or None,
                }
        finally:
            c_chk.close()

    if matched:
        co = watch.get("company") or company or "all"
        contact_label = f"{watch['name']} ({sender})" if watch["kind"] == "group" and sender and sender not in watch["name"] else watch["name"]
        thread_id = f"wa-{re.sub(r'[^a-zA-Z0-9_-]', '', chat_id)[:32]}"
        verified_wa_id = str(watch["chat_id"] or chat_id).strip()
        comms_brain.ingest("whatsapp", "in", contact_label, text, thread_id=thread_id, auto_flag=True)

        ai_extracted = {}
        try:
            try:
                import llm_router
            except ImportError:
                from server import llm_router
            va_prompt = (
                "Eres El Jefecito, Asistente Virtual Ejecutivo de Juan David García. "
                "Analiza este mensaje de WhatsApp de un grupo/chat autorizado y responde JSON estricto:\n"
                f"Chat: {watch['name']} ({watch['kind']})\nRemitente: {sender}\nMensaje: {text}\n\n"
                '{"reply_draft": "respuesta corta y profesional en español lista para enviar al grupo/chat", '
                '"has_job": true, "job_title": "tarea concreta asignada o requerida", '
                '"assignee": "responsable (ej. Equipo Logística / Carlos / CEO)", '
                '"due_date": "YYYY-MM-DD", '
                '"followup_what": "qué se debe dar seguimiento después"}'
            )
            ai_txt = llm_router.generate_text(prompt=va_prompt, max_tokens=320)
            if isinstance(ai_txt, str) and ai_txt.strip():
                raw_j = ai_txt.strip()
                if "```" in raw_j:
                    raw_j = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw_j, flags=re.S).strip()
                m_j = re.search(r"\{.*\}", raw_j, flags=re.S)
                ai_extracted = json.loads(m_j.group(0) if m_j else raw_j)
        except Exception:
            ai_extracted = {}

        if watch.get("auto_draft"):
            dr = comms_brain.create_draft(thread_id, channel="whatsapp", tenant="default", destination_id=verified_wa_id)
            draft_id = dr.get("draft_id")
            if draft_id and ai_extracted.get("reply_draft"):
                try:
                    comms_brain.revise(int(draft_id), str(ai_extracted["reply_draft"]).strip(), actor="el_jefesito_va", reason="whatsapp_group_va")
                except Exception as exc:
                    errors.append(f"draft_revise:{exc}")

        if watch.get("auto_task") and (ai_extracted.get("has_job") or _should_extract_task(text)):
            short_txt = str(ai_extracted.get("job_title") or text).strip().replace("\n", " ")
            if len(short_txt) > 95:
                short_txt = short_txt[:92] + "..."
            prefix = "[WA Grupo]" if watch["kind"] == "group" else "[WA Directo]"
            assignee = str(ai_extracted.get("assignee") or "CEO / Equipo").strip()
            due_dt = str(ai_extracted.get("due_date") or time.strftime("%Y-%m-%d")).strip()
            try:
                tk = knowledge_store.add_task(
                    title=f"{prefix} {watch['name'].split('·')[0].strip()}: {short_txt}",
                    company=co,
                    owner=assignee,
                    due=due_dt,
                    severity="high",
                    source="whatsapp",
                    notes=f"Capturado de WhatsApp ({sender}): {text[:240]}",
                )
                task_id = tk.get("id")
            except Exception as exc:
                errors.append(f"task_create:{exc}")
            fw_what = str(ai_extracted.get("followup_what") or f"Confirmar cierre de: {short_txt}").strip()
            try:
                import ceo_action_brain
                fw = ceo_action_brain.add_followup(
                    who=assignee,
                    what=f"[WhatsApp {watch['name'].split('—')[0].strip()}] {fw_what}",
                    deadline=due_dt,
                    company=co,
                    notes=f"whatsapp_chat_id={verified_wa_id};task_id={task_id or ''}",
                )
                followup_id = fw.get("followup_id")
            except Exception as exc:
                errors.append(f"followup_create:{exc}")

        c = _db()
        c.execute(
            "UPDATE wa_watchlist SET last_msg_ts=?, last_msg_preview=?, updated_ts=? WHERE chat_id=?",
            (now, text[:160], now, watch["chat_id"]),
        )
        c.commit()
        c.close()
        # Mirror into text_messages so the Messages Hub shows real WhatsApp chats/groups with editable drafts
        try:
            import text_messaging
            tm_c = text_messaging._db()
            tm_c.execute(
                """INSERT INTO text_messages
                   (company, channel, direction, contact_name, contact_phone, chat_type,
                    message_text, ai_draft_reply, linked_task_id, linked_task_title, status, ts)
                   VALUES (?, 'whatsapp', 'in', ?, ?, ?, ?, ?, ?, '', 'draft_ready', ?)""",
                (
                    co,
                    contact_label[:160],
                    verified_wa_id,
                    watch["kind"],
                    text[:1200],
                    str(ai_extracted.get("reply_draft") or f"Recibido en {watch['name']}. Confirmo seguimiento hoy.").strip()[:1200],
                    str(task_id or ""),
                    now,
                ),
            )
            tm_c.commit()
            tm_c.close()
        except Exception as exc:
            errors.append(f"text_mirror:{exc}")

    c = _db()
    c.execute(
        "INSERT INTO wa_webhook_log(ts,chat_id,sender,text,matched_watchlist,draft_id,task_id,raw_json,msg_id,followup_id) "
        "VALUES(?,?,?,?,?,?,?,?,?,?)",
        (now, chat_id, sender, text, int(matched), draft_id, task_id or "", json.dumps(raw_payload or {}, ensure_ascii=False)[:1000], raw_msg_id, followup_id or ""),
    )
    c.commit()
    c.close()

    staff_reply_match = None
    if (text or "").strip():
        try:
            try:
                import spark_followup_engine
            except ImportError:
                from server import spark_followup_engine
            staff_reply_match = spark_followup_engine.record_staff_reply(
                sender=sender,
                contact_id=chat_id,
                message_text=text,
                channel="whatsapp",
                company=company,
            )
        except Exception:
            staff_reply_match = None

    out = {
        "ok": True,
        "monitored": matched,
        "chat_id": watch["chat_id"] if watch else chat_id,
        "chat_name": watch["name"] if watch else sender,
        "kind": watch["kind"] if watch else kind,
        "draft_id": draft_id,
        "task_id": task_id,
        "followup_id": followup_id,
        "staff_reply_match": staff_reply_match,
    }
    if errors:
        out["errors"] = errors
    return out


def transcribe_audio_bytes(
    audio_bytes: bytes,
    mime_type: str = "audio/ogg",
    lang: str = "es",
    timeout: float = 20.0,
) -> dict:
    """Transcribe WhatsApp/Telegram voice note bytes via Gemini inlineData (shared helper)."""
    if not audio_bytes:
        return {"ok": False, "transcript": "", "error": "empty_audio"}
    clean_b64 = base64.b64encode(audio_bytes).decode("ascii")
    api_key = ""
    models = ["gemini-3.1-flash-lite", "gemini-3-flash-preview", "gemini-flash-latest"]
    try:
        import llm_router
        api_key = llm_router._load_env_var("GEMINI_API_KEY", "")
        models = llm_router._gemini_models(prefer_pro=False) or models
    except Exception:
        api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key:
        return {"ok": False, "transcript": "", "error": "gemini_api_key_missing"}

    lang_lbl = "English" if str(lang).lower().startswith("en") else "Spanish"
    prompt = (
        f"Transcribe this executive voice note accurately in {lang_lbl}. "
        "Return ONLY the clean verbatim transcript text with proper punctuation, no extra commentary."
    )
    clean_mime = (mime_type or "audio/ogg").split(";", 1)[0].strip() or "audio/ogg"
    errors = []
    for model in models:
        payload = {
            "contents": [{
                "role": "user",
                "parts": [
                    {"text": prompt},
                    {"inlineData": {"mimeType": clean_mime, "data": clean_b64}},
                ],
            }],
            "generationConfig": {"temperature": 0.0, "maxOutputTokens": 512},
        }
        try:
            try:
                from server import llm_router as _lr
            except ImportError:
                import llm_router as _lr
            data, _ep, err = _lr.post_gemini_generate_content(
                model=model,
                payload=payload,
                api_key=api_key,
                timeout=timeout,
            )
            if err or not data:
                errors.append(err or f"{model}: empty")
                continue
        except Exception:
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
            req = urllib.request.Request(
                url,
                data=json.dumps(payload).encode("utf-8"),
                headers={"Content-Type": "application/json", "x-goog-api-key": api_key},
                method="POST",
            )
            try:
                with urllib.request.urlopen(req, timeout=timeout) as resp:
                    data = json.loads(resp.read().decode("utf-8", errors="replace"))
            except Exception as exc:
                errors.append(f"{model}: {type(exc).__name__}: {exc}")
                continue

        cands = data.get("candidates") or []
        parts = (cands[0].get("content", {}).get("parts") or []) if cands else []
        txt = "".join(
            p.get("text", "") for p in parts if isinstance(p, dict) and not p.get("thought") and p.get("text")
        ).strip()
        if not txt and parts:
            txt = "".join(p.get("text", "") for p in parts if isinstance(p, dict) and p.get("text")).strip()
        if txt:
            return {"ok": True, "transcript": txt, "model": model, "error": None}
        errors.append(f"{model}: empty")
    return {"ok": False, "transcript": "", "error": " | ".join(errors[-2:]) if errors else "transcription_failed"}


def handle_webhook_payload(payload: dict) -> dict:
    """
    Processes incoming events from `scripts/wa_multidevice_bridge.js` (`chat_id`, `text`, `audio_base64`)
    as well as structured message arrays with inline `audio_base64` (zero Meta Graph API calls).
    """
    results = []
    if payload.get("chat_id") or payload.get("text") or payload.get("audio_base64"):
        body_text = str(payload.get("text") or "").strip()
        transcript_meta = None
        if payload.get("audio_base64") and not body_text:
            try:
                raw_b64 = str(payload.get("audio_base64") or "").strip()
                if raw_b64.startswith("data:") and "," in raw_b64:
                    raw_b64 = raw_b64.split(",", 1)[1]
                audio_bytes = base64.b64decode(raw_b64)
                transcript_meta = transcribe_audio_bytes(
                    audio_bytes,
                    mime_type=str(payload.get("mime_type") or "audio/ogg"),
                    lang=str(payload.get("lang") or "es"),
                )
                if transcript_meta.get("ok") and transcript_meta.get("transcript"):
                    body_text = f"[Nota de Voz WhatsApp transcrita]: {transcript_meta['transcript']}"
                else:
                    body_text = "[Nota de Voz WhatsApp recibida]"
            except Exception:
                body_text = "[Nota de Voz WhatsApp recibida]"
        res = ingest_message(
            chat_id=str(payload.get("chat_id") or payload.get("from") or "+1-305-000-0000"),
            sender=str(payload.get("sender") or payload.get("name") or payload.get("chat_id") or "Contacto WhatsApp"),
            text=body_text,
            kind=str(payload.get("kind") or "direct"),
            company=str(payload.get("company") or "all"),
            force_monitor=bool(payload.get("force_monitor", False)),
            raw_payload=payload,
        )
        if transcript_meta is not None:
            res["voice_transcription"] = transcript_meta
        return {"ok": True, "processed": 1, "results": [res]}

    for entry in payload.get("entry") or []:
        for change in entry.get("changes") or []:
            val = change.get("value") or {}
            contacts_map = {
                c.get("wa_id"): (c.get("profile") or {}).get("name") or c.get("wa_id")
                for c in (val.get("contacts") or [])
            }
            for msg in val.get("messages") or []:
                from_id = str(msg.get("from") or "")
                group_id = str(msg.get("group_id") or (msg.get("context") or {}).get("group_id") or "")
                chat_id = group_id if group_id else (f"+{from_id}" if from_id and not from_id.startswith("+") else from_id)
                kind = "group" if group_id else "direct"
                sender_name = contacts_map.get(from_id) or from_id
                mtype = msg.get("type", "text")
                if mtype == "text":
                    body = (msg.get("text") or {}).get("body") or ""
                elif mtype in ("audio", "voice"):
                    audio_obj = msg.get("audio") or msg.get("voice") or {}
                    inline_b64 = str(audio_obj.get("audio_base64") or "")
                    tr_res = {"ok": False, "transcript": ""}
                    try:
                        if inline_b64:
                            tr_res = transcribe_audio_bytes(
                                base64.b64decode(inline_b64),
                                mime_type=str(audio_obj.get("mime_type") or "audio/ogg"),
                            )
                    except Exception:
                        tr_res = {"ok": False, "transcript": ""}
                    if tr_res.get("ok") and tr_res.get("transcript"):
                        body = f"[Nota de Voz WhatsApp transcrita]: {tr_res['transcript']}"
                    else:
                        body = "[Nota de Voz WhatsApp recibida]"
                elif mtype in ("image", "document", "video"):
                    body = ((msg.get(mtype) or {}).get("caption") or f"[{mtype.upper()} adjunto en WhatsApp]")
                else:
                    body = f"[Mensaje WhatsApp tipo {mtype}]"
                if body:
                    results.append(ingest_message(chat_id, sender_name, body, kind=kind, raw_payload=msg))
    return {"ok": True, "processed": len(results), "results": results}


def send_message(to_addr: str, body: str) -> str:
    """
    Anti-ban safe outbound dispatch strictly through Baileys Multi-Device (`data/wa_outbound_queue.jsonl`).
    Raises RuntimeError if the Multi-Device companion bridge is not currently paired (`connected`).
    """
    target = (to_addr or "").strip()
    if not target or not (body or "").strip():
        raise ValueError("missing_target_or_body")

    if not is_multidevice_connected():
        raise RuntimeError("whatsapp_multidevice_not_paired: vincula el WhatsApp en /conectar Paso 3")

    if "@" in target:
        jid = target
        if jid.endswith("@g.us"):
            watch = _match_watched_chat(jid)
            if not (watch and watch.get("enabled")):
                raise ValueError(f"Anti-ban block: group '{jid}' is not enabled on wa_watchlist")
    else:
        digits = re.sub(r"[^\d]", "", target)
        if len(digits) < 7:
            raise ValueError(f"Invalid WhatsApp recipient '{target}'")
        jid = f"{digits}@s.whatsapp.net"

    os.makedirs(os.path.dirname(OUTBOX_FILE), exist_ok=True)
    msg_id = f"wa-baileys-{int(time.time() * 1000)}"
    with open(OUTBOX_FILE, "a", encoding="utf-8") as qf:
        qf.write(json.dumps({"id": msg_id, "chat_id": jid, "text": body, "queued_at": time.time()}, ensure_ascii=False) + "\n")
    return msg_id


def approve_and_send_reply(
    target: str = "",
    reply_text: str = "",
    human_delay_sec: int = 0,
    chat_id: str = "",
    draft_id: int = 0,
) -> dict:
    """Safe outbound WhatsApp reply dispatcher called by Spark Follow-Up Engine & CEO Copilot."""
    dest = (chat_id or target or "").strip()
    body = (reply_text or "").strip()
    if not dest or not body:
        return {"ok": False, "error": "missing_target_or_text", "channel": "whatsapp"}

    watch = _match_watched_chat(dest)
    resolved_addr = watch["chat_id"] if watch else dest
    has_digits = bool(re.search(r"\d{7,}", resolved_addr))
    if not watch and not has_digits and "@" not in resolved_addr:
        return {"ok": False, "error": f"unwatched_or_no_phone:{dest}", "channel": "whatsapp"}

    try:
        msg_id = send_message(resolved_addr, body)
        return {
            "ok": True,
            "sandbox": False,
            "message_id": msg_id,
            "target": resolved_addr,
            "draft_id": int(draft_id or 0),
            "channel": "whatsapp",
        }
    except Exception as exc:
        return {"ok": False, "error": str(exc), "target": resolved_addr, "channel": "whatsapp"}


def send_ceo_summary(text: str, to_phone: str = "") -> dict:
    """Mirrors an executive summary to the CEO on WhatsApp when the Baileys Multi-Device bridge is connected."""
    body = (text or "").strip()
    if not body:
        return {"ok": False, "skipped": True, "reason": "empty_text"}
    if not is_multidevice_connected():
        return {"ok": False, "skipped": True, "reason": "whatsapp_multidevice_not_paired"}

    target = (to_phone or os.environ.get("CEO_WHATSAPP_PHONE") or os.environ.get("CEO_DIRECT_PHONE") or "").strip()
    if not target:
        env_p = os.path.join(ROOT, ".env")
        if os.path.isfile(env_p):
            for ln in open(env_p, encoding="utf-8", errors="ignore"):
                s = ln.strip()
                if s.startswith(("CEO_WHATSAPP_PHONE=", "CEO_DIRECT_PHONE=")):
                    target = s.split("=", 1)[1].strip().strip('"').strip("'")
                    if target:
                        break
    if not target:
        return {"ok": False, "skipped": True, "reason": "ceo_whatsapp_phone_missing"}
    try:
        msg_id = send_message(target, body)
        return {"ok": True, "message_id": msg_id, "target": target, "channel": "whatsapp"}
    except Exception as exc:
        return {"ok": False, "skipped": False, "error": str(exc), "target": target, "channel": "whatsapp"}


def get_status() -> dict:
    ensure_seeded()
    cfg = load_config()
    wl = list_watchlist()
    c = _db()
    recent_logs = c.execute(
        "SELECT ts,chat_id,sender,text,matched_watchlist,draft_id,task_id FROM wa_webhook_log ORDER BY id DESC LIMIT 10"
    ).fetchall()
    c.close()
    md_state = _read_md_state()
    connected = md_state.get("connection") == "connected"
    wl_by_id = {x["chat_id"]: x for x in wl}
    raw_groups = list(md_state.get("groups_discovered") or [])
    enriched_groups = []
    for g in raw_groups:
        gid = str(g.get("chat_id") or "").strip()
        if not gid:
            continue
        w_match = wl_by_id.get(gid)
        enriched_groups.append({
            "chat_id": gid,
            "name": g.get("name") or gid,
            "participants_count": int(g.get("participants_count") or 0),
            "already_monitored": bool(w_match and w_match.get("enabled")),
            "in_watchlist": bool(w_match),
            "company": (w_match or {}).get("company") or "all",
        })
    enriched_groups.sort(key=lambda x: (not x["already_monitored"], str(x["name"]).lower()))
    md_state_out = dict(md_state)
    md_state_out["groups_discovered"] = enriched_groups
    return {
        "multidevice_bridge": md_state_out,
        "ok": True,
        "provider": "WhatsApp Multi-Device Companion (@whiskeysockets/baileys)",
        "meta_removed": True,
        "green_api_removed": True,
        "ban_risk": "ANTI-BAN HUMAN PACING (18s cooldown · max 12 msgs/hr · Watchlist-only)",
        "live_credentials_configured": connected,
        "target_phone": md_state.get("target_phone") or cfg.get("target_phone"),
        "connection": md_state.get("connection") or "not_paired",
        "webhook_url": "/api/whatsapp/webhook",
        "monitored_total": len(wl),
        "monitored_active": sum(1 for x in wl if x["enabled"]),
        "monitored_groups": sum(1 for x in wl if x["kind"] == "group" and x["enabled"]),
        "monitored_direct": sum(1 for x in wl if x["kind"] == "direct" and x["enabled"]),
        "watchlist": wl,
        "recent_events": [
            {
                "ts": r[0],
                "time": time.strftime("%H:%M", time.localtime(r[0])),
                "chat_id": r[1],
                "sender": r[2],
                "text": r[3],
                "monitored": bool(r[4]),
                "draft_id": r[5],
                "task_id": r[6],
            }
            for r in recent_logs
        ],
    }


def request_multidevice_pairing(phone: str = "17866575441") -> dict:
    """
    Clears any stale unauthenticated session and triggers `scripts/wa_multidevice_bridge.js`
    to generate a fresh 8-character Pairing Code & QR Code for the target WhatsApp number.
    If already `connected` on the same number, preserves the live connection and returns status.
    """
    digits = re.sub(r"[^\d]", "", phone or "17866575441") or "17866575441"
    save_config({"target_phone": digits})

    cur_st = _read_md_state()
    cur_digits = re.sub(r"[^\d]", "", str(cur_st.get("target_phone_digits") or cur_st.get("target_phone") or ""))
    already_live_same_phone = (cur_st.get("connection") == "connected") and (not cur_digits or cur_digits == digits)

    if not already_live_same_phone:
        # Kill any existing bridge pid before wiping stale partial auth so it cannot overwrite fresh state
        lock_file = os.path.join(ROOT, "data", "wa_bridge.pid")
        if os.path.isfile(lock_file):
            try:
                old_pid = int(open(lock_file, encoding="utf-8").read().strip() or "0")
                if old_pid > 0:
                    os.kill(old_pid, 15)
                    time.sleep(0.35)
            except Exception:
                pass
        if os.path.isdir(MD_AUTH_DIR):
            try:
                shutil.rmtree(MD_AUTH_DIR, ignore_errors=True)
            except Exception:
                pass
        os.makedirs(MD_AUTH_DIR, exist_ok=True)
        try:
            with open(MD_STATE_FILE, "w", encoding="utf-8") as sf:
                json.dump(
                    {
                        "ok": True,
                        "mode": "WhatsApp Multi-Device Companion (@whiskeysockets/baileys)",
                        "target_phone": f"+{digits}",
                        "target_phone_digits": digits,
                        "connection": "requesting_pairing",
                        "pairing_code": None,
                        "qr_data_url": None,
                        "groups_discovered": cur_st.get("groups_discovered") or [],
                        "chats_discovered": cur_st.get("chats_discovered") or [],
                        "last_error": None,
                        "updated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                    },
                    sf,
                    indent=2,
                )
        except Exception:
            pass

    env = os.environ.copy()
    env["JUAN_WA_PHONE"] = digits
    script = os.path.join(ROOT, "scripts", "wa_multidevice_bridge.js")
    log_path = os.path.join(ROOT, "data", "wa_bridge.log")
    os.makedirs(os.path.dirname(log_path), exist_ok=True)
    try:
        log_fh = open(log_path, "ab")
        subprocess.Popen(
            ["node", script],
            cwd=ROOT,
            env=env,
            stdout=log_fh,
            stderr=log_fh,
        )
    except Exception as e:
        return {"ok": False, "error": str(e)}

    for step_idx in range(18):
        time.sleep(0.5)
        st = _read_md_state()
        conn_now = st.get("connection")
        has_both = bool(st.get("pairing_code") and st.get("qr_data_url"))
        has_any_ready = bool(st.get("pairing_code") or st.get("qr_data_url")) and step_idx >= 9
        if conn_now in ("connected", "error") or has_both or has_any_ready:
            return {
                "ok": conn_now != "error",
                "pairing_code": st.get("pairing_code"),
                "qr_data_url": st.get("qr_data_url"),
                "connection": conn_now,
                "error": st.get("last_error") or st.get("error"),
                "target_phone": st.get("target_phone") or f"+{digits}",
                "multidevice_bridge": st,
            }
    st_final = get_status()
    md_f = st_final.get("multidevice_bridge") or {}
    st_final["pairing_code"] = md_f.get("pairing_code")
    st_final["qr_data_url"] = md_f.get("qr_data_url")
    if os.path.isfile(log_path):
        try:
            tail = open(log_path, encoding="utf-8", errors="ignore").read()[-500:].strip()
            if tail:
                st_final["bridge_log_tail"] = tail
        except Exception:
            pass
    return st_final


def ensure_bridge_running_if_paired() -> bool:
    """Auto-start Baileys Multi-Device bridge on server boot if saved session credentials exist."""
    creds_f = os.path.join(MD_AUTH_DIR, "creds.json")
    if not os.path.isfile(creds_f):
        return False
    script = os.path.join(ROOT, "scripts", "wa_multidevice_bridge.js")
    if not os.path.isfile(script):
        return False
    log_path = os.path.join(ROOT, "data", "wa_bridge.log")
    os.makedirs(os.path.dirname(log_path), exist_ok=True)
    try:
        log_fh = open(log_path, "ab")
        subprocess.Popen(["node", script], cwd=ROOT, env=os.environ.copy(), stdout=log_fh, stderr=log_fh)
        return True
    except Exception:
        return False
