"""Persistent Yellow Paper Sticky-Note Task Checklist Engine (`server/yellow_note_checklist.py`).

Lets CEO Juan David García (or Task Manager / El Jefecito Copilot) attach an interactive
checklist to ANY task (or a master Urgent/Pending Sticky Note), pin it as a big yellow
lined paper note directly on screen, tag items by channel (`call`, `whatsapp`, `text`,
`question`, `urgent`, `web`, `todo`), and persist every check/uncheck/addition immediately
in SQLite `mc.db` on the 24/7 cloud volume.
"""

from __future__ import annotations

import os
import re
import sqlite3
import time
import uuid
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
DEFAULT_DB = str(ROOT / "data" / "mc.db")

ALLOWED_TAGS: dict[str, dict[str, str]] = {
    "urgent": {"label_es": "🚨 Urgente / Pendiente", "label_en": "🚨 Urgent / Pending", "icon": "🚨"},
    "call": {"label_es": "📞 Llamada", "label_en": "📞 Call", "icon": "📞"},
    "whatsapp": {"label_es": "💬 WhatsApp", "label_en": "💬 WhatsApp", "icon": "💬"},
    "text": {"label_es": "✈️ Texto / Telegram", "label_en": "✈️ Text / Telegram", "icon": "✈️"},
    "question": {"label_es": "❓ Pregunta", "label_en": "❓ Question", "icon": "❓"},
    "web": {"label_es": "🌐 Internet / Docs", "label_en": "🌐 Web / Docs", "icon": "🌐"},
    "todo": {"label_es": "📝 Por Hacer", "label_en": "📝 To-Do", "icon": "📝"},
}

SCHEMA = """
CREATE TABLE IF NOT EXISTS tasks (
    id TEXT PRIMARY KEY,
    title TEXT,
    company TEXT,
    owner TEXT,
    due TEXT,
    status TEXT,
    severity TEXT,
    notes TEXT,
    done REAL
);

CREATE TABLE IF NOT EXISTS task_checklists (
    item_id TEXT PRIMARY KEY,
    task_id TEXT NOT NULL,
    text TEXT NOT NULL,
    channel_tag TEXT DEFAULT 'todo',
    contact TEXT DEFAULT '',
    checked INTEGER DEFAULT 0,
    position INTEGER DEFAULT 0,
    dispatch_status TEXT DEFAULT 'not_sent',
    sent_at REAL,
    sent_channel TEXT DEFAULT '',
    last_reply_text TEXT DEFAULT '',
    last_reply_at REAL,
    is_urgent INTEGER DEFAULT 0,
    assigned_to TEXT DEFAULT '',
    resolution_text TEXT DEFAULT '',
    resolution_status TEXT DEFAULT 'pending',
    resolved_at REAL,
    archived INTEGER DEFAULT 0,
    approved_at REAL,
    approved_by TEXT DEFAULT '',
    created_at REAL,
    updated_at REAL
);
CREATE INDEX IF NOT EXISTS ix_task_checklists_tid ON task_checklists(task_id, position);

CREATE TABLE IF NOT EXISTS yellow_note_replies (
    reply_id TEXT PRIMARY KEY,
    task_id TEXT NOT NULL,
    item_id TEXT DEFAULT '',
    direction TEXT DEFAULT 'reply',
    channel TEXT DEFAULT '',
    sender TEXT DEFAULT '',
    message TEXT NOT NULL,
    created_at REAL
);
CREATE INDEX IF NOT EXISTS ix_yellow_note_replies_tid ON yellow_note_replies(task_id, created_at DESC);
CREATE INDEX IF NOT EXISTS ix_yellow_note_replies_iid ON yellow_note_replies(item_id, created_at DESC);

CREATE TABLE IF NOT EXISTS yellow_sticky_notes (
    task_id TEXT PRIMARY KEY,
    pinned_on_screen INTEGER DEFAULT 1,
    minimized INTEGER DEFAULT 0,
    expanded_big INTEGER DEFAULT 1,
    paper_note_text TEXT DEFAULT '',
    pos_x INTEGER DEFAULT -1,
    pos_y INTEGER DEFAULT -1,
    updated_at REAL
);
"""


def _db_path(db_path: str | None = None) -> str:
    return str(db_path or os.environ.get("MC_DB_PATH") or DEFAULT_DB)


def _ensure_columns(conn: sqlite3.Connection) -> None:
    cols = {r[1] for r in conn.execute("PRAGMA table_info(task_checklists)").fetchall()}
    migrations = [
        ("dispatch_status", "TEXT DEFAULT 'not_sent'"),
        ("sent_at", "REAL"),
        ("sent_channel", "TEXT DEFAULT ''"),
        ("last_reply_text", "TEXT DEFAULT ''"),
        ("last_reply_at", "REAL"),
        ("is_urgent", "INTEGER DEFAULT 0"),
        ("assigned_to", "TEXT DEFAULT ''"),
        ("resolution_text", "TEXT DEFAULT ''"),
        ("resolution_status", "TEXT DEFAULT 'pending'"),
        ("resolved_at", "REAL"),
        ("archived", "INTEGER DEFAULT 0"),
        ("approved_at", "REAL"),
        ("approved_by", "TEXT DEFAULT ''"),
    ]
    for col_name, col_def in migrations:
        if col_name not in cols:
            try:
                conn.execute(f"ALTER TABLE task_checklists ADD COLUMN {col_name} {col_def}")
            except Exception:
                pass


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
    conn.executescript(SCHEMA)
    _ensure_columns(conn)
    return conn


def _fmt_ts(ts: float | None) -> str:
    if not ts:
        return ""
    try:
        return time.strftime("%Y-%m-%d %H:%M", time.localtime(float(ts)))
    except Exception:
        return ""


def _iso_now() -> str:
    return time.strftime("%Y-%m-%d %H:%M:%S", time.localtime())


def _audit_safe(
    category: str,
    action: str,
    title: str,
    detail: str = "",
    entity_type: str = "",
    entity_id: str = "",
    actor: str = "CEO",
    channel: str = "yellow_note",
    status: str = "ok",
    undo_payload: dict[str, Any] | None = None,
    db_path: str | None = None,
) -> None:
    try:
        import audit_ledger
        audit_ledger.log_event(
            category=category,
            action=action,
            title=title,
            detail=detail,
            entity_type=entity_type,
            entity_id=entity_id,
            actor=actor,
            channel=channel,
            status=status,
            undo_payload=undo_payload,
            db_path=db_path,
        )
    except Exception:
        pass


