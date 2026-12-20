"""Universal Master Audit Ledger (`server/audit_ledger.py`).

Every transaction across La Jefatura — Nota Amarilla approvals/closures, edits,
reads, sent emails/texts/WhatsApp, outbound/inbound calls, reply logs, PC control
commands, and connection changes — is recorded immutably in `mc_audit_events` in `mc.db`
so nothing is ever lost and closed/approved items can be reviewed or restored in 1 click.
"""

from __future__ import annotations

import json
import os
import sqlite3
import time
import uuid
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
DEFAULT_DB = str(ROOT / "data" / "mc.db")

CATEGORIES = (
    "approved_closed",
    "sent",
    "call",
    "change",
    "read",
    "reply",
    "computer",
    "connection",
)

SCHEMA = """
CREATE TABLE IF NOT EXISTS mc_audit_events (
    event_id TEXT PRIMARY KEY,
    ts REAL NOT NULL,
    time_str TEXT NOT NULL,
    category TEXT NOT NULL,
    action TEXT NOT NULL,
    entity_type TEXT DEFAULT '',
    entity_id TEXT DEFAULT '',
    title TEXT NOT NULL,
    detail TEXT DEFAULT '',
    actor TEXT DEFAULT 'CEO',
    channel TEXT DEFAULT 'web',
    status TEXT DEFAULT 'ok',
    undo_payload_json TEXT DEFAULT '',
    undone INTEGER DEFAULT 0
);
CREATE INDEX IF NOT EXISTS ix_mc_audit_ts ON mc_audit_events(ts DESC);
CREATE INDEX IF NOT EXISTS ix_mc_audit_cat ON mc_audit_events(category, ts DESC);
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


def log_event(
    category: str,
    action: str,
    title: str,
    detail: str = "",
    entity_type: str = "",
    entity_id: str = "",
    actor: str = "CEO",
    channel: str = "web",
    status: str = "ok",
    undo_payload: dict[str, Any] | None = None,
    db_path: str | None = None,
) -> dict[str, Any]:
    """Append an immutable audit event to `mc_audit_events`."""
    cat = (category or "change").strip().lower()
    if cat not in CATEGORIES:
        cat = "change"
    now = time.time()
    t_str = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(now))
    eid = "AUD-" + uuid.uuid4().hex[:10]
    undo_json = json.dumps(undo_payload, ensure_ascii=False) if undo_payload else ""
    conn = _con(db_path)
    conn.execute(
        """INSERT INTO mc_audit_events
           (event_id, ts, time_str, category, action, entity_type, entity_id, title, detail, actor, channel, status, undo_payload_json, undone)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,0)""",
        (
            eid,
            now,
            t_str,
            cat,
            (action or "update").strip()[:80],
            (entity_type or "").strip()[:60],
            (entity_id or "").strip()[:80],
            (title or "Transacción").strip()[:400],
            (detail or "").strip()[:2000],
            (actor or "CEO").strip()[:80],
            (channel or "web").strip()[:40],
            (status or "ok").strip()[:40],
            undo_json[:2000],
        ),
    )
    conn.commit()
    conn.close()
    return {
        "ok": True,
        "event_id": eid,
        "ts": now,
        "time_str": t_str,
        "category": cat,
        "action": action,
        "title": title,
    }


def list_events(
    category: str = "all",
    query: str = "",
    limit: int = 150,
    db_path: str | None = None,
) -> dict[str, Any]:
    """Return audit events + per-category counts for the CEO Audit Review Hub."""
    cat = (category or "all").strip().lower()
    q = (query or "").strip().lower()
    lim = max(1, min(500, int(limit or 150)))

    conn = _con(db_path)
    counts_rows = conn.execute(
        "SELECT category, COUNT(*) AS cnt FROM mc_audit_events GROUP BY category"
    ).fetchall()
    counts: dict[str, int] = {"total": 0}
    for c_name in CATEGORIES:
        counts[c_name] = 0
    for r in counts_rows:
        c_key = r["category"]
        c_val = int(r["cnt"] or 0)
        counts[c_key] = counts.get(c_key, 0) + c_val
        counts["total"] += c_val

    sql = "SELECT * FROM mc_audit_events WHERE 1=1"
    params: list[Any] = []
    if cat and cat != "all":
        sql += " AND category = ?"
        params.append(cat)
    if q:
        sql += " AND (LOWER(title) LIKE ? OR LOWER(detail) LIKE ? OR LOWER(action) LIKE ? OR LOWER(actor) LIKE ? OR LOWER(channel) LIKE ?)"
        like = f"%{q}%"
        params.extend([like, like, like, like, like])
    sql += " ORDER BY ts DESC LIMIT ?"
    params.append(lim)

    rows = conn.execute(sql, tuple(params)).fetchall()
    conn.close()

    events: list[dict[str, Any]] = []
    for r in rows:
        d = dict(r)
        try:
            undo_obj = json.loads(d.get("undo_payload_json") or "{}") if d.get("undo_payload_json") else None
        except Exception:
            undo_obj = None
        events.append({
            "event_id": d["event_id"],
            "ts": d["ts"],
            "time_str": d["time_str"],
            "category": d["category"],
            "action": d["action"],
            "entity_type": d.get("entity_type") or "",
            "entity_id": d.get("entity_id") or "",
            "title": d["title"],
            "detail": d.get("detail") or "",
            "actor": d.get("actor") or "CEO",
            "channel": d.get("channel") or "web",
            "status": d.get("status") or "ok",
            "undo_payload": undo_obj,
            "undone": bool(d.get("undone")),
        })

    return {
        "ok": True,
        "events": events,
        "counts": counts,
    }


def restore_event(event_id: str, db_path: str | None = None) -> dict[str, Any]:
    """Restore the latest non-undone approved/closed item or task atomically back to Nota Amarilla (H11)."""
    eid = (event_id or "").strip()
    if not eid:
        return {"ok": False, "error": "event_id_required"}

    conn = _con(db_path)
    try:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute("SELECT rowid AS _rid, * FROM mc_audit_events WHERE event_id=?", (eid,)).fetchone()
        if not row:
            conn.rollback()
            return {"ok": False, "error": "event_not_found"}

        d = dict(row)
        if (d.get("category") or "").strip().lower() != "approved_closed":
            conn.rollback()
            return {"ok": False, "error": "event_not_restorable"}
        if int(d.get("undone") or 0) == 1:
            conn.rollback()
            return {"ok": False, "error": "event_already_restored", "event_id": eid}

        etype = (d.get("entity_type") or "").strip()
        ent_id = (d.get("entity_id") or "").strip()
        latest = conn.execute(
            """SELECT event_id, rowid AS _rid, ts FROM mc_audit_events
               WHERE category='approved_closed' AND entity_type=? AND entity_id=?
               ORDER BY ts DESC, rowid DESC LIMIT 1""",
            (etype, ent_id),
        ).fetchone()
        if latest and str(latest["event_id"]) != eid:
            conn.rollback()
            return {
                "ok": False,
                "error": "stale_event_superseded",
                "event_id": eid,
                "newer_event_id": str(latest["event_id"]),
            }

        try:
            payload = json.loads(d.get("undo_payload_json") or "{}") if d.get("undo_payload_json") else {}
        except Exception:
            payload = {}

        now = time.time()
        restored_kind = ""
        if etype == "yellow_note_item":
            iid = payload.get("item_id") or ent_id
            tid = payload.get("task_id") or ""
            if not iid:
                conn.rollback()
                return {"ok": False, "error": "missing_entity_id"}
            if tid:
                # P1-3: Never reopen a child item if its parent task was closed more recently (active close event or done>=child ts)
                newer_parent = conn.execute(
                    """SELECT event_id, ts FROM mc_audit_events
                       WHERE category='approved_closed' AND entity_type='yellow_note_task' AND entity_id=?
                         AND COALESCE(undone, 0)=0
                         AND (ts > ? OR (ts = ? AND rowid > ?))
                       ORDER BY ts DESC, rowid DESC LIMIT 1""",
                    (tid, d["ts"], d["ts"], d["_rid"]),
                ).fetchone()
                if newer_parent:
                    conn.rollback()
                    return {
                        "ok": False,
                        "error": "parent_task_closed_newer",
                        "event_id": eid,
                        "task_id": tid,
                        "newer_event_id": str(newer_parent["event_id"]),
                    }
                p_row = conn.execute("SELECT status, done FROM tasks WHERE id=?", (tid,)).fetchone()
                if p_row and str(p_row["status"] or "").lower() == "done" and float(p_row["done"] or 0) >= float(d["ts"] or 0):
                    conn.rollback()
                    return {
                        "ok": False,
                        "error": "parent_task_closed_newer",
                        "event_id": eid,
                        "task_id": tid,
                    }
            conn.execute(
                "UPDATE task_checklists SET archived=0, checked=0, resolution_status='pending', updated_at=? WHERE item_id=?",
                (now, iid),
            )
            if tid:
                conn.execute(
                    "UPDATE tasks SET status='pending', done=0 WHERE id=?",
                    (tid,),
                )
                conn.execute(
                    "UPDATE yellow_sticky_notes SET pinned_on_screen=1, minimized=0, updated_at=? WHERE task_id=?",
                    (now, tid),
                )
            restored_kind = "yellow_note_item"
        elif etype == "yellow_note_task":
            tid = payload.get("task_id") or ent_id
            if not tid:
                conn.rollback()
                return {"ok": False, "error": "missing_entity_id"}
            conn.execute("UPDATE tasks SET status='pending', done=0 WHERE id=?", (tid,))
            prev_children = payload.get("child_prev_states")
            if isinstance(prev_children, list) and prev_children:
                for ch in prev_children:
                    ciid = str(ch.get("item_id") or "").strip()
                    if not ciid:
                        continue
                    conn.execute(
                        "UPDATE task_checklists SET archived=?, checked=?, resolution_status=?, approved_at=?, approved_by=?, updated_at=? WHERE item_id=? AND task_id=?",
                        (
                            int(ch.get("archived") or 0),
                            int(ch.get("checked") or 0),
                            str(ch.get("resolution_status") or "pending"),
                            ch.get("approved_at"),
                            str(ch.get("approved_by") or ""),
                            now,
                            ciid,
                            tid,
                        ),
                    )
            else:
                conn.execute(
                    "UPDATE task_checklists SET archived=0, updated_at=? WHERE task_id=?",
                    (now, tid),
                )
            conn.execute(
                """INSERT INTO yellow_sticky_notes (task_id, pinned_on_screen, minimized, expanded_big, paper_note_text, pos_x, pos_y, updated_at)
                   VALUES (?, 1, 0, 1, '', -1, -1, ?)
                   ON CONFLICT(task_id) DO UPDATE SET pinned_on_screen=1, minimized=0, updated_at=excluded.updated_at""",
                (tid, now),
            )
            restored_kind = "yellow_note_task"
        else:
            conn.rollback()
            return {"ok": False, "error": "event_not_restorable"}

        cur_undo = conn.execute(
            "UPDATE mc_audit_events SET undone=1 WHERE event_id=? AND COALESCE(undone, 0)=0",
            (eid,),
        )
        if cur_undo.rowcount == 0:
            conn.rollback()
            return {"ok": False, "error": "event_already_restored", "event_id": eid}

        restore_eid = "AUD-" + uuid.uuid4().hex[:10]
        t_str = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(now))
        conn.execute(
            """INSERT INTO mc_audit_events
               (event_id, ts, time_str, category, action, entity_type, entity_id, title, detail, actor, channel, status, undo_payload_json, undone)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,0)""",
            (
                restore_eid,
                now,
                t_str,
                "change",
                "restore_from_audit",
                etype[:60],
                ent_id[:80],
                f"↩ Restaurado desde Auditoría: {d.get('title', eid)[:180]}"[:400],
                f"Evento original {eid} ({d.get('time_str', '')}) restaurado a activo."[:2000],
                "CEO",
                "audit_hub",
                "restored",
                "",
            ),
        )
        conn.commit()
        return {
            "ok": True,
            "restored_event_id": eid,
            "restore_audit_event_id": restore_eid,
            "restored_kind": restored_kind,
            "entity_id": ent_id,
            "payload": payload,
        }
    except Exception as exc:
        try:
            conn.rollback()
        except Exception:
            pass
        return {"ok": False, "error": f"restore_failed:{exc}"}
    finally:
        conn.close()
