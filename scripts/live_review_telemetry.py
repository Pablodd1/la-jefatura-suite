"""
Live Review Telemetry & Study Recorder (`scripts/live_review_telemetry.py`)
===========================================================================
Captures every server-side HTTP API/page event and client-side UX interaction
during live executive reviews (e.g., video call with CEO Juan on `/ceo-deck?setup=1#setup`
and `/demo.html`) for post-session UX, latency, voice, and reliability study.

Security guarantee:
- Automatically redacts all credential/secret fields (`app_password`, `auth_token_or_secret`,
  `account_sid_or_key`, `calendar_ical_url`, `password`, `token`, `secret`, `api_key`)
  so raw secrets are NEVER written to telemetry logs.
"""
from __future__ import annotations

import datetime
import hashlib
import json
import os
import threading
import time
from typing import Any, Dict, List

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.path.join(ROOT, "data")
os.makedirs(DATA_DIR, exist_ok=True)

JSONL_PATH = os.path.join(DATA_DIR, "live_review_telemetry.jsonl")
READABLE_LOG_PATH = os.path.join(DATA_DIR, "live_review_readable.log")

_LOCK = threading.Lock()

SENSITIVE_SUBSTRINGS = (
    "pass",
    "secret",
    "token",
    "api_key",
    "apikey",
    "sid_or_key",
    "ical",
    "authorization",
    "cookie",
    "pair_code",
    "oauth",
    "raw_text",
    "transcript",
    "body",
    "hrv",
    "sleep",
    "email_address",
    "app_password",
)


def _now_iso() -> str:
    return datetime.datetime.now().astimezone().isoformat(timespec="milliseconds")


def sanitize_obj(obj: Any, depth: int = 0) -> Any:
    """Recursively mask any sensitive fields while preserving length metadata for study."""
    if depth > 5:
        return "<max-depth>"
    if isinstance(obj, dict):
        out: Dict[str, Any] = {}
        for k, v in obj.items():
            kl = str(k).lower()
            if any(s in kl for s in SENSITIVE_SUBSTRINGS):
                sval = "" if v is None else str(v)
                out[k] = f"[REDACTED len={len(sval)}]" if sval else ""
            else:
                out[k] = sanitize_obj(v, depth + 1)
        return out
    if isinstance(obj, list):
        return [sanitize_obj(x, depth + 1) for x in obj[:25]]
    if isinstance(obj, str):
        return obj[:600] + ("…[truncated]" if len(obj) > 600 else "")
    return obj


def actor_fingerprint(headers: Any, client_address: Any = None) -> Dict[str, str]:
    """Identify distinct devices/viewers (e.g., Juan remote PC vs Jasmel local PC) safely."""
    cf_ip = (headers.get("CF-Connecting-IP") or headers.get("X-Forwarded-For") or "").split(",")[0].strip()
    country = (headers.get("CF-IPCountry") or "").strip()
    ua = (headers.get("User-Agent") or "").strip()
    host = (headers.get("Host") or "").strip()

    short_browser = "Other"
    for b in ("Edg/", "Chrome/", "Safari/", "Firefox/"):
        if b in ua:
            short_browser = b.rstrip("/")
            break
    short_os = "OtherOS"
    for o in ("Windows", "Macintosh", "iPhone", "iPad", "Android", "Linux"):
        if o in ua:
            short_os = o
            break

    if cf_ip:
        ip_hash = hashlib.sha256(cf_ip.encode("utf-8")).hexdigest()[:6]
        source = "REMOTE_CF"
        tag = f"REMOTE-{country or 'XX'}-{ip_hash} ({short_browser}/{short_os})"
    else:
        raw_ip = client_address[0] if isinstance(client_address, (tuple, list)) and client_address else "127.0.0.1"
        source = "LOCAL" if raw_ip in ("127.0.0.1", "::1") else "LAN"
        tag = f"{source}-{raw_ip} ({short_browser}/{short_os})"

    return {
        "source": source,
        "actor_tag": tag,
        "country": country or ("LOCAL" if not cf_ip else ""),
        "host": host,
        "ua_short": f"{short_browser}/{short_os}",
    }


def summarize_response_body(body: Any, ctype: str) -> Dict[str, Any]:
    """Extract high-signal summary fields from outgoing responses without bloating logs."""
    if isinstance(body, dict):
        summary: Dict[str, Any] = {}
        for key in (
            "ok",
            "error",
            "action",
            "intent",
            "company",
            "section",
            "reply",
            "spoken",
            "sync_result",
            "ping_sent_to",
            "transferred_to_phone",
            "scheduled_callback_at",
            "count",
            "inbound_count",
            "pending_decisions",
        ):
            if key in body:
                summary[key] = sanitize_obj(body[key])
        return summary
    if isinstance(body, (bytes, bytearray)):
        return {"bytes_len": len(body), "content_type": ctype}
    return {"preview": str(body)[:200]}