def infer_channel_tag(text: str, explicit_tag: str = "") -> str:
    t_exp = (explicit_tag or "").strip().lower()
    if t_exp in ALLOWED_TAGS:
        return t_exp
    low = (text or "").lower()
    if re.search(r"\b(whatsapp|wa|wsp|grupo\s+wa)\b", low):
        return "whatsapp"
    if re.search(r"\b(llama|llamar|llamada|call|tel[eé]fono|ring)\b", low):
        return "call"
    if re.search(r"\b(telegram|sms|texto|text|mensaje|escr[ií]bele)\b", low):
        return "text"
    if "?" in low or "¿" in low or re.search(r"\b(pregunta|preguntar|consultar|averiguar|question|ask)\b", low):
        return "question"
    if re.search(r"\b(urgente|panic|cr[ií]tico|hoy\s+mismo|inmediato|asap|pendiente\s+urgente)\b", low):
        return "urgent"
    if re.search(r"\b(google|internet|web|documentaci[oó]n|docs|buscar|investigar|https?://)\b", low):
        return "web"
    return "todo"


def _format_reply(row: sqlite3.Row | dict[str, Any]) -> dict[str, Any]:
    d = dict(row)
    direction = (d.get("direction") or "reply").strip().lower()
    if direction not in ("sent", "reply"):
        direction = "reply"
    return {
        "reply_id": d["reply_id"],
        "task_id": d["task_id"],
        "item_id": d.get("item_id") or "",
        "direction": direction,
        "channel": d.get("channel") or "",
        "sender": d.get("sender") or "",
        "message": d.get("message") or "",
        "created_at": d.get("created_at"),
        "time_str": _fmt_ts(d.get("created_at")),
    }


def _format_item(row: sqlite3.Row | dict[str, Any], replies_by_item: dict[str, list[dict[str, Any]]] | None = None) -> dict[str, Any]:
    d = dict(row)
    tag = d.get("channel_tag") if d.get("channel_tag") in ALLOWED_TAGS else "todo"
    meta = ALLOWED_TAGS[tag]
    disp = (d.get("dispatch_status") or "not_sent").strip().lower()
    if disp not in ("not_sent", "sent", "replied"):
        disp = "not_sent"
    iid = d["item_id"]
    item_replies = (replies_by_item or {}).get(iid, [])
    if item_replies and any(r.get("direction") == "reply" for r in item_replies) and disp != "replied":
        disp = "replied"
    return {
        "item_id": iid,
        "task_id": d["task_id"],
        "text": d["text"],
        "channel_tag": tag,
        "tag_icon": meta["icon"],
        "tag_label_es": meta["label_es"],
        "tag_label_en": meta["label_en"],
        "contact": d.get("contact") or "",
        "checked": bool(d.get("checked")),
        "position": int(d.get("position") or 0),
        "dispatch_status": disp,
        "is_sent": disp in ("sent", "replied"),
        "sent_at": d.get("sent_at"),
        "sent_at_human": _fmt_ts(d.get("sent_at")),
        "sent_channel": d.get("sent_channel") or "",
        "last_reply_text": d.get("last_reply_text") or (item_replies[0]["message"] if item_replies else ""),
        "last_reply_at": d.get("last_reply_at") or (item_replies[0]["created_at"] if item_replies else None),
        "last_reply_at_human": _fmt_ts(d.get("last_reply_at") or (item_replies[0]["created_at"] if item_replies else None)),
        "is_urgent": bool(d.get("is_urgent")) or tag == "urgent",
        "assigned_to": d.get("assigned_to") or "",
        "resolution_text": d.get("resolution_text") or "",
        "resolution_status": (d.get("resolution_status") or ("resolved" if d.get("checked") else "pending")),
        "resolved_at": d.get("resolved_at"),
        "resolved_at_human": _fmt_ts(d.get("resolved_at")),
        "replies": item_replies,
        "created_at": d.get("created_at"),
        "updated_at": d.get("updated_at"),
    }


def _build_dispatch_summary(items: list[dict[str, Any]], replies: list[dict[str, Any]]) -> dict[str, Any]:
    sent_cnt = sum(1 for x in items if x.get("dispatch_status") in ("sent", "replied"))
    not_sent_cnt = sum(1 for x in items if x.get("dispatch_status") == "not_sent")
    replied_items_cnt = sum(1 for x in items if x.get("dispatch_status") == "replied")
    reply_msgs = [r for r in replies if r.get("direction") == "reply"]
    sent_msgs = [r for r in replies if r.get("direction") == "sent"]
    if reply_msgs or replied_items_cnt > 0:
        task_status = "replied"
    elif sent_cnt > 0 or sent_msgs:
        task_status = "sent"
    else:
        task_status = "not_sent"
    return {
        "sent_count": sent_cnt,
        "not_sent_count": not_sent_cnt,
        "replied_items_count": replied_items_cnt,
        "replies_count": len(replies),
        "inbound_replies_count": len(reply_msgs),
        "task_status": task_status,
        "is_sent": task_status in ("sent", "replied"),
    }


