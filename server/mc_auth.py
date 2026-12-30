"""Shared Mission Control authentication & session handling (`server/mc_auth.py`).

Fail-closed auth for single-tenant or isolated deployments:
- Token read from `MC_EXPORT_TOKEN` env var or git-ignored `data/mc_token.secret`.
- NEVER hardcoded in source.
- Supports `X-MC-Token`, `Authorization: Bearer <token>`, or HMAC-SHA256 signed
  `lj_session` HttpOnly cookie issued by `POST /api/auth/login`.
- Includes per-IP brute-force rate limiting on login attempts.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import secrets
import threading
import time
from typing import Any

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
TOKEN_FILE = os.path.join(ROOT, "data", "mc_token.secret")
SESSION_COOKIE_NAME = "lj_session"
SESSION_TTL_SEC = 7 * 24 * 3600
ROOM_COOKIE_NAME = "lj_room_session"
ROOM_SESSION_TTL_SEC = 7 * 24 * 3600

_BOOT_SECRET = secrets.token_bytes(32)
_LOGIN_LOCK = threading.Lock()
_LOGIN_FAILS: dict[str, list[float]] = {}
LOGIN_MAX_FAILS = 5
LOGIN_WINDOW_SEC = 300.0


def get_token() -> str:
    env = os.environ.get("MC_EXPORT_TOKEN", "").strip()
    if env:
        return env
    try:
        with open(TOKEN_FILE, encoding="utf-8") as f:
            return f.read().strip()
    except OSError:
        return ""


def _session_key() -> bytes:
    env_k = os.environ.get("MC_SESSION_SECRET", "").strip()
    if env_k:
        return hashlib.sha256(env_k.encode("utf-8")).digest()
    tok = get_token()
    if tok:
        return hashlib.sha256((tok + ":lj-session-v1").encode("utf-8")).digest()
    return _BOOT_SECRET


def token_ok(provided: str) -> bool:
    expected = get_token()
    if not expected or not provided:
        return False
    return hmac.compare_digest(provided.strip(), expected)


def create_session_cookie_value(actor: str = "owner", tenant: str = "default", ttl_sec: int = SESSION_TTL_SEC) -> str:
    exp = int(time.time()) + max(60, int(ttl_sec))
    payload = json.dumps({"sub": actor, "tid": tenant, "exp": exp}, separators=(",", ":")).encode("utf-8")
    p_b64 = base64.urlsafe_b64encode(payload).rstrip(b"=").decode("ascii")
    sig = hmac.new(_session_key(), p_b64.encode("ascii"), hashlib.sha256).digest()
    s_b64 = base64.urlsafe_b64encode(sig).rstrip(b"=").decode("ascii")
    return f"{p_b64}.{s_b64}"


def verify_session_cookie_value(raw_val: str) -> dict[str, Any] | None:
    if not raw_val or "." not in raw_val:
        return None
    try:
        p_b64, s_b64 = raw_val.strip().split(".", 1)
        expected_sig = hmac.new(_session_key(), p_b64.encode("ascii"), hashlib.sha256).digest()
        expected_b64 = base64.urlsafe_b64encode(expected_sig).rstrip(b"=").decode("ascii")
        if not hmac.compare_digest(s_b64, expected_b64):
            return None
        pad = "=" * ((4 - len(p_b64) % 4) % 4)
        data = json.loads(base64.urlsafe_b64decode(p_b64 + pad).decode("utf-8"))
        if int(data.get("exp") or 0) < int(time.time()):
            return None
        return data
    except Exception:
        return None


def extract_cookie(headers: Any, name: str = SESSION_COOKIE_NAME) -> str:
    cookie_hdr = ""
    try:
        cookie_hdr = headers.get("Cookie") or headers.get("cookie") or ""
    except Exception:
        return ""
    for part in cookie_hdr.split(";"):
        part = part.strip()
        if part.startswith(name + "="):
            return part.split("=", 1)[1].strip()
    return ""


def extract_bearer(headers: Any) -> str:
    try:
        auth = (headers.get("Authorization") or headers.get("authorization") or "").strip()
    except Exception:
        return ""
    if auth.lower().startswith("bearer "):
        return auth[7:].strip()
    return ""


def request_authenticated(headers: Any) -> bool:
    """Strictly verify X-MC-Token, Authorization: Bearer, or signed HttpOnly session cookie."""
    hdr_tok = (headers.get("X-MC-Token") or "").strip() if headers else ""
    if hdr_tok and token_ok(hdr_tok):
        return True
    bearer = extract_bearer(headers)
    if bearer and token_ok(bearer):
        return True
    sess = extract_cookie(headers, SESSION_COOKIE_NAME)
    if sess and verify_session_cookie_value(sess) is not None:
        return True
    return False


def build_set_cookie_header(value: str, secure: bool = True, max_age: int = SESSION_TTL_SEC) -> str:
    parts = [
        f"{SESSION_COOKIE_NAME}={value}",
        "Path=/",
        "HttpOnly",
        "SameSite=Lax",
        f"Max-Age={int(max_age)}",
    ]
    if secure:
        parts.append("Secure")
    return "; ".join(parts)


def build_clear_cookie_header(secure: bool = True) -> str:
    return build_set_cookie_header("", secure=secure, max_age=0)


def create_room_session_cookie_value(
    room_id: str,
    invite_id: str,
    staff_name: str,
    role: str = "staff",
    ttl_sec: int = ROOM_SESSION_TTL_SEC,
) -> str:
    """Mint an HMAC-SHA256 signed session cookie scoped strictly to a single War Room."""
    exp = int(time.time()) + max(60, int(ttl_sec))
    payload = json.dumps(
        {
            "sub": str(staff_name or "Staff")[:80],
            "role": str(role or "staff")[:20],
            "rid": str(room_id or "")[:64],
            "iid": str(invite_id or "")[:64],
            "exp": exp,
        },
        separators=(",", ":"),
    ).encode("utf-8")
    p_b64 = base64.urlsafe_b64encode(payload).rstrip(b"=").decode("ascii")
    sig = hmac.new(_session_key(), ("room:" + p_b64).encode("ascii"), hashlib.sha256).digest()
    s_b64 = base64.urlsafe_b64encode(sig).rstrip(b"=").decode("ascii")
    return f"{p_b64}.{s_b64}"


def verify_room_session_cookie_value(raw_val: str) -> dict[str, Any] | None:
    if not raw_val or "." not in raw_val:
        return None
    try:
        p_b64, s_b64 = raw_val.strip().split(".", 1)
        expected_sig = hmac.new(_session_key(), ("room:" + p_b64).encode("ascii"), hashlib.sha256).digest()
        expected_b64 = base64.urlsafe_b64encode(expected_sig).rstrip(b"=").decode("ascii")
        if not hmac.compare_digest(s_b64, expected_b64):
            return None
        pad = "=" * ((4 - len(p_b64) % 4) % 4)
        data = json.loads(base64.urlsafe_b64decode(p_b64 + pad).decode("utf-8"))
        if int(data.get("exp") or 0) < int(time.time()):
            return None
        if not data.get("rid") or not data.get("iid"):
            return None
        return data
    except Exception:
        return None


def get_room_session(headers: Any) -> dict[str, Any] | None:
    """Return verified room-scoped staff session dict if present and valid."""
    raw = extract_cookie(headers, ROOM_COOKIE_NAME)
    if not raw:
        return None
    return verify_room_session_cookie_value(raw)


def build_room_set_cookie_header(value: str, secure: bool = True, max_age: int = ROOM_SESSION_TTL_SEC) -> str:
    parts = [
        f"{ROOM_COOKIE_NAME}={value}",
        "Path=/",
        "HttpOnly",
        "SameSite=Lax",
        f"Max-Age={int(max_age)}",
    ]
    if secure:
        parts.append("Secure")
    return "; ".join(parts)


def build_room_clear_cookie_header(secure: bool = True) -> str:
    return build_room_set_cookie_header("", secure=secure, max_age=0)


def check_login_rate_limit(client_ip: str) -> tuple[bool, int]:
    """Return (allowed, retry_after_sec)."""
    ip = (client_ip or "unknown").strip()
    now = time.time()
    cutoff = now - LOGIN_WINDOW_SEC
    with _LOGIN_LOCK:
        fails = [t for t in _LOGIN_FAILS.get(ip, []) if t > cutoff]
        _LOGIN_FAILS[ip] = fails
        if len(fails) >= LOGIN_MAX_FAILS:
            retry = int(max(1, LOGIN_WINDOW_SEC - (now - fails[0])))
            return False, retry
        return True, 0


def record_login_failure(client_ip: str) -> None:
    ip = (client_ip or "unknown").strip()
    now = time.time()
    with _LOGIN_LOCK:
        fails = [t for t in _LOGIN_FAILS.get(ip, []) if t > now - LOGIN_WINDOW_SEC]
        fails.append(now)
        _LOGIN_FAILS[ip] = fails


def clear_login_failures(client_ip: str) -> None:
    ip = (client_ip or "unknown").strip()
    with _LOGIN_LOCK:
        _LOGIN_FAILS.pop(ip, None)


def is_remote(headers: Any) -> bool:
    """Detect requests arriving via proxy/CDN/public hostname."""
    if not headers:
        return False
    if headers.get("Cf-Connecting-Ip") or headers.get("X-Forwarded-For") or headers.get("X-Real-Ip"):
        return True
    host = (headers.get("Host") or "").strip().lower()
    if host and not (host.startswith("127.0.0.1") or host.startswith("localhost") or host.startswith("[::1]")):
        return True
    return False