def record_event(record: Dict[str, Any]) -> None:
    """Thread-safe append to JSONL, human-readable log, and server stdout."""
    record.setdefault("ts", _now_iso())
    record.setdefault("epoch_ms", int(time.time() * 1000))

    kind = record.get("kind", "http")
    actor = record.get("actor_tag", "unknown")

    if kind == "client_beacon":
        ev_name = record.get("event", "unknown")
        page = record.get("page", "")
        detail = json.dumps(record.get("data", {}), ensure_ascii=False)[:260]
        readable = f"[{record['ts']}] [CLIENT:{ev_name}] {actor} page={page} | {detail}"
    elif kind == "server_exception":
        readable = (
            f"[{record['ts']}] [EXCEPTION] {actor} {record.get('method','')} {record.get('path','')} "
            f"| {record.get('error','')}"
        )
    else:
        status = record.get("status", 0)
        dur = record.get("duration_ms", 0)
        method = record.get("method", "GET")
        path = record.get("path", "")
        req_info = ""
        if record.get("req_body"):
            req_info = " req=" + json.dumps(record["req_body"], ensure_ascii=False)[:220]
        elif record.get("query"):
            req_info = " qs=" + json.dumps(record["query"], ensure_ascii=False)[:140]
        res_info = ""
        if record.get("res_summary"):
            res_info = " res=" + json.dumps(record["res_summary"], ensure_ascii=False)[:220]
        readable = f"[{record['ts']}] [HTTP {status} {dur:>4}ms] {actor} {method} {path}{req_info}{res_info}"

    line_jsonl = json.dumps(record, ensure_ascii=False)
    with _LOCK:
        try:
            with open(JSONL_PATH, "a", encoding="utf-8") as fj:
                fj.write(line_jsonl + "\n")
            with open(READABLE_LOG_PATH, "a", encoding="utf-8") as fr:
                fr.write(readable + "\n")
        except Exception:
            pass
    # Skip noisy static polling in stdout only if desired? No, keep key events & non-200s + remote traffic visible!
    is_remote = str(record.get("source", "")).startswith("REMOTE")
    is_client = kind != "http"
    is_mutation_or_err = record.get("method") == "POST" or int(record.get("status", 200) or 200) >= 400
    is_page_load = record.get("path") in ("/", "/demo.html", "/ceo-deck", "/website", "/api/daily.pdf", "/api/cameras/report.pdf")
    if is_remote or is_client or is_mutation_or_err or is_page_load:
        print(f"[LIVE-MONITOR] {readable}", flush=True)


def build_study_summary(limit_recent: int = 120) -> Dict[str, Any]:
    """Read `live_review_telemetry.jsonl` and return structured statistics for post-review study."""
    if not os.path.isfile(JSONL_PATH):
        return {"ok": True, "total_events": 0, "actors": {}, "recent": []}

    events: List[Dict[str, Any]] = []
    with open(JSONL_PATH, "r", encoding="utf-8", errors="replace") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                events.append(json.loads(line))
            except Exception:
                continue

    actors: Dict[str, int] = {}
    status_counts: Dict[str, int] = {}
    client_events: Dict[str, int] = {}
    errors: List[Dict[str, Any]] = []
    onboarding_actions: List[Dict[str, Any]] = []
    voice_and_chat: List[Dict[str, Any]] = []

    for ev in events:
        at = ev.get("actor_tag", "unknown")
        actors[at] = actors.get(at, 0) + 1
        kind = ev.get("kind", "http")
        if kind == "client_beacon":
            ename = ev.get("event", "unknown")
            client_events[ename] = client_events.get(ename, 0) + 1
            if ename in ("js_error", "promise_rejection", "splash_speech_error", "media_error"):
                errors.append(ev)
        elif kind == "server_exception":
            errors.append(ev)
        else:
            st = str(ev.get("status", 0))
            status_counts[st] = status_counts.get(st, 0) + 1
            if int(ev.get("status", 200) or 200) >= 400:
                errors.append(ev)
            p = ev.get("path", "")
            if p == "/api/ceo/live_onboarding_save":
                onboarding_actions.append(ev)
            elif p in ("/api/ceo/chat", "/api/voice/command", "/api/calls/inbound_action", "/api/ask"):
                voice_and_chat.append(ev)

    return {
        "ok": True,
        "total_events": len(events),
        "jsonl_path": JSONL_PATH,
        "readable_log_path": READABLE_LOG_PATH,
        "actors": actors,
        "http_status_counts": status_counts,
        "client_event_counts": client_events,
        "error_count": len(errors),
        "errors_recent": errors[-30:],
        "onboarding_saves": onboarding_actions[-30:],
        "voice_and_chat_interactions": voice_and_chat[-40:],
        "recent_timeline": events[-limit_recent:],
    }