def get_task_note_bundle(task_id: str, db_path: str | None = None) -> dict[str, Any]:
    tid = (task_id or "").strip()
    if not tid:
        return {"ok": False, "error": "task_id_required"}
    conn = _con(db_path)
    t_row = conn.execute("SELECT * FROM tasks WHERE id=?", (tid,)).fetchone()
    s_row = conn.execute("SELECT * FROM yellow_sticky_notes WHERE task_id=?", (tid,)).fetchone()
    items_rows = conn.execute(
        "SELECT * FROM task_checklists WHERE task_id=? AND COALESCE(archived, 0)=0 ORDER BY checked ASC, position ASC, created_at ASC",
        (tid,),
    ).fetchall()
    reply_rows = conn.execute(
        "SELECT * FROM yellow_note_replies WHERE task_id=? ORDER BY created_at DESC LIMIT 80",
        (tid,),
    ).fetchall()
    conn.close()

    replies = [_format_reply(r) for r in reply_rows]
    replies_by_item: dict[str, list[dict[str, Any]]] = {}
    for rep in replies:
        if rep["item_id"]:
            replies_by_item.setdefault(rep["item_id"], []).append(rep)

    items = [_format_item(r, replies_by_item=replies_by_item) for r in items_rows]
    done_cnt = sum(1 for x in items if x["checked"])
    total_cnt = len(items)
    dispatch_summary = _build_dispatch_summary(items, replies)
    sticky = dict(s_row) if s_row else {
        "task_id": tid,
        "pinned_on_screen": 0,
        "minimized": 0,
        "expanded_big": 1,
        "paper_note_text": "",
        "pos_x": -1,
        "pos_y": -1,
    }
    task_dict = dict(t_row) if t_row else {
        "id": tid,
        "title": "Nota Amarilla Ejecutiva — Pendientes del CEO",
        "company": "all",
        "owner": "CEO",
        "due": "",
        "status": "pending",
        "severity": "high",
    }
    return {
        "ok": True,
        "task_id": tid,
        "task": task_dict,
        "sticky": {
            "pinned_on_screen": bool(sticky.get("pinned_on_screen")),
            "minimized": bool(sticky.get("minimized")),
            "expanded_big": bool(sticky.get("expanded_big", 1)),
            "paper_note_text": sticky.get("paper_note_text") or "",
            "pos_x": int(sticky.get("pos_x", -1)),
            "pos_y": int(sticky.get("pos_y", -1)),
            "updated_at": sticky.get("updated_at"),
        },
        "items": items,
        "replies": replies,
        "dispatch_summary": dispatch_summary,
        "counts": {
            "total": total_cnt,
            "done": done_cnt,
            "pending": total_cnt - done_cnt,
        },
        "saved_at": _iso_now(),
    }


def list_all_yellow_notes(db_path: str | None = None) -> dict[str, Any]:
    """Return all tasks with checklist summaries plus all pinned Yellow Sticky Notes."""
    conn = _con(db_path)
    tasks_rows = conn.execute("SELECT * FROM tasks WHERE COALESCE(status, 'pending') != 'done' ORDER BY rowid DESC LIMIT 80").fetchall()
    chk_rows = conn.execute("SELECT * FROM task_checklists WHERE COALESCE(archived, 0)=0 ORDER BY checked ASC, position ASC, created_at ASC").fetchall()
    sticky_rows = conn.execute("SELECT * FROM yellow_sticky_notes").fetchall()
    reply_rows = conn.execute("SELECT * FROM yellow_note_replies ORDER BY created_at DESC LIMIT 300").fetchall()
    closed_task_ids = {r[0] for r in conn.execute("SELECT id FROM tasks WHERE status='done'").fetchall()}
    conn.close()

    replies_by_task: dict[str, list[dict[str, Any]]] = {}
    replies_by_item: dict[str, list[dict[str, Any]]] = {}
    for rr in reply_rows:
        rep = _format_reply(rr)
        replies_by_task.setdefault(rep["task_id"], []).append(rep)
        if rep["item_id"]:
            replies_by_item.setdefault(rep["item_id"], []).append(rep)

    by_task: dict[str, list[dict[str, Any]]] = {}
    for r in chk_rows:
        it = _format_item(r, replies_by_item=replies_by_item)
        by_task.setdefault(it["task_id"], []).append(it)

    sticky_map: dict[str, dict[str, Any]] = {r["task_id"]: dict(r) for r in sticky_rows}
    task_map: dict[str, dict[str, Any]] = {r["id"]: dict(r) for r in tasks_rows}

    # Include any virtual sticky note IDs (e.g. PINNED-MASTER) not yet in tasks table
    all_ids: list[str] = list(task_map.keys())
    for extra_id in list(sticky_map.keys()) + list(by_task.keys()) + list(replies_by_task.keys()):
        if extra_id not in task_map and extra_id not in all_ids and extra_id not in closed_task_ids:
            all_ids.insert(0, extra_id)

    summaries: list[dict[str, Any]] = []
    pinned_notes: list[dict[str, Any]] = []

    for tid in all_ids:
        t_obj = task_map.get(tid) or {
            "id": tid,
            "title": "Nota Amarilla — Pendientes Rápidos del CEO",
            "company": "all",
            "owner": "CEO",
            "due": "",
            "status": "pending",
            "severity": "high",
        }
        items = by_task.get(tid, [])
        t_replies = replies_by_task.get(tid, [])
        st = sticky_map.get(tid) or {}
        done_c = sum(1 for i in items if i["checked"])
        tot_c = len(items)
        disp_sum = _build_dispatch_summary(items, t_replies)
        bundle = {
            "task_id": tid,
            "task": t_obj,
            "sticky": {
                "pinned_on_screen": bool(st.get("pinned_on_screen")),
                "minimized": bool(st.get("minimized")),
                "expanded_big": bool(st.get("expanded_big", 1)),
                "paper_note_text": st.get("paper_note_text") or "",
                "pos_x": int(st.get("pos_x", -1)),
                "pos_y": int(st.get("pos_y", -1)),
                "updated_at": st.get("updated_at"),
            },
            "items": items,
            "replies": t_replies,
            "dispatch_summary": disp_sum,
            "counts": {
                "total": tot_c,
                "done": done_c,
                "pending": tot_c - done_c,
            },
        }
        summaries.append(bundle)
        if bundle["sticky"]["pinned_on_screen"]:
            pinned_notes.append(bundle)

    return {
        "ok": True,
        "pinned_notes": pinned_notes,
        "tasks_with_notes": summaries,
        "allowed_tags": ALLOWED_TAGS,
        "saved_at": _iso_now(),
    }


