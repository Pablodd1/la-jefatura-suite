#!/usr/bin/env python3
"""La Jefatura Suite â€” Full Mission Control Demo & White-Label API Server.

Serves:
  GET  /                         -> mock/demo.html (Multi-tab CEO Mission Control)
  GET  /widgets/lajefatura-widget.js -> Grok 3.0 Voice & DOM-Aware Brain Layer
  GET  /api/nexus/summary        -> Live CRM aggregates from mc.db
  GET  /api/comms/inbox          -> Unified multi-channel inbox + AI pre-drafts + voice profile
  POST /api/comms/draft          -> Generate/regenerate AI draft in CEO's voice
  POST /api/comms/revise         -> Save CEO edit (increments immutable version, updates learning)
  POST /api/comms/approve_send   -> 1-click CEO Approve & Send (Mode C)
  GET  /api/behavior/state       -> CEO Behavioral & Time-of-Day Learning Engine state
  POST /api/behavior/event       -> Record real-time UI/voice/routine telemetry & preferences
  GET  /api/onboarding/state     -> White-label setup & connected integrations state
  POST /api/onboarding/save      -> Save white-label onboarding configuration
  POST /api/voice/command        -> Headless & Grok 3.0 Voice command executor
  GET  /api/report.pdf           -> Real generated Executive PDF (reportlab + matplotlib)

Run:  python scripts/demo_server.py [port]     (default 8931)
"""

import base64
import json
import os
import re
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
os.environ.setdefault("OMP_NUM_THREADS", "1")
os.environ.setdefault("MKL_NUM_THREADS", "1")
import sys
import tempfile
import threading
import time
import traceback
import urllib.error
import urllib.parse
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import live_review_telemetry  # noqa: E402
_ENV_FILE = os.path.join(ROOT, ".env")
if os.path.isfile(_ENV_FILE):
    with open(_ENV_FILE, encoding="utf-8") as _ef:
        for _line in _ef:
            _line = _line.strip()
            if _line and not _line.startswith("#") and "=" in _line:
                _k, _v = _line.split("=", 1)
                os.environ.setdefault(_k.strip(), _v.strip().strip('"').strip("'"))

sys.path.insert(0, os.path.join(ROOT, "server"))

import behavior_brain  # noqa: E402
import buildingapp_ingest  # noqa: E402
import cameras  # noqa: E402
import camera_report  # noqa: E402
import comms_brain  # noqa: E402
import daily_brief_pusher  # noqa: E402
import daily_company_reports  # noqa: E402
import daily_pdf  # noqa: E402
import ga4_ingest  # noqa: E402
import google_workspace  # noqa: E402
import jefesito  # noqa: E402
import knowledge_store  # noqa: E402
import mc_auth  # noqa: E402
import meta_whatsapp  # noqa: E402
import nexus_ingest  # noqa: E402
import reports_pdf  # noqa: E402
import tts_colombia  # noqa: E402
import unitec_ingest  # noqa: E402
import voice_commands  # noqa: E402
import ceo_action_brain  # noqa: E402
import text_messaging  # noqa: E402
import unified_life_os  # noqa: E402
import functions_catalog  # noqa: E402
import voice_calls_engine  # noqa: E402
import sam3_tracker_engine  # noqa: E402
import ceo_live_onboarding  # noqa: E402
import llm_router  # noqa: E402
import llm_observability  # noqa: E402
import csuite_intelligence  # noqa: E402
import twenty_crm_sync  # noqa: E402
import war_room_engine  # noqa: E402

PORT = int(sys.argv[1]) if len(sys.argv) > 1 else int(os.environ.get("PORT", "8931"))
SAMPLES = os.path.join(ROOT, "data", "samples")
ONBOARDING_FILE = os.path.join(ROOT, "data", "onboarding_state.json")

DEFAULT_ONBOARDING = {
    "brand_name": "LA JEFATURA — Made & Powered by Building Innovation",
    "ceo_name": "Juan Garcia",
    "accent_color": "#23d9b0",
    "operating_mode": "C",
    "onboarding_completed": True,
    "integrations": [
        {"id": "gcal", "name": "Google Calendar & Outlook", "category": "Calendars & Schedule", "connected": True, "account": "jgarcia@buildinginnovation.us", "sync_interval": "Real-time"},
        {"id": "gmail", "name": "Gmail / Brevo / Corporate Mail", "category": "Email & Draft Brain", "connected": True, "account": "jgarcia@buildinginnovation.us", "sync_interval": "Real-time"},
        {"id": "meetings", "name": "Google Meet & Zoom Intelligence", "category": "Meetings & Briefs", "connected": True, "account": "Workspace Auto-Notes", "sync_interval": "Post-call"},
        {"id": "nexus", "name": "Nexus CRM (Task-Nexus-manager-upgraded)", "category": "CRM & Sales Data", "connected": True, "account": "github.com/Pablodd1/Task-Nexus-manager-upgraded (Firestore Live)", "sync_interval": "Every 5m"},
        {"id": "tasks", "name": "La Jefatura Tasks & Escalations", "category": "Task Managers & Assignments", "connected": True, "account": "24h Nudge / 48h Critical", "sync_interval": "Hourly"},
        {"id": "cameras", "name": "55 Cámaras CCTV Hik-Connect Cloud", "category": "Camera Monitoring", "connected": True, "account": "4 Sedes (USA Miami, Pick-In, Espacios, IDEO)", "sync_interval": "Live + Morning Newspaper"},
        {"id": "people", "name": "Staff Velocity & Assignment Monitor", "category": "People Monitoring", "connected": True, "account": "Juan, Jasmel, Equipo UNITEC & Building", "sync_interval": "Continuous"},
        {"id": "clients", "name": "Client Health & Retention Radar", "category": "Clients Monitoring", "connected": True, "account": "UNITEC USA, BuildingApp, Espacios Importados", "sync_interval": "Daily"},
        {"id": "grok_voice", "name": "Grok 3.0 Voice & DOM Brain Layer", "category": "Voice & Behavioral AI", "connected": True, "account": "Bilingual ES/EN + Profile Memory", "sync_interval": "Always-On"},
    ]
}


def _get_onboarding():
    if os.path.isfile(ONBOARDING_FILE):
        try:
            return json.load(open(ONBOARDING_FILE, encoding="utf-8"))
        except Exception:
            pass
    return dict(DEFAULT_ONBOARDING)


def _save_onboarding(payload: dict):
    cur = _get_onboarding()
    cur.update(payload)
    os.makedirs(os.path.dirname(ONBOARDING_FILE), exist_ok=True)
    with open(ONBOARDING_FILE, "w", encoding="utf-8") as f:
        json.dump(cur, f, indent=2, ensure_ascii=False)
    if "operating_mode" in payload and payload["operating_mode"] in ("A", "B", "C", "D"):
        comms_brain.set_mode("default", payload["operating_mode"])
    return cur


_EMAIL_SYNC_LOCK = threading.Lock()
_SYNC_JOB_STATE: dict = {
    "job_id": "",
    "started_ts": 0.0,
    "owner": "",
    "last_success_ts": 0.0,
    "last_success_by_source": {"gmail": 0.0, "extra": 0.0},
    "last_error_by_source": {"gmail": "", "extra": ""},
    "workers_running": False,
}
_LAST_EMAIL_AUTO_SYNC_TS = 0.0
_CONN_PENDING_LOCK = threading.Lock()
_CONN_PENDING_CACHE: dict = {"ts": 0.0, "payload": None}
_CONN_PENDING_TTL_SEC = 45.0


def _start_sync_job(owner: str) -> str:
    import uuid as _uuid
    jid = f"SYNC-{_uuid.uuid4().hex[:8]}"
    _SYNC_JOB_STATE["job_id"] = jid
    _SYNC_JOB_STATE["started_ts"] = time.time()
    _SYNC_JOB_STATE["owner"] = owner
    _SYNC_JOB_STATE["workers_running"] = True
    return jid


def _extra_sync_ok(extra_res: object) -> bool:
    """Only treat extra provider sync as success when >=1 non-forwarding mailbox actually polled OK."""
    if not isinstance(extra_res, dict) or not extra_res or extra_res.get("error"):
        return False
    ran_ok = 0
    for prov_info in extra_res.values():
        if not isinstance(prov_info, dict):
            continue
        if prov_info.get("forwarding_to_gmail") or prov_info.get("is_live_poll") is False:
            continue
        st = str(prov_info.get("status") or "").strip().lower()
        if prov_info.get("connected") and not prov_info.get("auth_blocked") and not prov_info.get("errors") and st == "ok":
            ran_ok += 1
    return ran_ok > 0


def _record_sync_outcomes(g_res: object, extra_res: object) -> None:
    now = time.time()
    g_status = str((g_res.get("status") if isinstance(g_res, dict) else "") or "").strip().lower()
    g_ok = isinstance(g_res, dict) and bool(g_res.get("ok")) and g_status == "ok"
    ex_ok = _extra_sync_ok(extra_res)
    if g_ok:
        _SYNC_JOB_STATE["last_success_ts"] = now
        _SYNC_JOB_STATE["last_success_by_source"]["gmail"] = now
        _SYNC_JOB_STATE["last_error_by_source"]["gmail"] = ""
    else:
        errs = (g_res.get("errors") if isinstance(g_res, dict) else None) or [g_status or "failed"]
        _SYNC_JOB_STATE["last_error_by_source"]["gmail"] = "; ".join(str(x) for x in errs[:2])[:200]
    if ex_ok:
        _SYNC_JOB_STATE["last_success_by_source"]["extra"] = now
        _SYNC_JOB_STATE["last_error_by_source"]["extra"] = ""
    elif isinstance(extra_res, dict) and extra_res.get("error"):
        _SYNC_JOB_STATE["last_error_by_source"]["extra"] = str(extra_res.get("error"))[:200]


def _release_sync_lock_when_done(futures: list) -> None:
    """Keep _EMAIL_SYNC_LOCK held until EVERY worker future actually completes (zero finite-timeout premature release, H8)."""
    pending = [f for f in futures if not f.done()]
    if not pending:
        _SYNC_JOB_STATE["workers_running"] = False
        _SYNC_JOB_STATE["job_id"] = ""
        try:
            _EMAIL_SYNC_LOCK.release()
        except Exception:
            pass
        return

    remaining = [len(pending)]
    cb_lock = threading.Lock()

    def _on_fut_done(_fut):
        release_now = False
        with cb_lock:
            remaining[0] -= 1
            if remaining[0] == 0:
                release_now = True
        if release_now:
            _SYNC_JOB_STATE["workers_running"] = False
            _SYNC_JOB_STATE["job_id"] = ""
            try:
                _EMAIL_SYNC_LOCK.release()
            except Exception:
                pass

    for fut in pending:
        fut.add_done_callback(_on_fut_done)


def _run_parallel_email_sync(limit: int = 10, include_sent: bool = False, timeout: int = 8) -> tuple[dict, dict, list]:
    """Run Gmail and extra IMAP provider syncs in parallel with tight timeouts (Vercel proxy-safe)."""
    from concurrent.futures import ThreadPoolExecutor
    pool = ThreadPoolExecutor(max_workers=2)
    f_g = pool.submit(google_workspace.sync_gmail_and_calendar, limit, include_sent, timeout)
    f_e = pool.submit(google_workspace.sync_extra_email_providers, limit, False, timeout)
    try:
        try:
            g_res = f_g.result(timeout=timeout + 4)
        except Exception as e:
            g_res = {"ok": False, "synced_emails": 0, "errors": [f"Gmail timeout: {e or 'exceeded deadline'}"], "status": "timeout"}
        try:
            ex_res = f_e.result(timeout=timeout + 2)
        except Exception as e:
            ex_res = {"error": f"Extra IMAP timeout: {e or 'exceeded deadline'}"}
    finally:
        pool.shutdown(wait=False, cancel_futures=True)
    return g_res, ex_res, [f_g, f_e]


def _maybe_auto_refresh_emails(force: bool = False, min_interval_sec: float = 60.0) -> None:
    """Keep Email & Unified Comms fresh automatically (strictly unread-safe IMAP readonly + BODY.PEEK[])."""
    global _LAST_EMAIL_AUTO_SYNC_TS
    now = time.time()
    if not force and (now - _LAST_EMAIL_AUTO_SYNC_TS) < min_interval_sec:
        return
    if not _EMAIL_SYNC_LOCK.acquire(blocking=False):
        return

    def _run():
        global _LAST_EMAIL_AUTO_SYNC_TS
        _start_sync_job("force_api" if force else "auto_poll")
        pending_futs: list = []
        try:
            _LAST_EMAIL_AUTO_SYNC_TS = time.time()
            if force:
                g_res, ex_res, pending_futs = _run_parallel_email_sync(limit=10, include_sent=False, timeout=8)
            else:
                g_res = google_workspace.sync_gmail_and_calendar(limit=25, include_sent=True, timeout=12)
                ex_res = google_workspace.sync_extra_email_providers(limit=15, timeout=10)
            _record_sync_outcomes(g_res, ex_res)
        except Exception as exc:
            _SYNC_JOB_STATE["last_error_by_source"]["gmail"] = str(exc)[:200]
        finally:
            _release_sync_lock_when_done(pending_futs)

    if force:
        _run()
    else:
        threading.Thread(target=_run, daemon=True).start()


def _transcribe_audio_with_gemini(
    audio_base64: str,
    mime_type: str = "audio/webm",
    lang: str = "es",
    timeout: float = 20.0,
) -> dict:
    """Lightweight Gemini inlineData audio transcription helper local to demo_server.py."""
    t0 = time.monotonic()
    raw_b64 = (audio_base64 or "").strip()
    if raw_b64.startswith("data:") and "," in raw_b64:
        header, raw_b64 = raw_b64.split(",", 1)
        m_mime = header[5:].split(";", 1)[0].strip()
        if m_mime:
            mime_type = m_mime
    clean_b64 = "".join(raw_b64.split())
    if not clean_b64:
        return {"ok": False, "transcript": "", "provider": "none", "model": "none", "latency_ms": 0, "error": "empty_audio"}
    try:
        decoded_audio = base64.b64decode(clean_b64, validate=True)
    except Exception:
        return {"ok": False, "transcript": "", "provider": "none", "model": "none", "latency_ms": 0, "error": "invalid_base64"}
    if len(decoded_audio) < 400:
        return {"ok": False, "transcript": "", "provider": "none", "model": "none", "latency_ms": 0, "error": "audio_too_short"}

    clean_mime = (mime_type or "audio/webm").split(";", 1)[0].strip().lower() or "audio/webm"
    api_key = ""
    try:
        api_key = llm_router._load_env_var("GEMINI_API_KEY", "")
    except Exception:
        api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key:
        return {"ok": False, "transcript": "", "provider": "none", "model": "none", "latency_ms": 0, "error": "gemini_api_key_missing"}

    lang_lbl = "English" if str(lang).lower().startswith("en") else "Spanish"
    prompt = (
        f"Transcribe ONLY clearly intelligible human speech in {lang_lbl}. "
        "Return ONLY the exact spoken words with punctuation. "
        "If the audio contains only silence, background noise, breathing, clicks, music, or no clear spoken words, "
        "return ONLY the exact token [SILENCE] and nothing else. Never invent or guess sentences."
    )
    models = []
    try:
        models = llm_router._gemini_models(prefer_pro=False)
    except Exception:
        models = ["gemini-3.1-flash-lite", "gemini-3-flash-preview", "gemini-flash-latest"]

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
        data, endpoint_kind, err = llm_router.post_gemini_generate_content(
            model=model,
            payload=payload,
            api_key=api_key,
            timeout=timeout,
        )
        if err or not data:
            errors.append(err or f"{model}: transcription_failed")
            continue
        cands = data.get("candidates") or []
        parts = (cands[0].get("content", {}).get("parts") or []) if cands else []
        txt = "".join(p.get("text", "") for p in parts if isinstance(p, dict) and not p.get("thought") and p.get("text")).strip()
        if not txt and parts:
            txt = "".join(p.get("text", "") for p in parts if isinstance(p, dict) and p.get("text")).strip()
        if txt:
            norm_silence = txt.strip(" .[]()\"'").upper()
            if norm_silence in ("SILENCE", "NO SPEECH", "SIN VOZ", "SILENCIO", "NONE", "N/A", "INAUDIBLE"):
                return {
                    "ok": True,
                    "transcript": "",
                    "empty_audio": True,
                    "provider": endpoint_kind or "gemini",
                    "model": model,
                    "latency_ms": int((time.monotonic() - t0) * 1000),
                    "error": None,
                }
            return {
                "ok": True,
                "transcript": txt,
                "provider": endpoint_kind or "gemini",
                "model": model,
                "latency_ms": int((time.monotonic() - t0) * 1000),
                "error": None,
            }
        errors.append(f"{model}: empty transcript")

    return {
        "ok": False,
        "transcript": "",
        "provider": "gemini",
        "model": models[-1] if models else "none",
        "latency_ms": int((time.monotonic() - t0) * 1000),
        "error": " | ".join(errors[-3:]) if errors else "transcription_failed",
    }


def _seed_if_empty():
    try:
        nexus_ingest.sync_live_nexus()
    except Exception:
        pass
    # Production live mode: NEVER seed demo/mock emails into comms_brain
    behavior_brain.ensure_seeded()
    knowledge_store.ensure_demo_knowledge_seeded()
    unitec_ingest.summary()
    buildingapp_ingest.summary()
    # Pre-warm Colombian neural voice cache for today's greeting + opening phrase
    try:
        b = jefesito.get_day(lang="es")
        if b and b.get("spoken"):
            tts_colombia.synthesize(b["spoken"], lang="es")
        tts_colombia.synthesize(
            "Soy El Jefesito. Te atiendo por voz o texto, aprendo de cada interacciÃ³n y puedo cambiar el tema, "
            "el idioma, el saludo, cerrar el dÃ­a o imprimir tu resumen. Â¿QuÃ© hacemos?",
            lang="es"
        )
    except Exception:
        pass


_SQLITE_INT64_MAX = (1 << 63) - 1


def _parse_positive_int(raw):
    """Accept ONLY a positive Python int (never bool/float) or ASCII digit string within SQLite INT64."""
    if isinstance(raw, bool) or isinstance(raw, float):
        return None
    if isinstance(raw, int):
        return raw if 1 <= raw <= _SQLITE_INT64_MAX else None
    if isinstance(raw, str):
        s = raw.strip()
        if not s or not s.isascii() or not s.isdigit():
            return None
        val = int(s)
        return val if 1 <= val <= _SQLITE_INT64_MAX else None
    return None


def _parse_message_id_aliases(body):
    """Parse `id` and `message_id` strictly; reject bool/float/malformed/out-of-range or conflicting aliases."""
    has_id = "id" in body and body.get("id") is not None and body.get("id") != ""
    has_mid = "message_id" in body and body.get("message_id") is not None and body.get("message_id") != ""
    if not has_id and not has_mid:
        return None, "invalid_message_id"
    v_id = _parse_positive_int(body.get("id")) if has_id else None
    v_mid = _parse_positive_int(body.get("message_id")) if has_mid else None
    if has_id and v_id is None:
        return None, "invalid_message_id"
    if has_mid and v_mid is None:
        return None, "invalid_message_id"
    if has_id and has_mid and v_id != v_mid:
        return None, "conflicting_message_id"
    return (v_id if has_id else v_mid), ""


