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
    created_at REAL,
    updated_at REAL
);
CREATE INDEX IF NOT EXISTS ix_task_checklists_tid ON task_checklists(task_id, position);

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
    return conn


def _iso_now() -> str:
    return time.strftime("%Y-%m-%d %H:%M:%S", time.localtime())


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


def _format_item(row: sqlite3.Row | dict[str, Any]) -> dict[str, Any]:
    d = dict(row)
    tag = d.get("channel_tag") if d.get("channel_tag") in ALLOWED_TAGS else "todo"
    meta = ALLOWED_TAGS[tag]
    return {
        "item_id": d["item_id"],
        "task_id": d["task_id"],
        "text": d["text"],
        "channel_tag": tag,
        "tag_icon": meta["icon"],
        "tag_label_es": meta["label_es"],
        "tag_label_en": meta["label_en"],
        "contact": d.get("contact") or "",
        "checked": bool(d.get("checked")),
        "position": int(d.get("position") or 0),
        "created_at": d.get("created_at"),
        "updated_at": d.get("updated_at"),
    }


def get_task_note_bundle(task_id: str, db_path: str | None = None) -> dict[str, Any]:
    tid = (task_id or "").strip()
    if not tid:
        return {"ok": False, "error": "task_id_required"}
    conn = _con(db_path)
    t_row = conn.execute("SELECT * FROM tasks WHERE id=?", (tid,)).fetchone()
    s_row = conn.execute("SELECT * FROM yellow_sticky_notes WHERE task_id=?", (tid,)).fetchone()
    items_rows = conn.execute(
        "SELECT * FROM task_checklists WHERE task_id=? ORDER BY checked ASC, position ASC, created_at ASC",
        (tid,),
    ).fetchall()
    conn.close()

    items = [_format_item(r) for r in items_rows]
    done_cnt = sum(1 for x in items if x["checked"])
    total_cnt = len(items)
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
    tasks_rows = conn.execute("SELECT * FROM tasks ORDER BY CASE WHEN status='done' THEN 1 ELSE 0 END, rowid DESC LIMIT 80").fetchall()
    chk_rows = conn.execute("SELECT * FROM task_checklists ORDER BY checked ASC, position ASC, created_at ASC").fetchall()
    sticky_rows = conn.execute("SELECT * FROM yellow_sticky_notes").fetchall()
    conn.close()

    by_task: dict[str, list[dict[str, Any]]] = {}
    for r in chk_rows:
        it = _format_item(r)
        by_task.setdefault(it["task_id"], []).append(it)

    sticky_map: dict[str, dict[str, Any]] = {r["task_id"]: dict(r) for r in sticky_rows}
    task_map: dict[str, dict[str, Any]] = {r["id"]: dict(r) for r in tasks_rows}

    # Include any virtual sticky note IDs (e.g. PINNED-MASTER) not yet in tasks table
    all_ids: list[str] = list(task_map.keys())
    for extra_id in list(sticky_map.keys()) + list(by_task.keys()):
        if extra_id not in task_map and extra_id not in all_ids:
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
        st = sticky_map.get(tid) or {}
        done_c = sum(1 for i in items if i["checked"])
        tot_c = len(items)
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
            "counts": {"total": tot_c, "done": done_c, "pending": tot_c - done_c},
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
    return get_task_note_bundle(tid, db_path=db_path)


def delete_checklist_item(item_id: str, db_path: str | None = None) -> dict[str, Any]:
    iid = (item_id or "").strip()
    if not iid:
        return {"ok": False, "error": "item_id_required"}
    conn = _con(db_path)
    row = conn.execute("SELECT task_id FROM task_checklists WHERE item_id=?", (iid,)).fetchone()
    if not row:
        conn.close()
        return {"ok": False, "error": "item_not_found"}
    tid = row["task_id"]
    conn.execute("DELETE FROM task_checklists WHERE item_id=?", (iid,))
    conn.commit()
    conn.close()
    return get_task_note_bundle(tid, db_path=db_path)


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