def add_checklist_item(
    task_id: str,
    text: str,
    channel_tag: str = "",
    contact: str = "",
    pin_on_screen: bool = True,
    db_path: str | None = None,
) -> dict[str, Any]:
    clean_txt = (text or "").strip()[:500]
    if not clean_txt:
        return {"ok": False, "error": "empty_checklist_item"}

    tid = (task_id or "").strip() or "PINNED-MASTER"
    tag = infer_channel_tag(clean_txt, explicit_tag=channel_tag)
    now = time.time()
    iid = "CHK-" + uuid.uuid4().hex[:8]

    conn = _con(db_path)
    # Ensure parent task exists if using PINNED-MASTER
    exists = conn.execute("SELECT id FROM tasks WHERE id=?", (tid,)).fetchone()
    if not exists:
        conn.execute(
            "INSERT INTO tasks (id, title, company, owner, due, status, severity, notes, done) VALUES (?,?,?,?,?,?,?,?,?)",
            (tid, "📒 Nota Amarilla — Pendientes & Seguimientos del CEO", "all", "CEO", "", "pending", "high", "source:yellow_note", None),
        )
    max_pos_row = conn.execute("SELECT COALESCE(MAX(position), 0) FROM task_checklists WHERE task_id=?", (tid,)).fetchone()
    next_pos = int(max_pos_row[0] if max_pos_row else 0) + 1
    conn.execute(
        "INSERT INTO task_checklists (item_id, task_id, text, channel_tag, contact, checked, position, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?)",
        (iid, tid, clean_txt, tag, (contact or "").strip()[:120], 0, next_pos, now, now),
    )
    if pin_on_screen:
        conn.execute(
            """INSERT INTO yellow_sticky_notes (task_id, pinned_on_screen, minimized, expanded_big, paper_note_text, pos_x, pos_y, updated_at)
               VALUES (?, 1, 0, 1, '', -1, -1, ?)
               ON CONFLICT(task_id) DO UPDATE SET pinned_on_screen=1, minimized=0, updated_at=excluded.updated_at""",
            (tid, now),
        )
    conn.commit()
    conn.close()
    _audit_safe("change", "add_checklist_item", f"Nota Amarilla: +punto «{clean_txt[:120]}»", f"Tag={tag}, Tarea={tid}", "yellow_note_item", iid, db_path=db_path)
    bundle = get_task_note_bundle(tid, db_path=db_path)
    return {**bundle, "added_item_id": iid}


def toggle_checklist_item(
    item_id: str,
    checked: bool | None = None,
    db_path: str | None = None,
) -> dict[str, Any]:
    iid = (item_id or "").strip()
    if not iid:
        return {"ok": False, "error": "item_id_required"}
    conn = _con(db_path)
    row = conn.execute("SELECT task_id, checked FROM task_checklists WHERE item_id=?", (iid,)).fetchone()
    if not row:
        conn.close()
        return {"ok": False, "error": "item_not_found"}
    tid = row["task_id"]
    new_val = (1 if checked else 0) if checked is not None else (0 if row["checked"] else 1)
    conn.execute(
        "UPDATE task_checklists SET checked=?, updated_at=? WHERE item_id=?",
        (new_val, time.time(), iid),
    )
    conn.commit()
    conn.close()
    _audit_safe("change", "toggle_checklist_item", f"Checklist {'completado' if new_val else 'reabierto'} ({iid})", f"Tarea={tid}", "yellow_note_item", iid, db_path=db_path)
    return get_task_note_bundle(tid, db_path=db_path)


def delete_checklist_item(item_id: str, db_path: str | None = None) -> dict[str, Any]:
    iid = (item_id or "").strip()
    if not iid:
        return {"ok": False, "error": "item_id_required"}
    conn = _con(db_path)
    row = conn.execute("SELECT task_id, text FROM task_checklists WHERE item_id=?", (iid,)).fetchone()
    if not row:
        conn.close()
        return {"ok": False, "error": "item_not_found"}
    tid = row["task_id"]
    item_txt = row["text"] or iid
    conn.execute("DELETE FROM task_checklists WHERE item_id=?", (iid,))
    conn.execute("DELETE FROM yellow_note_replies WHERE item_id=?", (iid,))
    conn.commit()
    conn.close()
    _audit_safe("change", "delete_checklist_item", f"Eliminado de Nota Amarilla: {item_txt[:140]}", f"Tarea={tid}", "yellow_note_item", iid, db_path=db_path)
    return get_task_note_bundle(tid, db_path=db_path)


def set_item_dispatch_status(
    item_id: str,
    status: str | None = None,
    channel: str = "",
    note: str = "",
    sender: str = "CEO",
    db_path: str | None = None,
) -> dict[str, Any]:
    """Set or toggle the sent/not_sent/replied status light on a checklist item."""
    iid = (item_id or "").strip()
    if not iid:
        return {"ok": False, "error": "item_id_required"}
    conn = _con(db_path)
    row = conn.execute(
        "SELECT task_id, dispatch_status, channel_tag, sent_at, sent_channel FROM task_checklists WHERE item_id=?",
        (iid,),
    ).fetchone()
    if not row:
        conn.close()
        return {"ok": False, "error": "item_not_found"}
    tid = row["task_id"]
    cur_status = (row["dispatch_status"] or "not_sent").strip().lower()
    if status is None or not str(status).strip():
        next_status = "not_sent" if cur_status in ("sent", "replied") else "sent"
    else:
        st_clean = str(status).strip().lower()
        if st_clean in ("sent", "enviado", "true", "1"):
            next_status = "sent"
        elif st_clean in ("replied", "respondido", "reply"):
            next_status = "replied"
        else:
            next_status = "not_sent"

    now = time.time()
    ch_val = (channel or row["sent_channel"] or row["channel_tag"] or "").strip()[:40]
    sent_ts = now if next_status in ("sent", "replied") else None
    conn.execute(
        "UPDATE task_checklists SET dispatch_status=?, sent_at=?, sent_channel=?, updated_at=? WHERE item_id=?",
        (next_status, sent_ts, ch_val, now, iid),
    )
    clean_note = (note or "").strip()[:1200]
    if clean_note:
        rid = "RPL-" + uuid.uuid4().hex[:8]
        direction = "reply" if next_status == "replied" else "sent"
        conn.execute(
            "INSERT INTO yellow_note_replies (reply_id, task_id, item_id, direction, channel, sender, message, created_at) VALUES (?,?,?,?,?,?,?,?)",
            (rid, tid, iid, direction, ch_val, (sender or "CEO").strip()[:120], clean_note, now),
        )
        if direction == "reply":
            conn.execute(
                "UPDATE task_checklists SET last_reply_text=?, last_reply_at=? WHERE item_id=?",
                (clean_note[:500], now, iid),
            )
    conn.commit()
    conn.close()
    _audit_safe("sent" if next_status == "sent" else ("reply" if next_status == "replied" else "change"), "dispatch_light", f"Estado {next_status.upper()} ({iid})", clean_note or f"Canal={ch_val}", "yellow_note_item", iid, channel=ch_val or "yellow_note", db_path=db_path)
    bundle = get_task_note_bundle(tid, db_path=db_path)
    return {**bundle, "updated_item_id": iid, "dispatch_status": next_status}


