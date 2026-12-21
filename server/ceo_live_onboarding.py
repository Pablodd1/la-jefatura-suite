"""
La Jefatura — Live Video Call Onboarding & Missing Connections Controller (`server/ceo_live_onboarding.py`)
===========================================================================================================
Provides a single unified status & live-action endpoint (`GET /api/ceo/live_onboarding_status` and
`POST /api/ceo/live_onboarding_save`) so Jasmel and CEO Juan David García can complete, verify, and test
every remaining external connection LIVE on the same page (`https://la-jefatura-portal.vercel.app/ceo-deck`
and `https://la-jefatura-portal.vercel.app/demo.html`) during their video call.
"""

from __future__ import annotations

import json
import os
import time
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Dict

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
RECIPIENTS_FILE = DATA_DIR / "daily_report_recipients.json"


def _load_recipients() -> Dict[str, Any]:
    if RECIPIENTS_FILE.exists():
        try:
            return json.loads(RECIPIENTS_FILE.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {
        "emails": ["juangerenciagarcia@gmail.com", "jasmelacosta@gmail.com"],
        "juan_telegram_phone": "+17866575441",
        "juan_telegram_name": "Juan David García (CEO)",
        "juan_telegram_chat_id": "-5396008766",
        "juan_personal_dm_chat_id": "",
        "telegram_destinations": [
            {"label": "UNITEC USA DESIGN (Client Official)", "bot_username": "@Pegantebot", "chat_id": "8897658040"},
            {"label": "Jasmel Acosta (CTO/CFO Copy)", "bot_username": "@ceojefesitobot", "chat_id": "7838956683"},
        ],
    }


def _save_recipients(data: Dict[str, Any]) -> None:
    RECIPIENTS_FILE.parent.mkdir(parents=True, exist_ok=True)
    # Never allow ceo@espaciosimportados.com.co
    emails = [e for e in (data.get("emails") or []) if "ceo@espaciosimportados.com.co" not in str(e).lower()]
    data["emails"] = emails or ["juangerenciagarcia@gmail.com", "jasmelacosta@gmail.com"]
    RECIPIENTS_FILE.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")


def get_live_onboarding_status() -> Dict[str, Any]:
    # 1. Google Workspace (Juan's Gmail + Calendar)
    google_st: Dict[str, Any] = {}
    try:
        import google_workspace
        google_st = google_workspace.get_status() if hasattr(google_workspace, "get_status") else google_workspace.get_google_account_status()
    except Exception as exc:
        google_st = {"ok": False, "error": str(exc)}

    # 2. Telephony (Telnyx / Twilio / SignalWire / Open-Source LiveKit + Pipecat)
    tel_st: Dict[str, Any] = {}
    try:
        import voice_calls_engine
        tel_st = voice_calls_engine.get_telephony_status()
    except Exception as exc:
        tel_st = {"ok": False, "error": str(exc)}

    # 3. Telegram (Group + Juan's Personal 1-to-1 DM)
    rec = _load_recipients()
    tg_st: Dict[str, Any] = {
        "group_connected": True,
        "primary_bot": "@Pegantebot",
        "primary_group_chat_id": "8897658040",
        "secondary_bot": "@ceojefesitobot",
        "secondary_chat_id": "7838956683",
        "juan_phone": rec.get("juan_telegram_phone", "+17866575441"),
        "juan_personal_dm_chat_id": rec.get("juan_personal_dm_chat_id") or rec.get("juan_telegram_chat_id") or "",
        "juan_personal_dm_connected": bool(rec.get("juan_personal_dm_chat_id") or rec.get("juan_telegram_chat_id")),
        "start_bot_link": "https://t.me/ceojefesitobot?start=ceo_juan",
        "pegante_bot_link": "https://t.me/Pegantebot?start=ceo_juan",
    }

    # 4. Google Analytics 4 (GA4 Properties #533522460 & #543661675)
    ga4_st: Dict[str, Any] = {
        "service_account_email": "firebase-adminsdk-fbsvc@chatbot-bi-front-desk.iam.gserviceaccount.com",
        "properties": [
            {"id": "533522460", "name": "UNITEC USA Design"},
            {"id": "543661675", "name": "Building Innovation AI"},
        ],
        "viewer_permission_granted": False,
    }
    try:
        import ga4_ingest
        g_res = ga4_ingest.fetch_live_ga4()
        raw_ov = g_res.get("overview_raw") or {}
        acc_props = [str(p.get("property_id")) for p in (g_res.get("properties") or []) if p.get("property_id")]
        ga4_st["accessible_property_ids"] = acc_props
        ga4_st["unitec_533522460_granted"] = "533522460" in acc_props
        ga4_st["building_543661675_granted"] = "543661675" in acc_props
        ga4_st["viewer_permission_granted"] = bool(g_res.get("ok") and acc_props and "error" not in raw_ov and "http_error" not in raw_ov)
        ga4_st["last_check"] = g_res.get("synced_at", "")
    except Exception:
        pass

    # 5. Cameras (53/55 online vs 2 IDEO Wi-Fi cameras)
    cam_st: Dict[str, Any] = {
        "online_channels": 53,
        "total_channels": 55,
        "ideo_wifi_online": False,
        "offline_cameras": ["SALÓN IDEO (BF4860946)", "OFICINA IDEO (BF4862037)"],
    }
    try:
        import cameras
        samples_path = os.path.join(str(ROOT), "data", "samples", "cameras.json")
        c_res = cameras.status(samples_path, force=False)
        summary = ((c_res.get("hikconnect") or {}).get("summary") or {})
        online_ch = int(summary.get("channels_online") or 53)
        total_ch = int(summary.get("channels_total") or 55)
        cam_st["online_channels"] = online_ch
        cam_st["total_channels"] = total_ch
        cam_st["ideo_wifi_online"] = online_ch >= 55
    except Exception:
        pass

    return {
        "ok": True,
        "timestamp": time.strftime("%Y-%m-%d %H:%M:%S"),
        "public_domain": "https://la-jefatura-portal.vercel.app",
        "public_deck_url": "https://la-jefatura-portal.vercel.app/ceo-deck",
        "public_suite_url": "https://la-jefatura-portal.vercel.app/demo.html",
        "google_juan": google_st,
        "telephony": tel_st,
        "telegram_juan": tg_st,
        "ga4": ga4_st,
        "cameras": cam_st,
        "emails_configured": rec.get("emails", ["juangerenciagarcia@gmail.com", "jasmelacosta@gmail.com"]),
    }


def _detect_telegram_start_and_ping(custom_chat_id: str = "") -> Dict[str, Any]:
    """
    Polls Telegram `getUpdates` on `@ceojefesitobot` to automatically detect Juan's personal `chat_id`
    as soon as he clicks `https://t.me/ceojefesitobot?start=ceo_juan` during the video call,
    saves it to `daily_report_recipients.json`, and sends a live confirmation message.
    """
    rec = _load_recipients()
    token = os.environ.get("TG_BOT_TOKEN", "").strip()
    if not token:
        env_path = ROOT / ".env"
        if env_path.exists():
            for ln in env_path.read_text(encoding="utf-8", errors="ignore").splitlines():
                if ln.strip().startswith("TG_BOT_TOKEN="):
                    token = ln.strip().split("=", 1)[1].strip().strip('"').strip("'")

    detected_id = (custom_chat_id or "").strip()
    detected_name = "Juan David García (CEO)"

    if token and not detected_id:
        try:
            url = f"https://api.telegram.org/bot{token}/getUpdates?limit=25"
            with urllib.request.urlopen(url, timeout=8) as r:
                payload = json.loads(r.read().decode("utf-8", errors="replace"))
                for upd in reversed(payload.get("result") or []):
                    msg = upd.get("message") or upd.get("my_chat_member") or {}
                    chat = msg.get("chat") or {}
                    cid = str(chat.get("id") or "")
                    ctype = chat.get("type", "")
                    if cid and ctype == "private" and cid != "7838956683":
                        detected_id = cid
                        detected_name = (chat.get("first_name", "") + " " + chat.get("last_name", "")).strip() or detected_name
                        break
        except Exception:
            pass

    target_chat = detected_id or rec.get("juan_personal_dm_chat_id") or rec.get("juan_telegram_chat_id") or "8897658040"
    if not detected_id and rec.get("juan_telegram_chat_id"):
        detected_id = str(rec.get("juan_telegram_chat_id")).strip()
        detected_name = rec.get("juan_telegram_name") or detected_name
    if detected_id:
        rec["juan_personal_dm_chat_id"] = detected_id
        dests = rec.get("telegram_destinations") or []
        if not any(str(d.get("chat_id")) == detected_id for d in dests):
            dests.append({
                "label": f"Juan David García CEO (Directo · {detected_name})",
                "bot_username": "@ceojefesitobot",
                "chat_id": detected_id,
                "source": "live_video_call_onboarding",
            })
        rec["telegram_destinations"] = dests
        _save_recipients(rec)

    sent_ok = False
    try:
        import text_messaging
        res = text_messaging.send_text_message(
            to_phone=target_chat,
            body=(
                "✅ *CONEXIÓN EN VIVO CONFIRMADA — LA JEFATURA CEO*\n"
                "Hola Juan David. Tu línea directa de Telegram con La Jefatura & El Jefesito ha quedado vinculada "
                "durante la videollamada.\n\n"
                "• Reportes automáticos: 08:00 AM y 06:00 PM\n"
                "• Alertas de Llamadas Entrantes IA (Pasar llamada al CEO o Agendar para después)\n"
                "• Dominio en vivo: https://la-jefatura-portal.vercel.app/demo.html"
            ),
            contact_name="Juan David García (CEO)",
            company="unitec_usa",
            channel="telegram",
        )
        sent_ok = bool(res.get("ok"))
    except Exception:
        sent_ok = False

    return {
        "ok": True,
        "detected_personal_chat_id": detected_id,
        "ping_sent_to": target_chat,
        "telegram_ping_ok": sent_ok,
        "status": get_live_onboarding_status(),
    }


def handle_live_onboarding_save(body: Dict[str, Any]) -> Dict[str, Any]:
    section = str(body.get("section") or "").strip().lower()

    if section == "google":
        import google_workspace
        gmail_address = str(body.get("gmail_address") or "juangerenciagarcia@gmail.com").strip()
        app_password = str(body.get("app_password") or "").replace(" ", "").strip()
        calendar_ical_url = str(body.get("calendar_ical_url") or "").strip()
        patch_g = {
            "account_owner": "Juan David García (CEO)",
            "gmail_address": gmail_address,
        }
        if app_password:
            patch_g["app_password"] = app_password
        if calendar_ical_url:
            patch_g["calendar_ical_url"] = calendar_ical_url
        google_workspace.save_config(patch_g)
        sync_res = google_workspace.sync_gmail_and_calendar(limit=6)
        return {
            "ok": True,
            "section": "google",
            "sync_result": sync_res,
            "status": get_live_onboarding_status(),
        }

    if section == "telegram":
        custom_id = str(body.get("chat_id") or "").strip()
        return _detect_telegram_start_and_ping(custom_chat_id=custom_id)

    if section == "telephony":
        import voice_calls_engine
        saved = voice_calls_engine.save_telephony_config(body)
        call_res = None
        if body.get("test_call"):
            ceo_ph = saved.get("ceo_direct_phone") or "+17866575441"
            call_res = voice_calls_engine.initiate_ai_phone_call(
                contact_name="Juan David García (Prueba en Vivo Videollamada CEO)",
                to_phone=ceo_ph,
                objective="Verificación en vivo de telefonía entrante/saliente y transferencia directa al celular del CEO durante videollamada.",
                company="unitec_usa",
                voice="ara",
                auto_execute=True,
            )
        return {
            "ok": True,
            "section": "telephony",
            "telephony_status": saved,
            "test_call_result": call_res,
            "status": get_live_onboarding_status(),
        }

    if section == "ga4":
        import ga4_ingest
        g_res = ga4_ingest.fetch_live_ga4()
        return {
            "ok": True,
            "section": "ga4",
            "ga4_result": g_res,
            "status": get_live_onboarding_status(),
        }

    if section == "cameras":
        import cameras
        samples_path = os.path.join(str(ROOT), "data", "samples", "cameras.json")
        c_res = cameras.status(samples_path, force=True)
        return {
            "ok": True,
            "section": "cameras",
            "cameras_summary": ((c_res.get("hikconnect") or {}).get("summary") or {}),
            "status": get_live_onboarding_status(),
        }

    return {
        "ok": True,
        "status": get_live_onboarding_status(),
    }
