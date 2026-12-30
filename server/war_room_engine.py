"""Executive War Room & Proactive "Muse" Delegation Engine (`server/war_room_engine.py`).

Unifies:
1. Split-screen Yellow Sticky Note task control (CEO) + Miro-style draggable brainstorm canvas + room chat.
2. Scoped, revocable, expiring staff invite tokens (RBAC: staff only see their room and assigned tasks).
3. Proactive "Muse" Chief-of-Staff loop:
   - Classifies staff replies (ES/EN) as completed / blocked / update.
   - Stops auto-chase follow-ups automatically on reply.
   - Supports optional auto-checkmark (closes + archives + logs audit + commits to `executive_memory`).
   - Surfaces next priority task and stale >2h follow-ups continuously.
4. Voice / Video Call (Audio-Only or Audio+Camera) with:
   - Mandatory recording & AI transcription consent gate (Florida all-party consent / Colombia Ley 1581).
   - Pure-stdlib LiveKit Cloud JWT adapter when LIVEKIT_* env vars are set, else built-in WebRTC P2P signaling.
   - Authenticated chunked/single recording upload under `data/room_recordings/<room_id>/`.
   - `ffmpeg` audio extraction + Gemini transcription + executive summary/tasks/email draft extraction.
   - Mode C 1-click CEO approval & dispatch (Yellow Note + follow-up auto-chase + Telegram/SMS + summary email + `executive_memory`).
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import re
import secrets
import sqlite3
import subprocess
import tempfile
import time
import uuid
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
DEFAULT_DB = str(ROOT / "data" / "mc.db")
RECORDINGS_ROOT = ROOT / "data" / "room_recordings"

DISCLOSURE_ES = (
    "Aviso legal: esta llamada de equipo es asistida por inteligencia artificial y puede ser grabada "
    "y transcrita para generar resumen, delegar tareas y dar seguimiento. Al continuar, aceptas la grabación."
)
DISCLOSURE_EN = (
    "Notice: this team call is AI-assisted and may be recorded and transcribed to create a summary, "
    "delegate tasks, and follow up. By continuing, you consent to recording."
)

STICKY_COLORS: dict[str, str] = {
    "idea": "#fef08a",      # yellow
    "decision": "#bbf7d0",  # green
    "blocker": "#fecaca",   # red
    "question": "#bae6fd",  # blue
    "action": "#fed7aa",    # amber
}

MAX_RECORDING_BYTES = 25 * 1024 * 1024
SIGNAL_TTL_SEC = 60.0

SCHEMA = """
CREATE TABLE IF NOT EXISTS war_rooms (
    room_id TEXT PRIMARY KEY,
    tenant_id TEXT NOT NULL DEFAULT 'default',
    title TEXT NOT NULL,
    company TEXT NOT NULL DEFAULT 'all',
    linked_task_id TEXT NOT NULL,
    auto_checkmark INTEGER DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'active',
    created_by TEXT DEFAULT 'CEO',
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS room_invites (
    invite_id TEXT PRIMARY KEY,
    room_id TEXT NOT NULL,
    tenant_id TEXT NOT NULL DEFAULT 'default',
    staff_name TEXT NOT NULL,
    staff_email TEXT DEFAULT '',
    staff_phone TEXT DEFAULT '',
    role TEXT NOT NULL DEFAULT 'staff',
    token_hash TEXT NOT NULL,
    expires_at REAL NOT NULL,
    revoked INTEGER DEFAULT 0,
    last_seen_at REAL DEFAULT 0,
    created_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_room_invites_rid ON room_invites(room_id, revoked);

CREATE TABLE IF NOT EXISTS board_stickies (
    sticky_id TEXT PRIMARY KEY,
    room_id TEXT NOT NULL,
    tenant_id TEXT NOT NULL DEFAULT 'default',
    seq INTEGER NOT NULL DEFAULT 1,
    author_name TEXT NOT NULL DEFAULT 'CEO',
    author_role TEXT NOT NULL DEFAULT 'ceo',
    kind TEXT NOT NULL DEFAULT 'idea',
    color TEXT NOT NULL DEFAULT '#fef08a',
    text TEXT NOT NULL,
    pos_x INTEGER NOT NULL DEFAULT 40,
    pos_y INTEGER NOT NULL DEFAULT 40,
    votes_json TEXT NOT NULL DEFAULT '[]',
    promoted_item_id TEXT DEFAULT '',
    archived INTEGER DEFAULT 0,
    updated_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_board_stickies_rid_seq ON board_stickies(room_id, seq);

CREATE TABLE IF NOT EXISTS room_messages (
    msg_id TEXT PRIMARY KEY,
    room_id TEXT NOT NULL,
    tenant_id TEXT NOT NULL DEFAULT 'default',
    seq INTEGER NOT NULL DEFAULT 1,
    sender_name TEXT NOT NULL DEFAULT 'CEO',
    sender_role TEXT NOT NULL DEFAULT 'ceo',
    text TEXT NOT NULL,
    reply_to_sticky_id TEXT DEFAULT '',
    reply_to_item_id TEXT DEFAULT '',
    created_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_room_messages_rid_seq ON room_messages(room_id, seq);

CREATE TABLE IF NOT EXISTS room_sessions (
    session_id TEXT PRIMARY KEY,
    room_id TEXT NOT NULL,
    tenant_id TEXT NOT NULL DEFAULT 'default',
    mode TEXT NOT NULL DEFAULT 'video',
    provider TEXT NOT NULL DEFAULT 'webrtc_p2p',
    consent_log_json TEXT NOT NULL DEFAULT '[]',
    recording_path TEXT DEFAULT '',
    duration_sec INTEGER DEFAULT 0,
    transcript_text TEXT DEFAULT '',
    summary_text TEXT DEFAULT '',
    extracted_tasks_json TEXT NOT NULL DEFAULT '[]',
    email_draft_json TEXT NOT NULL DEFAULT '{}',
    status TEXT NOT NULL DEFAULT 'live',
    started_at REAL NOT NULL,
    ended_at REAL
);
CREATE INDEX IF NOT EXISTS ix_room_sessions_rid ON room_sessions(room_id, started_at DESC);

CREATE TABLE IF NOT EXISTS room_signals (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    room_id TEXT NOT NULL,
    from_peer TEXT NOT NULL,
    to_peer TEXT DEFAULT '',
    sig_type TEXT NOT NULL,
    payload_json TEXT NOT NULL DEFAULT '{}',
    created_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_room_signals_rid_id ON room_signals(room_id, id);
"""

_INITIALIZED_DBS: set[str] = set()


def _db_path(db_path: str | None = None) -> str:
    return str(db_path or os.environ.get("MC_DB_PATH") or DEFAULT_DB)


def _con(db_path: str | None = None) -> sqlite3.Connection:
    target = _db_path(db_path)
    os.makedirs(os.path.dirname(target), exist_ok=True)
    conn = sqlite3.connect(target, timeout=30.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA busy_timeout=30000")
    try:
        conn.execute("PRAGMA journal_mode=WAL")
    except Exception:
        pass
    if target not in _INITIALIZED_DBS:
        conn.executescript(SCHEMA)
        conn.commit()
        _INITIALIZED_DBS.add(target)
    return conn


def init_db(db_path: str | None = None) -> None:
    target = _db_path(db_path)
    _INITIALIZED_DBS.discard(target)
    conn = _con(target)
    try:
        conn.executescript(SCHEMA)
        conn.commit()
    finally:
        conn.close()


def _next_seq(conn: sqlite3.Connection, room_id: str) -> int:
    s1 = conn.execute("SELECT COALESCE(MAX(seq), 0) FROM board_stickies WHERE room_id=?", (room_id,)).fetchone()[0] or 0
    s2 = conn.execute("SELECT COALESCE(MAX(seq), 0) FROM room_messages WHERE room_id=?", (room_id,)).fetchone()[0] or 0
    return int(max(s1, s2)) + 1


def _audit_safe(category: str, action: str, title: str, detail: str, entity_type: str, entity_id: str, actor: str = "CEO", channel: str = "war_room", db_path: str | None = None) -> None:
    try:
        try:
            import audit_ledger
        except ImportError:
            from server import audit_ledger
        audit_ledger.log_event(
            category=category,
            action=action,
            title=title[:220],
            detail=detail[:800],
            entity_type=entity_type,
            entity_id=entity_id,
            actor=actor[:80],
            channel=channel,
            db_path=_db_path(db_path),
        )
    except Exception:
        pass


def _hash_token(raw: str) -> str:
    return hashlib.sha256((raw or "").strip().encode("utf-8")).hexdigest()


def _safe_room_id(room_id: str) -> str:
    clean = re.sub(r"[^A-Za-z0-9_-]", "", str(room_id or "").strip())
    return clean[:48]


def _json_loads_safe(raw: Any, fallback: Any) -> Any:
    if isinstance(raw, (list, dict)):
        return raw
    try:
        return json.loads(raw or "") if raw else fallback
    except Exception:
        return fallback


# ─────────────────────────────────────────────────────────────────────────────
# 1. ROOMS CRUD
# ─────────────────────────────────────────────────────────────────────────────
def create_room(
    title: str,
    company: str = "all",
    linked_task_id: str = "",
    auto_checkmark: bool = False,
    created_by: str = "CEO",
    tenant_id: str = "default",
    db_path: str | None = None,
) -> dict[str, Any]:
    clean_title = (title or "").strip()[:140] or "War Room Ejecutivo"
    tid_link = (linked_task_id or "").strip()
    target_db = _db_path(db_path)

    if not tid_link:
        try:
            try:
                import yellow_note_checklist as ync
            except ImportError:
                from server import yellow_note_checklist as ync
            created = ync.create_task_with_checklist(
                title=f"War Room: {clean_title}",
                items=[],
                company=company or "all",
                owner=created_by or "CEO",
                db_path=target_db,
            )
            tid_link = str(created.get("task_id") or "")
        except Exception:
            tid_link = "PINNED-MASTER"
    if not tid_link:
        tid_link = "PINNED-MASTER"

    room_id = f"WR-{uuid.uuid4().hex[:8].upper()}"
    now = time.time()
    conn = _con(target_db)
    try:
        conn.execute(
            """INSERT INTO war_rooms (room_id, tenant_id, title, company, linked_task_id, auto_checkmark, status, created_by, created_at, updated_at)
               VALUES (?, ?, ?, ?, ?, ?, 'active', ?, ?, ?)""",
            (room_id, tenant_id or "default", clean_title, (company or "all")[:40], tid_link, 1 if auto_checkmark else 0, created_by[:80], now, now),
        )
        conn.commit()
    finally:
        conn.close()

    _audit_safe("change", "war_room_created", f"War Room creado: {clean_title}", f"room_id={room_id} · task={tid_link}", "war_room", room_id, actor=created_by, db_path=target_db)
    return {
        "ok": True,
        "room_id": room_id,
        "title": clean_title,
        "company": company or "all",
        "linked_task_id": tid_link,
        "auto_checkmark": bool(auto_checkmark),
        "url": f"/room/{room_id}",
    }


def list_rooms(db_path: str | None = None) -> dict[str, Any]:
    target_db = _db_path(db_path)
    conn = _con(target_db)
    try:
        rows = conn.execute("SELECT * FROM war_rooms WHERE status='active' ORDER BY updated_at DESC LIMIT 60").fetchall()
        rooms = []
        for r in rows:
            rid = r["room_id"]
            st_cnt = conn.execute("SELECT COUNT(*) FROM board_stickies WHERE room_id=? AND archived=0", (rid,)).fetchone()[0]
            inv_cnt = conn.execute("SELECT COUNT(*) FROM room_invites WHERE room_id=? AND revoked=0 AND expires_at>?", (rid, time.time())).fetchone()[0]
            msg_cnt = conn.execute("SELECT COUNT(*) FROM room_messages WHERE room_id=?", (rid,)).fetchone()[0]
            rooms.append({
                "room_id": rid,
                "title": r["title"],
                "company": r["company"],
                "linked_task_id": r["linked_task_id"],
                "auto_checkmark": bool(r["auto_checkmark"]),
                "status": r["status"],
                "sticky_count": int(st_cnt),
                "active_invites": int(inv_cnt),
                "message_count": int(msg_cnt),
                "url": f"/room/{rid}",
                "updated_at": r["updated_at"],
            })
        return {"ok": True, "rooms": rooms}
    finally:
        conn.close()


def update_room_settings(room_id: str, auto_checkmark: bool | None = None, title: str | None = None, db_path: str | None = None) -> dict[str, Any]:
    rid = _safe_room_id(room_id)
    target_db = _db_path(db_path)
    conn = _con(target_db)
    try:
        row = conn.execute("SELECT * FROM war_rooms WHERE room_id=?", (rid,)).fetchone()
        if not row:
            return {"ok": False, "error": "room_not_found"}
        new_auto = row["auto_checkmark"] if auto_checkmark is None else (1 if auto_checkmark else 0)
        new_title = (title or row["title"]).strip()[:140]
        conn.execute("UPDATE war_rooms SET auto_checkmark=?, title=?, updated_at=? WHERE room_id=?", (new_auto, new_title, time.time(), rid))
        conn.commit()
    finally:
        conn.close()
    return {"ok": True, "room_id": rid, "auto_checkmark": bool(new_auto), "title": new_title}


def _get_room_row(room_id: str, db_path: str | None = None) -> dict[str, Any] | None:
    rid = _safe_room_id(room_id)
    conn = _con(db_path)
    try:
        row = conn.execute("SELECT * FROM war_rooms WHERE room_id=?", (rid,)).fetchone()
        return dict(row) if row else None
    finally:
        conn.close()


# ─────────────────────────────────────────────────────────────────────────────
# 2. SCOPED STAFF INVITES & REVOCATION (RBAC)
# ─────────────────────────────────────────────────────────────────────────────
def create_invite(
    room_id: str,
    staff_name: str,
    staff_email: str = "",
    staff_phone: str = "",
    role: str = "staff",
    ttl_hours: int = 168,
    portal_url: str = "",
    db_path: str | None = None,
) -> dict[str, Any]:
    rid = _safe_room_id(room_id)
    name = (staff_name or "").strip()[:80]
    if not rid or not name:
        return {"ok": False, "error": "room_id_and_staff_name_required"}
    if not _get_room_row(rid, db_path=db_path):
        return {"ok": False, "error": "room_not_found"}
    safe_role = role if role in ("staff", "observer") else "staff"
    raw_token = secrets.token_urlsafe(24)
    invite_id = f"INV-{uuid.uuid4().hex[:8].upper()}"
    now = time.time()
    exp = now + max(1, min(int(ttl_hours or 168), 720)) * 3600
    target_db = _db_path(db_path)
    conn = _con(target_db)
    try:
        conn.execute(
            """INSERT INTO room_invites (invite_id, room_id, tenant_id, staff_name, staff_email, staff_phone, role, token_hash, expires_at, revoked, last_seen_at, created_at)
               VALUES (?, ?, 'default', ?, ?, ?, ?, ?, ?, 0, 0, ?)""",
            (invite_id, rid, name, (staff_email or "").strip()[:120], (staff_phone or "").strip()[:40], safe_role, _hash_token(raw_token), exp, now),
        )
        conn.commit()
    finally:
        conn.close()

    base = (portal_url or os.environ.get("PUBLIC_PORTAL_URL", "")).rstrip("/")
    rel_url = f"/room/{rid}?invite={raw_token}"
    _audit_safe("connection", "war_room_invite_created", f"Invitación War Room para {name}", f"room={rid} · invite={invite_id} · role={safe_role}", "war_room_invite", invite_id, db_path=target_db)
    return {
        "ok": True,
        "invite_id": invite_id,
        "room_id": rid,
        "staff_name": name,
        "staff_email": (staff_email or "").strip(),
        "staff_phone": (staff_phone or "").strip(),
        "role": safe_role,
        "expires_at": exp,
        "invite_path": rel_url,
        "invite_url": f"{base}{rel_url}" if base else rel_url,
        "token": raw_token,
    }


def redeem_invite(room_id: str, raw_token: str, db_path: str | None = None) -> dict[str, Any]:
    rid = _safe_room_id(room_id)
    tok = (raw_token or "").strip()
    if not rid or not tok:
        return {"ok": False, "error": "missing_room_or_token"}
    provided_hash = _hash_token(tok)
    now = time.time()
    conn = _con(db_path)
    try:
        rows = conn.execute(
            "SELECT * FROM room_invites WHERE room_id=? AND revoked=0",
            (rid,),
        ).fetchall()
        matched = None
        for r in rows:
            if hmac.compare_digest(str(r["token_hash"] or ""), provided_hash):
                matched = r
                break
        if not matched:
            return {"ok": False, "error": "invalid_invite_token"}
        if float(matched["expires_at"] or 0) <= now:
            return {"ok": False, "error": "invite_expired"}
        conn.execute("UPDATE room_invites SET last_seen_at=? WHERE invite_id=?", (now, matched["invite_id"]))
        conn.commit()
        return {
            "ok": True,
            "invite_id": matched["invite_id"],
            "room_id": rid,
            "staff_name": matched["staff_name"],
            "staff_email": matched["staff_email"],
            "staff_phone": matched["staff_phone"],
            "role": matched["role"],
        }
    finally:
        conn.close()


def verify_invite_active(room_id: str, invite_id: str, db_path: str | None = None) -> bool:
    rid = _safe_room_id(room_id)
    iid = (invite_id or "").strip()
    if not rid or not iid:
        return False
    conn = _con(db_path)
    try:
        row = conn.execute(
            "SELECT revoked, expires_at FROM room_invites WHERE room_id=? AND invite_id=?",
            (rid, iid),
        ).fetchone()
        if not row:
            return False
        if int(row["revoked"] or 0) != 0:
            return False
        if float(row["expires_at"] or 0) <= time.time():
            return False
        return True
    finally:
        conn.close()


def revoke_invite(room_id: str, invite_id: str, db_path: str | None = None) -> dict[str, Any]:
    rid = _safe_room_id(room_id)
    iid = (invite_id or "").strip()
    target_db = _db_path(db_path)
    conn = _con(target_db)
    try:
        cur = conn.execute("UPDATE room_invites SET revoked=1 WHERE room_id=? AND invite_id=?", (rid, iid))
        conn.commit()
        ok = cur.rowcount > 0
    finally:
        conn.close()
    if ok:
        _audit_safe("change", "war_room_invite_revoked", f"Invitación revocada: {iid}", f"room={rid}", "war_room_invite", iid, db_path=target_db)
    return {"ok": ok, "room_id": rid, "invite_id": iid, "revoked": ok}


# ─────────────────────────────────────────────────────────────────────────────
# 3. MIRO-STYLE STICKIES & CHAT
# ─────────────────────────────────────────────────────────────────────────────
def upsert_sticky(
    room_id: str,
    text: str,
    kind: str = "idea",
    color: str = "",
    pos_x: int = 40,
    pos_y: int = 40,
    author_name: str = "CEO",
    author_role: str = "ceo",
    sticky_id: str = "",
    db_path: str | None = None,
) -> dict[str, Any]:
    rid = _safe_room_id(room_id)
    clean_txt = (text or "").strip()[:600]
    if not rid or not clean_txt:
        return {"ok": False, "error": "room_id_and_text_required"}
    if not _get_room_row(rid, db_path=db_path):
        return {"ok": False, "error": "room_not_found"}
    safe_kind = kind if kind in STICKY_COLORS else "idea"
    safe_color = (color or "").strip()
    if not re.match(r"^#[0-9a-fA-F]{6}$", safe_color):
        safe_color = STICKY_COLORS[safe_kind]
    px = max(0, min(int(pos_x or 0), 4000))
    py = max(0, min(int(pos_y or 0), 3000))
    now = time.time()
    sid = (sticky_id or "").strip() or f"STK-{uuid.uuid4().hex[:8].upper()}"

    conn = _con(db_path)
    try:
        seq = _next_seq(conn, rid)
        existing = conn.execute("SELECT sticky_id FROM board_stickies WHERE sticky_id=? AND room_id=?", (sid, rid)).fetchone()
        if existing:
            conn.execute(
                """UPDATE board_stickies SET text=?, kind=?, color=?, pos_x=?, pos_y=?, seq=?, updated_at=?
                   WHERE sticky_id=? AND room_id=?""",
                (clean_txt, safe_kind, safe_color, px, py, seq, now, sid, rid),
            )
        else:
            conn.execute(
                """INSERT INTO board_stickies (sticky_id, room_id, tenant_id, seq, author_name, author_role, kind, color, text, pos_x, pos_y, votes_json, promoted_item_id, archived, updated_at)
                   VALUES (?, ?, 'default', ?, ?, ?, ?, ?, ?, ?, ?, '[]', '', 0, ?)""",
                (sid, rid, seq, (author_name or "CEO")[:80], (author_role or "ceo")[:20], safe_kind, safe_color, clean_txt, px, py, now),
            )
        conn.execute("UPDATE war_rooms SET updated_at=? WHERE room_id=?", (now, rid))
        conn.commit()
        row = dict(conn.execute("SELECT * FROM board_stickies WHERE sticky_id=?", (sid,)).fetchone())
        row["votes"] = _json_loads_safe(row.get("votes_json"), [])
        return {"ok": True, "sticky": row, "seq": seq}
    finally:
        conn.close()


def move_sticky(room_id: str, sticky_id: str, pos_x: int, pos_y: int, db_path: str | None = None) -> dict[str, Any]:
    rid = _safe_room_id(room_id)
    sid = (sticky_id or "").strip()
    px = max(0, min(int(pos_x or 0), 4000))
    py = max(0, min(int(pos_y or 0), 3000))
    now = time.time()
    conn = _con(db_path)
    try:
        seq = _next_seq(conn, rid)
        cur = conn.execute(
            "UPDATE board_stickies SET pos_x=?, pos_y=?, seq=?, updated_at=? WHERE room_id=? AND sticky_id=? AND archived=0",
            (px, py, seq, now, rid, sid),
        )
        conn.commit()
        return {"ok": cur.rowcount > 0, "sticky_id": sid, "pos_x": px, "pos_y": py, "seq": seq}
    finally:
        conn.close()


def vote_sticky(room_id: str, sticky_id: str, voter_name: str, db_path: str | None = None) -> dict[str, Any]:
    rid = _safe_room_id(room_id)
    sid = (sticky_id or "").strip()
    voter = (voter_name or "Anónimo").strip()[:80]
    now = time.time()
    conn = _con(db_path)
    try:
        row = conn.execute("SELECT votes_json FROM board_stickies WHERE room_id=? AND sticky_id=?", (rid, sid)).fetchone()
        if not row:
            return {"ok": False, "error": "sticky_not_found"}
        votes = _json_loads_safe(row["votes_json"], [])
        if not isinstance(votes, list):
            votes = []
        if voter in votes:
            votes = [v for v in votes if v != voter]
        else:
            votes.append(voter)
        seq = _next_seq(conn, rid)
        conn.execute(
            "UPDATE board_stickies SET votes_json=?, seq=?, updated_at=? WHERE room_id=? AND sticky_id=?",
            (json.dumps(votes, ensure_ascii=False), seq, now, rid, sid),
        )
        conn.commit()
        return {"ok": True, "sticky_id": sid, "votes": votes, "seq": seq}
    finally:
        conn.close()


def archive_sticky(room_id: str, sticky_id: str, db_path: str | None = None) -> dict[str, Any]:
    rid = _safe_room_id(room_id)
    sid = (sticky_id or "").strip()
    now = time.time()
    conn = _con(db_path)
    try:
        seq = _next_seq(conn, rid)
        cur = conn.execute(
            "UPDATE board_stickies SET archived=1, seq=?, updated_at=? WHERE room_id=? AND sticky_id=?",
            (seq, now, rid, sid),
        )
        conn.commit()
        return {"ok": cur.rowcount > 0, "sticky_id": sid, "seq": seq}
    finally:
        conn.close()


def _arm_followup_safe(
    who: str,
    what: str,
    company: str,
    channel: str,
    contact: str,
    yn_item_id: str,
    due_hours: float = 2.0,
    db_path: str | None = None,
) -> str:
    """Create a tracked follow-up row with AUTO-CHASE=ON so staff replies close the loop automatically."""
    target_db = _db_path(db_path)
    fid = f"F-{uuid.uuid4().hex[:8].upper()}"
    now = time.time()
    deadline = time.strftime("%Y-%m-%d %H:%M", time.localtime(now + max(0.5, float(due_hours or 2.0)) * 3600))
    notes = f"[AUTO-CHASE=ON · Canal={(channel or 'war_room').upper()} · Contacto={contact or who} · yn_item_id={yn_item_id}]"
    conn = sqlite3.connect(target_db, timeout=20.0)
    try:
        conn.execute("PRAGMA busy_timeout=20000")
        conn.execute(
            """CREATE TABLE IF NOT EXISTS followups (
                id TEXT PRIMARY KEY, who TEXT NOT NULL, what TEXT NOT NULL,
                deadline TEXT, company TEXT DEFAULT 'all', status TEXT DEFAULT 'pending',
                notes TEXT, created_at REAL
            )"""
        )
        conn.execute(
            "INSERT INTO followups (id, who, what, deadline, company, status, notes, created_at) VALUES (?,?,?,?,?,?,?,?)",
            (fid, (who or "Equipo")[:120], (what or "")[:400], deadline, (company or "all")[:40], "pending", notes[:900], now),
        )
        conn.commit()
        return fid
    except Exception:
        return ""
    finally:
        conn.close()


def promote_sticky_to_task(
    room_id: str,
    sticky_id: str,
    assigned_to: str = "",
    contact: str = "",
    channel: str = "war_room",
    is_urgent: bool = False,
    due_hours: float = 2.0,
    actor: str = "CEO",
    db_path: str | None = None,
) -> dict[str, Any]:
    """Promote a brainstorm sticky from the Miro board into an actionable Yellow Note task + armed follow-up."""
    rid = _safe_room_id(room_id)
    sid = (sticky_id or "").strip()
    target_db = _db_path(db_path)
    room = _get_room_row(rid, db_path=target_db)
    if not room:
        return {"ok": False, "error": "room_not_found"}

    conn = _con(target_db)
    try:
        s_row = conn.execute("SELECT * FROM board_stickies WHERE room_id=? AND sticky_id=?", (rid, sid)).fetchone()
        if not s_row:
            return {"ok": False, "error": "sticky_not_found"}
        sticky_txt = str(s_row["text"] or "").strip()
        already = str(s_row["promoted_item_id"] or "").strip()
        if already:
            return {"ok": True, "already_promoted": True, "item_id": already, "sticky_id": sid}
    finally:
        conn.close()

    try:
        import yellow_note_checklist as ync
    except ImportError:
        from server import yellow_note_checklist as ync

    tid = room["linked_task_id"]
    ch_tag = "urgent" if is_urgent else ("whatsapp" if channel == "whatsapp" else ("call" if channel == "call" else ("text" if channel in ("sms", "telegram") else "todo")))
    yn_res = ync.add_checklist_item(
        task_id=tid,
        text=sticky_txt,
        channel_tag=ch_tag,
        contact=(assigned_to or contact or "")[:100],
        pin_on_screen=True,
        db_path=target_db,
    )
    item_id = str(yn_res.get("added_item_id") or "")
    if not item_id:
        return {"ok": False, "error": "failed_to_create_checklist_item"}

    try:
        ync.update_item_assignment_meta(
            item_id=item_id,
            assigned_to=(assigned_to or "")[:100],
            contact=(contact or assigned_to or "")[:100],
            is_urgent=bool(is_urgent),
            db_path=target_db,
        )
    except Exception:
        pass

    followup_id = _arm_followup_safe(
        who=assigned_to or "Equipo",
        what=sticky_txt,
        company=room["company"],
        channel=channel,
        contact=contact or assigned_to,
        yn_item_id=item_id,
        due_hours=due_hours,
        db_path=target_db,
    )

    now = time.time()
    conn = _con(target_db)
    try:
        seq = _next_seq(conn, rid)
        conn.execute(
            "UPDATE board_stickies SET promoted_item_id=?, kind='action', color=?, seq=?, updated_at=? WHERE room_id=? AND sticky_id=?",
            (item_id, STICKY_COLORS["action"], seq, now, rid, sid),
        )
        conn.commit()
    finally:
        conn.close()

    _audit_safe(
        "change",
        "sticky_promoted_to_task",
        f"Idea promovida a Nota Amarilla: {sticky_txt[:120]}",
        f"room={rid} · sticky={sid} · item={item_id} · followup={followup_id} · asignado={assigned_to or 'Equipo'}",
        "yellow_note_item",
        item_id,
        actor=actor,
        db_path=target_db,
    )
    return {
        "ok": True,
        "room_id": rid,
        "sticky_id": sid,
        "item_id": item_id,
        "task_id": tid,
        "followup_id": followup_id,
        "muse_pulse": build_muse_pulse(rid, db_path=target_db),
    }


# ─────────────────────────────────────────────────────────────────────────────
# 4. PROACTIVE "MUSE" COMPLETION EVALUATOR & RADAR
# ─────────────────────────────────────────────────────────────────────────────
_NEGATION_RE = re.compile(
    r"\b(no\s+est[aá]|todav[ií]a\s+no|a[uú]n\s+no|pendiente|falta|no\s+he|no\s+se\s+ha|not\s+done|not\s+ready|still\s+pending|haven'?t|not\s+yet)\b",
    re.I,
)
_COMPLETE_RE = re.compile(
    r"\b(listo|lista|hecho|terminado|terminada|completado|completada|enviado|enviada|confirmado|confirmada|pagado|pagada|resuelto|resuelta|entregado|entregada|aprobado|aprobada|ya\s+qued[oó]|ya\s+lo\s+envi[eé]|ya\s+las\s+sub[ií]|todo\s+listo|done|completed|finished|sent|confirmed|fixed|resolved|approved|delivered|paid)\b",
    re.I,
)
_BLOCKED_RE = re.compile(
    r"\b(bloqueado|bloqueada|problema|error|esperando|no\s+puedo|necesito|duda|pregunta|traba|stuck|blocked|waiting|cannot|can'?t|need\s+help|issue)\b|\?",
    re.I,
)


def classify_reply_completion(text: str) -> dict[str, Any]:
    """Deterministic bilingual classifier for staff task replies."""
    raw = (text or "").strip()
    if not raw:
        return {"signal": "update", "confidence": 0.0}
    has_neg = bool(_NEGATION_RE.search(raw))
    has_done = bool(_COMPLETE_RE.search(raw))
    has_blk = bool(_BLOCKED_RE.search(raw))
    if has_blk and not (has_done and not has_neg):
        return {"signal": "blocked", "confidence": 0.85}
    if has_done and not has_neg:
        return {"signal": "completed", "confidence": 0.92}
    if has_neg:
        return {"signal": "blocked", "confidence": 0.7}
    return {"signal": "update", "confidence": 0.5}


def evaluate_and_record_staff_answer(
    room_id: str,
    item_id: str,
    sender_name: str,
    answer_text: str,
    channel: str = "war_room",
    db_path: str | None = None,
) -> dict[str, Any]:
    """Record a staff reply, stop auto-chase, evaluate completion, auto-close if enabled, and return next priority."""
    rid = _safe_room_id(room_id)
    iid = (item_id or "").strip()
    txt = (answer_text or "").strip()[:1200]
    sender = (sender_name or "Equipo").strip()[:80]
    target_db = _db_path(db_path)

    room = _get_room_row(rid, db_path=target_db)
    if not room:
        return {"ok": False, "error": "room_not_found"}

    try:
        import yellow_note_checklist as ync
    except ImportError:
        from server import yellow_note_checklist as ync

    tid = room["linked_task_id"]
    yn_log = ync.log_task_reply(
        task_id=tid,
        item_id=iid,
        direction="reply",
        channel=channel,
        sender=sender,
        message=txt,
        db_path=target_db,
    )

    # Close any open follow-up tracking this item or sender
    fu_match = {"matched": False}
    try:
        try:
            import spark_followup_engine as sfe
        except ImportError:
            from server import spark_followup_engine as sfe
        fu_match = sfe.record_staff_reply(
            sender=sender,
            contact_id=iid,
            message_text=f"{txt} {iid}".strip(),
            channel=channel,
            company=room["company"],
            db_path=target_db,
        )
    except Exception:
        pass

    cls = classify_reply_completion(txt)
    signal = cls["signal"]
    auto_closed = False
    close_res: dict[str, Any] = {}

    if iid:
        if signal == "completed" and int(room.get("auto_checkmark") or 0) == 1:
            close_res = ync.approve_and_close_item(
                item_id=iid,
                actor=f"Muse Auto-Close ({sender})",
                note=txt,
                db_path=target_db,
            )
            auto_closed = bool(close_res.get("ok"))
        elif signal == "completed":
            conn = sqlite3.connect(target_db, timeout=20.0)
            try:
                conn.execute("PRAGMA busy_timeout=20000")
                conn.execute(
                    "UPDATE task_checklists SET resolution_status='ready_to_close', resolution_text=?, updated_at=? WHERE item_id=?",
                    (txt[:1000], time.time(), iid),
                )
                conn.commit()
            finally:
                conn.close()
        elif signal == "blocked":
            conn = sqlite3.connect(target_db, timeout=20.0)
            try:
                conn.execute("PRAGMA busy_timeout=20000")
                conn.execute(
                    "UPDATE task_checklists SET resolution_status='blocked', resolution_text=?, updated_at=? WHERE item_id=?",
                    (txt[:1000], time.time(), iid),
                )
                conn.commit()
            finally:
                conn.close()

    pulse = build_muse_pulse(rid, db_path=target_db)
    return {
        "ok": True,
        "room_id": rid,
        "item_id": iid,
        "sender": sender,
        "classification": cls,
        "auto_closed": auto_closed,
        "memorized": bool(close_res.get("memorized")),
        "followup_closed": bool(fu_match.get("matched")),
        "yellow_note_logged": bool(yn_log.get("ok")),
        "muse_pulse": pulse,
    }


def post_chat_message(
    room_id: str,
    sender_name: str,
    sender_role: str,
    text: str,
    reply_to_sticky_id: str = "",
    reply_to_item_id: str = "",
    db_path: str | None = None,
) -> dict[str, Any]:
    rid = _safe_room_id(room_id)
    clean_txt = (text or "").strip()[:2000]
    if not rid or not clean_txt:
        return {"ok": False, "error": "room_id_and_text_required"}
    target_db = _db_path(db_path)
    room = _get_room_row(rid, db_path=target_db)
    if not room:
        return {"ok": False, "error": "room_not_found"}

    msg_id = f"MSG-{uuid.uuid4().hex[:8].upper()}"
    now = time.time()
    conn = _con(target_db)
    try:
        seq = _next_seq(conn, rid)
        conn.execute(
            """INSERT INTO room_messages (msg_id, room_id, tenant_id, seq, sender_name, sender_role, text, reply_to_sticky_id, reply_to_item_id, created_at)
               VALUES (?, ?, 'default', ?, ?, ?, ?, ?, ?, ?)""",
            (msg_id, rid, seq, (sender_name or "CEO")[:80], (sender_role or "ceo")[:20], clean_txt, (reply_to_sticky_id or "")[:64], (reply_to_item_id or "")[:64], now),
        )
        conn.execute("UPDATE war_rooms SET updated_at=? WHERE room_id=?", (now, rid))
        conn.commit()
    finally:
        conn.close()

    muse_eval = None
    target_item_id = (reply_to_item_id or "").strip()
    if not target_item_id and sender_role != "ceo":
        # Auto-match if staff has exactly one open task assigned to them in this room
        try:
            import yellow_note_checklist as ync
            bundle = ync.get_task_note_bundle(room["linked_task_id"], db_path=target_db)
            s_low = (sender_name or "").strip().lower()
            matches = [
                it for it in (bundle.get("items") or [])
                if not it.get("checked") and s_low and (s_low in str(it.get("assigned_to") or "").lower() or s_low in str(it.get("contact") or "").lower())
            ]
            if len(matches) == 1:
                target_item_id = str(matches[0].get("item_id") or "")
        except Exception:
            pass

    if target_item_id:
        muse_eval = evaluate_and_record_staff_answer(
            room_id=rid,
            item_id=target_item_id,
            sender_name=sender_name,
            answer_text=clean_txt,
            channel="war_room",
            db_path=target_db,
        )

    return {
        "ok": True,
        "message": {
            "msg_id": msg_id,
            "room_id": rid,
            "seq": seq,
            "sender_name": sender_name,
            "sender_role": sender_role,
            "text": clean_txt,
            "reply_to_sticky_id": reply_to_sticky_id,
            "reply_to_item_id": target_item_id,
            "created_at": now,
        },
        "seq": seq,
        "muse_eval": muse_eval,
    }


def build_muse_pulse(room_id: str, db_path: str | None = None) -> dict[str, Any]:
    """Compute proactive Chief-of-Staff radar for a War Room."""
    rid = _safe_room_id(room_id)
    target_db = _db_path(db_path)
    room = _get_room_row(rid, db_path=target_db)
    if not room:
        return {"ok": False, "error": "room_not_found"}

    tid = room["linked_task_id"]
    items: list[dict[str, Any]] = []
    closed_today = 0
    memorized_cnt = 0
    now = time.time()
    today_start = time.mktime(time.strptime(time.strftime("%Y-%m-%d"), "%Y-%m-%d"))

    conn = sqlite3.connect(target_db, timeout=20.0)
    conn.row_factory = sqlite3.Row
    try:
        if conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='task_checklists'").fetchone():
            rows = conn.execute(
                "SELECT * FROM task_checklists WHERE task_id=? ORDER BY COALESCE(is_urgent, 0) DESC, created_at ASC",
                (tid,),
            ).fetchall()
            for r in rows:
                d = dict(r)
                if int(d.get("archived") or 0) == 1:
                    if float(d.get("approved_at") or d.get("resolved_at") or 0) >= today_start:
                        closed_today += 1
                    continue
                items.append(d)
        if conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='executive_memory'").fetchone():
            memorized_cnt = int(
                conn.execute(
                    "SELECT COUNT(*) FROM executive_memory WHERE status='active' AND category IN ('completed_task','meeting_decision')"
                ).fetchone()[0]
                or 0
            )
    finally:
        conn.close()

    open_tasks = [x for x in items if not int(x.get("checked") or 0)]
    urgent_tasks = [x for x in open_tasks if int(x.get("is_urgent") or 0) == 1 or x.get("channel_tag") == "urgent"]
    ready_items = [x for x in open_tasks if str(x.get("resolution_status") or "") == "ready_to_close"]
    blocked_items = [x for x in open_tasks if str(x.get("resolution_status") or "") == "blocked"]
    awaiting_reply = [x for x in open_tasks if str(x.get("dispatch_status") or "") == "sent" and str(x.get("resolution_status") or "") not in ("ready_to_close", "blocked")]
    stale_followups = [
        x for x in awaiting_reply
        if x.get("sent_at") and (now - float(x["sent_at"])) >= 2 * 3600
    ]

    # Pick next priority (ready_to_close first for instant ✓, then blocked, then urgent, then oldest open)
    next_priority = (
        ready_items[0]
        if ready_items
        else (blocked_items[0] if blocked_items else (urgent_tasks[0] if urgent_tasks else (open_tasks[0] if open_tasks else None)))
    )

    if ready_items:
        ri = ready_items[0]
        who = ri.get("assigned_to") or ri.get("contact") or "Equipo"
        next_es = f"✅ {len(ready_items)} lista(s) para marcar ✓ ({who} respondió en «{str(ri.get('text') or '')[:55]}»)."
        next_en = f"✅ {len(ready_items)} task(s) ready to checkmark ✓ ({who} replied on '{str(ri.get('text') or '')[:55]}')."
    elif blocked_items:
        bi = blocked_items[0]
        next_es = f"🚧 Atención: «{str(bi.get('text') or '')[:60]}» reportó bloqueo/pregunta."
        next_en = f"🚧 Attention: '{str(bi.get('text') or '')[:60]}' reported a blocker/question."
    elif stale_followups:
        sf = stale_followups[0]
        next_es = f"⏰ Seguimiento pendiente (>2h): {sf.get('assigned_to') or 'Equipo'} aún no responde «{str(sf.get('text') or '')[:55]}»."
        next_en = f"⏰ Follow-up overdue (>2h): {sf.get('assigned_to') or 'Team'} hasn't replied on '{str(sf.get('text') or '')[:55]}'."
    elif open_tasks:
        op = open_tasks[0]
        next_es = f"🎯 Siguiente prioridad: «{str(op.get('text') or '')[:65]}»."
        next_en = f"🎯 Next priority: '{str(op.get('text') or '')[:65]}'."
    else:
        next_es = "🟢 Todo al día. Cero pendientes abiertos en esta sala."
        next_en = "🟢 All clear. Zero open tasks in this room."

    def _slim(row: dict[str, Any] | None) -> dict[str, Any] | None:
        if not row:
            return None
        return {
            "item_id": row.get("item_id"),
            "text": row.get("text"),
            "assigned_to": row.get("assigned_to") or row.get("contact") or "",
            "resolution_status": row.get("resolution_status") or "pending",
            "resolution_text": row.get("resolution_text") or "",
            "dispatch_status": row.get("dispatch_status") or "not_sent",
            "is_urgent": bool(row.get("is_urgent")),
        }

    return {
        "ok": True,
        "room_id": rid,
        "auto_checkmark": bool(room.get("auto_checkmark")),
        "counts": {
            "open_tasks": len(open_tasks),
            "urgent_tasks": len(urgent_tasks),
            "awaiting_reply": len(awaiting_reply),
            "stale_followups": len(stale_followups),
            "ready_to_close": len(ready_items),
            "blocked": len(blocked_items),
            "completed_today": closed_today,
            "memorized_count": memorized_cnt,
        },
        "next_action_es": next_es,
        "next_action_en": next_en,
        "next_priority_item": _slim(next_priority),
        "ready_items": [_slim(x) for x in ready_items[:6]],
        "blocked_items": [_slim(x) for x in blocked_items[:6]],
        "stale_followups": [_slim(x) for x in stale_followups[:6]],
    }


def get_room_state(
    room_id: str,
    since_seq: int = 0,
    viewer_role: str = "ceo",
    viewer_name: str = "CEO",
    db_path: str | None = None,
) -> dict[str, Any]:
    rid = _safe_room_id(room_id)
    target_db = _db_path(db_path)
    room = _get_room_row(rid, db_path=target_db)
    if not room:
        return {"ok": False, "error": "room_not_found"}

    conn = _con(target_db)
    try:
        seq_cur = _next_seq(conn, rid) - 1
        stickies_rows = conn.execute(
            "SELECT * FROM board_stickies WHERE room_id=? AND archived=0 AND seq>? ORDER BY updated_at ASC",
            (rid, int(since_seq or 0)),
        ).fetchall()
        stickies = []
        for r in stickies_rows:
            d = dict(r)
            d["votes"] = _json_loads_safe(d.get("votes_json"), [])
            stickies.append(d)

        msgs_rows = conn.execute(
            "SELECT * FROM room_messages WHERE room_id=? AND seq>? ORDER BY created_at ASC LIMIT 120",
            (rid, int(since_seq or 0)),
        ).fetchall()
        messages = [dict(r) for r in msgs_rows]

        invites = []
        if viewer_role == "ceo":
            inv_rows = conn.execute(
                "SELECT invite_id, room_id, staff_name, staff_email, staff_phone, role, expires_at, revoked, last_seen_at, created_at FROM room_invites WHERE room_id=? ORDER BY created_at DESC LIMIT 40",
                (rid,),
            ).fetchall()
            invites = [dict(r) for r in inv_rows]

        sess_rows = conn.execute(
            "SELECT session_id, room_id, mode, provider, consent_log_json, recording_path, duration_sec, transcript_text, summary_text, extracted_tasks_json, email_draft_json, status, started_at, ended_at FROM room_sessions WHERE room_id=? ORDER BY started_at DESC LIMIT 8",
            (rid,),
        ).fetchall()
        sessions = []
        for r in sess_rows:
            sd = dict(r)
            sd["consent_log"] = _json_loads_safe(sd.get("consent_log_json"), [])
            sd["extracted_tasks"] = _json_loads_safe(sd.get("extracted_tasks_json"), [])
            sd["email_draft"] = _json_loads_safe(sd.get("email_draft_json"), {})
            if viewer_role != "ceo":
                sd["recording_url"] = ""
            elif sd.get("recording_path"):
                sd["recording_url"] = f"/api/rooms/{rid}/recordings/{os.path.basename(sd['recording_path'])}"
            else:
                sd["recording_url"] = ""
            sessions.append(sd)
    finally:
        conn.close()

    # Yellow Note checklist bundle (strictly filtered for invited staff!)
    yn_bundle: dict[str, Any] = {"items": [], "task": {}}
    try:
        import yellow_note_checklist as ync
        yn_bundle = ync.get_task_note_bundle(room["linked_task_id"], db_path=target_db)
        if viewer_role != "ceo":
            vn_low = (viewer_name or "").strip().lower()
            yn_bundle["items"] = [
                it for it in (yn_bundle.get("items") or [])
                if vn_low and (vn_low in str(it.get("assigned_to") or "").lower() or vn_low in str(it.get("contact") or "").lower())
            ]
    except Exception:
        pass

    return {
        "ok": True,
        "room": {
            "room_id": room["room_id"],
            "title": room["title"],
            "company": room["company"],
            "linked_task_id": room["linked_task_id"],
            "auto_checkmark": bool(room.get("auto_checkmark")),
            "status": room["status"],
        },
        "viewer": {"role": viewer_role, "name": viewer_name},
        "seq": max(0, seq_cur),
        "is_delta": int(since_seq or 0) > 0,
        "stickies": stickies,
        "messages": messages,
        "invites": invites,
        "sessions": sessions,
        "checklist": yn_bundle,
        "muse_pulse": build_muse_pulse(rid, db_path=target_db),
        "disclosure_es": DISCLOSURE_ES,
        "disclosure_en": DISCLOSURE_EN,
    }


# ─────────────────────────────────────────────────────────────────────────────
# 5. CALL CONFIG (LIVEKIT JWT ADAPTER + WEBRTC P2P), CONSENT & RECORDING
# ─────────────────────────────────────────────────────────────────────────────
def _b64url(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode("ascii")


def _mint_livekit_jwt(room_id: str, identity: str, display_name: str, api_key: str, api_secret: str, ttl_sec: int = 7200) -> str:
    now = int(time.time())
    header = {"alg": "HS256", "typ": "JWT"}
    payload = {
        "iss": api_key,
        "sub": identity[:64],
        "name": display_name[:80],
        "nbf": now - 10,
        "exp": now + ttl_sec,
        "video": {
            "roomJoin": True,
            "room": room_id,
            "canPublish": True,
            "canSubscribe": True,
            "canPublishData": True,
        },
    }
    h_b64 = _b64url(json.dumps(header, separators=(",", ":")).encode("utf-8"))
    p_b64 = _b64url(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
    sig = hmac.new(api_secret.encode("utf-8"), f"{h_b64}.{p_b64}".encode("ascii"), hashlib.sha256).digest()
    return f"{h_b64}.{p_b64}.{_b64url(sig)}"


def get_call_config(room_id: str, participant_name: str = "CEO", role: str = "staff") -> dict[str, Any]:
    rid = _safe_room_id(room_id)
    lk_url = os.environ.get("LIVEKIT_URL", "").strip()
    lk_key = os.environ.get("LIVEKIT_API_KEY", "").strip()
    lk_sec = os.environ.get("LIVEKIT_API_SECRET", "").strip()
    if lk_url and lk_key and lk_sec:
        identity = f"{role}-{re.sub(r'[^a-zA-Z0-9_-]', '', participant_name or 'user')[:24]}-{secrets.token_hex(2)}"
        return {
            "ok": True,
            "provider": "livekit",
            "livekit_url": lk_url,
            "token": _mint_livekit_jwt(rid, identity, participant_name, lk_key, lk_sec),
            "identity": identity,
            "disclosure_es": DISCLOSURE_ES,
            "disclosure_en": DISCLOSURE_EN,
        }
    return {
        "ok": True,
        "provider": "webrtc_p2p",
        "ice_servers": [{"urls": ["stun:stun.l.google.com:19302", "stun:stun1.l.google.com:19302"]}],
        "signal_post_url": f"/api/rooms/{rid}/signal",
        "signal_poll_url": f"/api/rooms/{rid}/signals",
        "disclosure_es": DISCLOSURE_ES,
        "disclosure_en": DISCLOSURE_EN,
    }


def start_call_session(
    room_id: str,
    mode: str = "video",
    started_by: str = "CEO",
    consent_accepted: bool = False,
    db_path: str | None = None,
) -> dict[str, Any]:
    """Start a recorded voice/video room session — strictly requires consent acceptance."""
    rid = _safe_room_id(room_id)
    if not consent_accepted:
        return {"ok": False, "error": "consent_required", "disclosure_es": DISCLOSURE_ES, "disclosure_en": DISCLOSURE_EN}
    target_db = _db_path(db_path)
    if not _get_room_row(rid, db_path=target_db):
        return {"ok": False, "error": "room_not_found"}

    safe_mode = "audio" if str(mode or "").lower() == "audio" else "video"
    provider = "livekit" if (os.environ.get("LIVEKIT_URL") and os.environ.get("LIVEKIT_API_KEY") and os.environ.get("LIVEKIT_API_SECRET")) else "webrtc_p2p"
    sid = f"SES-{uuid.uuid4().hex[:8].upper()}"
    now = time.time()
    consent_log = [{"actor": started_by[:80], "role": "ceo", "accepted": True, "disclosure": DISCLOSURE_ES, "ts": now}]

    conn = _con(target_db)
    try:
        conn.execute(
            """INSERT INTO room_sessions (session_id, room_id, tenant_id, mode, provider, consent_log_json, recording_path, duration_sec, transcript_text, summary_text, extracted_tasks_json, email_draft_json, status, started_at)
               VALUES (?, ?, 'default', ?, ?, ?, '', 0, '', '', '[]', '{}', 'live', ?)""",
            (sid, rid, safe_mode, provider, json.dumps(consent_log, ensure_ascii=False), now),
        )
        conn.commit()
    finally:
        conn.close()

    _audit_safe("call", "war_room_call_consent_started", f"Llamada {safe_mode.upper()} iniciada con consentimiento", f"room={rid} · session={sid} · provider={provider}", "war_room_session", sid, actor=started_by, channel="war_room", db_path=target_db)
    return {"ok": True, "session_id": sid, "room_id": rid, "mode": safe_mode, "provider": provider, "consent_log": consent_log}


def record_participant_consent(room_id: str, session_id: str, participant_name: str, role: str = "staff", db_path: str | None = None) -> dict[str, Any]:
    rid = _safe_room_id(room_id)
    sid = (session_id or "").strip()
    target_db = _db_path(db_path)
    conn = _con(target_db)
    try:
        row = conn.execute("SELECT consent_log_json FROM room_sessions WHERE room_id=? AND session_id=?", (rid, sid)).fetchone()
        if not row:
            return {"ok": False, "error": "session_not_found"}
        clog = _json_loads_safe(row["consent_log_json"], [])
        clog.append({"actor": (participant_name or "Staff")[:80], "role": role[:20], "accepted": True, "disclosure": DISCLOSURE_ES, "ts": time.time()})
        conn.execute("UPDATE room_sessions SET consent_log_json=? WHERE room_id=? AND session_id=?", (json.dumps(clog, ensure_ascii=False), rid, sid))
        conn.commit()
    finally:
        conn.close()
    _audit_safe("call", "war_room_participant_consent", f"Consentimiento grabación: {participant_name}", f"room={rid} · session={sid} · role={role}", "war_room_session", sid, actor=participant_name, channel="war_room", db_path=target_db)
    return {"ok": True, "session_id": sid, "consent_log": clog}


def save_recording_upload(
    room_id: str,
    session_id: str,
    raw_bytes: bytes,
    mime_type: str = "audio/webm",
    duration_sec: int = 0,
    db_path: str | None = None,
) -> dict[str, Any]:
    rid = _safe_room_id(room_id)
    sid = _safe_room_id(session_id)
    if not rid or not sid:
        return {"ok": False, "error": "invalid_room_or_session"}
    if not raw_bytes or len(raw_bytes) < 16:
        return {"ok": False, "error": "empty_recording"}
    if len(raw_bytes) > MAX_RECORDING_BYTES:
        return {"ok": False, "error": "recording_too_large"}

    ext_map = {"audio/webm": "webm", "video/webm": "webm", "audio/mp4": "m4a", "video/mp4": "mp4", "audio/mpeg": "mp3", "audio/ogg": "ogg", "audio/wav": "wav"}
    ext = ext_map.get((mime_type or "").split(";", 1)[0].strip().lower(), "webm")
    room_dir = os.path.realpath(os.path.join(str(RECORDINGS_ROOT), rid))
    root_real = os.path.realpath(str(RECORDINGS_ROOT))
    if not room_dir.startswith(root_real):
        return {"ok": False, "error": "invalid_path"}
    os.makedirs(room_dir, exist_ok=True)
    fname = f"{sid}.{ext}"
    fpath = os.path.join(room_dir, fname)
    with open(fpath, "wb") as f:
        f.write(raw_bytes)

    now = time.time()
    target_db = _db_path(db_path)
    conn = _con(target_db)
    try:
        conn.execute(
            "UPDATE room_sessions SET recording_path=?, duration_sec=?, ended_at=?, status='processing' WHERE room_id=? AND session_id=?",
            (fpath, max(0, int(duration_sec or 0)), now, rid, sid),
        )
        conn.commit()
    finally:
        conn.close()
    _audit_safe("call", "war_room_recording_saved", f"Grabación guardada: {fname}", f"bytes={len(raw_bytes)} · dur={duration_sec}s", "war_room_session", sid, db_path=target_db)
    return {"ok": True, "session_id": sid, "recording_file": fname, "bytes": len(raw_bytes), "recording_url": f"/api/rooms/{rid}/recordings/{fname}"}


# ─────────────────────────────────────────────────────────────────────────────
# 6. FFMPEG + GEMINI TRANSCRIPTION + AI TASK EXTRACTION + MODE C DISPATCH
# ─────────────────────────────────────────────────────────────────────────────
def _extract_tasks_deterministic(transcript: str, room_title: str) -> dict[str, Any]:
    """Deterministic fallback extractor when Gemini is unavailable."""
    lines = [re.sub(r"\s+", " ", ln).strip() for ln in re.split(r"[\n\.]+", transcript or "") if len(ln.strip()) >= 8]
    tasks = []
    decisions = []
    for ln in lines[:12]:
        low = ln.lower()
        if any(k in low for k in ("decidimos", "acordamos", "aprobamos", "decided", "agreed", "approved")):
            decisions.append(ln[:200])
        m_assign = re.search(r"\b([A-ZÁÉÍÓÚÑ][a-záéíóúñ]{2,18})\s+(?:va a|debe|se encarga de|enviar[aá]|revisar[aá]|confirmar[aá]|llamar[aá]|preparar[aá]|will|to)\s+(.+)", ln)
        if m_assign:
            tasks.append({
                "title": m_assign.group(2).strip()[:160],
                "assigned_to": m_assign.group(1).strip(),
                "contact": "",
                "channel": "whatsapp" if "whatsapp" in low else ("sms" if "sms" in low or "texto" in low else ("call" if "llam" in low else "telegram")),
                "due_hours": 2,
                "is_urgent": any(u in low for u in ("urgente", "hoy", "ya", "ahora", "urgent", "asap")),
            })
        elif any(k in low for k in ("pendiente", "tarea", "enviar", "revisar", "llamar", "confirmar", "todo", "action")):
            tasks.append({
                "title": ln[:160],
                "assigned_to": "Equipo",
                "contact": "",
                "channel": "telegram",
                "due_hours": 4,
                "is_urgent": "urgente" in low or "urgent" in low,
            })
    bullets = "\n".join(f"• {ln[:160]}" for ln in lines[:5]) or "• Sin contenido transcrito."
    task_lines = "\n".join(f"- [{t['assigned_to']}] {t['title']}" for t in tasks) or "- Sin tareas detectadas."
    return {
        "summary_es": bullets,
        "decisions": decisions[:6],
        "tasks": tasks[:8],
        "email_subject_es": f"Resumen y Tareas — {room_title}",
        "email_body_es": f"Hola equipo,\n\nResumen de nuestra sesión «{room_title}»:\n{bullets}\n\nTareas asignadas:\n{task_lines}\n\nPor favor respondan en la sala o por su canal cuando cada punto esté listo.\n\n— El Jefesito",
    }


def _extract_audio_ffmpeg(media_path: str) -> bytes | None:
    if not media_path or not os.path.isfile(media_path):
        return None
    tmp_mp3 = os.path.join(tempfile.gettempdir(), f"wr_aud_{uuid.uuid4().hex[:8]}.mp3")
    try:
        subprocess.run(
            ["ffmpeg", "-y", "-i", media_path, "-vn", "-ac", "1", "-ar", "16000", "-b:a", "48k", tmp_mp3],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=60,
            check=True,
        )
        if os.path.isfile(tmp_mp3) and os.path.getsize(tmp_mp3) > 100:
            return Path(tmp_mp3).read_bytes()
    except Exception:
        pass
    finally:
        try:
            if os.path.isfile(tmp_mp3):
                os.remove(tmp_mp3)
        except OSError:
            pass
    return None


def _llm_extract_meeting_json(transcript: str, room_title: str) -> dict[str, Any] | None:
    try:
        try:
            import llm_router
        except ImportError:
            from server import llm_router
        prompt = (
            f"Analiza la siguiente transcripción de una reunión ejecutiva llamada «{room_title}».\n"
            "Devuelve SOLO un JSON válido con esta estructura exacta:\n"
            '{"summary_es":"• punto 1\\n• punto 2","decisions":["..."],"tasks":[{"title":"...","assigned_to":"Nombre","contact":"","channel":"telegram|sms|whatsapp|call|war_room","due_hours":2,"is_urgent":false}],"email_subject_es":"...","email_body_es":"..."}\n\n'
            f"TRANSCRIPCIÓN:\n{transcript[:12000]}"
        )
        res = llm_router.call_gemini_json(prompt) if hasattr(llm_router, "call_gemini_json") else None
        if isinstance(res, dict) and (res.get("summary_es") or res.get("tasks")):
            return res
    except Exception:
        pass
    return None


def process_session_recording(
    room_id: str,
    session_id: str,
    transcript_override: str = "",
    db_path: str | None = None,
) -> dict[str, Any]:
    rid = _safe_room_id(room_id)
    sid = (session_id or "").strip()
    target_db = _db_path(db_path)
    room = _get_room_row(rid, db_path=target_db)
    if not room:
        return {"ok": False, "error": "room_not_found"}

    conn = _con(target_db)
    try:
        s_row = conn.execute("SELECT * FROM room_sessions WHERE room_id=? AND session_id=?", (rid, sid)).fetchone()
        if not s_row:
            return {"ok": False, "error": "session_not_found"}
        rec_path = str(s_row["recording_path"] or "")
    finally:
        conn.close()

    transcript = (transcript_override or "").strip()
    if not transcript and rec_path and os.path.isfile(rec_path):
        audio_bytes = _extract_audio_ffmpeg(rec_path) or Path(rec_path).read_bytes()
        try:
            try:
                import meta_whatsapp
            except ImportError:
                from server import meta_whatsapp
            tr = meta_whatsapp.transcribe_audio_bytes(audio_bytes, mime_type="audio/mp3", lang="es")
            if tr.get("ok") and tr.get("transcript"):
                transcript = str(tr["transcript"]).strip()
        except Exception:
            pass

    if not transcript:
        return {"ok": False, "error": "no_transcript_available"}

    extracted = _llm_extract_meeting_json(transcript, room["title"]) or _extract_tasks_deterministic(transcript, room["title"])
    summary_es = str(extracted.get("summary_es") or "")
    tasks = extracted.get("tasks") if isinstance(extracted.get("tasks"), list) else []
    decisions = extracted.get("decisions") if isinstance(extracted.get("decisions"), list) else []
    email_draft = {
        "subject": str(extracted.get("email_subject_es") or f"Resumen y Tareas — {room['title']}"),
        "body": str(extracted.get("email_body_es") or summary_es),
        "decisions": decisions,
    }

    conn = _con(target_db)
    try:
        conn.execute(
            """UPDATE room_sessions
               SET transcript_text=?, summary_text=?, extracted_tasks_json=?, email_draft_json=?, status='ready_for_approval', ended_at=COALESCE(ended_at, ?)
               WHERE room_id=? AND session_id=?""",
            (transcript[:20000], summary_es[:4000], json.dumps(tasks, ensure_ascii=False), json.dumps(email_draft, ensure_ascii=False), time.time(), rid, sid),
        )
        conn.commit()
    finally:
        conn.close()

    _audit_safe("call", "war_room_session_transcribed", f"Sesión transcrita: {len(tasks)} tareas detectadas", f"room={rid} · session={sid}", "war_room_session", sid, db_path=target_db)
    return {
        "ok": True,
        "room_id": rid,
        "session_id": sid,
        "status": "ready_for_approval",
        "transcript": transcript,
        "summary_es": summary_es,
        "decisions": decisions,
        "tasks": tasks,
        "email_draft": email_draft,
    }


def approve_and_dispatch_session(
    room_id: str,
    session_id: str,
    approved_tasks: list[dict[str, Any]] | None = None,
    send_email: bool = True,
    send_texts: bool = True,
    recipient_emails: list[str] | None = None,
    email_subject: str = "",
    email_body: str = "",
    actor: str = "CEO",
    db_path: str | None = None,
) -> dict[str, Any]:
    """Mode C CEO approval: create Yellow Note tasks, arm follow-ups, send email/texts, and save to executive_memory."""
    rid = _safe_room_id(room_id)
    sid = (session_id or "").strip()
    target_db = _db_path(db_path)
    room = _get_room_row(rid, db_path=target_db)
    if not room:
        return {"ok": False, "error": "room_not_found"}

    conn = _con(target_db)
    try:
        s_row = conn.execute("SELECT * FROM room_sessions WHERE room_id=? AND session_id=?", (rid, sid)).fetchone()
        if not s_row:
            return {"ok": False, "error": "session_not_found"}
        tasks_to_use = approved_tasks if isinstance(approved_tasks, list) else _json_loads_safe(s_row["extracted_tasks_json"], [])
        edraft = _json_loads_safe(s_row["email_draft_json"], {})
        summary_txt = str(s_row["summary_text"] or "")
    finally:
        conn.close()

    try:
        import yellow_note_checklist as ync
    except ImportError:
        from server import yellow_note_checklist as ync

    created_items: list[dict[str, Any]] = []
    for t in (tasks_to_use or []):
        title = str(t.get("title") or "").strip()[:300]
        if not title:
            continue
        assigned = str(t.get("assigned_to") or "Equipo").strip()[:80]
        contact = str(t.get("contact") or "").strip()[:100]
        ch = str(t.get("channel") or "war_room").strip().lower()
        is_urg = bool(t.get("is_urgent"))
        due_h = float(t.get("due_hours") or 2.0)

        yn_r = ync.add_checklist_item(
            task_id=room["linked_task_id"],
            text=title,
            channel_tag="urgent" if is_urg else ("whatsapp" if ch == "whatsapp" else ("call" if ch == "call" else "todo")),
            contact=assigned,
            pin_on_screen=True,
            db_path=target_db,
        )
        iid = str(yn_r.get("added_item_id") or "")
        if iid:
            try:
                ync.update_item_assignment_meta(item_id=iid, assigned_to=assigned, contact=contact or assigned, is_urgent=is_urg, db_path=target_db)
            except Exception:
                pass
            fid = _arm_followup_safe(assigned, title, room["company"], ch, contact or assigned, iid, due_hours=due_h, db_path=target_db)
            sent_status = "queued_room"
            if send_texts and ch == "sms" and re.match(r"^\+1\d{10}$", re.sub(r"[^\d+]", "", contact)):
                try:
                    import text_messaging
                    sr = text_messaging.send_outbound_sms(contact, f"Tarea de {actor} ({fid}): {title}")
                    sent_status = "sent_sms" if sr.get("delivered") else "sms_failed"
                except Exception:
                    sent_status = "sms_error"
            created_items.append({"item_id": iid, "followup_id": fid, "title": title, "assigned_to": assigned, "channel": ch, "dispatch": sent_status})

    # Post summary inside the room chat
    if created_items:
        chat_summary = "📋 Tareas delegadas de la reunión:\n" + "\n".join(
            f"• [{x['assigned_to']}] {x['title']} ({x['followup_id']})" for x in created_items
        )
        post_chat_message(rid, "Muse IA", "ceo", chat_summary, db_path=target_db)

    # Explicit CEO-approved summary email (manual_override=True; never unpauses automated alerts)
    subj = (email_subject or edraft.get("subject") or f"Resumen — {room['title']}").strip()
    body_txt = (email_body or edraft.get("body") or summary_txt).strip()
    email_results: list[dict[str, Any]] = []
    if send_email and recipient_emails:
        try:
            import google_workspace
            for addr in recipient_emails:
                a_clean = str(addr or "").strip()
                if "@" not in a_clean:
                    continue
                res_id = google_workspace.send_gmail_smtp(a_clean, subj, body_txt, manual_override=True)
                email_results.append({"to": a_clean, "sent": bool(res_id), "id": res_id or ""})
        except Exception as exc:
            email_results.append({"error": str(exc), "sent": False})

    # Persist summary & decisions permanently into executive_memory
    memorized = False
    try:
        import unified_life_os
        mem_content = f"Reunión War Room «{room['title']}» ({len(created_items)} tareas delegadas). {summary_txt[:600]}"
        mr = unified_life_os.remember(
            content=mem_content,
            space="business",
            category="meeting_decision",
            subject=room["title"][:80],
            provenance="verified",
            db_path=target_db,
        )
        memorized = bool(mr.get("ok"))
    except Exception:
        pass

    conn = _con(target_db)
    try:
        conn.execute("UPDATE room_sessions SET status='dispatched' WHERE room_id=? AND session_id=?", (rid, sid))
        conn.commit()
    finally:
        conn.close()

    _audit_safe(
        "sent",
        "war_room_session_dispatched",
        f"Reunión despachada: {len(created_items)} tareas · {sum(1 for e in email_results if e.get('sent'))} correo(s)",
        f"room={rid} · session={sid} · memorized={memorized}",
        "war_room_session",
        sid,
        actor=actor,
        db_path=target_db,
    )
    return {
        "ok": True,
        "room_id": rid,
        "session_id": sid,
        "status": "dispatched",
        "created_tasks": created_items,
        "email_results": email_results,
        "memorized": memorized,
        "muse_pulse": build_muse_pulse(rid, db_path=target_db),
    }


# ─────────────────────────────────────────────────────────────────────────────
# 7. EPHEMERAL WEBRTC P2P SIGNALING
# ─────────────────────────────────────────────────────────────────────────────
def post_webrtc_signal(room_id: str, from_peer: str, to_peer: str, sig_type: str, payload: dict[str, Any], db_path: str | None = None) -> dict[str, Any]:
    rid = _safe_room_id(room_id)
    now = time.time()
    conn = _con(db_path)
    try:
        conn.execute("DELETE FROM room_signals WHERE created_at < ?", (now - SIGNAL_TTL_SEC,))
        cur = conn.execute(
            "INSERT INTO room_signals (room_id, from_peer, to_peer, sig_type, payload_json, created_at) VALUES (?,?,?,?,?,?)",
            (rid, (from_peer or "")[:64], (to_peer or "")[:64], (sig_type or "")[:32], json.dumps(payload or {}, ensure_ascii=False)[:16000], now),
        )
        conn.commit()
        return {"ok": True, "id": int(cur.lastrowid or 0)}
    finally:
        conn.close()


def poll_webrtc_signals(room_id: str, peer_id: str, after_id: int = 0, db_path: str | None = None) -> dict[str, Any]:
    rid = _safe_room_id(room_id)
    me = (peer_id or "")[:64]
    now = time.time()
    conn = _con(db_path)
    try:
        conn.execute("DELETE FROM room_signals WHERE created_at < ?", (now - SIGNAL_TTL_SEC,))
        rows = conn.execute(
            """SELECT id, from_peer, to_peer, sig_type, payload_json, created_at FROM room_signals
               WHERE room_id=? AND id>? AND from_peer!=? AND (to_peer='' OR to_peer=?)
               ORDER BY id ASC LIMIT 50""",
            (rid, int(after_id or 0), me, me),
        ).fetchall()
        conn.commit()
        sigs = [
            {
                "id": r["id"],
                "from_peer": r["from_peer"],
                "to_peer": r["to_peer"],
                "sig_type": r["sig_type"],
                "payload": _json_loads_safe(r["payload_json"], {}),
                "created_at": r["created_at"],
            }
            for r in rows
        ]
        last_id = sigs[-1]["id"] if sigs else int(after_id or 0)
        return {"ok": True, "signals": sigs, "last_id": last_id}
    finally:
        conn.close()