def log_task_reply(
    task_id: str,
    message: str,
    item_id: str = "",
    sender: str = "",
    channel: str = "",
    direction: str = "reply",
    db_path: str | None = None,
) -> dict[str, Any]:
    """Log a reply (or sent dispatch) under a task (and optional checklist item) in Nota Amarilla."""
    clean_msg = (message or "").strip()[:2000]
    if not clean_msg:
        return {"ok": False, "error": "empty_reply_message"}
    tid = (task_id or "").strip() or "PINNED-MASTER"
    iid = (item_id or "").strip()
    dir_clean = (direction or "reply").strip().lower()
    if dir_clean not in ("sent", "reply"):
        dir_clean = "reply"
    ch_val = (channel or "").strip()[:40]
    snd_val = (sender or ("CEO" if dir_clean == "sent" else "Contacto / Equipo")).strip()[:120]
    now = time.time()
    rid = "RPL-" + uuid.uuid4().hex[:8]

    conn = _con(db_path)
    if iid:
        chk_row = conn.execute("SELECT task_id, channel_tag FROM task_checklists WHERE item_id=?", (iid,)).fetchone()
        if chk_row:
            tid = chk_row["task_id"]
            if not ch_val:
                ch_val = chk_row["channel_tag"] or ""
    exists = conn.execute("SELECT id FROM tasks WHERE id=?", (tid,)).fetchone()
    if not exists:
        conn.execute(
            "INSERT INTO tasks (id, title, company, owner, due, status, severity, notes, done) VALUES (?,?,?,?,?,?,?,?,?)",
            (tid, "📒 Nota Amarilla — Pendientes & Seguimientos del CEO", "all", "CEO", "", "pending", "high", "source:yellow_note", None),
        )
    conn.execute(
        "INSERT INTO yellow_note_replies (reply_id, task_id, item_id, direction, channel, sender, message, created_at) VALUES (?,?,?,?,?,?,?,?)",
        (rid, tid, iid, dir_clean, ch_val or "whatsapp", snd_val, clean_msg, now),
    )
    if iid:
        next_disp = "replied" if dir_clean == "reply" else "sent"
        if dir_clean == "reply":
            conn.execute(
                "UPDATE task_checklists SET dispatch_status=?, sent_at=COALESCE(sent_at, ?), sent_channel=CASE WHEN sent_channel='' THEN ? ELSE sent_channel END, last_reply_text=?, last_reply_at=?, updated_at=? WHERE item_id=?",
                (next_disp, now, ch_val or "whatsapp", clean_msg[:500], now, now, iid),
            )
        else:
            conn.execute(
                "UPDATE task_checklists SET dispatch_status=?, sent_at=?, sent_channel=?, updated_at=? WHERE item_id=?",
                (next_disp, now, ch_val or "whatsapp", now, iid),
            )
    conn.execute(
        """INSERT INTO yellow_sticky_notes (task_id, pinned_on_screen, minimized, expanded_big, paper_note_text, pos_x, pos_y, updated_at)
           VALUES (?, 1, 0, 1, '', -1, -1, ?)
           ON CONFLICT(task_id) DO UPDATE SET updated_at=excluded.updated_at""",
        (tid, now),
    )
    conn.commit()
    conn.close()
    _audit_safe("sent" if dir_clean == "sent" else "reply", "log_reply", f"{snd_val}: {clean_msg[:130]}", f"Tarea={tid} Item={iid or '-'} Canal={ch_val or 'whatsapp'}", "yellow_note_reply", rid, actor=snd_val, channel=ch_val or "whatsapp", db_path=db_path)
    bundle = get_task_note_bundle(tid, db_path=db_path)
    return {**bundle, "reply_id": rid}


def toggle_item_urgent(
    item_id: str,
    urgent: bool | None = None,
    db_path: str | None = None,
) -> dict[str, Any]:
    """Toggle or set the urgent flag on a Nota Amarilla checklist item."""
    iid = (item_id or "").strip()
    if not iid:
        return {"ok": False, "error": "item_id_required"}
    conn = _con(db_path)
    row = conn.execute("SELECT task_id, is_urgent, channel_tag FROM task_checklists WHERE item_id=?", (iid,)).fetchone()
    if not row:
        conn.close()
        return {"ok": False, "error": "item_not_found"}
    tid = row["task_id"]
    cur_urg = bool(row["is_urgent"]) or (row["channel_tag"] == "urgent")
    next_urg = (1 if urgent else 0) if urgent is not None else (0 if cur_urg else 1)
    next_tag = row["channel_tag"]
    if not next_urg and next_tag == "urgent":
        next_tag = "todo"
    conn.execute(
        "UPDATE task_checklists SET is_urgent=?, channel_tag=?, updated_at=? WHERE item_id=?",
        (next_urg, next_tag, time.time(), iid),
    )
    conn.commit()
    conn.close()
    _audit_safe("change", "toggle_urgent", f"Urgencia {'ACTIVADA' if next_urg else 'desactivada'} ({iid})", f"Tarea={tid}", "yellow_note_item", iid, db_path=db_path)
    bundle = get_task_note_bundle(tid, db_path=db_path)
    return {**bundle, "updated_item_id": iid, "is_urgent": bool(next_urg)}


def update_item_assignment_meta(
    item_id: str,
    assigned_to: str = "",
    contact: str = "",
    dispatch_status: str = "sent",
    channel: str = "",
    log_message: str = "",
    db_path: str | None = None,
) -> dict[str, Any]:
    """Persist assignee, contact, sent/not_sent light, and outbound assignment log on a checklist item."""
    iid = (item_id or "").strip()
    if not iid:
        return {"ok": False, "error": "item_id_required"}
    conn = _con(db_path)
    row = conn.execute("SELECT task_id FROM task_checklists WHERE item_id=?", (iid,)).fetchone()
    if not row:
        conn.close()
        return {"ok": False, "error": "item_not_found"}
    tid = row["task_id"]
    now = time.time()
    disp = dispatch_status if dispatch_status in ("not_sent", "sent", "replied") else "not_sent"
    sent_ts = now if disp in ("sent", "replied") else None
    conn.execute(
        """UPDATE task_checklists
           SET assigned_to=?, contact=CASE WHEN ?!='' THEN ? ELSE contact END,
               dispatch_status=?, sent_at=COALESCE(?, sent_at), sent_channel=?,
               resolution_status=CASE WHEN resolution_status='pending' AND ?='sent' THEN 'in_progress' ELSE resolution_status END,
               updated_at=?
           WHERE item_id=?""",
        (
            (assigned_to or "").strip()[:120],
            (contact or "").strip()[:120],
            (contact or "").strip()[:120],
            disp,
            sent_ts,
            (channel or "").strip()[:40],
            disp,
            now,
            iid,
        ),
    )
    if (log_message or "").strip():
        rid = "RPL-" + uuid.uuid4().hex[:8]
        conn.execute(
            "INSERT INTO yellow_note_replies (reply_id, task_id, item_id, direction, channel, sender, message, created_at) VALUES (?,?,?,?,?,?,?,?)",
            (rid, tid, iid, "sent", (channel or "text").strip()[:40], f"CEO → {(assigned_to or contact or 'Equipo').strip()[:80]}", log_message.strip()[:1200], now),
        )
    conn.commit()
    conn.close()
    aud_cat = "call" if (channel or "").lower() == "call" else ("sent" if disp == "sent" else "change")
    _audit_safe(aud_cat, f"assign_{channel or 'task'}", f"Asignado a {assigned_to or contact or 'Equipo'} ({disp.upper()})", log_message or f"Item={iid}", "yellow_note_item", iid, channel=channel or "yellow_note", status="ok" if disp == "sent" else "pending", db_path=db_path)
    return get_task_note_bundle(tid, db_path=db_path)