class Handler(__import__("http.server").server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    timeout = 30
    MAX_BODY_BYTES = 10 * 1024 * 1024

    def _allowed_cors_origin(self):
        orig = (self.headers.get("Origin") or "").strip()
        if not orig:
            return ""
        allowed = {
            "https://la-jefatura-portal.vercel.app",
            "http://localhost:8931",
            "http://127.0.0.1:8931",
        }
        extra = os.environ.get("ALLOWED_ORIGINS", "")
        for item in extra.split(","):
            s = item.strip().rstrip("/")
            if s:
                allowed.add(s)
        host = (self.headers.get("Host") or "").strip()
        if host and (orig == f"https://{host}" or orig == f"http://{host}"):
            return orig
        return orig if orig.rstrip("/") in allowed else ""

    def _send(self, code, body, ctype="application/json; charset=utf-8", extra_headers=None):
        data = body if isinstance(body, bytes) else json.dumps(
            body, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Cache-Control", "no-store, no-cache, must-revalidate, max-age=0")
        self.send_header("Pragma", "no-cache")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Permissions-Policy", "camera=(), geolocation=(), payment=()")
        cors_orig = self._allowed_cors_origin()
        if cors_orig:
            self.send_header("Access-Control-Allow-Origin", cors_orig)
            self.send_header("Access-Control-Allow-Credentials", "true")
            self.send_header("Vary", "Origin")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, Authorization, X-Bridge, X-Bridge-Secret, X-MC-Token")
        if extra_headers:
            for hk, hv in extra_headers.items():
                self.send_header(hk, hv)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)
        try:
            if not getattr(self, "_skip_http_telemetry", False) and getattr(self, "command", "") != "OPTIONS":
                t0 = getattr(self, "_t0_req", None)
                dur_ms = int((time.perf_counter() - t0) * 1000) if t0 else 0
                parsed_p = urllib.parse.urlparse(self.path)
                qs_raw = urllib.parse.parse_qs(parsed_p.query)
                qs_flat = {k: (v[0] if len(v) == 1 else v) for k, v in qs_raw.items()}
                fp = live_review_telemetry.actor_fingerprint(self.headers, getattr(self, "client_address", None))
                live_review_telemetry.record_event({
                    "kind": "http",
                    "method": getattr(self, "command", "GET"),
                    "path": parsed_p.path,
                    "query": live_review_telemetry.sanitize_obj(qs_flat) if qs_flat else {},
                    "req_body": live_review_telemetry.sanitize_obj(getattr(self, "_req_body_parsed", None))
                    if getattr(self, "_req_body_parsed", None) else None,
                    "status": int(code),
                    "duration_ms": dur_ms,
                    "res_summary": live_review_telemetry.summarize_response_body(body, ctype),
                    **fp,
                })
        except Exception:
            pass

    def do_OPTIONS(self):
        self._send(200, {"ok": True})

    _STAFF_ALLOWED_ROOM_GET = {"state", "muse_pulse", "call_config", "signals"}
    _STAFF_ALLOWED_ROOM_POST = {"stickies", "stickies/move", "stickies/vote", "chat", "task_reply", "signal"}

    def _parse_room_api(self, path: str):
        """Return (room_id, subpath) for /api/rooms/<room_id>/<subpath>, else (None, None)."""
        if not path.startswith("/api/rooms/"):
            return None, None
        rest = path[len("/api/rooms/"):]
        parts = [p for p in rest.split("/") if p]
        if len(parts) < 2:
            return None, None
        return parts[0], "/".join(parts[1:])

    def _staff_subroute_allowed(self, method: str, sub: str) -> bool:
        if method == "GET" and sub in self._STAFF_ALLOWED_ROOM_GET:
            return True
        if method == "POST":
            if sub in self._STAFF_ALLOWED_ROOM_POST:
                return True
            if re.match(r"^sessions/[A-Za-z0-9_-]+/consent$", sub):
                return True
        return False

    def _gate(self, path, qs=None) -> bool:
        """Fail-closed auth gate for all /api/* routes.

        Public allowlist is strictly limited to health/version, login/logout,
        room invite redemption, cryptographically verified webhooks, and
        machine-token-authenticated agent polls.
        Staff `lj_room_session` cookies are strictly scoped to their single room
        and allowed sub-routes ONLY (403 on all CEO routes & other rooms).
        """
        self._room_actor = {"role": "anonymous", "name": "", "room_id": ""}
        if path in (
            "/api/health",
            "/api/version",
            "/api/auth/login",
            "/api/auth/logout",
            "/api/auth/status",
            "/api/rooms/invite/redeem",
            "/api/whatsapp/webhook",
            "/api/calls/twilio_inbound_webhook",
            "/api/calls/sip_inbound_webhook",
            "/api/calls/outbound_webhook",
            "/api/calls/telnyx_ai_webhook",
            "/api/sms/telnyx_webhook",
            "/api/computer/agent.py",
            "/api/computer/mac_freefall_setup.sh",
            "/api/computer/claim_pair",
            "/api/computer/heartbeat",
            "/api/computer/result",
            "/api/computer/iphone_poll",
            "/api/computer/iphone_webhook",
        ):
            return True
        if path.startswith("/api/"):
            if mc_auth.request_authenticated(self.headers):
                self._room_actor = {"role": "ceo", "name": "CEO", "room_id": ""}
                return True
            if not mc_auth.is_remote(self.headers) and not mc_auth.get_token():
                # Localhost dev without a configured token stays usable.
                self._room_actor = {"role": "ceo", "name": "CEO", "room_id": ""}
                return True
            # Check room-scoped staff RBAC session strictly on /api/rooms/<id>/*
            r_sess = mc_auth.get_room_session(self.headers)
            if r_sess:
                rid, sub = self._parse_room_api(path)
                if rid and sub and r_sess.get("rid") == rid:
                    if war_room_engine.verify_invite_active(rid, str(r_sess.get("iid") or "")):
                        if self._staff_subroute_allowed(getattr(self, "command", "GET"), sub):
                            self._room_actor = {
                                "role": str(r_sess.get("role") or "staff"),
                                "name": str(r_sess.get("sub") or "Staff"),
                                "room_id": rid,
                                "invite_id": str(r_sess.get("iid") or ""),
                            }
                            return True
                self._send(403, {"ok": False, "error": "forbidden: room-scoped staff access denied"})
                return False
            self._send(401, {"ok": False, "error": "unauthorized: authentication required"})
            return False
        return True

    def do_GET(self):
        self._t0_req = time.perf_counter()
        self._req_body_parsed = None
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        qs = urllib.parse.parse_qs(parsed.query)
        if not self._gate(path, qs):
            return

        if path == "/api/telemetry/summary":
            self._skip_http_telemetry = True
            limit_n = int((qs.get("limit") or ["120"])[0] or 120)
            self._send(200, live_review_telemetry.build_study_summary(limit_recent=limit_n))
            return

        lang_q = (qs.get("lang") or ["es"])[0]
        if path == "/api/tts":
            text = (qs.get("text") or [""])[0]
            voice = (qs.get("voice") or [None])[0]
            rate = (qs.get("rate") or ["+30%"])[0]
            try:
                mp3 = tts_colombia.synthesize(text, lang=lang_q, voice=voice, rate=rate)
                if mp3:
                    self._send(200, mp3, "audio/mpeg")
                else:
                    self._send(400, {"error": "empty text"})
            except Exception as e:
                self._send(500, {"error": str(e)})
            return
        if path == "/api/prefs":
            self._send(200, jefesito.get_prefs())
            return
        if path == "/api/jefesito/brief":
            self._send(200, jefesito.get_day(lang=lang_q))
            return
        if path == "/api/jefesito/pages":
            self._send(200, {"pages": jefesito.pages(lang_q)})
            return
        if path == "/api/jefesito/profile":
            self._send(200, jefesito.profile())
            return
        if path == "/api/auth/status":
            authed = mc_auth.request_authenticated(self.headers)
            self._send(200, {"ok": True, "authenticated": bool(authed), "auth_configured": bool(mc_auth.get_token())})
            return
        if path == "/api/daily.pdf":
            import uuid as _uuid_pdf
            out = os.path.join(tempfile.gettempdir(), f"_jefesito_daily_{_uuid_pdf.uuid4().hex}.pdf")
            built = daily_pdf.build(out, lang=lang_q)
            try:
                with open(built, "rb") as _pf:
                    pdf_bytes = _pf.read()
                ctype = "application/pdf" if built.endswith(".pdf") else "text/markdown; charset=utf-8"
                self._send(200, pdf_bytes, ctype)
            finally:
                for p_rm in (out, built):
                    try:
                        if p_rm and os.path.isfile(p_rm):
                            os.remove(p_rm)
                    except OSError:
                        pass
            return
        if path == "/api/ask":
            q = (qs.get("q") or [""])[0]
            lang = (qs.get("lang") or ["es"])[0]
            self._send(200, knowledge_store.ask(q, lang=lang))
            return
        if path in ("/api/notes", "/api/tasks", "/api/meetings"):
            kind = path.rsplit("/", 1)[1]
            self._send(200, {kind: knowledge_store.list_items(kind, limit=200)})
            return
        if path == "/api/tasks/yellow_notes":
            import yellow_note_checklist
            self._send(200, yellow_note_checklist.list_all_yellow_notes())
            return
        if path == "/api/tasks/checklist":
            import yellow_note_checklist
            tid = (qs.get("task_id") or [""])[0]
            res = yellow_note_checklist.get_task_note_bundle(tid)
            self._send(200 if res.get("ok") else 400, res)
            return
        if path == "/api/web_skill/status":
            import web_research_skill
            self._send(200, web_research_skill.get_skill_status())
            return
        if path == "/api/emails":
            force_sync = (qs.get("refresh") or ["0"])[0] == "1"
            _maybe_auto_refresh_emails(force=force_sync)
            raw_emails = knowledge_store.list_items("emails", limit=200)
            enriched = []
            for em in raw_emails:
                item = dict(em)
                src = str(item.get("source") or "").lower()
                if "hotmail" in src or "outlook" in src:
                    prov = "hotmail"
                elif "hostinger" in src or "titan" in src:
                    prov = "hostinger"
                else:
                    prov = "gmail"
                item["provider"] = prov
                cleaned_sum = google_workspace.clean_email_preview(str(item.get("summary") or ""), max_len=360)
                item["summary"] = cleaned_sum or str(item.get("subject") or "")
                item["snippet"] = item["summary"]
                item["triage"] = google_workspace.classify_email_gatekeeper(
                    str(item.get("sender") or ""),
                    str(item.get("subject") or ""),
                    cleaned_sum,
                )
                enriched.append(item)
            self._send(200, {"emails": enriched})
            return
        if path == "/api/emails/providers":
            self._send(200, google_workspace.list_email_providers_status())
            return
        if path == "/api/audit/ledger":
            import audit_ledger
            cat = (qs.get("category") or ["all"])[0]
            q_str = (qs.get("q") or [""])[0]
            lim = int((qs.get("limit") or ["150"])[0] or 150)
            self._send(200, audit_ledger.list_events(category=cat, query=q_str, limit=lim))
            return
        if path == "/api/connections/pending":
            force_conn = (qs.get("refresh") or ["0"])[0] == "1"
            now_c = time.time()
            with _CONN_PENDING_LOCK:
                cached_p = _CONN_PENDING_CACHE.get("payload")
                cached_ts = float(_CONN_PENDING_CACHE.get("ts") or 0.0)
            if not force_conn and cached_p is not None and (now_c - cached_ts) < _CONN_PENDING_TTL_SEC:
                self._send(200, cached_p)
                return
            import computer_control_bridge
            ep = google_workspace.list_email_providers_status() or {}
            provs = ep.get("providers") or {}
            wa_br = meta_whatsapp.get_status() or {}
            cam_mk = camera_report.build_minimal_kpis(include_demo=False) or {}
            pc_ov = computer_control_bridge.get_overview(include_screenshots=False) or {}

            gm = provs.get("gmail") or {}
            hm = provs.get("hotmail") or {}
            ho = provs.get("hostinger") or {}
            hm_err = str(hm.get("last_sync_status") or "")
            hm_fwd = bool(hm.get("forwarding_to_gmail"))
            hm_ok = hm_fwd or (bool(hm.get("connected")) and not ("error" in hm_err.lower() or "disabled" in hm_err.lower()))
            cal_ok = bool(ep.get("calendar_connected"))
            wa_conn = str(wa_br.get("connection") or "not_paired") == "connected"
            occ = cam_mk.get("occupancy_and_staff") or {}
            cam_live_occ = bool(occ.get("is_live_counting"))
            cam_sec = cam_mk.get("security_risk") or {}
            cam_cv = cam_mk.get("vision_cv") or {}
            pc_list = pc_ov.get("machines") or []
            pc_online = [m for m in pc_list if m.get("online")]
            nx_st = nexus_ingest.get_sync_status() or {}
            ga4_res = ga4_ingest.fetch_live_ga4() or {}
            ga4_props = [str(p.get("property_id")) for p in (ga4_res.get("properties") or []) if p.get("property_id")]
            ga4_unitec_ok = "533522460" in ga4_props

            wr_st = unified_life_os.get_wearables_status() or {}
            wear_ok = bool(wr_st.get("trainingpeaks_connected") or wr_st.get("garmin_connected") or wr_st.get("oura_connected"))
            conns = [
                {
                    "id": "whatsapp",
                    "name": "WhatsApp Multi-Device (Sin Meta · Anti-Baneo)",
                    "category": "Mensajería",
                    "status": "connected" if wa_conn else "pending",
                    "status_label": "🟢 CONECTADO" if wa_conn else "🟡 PENDIENTE VINCULAR QR / 8 DÍGITOS",
                    "summary": f"Conectado como {wa_br.get('target_phone', '+17866575441')} · {wa_br.get('monitored_groups', 0)} grupos y {wa_br.get('monitored_direct', 0)} chats activos." if wa_conn else "Vincula WhatsApp (sin Meta API) con QR o código de 8 letras y elige en 1 clic los Grupos que El Jefesito debe monitorear.",
                    "steps": [
                        "1. VINCULAR LÍNEA: Pulsa «Generar Código 8 Dígitos / QR» abajo → en el iPhone de Juan abre WhatsApp → Configuración → Dispositivos vinculados → Vincular un dispositivo.",
                        "2. ELEGIR GRUPOS EN 1 CLIC: Apenas conecte, abajo aparecen todos tus Grupos reales de WhatsApp con buscador. Elige la empresa del grupo y pulsa «+ Monitorear Grupo».",
                        "3. MODO SEGURO ANTI-BANEO: El Jefesito solo lee/transcribe los grupos marcados, crea la tarea y prepara el borrador en 💬 Mensajes (nunca envía al grupo sin tu aprobación).",
                    ],
                    "action_type": "whatsapp_pair",
                    "link": "/conectar",
                    "phone_default": str(wa_br.get("target_phone") or "17866575441").lstrip("+"),
                },
                {
                    "id": "google_calendar",
                    "name": "Google Calendar (Sync Bidireccional iCal)",
                    "category": "Agenda & Citas",
                    "status": "connected" if cal_ok else "pending",
                    "status_label": "🟢 CONECTADO" if cal_ok else "🟡 PENDIENTE iCal URL",
                    "summary": "Calendario de Google sincronizado en tiempo real." if cal_ok else "Falta pegar la Dirección Secreta en formato iCal (.ics) del Google Calendar de Juan.",
                    "steps": [
                        "1. Abre Google Calendar → Configuración y uso compartido de tu calendario principal.",
                        "2. Baja hasta «Integrar el calendario» y copia «Dirección secreta en formato iCal».",
                        "3. Pégala abajo y pulsa «Guardar iCal» (sincroniza eventos al instante).",
                    ],
                    "action_type": "ical_save",
                    "link": "https://calendar.google.com/calendar/u/0/r/settings",
                },
                {
                    "id": "hotmail",
                    "name": "Hotmail / Outlook (juandgm123@hotmail.com)",
                    "category": "Correo Ejecutivo",
                    "status": "connected" if hm_ok else "action_required",
                    "status_label": ("🟢 REENVÍO ACTIVO → GMAIL" if hm_fwd else "🟢 CONECTADO") if hm_ok else "🔴 ACCIÓN REQUERIDA (BASIC AUTH BLOQUEADO)",
                    "summary": (
                        "Reenvío automático activo hacia juangerenciagarcia@gmail.com (sin errores de Basic Auth)."
                        if hm_fwd
                        else ("Sincronizando correctamente." if hm_ok else f"Microsoft bloqueó IMAP básico en cuentas personales ({hm_err or 'Basic authentication is disabled'}). Activa Reenvío Automático hacia Gmail y confírmalo abajo.")
                    ),
                    "steps": [
                        "1. Abre Outlook Web → Configuración → Correo → Reenvío (enlace directo abajo).",
                        "2. Activa «Habilitar reenvío» hacia juangerenciagarcia@gmail.com (marcando «Conservar copia»).",
                        "3. Pulsa «Confirmar Reenvío Activo» abajo para activar el estado conectado y silenciar reintentos IMAP.",
                    ],
                    "action_type": "none" if hm_ok else "hotmail_forward",
                    "link": "https://outlook.live.com/mail/0/options/mail/forwarding",
                },
                {
                    "id": "ga4_unitec",
                    "name": "Google Analytics 4 — UNITEC USA (#533522460)",
                    "category": "Analítica Web",
                    "status": "connected" if ga4_unitec_ok else "pending",
                    "status_label": "🟢 CONECTADO EN VIVO" if ga4_unitec_ok else "🟡 FALTA ROL LECTOR EN #533522460",
                    "summary": "GA4 UNITEC (#533522460) y BuildingApp (#543661675) activos." if ga4_unitec_ok else "BuildingApp (#543661675) ya está en vivo. Falta agregar el correo de servicio como Lector en UNITEC (#533522460).",
                    "steps": [
                        "1. Copia el correo: firebase-adminsdk-fbsvc@chatbot-bi-front-desk.iam.gserviceaccount.com",
                        "2. En Google Analytics → Propiedad UNITEC USA (533522460) → Administrar → Gestión de accesos.",
                        "3. Agrégalo con rol Lector (Viewer) y pulsa «Probar GA4».",
                    ],
                    "action_type": "none" if ga4_unitec_ok else "ga4_copy",
                    "link": "https://analytics.google.com/",
                    "service_email": "firebase-adminsdk-fbsvc@chatbot-bi-front-desk.iam.gserviceaccount.com",
                },
                {
                    "id": "cameras_isapi",
                    "name": "Cámaras 24/7 — YOLO11n (80 Clases ONNX) & Agente LAN",
                    "category": "Seguridad & Personal",
                    "status": "connected" if cam_live_occ else "pending",
                    "status_label": "🟢 CONTANDO EN VIVO" if cam_live_occ else "🟡 YOLO11 ACTIVO (FALTA AGENTE LAN / 2 WIFI IDEO)",
                    "summary": (
                        occ.get("live_status_es")
                        if cam_live_occ
                        else f"Hik-Connect 53/55 online + Motor {cam_cv.get('active_detector') or 'onnxruntime-yolo11n'} (80 clases) activo en nube. Conecta hik_isapi_agent.py en la LAN para conteo continuo 24/7."
                    ),
                    "steps": [
                        f"1. Salud NVRs: {cam_sec.get('offline_devices', 0)} equipos offline (IDEO Wi-Fi) · {cam_sec.get('unencrypted_devices', 0)} sin cifrado (NVR USA).",
                        "2. En una PC/Mac en la red local del NVR ejecuta: python3 site_agent/hik_isapi_agent.py --host IP_NVR --user admin --password CLAVE --serial SERIAL --snapshots --poll-interval-sec 60",
                        "3. O prueba ahora mismo subiendo cualquier foto en 📹 Cámaras → 📸 Subir y Analizar Foto.",
                    ],
                    "action_type": "open_cameras",
                    "link": "#co:cameras",
                },
                {
                    "id": "garmin_trainingpeaks",
                    "name": "Vida Privada · Garmin Connect + TrainingPeaks + Oura",
                    "category": "Salud, Entrenamiento & Readiness",
                    "status": "connected" if wear_ok else "pending",
                    "status_label": "🟢 ENTRENAMIENTO CONECTADO" if wear_ok else "🟡 CONECTAR GARMIN / TRAININGPEAKS",
                    "summary": (
                        "Sincronizando entrenamientos realizados y plan semanal con cálculo de cumplimiento y Readiness."
                        if wear_ok
                        else "Conecta tu enlace iCal o CSV de TrainingPeaks y Garmin para cruzar entrenos realizados vs. planificados con tu Readiness diario."
                    ),
                    "steps": [
                        "1. En TrainingPeaks → Settings → Account → Calendar → copia tu enlace Calendar Sync (webcal://...).",
                        "2. Pégalo en 🏡 Vida Privada (o en /conectar Paso 6) para ver tu plan semanal, series y notas del coach.",
                        "3. Sube tu CSV de Garmin Connect (Activities.csv) o TrainingPeaks (Workout Summary) para comparar Plan vs. Hecho y cruzar con Sueño/HRV.",
                    ],
                    "action_type": "open_personal",
                    "link": "#co:personal",
                },
                {
                    "id": "ceo_computer",
                    "name": "Dispositivos del CEO (Windows · Mac/Freefall · Apple iPhone)",
                    "category": "Control Remoto Multi-Dispositivo",
                    "status": "connected" if pc_online else "pending",
                    "status_label": (
                        f"🟢 {len(pc_online)} ONLINE ({sum(1 for m in pc_list if m.get('platform_family')=='macos')} Mac · "
                        f"{sum(1 for m in pc_list if m.get('platform_family')=='windows')} Win · "
                        f"{sum(1 for m in pc_list if m.get('platform_family')=='iphone')} iPhone)"
                        if pc_online
                        else f"🟡 {len(pc_list)} VINCULADOS / ESPERANDO CONEXIÓN"
                    ),
                    "summary": (
                        f"{len(pc_online)} dispositivo(s) listos (Mac python3 + Freefall, Windows python, iPhone Shortcuts)."
                        if pc_online
                        else "Conecta tu Windows, Mac (Freefall / python3) o Apple iPhone (Atajos Siri) desde 💻 Dispositivos."
                    ),
                    "steps": [
                        "1. Abre 💻 Dispositivos y ejecuta 🧪 Smoke Test (Dry-Run).",
                        "2. En Mac usa python3 (o el instalador de 1 línea mac_freefall_setup.sh).",
                        "3. En Windows usa python ceo_computer_agent.py o en iPhone genera el Atajo Siri en 1 clic.",
                    ],
                    "action_type": "open_computer",
                    "link": "#co:computer",
                },
                {
                    "id": "nexus_crm",
                    "name": "Nexus CRM (Pablodd1/Task-Nexus-manager-upgraded)",
                    "category": "CRM & Pipeline",
                    "status": "connected" if nx_st.get("live_connected") else "pending",
                    "status_label": "🟢 FIRESTORE EN VIVO" if nx_st.get("live_connected") else "🟡 VERIFICAR SYNC",
                    "summary": f"{nx_st.get('last_sync_leads', 2504)} cuentas/leads activos sincronizados desde Cloud Firestore ({nx_st.get('last_sync_human') or 'en vivo'}).",
                    "steps": ["Sincronización directa cada 5 min desde Task-Nexus-manager-upgraded (legacy Nexus retirado)."],
                    "action_type": "none",
                    "link": "",
                },
                {
                    "id": "unitec_building",
                    "name": "UNITEC USA & BuildingApp (Firestore + GA4 #543661675)",
                    "category": "Operación & SaaS",
                    "status": "connected",
                    "status_label": "🟢 CONECTADO EN VIVO",
                    "summary": "Sesiones Recepcionista IA UNITEC, leads con teléfono, usuarios BuildingApp y renders IA en tiempo real.",
                    "steps": ["Conectado directamente a Cloud Firestore y GA4 Data API."],
                    "action_type": "none",
                    "link": "",
                },
                {
                    "id": "gmail",
                    "name": f"Gmail ({gm.get('email_address', 'juangerenciagarcia@gmail.com')})",
                    "category": "Correo Ejecutivo",
                    "status": "connected" if gm.get("connected") else "pending",
                    "status_label": "🟢 CONECTADO" if gm.get("connected") else "🔴 DESCONECTADO",
                    "summary": f"Última sync: {gm.get('last_sync_human', 'n/d')} · Estado: {gm.get('last_sync_status', 'ok')}",
                    "steps": ["Sincronización automática IMAP + envío SMTP activos."],
                    "action_type": "none",
                    "link": "",
                },
                {
                    "id": "hostinger",
                    "name": f"Hostinger ({ho.get('email_address', 'ceo@building-innovation.us')})",
                    "category": "Correo Ejecutivo",
                    "status": "connected" if ho.get("connected") else "pending",
                    "status_label": "🟢 CONECTADO" if ho.get("connected") else "🔴 DESCONECTADO",
                    "summary": f"Última sync: {ho.get('last_sync_human', 'n/d')} · Estado: {ho.get('last_sync_status', 'ok')}",
                    "steps": ["Sincronización automática IMAP + envío SMTP activos."],
                    "action_type": "none",
                    "link": "",
                },
                {
                    "id": "telegram_telnyx",
                    "name": "Telegram (@ceojefesitobot) & Voz/SMS Telnyx (+14752198133)",
                    "category": "Voz & Mensajería",
                    "status": "connected",
                    "status_label": "🟢 CONECTADO EN VIVO",
                    "summary": "Llamadas IA grabadas, SMS y alertas bidireccionales por Telegram activos 24/7.",
                    "steps": ["Operando en producción."],
                    "action_type": "none",
                    "link": "",
                },
            ]

            c_tot = len(conns)
            c_ok = sum(1 for c in conns if c["status"] == "connected")
            c_pend = sum(1 for c in conns if c["status"] == "pending")
            c_act = sum(1 for c in conns if c["status"] == "action_required")
            conn_payload = {
                "ok": True,
                "counts": {
                    "total": c_tot,
                    "connected": c_ok,
                    "pending": c_pend,
                    "action_required": c_act,
                    "pending_total": c_pend + c_act,
                },
                "connections": conns,
            }
            with _CONN_PENDING_LOCK:
                _CONN_PENDING_CACHE["ts"] = time.time()
                _CONN_PENDING_CACHE["payload"] = conn_payload
            self._send(200, conn_payload)
            return
        if path == "/api/dev_escalations":
            self._send(200, {"escalations": knowledge_store.list_dev_escalations()})
            return
        if path == "/api/events":
            self._send(200, {"events": knowledge_store.list_events()})
            return
        if path == "/api/calendar.ics":
            sp = (qs.get("space") or ["all"])[0]
            self._send(200, unified_life_os.export_calendar_ics(space=sp).encode("utf-8"), "text/calendar; charset=utf-8")
            return
        if path == "/api/export":
            self._send(200, knowledge_store.export_all())
            return

        if path in ("/", "/index.html", "/demo", "/demo.html", "/mock/demo.html", "/assistant", "/chat"):
            html = open(os.path.join(ROOT, "mock", "demo.html"), "rb").read()
            self._send(200, html, "text/html; charset=utf-8")
        elif path.rstrip("/") in ("/ceo-deck", "/deck", "/pitch", "/ceo-presentation"):
            html = open(os.path.join(ROOT, "mock", "ceo_deck.html"), "rb").read()
            self._send(200, html, "text/html; charset=utf-8")
        elif path.rstrip("/") in ("/conectar", "/conectar-juan", "/setup-juan"):
            html = open(os.path.join(ROOT, "mock", "conectar.html"), "rb").read()
            self._send(200, html, "text/html; charset=utf-8")
        elif path == "/robots.txt":
            raw = open(os.path.join(ROOT, "mock", "robots.txt"), "rb").read()
            self._send(200, raw, "text/plain; charset=utf-8")
        elif path == "/sitemap.xml":
            raw = open(os.path.join(ROOT, "mock", "sitemap.xml"), "rb").read()
            self._send(200, raw, "application/xml; charset=utf-8")
        elif path == "/llms.txt":
            raw = open(os.path.join(ROOT, "mock", "llms.txt"), "rb").read()
            self._send(200, raw, "text/plain; charset=utf-8")
        elif path.rstrip("/") in ("/website", "/web", "/presentacion", "/site", "/site.html", "/website-v1", "/website-v2", "/website-v3"):
            html = open(os.path.join(ROOT, "mock", "website.html"), "rb").read()
            self._send(200, html, "text/html; charset=utf-8")
        elif path.rstrip("/") in ("/instagram", "/ig", "/reels", "/carousel", "/social"):
            html = open(os.path.join(ROOT, "mock", "instagram.html"), "rb").read()
            self._send(200, html, "text/html; charset=utf-8")
        elif path.startswith("/css/"):
            rel = os.path.basename(path)
            fpath = os.path.join(ROOT, "mock", "css", rel)
            if os.path.isfile(fpath) and rel.endswith(".css"):
                self._send(200, open(fpath, "rb").read(), "text/css; charset=utf-8")
            else:
                self._send(404, {"error": "css not found"})
        elif path.startswith("/js/"):
            rel = os.path.basename(path)
            fpath = os.path.join(ROOT, "mock", "js", rel)
            if os.path.isfile(fpath) and rel.endswith(".js"):
                self._send(200, open(fpath, "rb").read(), "application/javascript; charset=utf-8")
            else:
                self._send(404, {"error": "js not found"})
        elif path.startswith("/assets/"):
            rel = os.path.basename(path)
            fpath = os.path.join(ROOT, "assets", rel)
            if os.path.isfile(fpath):
                ext = os.path.splitext(rel)[1].lower()
                mime = {
                    ".mp4": "video/mp4",
                    ".webm": "video/webm",
                    ".png": "image/png",
                    ".jpg": "image/jpeg",
                    ".jpeg": "image/jpeg",
                    ".svg": "image/svg+xml",
                    ".pdf": "application/pdf",
                }.get(ext, "application/octet-stream")
                self._send(200, open(fpath, "rb").read(), mime)
            else:
                self._send(404, {"error": "asset not found"})
        elif path == "/favicon.ico":
            self._send(204, b"", "image/x-icon")
        elif path == "/widgets/auth-gate.js":
            with open(os.path.join(ROOT, "widgets", "auth-gate.js"), "rb") as _jf:
                self._send(200, _jf.read(), "application/javascript; charset=utf-8")
        elif path.rstrip("/") == "/widgets/war-room-ui.js":
            with open(os.path.join(ROOT, "widgets", "war-room-ui.js"), "rb") as _jf:
                self._send(200, _jf.read(), "application/javascript; charset=utf-8")
        elif path.rstrip("/") == "/room" or path.startswith("/room/"):
            with open(os.path.join(ROOT, "mock", "war_room.html"), "rb") as _hf:
                self._send(200, _hf.read(), "text/html; charset=utf-8")
        elif path.rstrip("/") == "/api/rooms":
            self._send(200, war_room_engine.list_rooms())
        elif path.startswith("/api/rooms/"):
            rid, sub = self._parse_room_api(path)
            actor = getattr(self, "_room_actor", {"role": "ceo", "name": "CEO"})
            if not rid or not sub:
                self._send(404, {"ok": False, "error": "not_found"})
            elif sub == "state":
                since_q = int((qs.get("since_seq") or ["0"])[0] or 0)
                res = war_room_engine.get_room_state(rid, since_seq=since_q, viewer_role=actor["role"], viewer_name=actor["name"])
                self._send(200 if res.get("ok") else 404, res)
            elif sub == "muse_pulse":
                res = war_room_engine.build_muse_pulse(rid)
                self._send(200 if res.get("ok") else 404, res)
            elif sub == "call_config":
                self._send(200, war_room_engine.get_call_config(rid, participant_name=actor["name"] or "Guest", role=actor["role"]))
            elif sub == "signals":
                peer = (qs.get("peer_id") or [""])[0]
                after_i = int((qs.get("after_id") or ["0"])[0] or 0)
                self._send(200, war_room_engine.poll_webrtc_signals(rid, peer, after_id=after_i))
            elif sub.startswith("recordings/"):
                fname = os.path.basename(urllib.parse.unquote(sub.split("/", 1)[1]))
                safe_rid = re.sub(r"[^A-Za-z0-9_-]", "", rid)
                room_dir = os.path.realpath(os.path.join(ROOT, "data", "room_recordings", safe_rid))
                target = os.path.realpath(os.path.join(room_dir, fname))
                if target.startswith(room_dir + os.sep) and os.path.isfile(target):
                    ext = os.path.splitext(fname)[1].lower()
                    mime = {".webm": "video/webm", ".m4a": "audio/mp4", ".mp4": "video/mp4", ".mp3": "audio/mpeg", ".ogg": "audio/ogg", ".wav": "audio/wav"}.get(ext, "application/octet-stream")
                    with open(target, "rb") as _rf:
                        self._send(200, _rf.read(), mime)
                else:
                    self._send(404, {"ok": False, "error": "recording_not_found"})
            else:
                self._send(404, {"ok": False, "error": "not_found"})
        elif path.rstrip("/") == "/widgets/lajefatura-widget.js":
            js = open(os.path.join(ROOT, "widgets", "lajefatura-widget.js"), "rb").read()
            self._send(200, js, "application/javascript; charset=utf-8")
        elif path.rstrip("/") == "/widgets/brain-network-3d.js":
            js = open(os.path.join(ROOT, "widgets", "brain-network-3d.js"), "rb").read()
            self._send(200, js, "application/javascript; charset=utf-8")
        elif path.rstrip("/") == "/widgets/clean-workspace-ui.js":
            js_p = os.path.join(ROOT, "widgets", "clean-workspace-ui.js")
            self._send(200, open(js_p, "rb").read(), "application/javascript; charset=utf-8")
        elif path.rstrip("/") == "/widgets/spark-copilot.js":
            js_p = os.path.join(ROOT, "widgets", "spark-copilot.js")
            self._send(200, open(js_p, "rb").read(), "application/javascript; charset=utf-8")
        elif path.rstrip("/") == "/widgets/ceo-splash-3d.js":
            js = open(os.path.join(ROOT, "widgets", "ceo-splash-3d.js"), "rb").read()
            self._send(200, js, "application/javascript; charset=utf-8")
        elif path.rstrip("/") == "/widgets/live-review-beacon.js":
            js = open(os.path.join(ROOT, "widgets", "live-review-beacon.js"), "rb").read()
            self._send(200, js, "application/javascript; charset=utf-8")
        elif path.rstrip("/") == "/widgets/yellow-note-and-web-skill.js":
            js = open(os.path.join(ROOT, "widgets", "yellow-note-and-web-skill.js"), "rb").read()
            self._send(200, js, "application/javascript; charset=utf-8")
        elif path == "/api/nexus/summary":
            self._send(200, nexus_ingest.summary())
        elif path == "/api/unitec/summary":
            force = (qs.get("refresh") or ["0"])[0] == "1"
            self._send(200, unitec_ingest.summary(force_live=force))
        elif path == "/api/buildingapp/summary":
            force = (qs.get("refresh") or ["0"])[0] == "1"
            self._send(200, buildingapp_ingest.summary(force_live=force))
        elif path == "/api/cameras/report":
            day = (qs.get("date") or [None])[0]
            mode = (qs.get("mode") or qs.get("example") or ["live"])[0]
            demo_q = (qs.get("demo") or ["0"])[0] == "1"
            self._send(200, camera_report.get_report(day, mode=mode, include_demo=demo_q))
        elif path == "/api/cameras/vigilant":
            day = (qs.get("date") or [None])[0]
            demo_q = (qs.get("demo") or ["0"])[0] == "1"
            self._send(200, camera_report.build_vigilant_mode_telemetry(day, include_demo=demo_q))
        elif path in ("/api/cameras/jev/decide", "/api/cameras/jev"):
            day = (qs.get("date") or [None])[0]
            demo_q = (qs.get("demo") or ["0"])[0] == "1"
            vig = camera_report.build_vigilant_mode_telemetry(day, include_demo=demo_q)
            self._send(200, vig.get("jev_ai") or {"ok": False})
        elif path in ("/api/cameras/sam3", "/api/cameras/sam3/logs"):
            day = (qs.get("date") or [None])[0]
            demo_q = (qs.get("demo") or ["0"])[0] == "1"
            self._send(200, sam3_tracker_engine.get_sam3_telemetry_and_logs(day, include_demo=demo_q))
        elif path == "/api/cameras/people_breaks":
            day = (qs.get("date") or [None])[0]
            demo_q = (qs.get("demo") or ["0"])[0] == "1"
            self._send(200, sam3_tracker_engine.get_people_breaks_report(day, include_demo=demo_q))
        elif path == "/api/cameras/cv_status":
            import camera_cv_engine
            self._send(200, {"ok": True, "cv_stack": camera_cv_engine.get_cv_stack_status()})
        elif path == "/api/cameras/cv_latest_frame":
            import camera_cv_engine
            self._send(200, camera_cv_engine.get_latest_analyzed_frame())
        elif path == "/api/cameras/ceo_deep_report":
            import camera_cv_engine
            day = (qs.get("date") or [None])[0]
            site_q = (qs.get("site") or ["all"])[0]
            lang_q = (qs.get("lang") or ["es"])[0]
            self._send(200, camera_cv_engine.build_ceo_deep_report(day=day, site=site_q, lang=lang_q))
        elif path == "/api/cameras/repeat_entities":
            import camera_cv_engine
            cat_q = (qs.get("category") or ["all"])[0]
            min_v = int((qs.get("min_visits") or ["2"])[0] or 2)
            lim_q = int((qs.get("limit") or ["50"])[0] or 50)
            self._send(200, camera_cv_engine.list_repeat_entities(category=cat_q, min_visits=min_v, limit=lim_q))
        elif path == "/api/cameras/report.pdf":
            day = (qs.get("date") or [None])[0]
            mode = (qs.get("mode") or ["live"])[0]
            lang_q = (qs.get("lang") or ["es"])[0]
            pdf_bytes = camera_report.build_camera_pdf(day=day, mode=mode, lang=lang_q)
            ctype = "application/pdf" if pdf_bytes[:4] == b"%PDF" else "text/markdown; charset=utf-8"
            self._send(200, pdf_bytes, ctype)
        elif path == "/api/cameras/minimal_kpis":
            day = (qs.get("date") or [None])[0]
            demo_q = (qs.get("demo") or ["0"])[0] == "1"
            self._send(200, camera_report.build_minimal_kpis(day=day, include_demo=demo_q))
        elif path in ("/api/cameras/status", "/api/cameras/hikconnect"):
            force = (qs.get("refresh") or ["0"])[0] == "1"
            st = cameras.status(os.path.join(SAMPLES, "cameras.json"), force=force)
            self._send(200, camera_report.enrich_status_payload(st))
        elif path == "/api/comms/inbox":
            force_sync = (qs.get("refresh") or ["0"])[0] == "1"
            _maybe_auto_refresh_emails(force=force_sync)
            ch_f = (qs.get("channel") or [None])[0]
            inc_noise = (qs.get("include_noise") or ["0"])[0].lower() in ("1", "true", "yes")
            self._send(200, comms_brain.list_inbox_with_drafts(channel_filter=ch_f, include_noise=inc_noise))
        elif path == "/api/nexus/status":
            self._send(200, {"ok": True, **nexus_ingest.get_sync_status()})
        elif path in ("/api/texts/inbox", "/api/telegram/inbox"):
            co = (qs.get("company") or ["all"])[0]
            msgs = text_messaging.list_messages(company=co)
            self._send(200, {
                "ok": True,
                "messages": msgs,
                "items": msgs,
                "count": len(msgs),
                "draft_count": sum(1 for m in msgs if m.get("status") not in ("sent", "replied")),
                "whatsapp_removed": True,
                "watchlist": text_messaging.list_watchlist(),
                "status": text_messaging.get_meta_status(),
            })
        elif path in ("/api/calls/list", "/api/calls"):
            co = (qs.get("company") or ["all"])[0]
            direction = (qs.get("direction") or [None])[0]
            demo_q = (qs.get("demo") or ["0"])[0] == "1"
            self._send(200, voice_calls_engine.list_voice_calls(company=co, direction=direction, include_demo=demo_q))
        elif path in ("/api/whatsapp/status", "/api/telegram/status"):
            self._send(200, text_messaging.get_meta_status())
        elif path == "/api/whatsapp/bridge_status":
            self._send(200, meta_whatsapp.get_status())
        elif path == "/api/whatsapp/webhook":
            code, challenge = meta_whatsapp.verify_webhook(qs)
            self._send(code, challenge.encode("utf-8"), "text/plain; charset=utf-8")
        elif path == "/api/google/status":
            self._send(200, google_workspace.get_status())
        elif path == "/api/ceo/live_onboarding_status":
            self._send(200, ceo_live_onboarding.get_live_onboarding_status())
        elif path == "/api/calls/telephony_status":
            self._send(200, voice_calls_engine.get_telephony_status())
        elif path == "/api/calls/contacts":
            q_c = (qs.get("q") or [""])[0]
            only_us = (qs.get("only_us") or ["0"])[0] in ("1", "true")
            self._send(200, voice_calls_engine.list_ceo_contacts(query=q_c, only_us=only_us))
        elif path == "/api/calls/training":
            self._send(200, voice_calls_engine.get_voice_ai_training_state())
        elif path == "/api/calendar/settings":
            self._send(200, knowledge_store.get_calendar_automation_settings())
        elif path == "/api/ceo/reminders":
            self._send(200, {"reminders": ceo_action_brain.list_reminders()})
        elif path == "/api/ceo/ideas":
            self._send(200, {"ideas": ceo_action_brain.list_ideas()})
        elif path == "/api/ceo/followups":
            self._send(200, {"followups": ceo_action_brain.list_followups()})
        elif path == "/api/ceo/watchdog":
            co = (qs.get("company") or ["all"])[0]
            self._send(200, ceo_action_brain.get_executive_watchdog_alerts(company=co))
        elif path == "/api/ceo/project_memory":
            co = (qs.get("company") or ["all"])[0]
            self._send(200, knowledge_store.get_project_memory(company=co, limit=30))
        elif path == "/api/ceo/feedback":
            co = (qs.get("company") or ["all"])[0]
            self._send(200, {"ok": True, "items": knowledge_store.list_feedback_requests(company=co, limit=25)})
        elif path == "/api/live/state":
            co = (qs.get("company") or ["all"])[0]
            self._send(200, knowledge_store.get_live_company_state(company=co))
        elif path == "/api/ceo/company_learn":
            co = (qs.get("company") or ["all"])[0]
            self._send(200, {"ok": True, "facts": knowledge_store.list_company_facts(company=co, limit=30)})
        elif path == "/api/functions/catalog":
            q_match = (qs.get("q") or [""])[0].strip()
            cat = functions_catalog.get_catalog()
            matched = functions_catalog.match_function(q_match) if q_match else None
            self._send(200, {"ok": True, "count": len(cat), "functions": cat, "matched": matched})
        elif path in ("/api/ga4/summary", "/api/ga4/live"):
            pid = (qs.get("property_id") or [""])[0]
            self._send(200, ga4_ingest.fetch_live_ga4(property_id_override=pid))
        elif path == "/api/reports/daily_brief":
            slot = (qs.get("slot") or ["morning"])[0]
            force = (qs.get("refresh") or ["0"])[0] == "1"
            self._send(200, daily_brief_pusher.build_brief(slot=slot, force_live=force))
        elif path == "/api/reports/company_daily":
            co = (qs.get("company") or [""])[0]
            if co:
                rep = daily_company_reports.build_company_report(company_slug=co, lang=lang_q)
                rep.pop("chart_bytes", None)
                self._send(200, rep)
            else:
                self._send(200, daily_company_reports.list_archived_reports())
        elif path == "/api/reports/company_daily/html":
            co = (qs.get("company") or ["building"])[0]
            rep = daily_company_reports.build_company_report(company_slug=co, lang=lang_q)
            self._send(200, rep["html_preview_es"].encode("utf-8"), "text/html; charset=utf-8")
        elif path == "/api/google/auth_url":
            env_redir = os.environ.get("GOOGLE_REDIRECT_URI", "").strip()
            host = self.headers.get("Host", f"localhost:{PORT}")
            proto = "https" if (self.headers.get("X-Forwarded-Proto", "").lower() == "https") else "http"
            redir = env_redir or f"{proto}://{host}/api/google/oauth2callback"
            self._send(200, google_workspace.get_oauth_url(redir))
        elif path == "/api/google/oauth2callback":
            import html as _html
            code_q = (qs.get("code") or [""])[0]
            env_redir = os.environ.get("GOOGLE_REDIRECT_URI", "").strip()
            host = self.headers.get("Host", f"localhost:{PORT}")
            proto = "https" if (self.headers.get("X-Forwarded-Proto", "").lower() == "https") else "http"
            redir = env_redir or f"{proto}://{host}/api/google/oauth2callback"
            res = google_workspace.exchange_oauth_code(code_q, redir)
            safe_detail = _html.escape(str(res.get("email") or res.get("error", "")), quote=True)
            html_msg = (
                "<html><body style='font-family:sans-serif;background:#070B14;color:#F8FAFC;padding:40px;text-align:center'>"
                f"<h2>{'Conectado: Cuenta Google' if res.get('ok') else 'Error de OAuth'}</h2>"
                f"<p>{safe_detail}</p>"
                "<p><a href='/' style='color:#10B981'>Volver a Mission Control</a></p></body></html>"
            )
            self._send(200 if res.get("ok") else 400, html_msg.encode("utf-8"), "text/html; charset=utf-8")
        elif path == "/api/behavior/state":
            slot = (qs.get("slot") or [None])[0]
            self._send(200, behavior_brain.get_state(slot=slot))
        elif path.startswith("/api/calls/recording/"):
            # H5: Safe path-traversal guard + HTTP Range (206 Partial Content) for Safari seeking
            fname = os.path.basename(urllib.parse.unquote(path))
            rec_dir = os.path.realpath(os.path.join(ROOT, "data", "call_recordings"))
            rec_path = os.path.realpath(os.path.join(rec_dir, fname))
            if not (fname and rec_path.startswith(rec_dir + os.sep) and os.path.isfile(rec_path)):
                self._send(404, {"error": "recording not found"})
                return
            ctype = "audio/wav" if fname.lower().endswith(".wav") else "audio/mpeg"
            total_len = os.path.getsize(rec_path)
            rng_hdr = (self.headers.get("Range") or "").strip()
            if rng_hdr:
                m_rng = re.fullmatch(r"bytes=(\d*)-(\d*)", rng_hdr)
                s_raw, e_raw = (m_rng.group(1), m_rng.group(2)) if m_rng else ("", "")
                rng_ok = False
                start, end = 0, 0
                if m_rng and total_len > 0 and (s_raw or e_raw):
                    if s_raw and not e_raw:
                        start = int(s_raw)
                        end = total_len - 1
                        rng_ok = start < total_len
                    elif not s_raw and e_raw:
                        suffix = int(e_raw)
                        if suffix > 0:
                            start = max(0, total_len - suffix)
                            end = total_len - 1
                            rng_ok = True
                    else:
                        start = int(s_raw)
                        end = int(e_raw)
                        if start < total_len and end >= start:
                            end = min(end, total_len - 1)
                            rng_ok = True
                if not rng_ok:
                    self.send_response(416)
                    self.send_header("Accept-Ranges", "bytes")
                    self.send_header("Content-Range", f"bytes */{total_len}")
                    self.send_header("Content-Length", "0")
                    self.send_header("Cache-Control", "no-store")
                    self.end_headers()
                    return
                chunk_len = (end - start) + 1
                with open(rec_path, "rb") as rf:
                    rf.seek(start)
                    chunk = rf.read(chunk_len)
                self.send_response(206)
                self.send_header("Content-Type", ctype)
                self.send_header("Accept-Ranges", "bytes")
                self.send_header("Content-Range", f"bytes {start}-{end}/{total_len}")
                self.send_header("Content-Length", str(len(chunk)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(chunk)
            else:
                with open(rec_path, "rb") as rf:
                    raw_audio = rf.read()
                self.send_response(200)
                self.send_header("Content-Type", ctype)
                self.send_header("Accept-Ranges", "bytes")
                self.send_header("Content-Length", str(len(raw_audio)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(raw_audio)
        elif path == "/api/health":
            import alerts_pause
            import computer_control_bridge
            # Never trigger billed live LLM calls from an unauthenticated health probe
            live_flag = ((qs.get("live") or ["0"])[0] == "1") and mc_auth.request_authenticated(self.headers)
            try:
                ov = computer_control_bridge.get_overview(limit_commands=1, include_screenshots=False)
                dev_sum = ov.get("counts") or {}
            except Exception:
                dev_sum = {}
            db_ok = False
            try:
                import sqlite3 as _sq_h
                _hp = os.environ.get("MC_DB_PATH") or os.path.join(ROOT, "data", "mc.db")
                with _sq_h.connect(_hp, timeout=3.0) as _hc:
                    _hc.execute("SELECT 1").fetchone()
                db_ok = True
            except Exception:
                db_ok = False
            commit_sha = (os.environ.get("RAILWAY_GIT_COMMIT_SHA") or "")[:7]
            if not commit_sha:
                try:
                    import subprocess as _sp
                    commit_sha = _sp.check_output(["git", "-C", ROOT, "rev-parse", "--short", "HEAD"], stderr=_sp.DEVNULL, timeout=2).decode().strip()
                except Exception:
                    commit_sha = "unknown"
            self._send(200 if db_ok else 503, {
                "ok": bool(db_ok),
                "db_ok": db_ok,
                "service": "la-jefatura-suite",
                "version": "20261229a",
                "commit_sha": commit_sha,
                "deployment_id": os.environ.get("RAILWAY_DEPLOYMENT_ID", ""),
                "port": PORT,
                "alerts_pause": alerts_pause.get_pause_status(),
                "devices_summary": dev_sum,
                "llm": llm_router.health_probe(live_call=live_flag),
            })
        elif path == "/api/version":
            commit_sha = (os.environ.get("RAILWAY_GIT_COMMIT_SHA") or "")[:7] or "unknown"
            self._send(200, {
                "ok": True,
                "service": "la-jefatura-suite",
                "version": "20261221c",
                "commit_sha": commit_sha,
                "deployment_id": os.environ.get("RAILWAY_DEPLOYMENT_ID", ""),
                "ts": time.time(),
            })
        elif path == "/api/alerts/pause":
            import alerts_pause
            self._send(200, {"ok": True, **alerts_pause.get_pause_status()})
        elif path == "/api/computer/overview":
            import computer_control_bridge
            inc_shot = (qs.get("screenshots") or ["1"])[0] != "0"
            self._send(200, computer_control_bridge.get_overview(include_screenshots=inc_shot))
        elif path == "/api/computer/smoke_test":
            import computer_control_bridge
            self._send(200, computer_control_bridge.run_smoke_test(include_live_probe=True))
        elif path == "/api/computer/mac_freefall_setup.sh":
            import computer_control_bridge
            sh_src = computer_control_bridge.get_mac_freefall_setup_script()
            self._send(200, sh_src.encode("utf-8"), "text/x-shellscript; charset=utf-8")
        elif path == "/api/computer/iphone_poll":
            import computer_control_bridge
            mid = (qs.get("machine_id") or [""])[0]
            tok = (qs.get("token") or qs.get("machine_token") or [""])[0]
            res = computer_control_bridge.agent_heartbeat_and_poll(
                machine_id=mid, machine_token=tok, os_platform="Apple iPhone (iOS Shortcuts)"
            )
            self._send(200 if res.get("ok") else 401, res)
        elif path == "/api/computer/agent.py":
            agent_fp = os.path.join(ROOT, "site_agent", "ceo_computer_agent.py")
            if os.path.isfile(agent_fp):
                self._send(200, open(agent_fp, "rb").read(), "text/x-python; charset=utf-8")
            else:
                self._send(404, {"error": "agent script not found"})
        elif path == "/api/ceo/csuite_intelligence":
            co = (qs.get("company") or ["all"])[0]
            ref = (qs.get("refresh") or ["0"])[0] == "1"
            ai_on = (qs.get("ai") or ["1"])[0] != "0"
            self._send(200, csuite_intelligence.build_csuite_boardroom(
                company=co, force_refresh=ref, include_ai_brief=ai_on
            ))
        elif path == "/api/assistant/queue":
            import spark_followup_engine
            self._send(200, spark_followup_engine.get_active_queue(include_turns=True))
        elif path == "/api/assistant/pulse":
            import spark_followup_engine
            self._send(200, spark_followup_engine.get_pulse())
        elif path == "/api/assistant/audit_log":
            import spark_followup_engine
            lim = int((qs.get("limit") or ["40"])[0] or 40)
            self._send(200, {
                "ok": True,
                "entries": spark_followup_engine.build_unified_audit_log(limit=lim),
                "memories": unified_life_os.recall(space="all", limit=30),
            })
        elif path == "/api/assistant/splash_brief":
            import spark_followup_engine
            lang = (qs.get("lang") or ["es"])[0]
            self._send(200, spark_followup_engine.build_splash_proactive_brief(lang=lang))
        elif path == "/api/mcp/tools":
            self._send(200, {"ok": True, "tools": csuite_intelligence.list_mcp_tools()})
        elif path == "/api/crm/twenty/status":
            self._send(200, twenty_crm_sync.get_status())
        elif path == "/api/llm/observability":
            hrs = int((qs.get("hours") or ["24"])[0] or 24)
            lim = int((qs.get("limit") or ["30"])[0] or 30)
            self._send(200, llm_observability.summary(hours=hrs, limit=lim))
        elif path == "/api/os/space":
            sp = (qs.get("space") or ["all"])[0]
            self._send(200, unified_life_os.get_space_overview(space=sp))
        elif path == "/api/os/memory":
            sp = (qs.get("space") or ["all"])[0]
            q_mem = (qs.get("q") or [""])[0]
            lim = int((qs.get("limit") or ["20"])[0] or 20)
            self._send(200, {"ok": True, "space": sp, "items": unified_life_os.recall(query=q_mem, space=sp, limit=lim)})
        elif path == "/api/os/gatekeeper":
            self._send(200, unified_life_os.get_email_gatekeeper_summary())
        elif path == "/api/os/meeting_prep":
            hrs = int((qs.get("hours") or ["24"])[0] or 24)
            self._send(200, unified_life_os.build_meeting_prep(hours=hrs))
        elif path == "/api/os/browser_tasks":
            self._send(200, unified_life_os.list_browser_tasks())
        elif path == "/api/os/wellness":
            dt_q = (qs.get("date") or [None])[0]
            ov = unified_life_os.get_wellness_overview(log_date=dt_q)
            ov["wearables"] = unified_life_os.get_wearables_status()
            self._send(200, ov)
        elif path == "/api/os/wellness/wearables":
            self._send(200, unified_life_os.get_wearables_status())
        elif path == "/api/onboarding/state":
            self._send(200, _get_onboarding())
        elif path == "/api/report.pdf":
            import uuid as _uuid_pdf2
            company = (qs.get("company") or ["Building Innovation"])[0]
            lang = (qs.get("lang") or ["es"])[0]
            out = os.path.join(tempfile.gettempdir(), f"_demo_report_{_uuid_pdf2.uuid4().hex}.pdf")
            built_path = reports_pdf.build_report(company, SAMPLES, out, lang=lang)
            try:
                with open(built_path, "rb") as _pf:
                    pdf = _pf.read()
                ctype = "application/pdf" if built_path.endswith(".pdf") else "text/markdown; charset=utf-8"
                self._send(200, pdf, ctype)
            finally:
                for p_rm in (out, built_path):
                    try:
                        if p_rm and os.path.isfile(p_rm):
                            os.remove(p_rm)
                    except OSError:
                        pass
        else:
            self._send(404, {"error": "not found"})

    def do_POST(self):
        self._t0_req = time.perf_counter()
        self._req_body_parsed = None
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        qs = urllib.parse.parse_qs(parsed.query)
        if not self._gate(path, qs):
            return
        try:
            n = int(self.headers.get("Content-Length", 0))
        except (TypeError, ValueError):
            self._send(400, {"ok": False, "error": "invalid Content-Length"})
            return
        is_rec_upload = bool(re.match(r"^/api/rooms/[A-Za-z0-9_-]+/sessions/[A-Za-z0-9_-]+/upload_recording$", path))
        max_bytes = (26 * 1024 * 1024) if is_rec_upload else self.MAX_BODY_BYTES
        if n < 0 or n > max_bytes:
            self._send(413, {"ok": False, "error": f"payload too large (max {max_bytes} bytes)"})
            return
        raw_body = self.rfile.read(n) if n > 0 else b""
        ctype_in = (self.headers.get("Content-Type") or "").lower()
        if is_rec_upload and not ctype_in.startswith("application/json"):
            m_up = re.match(r"^/api/rooms/([A-Za-z0-9_-]+)/sessions/([A-Za-z0-9_-]+)/upload_recording$", path)
            dur_q = int((qs.get("duration_sec") or ["0"])[0] or 0)
            res = war_room_engine.save_recording_upload(m_up.group(1), m_up.group(2), raw_body, mime_type=ctype_in or "audio/webm", duration_sec=dur_q)
            self._send(200 if res.get("ok") else 400, res)
            return
        if "application/x-www-form-urlencoded" in ctype_in:
            parsed_form = urllib.parse.parse_qs(raw_body.decode("utf-8", errors="replace"))
            body = {k: (v[0] if v else "") for k, v in parsed_form.items()}
        else:
            try:
                body = json.loads(raw_body or b"{}")
            except ValueError:
                self._send(400, {"error": "invalid JSON"})
                return
        if not isinstance(body, dict):
            self._send(400, {"ok": False, "error": "JSON body must be an object"})
            return
        self._req_body_parsed = body

        if path == "/api/auth/login":
            self._skip_http_telemetry = True
            client_ip = (
                (self.headers.get("Cf-Connecting-Ip") or "").strip()
                or (self.headers.get("X-Forwarded-For") or "").split(",")[0].strip()
                or (self.client_address[0] if self.client_address else "unknown")
            )
            allowed, retry_after = mc_auth.check_login_rate_limit(client_ip)
            if not allowed:
                self._send(429, {"ok": False, "error": "too_many_attempts", "retry_after_sec": retry_after}, extra_headers={"Retry-After": str(retry_after)})
                return
            supplied = str(body.get("token") or body.get("password") or "").strip()
            if mc_auth.token_ok(supplied):
                mc_auth.clear_login_failures(client_ip)
                is_https = (self.headers.get("X-Forwarded-Proto", "").lower() == "https")
                cookie_val = mc_auth.create_session_cookie_value(actor="owner", tenant="default")
                self._send(
                    200,
                    {"ok": True, "authenticated": True},
                    extra_headers={"Set-Cookie": mc_auth.build_set_cookie_header(cookie_val, secure=is_https)},
                )
            else:
                mc_auth.record_login_failure(client_ip)
                self._send(401, {"ok": False, "error": "invalid_credentials"})
            return
        if path == "/api/auth/logout":
            is_https = (self.headers.get("X-Forwarded-Proto", "").lower() == "https")
            self._send(
                200,
                {"ok": True, "authenticated": False},
                extra_headers={"Set-Cookie": mc_auth.build_clear_cookie_header(secure=is_https)},
            )
            return
        if path == "/api/rooms/invite/redeem":
            self._skip_http_telemetry = True
            rid = str(body.get("room_id") or "").strip()
            tok = str(body.get("invite") or body.get("token") or "").strip()
            res = war_room_engine.redeem_invite(rid, tok)
            if not res.get("ok"):
                self._send(403, res)
                return
            is_https = (self.headers.get("X-Forwarded-Proto", "").lower() == "https")
            rc = mc_auth.create_room_session_cookie_value(res["room_id"], res["invite_id"], res["staff_name"], res["role"])
            self._send(
                200,
                {"ok": True, "room_id": res["room_id"], "staff_name": res["staff_name"], "role": res["role"]},
                extra_headers={"Set-Cookie": mc_auth.build_room_set_cookie_header(rc, secure=is_https)},
            )
            return
        if path.rstrip("/") == "/api/rooms":
            res = war_room_engine.create_room(
                title=str(body.get("title") or "War Room Ejecutivo"),
                company=str(body.get("company") or "all"),
                linked_task_id=str(body.get("linked_task_id") or ""),
                auto_checkmark=bool(body.get("auto_checkmark")),
                created_by=str(body.get("created_by") or "CEO"),
            )
            self._send(200 if res.get("ok") else 400, res)
            return
        if path.startswith("/api/rooms/"):
            rid, sub = self._parse_room_api(path)
            actor = getattr(self, "_room_actor", {"role": "ceo", "name": "CEO"})
            a_name = str(actor.get("name") or "CEO")
            a_role = str(actor.get("role") or "ceo")
            if not rid or not sub:
                self._send(404, {"ok": False, "error": "not_found"})
                return
            if sub == "settings":
                res = war_room_engine.update_room_settings(rid, auto_checkmark=body.get("auto_checkmark"), title=body.get("title"))
                self._send(200 if res.get("ok") else 400, res)
                return
            if sub == "invites":
                host = self.headers.get("Host", f"localhost:{PORT}")
                proto = "https" if (self.headers.get("X-Forwarded-Proto", "").lower() == "https") else "http"
                portal = os.environ.get("PUBLIC_PORTAL_URL", "").strip() or f"{proto}://{host}"
                res = war_room_engine.create_invite(
                    rid,
                    staff_name=str(body.get("staff_name") or ""),
                    staff_email=str(body.get("staff_email") or ""),
                    staff_phone=str(body.get("staff_phone") or ""),
                    role=str(body.get("role") or "staff"),
                    ttl_hours=int(body.get("ttl_hours") or 168),
                    portal_url=portal,
                )
                self._send(200 if res.get("ok") else 400, res)
                return
            if sub == "invites/revoke":
                res = war_room_engine.revoke_invite(rid, str(body.get("invite_id") or ""))
                self._send(200 if res.get("ok") else 400, res)
                return
            if sub == "stickies":
                res = war_room_engine.upsert_sticky(
                    rid,
                    text=str(body.get("text") or ""),
                    kind=str(body.get("kind") or "idea"),
                    color=str(body.get("color") or ""),
                    pos_x=int(body.get("pos_x") if body.get("pos_x") is not None else 40),
                    pos_y=int(body.get("pos_y") if body.get("pos_y") is not None else 40),
                    author_name=a_name,
                    author_role=a_role,
                    sticky_id=str(body.get("sticky_id") or ""),
                )
                self._send(200 if res.get("ok") else 400, res)
                return
            if sub == "stickies/move":
                res = war_room_engine.move_sticky(rid, str(body.get("sticky_id") or ""), int(body.get("pos_x") or 0), int(body.get("pos_y") or 0))
                self._send(200 if res.get("ok") else 400, res)
                return
            if sub == "stickies/vote":
                res = war_room_engine.vote_sticky(rid, str(body.get("sticky_id") or ""), a_name)
                self._send(200 if res.get("ok") else 400, res)
                return
            if sub == "stickies/archive":
                res = war_room_engine.archive_sticky(rid, str(body.get("sticky_id") or ""))
                self._send(200 if res.get("ok") else 400, res)
                return
            if sub == "stickies/promote":
                res = war_room_engine.promote_sticky_to_task(
                    rid,
                    sticky_id=str(body.get("sticky_id") or ""),
                    assigned_to=str(body.get("assigned_to") or ""),
                    contact=str(body.get("contact") or ""),
                    channel=str(body.get("channel") or "war_room"),
                    is_urgent=bool(body.get("is_urgent")),
                    due_hours=float(body.get("due_hours") or 2.0),
                    actor=a_name,
                )
                self._send(200 if res.get("ok") else 400, res)
                return
            if sub == "chat":
                res = war_room_engine.post_chat_message(
                    rid,
                    sender_name=a_name,
                    sender_role=a_role,
                    text=str(body.get("text") or ""),
                    reply_to_sticky_id=str(body.get("reply_to_sticky_id") or ""),
                    reply_to_item_id=str(body.get("reply_to_item_id") or ""),
                )
                self._send(200 if res.get("ok") else 400, res)
                return
            if sub == "task_reply":
                res = war_room_engine.evaluate_and_record_staff_answer(
                    rid,
                    item_id=str(body.get("item_id") or ""),
                    sender_name=a_name if a_role != "ceo" else str(body.get("sender") or "Equipo"),
                    answer_text=str(body.get("message") or body.get("text") or ""),
                    channel=str(body.get("channel") or "war_room"),
                )
                self._send(200 if res.get("ok") else 400, res)
                return
            if sub == "tasks/add":
                import yellow_note_checklist as ync
                room_st = war_room_engine.get_room_state(rid, viewer_role="ceo")
                if not room_st.get("ok"):
                    self._send(404, room_st)
                    return
                tid = room_st["room"]["linked_task_id"]
                assigned = str(body.get("assigned_to") or "").strip()
                contact = str(body.get("contact") or assigned).strip()
                ch = str(body.get("channel") or "war_room").strip()
                is_urg = bool(body.get("is_urgent"))
                yn_r = ync.add_checklist_item(tid, str(body.get("text") or ""), channel_tag="urgent" if is_urg else ("whatsapp" if ch == "whatsapp" else ("call" if ch == "call" else "todo")), contact=assigned, pin_on_screen=True)
                iid = str(yn_r.get("added_item_id") or "")
                if iid:
                    try:
                        ync.update_item_assignment_meta(iid, assigned_to=assigned, contact=contact, is_urgent=is_urg)
                    except Exception:
                        pass
                    war_room_engine._arm_followup_safe(assigned or "Equipo", str(body.get("text") or ""), room_st["room"]["company"], ch, contact, iid, due_hours=float(body.get("due_hours") or 2.0))
                self._send(200 if yn_r.get("ok") else 400, {**yn_r, "muse_pulse": war_room_engine.build_muse_pulse(rid)})
                return
            if sub == "tasks/approve_close":
                import yellow_note_checklist as ync
                res = ync.approve_and_close_item(str(body.get("item_id") or ""), actor=a_name, note=str(body.get("note") or ""))
                self._send(200 if res.get("ok") else 400, {**res, "muse_pulse": war_room_engine.build_muse_pulse(rid)})
                return
            if sub == "sessions/start":
                res = war_room_engine.start_call_session(rid, mode=str(body.get("mode") or "video"), started_by=a_name, consent_accepted=bool(body.get("consent_accepted")))
                self._send(200 if res.get("ok") else 400, res)
                return
            m_con = re.match(r"^sessions/([A-Za-z0-9_-]+)/consent$", sub)
            if m_con:
                res = war_room_engine.record_participant_consent(rid, m_con.group(1), a_name, role=a_role)
                self._send(200 if res.get("ok") else 400, res)
                return
            m_up = re.match(r"^sessions/([A-Za-z0-9_-]+)/upload_recording$", sub)
            if m_up:
                raw_b64 = str(body.get("recording_b64") or "")
                try:
                    raw_bytes = base64.b64decode(raw_b64) if raw_b64 else b""
                except Exception:
                    raw_bytes = b""
                res = war_room_engine.save_recording_upload(rid, m_up.group(1), raw_bytes, mime_type=str(body.get("mime_type") or "audio/webm"), duration_sec=int(body.get("duration_sec") or 0))
                self._send(200 if res.get("ok") else 400, res)
                return
            m_pr = re.match(r"^sessions/([A-Za-z0-9_-]+)/process$", sub)
            if m_pr:
                res = war_room_engine.process_session_recording(rid, m_pr.group(1), transcript_override=str(body.get("transcript") or ""))
                self._send(200 if res.get("ok") else 400, res)
                return
            m_di = re.match(r"^sessions/([A-Za-z0-9_-]+)/dispatch$", sub)
            if m_di:
                rcpts = body.get("recipient_emails") if isinstance(body.get("recipient_emails"), list) else []
                tasks_ov = body.get("tasks") if isinstance(body.get("tasks"), list) else None
                res = war_room_engine.approve_and_dispatch_session(
                    rid,
                    m_di.group(1),
                    approved_tasks=tasks_ov,
                    send_email=bool(body.get("send_email", True)),
                    send_texts=bool(body.get("send_texts", True)),
                    recipient_emails=rcpts,
                    email_subject=str(body.get("email_subject") or ""),
                    email_body=str(body.get("email_body") or ""),
                    actor=a_name,
                )
                self._send(200 if res.get("ok") else 400, res)
                return
            if sub == "signal":
                res = war_room_engine.post_webrtc_signal(rid, str(body.get("from_peer") or ""), str(body.get("to_peer") or ""), str(body.get("sig_type") or ""), body.get("payload") if isinstance(body.get("payload"), dict) else {})
                self._send(200 if res.get("ok") else 400, res)
                return
            self._send(404, {"ok": False, "error": "not_found"})
            return

        if path == "/api/telemetry/beacon":
            self._skip_http_telemetry = True
            fp = live_review_telemetry.actor_fingerprint(self.headers, getattr(self, "client_address", None))
            live_review_telemetry.record_event({
                "kind": "client_beacon",
                "session_id": str(body.get("session_id") or "")[:40],
                "event": str(body.get("event") or "unknown")[:60],
                "page": str(body.get("page") or "")[:180],
                "elapsed_s": body.get("elapsed_s", 0),
                "data": live_review_telemetry.sanitize_obj(body.get("data") or {}),
                **fp,
            })
            self._send(200, {"ok": True})
            return

        if path == "/api/tts":
            text = body.get("text", "")
            lang_b = body.get("lang", "es")
            voice = body.get("voice")
            rate = body.get("rate", "+22%")
            try:
                mp3 = tts_colombia.synthesize(text, lang=lang_b, voice=voice, rate=rate)
                if mp3:
                    self._send(200, mp3, "audio/mpeg")
                else:
                    self._send(400, {"error": "empty text"})
            except Exception as e:
                self._send(500, {"error": str(e)})
            return
        if path == "/api/prefs":
            self._send(200, jefesito.set_prefs(body))
        elif path == "/api/jefesito/close_day":
            self._send(200, jefesito.close_day())
        elif path == "/api/jefesito/learn":
            self._send(200, jefesito.record(body.get("text", ""), body.get("channel", "text"),
                                            body.get("action"), body.get("lang", "es")))
        elif path == "/api/notes":
            r = knowledge_store.add_note(body.get("text", ""), source=body.get("source", "api"),
                                         company=body.get("company", "all"))
            self._send(200 if r["ok"] else 400, r)
        elif path == "/api/tasks":
            r = knowledge_store.add_task(body.get("title", ""), company=body.get("company", "all"),
                                         owner=body.get("owner", "CEO"), due=body.get("due", ""),
                                         severity=body.get("severity", "medium"), source=body.get("source", "api"))
            self._send(200 if r["ok"] else 400, r)
        elif path == "/api/dev_escalations":
            r = knowledge_store.log_dev_escalation(
                body.get("request", ""), body.get("reason", "ui_escalation"), body.get("channel", "ui"))
            self._send(200 if r.get("ok") else 400, r)
        elif path == "/api/dev_escalations/resolve":
            self._send(200, knowledge_store.resolve_dev_escalation(body.get("id", ""), body.get("resolution", "Resuelto")))
        elif path == "/api/events":
            sync_res = functions_catalog.sync_appointment_realtime(
                title=body.get("title", ""),
                date_str=body.get("date", ""),
                time_str=body.get("time", "10:00"),
                duration_min=int(body.get("duration", 30) or 30),
                company=body.get("company", "all"),
                notes=body.get("notes", ""),
                send_email_invite=bool(body.get("send_email_invite", True)),
            )
            ev_rec = dict(sync_res.get("event") or {})
            ev_rec["gcal_template_url"] = sync_res.get("gcal_template_url")
            ev_rec["gcal_api_status"] = sync_res.get("gcal_api_status")
            self._send(200 if ev_rec.get("ok") else 400, ev_rec)
        elif path == "/api/events/update":
            r = knowledge_store.update_event(body.get("id", ""), **{k: v for k, v in body.items() if k != "id"})
            self._send(200 if r["ok"] else 400, r)
        elif path == "/api/calendar/sync":
            gcal_res = None
            try:
                gcal_res = google_workspace.sync_gmail_and_calendar(limit=10)
            except Exception:
                gcal_res = None
            cal_res = knowledge_store.sync_calendar_integrations()
            if isinstance(cal_res, dict) and gcal_res:
                cal_res["google_calendar"] = gcal_res
            self._send(200, cal_res)
        elif path == "/api/calendar/create":
            r = knowledge_store.add_event(
                title=body.get("title", ""),
                date=body.get("date", ""),
                time_=body.get("time", ""),
                duration=int(body.get("duration") or 30),
                company=body.get("company", "all"),
                notes=body.get("notes", ""),
                source=body.get("source", "Google Calendar & CEO"),
                attendees=body.get("attendees", ""),
            )
            self._send(200 if r.get("ok") else 400, r)
        elif path == "/api/calendar/settings":
            self._send(200, knowledge_store.save_calendar_automation_settings(body))
        elif path == "/api/calendar/confirm_attendees":
            r = knowledge_store.confirm_event_attendees(str(body.get("id") or body.get("event_id") or ""), str(body.get("message") or ""))
            self._send(200 if r.get("ok") else 400, r)
        elif path == "/api/calendar/reminder_30m":
            r = knowledge_store.send_event_30m_reminder(str(body.get("id") or body.get("event_id") or ""))
            self._send(200 if r.get("ok") else 400, r)
        elif path == "/api/calendar/check_reminders_30m":
            self._send(200, knowledge_store.check_upcoming_30m_reminders())
        elif path == "/api/events/delete":
            self._send(200, knowledge_store.delete_event(body.get("id", "")))
        elif path == "/api/tasks/update":
            r = knowledge_store.update_task(body.get("id", ""), body.get("title"), body.get("due"), body.get("status"))
            self._send(200 if r["ok"] else 400, r)
        elif path == "/api/tasks/delete":
            self._send(200, knowledge_store.delete_task(body.get("id", "")))
        elif path == "/api/tasks/checklist/item":
            import yellow_note_checklist
            r = yellow_note_checklist.add_checklist_item(
                task_id=body.get("task_id", ""),
                text=body.get("text", ""),
                channel_tag=body.get("channel_tag", ""),
                contact=body.get("contact", ""),
                pin_on_screen=bool(body.get("pin_on_screen", True)),
            )
            self._send(200 if r.get("ok") else 400, r)
        elif path == "/api/tasks/checklist/toggle":
            import yellow_note_checklist
            chk_arg = body.get("checked") if "checked" in body else None
            r = yellow_note_checklist.toggle_checklist_item(body.get("item_id", ""), checked=chk_arg)
            self._send(200 if r.get("ok") else 400, r)
        elif path == "/api/tasks/checklist/delete_item":
            import yellow_note_checklist
            r = yellow_note_checklist.delete_checklist_item(body.get("item_id", ""))
            self._send(200 if r.get("ok") else 400, r)
        elif path == "/api/tasks/checklist/dispatch_status":
            import yellow_note_checklist
            r = yellow_note_checklist.set_item_dispatch_status(
                item_id=body.get("item_id", ""),
                status=body.get("status") if "status" in body else None,
                channel=body.get("channel", ""),
                note=body.get("note", ""),
                sender=body.get("sender", "CEO"),
            )
            self._send(200 if r.get("ok") else 400, r)
        elif path == "/api/tasks/checklist/reply":
            import yellow_note_checklist
            r = yellow_note_checklist.log_task_reply(
                task_id=body.get("task_id", ""),
                message=body.get("message") or body.get("reply") or body.get("text") or "",
                item_id=body.get("item_id", ""),
                sender=body.get("sender", ""),
                channel=body.get("channel", ""),
                direction=body.get("direction", "reply"),
            )
            self._send(200 if r.get("ok") else 400, r)
        elif path == "/api/tasks/checklist/urgent":
            import yellow_note_checklist
            urg_arg = body.get("urgent") if "urgent" in body else None
            r = yellow_note_checklist.toggle_item_urgent(body.get("item_id", ""), urgent=urg_arg)
            self._send(200 if r.get("ok") else 400, r)
        elif path == "/api/tasks/checklist/resolution":
            import yellow_note_checklist
            chk_arg = body.get("mark_checked") if "mark_checked" in body else None
            r = yellow_note_checklist.update_item_resolution(
                item_id=body.get("item_id", ""),
                resolution_text=body.get("resolution_text") or body.get("response") or body.get("text") or "",
                resolution_status=body.get("resolution_status", "resolved"),
                sender=body.get("sender", ""),
                channel=body.get("channel", ""),
                mark_checked=chk_arg,
            )
            self._send(200 if r.get("ok") else 400, r)
        elif path == "/api/tasks/checklist/assign_dispatch":
            import yellow_note_checklist
            iid = str(body.get("item_id") or "").strip()
            ch = str(body.get("channel") or "text").strip().lower()
            to_name = str(body.get("to_name") or body.get("who") or "Equipo").strip()
            to_contact = str(body.get("to_contact") or body.get("contact") or "").strip()
            msg_txt = str(body.get("message") or body.get("text") or "").strip()
            if not iid or not msg_txt:
                self._send(400, {"ok": False, "error": "item_id_and_message_required"})
                return
            dispatched = False
            detail = ""
            if ch == "call":
                if not to_contact:
                    detail = f"Falta teléfono (+1/+57) de {to_name} para llamar."
                else:
                    c_res = voice_calls_engine.initiate_ai_phone_call(
                        contact_name=to_name, to_phone=to_contact, objective=msg_txt, company="all", auto_execute=True
                    )
                    dispatched = bool(c_res.get("ok"))
                    detail = f"📞 Llamada IA #{c_res.get('call_id')} a {to_name} ({to_contact})" if dispatched else f"Llamada no iniciada: {c_res.get('error', 'revisar número')}"
            elif ch == "email":
                if "@" not in to_contact:
                    detail = f"Falta correo válido (@) de {to_name} para enviar email."
                else:
                    e_id = google_workspace.send_gmail_smtp(
                        to_contact, f"⚡ Asignación CEO — Nota Amarilla ({to_name})", msg_txt
                    )
                    dispatched = bool(e_id)
                    detail = f"✉️ Correo enviado a {to_contact}" if dispatched else f"Correo no enviado a {to_contact} (revisar SMTP)"
            else:
                # text / sms / telegram / whatsapp
                if to_contact and re.search(r"\+?\d{9,}", to_contact):
                    s_res = text_messaging.send_text_message(
                        to_phone=to_contact, message=f"⚡ Tarea CEO para {to_name}: {msg_txt}", contact_name=to_name, company="all", channel="sms"
                    )
                    dispatched = bool(s_res.get("ok"))
                    detail = f"💬 Texto SMS enviado a {to_name} ({to_contact})" if dispatched else f"Texto SMS falló ({s_res.get('error', 'revisar número')})"
                else:
                    t_res = text_messaging.send_text_message(
                        to_phone=to_contact or "8897658040", message=f"⚡ Tarea CEO para {to_name}: {msg_txt}", contact_name=to_name, company="all", channel="telegram"
                    )
                    dispatched = bool(t_res.get("ok"))
                    detail = f"💬 Texto Telegram enviado a {to_name}" if dispatched else "Texto Telegram no enviado"
            bundle = yellow_note_checklist.update_item_assignment_meta(
                item_id=iid,
                assigned_to=to_name,
                contact=to_contact,
                dispatch_status="sent" if dispatched else "not_sent",
                channel=ch,
                log_message=f"[{ch.upper()}] {detail} — «{msg_txt[:220]}»",
            )
            self._send(200 if bundle.get("ok") else 400, {**bundle, "dispatched": dispatched, "dispatch_detail": detail})
        elif path == "/api/tasks/checklist/approve_close":
            import yellow_note_checklist
            iid = str(body.get("item_id") or "").strip()
            tid = str(body.get("task_id") or "").strip()
            actor = str(body.get("actor") or "CEO").strip()
            note = str(body.get("note") or "").strip()
            if iid:
                r = yellow_note_checklist.approve_and_close_item(iid, actor=actor, note=note)
            elif tid:
                r = yellow_note_checklist.approve_and_close_task(tid, actor=actor, note=note)
            else:
                r = {"ok": False, "error": "item_id_or_task_id_required"}
            self._send(200 if r.get("ok") else 400, r)
        elif path == "/api/audit/log_read":
            import audit_ledger
            r = audit_ledger.log_event(
                category="read",
                action=str(body.get("action") or "read_item"),
                title=str(body.get("title") or "Lectura registrada")[:300],
                detail=str(body.get("detail") or "")[:1200],
                entity_type=str(body.get("entity_type") or ""),
                entity_id=str(body.get("entity_id") or ""),
                actor=str(body.get("actor") or "CEO"),
                channel=str(body.get("channel") or "web"),
                status="read",
            )
            self._send(200, r)
        elif path == "/api/audit/restore":
            import audit_ledger
            r = audit_ledger.restore_event(str(body.get("event_id") or ""))
            self._send(200 if r.get("ok") else 400, r)
        elif path == "/api/tasks/checklist/pin":
            import yellow_note_checklist
            r = yellow_note_checklist.update_sticky_state(
                task_id=body.get("task_id", ""),
                pinned_on_screen=body.get("pinned_on_screen") if "pinned_on_screen" in body else None,
                minimized=body.get("minimized") if "minimized" in body else None,
                expanded_big=body.get("expanded_big") if "expanded_big" in body else None,
                paper_note_text=body.get("paper_note_text") if "paper_note_text" in body else None,
                pos_x=body.get("pos_x") if "pos_x" in body else None,
                pos_y=body.get("pos_y") if "pos_y" in body else None,
            )
            self._send(200 if r.get("ok") else 400, r)
        elif path == "/api/tasks/create_with_checklist":
            import yellow_note_checklist
            r = yellow_note_checklist.create_task_with_checklist(
                title=body.get("title", ""),
                items=body.get("items") or [],
                company=body.get("company", "all"),
                due=body.get("due", ""),
                severity=body.get("severity", "high"),
                paper_note_text=body.get("paper_note_text", ""),
                pin_on_screen=bool(body.get("pin_on_screen", True)),
            )
            self._send(200 if r.get("ok") else 400, r)
        elif path == "/api/web_skill/search":
            import web_research_skill
            r = web_research_skill.search_online(
                query=body.get("query", ""),
                max_results=int(body.get("max_results", 6) or 6),
                lang=body.get("lang", "es"),
            )
            self._send(200 if r.get("ok") else 400, r)
        elif path == "/api/web_skill/browse":
            import web_research_skill
            try:
                r = web_research_skill.browse_url(
                    url=body.get("url", ""),
                    max_chars=int(body.get("max_chars", 8500) or 8500),
                )
                self._send(200 if r.get("ok") else 400, r)
            except ValueError as sec_err:
                self._send(400, {"ok": False, "error": str(sec_err)})
            except Exception as exc:
                self._send(502, {"ok": False, "error": str(exc)})
        elif path == "/api/web_skill/research":
            import web_research_skill
            r = web_research_skill.research_and_answer(
                query=body.get("query", ""),
                url=body.get("url", ""),
                lang=body.get("lang", "es"),
                max_results=int(body.get("max_results", 5) or 5),
            )
            if r.get("ok") and body.get("save_to_yellow_note"):
                import yellow_note_checklist
                steps = r.get("actionable_steps") or [s.get("title", "") for s in (r.get("sources") or [])[:4]]
                yn = yellow_note_checklist.create_task_with_checklist(
                    title=f"🌐 Investigación: {(body.get('query') or body.get('url') or 'Web')[:80]}",
                    items=[{"text": st, "channel_tag": "web"} for st in steps if st],
                    company=body.get("company", "all"),
                    paper_note_text=(r.get("answer") or "")[:2500],
                    pin_on_screen=True,
                )
                r["yellow_note"] = yn
            self._send(200 if r.get("ok") else 400, r)
        elif path == "/api/meetings":
            r = knowledge_store.add_meeting_summary(
                body.get("summary", ""), title=body.get("title", ""), attendees=body.get("attendees", ""),
                action_items=body.get("action_items", ""), source=body.get("source", "api"),
                company=body.get("company", "all"))
            self._send(200 if r["ok"] else 400, r)
        elif path == "/api/emails/ingest":
            r = knowledge_store.add_email_summary(
                body.get("summary", ""), sender=body.get("sender", ""), subject=body.get("subject", ""),
                source=body.get("source", "ingest"), company=body.get("company", "all"))
            self._send(200 if r["ok"] else 400, r)
        elif path == "/api/nexus/push":
            self._send(200, nexus_ingest.push(
                body, source=self.headers.get("X-Bridge", "direct")))
        elif path == "/api/nexus/sync":
            self._send(200, nexus_ingest.sync_live_nexus())
        elif path == "/api/unitec/push":
            tok = self.headers.get("X-MC-Token", "")
            res = unitec_ingest.push(body, token=tok)
            self._send(200 if res.get("ok") else 401, res)
        elif path == "/api/buildingapp/push":
            tok = self.headers.get("X-MC-Token", "")
            res = buildingapp_ingest.push(body, token=tok)
            self._send(200 if res.get("ok") else 401, res)
        elif path == "/api/comms/draft":
            tid = body.get("thread_id", "")
            ch = body.get("channel", "gmail")
            hints = body.get("style_hints", "")
            self._send(200, comms_brain.create_draft(tid, channel=ch, style_hints=hints))
        elif path == "/api/comms/revise":
            did = _parse_positive_int(body.get("draft_id"))
            if did is None:
                self._send(400, {"ok": False, "error": "invalid_draft_id"})
                return
            new_body = body.get("body")
            if not isinstance(new_body, str) or not new_body.strip():
                self._send(400, {"ok": False, "error": "empty_body"})
                return
            exp_v = None
            if "version" in body and body.get("version") is not None:
                exp_v = _parse_positive_int(body.get("version"))
                if exp_v is None:
                    self._send(400, {"ok": False, "error": "invalid_version"})
                    return
            behavior_brain.record_event("typing", f"draft_edit_{did}", {"len": len(new_body)})
            rev_out = comms_brain.revise(did, new_body, actor="jasmel", reason="owner_edit", expected_version=exp_v)
            rev_status = 200 if rev_out.get("ok") else (409 if rev_out.get("conflict") or rev_out.get("error") == "version_conflict" or "immutable" in str(rev_out.get("error") or "") else 400)
            self._send(rev_status, rev_out)
        elif path == "/api/whatsapp/webhook":
            # Require loopback or shared bridge secret header for Baileys/Meta webhooks
            wa_secret = (os.environ.get("META_WA_BRIDGE_SECRET") or os.environ.get("META_WA_VERIFY_TOKEN") or "").strip()
            hdr_sec = (self.headers.get("X-Bridge-Secret") or self.headers.get("X-Hub-Signature-256") or "").strip()
            is_local = (self.client_address[0] in ("127.0.0.1", "::1") if self.client_address else False) and not mc_auth.is_remote(self.headers)
            if not is_local:
                import hmac as _hmac_wa
                if not (wa_secret and hdr_sec and _hmac_wa.compare_digest(hdr_sec, wa_secret)):
                    self._send(401, {"ok": False, "error": "unauthorized_whatsapp_webhook"})
                    return
            # Never allow untrusted inbound payloads to force-monitor arbitrary chats
            if isinstance(body, dict) and "force_monitor" in body:
                body = {k: v for k, v in body.items() if k != "force_monitor"}
            self._send(200, meta_whatsapp.handle_webhook_payload(body))
        elif path == "/api/whatsapp/watchlist":
            self._send(200, meta_whatsapp.upsert_watchlist(body))
        elif path == "/api/whatsapp/watchlist/delete":
            self._send(200, meta_whatsapp.delete_watchlist(body.get("chat_id", "")))
        elif path == "/api/whatsapp/config":
            self._send(200, meta_whatsapp.save_config(body))
        elif path == "/api/whatsapp/request_pairing":
            self._send(200, meta_whatsapp.request_multidevice_pairing(body.get("phone", "17866575441")))
        elif path == "/api/whatsapp/approve_reply":
            chat_id = str(body.get("chat_id") or "").strip()
            reply_text = str(body.get("text") or body.get("reply_text") or "").strip()
            did = int(body.get("draft_id") or 0)
            if not (chat_id and reply_text):
                self._send(400, {"ok": False, "error": "chat_id y text son requeridos"})
                return
            try:
                receipt = meta_whatsapp.send_message(chat_id, reply_text)
                if did:
                    try:
                        comms_brain.revise(did, reply_text, actor="juan_ceo", reason="approved_group_reply")
                        comms_brain.approve_and_send(did, approver="juan_ceo")
                    except Exception:
                        pass
                mon = {}
                try:
                    import spark_followup_engine
                    mon = spark_followup_engine.log_and_arm_followup(
                        channel="whatsapp",
                        target=chat_id,
                        message=reply_text,
                        summary=f"WhatsApp enviado ({receipt})",
                        kind="whatsapp_reply",
                        entity_id=str(did or chat_id),
                    )
                except Exception:
                    pass
                self._send(200, {"ok": True, "receipt": receipt, "chat_id": chat_id, **mon})
            except Exception as exc:
                self._send(400, {"ok": False, "error": str(exc)})
        elif path == "/api/google/config":
            self._send(200, google_workspace.save_config(body))
        elif path == "/api/emails/providers/save":
            # Allowlist IMAP/SMTP hosts to prevent credential exfiltration via arbitrary host override
            _allowed_mail_hosts = {
                "imap.gmail.com", "smtp.gmail.com",
                "outlook.office365.com", "smtp.office365.com",
                "imap.hostinger.com", "smtp.hostinger.com",
                "imap.mail.yahoo.com", "smtp.mail.yahoo.com",
            }
            req_imap = str(body.get("imap_host") or "").strip().lower()
            req_smtp = str(body.get("smtp_host") or "").strip().lower()
            if (req_imap and req_imap not in _allowed_mail_hosts) or (req_smtp and req_smtp not in _allowed_mail_hosts):
                self._send(400, {"ok": False, "error": "disallowed_mail_host"})
                return
            fwd_val = body.get("forwarding_to_gmail") if "forwarding_to_gmail" in body else None
            res = google_workspace.save_provider_account(
                provider=body.get("provider", "gmail"),
                email_address=body.get("email_address") or body.get("email") or "",
                password=body.get("password") or body.get("app_password") or "",
                imap_host=req_imap,
                smtp_host=req_smtp,
                calendar_ical_url=body.get("calendar_ical_url", ""),
                forwarding_to_gmail=bool(fwd_val) if fwd_val is not None else None,
            )
            try:
                import audit_ledger
                audit_ledger.log_event("connection", "save_provider", f"Configuración guardada: {body.get('provider', 'gmail')}", "iCal / Cuenta actualizada", "connection", str(body.get("provider", "gmail")), channel="connections")
            except Exception:
                pass
            self._send(200, res)
        elif path == "/api/google/sync":
            global _LAST_EMAIL_AUTO_SYNC_TS
            t0_sync = time.perf_counter()
            req_lim = int(body.get("max_emails") or body.get("limit") or 10)
            is_full = bool(body.get("full", False))
            sync_lim = min(max(req_lim, 1), 25 if is_full else 10)
            # H8: Single coordinator — immediately return HTTP 202 + active job_id instead of stalling 4s
            if not _EMAIL_SYNC_LOCK.acquire(blocking=False):
                self._send(202, {
                    "ok": True,
                    "already_syncing": True,
                    "job_id": _SYNC_JOB_STATE.get("job_id") or "",
                    "started_ts": _SYNC_JOB_STATE.get("started_ts") or 0,
                    "owner": _SYNC_JOB_STATE.get("owner") or "",
                    "last_success_ts": _SYNC_JOB_STATE.get("last_success_ts") or 0,
                    "last_success_by_source": dict(_SYNC_JOB_STATE.get("last_success_by_source") or {}),
                    "synced_emails": 0,
                    "extra_providers": {},
                    "providers": google_workspace.list_email_providers_status(),
                    "elapsed_ms": round((time.perf_counter() - t0_sync) * 1000, 1),
                })
                return
            jid = _start_sync_job("manual_api")
            pending_futs: list = []
            try:
                _LAST_EMAIL_AUTO_SYNC_TS = time.time()
                g_res, extra_res, pending_futs = _run_parallel_email_sync(
                    limit=sync_lim,
                    include_sent=is_full,
                    timeout=10 if is_full else 8,
                )
                _record_sync_outcomes(g_res, extra_res)
            finally:
                _release_sync_lock_when_done(pending_futs)
            g_res["job_id"] = jid
            g_res["fast_sync"] = not is_full
            g_res["last_success_ts"] = _SYNC_JOB_STATE.get("last_success_ts") or 0
            g_res["last_success_by_source"] = dict(_SYNC_JOB_STATE.get("last_success_by_source") or {})
            g_res["last_error_by_source"] = dict(_SYNC_JOB_STATE.get("last_error_by_source") or {})
            g_res["workers_still_running"] = bool(_SYNC_JOB_STATE.get("workers_running"))
            g_res["elapsed_ms"] = round((time.perf_counter() - t0_sync) * 1000, 1)
            g_res["extra_providers"] = extra_res
            g_res["providers"] = google_workspace.list_email_providers_status()
            self._send(200, g_res)
        elif path == "/api/crm/twenty/sync":
            res = twenty_crm_sync.sync_from_twenty(
                base_url=body.get("base_url"),
                api_key=body.get("api_key"),
                sample_leads=body.get("sample_leads"),
                sample_visits=body.get("sample_visits"),
            )
            self._send(200 if res.get("ok") else 400, res)
        elif path == "/api/reports/dispatch_daily":
            self._send(200, daily_brief_pusher.dispatch_brief(
                slot=body.get("slot", "morning"),
                to_whatsapp=body.get("to_whatsapp", ""),
                to_email=body.get("to_email", ""),
            ))
        elif path == "/api/comms/approve_send":
            did = _parse_positive_int(body.get("draft_id"))
            if did is None:
                self._send(400, {"ok": False, "error": "invalid_draft_id"})
                return
            has_body = "body" in body
            edited_body = None
            if has_body:
                raw_b = body.get("body")
                if not isinstance(raw_b, str) or not raw_b.strip():
                    self._send(400, {"ok": False, "error": "empty_body"})
                    return
                edited_body = raw_b
            exp_v = None
            if "version" in body and body.get("version") is not None:
                exp_v = _parse_positive_int(body.get("version"))
                if exp_v is None:
                    self._send(400, {"ok": False, "error": "invalid_version"})
                    return
            behavior_brain.record_event("click", f"approve_send_draft_{did}", {"draft_id": did})
            c_out = comms_brain.reserve_and_send(
                did,
                approver="juan_ceo",
                tenant="default",
                edited_body=edited_body,
                expected_version=exp_v,
                test_label=False,
            )
            confirmed_fresh = (
                bool(c_out.get("ok"))
                and not c_out.get("duplicate")
                and str(c_out.get("status") or "").lower() in ("sent", "accepted", "delivered")
            )
            if confirmed_fresh:
                try:
                    import spark_followup_engine
                    mon = spark_followup_engine.log_and_arm_followup(
                        channel=str(c_out.get("channel") or "email"),
                        target=str(c_out.get("to") or body.get("target") or f"Draft #{did}"),
                        message=str(c_out.get("body") or edited_body or c_out.get("summary") or f"Borrador #{did}"),
                        summary=str(c_out.get("status") or "enviado"),
                        kind="comms_draft",
                        entity_id=str(c_out.get("op_id") or did),
                    )
                    c_out.update(mon)
                except Exception:
                    pass
            if confirmed_fresh:
                http_code = 200
            elif c_out.get("conflict") or c_out.get("duplicate") or c_out.get("error") in (
                "version_conflict", "send_in_flight", "needs_reconciliation", "already_sent"
            ):
                http_code = 409
            else:
                http_code = 400
            self._send(http_code, c_out)
        elif path in ("/api/texts/draft", "/api/telegram/draft"):
            self._send(200, text_messaging.create_outgoing_text_draft(
                contact_name=body.get("contact_name", "Contacto"),
                message_text=body.get("message_text") or body.get("body") or "",
                to_phone=body.get("to_phone") or body.get("to") or "",
                company=body.get("company", "espacios_importados"),
                channel=body.get("channel", "telegram"),
                auto_send=bool(body.get("auto_send", False)),
            ))
        elif path in ("/api/texts/edit", "/api/telegram/edit"):
            mid, mid_err = _parse_message_id_aliases(body)
            if mid is None:
                self._send(400, {"ok": False, "error": mid_err})
                return
            txt_val = body.get("body") if "body" in body else body.get("ai_draft_reply")
            if not isinstance(txt_val, str) or not txt_val.strip():
                self._send(400, {"ok": False, "error": "empty_body"})
                return
            t_ed = text_messaging.update_text_draft(mid, txt_val)
            self._send(200 if t_ed.get("ok") else 400, t_ed)
        elif path in ("/api/texts/approve_send", "/api/telegram/approve_send"):
            mid, mid_err = _parse_message_id_aliases(body)
            if mid is None:
                self._send(400, {"ok": False, "error": mid_err})
                return
            edited = None
            if "body" in body:
                raw_tb = body.get("body")
                if not isinstance(raw_tb, str) or not raw_tb.strip():
                    self._send(400, {"ok": False, "error": "empty_body"})
                    return
                edited = raw_tb
            t_out = text_messaging.approve_text_draft(mid, edited_text=edited)
            if t_out.get("ok") and str(t_out.get("status") or "").lower() in ("sent", "accepted", "delivered"):
                try:
                    import spark_followup_engine
                    mon = spark_followup_engine.log_and_arm_followup(
                        channel=str(t_out.get("channel") or "telegram"),
                        target=str(t_out.get("contact_name") or t_out.get("to") or f"Msg #{mid}"),
                        message=str(t_out.get("reply_text") or edited or f"Texto #{mid}"),
                        summary=str(t_out.get("status") or "accepted"),
                        kind="text_message",
                        entity_id=str(t_out.get("outbound_id") or mid),
                    )
                    if mon.get("followup_id") and t_out.get("outbound_id"):
                        text_messaging.link_sms_followup(
                            int(t_out["outbound_id"]),
                            str(mon["followup_id"]),
                            reminder_id=str(mon.get("reminder_id") or ""),
                        )
                    t_out.update(mon)
                except Exception:
                    pass
            self._send(200 if t_out.get("ok") else 400, t_out)
        elif path in ("/api/texts/send", "/api/telegram/send"):
            s_out = text_messaging.send_text_message(
                to_phone=body.get("to_phone") or body.get("to") or "",
                message=body.get("message") or body.get("body") or "",
                company=body.get("company", "espacios_importados"),
                channel=body.get("channel", "telegram"),
                contact_name=body.get("contact_name", "Contacto"),
            )
            if s_out.get("ok"):
                try:
                    import audit_ledger
                    actual_st = str(s_out.get("status") or "accepted")
                    audit_ledger.log_event(
                        "sent",
                        "send_text",
                        f"Mensaje ({actual_st}) a {body.get('contact_name') or body.get('to_phone') or 'Contacto'}",
                        str(body.get("message") or body.get("body") or "")[:240],
                        "text_message",
                        str(s_out.get("message_id") or body.get("to_phone") or ""),
                        channel=str(s_out.get("channel") or body.get("channel") or "telegram"),
                        status=actual_st,
                    )
                except Exception:
                    pass
            self._send(200 if s_out.get("ok") else 400, s_out)
        elif path == "/api/calls/initiate":
            c_out = voice_calls_engine.initiate_ai_phone_call(
                contact_name=body.get("contact_name", "Contacto Ejecutivo"),
                to_phone=body.get("to_phone") or body.get("phone") or "",
                objective=body.get("objective") or body.get("message") or "",
                company=body.get("company", "espacios_importados"),
                script_prompt=body.get("script_prompt", ""),
                voice=body.get("voice", "ara"),
                auto_execute=bool(body.get("auto_execute", True)),
            )
            try:
                import audit_ledger
                audit_ledger.log_event("call", "initiate_call", f"Llamada IA a {body.get('contact_name', 'Contacto')} ({body.get('to_phone') or body.get('phone') or ''})", str(body.get("objective") or body.get("message") or "")[:240], "voice_call", str(c_out.get("call_id") or ""), channel="voice_call")
            except Exception:
                pass
            self._send(200, c_out)
        elif path in ("/api/calls/inbound", "/api/calls/receive"):
            self._send(200, voice_calls_engine.receive_inbound_phone_call(
                caller_name=body.get("caller_name") or body.get("contact_name") or "Llamada Entrante Ejecutiva",
                from_phone=body.get("from_phone") or body.get("to_phone") or body.get("phone") or "+13057729104",
                caller_speech=body.get("caller_speech") or body.get("objective") or body.get("message") or "",
                company=body.get("company", "unitec_usa"),
                voice=body.get("voice", "ara"),
                preferred_callback_time=body.get("preferred_callback_time", "Hoy 16:30"),
                notify_ceo=bool(body.get("notify_ceo", True)),
            ))
        elif path == "/api/calls/inbound_action":
            cid = int(body.get("call_id") or body.get("id") or 0)
            act_t = body.get("action_type") or body.get("action") or "transfer_to_ceo"
            ic_out = voice_calls_engine.handle_inbound_ceo_action(
                call_id=cid,
                action_type=act_t,
                callback_date=body.get("callback_date", ""),
                callback_time=body.get("callback_time", "16:30"),
                ceo_phone=body.get("ceo_phone", ""),
                notes=body.get("notes", ""),
            )
            try:
                import audit_ledger
                audit_ledger.log_event("call", f"inbound_call_{act_t}", f"Decisión llamada entrante #{cid}: {act_t}", str(ic_out.get("summary") or ic_out.get("status") or ""), "voice_call", str(cid), channel="voice_call")
            except Exception:
                pass
            self._send(200, ic_out)
        elif path in ("/api/calls/twilio_inbound_webhook", "/api/calls/sip_inbound_webhook"):
            twiml = voice_calls_engine.generate_twilio_inbound_twiml(
                from_phone=body.get("From") or body.get("from_phone") or body.get("from") or "",
                caller_name=body.get("CallerName") or body.get("caller_name") or "",
                speech_result=body.get("SpeechResult") or body.get("speech_result") or "",
                call_sid=body.get("CallSid") or body.get("call_control_id") or body.get("call_sid") or "",
            )
            self._send(200, twiml.encode("utf-8"), "application/xml; charset=utf-8")
        elif path in ("/api/calls/outbound_webhook", "/api/calls/telnyx_ai_webhook"):
            q_cid = int(((qs.get("call_id") or ["0"])[0]) or body.get("call_id") or 0)
            notify_flag = str(body.get("notify_ceo", "true")).lower() not in ("0", "false", "no")
            res = voice_calls_engine.ingest_outbound_call_feedback(
                payload=body,
                query_call_id=q_cid,
                notify_ceo=notify_flag,
            )
            if "application/x-www-form-urlencoded" in ctype_in and str(body.get("format", "")).lower() != "json":
                tw_xml = res.get("twiml") or "<?xml version='1.0' encoding='UTF-8'?><Response/>"
                self._send(200, tw_xml.encode("utf-8"), "application/xml; charset=utf-8")
            else:
                self._send(200, res)
        elif path == "/api/sms/telnyx_webhook":
            sig_ok, sig_reason = text_messaging.verify_telnyx_webhook_signature(raw_body, self.headers)
            if not sig_ok:
                self._send(401, {"ok": False, "error": sig_reason})
                return
            ev_data = (body.get("data") or {})
            ev_payload = ev_data.get("payload") or body
            ev_id = str(ev_data.get("id") or body.get("event_id") or "")
            ev_type = str(ev_data.get("event_type") or body.get("event_type") or "")
            msg_id = str(ev_payload.get("id") or body.get("message_id") or "")
            # Handle inbound staff/client SMS replies (`message.received`)
            if ev_type.lower() == "message.received" or str(ev_payload.get("direction") or "").lower() == "inbound":
                from_obj = ev_payload.get("from") or {}
                from_phone = str(from_obj.get("phone_number") if isinstance(from_obj, dict) else from_obj or "").strip()
                in_text = str(ev_payload.get("text") or body.get("text") or "").strip()
                rep_match = {}
                try:
                    import spark_followup_engine
                    rep_match = spark_followup_engine.record_staff_reply(
                        sender=from_phone or "SMS",
                        contact_id=from_phone,
                        message_text=in_text,
                        channel="sms",
                    )
                except Exception:
                    rep_match = {}
                try:
                    c_in = text_messaging._db()
                    c_in.execute(
                        """INSERT INTO text_messages
                           (company, channel, direction, contact_name, contact_phone, chat_type,
                            message_text, ai_draft_reply, linked_task_id, linked_task_title, status, ts)
                           VALUES ('all', 'sms', 'in', ?, ?, 'contact', ?, '', ?, '', ?, ?)""",
                        (
                            from_phone or "SMS",
                            from_phone,
                            in_text[:1200],
                            ",".join(rep_match.get("matched_followups") or []),
                            "replied" if rep_match.get("matched") else "received",
                            time.time(),
                        ),
                    )
                    c_in.commit()
                    c_in.close()
                except Exception:
                    pass
                self._send(200, {"ok": True, "event_type": ev_type, "from": from_phone, "staff_reply_match": rep_match})
                return
            rcpts = ev_payload.get("to") or []
            st = str((rcpts[0].get("status") if isinstance(rcpts, list) and rcpts and isinstance(rcpts[0], dict) else "") or ev_payload.get("status") or ev_type)
            self._send(200, text_messaging.reconcile_telnyx_sms_status(msg_id, st, event_id=ev_id))
        elif path == "/api/calls/telephony_config":
            self._send(200, voice_calls_engine.save_telephony_config(body))
        elif path == "/api/calls/sync_telnyx":
            res = voice_calls_engine.sync_telnyx_live_call_result(
                call_id=int(body.get("call_id") or 0),
                call_sid=str(body.get("call_sid") or ""),
                to_phone=str(body.get("to_phone") or ""),
            )
            self._send(200, res)
        elif path == "/api/calls/telnyx_autoprovision":
            res = voice_calls_engine.autoprovision_telnyx(
                api_key=body.get("api_key") or body.get("account_sid_or_key") or "",
                from_number=body.get("from_number", ""),
                ceo_direct_phone=body.get("ceo_direct_phone", ""),
                webhook_base=body.get("webhook_base", ""),
                create_ai_assistant=bool(body.get("create_ai_assistant", True)),
            )
            self._send(200 if res.get("ok") else 400, res)
        elif path == "/api/ceo/live_onboarding_save":
            self._send(200, ceo_live_onboarding.handle_live_onboarding_save(body))
        elif path == "/api/calls/decide":
            cid = int(body.get("call_id") or body.get("id") or 0)
            self._send(200, voice_calls_engine.record_call_decision(
                call_id=cid,
                decision=body.get("decision", ""),
                create_task=bool(body.get("create_task", True)),
                send_telegram_confirm=bool(body.get("send_telegram_confirm", True)),
            ))
        elif path == "/api/behavior/event":
            et = body.get("event_type", "click")
            tg = body.get("target", "ui")
            dt = body.get("detail", {})
            sl = body.get("time_slot")
            self._send(200, behavior_brain.record_event(et, tg, detail=dt, time_slot=sl))
        elif path == "/api/onboarding/save":
            self._send(200, _save_onboarding(body))
        elif path == "/api/ceo/chat":
            msg = body.get("message") or body.get("command") or ""
            co = body.get("company", "all")
            lng = body.get("lang", "es")
            self._send(200, ceo_action_brain.execute_ceo_chat(msg, company=co, lang=lng))
        elif path == "/api/ceo/reminders":
            self._send(200, ceo_action_brain.set_reminder(
                title=body.get("title", ""),
                trigger_time=body.get("trigger_time", ""),
                category=body.get("category", "general"),
                company=body.get("company", "all"),
                recurrence=body.get("recurrence", "once"),
            ))
        elif path == "/api/ceo/reminders/dismiss":
            self._send(200, ceo_action_brain.dismiss_reminder(body.get("id", "")))
        elif path == "/api/ceo/reminders/snooze":
            self._send(200, ceo_action_brain.snooze_reminder(body.get("id", ""), int(body.get("minutes", 15))))
        elif path == "/api/ceo/ideas":
            self._send(200, ceo_action_brain.save_idea(
                title=body.get("title", ""),
                description=body.get("description", ""),
                company=body.get("company", "all"),
                potential=body.get("potential", "high"),
                tags=body.get("tags", ""),
            ))
        elif path == "/api/ceo/followups":
            self._send(200, ceo_action_brain.add_followup(
                who=body.get("who", ""),
                what=body.get("what", ""),
                deadline=body.get("deadline", ""),
                company=body.get("company", "all"),
                notes=body.get("notes", ""),
            ))
        elif path == "/api/os/memory":
            if str(body.get("action") or "").lower() in ("forget", "archive", "delete"):
                self._send(200, unified_life_os.forget(body.get("id", "")))
            else:
                self._send(200, unified_life_os.remember(
                    content=body.get("content", ""),
                    space=body.get("space", "business"),
                    category=body.get("category", "fact"),
                    subject=body.get("subject", ""),
                    provenance=body.get("provenance", "stated"),
                    valid_until=body.get("valid_until", ""),
                ))
        elif path == "/api/os/personal_task":
            if str(body.get("action") or "").lower() == "toggle":
                self._send(200, unified_life_os.toggle_personal_task(int(body.get("id") or 0)))
            else:
                self._send(200, unified_life_os.add_personal_task(
                    title=body.get("title", ""),
                    category=body.get("category", "general"),
                    priority=body.get("priority", "medium"),
                    due_date=body.get("due_date", ""),
                    notes=body.get("notes", ""),
                ))
        elif path == "/api/os/personal_contact":
            self._send(200, unified_life_os.upsert_personal_contact(
                name=body.get("name", ""),
                relationship=body.get("relationship", "vip"),
                phone=body.get("phone", ""),
                email=body.get("email", ""),
                birthday=body.get("birthday", ""),
                preferences=body.get("preferences", ""),
                notes=body.get("notes", ""),
            ))
        elif path == "/api/os/timeblock":
            apply_raw = body.get("apply", True)
            apply_flag = str(apply_raw).lower() not in ("0", "false", "no") if not isinstance(apply_raw, bool) else apply_raw
            self._send(200, unified_life_os.conflict_aware_timeblock(
                target_date=body.get("target_date") or body.get("date") or "",
                space=body.get("space", "all"),
                max_blocks=int(body.get("max_blocks") or 4),
                block_minutes=int(body.get("block_minutes") or 30),
                apply=apply_flag,
            ))
        elif path == "/api/os/walk_and_talk":
            self._send(200, unified_life_os.handle_walk_and_talk(
                transcript_text=body.get("transcript_text") or body.get("text") or body.get("transcript") or body.get("message") or "",
                channel=body.get("channel", "telegram_voice"),
                space=body.get("space", "all"),
                lang=body.get("lang", "es"),
            ))
        elif path == "/api/os/browser_task":
            act_bt = str(body.get("action") or "").lower()
            if act_bt in ("approve", "complete", "done", "cancel", "remove", "reject"):
                bt_res = unified_life_os.update_browser_task(
                    task_id=str(body.get("id") or body.get("task_id") or ""),
                    action=act_bt,
                    result_summary=str(body.get("result_summary") or ""),
                )
                # Mode C 1-click approve -> dispatch browser_task_run straight to paired Mac/PC!
                if act_bt in ("approve", "approved") and bt_res.get("ok"):
                    try:
                        import computer_control_bridge
                        t_obj = bt_res.get("task") or {}
                        q_cmd = computer_control_bridge.queue_command(
                            action_type="browser_task_run",
                            params={
                                "browser_task_id": bt_res["id"],
                                "url": str(t_obj.get("portal_url") or ""),
                                "goal": str(t_obj.get("goal") or ""),
                                "dry_run": bool(body.get("dry_run", False)),
                            },
                            instruction=str(t_obj.get("goal") or ""),
                            title=f"🌐 Portal: {str(t_obj.get('portal_url') or '')[:55]}",
                            requested_via="browser_task_approve",
                            force_approval=False,
                        )
                        if q_cmd.get("ok") and q_cmd.get("command"):
                            dec = computer_control_bridge.decide_command(q_cmd["command"]["cmd_id"], "approve")
                            bt_res["dispatched_command"] = dec.get("command") or q_cmd["command"]
                            bt_res["machine_paired"] = bool(q_cmd.get("machine_paired"))
                            bt_res["machine_online"] = bool(q_cmd.get("machine_online"))
                    except Exception:
                        pass
                self._send(200, bt_res)
            else:
                self._send(200, unified_life_os.queue_browser_task(
                    portal_url=body.get("portal_url") or body.get("url") or "",
                    goal=body.get("goal", ""),
                    space=body.get("space", "business"),
                ))
        elif path == "/api/os/wellness/profile":
            w_res = unified_life_os.save_wellness_profile(body)
            self._send(200 if w_res.get("ok") else 400, w_res)
        elif path == "/api/os/wellness/log":
            w_res = unified_life_os.log_wellness_day(body)
            self._send(200 if w_res.get("ok") else 400, w_res)
        elif path == "/api/os/wellness/reminder":
            act_wr = str(body.get("action") or "add").strip().lower()
            if act_wr in ("toggle", "toggle_done", "done"):
                w_res = unified_life_os.toggle_wellness_reminder_done(str(body.get("id") or ""), log_date=body.get("date"))
            elif act_wr in ("delete", "remove"):
                w_res = unified_life_os.delete_wellness_reminder(str(body.get("id") or ""))
            else:
                w_res = unified_life_os.add_wellness_reminder(
                    kind=str(body.get("kind") or "supplement"),
                    title=str(body.get("title") or ""),
                    time_hhmm=str(body.get("time_hhmm") or body.get("time") or ""),
                    days=str(body.get("days") or "daily"),
                    dosage_or_notes=str(body.get("dosage_or_notes") or body.get("notes") or ""),
                )
            self._send(200 if w_res.get("ok") else 400, w_res)
        elif path == "/api/os/wellness/oura_sync":
            w_res = unified_life_os.sync_oura_live(
                oura_token=str(body.get("oura_token") or body.get("token") or ""),
                days=int(body.get("days") or 3),
            )
            self._send(200 if w_res.get("ok") else 400, w_res)
        elif path == "/api/os/wellness/garmin_import":
            w_res = unified_life_os.import_garmin_csv(str(body.get("csv_text") or body.get("csv") or ""))
            self._send(200 if w_res.get("ok") else 400, w_res)
        elif path == "/api/os/wellness/trainingpeaks_ical":
            w_res = unified_life_os.sync_training_ical(
                ical_url=str(body.get("ical_url") or body.get("url") or ""),
                provider=str(body.get("provider") or "trainingpeaks"),
            )
            self._send(200 if w_res.get("ok") else 400, w_res)
        elif path == "/api/os/wellness/trainingpeaks_import":
            w_res = unified_life_os.import_trainingpeaks_csv(str(body.get("csv_text") or body.get("csv") or ""))
            self._send(200 if w_res.get("ok") else 400, w_res)
        elif path == "/api/os/wellness/training_workout":
            act_tw = str(body.get("action") or "upsert").strip().lower()
            if act_tw in ("complete", "toggle_complete", "done"):
                w_res = unified_life_os.complete_training_workout(
                    workout_id=str(body.get("id") or ""),
                    actual_duration_min=body.get("actual_duration_min"),
                    actual_tss=body.get("actual_tss"),
                    distance_km=body.get("distance_km"),
                )
                w_res["wellness"] = unified_life_os.get_wellness_overview()
            elif act_tw in ("delete", "remove"):
                w_res = unified_life_os.delete_training_workout(str(body.get("id") or ""))
                w_res["wellness"] = unified_life_os.get_wellness_overview()
            else:
                w_res = unified_life_os.upsert_training_workout(body)
                if w_res.get("ok"):
                    w_res["wellness"] = unified_life_os.get_wellness_overview()
            self._send(200 if w_res.get("ok") else 400, w_res)
        elif path == "/api/calls/contacts/import":
            c_res = voice_calls_engine.import_contacts_bulk(
                raw_text=str(body.get("raw_text") or body.get("content") or ""),
                filename=str(body.get("filename") or ""),
                source=str(body.get("source") or "upload"),
            )
            self._send(200 if c_res.get("ok") else 400, c_res)
        elif path == "/api/calls/contacts/add":
            c_res = voice_calls_engine.add_ceo_contact(
                name=str(body.get("name") or ""),
                phone=str(body.get("phone") or ""),
                email=str(body.get("email") or ""),
                company=str(body.get("company") or ""),
                notes=str(body.get("notes") or ""),
            )
            self._send(200 if c_res.get("ok") else 400, c_res)
        elif path == "/api/calls/contacts/delete":
            c_res = voice_calls_engine.delete_ceo_contact(int(body.get("id") or 0))
            self._send(200, c_res)
        elif path == "/api/calls/training/add":
            t_res = voice_calls_engine.train_voice_assistant(
                instruction=str(body.get("instruction") or body.get("text") or ""),
                company=str(body.get("company") or "all"),
                sync_telnyx=bool(body.get("sync_telnyx", True)),
            )
            self._send(200 if t_res.get("ok") else 400, t_res)
        elif path == "/api/calls/training/sync":
            t_res = voice_calls_engine.sync_telnyx_assistant_instructions()
            self._send(200 if t_res.get("ok") else 400, t_res)
        elif path == "/api/cameras/hikconnect_credentials":
            hc_user = str(body.get("account") or body.get("username") or "").strip()
            hc_pass = str(body.get("password") or "").strip()
            if not hc_pass:
                self._send(400, {"ok": False, "error": "Ingresa la nueva contraseña de Hik-Connect."})
                return
            sec_p = os.path.join(ROOT, "data", "hikconnect.secret.json")
            cur_hc = {}
            if os.path.isfile(sec_p):
                try:
                    cur_hc = json.loads(open(sec_p, encoding="utf-8").read())
                except Exception:
                    cur_hc = {}
            if hc_user:
                cur_hc["account"] = hc_user
                cur_hc["username"] = hc_user
            cur_hc["password"] = hc_pass
            os.makedirs(os.path.dirname(sec_p), exist_ok=True)
            with open(sec_p, "w", encoding="utf-8") as f:
                json.dump(cur_hc, f, indent=2, ensure_ascii=False)
            os.environ["HIKCONNECT_PASSWORD"] = hc_pass
            if hc_user:
                os.environ["HIKCONNECT_ACCOUNT"] = hc_user
            cd_p = os.path.join(ROOT, "data", "hikconnect_auth_cooldown.json")
            if os.path.isfile(cd_p):
                try:
                    os.remove(cd_p)
                except Exception:
                    pass
            try:
                cam_st = cameras.get_cameras_status(force_refresh=True)
            except Exception as exc:
                cam_st = {"ok": False, "error": str(exc)[:200]}
            self._send(200, {"ok": True, "saved": True, "cameras_status": cam_st})
        elif path == "/api/ceo/followups/resolve":
            self._send(200, ceo_action_brain.resolve_followup(body.get("id", "")))
        elif path == "/api/ceo/approve_inline":
            self._send(200, ceo_action_brain.approve_inline_action(
                card_type=body.get("card_type", ""),
                item_id=body.get("id", ""),
                edited_text=body.get("edited_text", ""),
                action=body.get("action", "approve"),
            ))
        elif path == "/api/ceo/brainstorm":
            self._send(200, ceo_action_brain.run_brainstorming_session(
                topic=body.get("topic", ""),
                company=body.get("company", "all"),
                goal=body.get("goal", ""),
            ))
        elif path == "/api/ceo/project_memory":
            res = knowledge_store.memorize_project_directive(
                text=body.get("text", ""),
                company=body.get("company", "all"),
                date_str=body.get("date", ""),
                time_str=body.get("time", "09:00"),
                create_schedule=bool(body.get("create_schedule", True)),
                create_reminder=bool(body.get("create_reminder", True)),
                create_task=bool(body.get("create_task", True)),
                source=body.get("source", "ceo_project_memory"),
            )
            self._send(200 if res.get("ok") else 400, res)
        elif path == "/api/ceo/feedback":
            res = knowledge_store.save_feedback_request(
                message=body.get("message") or body.get("text") or "",
                company=body.get("company", "all"),
                action_type=body.get("action_type", "add_function"),
                author=body.get("author", "CEO / Juan"),
                lang=body.get("lang", "es"),
            )
            self._send(200 if res.get("ok") else 400, res)
        elif path == "/api/ceo/company_learn":
            res = knowledge_store.learn_company_fact(
                fact=body.get("fact") or body.get("text") or body.get("message") or "",
                company=body.get("company", "all"),
                category=body.get("category", "general"),
                source=body.get("source", "ceo_ui"),
            )
            self._send(200 if res.get("ok") else 400, res)
        elif path == "/api/ceo/email_reminder":
            raw_txt = body.get("text") or body.get("title") or ""
            parsed_dt = functions_catalog.parse_natural_datetime(raw_txt)
            rem_res = functions_catalog.send_email_and_telegram_reminder(
                title=body.get("title") or parsed_dt["title"],
                date_str=body.get("date") or parsed_dt["date"],
                time_str=body.get("time") or parsed_dt["time"],
                company=body.get("company") or parsed_dt["company"],
                to_email=body.get("to_email", ""),
                notes=body.get("notes", ""),
                create_db_row=True,
            )
            self._send(200 if rem_res.get("ok") else 400, rem_res)
        elif path == "/api/cameras/events":
            if not mc_auth.token_ok(self.headers.get("X-MC-Token", "")):
                self._send(401, {"error": "X-MC-Token required"})
            else:
                self._send(200, {"ok": True, "stored": camera_report.add_agent_events(body.get("events", []))})
        elif path == "/api/cameras/poll":
            self._send(200, camera_report.poll())
        elif path in ("/api/cameras/vigilant/trigger", "/api/cameras/vigilant/repost"):
            reason = str(body.get("reason") or "manual_vigilant_trigger")
            emails = body.get("emails") if isinstance(body.get("emails"), list) else None
            self._send(200, camera_report.trigger_vigilant_repost(reason=reason, to_emails=emails, include_pdf=True))
        elif path == "/api/cameras/jev/decide":
            import jev_vision_engine
            zone_val = body.get("zone")
            if "zone" in body and zone_val is not None:
                if not isinstance(zone_val, dict):
                    self._send(400, {"ok": False, "error": "zone must be a JSON object"})
                    return
                res = jev_vision_engine.evaluate_zone_with_jev(zone_val, persist=True)
            else:
                vig = camera_report.build_vigilant_mode_telemetry()
                res = jev_vision_engine.evaluate_all_vigilant_zones(vig.get("people_entries_exits", []), persist=True)
            if body.get("auto_repost") and (res.get("auto_repost_recommended") or (res.get("summary") or {}).get("level_2_immediate_repost_count", 0) > 0):
                res["repost_dispatch"] = camera_report.trigger_vigilant_repost(reason="jev_ai_v1_decide_trigger", include_pdf=True)
            self._send(200, res)
        elif path in ("/api/cameras/sam3/track", "/api/cameras/sam3/log"):
            def _opt_int(key: str, default_val=None):
                if key not in body or body.get(key) is None:
                    return True, default_val, ""
                v = body.get(key)
                if isinstance(v, bool):
                    return False, None, f"invalid integer for {key}"
                try:
                    if isinstance(v, str):
                        v_s = v.strip()
                        if not v_s:
                            return False, None, f"invalid integer for {key}"
                        return True, int(v_s), ""
                    return True, int(v), ""
                except (TypeError, ValueError):
                    return False, None, f"invalid integer for {key}"

            ok_i, inst_val, err_i = _opt_int("instances_tracked", None)
            if not ok_i:
                self._send(400, {"ok": False, "error": err_i})
                return
            ok_d, dwell_val, err_d = _opt_int("dwell_minutes", None)
            if not ok_d:
                self._send(400, {"ok": False, "error": err_d})
                return
            ok_r, rec_val, err_r = _opt_int("recommended_max_min", 45)
            if not ok_r:
                self._send(400, {"ok": False, "error": err_r})
                return
            res = sam3_tracker_engine.track_custom_concept(
                concept_prompt=str(body.get("concept_prompt") or body.get("prompt") or "forklift & WPC pallet"),
                site=str(body.get("site") or "Espacios Importados"),
                camera_id=str(body.get("camera_id") or "L12154607-CH23/24 · MUELLE 1 y 2"),
                instances_tracked=inst_val,
                trajectory_path=body.get("trajectory_path"),
                dwell_minutes=dwell_val,
                recommended_max_min=rec_val,
                notes_es=str(body.get("notes_es") or ""),
            )
            self._send(200, res)
        elif path == "/api/cameras/people_breaks/identify":
            res = sam3_tracker_engine.assign_person_identity(
                person_code=str(body.get("person_code") or "PER-003"),
                full_name=str(body.get("full_name") or ""),
                role_title=body.get("role_title"),
                visual_cue_es=body.get("visual_cue_es"),
                identified_by=str(body.get("identified_by") or "CEO Juan David & Jasmel"),
            )
            self._send(200 if res.get("ok") else 400, res)
        elif path == "/api/cameras/people_breaks/log":
            dur_raw = body.get("duration_min")
            if "duration_min" in body and dur_raw is not None:
                if isinstance(dur_raw, bool):
                    self._send(400, {"ok": False, "error": "invalid integer for duration_min"})
                    return
                try:
                    dur_val = int(dur_raw.strip()) if isinstance(dur_raw, str) else int(dur_raw)
                except (TypeError, ValueError):
                    self._send(400, {"ok": False, "error": "invalid integer for duration_min"})
                    return
            else:
                dur_val = 8
            res = sam3_tracker_engine.log_person_break_event(
                person_code=str(body.get("person_code") or "PER-003"),
                event_kind=str(body.get("event_kind") or "bathroom"),
                duration_min=dur_val,
                start_time=body.get("start_time"),
                end_time=body.get("end_time"),
                camera_id=str(body.get("camera_id") or "L12154607-CH10 · BAÑOS Y CAFETIN"),
                notes_es=str(body.get("notes_es") or ""),
            )
            self._send(200, res)
        elif path == "/api/cameras/sync":
            st = cameras.status(os.path.join(SAMPLES, "cameras.json"), force=True)
            self._send(200, camera_report.enrich_status_payload(st))
        elif path == "/api/reports/company_daily/send":
            companies = body.get("companies") or (["building", "unitec"] if not body.get("company") else [body.get("company")])
            self._send(200, daily_company_reports.dispatch_company_reports(
                companies=companies,
                to_emails_override=body.get("emails"),
                send_email=bool(body.get("send_email", True)),
                send_telegram=bool(body.get("send_telegram", True)),
            ))
        elif path == "/api/reports/company_daily/recipients":
            if body.get("discover_telegram"):
                self._send(200, daily_company_reports.discover_juan_telegram_chat_id())
            else:
                self._send(200, daily_company_reports.save_recipients_config(body))
        elif path == "/api/voice/command":
            cmd = (body.get("command") or body.get("message") or "").strip()
            lang = body.get("lang", "es")
            ch = body.get("channel", "text")
            if not cmd:
                self._send(400, {"ok": False, "error": "empty command"})
                return

            # Step A: Fast El Jefesito control (theme, lang, close day, print, name)
            ctl = jefesito.control(cmd, lang=lang)
            if ctl:
                res = {
                    "ok": True,
                    "action": "control",
                    "parsed": {"action": "control"},
                    "reply": ctl["reply"],
                    "ui": ctl.get("ui"),
                    "sources": ctl.get("sources", []),
                    "grounded": True,
                    "dev_ticket": None,
                }
                jefesito.record(cmd, ch, res.get("action"), lang)
                self._send(200, res)
                return

            # Step B: Multi-intent compound orders -> single execution through ceo_action_brain
            clauses = ceo_action_brain.split_compound_commands(cmd)
            if len(clauses) > 1:
                action_res = ceo_action_brain.execute_ceo_chat(cmd, lang=lang)
                intents_lbl = ", ".join(action_res.get("compound_intents") or ["compound"])
                res = {
                    "ok": True,
                    "action": "compound_execution",
                    "is_compound": True,
                    "compound": True,
                    "steps_executed": len(action_res.get("actions_executed", [])),
                    "compound_intents": action_res.get("compound_intents", []),
                    "company": action_res.get("company", "all"),
                    "reply": action_res.get("reply", "Acciones ejecutadas correctamente."),
                    "action_result": action_res.get("action_result"),
                    "actions_executed": action_res.get("actions_executed", []),
                    "inline_cards": action_res.get("inline_cards", []),
                    "ui": {"refresh_calendar": True, "refresh_memory": True},
                    "matched_function": None,
                    "sources": [f"mc.db ({intents_lbl})"],
                    "grounded": True,
                    "dev_ticket": None,
                }
                jefesito.record(cmd, ch, res.get("action"), lang)
                self._send(200, res)
                return

            # Step C: Single-clause routing (skip ceo_delegation in voice_commands to prevent double execution)
            parsed_vc = voice_commands.parse(cmd, lang)
            v_res = None
            if parsed_vc.get("action") != "ceo_delegation":
                v_res = voice_commands.execute(
                    cmd,
                    lang=lang,
                    samples_dir=SAMPLES,
                    channel=ch,
                    auto_escalate=False,
                    allow_unknown_ask=False,
                )

            _VC_ALLOW = (
                "catalog_function", "switch_company", "open_tab", "schedule_event",
                "email_reminder", "save_note", "save_task", "save_meeting", "save_email",
                "control", "read_brief", "download_report", "sync_integrations",
                "approve_draft", "draft_reply", "complete_task", "confirm_coffee",
                "help", "explain_plans", "escalate_dev", "learn_company", "send_twice_daily_report",
                "trigger_camera_vigilant", "status_digest", "switch_slot", "learn_voice",
            )
            if v_res and (v_res.get("action") in _VC_ALLOW or (v_res.get("action") == "ask" and v_res.get("grounded"))):
                res = v_res
            else:
                action_res = ceo_action_brain.execute_ceo_chat(cmd, lang=lang)
                intent_val = action_res.get("intent") or "conversational_chat"
                if intent_val != "unknown" and action_res.get("reply"):
                    ui_merged = dict((v_res or {}).get("ui") or {})
                    ui_merged["refresh_calendar"] = True
                    ui_merged["refresh_memory"] = True
                    res = {
                        "ok": True,
                        "action": intent_val,
                        "company": action_res.get("company", "all"),
                        "reply": action_res.get("reply", ""),
                        "action_result": action_res.get("action_result"),
                        "actions_executed": action_res.get("actions_executed", []),
                        "inline_cards": action_res.get("inline_cards", []),
                        "ui": ui_merged,
                        "matched_function": (v_res or {}).get("matched_function"),
                        "sources": [f"mc.db ({intent_val})"],
                        "grounded": True,
                        "dev_ticket": None,
                    }
                else:
                    res = {
                        "ok": True,
                        "action": "conversational_chat",
                        "reply": "Estoy listo para ayudarte con correos pendientes, agenda, llamadas o métricas.",
                        "ui": {},
                        "grounded": True,
                        "dev_ticket": None,
                    }
            jefesito.record(cmd, ch, res.get("action"), lang)
            self._send(200, res)
        elif path == "/api/voice/transcribe":
            audio_b64 = str(body.get("audio_base64") or body.get("audio") or "").strip()
            mime_t = str(body.get("mime_type") or "audio/webm").strip()
            lng = str(body.get("lang") or "es").strip()
            if not audio_b64:
                self._send(400, {"ok": False, "error": "audio_base64_required", "transcript": ""})
                return
            tr = _transcribe_audio_with_gemini(audio_base64=audio_b64, mime_type=mime_t, lang=lng)
            self._send(200, {
                "ok": bool(tr.get("ok")),
                "transcript": tr.get("transcript", ""),
                "empty_audio": bool(tr.get("empty_audio")),
                "lang": lng,
                "provider": tr.get("provider", "none"),
                "model": tr.get("model", "none"),
                "latency_ms": tr.get("latency_ms", 0),
                "error": tr.get("error"),
            })
        elif path == "/api/assistant/live_turn":
            import spark_followup_engine
            cmd = body.get("command") or body.get("message") or ""
            ch = body.get("channel") or "chat"
            lang = body.get("lang") or "es"
            res = spark_followup_engine.handle_live_turn(cmd, channel=ch, lang=lang, samples_dir=SAMPLES)
            try:
                if not res.get("silent"):
                    import audit_ledger
                    audit_ledger.log_event("change", f"copilot_{res.get('action', 'turn')}", str(cmd)[:160], str(res.get("reply") or "")[:300], "copilot_turn", str((res.get("turn") or {}).get("id") or ""), channel=str(ch))
            except Exception:
                pass
            self._send(200 if res.get("ok") else 400, res)
        elif path == "/api/assistant/item_action":
            import spark_followup_engine
            res = spark_followup_engine.handle_item_action(body)
            res_ok = bool(res.get("ok", False))
            res_st = str(res.get("status") or ("ok" if res_ok else "failed")).lower()
            is_dup = bool(res.get("duplicate"))
            is_conflict = bool(res.get("conflict"))
            try:
                import audit_ledger
                act_n = str(body.get("action") or "action")
                knd_n = str(body.get("kind") or "item")
                if not is_dup:
                    if act_n == "approve_send":
                        confirmed_send = res_ok and res_st in ("sent", "accepted", "delivered")
                        cat_n = "sent" if confirmed_send else "change"
                        aud_act = "item_approve_send" if confirmed_send else ("item_approve_send_conflict" if is_conflict else "item_approve_send_failed")
                    else:
                        cat_n = "approved_closed" if (act_n == "done" and res_ok) else "change"
                        aud_act = f"item_{act_n}"
                    audit_ledger.log_event(
                        cat_n,
                        aud_act,
                        f"{aud_act.upper()} ({knd_n}): {body.get('title') or body.get('target') or body.get('id') or ''}",
                        str(body.get("draft_text") or res.get("summary") or res.get("error") or "")[:240],
                        knd_n,
                        str(body.get("id") or ""),
                        channel=str(body.get("channel") or "copilot"),
                        status=res_st,
                    )
            except Exception:
                pass
            http_code = 409 if is_conflict else (200 if res_ok else 400)
            self._send(http_code, res)
        elif path == "/api/assistant/sweep":
            import spark_followup_engine
            self._send(200, spark_followup_engine.run_sweep())
        elif path == "/api/assistant/company_delegate":
            import uuid, datetime, outbound_auth
            co = str(body.get("company") or "all").strip()
            who = str(body.get("who") or "Equipo").strip()
            raw_contact = str(body.get("contact") or "").strip()
            raw_msg = str(body.get("message") or "").strip()
            raw_ch = str(body.get("channel") or "").strip().lower()
            auto_chase = bool(body.get("auto_chase", True))
            val = outbound_auth.validate_delegation_request(raw_ch, raw_contact, raw_msg)
            if not val["ok"]:
                self._send(val.get("http_code", 400), {
                    "ok": False,
                    "dispatched": False,
                    "status": "rejected",
                    "channel": raw_ch,
                    "error": val["error"],
                    "summary": val["summary"],
                })
                return
            ch = val["channel"]
            contact = val["destination"]
            msg_txt = val["message"]
            now_s = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            due_s = (datetime.datetime.now() + datetime.timedelta(hours=2)).strftime("%Y-%m-%d %H:%M")
            fid = "F-" + uuid.uuid4().hex[:8]
            # Store non-actionable initial state (AUTO-CHASE=OFF); enable ONLY after confirmed dispatch + receipt link!
            init_note = f"[AUTO-CHASE=OFF · Canal={ch.upper()} · Contacto={contact}] {msg_txt[:220]}"
            db_p = os.environ.get("MC_DB_PATH") or os.path.join(ROOT, "data", "mc.db")
            try:
                knowledge_store.add_task(f"[{co.upper()}] {who}: {msg_txt[:110]}", company=co, owner=who, due=due_s[:10], severity="high", notes=init_note)
            except Exception:
                pass
            try:
                import sqlite3
                with sqlite3.connect(db_p, timeout=20.0) as conn:
                    conn.execute("CREATE TABLE IF NOT EXISTS followups (id TEXT PRIMARY KEY, who TEXT, what TEXT, deadline TEXT, company TEXT, status TEXT, notes TEXT, created_at TEXT)")
                    conn.execute("INSERT OR IGNORE INTO followups (id, who, what, deadline, company, status, notes, created_at) VALUES (?,?,?,?,?,?,?,?)",
                                 (fid, f"{who} ({contact})", msg_txt[:220], due_s, co, "awaiting_dispatch", init_note, now_s))
                    conn.commit()
            except Exception:
                pass
            dispatch_ok = False
            dispatch_status = "failed"
            dispatch_detail = ""
            dispatch_err = ""
            outbound_id = None
            final_fu_status = "failed_delivery"
            link_ok = True
            if ch == "call":
                c_res = voice_calls_engine.initiate_ai_phone_call(contact_name=who, to_phone=contact, objective=msg_txt, company=co, auto_execute=True)
                dispatch_ok = bool(c_res.get("ok"))
                dispatch_status = "initiated" if dispatch_ok else "failed"
                dispatch_err = "" if dispatch_ok else str(c_res.get("error") or "call_failed")
                dispatch_detail = f"Llamada IA #{c_res.get('call_id')} ({'en vivo' if c_res.get('live_dispatched') else dispatch_err or 'registrada'})"
            elif ch == "sms":
                s_res = text_messaging.send_text_message(to_phone=contact, message=f"[{co.upper()}] {msg_txt}", contact_name=who, company=co, channel="sms")
                s_st = str(s_res.get("status") or "").strip().lower()
                dispatch_ok = bool(s_res.get("ok")) and s_st in ("accepted", "delivered", "sent")
                dispatch_status = s_st if s_st else ("accepted" if dispatch_ok else "failed")
                outbound_id = s_res.get("id")
                dispatch_err = "" if dispatch_ok else str((s_res.get("gateway") or {}).get("error") or s_res.get("error") or "sms_failed")
                if dispatch_ok and outbound_id:
                    try:
                        link_res = text_messaging.link_sms_followup(int(outbound_id), fid)
                    except Exception as _lnk_exc:
                        link_res = {"ok": False, "error": str(_lnk_exc)}
                    if not link_res.get("ok"):
                        link_ok = False
                        dispatch_ok = False
                        dispatch_status = "suspended_link_error"
                        dispatch_err = str(link_res.get("error") or "receipt_link_failed")
                        final_fu_status = "suspended_link_error"
                    elif link_res.get("reconciled_failed"):
                        dispatch_ok = False
                        dispatch_status = "failed"
                        dispatch_err = "carrier_failed_before_link"
                        final_fu_status = "failed_delivery"
                dispatch_detail = (
                    f"SMS {dispatch_status} a {contact}"
                    if dispatch_ok
                    else f"SMS no entregado ({dispatch_err}); seguimiento {fid} detenido ({final_fu_status}, sin reenvío automático)"
                )
            elif ch == "whatsapp":
                try:
                    wa_res = meta_whatsapp.approve_and_send_reply(target=contact, reply_text=f"⚡ [{co.upper()}] Para {who}:\n{msg_txt}", human_delay_sec=0)
                    dispatch_ok = bool(wa_res and wa_res.get("ok"))
                    dispatch_status = "sent" if dispatch_ok else "failed"
                    dispatch_err = "" if dispatch_ok else str((wa_res or {}).get("error") or "whatsapp_unavailable")
                except Exception as _wa_exc:
                    dispatch_ok = False
                    dispatch_status = "failed"
                    dispatch_err = str(_wa_exc)
                dispatch_detail = f"WhatsApp enviado a {contact}" if dispatch_ok else f"WhatsApp no enviado ({dispatch_err}); no se usó Telegram como reemplazo"
            elif ch == "email":
                e_id = google_workspace.send_gmail_smtp(contact, f"[{co.upper()}] Tarea Delegada — Building AI", msg_txt)
                dispatch_ok = bool(e_id)
                dispatch_status = "sent" if dispatch_ok else "failed"
                dispatch_err = "" if dispatch_ok else "email_send_failed"
                dispatch_detail = f"Correo enviado a {contact}" if dispatch_ok else f"Correo no enviado a {contact}; seguimiento {fid} detenido"
            else:  # telegram ONLY
                t_res = text_messaging.send_text_message(to_phone=contact, message=f"⚡ [{co.upper()}] Para {who}:\n{msg_txt}", contact_name=who, company=co, channel="telegram")
                t_st = str(t_res.get("status") or "").strip().lower()
                dispatch_ok = bool(t_res.get("ok")) and t_st in ("sent", "accepted", "delivered")
                dispatch_status = t_st if t_st else ("sent" if dispatch_ok else "failed")
                outbound_id = t_res.get("id")
                dispatch_err = "" if dispatch_ok else str((t_res.get("gateway") or {}).get("error") or t_res.get("error") or "telegram_failed")
                dispatch_detail = f"Telegram enviado a {contact}" if dispatch_ok else f"Telegram no entregado ({dispatch_err}); seguimiento {fid} detenido"
            final_auto_chase = bool(dispatch_ok and link_ok and auto_chase)
            yn_item_id = ""
            try:
                import yellow_note_checklist
                yn_b = yellow_note_checklist.add_checklist_item(
                    task_id="PINNED-MASTER",
                    text=f"[{fid} · {who}] {msg_txt[:150]}",
                    channel_tag=ch if ch in ("whatsapp", "call", "text") else "todo",
                    contact=contact,
                    pin_on_screen=True,
                )
                yn_item_id = str(yn_b.get("added_item_id") or "")
                if yn_item_id:
                    yellow_note_checklist.update_item_assignment_meta(
                        item_id=yn_item_id,
                        assigned_to=who,
                        contact=contact,
                        dispatch_status="sent" if dispatch_ok else "not_sent",
                        channel=ch,
                        log_message=f"[{fid} · {ch.upper()}] {dispatch_detail} — «{msg_txt[:180]}»",
                    )
            except Exception:
                yn_item_id = ""
            yn_tag = f" · yn_item_id={yn_item_id}" if yn_item_id else ""
            final_note = f"[AUTO-CHASE={'ON' if final_auto_chase else 'OFF'} · Canal={ch.upper()} · Contacto={contact}{yn_tag}] {msg_txt[:200]}"
            try:
                import sqlite3
                with sqlite3.connect(db_p, timeout=20.0) as conn:
                    conn.execute("BEGIN IMMEDIATE")
                    # Recheck SMS receipt inside the same transaction so post-link failures never commit as `sent`!
                    if ch == "sms" and outbound_id and dispatch_ok:
                        r_row = conn.execute(
                            "SELECT status FROM sms_provider_receipts WHERE text_id=? LIMIT 1",
                            (int(outbound_id),),
                        ).fetchone()
                        if not r_row:
                            dispatch_ok = False
                            link_ok = False
                            final_auto_chase = False
                            dispatch_status = "suspended_link_error"
                            final_fu_status = "suspended_link_error"
                            dispatch_err = "receipt_row_not_found"
                        elif str(r_row[0] or "").strip().lower() == "failed":
                            dispatch_ok = False
                            final_auto_chase = False
                            dispatch_status = "failed"
                            final_fu_status = "failed_delivery"
                            dispatch_err = "carrier_failed_before_activation"
                    final_note = f"[AUTO-CHASE={'ON' if final_auto_chase else 'OFF'} · Canal={ch.upper()} · Contacto={contact}{yn_tag}] {msg_txt[:200]}"
                    if dispatch_ok and link_ok:
                        cur = conn.execute(
                            "UPDATE followups SET status='open', notes=? WHERE id=? AND status='awaiting_dispatch'",
                            (final_note, fid),
                        )
                        if cur.rowcount != 1:
                            # Another webhook/worker already changed the follow-up state (e.g. failed_delivery)
                            actual_r = conn.execute("SELECT status FROM followups WHERE id=?", (fid,)).fetchone()
                            actual_st = str(actual_r[0] if actual_r else "unknown")
                            dispatch_ok = False
                            final_auto_chase = False
                            dispatch_status = actual_st if actual_st != "open" else "state_conflict"
                            dispatch_err = f"followup_state_changed:{actual_st}"
                            final_note_off = f"[AUTO-CHASE=OFF · Canal={ch.upper()} · Contacto={contact}{yn_tag}] {msg_txt[:200]}"
                            conn.execute("UPDATE followups SET notes=? WHERE id=?", (final_note_off, fid))
                    else:
                        conn.execute(
                            "UPDATE followups SET status=?, notes=? WHERE id=? AND status IN ('awaiting_dispatch','open','pending')",
                            (final_fu_status, final_note, fid),
                        )
                    conn.commit()
            except Exception as _tx_exc:
                dispatch_ok = False
                final_auto_chase = False
                dispatch_status = "state_commit_error"
                dispatch_err = str(_tx_exc)
            try:
                import audit_ledger
                aud_cat = ("call" if ch == "call" else "sent") if dispatch_ok else "change"
                aud_act = f"company_delegate_{ch}" if dispatch_ok else f"company_delegate_{ch}_failed"
                audit_ledger.log_event(
                    aud_cat,
                    aud_act,
                    f"{'Delegado' if dispatch_ok else 'Fallo delegación'} a {who} ({ch.upper()}) — {co.upper()}",
                    f"{dispatch_detail} · {msg_txt[:200]}",
                    "followup",
                    fid,
                    channel=ch,
                    status=dispatch_status,
                )
            except Exception:
                pass
            resp_code = 200 if dispatch_ok else 502
            self._send(resp_code, {
                "ok": dispatch_ok,
                "dispatched": dispatch_ok,
                "task_created": True,
                "status": dispatch_status,
                "channel": ch,
                "to": contact,
                "outbound_id": outbound_id,
                "followup_id": fid,
                "yellow_note_item_id": yn_item_id,
                "auto_chase": final_auto_chase,
                "error": dispatch_err,
                "summary": (
                    f"✅ {dispatch_detail} · Seguimiento {fid} registrado ({'Auto-reenvío ON' if final_auto_chase else 'Manual'})."
                    if dispatch_ok
                    else f"❌ {dispatch_detail}."
                ),
            })
        elif path == "/api/cameras/cv_analyze":
            import camera_cv_engine
            src_url = str(body.get("rtsp_url") or body.get("video_source") or "").strip()
            if src_url:
                res = camera_cv_engine.analyze_video_or_rtsp(
                    source=src_url,
                    camera_id=str(body.get("camera_id") or "RTSP-01"),
                    site=str(body.get("site") or "general"),
                    zone=str(body.get("zone") or "general"),
                    max_frames=int(body.get("max_frames") or 20),
                    sample_every_n=int(body.get("sample_every_n") or 10),
                    conf=float(body.get("conf") or 0.30),
                )
            else:
                img_in = body.get("image_base64") or body.get("image_url") or body.get("image_path") or ""
                res = camera_cv_engine.analyze_frame(
                    image_input=img_in,
                    camera_id=str(body.get("camera_id") or "CAM-01"),
                    site=str(body.get("site") or "general"),
                    zone=str(body.get("zone") or "general"),
                    conf=float(body.get("conf") or 0.30),
                    return_annotated=bool(body.get("return_annotated", True)),
                )
            self._send(200 if res.get("ok") else 400, res)
        elif path == "/api/telegram/sync":
            import telegram_inbound
            self._send(200, telegram_inbound.sync_telegram_inbox(
                send_reply=bool(body.get("send_reply", True)),
            ))
        elif path == "/api/alerts/pause":
            import alerts_pause
            em_p = bool(body.get("email_alerts_paused", True))
            au_p = body.get("auto_pushes_paused")
            rsn = str(body.get("reason") or "")
            st = alerts_pause.set_pause_status(
                email_alerts_paused=em_p,
                auto_pushes_paused=bool(au_p) if au_p is not None else None,
                reason=rsn,
            )
            if em_p:
                alerts_pause.ensure_pause_reminder_pinned()
            self._send(200, {"ok": True, **st})
        elif path == "/api/computer/pair_invite":
            import computer_control_bridge
            lbl = str(body.get("label") or "Computadora Principal del CEO")
            self._send(200, computer_control_bridge.create_pairing_invite(label=lbl))
        elif path == "/api/computer/claim_pair":
            import computer_control_bridge
            caps_raw = body.get("capabilities")
            res = computer_control_bridge.claim_pairing_code(
                pair_code=str(body.get("pair_code") or ""),
                hostname=str(body.get("hostname") or ""),
                os_platform=str(body.get("os_platform") or ""),
                capabilities=caps_raw if isinstance(caps_raw, (list, dict)) else None,
            )
            self._send(200 if res.get("ok") else 400, res)
        elif path == "/api/computer/smoke_test":
            import computer_control_bridge
            res = computer_control_bridge.run_smoke_test(include_live_probe=True)
            try:
                import audit_ledger
                audit_ledger.log_event(
                    "computer",
                    "computer_smoke_test",
                    f"Smoke Test Multi-Dispositivo: {res.get('passed')}/{res.get('total')} OK",
                    f"Windows={res['matrix']['windows']} · Mac/Freefall={res['matrix']['macos_freefall']} · iPhone={res['matrix']['apple_iphone']} · {res.get('duration_ms')}ms",
                    "computer_smoke_test",
                    "smoke_test",
                    channel="web",
                )
            except Exception:
                pass
            self._send(200 if res.get("ok") else 500, res)
        elif path == "/api/computer/iphone_pair":
            import computer_control_bridge
            res = computer_control_bridge.pair_iphone_shortcut(
                label=str(body.get("label") or "iPhone del CEO (Atajos & Siri)"),
                shortcut_name=str(body.get("shortcut_name") or "El Jefecito CEO"),
                phone_hint=str(body.get("phone_hint") or ""),
            )
            try:
                import audit_ledger
                audit_ledger.log_event("connection", "iphone_pair", f"Apple iPhone vinculado: {res.get('machine_id')}", str(res.get("shortcut_name") or ""), "device", str(res.get("machine_id") or ""), channel="iphone")
            except Exception:
                pass
            self._send(200 if res.get("ok") else 400, res)
        elif path == "/api/computer/iphone_webhook":
            import computer_control_bridge
            res = computer_control_bridge.handle_iphone_shortcut_webhook(
                machine_id=str(body.get("machine_id") or ""),
                machine_token=str(body.get("machine_token") or ""),
                spoken_text=str(body.get("spoken_text") or body.get("text") or body.get("command") or ""),
                lang=str(body.get("lang") or "es"),
            )
            try:
                import audit_ledger
                audit_ledger.log_event("computer", "iphone_shortcut_webhook", f"iPhone Siri/Atajo: {str(body.get('spoken_text') or '')[:120]}", str(res.get("reply") or "")[:240], "device", str(body.get("machine_id") or ""), channel="iphone_shortcut")
            except Exception:
                pass
            self._send(200 if res.get("ok") else 401, res)
        elif path == "/api/computer/emergency_stop":
            import computer_control_bridge
            res = computer_control_bridge.emergency_stop_all()
            try:
                import audit_ledger
                audit_ledger.log_event("computer", "emergency_stop", f"Freno de Emergencia Dispositivos: {res.get('cancelled_count')} canceladas", "", "computer_command", "emergency_stop", channel="portal_ui")
            except Exception:
                pass
            self._send(200, res)
        elif path == "/api/computer/heartbeat":
            import computer_control_bridge
            res = computer_control_bridge.agent_heartbeat_and_poll(
                machine_id=str(body.get("machine_id") or ""),
                machine_token=str(body.get("machine_token") or ""),
                metrics=body.get("metrics") if isinstance(body.get("metrics"), dict) else None,
                os_platform=str(body.get("os_platform") or ""),
                hostname=str(body.get("hostname") or ""),
            )
            self._send(200 if res.get("ok") else 401, res)
        elif path == "/api/computer/result":
            import computer_control_bridge
            res = computer_control_bridge.agent_report_result(
                machine_id=str(body.get("machine_id") or ""),
                machine_token=str(body.get("machine_token") or ""),
                cmd_id=str(body.get("cmd_id") or ""),
                ok=bool(body.get("ok", True)),
                output_text=str(body.get("output_text") or ""),
                screenshot_b64=str(body.get("screenshot_b64") or ""),
            )
            self._send(200 if res.get("ok") else 401, res)
        elif path == "/api/computer/command":
            import computer_control_bridge
            nat = str(body.get("natural_text") or body.get("command") or "").strip()
            if nat and not body.get("action_type"):
                res = computer_control_bridge.execute_natural_command(
                    text=nat,
                    requested_via=str(body.get("requested_via") or "portal_ui"),
                    lang=str(body.get("lang") or "es"),
                )
            else:
                res = computer_control_bridge.queue_command(
                    action_type=str(body.get("action_type") or "system_status"),
                    params=body.get("params") if isinstance(body.get("params"), dict) else {},
                    instruction=nat or str(body.get("instruction") or ""),
                    title=str(body.get("title") or ""),
                    machine_id=str(body.get("machine_id") or ""),
                    preferred_platform=str(body.get("preferred_platform") or ""),
                    requested_via=str(body.get("requested_via") or "portal_ui"),
                )
            try:
                import audit_ledger
                audit_ledger.log_event("computer", "computer_command", f"Orden PC: {nat or body.get('action_type', 'cmd')}", str(res.get("reply") or "")[:240], "computer_command", str((res.get("command") or {}).get("cmd_id") or ""), channel=str(body.get("requested_via") or "portal_ui"))
            except Exception:
                pass
            self._send(200 if res.get("ok") else 400, res)
        elif path == "/api/computer/decide":
            import computer_control_bridge
            res = computer_control_bridge.decide_command(
                cmd_id=str(body.get("cmd_id") or body.get("id") or ""),
                decision=str(body.get("decision") or body.get("action") or "approve"),
            )
            try:
                import audit_ledger
                dec_s = str(body.get("decision") or body.get("action") or "approve")
                audit_ledger.log_event("approved_closed" if dec_s == "approve" else "computer", f"computer_{dec_s}", f"PC comando {dec_s.upper()}: {body.get('cmd_id') or body.get('id') or ''}", "", "computer_command", str(body.get("cmd_id") or body.get("id") or ""), channel="computer")
            except Exception:
                pass
            self._send(200 if res.get("ok") else 400, res)
        elif path == "/api/computer/unpair":
            import computer_control_bridge
            res = computer_control_bridge.unpair_machine(str(body.get("machine_id") or ""))
            self._send(200 if res.get("ok") else 400, res)
        elif path == "/api/mcp/call":
            t_name = str(body.get("name") or body.get("tool") or "")
            t_args = body.get("arguments") or {}
            res = csuite_intelligence.call_mcp_tool_endpoint(t_name, t_args)
            self._send(200 if res.get("ok") else 400, res)
        else:
            self._send(404, {"error": "not found"})


if __name__ == "__main__":
    import threading

    def _bg_boot():
        try:
            _seed_if_empty()
            camera_report.start_scheduler()
            daily_brief_pusher.start_scheduler()
            daily_company_reports.start_daily_company_scheduler()
            google_workspace.start_realtime_sync_loop(60, sync_fn=lambda: _maybe_auto_refresh_emails(force=False, min_interval_sec=50.0))
            def _saas_live_loop():
                time.sleep(15)
                while True:
                    try:
                        unitec_ingest.sync_from_live()
                    except Exception:
                        pass
                    try:
                        buildingapp_ingest.sync_from_live()
                    except Exception:
                        pass
                    time.sleep(600)
            threading.Thread(target=_saas_live_loop, daemon=True, name="saas-live-ttl-sync").start()
            import spark_followup_engine
            spark_followup_engine.start_sweeper(60)
            import telegram_inbound
            telegram_inbound.start_background_poller(12)
            try:
                meta_whatsapp.ensure_bridge_running_if_paired()
            except Exception:
                pass
            def _cal_30m_loop():
                time.sleep(25)
                while True:
                    try:
                        knowledge_store.check_upcoming_30m_reminders()
                    except Exception:
                        pass
                    time.sleep(60)
            threading.Thread(target=_cal_30m_loop, daemon=True, name="cal-30m-sms-reminders").start()
            import alerts_pause
            alerts_pause.ensure_pause_reminder_pinned()
        except Exception as e:
            print(f"[boot] background init warning: {e}", flush=True)

    threading.Thread(target=_bg_boot, daemon=True).start()
    http_server_mod = __import__("http.server").server
    http_server_mod.ThreadingHTTPServer.request_queue_size = 64
    http_server_mod.ThreadingHTTPServer.allow_reuse_address = True
    srv = http_server_mod.ThreadingHTTPServer(
        ("0.0.0.0", PORT), Handler)
    import signal as _sig

    def _graceful_stop(_signum, _frame):
        print("[server] SIGTERM received, shutting down gracefully...", flush=True)
        threading.Thread(target=srv.shutdown, daemon=True).start()

    try:
        _sig.signal(_sig.SIGTERM, _graceful_stop)
    except Exception:
        pass
    print(f"La Jefatura demo -> http://localhost:{PORT}  (Ctrl-C to stop)", flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