def update_item_resolution(
    item_id: str,
    resolution_text: str,
    resolution_status: str = "resolved",
    sender: str = "",
    channel: str = "",
    mark_checked: bool | None = None,
    db_path: str | None = None,
) -> dict[str, Any]:
    """Update the resolution & response directly under a Nota Amarilla item and log it."""
    iid = (item_id or "").strip()
    clean_res = (resolution_text or "").strip()[:2000]
    if not iid:
        return {"ok": False, "error": "item_id_required"}
    if not clean_res:
        return {"ok": False, "error": "empty_resolution"}
    st_clean = (resolution_status or "resolved").strip().lower()
    if st_clean not in ("pending", "in_progress", "resolved"):
        st_clean = "resolved"
    conn = _con(db_path)
    row = conn.execute("SELECT task_id, checked, sent_channel, assigned_to FROM task_checklists WHERE item_id=?", (iid,)).fetchone()
    if not row:
        conn.close()
        return {"ok": False, "error": "item_not_found"}
    tid = row["task_id"]
    now = time.time()
    next_checked = (1 if mark_checked else 0) if mark_checked is not None else (1 if st_clean == "resolved" else int(row["checked"] or 0))
    resolved_ts = now if st_clean == "resolved" else None
    ch_val = (channel or row["sent_channel"] or "update").strip()[:40]
    snd_val = (sender or row["assigned_to"] or "Resolución / Respuesta").strip()[:120]
    conn.execute(
        """UPDATE task_checklists
           SET resolution_text=?, resolution_status=?, resolved_at=COALESCE(?, resolved_at),
               checked=?, dispatch_status='replied', last_reply_text=?, last_reply_at=?, updated_at=?
           WHERE item_id=?""",
        (clean_res, st_clean, resolved_ts, next_checked, clean_res[:500], now, now, iid),
    )
    rid = "RPL-" + uuid.uuid4().hex[:8]
    prefix = "✅ RESOLUCIÓN: " if st_clean == "resolved" else "🔄 AVANCE: "
    conn.execute(
        "INSERT INTO yellow_note_replies (reply_id, task_id, item_id, direction, channel, sender, message, created_at) VALUES (?,?,?,?,?,?,?,?)",
        (rid, tid, iid, "reply", ch_val, snd_val, prefix + clean_res, now),
    )
    conn.commit()
    conn.close()
    _audit_safe("change", "update_resolution", f"Resolución ({st_clean}) en {iid}: {clean_res[:130]}", f"Sender={snd_val}, Canal={ch_val}", "yellow_note_item", iid, actor=snd_val, channel=ch_val, db_path=db_path)
    bundle = get_task_note_bundle(tid, db_path=db_path)
    return {**bundle, "updated_item_id": iid, "reply_id": rid}


def _insert_audit_in_tx(
    conn: sqlite3.Connection,
    category: str,
    action: str,
    title: str,
    detail: str,
    entity_type: str,
    entity_id: str,
    actor: str,
    channel: str,
    status: str,
    undo_payload: dict[str, Any],
    now: float,
) -> str:
    """Insert audit event inside caller's SQLite transaction so closure and audit commit atomically (H11)."""
    import json as _json
    import uuid as _uuid
    eid = "AUD-" + _uuid.uuid4().hex[:10]
    t_str = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(now))
    conn.execute(
        """INSERT INTO mc_audit_events
           (event_id, ts, time_str, category, action, entity_type, entity_id, title, detail, actor, channel, status, undo_payload_json, undone)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,0)""",
        (
            eid,
            now,
            t_str,
            category,
            action[:80],
            entity_type[:60],
            entity_id[:80],
            title[:400],
            detail[:2000],
            (actor or "CEO").strip()[:80],
            channel[:40],
            status[:40],
            _json.dumps(undo_payload, ensure_ascii=False)[:2000],
        ),
    )
    return eid


def approve_and_close_item(
    item_id: str,
    actor: str = "CEO",
    note: str = "",
    db_path: str | None = None,
) -> dict[str, Any]:
    """Approve & Close a single checklist item atomically with its Master Audit Ledger entry (H11)."""
    iid = (item_id or "").strip()
    if not iid:
        return {"ok": False, "error": "item_id_required"}
    conn = _con(db_path)
    try:
        # Ensure mc_audit_events table exists BEFORE starting the atomic UPDATE+INSERT transaction
        import audit_ledger as _al
        conn.executescript(_al.SCHEMA)
        row = conn.execute("SELECT task_id, text, assigned_to, sent_channel, archived FROM task_checklists WHERE item_id=?", (iid,)).fetchone()
        if not row:
            return {"ok": False, "error": "item_not_found"}
        tid = row["task_id"]
        if int(row["archived"] or 0) == 1:
            return {"ok": True, "already_closed": True, "closed_item_id": iid, "task_id": tid}
        txt = row["text"] or iid
        now = time.time()
        cur_u = conn.execute(
            """UPDATE task_checklists
               SET checked=1, archived=1, resolution_status='resolved',
                   resolved_at=COALESCE(resolved_at, ?), approved_at=?, approved_by=?,
                   resolution_text=CASE WHEN ?!='' THEN ? ELSE resolution_text END,
                   updated_at=?
               WHERE item_id=? AND COALESCE(archived, 0)=0""",
            (now, now, (actor or "CEO").strip()[:80], (note or "").strip(), (note or "").strip()[:1500], now, iid),
        )
        if cur_u.rowcount == 0:
            return {"ok": True, "already_closed": True, "closed_item_id": iid, "task_id": tid}
        audit_eid = _insert_audit_in_tx(
            conn,
            "approved_closed",
            "approve_close_item",
            f"✅ Aprobado / Cerrado: {txt[:160]}",
            f"Tarea={tid} · Por={actor}" + (f" · Nota: {note[:200]}" if note else ""),
            "yellow_note_item",
            iid,
            actor,
            "yellow_note",
            "closed",
            {"item_id": iid, "task_id": tid},
            now,
        )
        conn.commit()
    except Exception as exc:
        try:
            conn.rollback()
        except Exception:
            pass
        return {"ok": False, "error": f"atomic_close_failed:{exc}"}
    finally:
        conn.close()
    memorized = False
    try:
        import unified_life_os
        mem_txt = f"Tarea completada y aprobada: {txt}" + (f" · Resultado: {note[:400]}" if note else "")
        mem_res = unified_life_os.remember(
            content=mem_txt,
            space="business",
            category="completed_task",
            subject=str(row["assigned_to"] or tid)[:80],
            provenance="verified",
            db_path=_db_path(db_path),
        )
        memorized = bool(mem_res.get("ok"))
    except Exception:
        memorized = False
    bundle = get_task_note_bundle(tid, db_path=db_path)
    return {**bundle, "closed_item_id": iid, "audit_event_id": audit_eid, "memorized": memorized}


def approve_and_close_task(
    task_id: str,
    actor: str = "CEO",
    note: str = "",
    db_path: str | None = None,
) -> dict[str, Any]:
    """Approve & Close an entire task atomically with its Master Audit Ledger entry (H11)."""
    tid = (task_id or "").strip()
    if not tid:
        return {"ok": False, "error": "task_id_required"}
    conn = _con(db_path)
    try:
        # Ensure mc_audit_events table exists BEFORE starting the atomic UPDATE+INSERT transaction
        import audit_ledger as _al
        conn.executescript(_al.SCHEMA)
        t_row = conn.execute("SELECT title, status FROM tasks WHERE id=?", (tid,)).fetchone()
        if not t_row:
            return {"ok": False, "error": "task_not_found"}
        if str(t_row["status"] or "").strip().lower() == "done":
            return {"ok": True, "already_closed": True, "closed_task_id": tid}
        t_title = t_row["title"] or tid
        now = time.time()
        cur_t = conn.execute("UPDATE tasks SET status='done', done=? WHERE id=? AND COALESCE(status, '')!='done'", (now, tid))
        if cur_t.rowcount == 0:
            return {"ok": True, "already_closed": True, "closed_task_id": tid}
        prev_child_rows = conn.execute(
            "SELECT item_id, archived, checked, resolution_status, approved_at, approved_by FROM task_checklists WHERE task_id=?",
            (tid,),
        ).fetchall()
        child_prev_states = [
            {
                "item_id": str(cr["item_id"]),
                "archived": int(cr["archived"] or 0),
                "checked": int(cr["checked"] or 0),
                "resolution_status": str(cr["resolution_status"] or "pending"),
                "approved_at": cr["approved_at"],
                "approved_by": str(cr["approved_by"] or ""),
            }
            for cr in prev_child_rows
        ]
        conn.execute(
            "UPDATE task_checklists SET archived=1, checked=1, approved_at=COALESCE(approved_at, ?), approved_by=?, updated_at=? WHERE task_id=?",
            (now, (actor or "CEO").strip()[:80], now, tid),
        )
        conn.execute(
            """INSERT INTO yellow_sticky_notes (task_id, pinned_on_screen, minimized, expanded_big, paper_note_text, pos_x, pos_y, updated_at)
               VALUES (?, 0, 1, 1, '', -1, -1, ?)
               ON CONFLICT(task_id) DO UPDATE SET pinned_on_screen=0, minimized=1, updated_at=excluded.updated_at""",
            (tid, now),
        )
        audit_eid = _insert_audit_in_tx(
            conn,
            "approved_closed",
            "approve_close_task",
            f"✅ Tarea Aprobada y Cerrada: {t_title[:160]}",
            f"ID={tid} · Por={actor}" + (f" · Nota: {note[:200]}" if note else ""),
            "yellow_note_task",
            tid,
            actor,
            "yellow_note",
            "closed",
            {"task_id": tid, "child_prev_states": child_prev_states},
            now,
        )
        conn.commit()
    except Exception as exc:
        try:
            conn.rollback()
        except Exception:
            pass
        return {"ok": False, "error": f"atomic_close_failed:{exc}"}
    finally:
        conn.close()
    memorized = False
    try:
        import unified_life_os
        mem_txt = f"Tarea completa aprobada y cerrada: {t_title} ({len(child_prev_states)} puntos)" + (f" · Nota: {note[:400]}" if note else "")
        mem_res = unified_life_os.remember(
            content=mem_txt,
            space="business",
            category="completed_task",
            subject=tid,
            provenance="verified",
            db_path=_db_path(db_path),
        )
        memorized = bool(mem_res.get("ok"))
    except Exception:
        memorized = False
    all_notes = list_all_yellow_notes(db_path=db_path)
    return {**all_notes, "closed_task_id": tid, "audit_event_id": audit_eid, "memorized": memorized}


def update_sticky_state(
    task_id: str,
    pinned_on_screen: bool | None = None,
    minimized: bool | None = None,
    expanded_big: bool | None = None,
    paper_note_text: str | None = None,
    pos_x: int | None = None,
    pos_y: int | None = None,
    db_path: str | None = None,
) -> dict[str, Any]:
    tid = (task_id or "").strip() or "PINNED-MASTER"
    now = time.time()
    conn = _con(db_path)
    exists = conn.execute("SELECT id FROM tasks WHERE id=?", (tid,)).fetchone()
    if not exists:
        conn.execute(
            "INSERT INTO tasks (id, title, company, owner, due, status, severity, notes, done) VALUES (?,?,?,?,?,?,?,?,?)",
            (tid, "📒 Nota Amarilla — Pendientes & Seguimientos del CEO", "all", "CEO", "", "pending", "high", "source:yellow_note", None),
        )
    cur = conn.execute("SELECT * FROM yellow_sticky_notes WHERE task_id=?", (tid,)).fetchone()
    cur_d = dict(cur) if cur else {
        "pinned_on_screen": 1,
        "minimized": 0,
        "expanded_big": 1,
        "paper_note_text": "",
        "pos_x": -1,
        "pos_y": -1,
    }
    p_val = int(bool(pinned_on_screen)) if pinned_on_screen is not None else int(cur_d.get("pinned_on_screen", 1))
    m_val = int(bool(minimized)) if minimized is not None else int(cur_d.get("minimized", 0))
    e_val = int(bool(expanded_big)) if expanded_big is not None else int(cur_d.get("expanded_big", 1))
    txt_val = str(paper_note_text)[:6000] if paper_note_text is not None else str(cur_d.get("paper_note_text") or "")
    x_val = int(pos_x) if pos_x is not None else int(cur_d.get("pos_x", -1))
    y_val = int(pos_y) if pos_y is not None else int(cur_d.get("pos_y", -1))

    conn.execute(
        """INSERT INTO yellow_sticky_notes (task_id, pinned_on_screen, minimized, expanded_big, paper_note_text, pos_x, pos_y, updated_at)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?)
           ON CONFLICT(task_id) DO UPDATE SET
             pinned_on_screen=excluded.pinned_on_screen,
             minimized=excluded.minimized,
             expanded_big=excluded.expanded_big,
             paper_note_text=excluded.paper_note_text,
             pos_x=excluded.pos_x,
             pos_y=excluded.pos_y,
             updated_at=excluded.updated_at""",
        (tid, p_val, m_val, e_val, txt_val, x_val, y_val, now),
    )
    conn.commit()
    conn.close()
    return get_task_note_bundle(tid, db_path=db_path)


def create_task_with_checklist(
    title: str,
    items: list[Any] | None = None,
    company: str = "all",
    due: str = "",
    severity: str = "high",
    paper_note_text: str = "",
    pin_on_screen: bool = True,
    db_path: str | None = None,
) -> dict[str, Any]:
    clean_title = (title or "").strip()[:300]
    if not clean_title:
        return {"ok": False, "error": "title_required"}
    tid = "T-" + uuid.uuid4().hex[:8]
    now = time.time()
    conn = _con(db_path)
    conn.execute(
        "INSERT INTO tasks (id, title, company, owner, due, status, severity, notes, done) VALUES (?,?,?,?,?,?,?,?,?)",
        (tid, clean_title, company or "all", "CEO", due or "", "pending", severity or "high", "source:yellow_note_checklist", None),
    )
    conn.execute(
        "INSERT INTO yellow_sticky_notes (task_id, pinned_on_screen, minimized, expanded_big, paper_note_text, pos_x, pos_y, updated_at) VALUES (?,?,?,?,?,?,?,?)",
        (tid, 1 if pin_on_screen else 0, 0, 1, (paper_note_text or "")[:6000], -1, -1, now),
    )
    for pos, raw_it in enumerate(items or [], 1):
        if isinstance(raw_it, dict):
            it_txt = str(raw_it.get("text") or "").strip()
            it_tag = infer_channel_tag(it_txt, explicit_tag=str(raw_it.get("channel_tag") or ""))
            it_contact = str(raw_it.get("contact") or "").strip()
        else:
            it_txt = str(raw_it or "").strip()
            it_tag = infer_channel_tag(it_txt)
            it_contact = ""
        if not it_txt:
            continue
        conn.execute(
            "INSERT INTO task_checklists (item_id, task_id, text, channel_tag, contact, checked, position, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?)",
            ("CHK-" + uuid.uuid4().hex[:8], tid, it_txt[:500], it_tag, it_contact[:120], 0, pos, now, now),
        )
    conn.commit()
    conn.close()
    _audit_safe("change", "create_task_with_checklist", f"Nueva Tarea en Nota Amarilla: {clean_title[:140]}", f"{len(items or [])} punto(s) iniciales", "yellow_note_task", tid, db_path=db_path)
    return get_task_note_bundle(tid, db_path=db_path)


def create_or_append_from_natural_text(
    command_text: str,
    company: str = "all",
    task_id: str = "",
    db_path: str | None = None,
) -> dict[str, Any]:
    """Parse natural CEO voice/chat request into a pinned Yellow Paper Checklist."""
    raw = (command_text or "").strip()
    cleaned = re.sub(
        r"^(?:por favor\s+|please\s+)?(?:pon(?:er)?|crea(?:r)?|abre|abrir|fija(?:r)?|agrega(?:r)?)(?:\s+(?:en|una|la))?\s*(?:nota\s+amarilla|sticky\s+note|checklist|lista\s+de\s+pendientes|papel\s+amarillo)(?:\s+(?:grande|en\s+pantalla|para|de|con))?\s*[:\-]?\s*",
        "",
        raw,
        flags=re.I,
    ).strip()

    parts = [
        p.strip(" .•-*")
        for p in re.split(r"(?:;|\n|,\s+(?=(?:llama|enviar|manda|pregunta|revisa|check|call|text|whatsapp|urgente))|\s+\+\s+)", cleaned, flags=re.I)
        if p.strip(" .•-*")
    ]
    if not parts and cleaned:
        parts = [cleaned]

    if task_id:
        last_bundle: dict[str, Any] = {}
        for p in parts:
            last_bundle = add_checklist_item(task_id=task_id, text=p, pin_on_screen=True, db_path=db_path)
        return last_bundle or get_task_note_bundle(task_id, db_path=db_path)

    # Check if there is already a pinned note to append to when user says "agrega al checklist..."
    if re.search(r"\b(agrega|añade|suma|add\s+to|append)\b", raw, re.I):
        all_notes = list_all_yellow_notes(db_path=db_path)
        if all_notes["pinned_notes"]:
            target_tid = all_notes["pinned_notes"][0]["task_id"]
            res: dict[str, Any] = {}
            for p in parts:
                res = add_checklist_item(task_id=target_tid, text=p, pin_on_screen=True, db_path=db_path)
            return res

    title = parts[0][:95] if len(parts) == 1 else f"📒 Checklist Ejecutivo ({len(parts)} puntos)"
    return create_task_with_checklist(
        title=title,
        items=parts,
        company=company,
        pin_on_screen=True,
        db_path=db_path,
    )
