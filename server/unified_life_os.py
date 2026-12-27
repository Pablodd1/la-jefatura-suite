"""Unified Private + Business CEO Operating System (`server/unified_life_os.py`).

Brings together:
1. Private Life + Business Portfolio compartment spaces (`space = personal | business | all | <company>`).
2. Scoped persistent temporal memory (`executive_memory` — Mem0 / Graphiti pattern).
3. Spark / Cora Email Gatekeeper & Noise Quarantine triage.
4. 30-Minute Pre-Meeting Dossier generator (Granola / Chief-of-Staff pattern).
5. Motion-style conflict-aware auto-timeblocking across personal + business calendars.
6. RFC-5545 `/api/calendar.ics` live calendar feed export.
7. Mobile "Walk-and-Talk" intake + approval-gated `browser-use` portal task queue.

Zero fabricated telemetry: every record comes from `mc.db` or explicit user actions.
"""
from __future__ import annotations

from datetime import datetime, timedelta
import importlib.util
import json
import os
import re
import sqlite3
import time
import uuid
from typing import Any

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
DB = os.environ.get("MC_DB_PATH") or os.path.join(ROOT, "data", "mc.db")
os.makedirs(os.path.dirname(DB), exist_ok=True)

SCHEMA = """
CREATE TABLE IF NOT EXISTS personal_tasks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    category TEXT DEFAULT 'general',
    due_date TEXT DEFAULT '',
    priority TEXT DEFAULT 'medium',
    status TEXT DEFAULT 'pending',
    notes TEXT DEFAULT '',
    ts REAL
);

CREATE TABLE IF NOT EXISTS personal_habits (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    slot TEXT DEFAULT 'morning',
    streak_days INTEGER DEFAULT 0,
    completed_today INTEGER DEFAULT 0,
    target TEXT DEFAULT 'Daily',
    icon TEXT DEFAULT ''
);

CREATE TABLE IF NOT EXISTS personal_contacts (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    relationship TEXT DEFAULT 'vip',
    phone TEXT DEFAULT '',
    email TEXT DEFAULT '',
    birthday TEXT DEFAULT '',
    preferences TEXT DEFAULT '',
    notes TEXT DEFAULT '',
    last_contact_at TEXT DEFAULT '',
    created_at REAL
);

CREATE TABLE IF NOT EXISTS executive_memory (
    id TEXT PRIMARY KEY,
    space TEXT NOT NULL DEFAULT 'business',
    category TEXT NOT NULL DEFAULT 'fact',
    subject TEXT DEFAULT '',
    content TEXT NOT NULL,
    provenance TEXT NOT NULL DEFAULT 'stated',
    valid_from TEXT DEFAULT '',
    valid_until TEXT DEFAULT '',
    status TEXT NOT NULL DEFAULT 'active',
    created_at REAL
);
CREATE INDEX IF NOT EXISTS ix_exec_mem_space ON executive_memory(space, status);

CREATE TABLE IF NOT EXISTS browser_tasks (
    id TEXT PRIMARY KEY,
    space TEXT DEFAULT 'business',
    portal_url TEXT NOT NULL,
    goal TEXT NOT NULL,
    status TEXT DEFAULT 'pending_approval',
    result_summary TEXT DEFAULT '',
    created_at REAL,
    updated_at REAL
);

CREATE TABLE IF NOT EXISTS personal_wellness_profile (
    id TEXT PRIMARY KEY,
    protein_target_g REAL,
    carbs_target_g REAL,
    hrv_baseline_ms REAL,
    sleep_target_h REAL,
    quiet_time_target_min REAL,
    read_target_min REAL,
    relax_target_min REAL,
    training_days_per_week INTEGER,
    wearable_source TEXT DEFAULT 'manual',
    notes TEXT DEFAULT '',
    updated_at REAL
);

CREATE TABLE IF NOT EXISTS personal_wellness_logs (
    log_date TEXT PRIMARY KEY,
    carbs_g REAL,
    protein_g REAL,
    hrv_ms REAL,
    sleep_hours REAL,
    sleep_quality INTEGER,
    quiet_meditation_min REAL,
    read_min REAL,
    relax_min REAL,
    notes TEXT DEFAULT '',
    updated_at REAL
);

CREATE TABLE IF NOT EXISTS personal_wellness_reminders (
    id TEXT PRIMARY KEY,
    kind TEXT NOT NULL DEFAULT 'supplement',
    title TEXT NOT NULL,
    time_hhmm TEXT DEFAULT '',
    days TEXT DEFAULT 'daily',
    dosage_or_notes TEXT DEFAULT '',
    enabled INTEGER DEFAULT 1,
    last_done_date TEXT DEFAULT '',
    created_at REAL
);

CREATE TABLE IF NOT EXISTS personal_training_workouts (
    id TEXT PRIMARY KEY,
    workout_date TEXT NOT NULL,
    start_time TEXT DEFAULT '',
    status TEXT NOT NULL DEFAULT 'planned',
    source TEXT NOT NULL DEFAULT 'manual',
    sport TEXT DEFAULT 'Training',
    title TEXT NOT NULL,
    planned_duration_min REAL,
    actual_duration_min REAL,
    distance_km REAL,
    planned_tss REAL,
    actual_tss REAL,
    intensity_factor REAL,
    avg_hr_bpm REAL,
    max_hr_bpm REAL,
    avg_power_w REAL,
    calories_kcal REAL,
    coach_notes TEXT DEFAULT '',
    athlete_comments TEXT DEFAULT '',
    updated_at REAL
);
CREATE INDEX IF NOT EXISTS ix_training_date ON personal_training_workouts(workout_date, status);
"""


def _con(db_path: str | None = None) -> sqlite3.Connection:
    target = str(db_path or DB)
    os.makedirs(os.path.dirname(target), exist_ok=True)
    c = sqlite3.connect(target, timeout=30.0)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA busy_timeout=30000")
    try:
        c.execute("PRAGMA journal_mode=WAL")
    except Exception:
        pass
    c.executescript(SCHEMA)
    return c


# ── 1. Scoped Temporal Memory (Mem0 / Graphiti Pattern) ──────────────────────

def remember(
    content: str,
    space: str = "business",
    category: str = "fact",
    subject: str = "",
    provenance: str = "stated",
    valid_until: str = "",
    db_path: str | None = None,
) -> dict[str, Any]:
    text = (content or "").strip()
    if not text:
        return {"ok": False, "error": "content is required"}
    mid = "MEM-" + uuid.uuid4().hex[:8]
    now = time.time()
    today = datetime.now().strftime("%Y-%m-%d")
    sp = (space or "business").strip().lower()
    cat = (category or "fact").strip().lower()
    prov = provenance if provenance in ("stated", "verified", "observed", "ai") else "stated"
    c = _con(db_path)
    c.execute(
        """INSERT INTO executive_memory
           (id, space, category, subject, content, provenance, valid_from, valid_until, status, created_at)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'active', ?)""",
        (mid, sp, cat, (subject or "")[:120], text[:1000], prov, today, (valid_until or "")[:32], now),
    )
    c.commit()
    c.close()
    return {
        "ok": True,
        "id": mid,
        "space": sp,
        "category": cat,
        "subject": subject,
        "content": text,
        "provenance": prov,
        "valid_from": today,
    }


def recall(
    query: str = "",
    space: str = "all",
    limit: int = 20,
    db_path: str | None = None,
) -> list[dict[str, Any]]:
    c = _con(db_path)
    sql = "SELECT * FROM executive_memory WHERE status='active'"
    params: list[Any] = []
    if space and space != "all":
        sql += " AND space=?"
        params.append(space.strip().lower())
    if query and query.strip():
        q = f"%{query.strip().lower()}%"
        sql += " AND (lower(content) LIKE ? OR lower(subject) LIKE ? OR lower(category) LIKE ?)"
        params.extend([q, q, q])
    sql += " ORDER BY created_at DESC LIMIT ?"
    params.append(int(limit))
    rows = [dict(r) for r in c.execute(sql, params).fetchall()]
    c.close()
    return rows


def forget(memory_id: str, db_path: str | None = None) -> dict[str, Any]:
    c = _con(db_path)
    cur = c.execute("UPDATE executive_memory SET status='archived' WHERE id=?", (str(memory_id).strip(),))
    c.commit()
    changed = cur.rowcount
    c.close()
    return {"ok": changed > 0, "id": memory_id, "archived": changed > 0}


def update_memory(
    memory_id: str,
    content: str | None = None,
    space: str | None = None,
    db_path: str | None = None,
) -> dict[str, Any]:
    """Update an active executive memory entry in place (content and/or space)."""
    mid = str(memory_id or "").strip()
    if not mid:
        return {"ok": False, "error": "memory_id_required"}
    sets: list[str] = []
    params: list[Any] = []
    clean_content = (content or "").strip()[:800] if content is not None else None
    clean_space = (space or "").strip().lower() if space is not None else None
    if clean_content:
        sets.append("content=?")
        params.append(clean_content)
    if clean_space:
        sets.append("space=?")
        params.append(clean_space)
    if not sets:
        return {"ok": False, "error": "nothing_to_update"}
    c = _con(db_path)
    params.append(mid)
    cur = c.execute(f"UPDATE executive_memory SET {', '.join(sets)} WHERE id=?", params)
    c.commit()
    row = c.execute("SELECT * FROM executive_memory WHERE id=?", (mid,)).fetchone()
    c.close()
    return {
        "ok": cur.rowcount > 0,
        "id": mid,
        "content": (row["content"] if row else clean_content) or "",
        "space": (row["space"] if row else clean_space) or "business",
    }


# ── 2. Private Life Tasks, Habits & Personal CRM Contacts ────────────────────

def add_personal_task(
    title: str,
    category: str = "general",
    priority: str = "medium",
    due_date: str = "",
    notes: str = "",
    db_path: str | None = None,
) -> dict[str, Any]:
    clean = (title or "").strip()
    if not clean:
        return {"ok": False, "error": "title is required"}
    c = _con(db_path)
    cur = c.execute(
        """INSERT INTO personal_tasks (title, category, due_date, priority, status, notes, ts)
           VALUES (?, ?, ?, ?, 'pending', ?, ?)""",
        (clean[:220], (category or "general").lower(), due_date or datetime.now().strftime("%Y-%m-%d"),
         (priority or "medium").lower(), (notes or "")[:500], time.time()),
    )
    tid = cur.lastrowid
    c.commit()
    c.close()
    return {"ok": True, "id": tid, "title": clean, "category": category, "space": "personal"}


def toggle_personal_task(task_id: int, db_path: str | None = None) -> dict[str, Any]:
    c = _con(db_path)
    row = c.execute("SELECT status FROM personal_tasks WHERE id=?", (int(task_id),)).fetchone()
    if not row:
        c.close()
        return {"ok": False, "error": "personal task not found"}
    new_st = "completed" if row["status"] == "pending" else "pending"
    c.execute("UPDATE personal_tasks SET status=? WHERE id=?", (new_st, int(task_id)))
    c.commit()
    c.close()
    return {"ok": True, "id": int(task_id), "status": new_st}


def update_personal_task(
    task_id: int,
    title: str | None = None,
    due_date: str | None = None,
    category: str | None = None,
    db_path: str | None = None,
) -> dict[str, Any]:
    """Update fields on a personal task in place."""
    sets: list[str] = []
    params: list[Any] = []
    if title is not None and title.strip():
        sets.append("title=?")
        params.append(title.strip()[:220])
    if due_date is not None:
        sets.append("due_date=?")
        params.append(due_date.strip()[:30])
    if category is not None and category.strip():
        sets.append("category=?")
        params.append(category.strip().lower()[:40])
    if not sets:
        return {"ok": False, "error": "nothing_to_update"}
    c = _con(db_path)
    params.append(int(task_id))
    cur = c.execute(f"UPDATE personal_tasks SET {', '.join(sets)} WHERE id=?", params)
    c.commit()
    row = c.execute("SELECT * FROM personal_tasks WHERE id=?", (int(task_id),)).fetchone()
    c.close()
    return {
        "ok": cur.rowcount > 0,
        "id": int(task_id),
        "title": row["title"] if row else (title or ""),
        "due_date": row["due_date"] if row else (due_date or ""),
    }


def upsert_personal_contact(
    name: str,
    relationship: str = "vip",
    phone: str = "",
    email: str = "",
    birthday: str = "",
    preferences: str = "",
    notes: str = "",
    db_path: str | None = None,
) -> dict[str, Any]:
    clean = (name or "").strip()
    if not clean:
        return {"ok": False, "error": "name is required"}
    clean_phone = (phone or "").strip()[:40]
    clean_email = (email or "").strip()[:120]
    c = _con(db_path)
    existing = c.execute(
        """SELECT * FROM personal_contacts
           WHERE lower(name)=lower(?)
              OR (? != '' AND lower(email)=lower(?))
              OR (? != '' AND phone=?)
           ORDER BY created_at DESC LIMIT 1""",
        (clean[:120], clean_email, clean_email, clean_phone, clean_phone),
    ).fetchone()
    now_ts = time.time()
    today_s = datetime.now().strftime("%Y-%m-%d")
    if existing:
        cid = existing["id"]
        c.execute(
            """UPDATE personal_contacts
               SET name=?, relationship=?, phone=?, email=?, birthday=?,
                   preferences=?, notes=?, last_contact_at=?
               WHERE id=?""",
            (
                clean[:120],
                (relationship or existing["relationship"] or "vip")[:60],
                clean_phone or existing["phone"] or "",
                clean_email or existing["email"] or "",
                (birthday or existing["birthday"] or "")[:32],
                (preferences or existing["preferences"] or "")[:300],
                (notes or existing["notes"] or "")[:500],
                today_s,
                cid,
            ),
        )
        updated = True
    else:
        cid = "PC-" + uuid.uuid4().hex[:8]
        c.execute(
            """INSERT INTO personal_contacts
               (id, name, relationship, phone, email, birthday, preferences, notes, last_contact_at, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (cid, clean[:120], (relationship or "vip")[:60], clean_phone, clean_email,
             (birthday or "")[:32], (preferences or "")[:300], (notes or "")[:500], today_s, now_ts),
        )
        updated = False
    c.commit()
    c.close()
    return {"ok": True, "id": cid, "name": clean, "updated": updated}


def get_personal_space(db_path: str | None = None) -> dict[str, Any]:
    c = _con(db_path)
    tasks = [dict(r) for r in c.execute(
        "SELECT * FROM personal_tasks ORDER BY CASE status WHEN 'pending' THEN 0 ELSE 1 END, id DESC LIMIT 40"
    ).fetchall()]
    habits = [dict(r) for r in c.execute("SELECT * FROM personal_habits ORDER BY id ASC LIMIT 20").fetchall()]
    contacts = [dict(r) for r in c.execute("SELECT * FROM personal_contacts ORDER BY created_at DESC LIMIT 30").fetchall()]
    memories = [dict(r) for r in c.execute(
        "SELECT * FROM executive_memory WHERE space='personal' AND status='active' ORDER BY created_at DESC LIMIT 20"
    ).fetchall()]
    c.close()
    pending = sum(1 for t in tasks if t.get("status") == "pending")
    return {
        "ok": True,
        "space": "personal",
        "counts": {
            "pending_tasks": pending,
            "total_tasks": len(tasks),
            "habits": len(habits),
            "contacts": len(contacts),
            "memories": len(memories),
        },
        "tasks": tasks,
        "habits": habits,
        "contacts": contacts,
        "memories": memories,
    }


# ── 3. Spark / Cora Email Gatekeeper Summary ─────────────────────────────────

def get_email_gatekeeper_summary(db_path: str | None = None) -> dict[str, Any]:
    """Classify stored inbox emails into VIP/Human vs Newsletters & Receipts."""
    import google_workspace
    c = _con(db_path)
    rows = []
    try:
        rows = [dict(r) for r in c.execute(
            "SELECT * FROM email_summaries ORDER BY rowid DESC LIMIT 40"
        ).fetchall()]
    except Exception:
        rows = []
    c.close()

    buckets: dict[str, list[dict[str, Any]]] = {
        "vip_human": [],
        "newsletter_digest": [],
        "automated_receipt": [],
    }
    for r in rows:
        sender = str(r.get("sender") or "")
        subj = str(r.get("subject") or "")
        summ = str(r.get("summary") or "")
        tag = google_workspace.classify_email_gatekeeper(sender, subj, summ)
        item = {
            "id": r.get("id"),
            "sender": sender,
            "subject": subj,
            "summary": summ[:200],
            "company": r.get("company") or "general",
            "triage": tag,
        }
        buckets.setdefault(tag, []).append(item)

    return {
        "ok": True,
        "counts": {k: len(v) for k, v in buckets.items()},
        "vip_human": buckets["vip_human"][:15],
        "newsletter_digest": buckets["newsletter_digest"][:10],
        "automated_receipt": buckets["automated_receipt"][:10],
    }


# ── 4. 30-Minute Pre-Meeting Dossier (Chief-of-Staff Pattern) ────────────────

def build_meeting_prep(hours: int = 24, db_path: str | None = None) -> dict[str, Any]:
    """Assemble grounded pre-meeting dossiers for upcoming scheduled events."""
    c = _con(db_path)
    now_dt = datetime.now()
    today = now_dt.strftime("%Y-%m-%d")
    max_date = (now_dt + timedelta(hours=max(1, int(hours or 24)))).strftime("%Y-%m-%d")
    events = []
    try:
        events = [dict(r) for r in c.execute(
            "SELECT * FROM events WHERE date >= ? AND date <= ? ORDER BY date ASC, time ASC LIMIT 12",
            (today, max_date),
        ).fetchall()]
        if not events:
            events = [dict(r) for r in c.execute(
                "SELECT * FROM events WHERE date >= ? ORDER BY date ASC, time ASC LIMIT 8",
                (today,),
            ).fetchall()]
    except Exception:
        events = []

    memories = [dict(r) for r in c.execute(
        "SELECT space, category, subject, content FROM executive_memory WHERE status='active' ORDER BY created_at DESC LIMIT 40"
    ).fetchall()]
    open_tasks = []
    try:
        t_cols = {r[1] for r in c.execute("PRAGMA table_info(tasks)").fetchall()}
        due_col = "due" if "due" in t_cols else ("due_date" if "due_date" in t_cols else "''")
        open_tasks = [dict(r) for r in c.execute(
            f"SELECT id, title, company, {due_col} AS due FROM tasks WHERE status!='done' ORDER BY rowid DESC LIMIT 30"
        ).fetchall()]
    except Exception:
        pass
    recent_emails = []
    try:
        recent_emails = [dict(r) for r in c.execute(
            "SELECT sender, subject, summary, company FROM email_summaries ORDER BY rowid DESC LIMIT 25"
        ).fetchall()]
    except Exception:
        pass
    c.close()

    dossiers = []
    for ev in events:
        title = str(ev.get("title") or "")
        comp = str(ev.get("company") or "all").lower()
        tokens = [w for w in re.findall(r"[a-zA-Z0-9áéíóúñ]{4,}", title.lower()) if w not in ("reunion", "meeting", "llamada", "call", "para", "with")]

        def _matches(text: str, item_comp: str = "") -> bool:
            low = (text or "").lower()
            if comp not in ("all", "general", "") and comp == (item_comp or "").lower():
                return True
            return any(t in low for t in tokens[:5])

        rel_tasks = [t for t in open_tasks if _matches(str(t.get("title", "")), str(t.get("company", "")))][:3]
        rel_emails = [e for e in recent_emails if _matches(f"{e.get('sender','')} {e.get('subject','')}", str(e.get("company", "")))][:3]
        rel_mem = [m for m in memories if _matches(f"{m.get('subject','')} {m.get('content','')}", str(m.get("space", "")))][:3]
        dossiers.append({
            "event_id": ev.get("id"),
            "title": title,
            "date": ev.get("date"),
            "time": ev.get("time"),
            "company": comp,
            "notes": ev.get("notes") or "",
            "related_tasks": rel_tasks,
            "related_emails": rel_emails,
            "related_memories": rel_mem,
        })

    return {
        "ok": True,
        "generated_at": now_dt.strftime("%Y-%m-%d %H:%M"),
        "hours_window": int(hours or 24),
        "count": len(dossiers),
        "dossiers": dossiers,
    }


# ── 5. Motion-Style Conflict-Aware Auto-Timeblocking ─────────────────────────

def _hm_to_min(hm: str) -> int | None:
    m = re.match(r"^\s*(\d{1,2}):(\d{2})", str(hm or ""))
    if not m:
        return None
    return int(m.group(1)) * 60 + int(m.group(2))


def _min_to_hm(total: int) -> str:
    return f"{total // 60:02d}:{total % 60:02d}"


def conflict_aware_timeblock(
    target_date: str = "",
    space: str = "all",
    max_blocks: int = 4,
    block_minutes: int = 30,
    apply: bool = True,
    db_path: str | None = None,
) -> dict[str, Any]:
    """Find genuine non-overlapping free slots (09:00–18:30) and preview or schedule open tasks."""
    import knowledge_store
    day = target_date.strip() or datetime.now().strftime("%Y-%m-%d")
    c = _con(db_path)

    occupied: list[tuple[int, int]] = []
    existing_titles: set[str] = set()
    try:
        for r in c.execute("SELECT title, time, duration FROM events WHERE date=?", (day,)).fetchall():
            existing_titles.add(str(r["title"] or "").strip().lower())
            s_min = _hm_to_min(r["time"])
            if s_min is not None:
                dur = int(r["duration"] or 30)
                occupied.append((s_min, s_min + max(15, dur)))
    except Exception:
        pass

    candidates: list[tuple[str, str]] = []
    if space in ("all", "personal"):
        for r in c.execute("SELECT title FROM personal_tasks WHERE status='pending' ORDER BY id ASC LIMIT 8").fetchall():
            candidates.append((f"[Personal] {r['title']}", "personal"))
    if space in ("all", "business") or space not in ("personal",):
        try:
            for r in c.execute("SELECT title, company FROM tasks WHERE status!='done' ORDER BY rowid DESC LIMIT 10").fetchall():
                co = str(r["company"] or "general")
                if space not in ("all", "business") and co.lower() != space.lower():
                    continue
                candidates.append((str(r["title"]), co))
        except Exception:
            pass
    c.close()

    def _is_free(start_m: int, end_m: int) -> bool:
        for o_start, o_end in occupied:
            if start_m < o_end and end_m > o_start:
                return False
        return True

    now_dt = datetime.now()
    cursor_m = 9 * 60
    if day == now_dt.strftime("%Y-%m-%d"):
        rounded = ((now_dt.hour * 60 + now_dt.minute + 29) // 30) * 30
        cursor_m = max(cursor_m, rounded)

    scheduled = []
    for title, comp in candidates:
        if len(scheduled) >= max_blocks:
            break
        if title.strip().lower() in existing_titles:
            continue
        placed = False
        while cursor_m + block_minutes <= 18 * 60 + 30:
            if _is_free(cursor_m, cursor_m + block_minutes):
                hm = _min_to_hm(cursor_m)
                if not apply:
                    eid = "PREVIEW-" + uuid.uuid4().hex[:6]
                elif db_path:
                    c2 = _con(db_path)
                    eid = "EV-" + uuid.uuid4().hex[:8]
                    c2.execute(
                        "INSERT INTO events (id, title, date, time, duration, company, notes, source, status, ts) VALUES (?,?,?,?,?,?,?,?,?,?)",
                        (eid, title[:120], day, hm, block_minutes, comp, "Motion-style conflict-aware timeblock", "unified_timeblock", "scheduled", time.time()),
                    )
                    c2.commit()
                    c2.close()
                else:
                    ev = knowledge_store.add_event(
                        title=title[:120], date=day, time_=hm, duration=block_minutes,
                        company=comp, notes="Motion-style conflict-aware timeblock", source="unified_timeblock",
                    )
                    eid = ev.get("id")
                occupied.append((cursor_m, cursor_m + block_minutes))
                existing_titles.add(title.strip().lower())
                scheduled.append({
                    "id": eid,
                    "title": title[:120],
                    "date": day,
                    "time": hm,
                    "duration": block_minutes,
                    "company": comp,
                    "preview_only": not bool(apply),
                })
                cursor_m += block_minutes + 15
                placed = True
                break
            cursor_m += 15
        if not placed:
            break

    return {
        "ok": True,
        "date": day,
        "space": space,
        "applied": bool(apply),
        "dry_run": not bool(apply),
        "scheduled_count": len(scheduled),
        "scheduled": scheduled,
    }


# ── 6. RFC-5545 Live Calendar ICS Export (`/api/calendar.ics`) ───────────────

def export_calendar_ics(space: str = "all", db_path: str | None = None) -> str:
    c = _con(db_path)
    rows = []
    try:
        rows = [dict(r) for r in c.execute("SELECT * FROM events ORDER BY date ASC, time ASC LIMIT 100").fetchall()]
    except Exception:
        rows = []
    c.close()

    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//La Jefatura//Unified CEO Mission Control//EN",
        "X-WR-CALNAME:La Jefatura — CEO Unified Calendar",
    ]
    for r in rows:
        co = str(r.get("company") or "all").lower()
        if space == "personal" and co != "personal":
            continue
        if space == "business" and co == "personal":
            continue
        d_raw = str(r.get("date") or "").replace("-", "")
        if len(d_raw) != 8 or not d_raw.isdigit():
            continue
        t_min = _hm_to_min(str(r.get("time") or "09:00")) or 540
        dur = int(r.get("duration") or 30)
        start_s = f"{d_raw}T{_min_to_hm(t_min).replace(':', '')}00"
        end_s = f"{d_raw}T{_min_to_hm(min(23 * 60 + 55, t_min + dur)).replace(':', '')}00"
        summary = str(r.get("title") or "Event").replace("\n", " ").replace(",", "\\,")
        desc = str(r.get("notes") or "").replace("\n", " ").replace(",", "\\,")
        uid = f"{r.get('id') or uuid.uuid4().hex[:8]}@lajefatura.local"
        lines.extend([
            "BEGIN:VEVENT",
            f"UID:{uid}",
            f"DTSTART:{start_s}",
            f"DTEND:{end_s}",
            f"SUMMARY:[{co.upper()}] {summary}",
            f"DESCRIPTION:{desc}",
            "END:VEVENT",
        ])
    lines.append("END:VCALENDAR")
    return "\r\n".join(lines) + "\r\n"


# ── 7. Approval-Gated `browser-use` Portal Task Queue ────────────────────────

def queue_browser_task(
    portal_url: str,
    goal: str,
    space: str = "business",
    db_path: str | None = None,
) -> dict[str, Any]:
    url = (portal_url or "").strip()
    g = (goal or "").strip()
    if not (url and g):
        return {"ok": False, "error": "portal_url and goal are required"}
    tid = "BRW-" + uuid.uuid4().hex[:8]
    now = time.time()
    c = _con(db_path)
    c.execute(
        "INSERT INTO browser_tasks (id, space, portal_url, goal, status, result_summary, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?)",
        (tid, space, url[:300], g[:600], "pending_approval", "", now, now),
    )
    c.commit()
    c.close()
    has_bu = importlib.util.find_spec("browser_use") is not None
    return {
        "ok": True,
        "id": tid,
        "portal_url": url,
        "goal": g,
        "status": "pending_approval",
        "browser_use_installed": has_bu,
        "note": "Queued under Mode C approval. Install `pip install browser-use` to enable automated execution." if not has_bu else "Queued under Mode C approval; ready for browser-use execution.",
    }


def update_browser_task(
    task_id: str,
    action: str = "approve",
    result_summary: str = "",
    db_path: str | None = None,
) -> dict[str, Any]:
    tid = (task_id or "").strip()
    if not tid:
        return {"ok": False, "error": "task_id is required"}
    act = (action or "approve").strip().lower()
    st_map = {
        "approve": "approved",
        "approved": "approved",
        "running": "running",
        "complete": "completed",
        "completed": "completed",
        "done": "completed",
        "fail": "failed",
        "failed": "failed",
        "cancel": "cancelled",
        "remove": "cancelled",
        "reject": "cancelled",
    }
    new_st = st_map.get(act, "approved")
    c = _con(db_path)
    cur = c.execute(
        "UPDATE browser_tasks SET status=?, result_summary=CASE WHEN ?!='' THEN ? ELSE result_summary END, updated_at=? WHERE id=?",
        (new_st, result_summary[:500], result_summary[:500], time.time(), tid),
    )
    c.commit()
    changed = cur.rowcount
    row = c.execute("SELECT * FROM browser_tasks WHERE id=?", (tid,)).fetchone()
    c.close()
    out = {"ok": changed > 0, "id": tid, "status": new_st}
    if row:
        out["task"] = dict(row)
    return out


def list_browser_tasks(db_path: str | None = None) -> dict[str, Any]:
    c = _con(db_path)
    rows = [dict(r) for r in c.execute("SELECT * FROM browser_tasks WHERE status!='cancelled' ORDER BY created_at DESC LIMIT 25").fetchall()]
    c.close()
    return {
        "ok": True,
        "browser_use_installed": importlib.util.find_spec("browser_use") is not None,
        "items": rows,
    }


# ── 8. Personal Wellness, Baselines, Readiness & Recovery Reminders ───────────

_WELLNESS_REM_KINDS = {"supplement", "training", "quiet_time", "meditation", "read", "relax", "sleep"}
_WEARABLE_SOURCES = {"manual", "apple_health", "oura", "whoop", "garmin", "trainingpeaks", "garmin_trainingpeaks"}


def _opt_nonneg_float(val: Any, max_val: float) -> tuple[float | None, bool]:
    """Parse optional non-negative float; returns (value_or_None, is_valid)."""
    if val is None or val == "":
        return None, True
    if isinstance(val, bool):
        return None, False
    try:
        num = float(val)
    except (TypeError, ValueError):
        return None, False
    if num < 0 or num > max_val or num != num:  # NaN guard
        return None, False
    return round(num, 2), True


def _opt_int_range(val: Any, lo: int, hi: int) -> tuple[int | None, bool]:
    if val is None or val == "":
        return None, True
    if isinstance(val, bool):
        return None, False
    try:
        num = int(val)
    except (TypeError, ValueError):
        return None, False
    if num < lo or num > hi:
        return None, False
    return num, True


def _compute_readiness(log_row: dict[str, Any] | None, profile: dict[str, Any]) -> dict[str, Any]:
    """Compute transparent 0–100 readiness from real sleep + HRV + recovery minutes.
    Returns score=None when neither sleep_hours nor hrv_ms has been logged (zero fake scores)."""
    if not log_row:
        return {"score": None, "band": "sin_datos", "label_es": "Sin datos (N/D)", "label_en": "No data (N/D)", "basis": []}
    sleep_h = log_row.get("sleep_hours")
    sleep_q = log_row.get("sleep_quality")
    hrv = log_row.get("hrv_ms")
    quiet_m = log_row.get("quiet_meditation_min")
    relax_m = log_row.get("relax_min")
    if sleep_h is None and hrv is None:
        return {"score": None, "band": "sin_datos", "label_es": "Sin datos (N/D)", "label_en": "No data (N/D)", "basis": []}

    sleep_target = float(profile.get("sleep_target_h") or 8.0)
    hrv_base = float(profile.get("hrv_baseline_ms") or 60.0)
    calm_target = float(profile.get("quiet_time_target_min") or 20.0) + float(profile.get("relax_target_min") or 20.0)

    weighted_sum = 0.0
    total_weight = 0.0
    basis: list[str] = []

    if sleep_h is not None:
        dur_ratio = min(1.0, float(sleep_h) / max(4.0, sleep_target))
        if sleep_q is not None:
            q_ratio = min(1.0, max(0.0, float(sleep_q) / 10.0))
            sleep_component = 0.7 * dur_ratio + 0.3 * q_ratio
        else:
            sleep_component = dur_ratio
        weighted_sum += sleep_component * 55.0
        total_weight += 55.0
        basis.append(f"Sueño {sleep_h}h / {sleep_target}h")

    if hrv is not None:
        # HRV at or above baseline scores high; 15%+ above caps at 1.0
        hrv_ratio = min(1.0, max(0.25, float(hrv) / max(15.0, hrv_base)))
        weighted_sum += hrv_ratio * 35.0
        total_weight += 35.0
        basis.append(f"HRV {hrv} ms / {hrv_base} ms")

    if quiet_m is not None or relax_m is not None:
        calm_done = float(quiet_m or 0.0) + float(relax_m or 0.0)
        calm_ratio = min(1.0, calm_done / max(10.0, calm_target))
        weighted_sum += calm_ratio * 10.0
        total_weight += 10.0
        basis.append(f"Calma {int(calm_done)} min")

    score = int(round((weighted_sum / total_weight) * 100.0)) if total_weight > 0 else None
    if score is None:
        return {"score": None, "band": "sin_datos", "label_es": "Sin datos (N/D)", "label_en": "No data (N/D)", "basis": []}
    if score >= 80:
        band, lbl_es, lbl_en = "optimal", "Óptimo", "Optimal"
    elif score >= 60:
        band, lbl_es, lbl_en = "steady", "Estable", "Steady"
    else:
        band, lbl_es, lbl_en = "recover", "Recuperación", "Recovery"
    return {"score": score, "band": band, "label_es": lbl_es, "label_en": lbl_en, "basis": basis}


def save_wellness_profile(payload: dict[str, Any], db_path: str | None = None) -> dict[str, Any]:
    """Save personal wellness baselines (macros, HRV, sleep, quiet/meditation, read, relax, training)."""
    if not isinstance(payload, dict):
        return {"ok": False, "error": "invalid_payload"}
    specs = [
        ("protein_target_g", 600.0),
        ("carbs_target_g", 1200.0),
        ("hrv_baseline_ms", 300.0),
        ("sleep_target_h", 16.0),
        ("quiet_time_target_min", 480.0),
        ("read_target_min", 480.0),
        ("relax_target_min", 480.0),
    ]
    parsed: dict[str, Any] = {}
    c = _con(db_path)
    existing_row = c.execute("SELECT * FROM personal_wellness_profile WHERE id='default'").fetchone()
    cur_prof = dict(existing_row) if existing_row else {}
    for key, mx in specs:
        if key in payload:
            val, ok = _opt_nonneg_float(payload.get(key), mx)
            if not ok:
                c.close()
                return {"ok": False, "error": f"invalid_{key}"}
            parsed[key] = val
        else:
            parsed[key] = cur_prof.get(key)
    if "training_days_per_week" in payload:
        tr_days, ok_tr = _opt_int_range(payload.get("training_days_per_week"), 0, 7)
        if not ok_tr:
            c.close()
            return {"ok": False, "error": "invalid_training_days_per_week"}
        parsed["training_days_per_week"] = tr_days
    else:
        parsed["training_days_per_week"] = cur_prof.get("training_days_per_week")
    src = str(payload.get("wearable_source") if "wearable_source" in payload else (cur_prof.get("wearable_source") or "manual")).strip().lower()
    if src not in _WEARABLE_SOURCES:
        c.close()
        return {"ok": False, "error": "invalid_wearable_source"}
    notes = str(payload.get("notes") if "notes" in payload and payload.get("notes") is not None else (cur_prof.get("notes") or "")).strip()[:400]
    now = time.time()
    c.execute(
        """INSERT INTO personal_wellness_profile
           (id, protein_target_g, carbs_target_g, hrv_baseline_ms, sleep_target_h,
            quiet_time_target_min, read_target_min, relax_target_min,
            training_days_per_week, wearable_source, notes, updated_at)
           VALUES ('default', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
           ON CONFLICT(id) DO UPDATE SET
            protein_target_g=excluded.protein_target_g,
            carbs_target_g=excluded.carbs_target_g,
            hrv_baseline_ms=excluded.hrv_baseline_ms,
            sleep_target_h=excluded.sleep_target_h,
            quiet_time_target_min=excluded.quiet_time_target_min,
            read_target_min=excluded.read_target_min,
            relax_target_min=excluded.relax_target_min,
            training_days_per_week=excluded.training_days_per_week,
            wearable_source=excluded.wearable_source,
            notes=excluded.notes,
            updated_at=excluded.updated_at""",
        (
            parsed["protein_target_g"], parsed["carbs_target_g"], parsed["hrv_baseline_ms"],
            parsed["sleep_target_h"], parsed["quiet_time_target_min"], parsed["read_target_min"],
            parsed["relax_target_min"], parsed["training_days_per_week"], src, notes, now,
        ),
    )
    c.commit()
    c.close()
    return {"ok": True, "profile": get_wellness_overview(db_path=db_path)["profile"]}


def log_wellness_day(payload: dict[str, Any], db_path: str | None = None) -> dict[str, Any]:
    """Upsert daily carbs, protein, HRV, sleep, quiet time/meditation, read, relax (partial updates supported)."""
    if not isinstance(payload, dict):
        return {"ok": False, "error": "invalid_payload"}
    log_date = str(payload.get("log_date") or payload.get("date") or datetime.now().strftime("%Y-%m-%d")).strip()
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", log_date):
        return {"ok": False, "error": "invalid_log_date"}
    fspecs = [
        ("carbs_g", 1500.0),
        ("protein_g", 800.0),
        ("hrv_ms", 300.0),
        ("sleep_hours", 24.0),
        ("quiet_meditation_min", 600.0),
        ("read_min", 600.0),
        ("relax_min", 600.0),
    ]
    c = _con(db_path)
    existing = c.execute("SELECT * FROM personal_wellness_logs WHERE log_date=?", (log_date,)).fetchone()
    cur_data = dict(existing) if existing else {}
    updates: dict[str, Any] = {}
    for key, mx in fspecs:
        if key in payload:
            val, ok = _opt_nonneg_float(payload.get(key), mx)
            if not ok:
                c.close()
                return {"ok": False, "error": f"invalid_{key}"}
            updates[key] = val
        else:
            updates[key] = cur_data.get(key)
    if "sleep_quality" in payload:
        sq, ok_sq = _opt_int_range(payload.get("sleep_quality"), 1, 10)
        if not ok_sq:
            c.close()
            return {"ok": False, "error": "invalid_sleep_quality"}
        updates["sleep_quality"] = sq
    else:
        updates["sleep_quality"] = cur_data.get("sleep_quality")
    notes = str(payload.get("notes")).strip()[:400] if "notes" in payload and payload.get("notes") is not None else str(cur_data.get("notes") or "")
    now = time.time()
    c.execute(
        """INSERT INTO personal_wellness_logs
           (log_date, carbs_g, protein_g, hrv_ms, sleep_hours, sleep_quality,
            quiet_meditation_min, read_min, relax_min, notes, updated_at)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
           ON CONFLICT(log_date) DO UPDATE SET
            carbs_g=excluded.carbs_g,
            protein_g=excluded.protein_g,
            hrv_ms=excluded.hrv_ms,
            sleep_hours=excluded.sleep_hours,
            sleep_quality=excluded.sleep_quality,
            quiet_meditation_min=excluded.quiet_meditation_min,
            read_min=excluded.read_min,
            relax_min=excluded.relax_min,
            notes=excluded.notes,
            updated_at=excluded.updated_at""",
        (
            log_date, updates["carbs_g"], updates["protein_g"], updates["hrv_ms"],
            updates["sleep_hours"], updates["sleep_quality"], updates["quiet_meditation_min"],
            updates["read_min"], updates["relax_min"], notes, now,
        ),
    )
    c.commit()
    c.close()
    ov = get_wellness_overview(log_date=log_date, db_path=db_path)
    return {"ok": True, "date": log_date, "today": ov["today"], "readiness": ov["readiness"]}


def add_wellness_reminder(
    kind: str = "supplement",
    title: str = "",
    time_hhmm: str = "",
    days: str = "daily",
    dosage_or_notes: str = "",
    db_path: str | None = None,
) -> dict[str, Any]:
    clean_title = (title or "").strip()[:180]
    if not clean_title:
        return {"ok": False, "error": "title_required"}
    k = (kind or "supplement").strip().lower()
    if k not in _WELLNESS_REM_KINDS:
        return {"ok": False, "error": "invalid_kind"}
    t_str = (time_hhmm or "").strip()
    if t_str and not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", t_str):
        return {"ok": False, "error": "invalid_time_hhmm"}
    rid = "WREM-" + uuid.uuid4().hex[:8]
    c = _con(db_path)
    c.execute(
        """INSERT INTO personal_wellness_reminders
           (id, kind, title, time_hhmm, days, dosage_or_notes, enabled, last_done_date, created_at)
           VALUES (?, ?, ?, ?, ?, ?, 1, '', ?)""",
        (rid, k, clean_title, t_str, (days or "daily").strip()[:40], (dosage_or_notes or "").strip()[:240], time.time()),
    )
    c.commit()
    c.close()
    return {"ok": True, "id": rid, "kind": k, "title": clean_title, "time_hhmm": t_str}


def toggle_wellness_reminder_done(rem_id: str, log_date: str | None = None, db_path: str | None = None) -> dict[str, Any]:
    rid = (rem_id or "").strip()
    if not rid:
        return {"ok": False, "error": "id_required"}
    today = (log_date or datetime.now().strftime("%Y-%m-%d")).strip()
    c = _con(db_path)
    row = c.execute("SELECT last_done_date FROM personal_wellness_reminders WHERE id=?", (rid,)).fetchone()
    if not row:
        c.close()
        return {"ok": False, "error": "reminder_not_found"}
    new_done = "" if str(row["last_done_date"] or "") == today else today
    c.execute("UPDATE personal_wellness_reminders SET last_done_date=? WHERE id=?", (new_done, rid))
    c.commit()
    c.close()
    return {"ok": True, "id": rid, "done_today": new_done == today, "last_done_date": new_done}


def delete_wellness_reminder(rem_id: str, db_path: str | None = None) -> dict[str, Any]:
    rid = (rem_id or "").strip()
    if not rid:
        return {"ok": False, "error": "id_required"}
    c = _con(db_path)
    cur = c.execute("DELETE FROM personal_wellness_reminders WHERE id=?", (rid,))
    c.commit()
    c.close()
    return {"ok": cur.rowcount > 0, "id": rid}


def get_wellness_overview(log_date: str | None = None, db_path: str | None = None) -> dict[str, Any]:
    today_str = (log_date or datetime.now().strftime("%Y-%m-%d")).strip()
    c = _con(db_path)
    prow = c.execute("SELECT * FROM personal_wellness_profile WHERE id='default'").fetchone()
    profile = dict(prow) if prow else {
        "id": "default",
        "protein_target_g": None,
        "carbs_target_g": None,
        "hrv_baseline_ms": None,
        "sleep_target_h": None,
        "quiet_time_target_min": None,
        "read_target_min": None,
        "relax_target_min": None,
        "training_days_per_week": None,
        "wearable_source": "manual",
        "notes": "",
        "updated_at": None,
    }
    has_baseline = any(
        profile.get(k) is not None
        for k in ("protein_target_g", "carbs_target_g", "hrv_baseline_ms", "sleep_target_h", "quiet_time_target_min", "read_target_min", "relax_target_min")
    )
    lrow = c.execute("SELECT * FROM personal_wellness_logs WHERE log_date=?", (today_str,)).fetchone()
    today_log = dict(lrow) if lrow else None
    hist = [dict(r) for r in c.execute("SELECT * FROM personal_wellness_logs ORDER BY log_date DESC LIMIT 7").fetchall()]
    rems_raw = [dict(r) for r in c.execute("SELECT * FROM personal_wellness_reminders WHERE enabled=1 ORDER BY time_hhmm ASC, created_at DESC").fetchall()]
    c.close()
    for r in rems_raw:
        r["done_today"] = str(r.get("last_done_date") or "") == today_str
    readiness = _compute_readiness(today_log, profile)
    training = get_training_intelligence(today_str=today_str, readiness=readiness, profile=profile, db_path=db_path)
    return {
        "ok": True,
        "date": today_str,
        "has_baseline": has_baseline,
        "profile": profile,
        "today": today_log,
        "readiness": readiness,
        "reminders": rems_raw,
        "history_7d": hist,
        "training": training,
        "wearables": get_wearables_status(),
    }


# ── 9. Unified Space Overview + Walk-and-Talk Intake ─────────────────────────

def get_space_overview(space: str = "all", db_path: str | None = None) -> dict[str, Any]:
    sp = (space or "all").strip().lower()
    personal = get_personal_space(db_path=db_path)
    personal["wellness"] = get_wellness_overview(db_path=db_path)
    gatekeeper = get_email_gatekeeper_summary(db_path=db_path)
    prep = build_meeting_prep(db_path=db_path)
    memories = recall(space=sp, limit=15, db_path=db_path)
    browser = list_browser_tasks(db_path=db_path)
    return {
        "ok": True,
        "active_space": sp,
        "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "personal": personal,
        "email_gatekeeper": gatekeeper,
        "meeting_prep": prep,
        "memories": memories,
        "browser_tasks": browser,
    }


def handle_walk_and_talk(
    transcript_text: str,
    channel: str = "telegram_voice",
    space: str = "all",
    lang: str = "es",
    db_path: str | None = None,
) -> dict[str, Any]:
    """Handle mobile voice-note or chat executive commands with memory + personal/business routing."""
    txt = (transcript_text or "").strip()
    if not txt:
        return {"ok": False, "error": "empty transcript_text"}
    low = txt.lower()

    # 1. Explicit memory command ("recuerda que...", "remember that...")
    if re.search(r"^(?:por favor\s+|please\s+)?(recuerda\s+que|remember\s+that|memoriza|guarda\s+en\s+memoria)\b", low):
        sp = "personal" if any(k in low for k in ("personal", "familia", "doctor", "cafe", "café", "gym", "casa", "esposa", "hijo", "wife", "mom", "birthday", "cumpleaños")) else (space if space != "all" else "business")
        m = remember(txt, space=sp, category="preference", provenance="stated", db_path=db_path)
        return {"ok": True, "action": "memory_saved", "space": sp, "memory": m, "reply": f"🧠 Guardado en memoria ({sp}): «{txt}»."}

    # 1b. Memory recall ("qué recuerdas", "what do you remember")
    if re.search(r"\b(qu[eé]\s+recuerdas|what\s+do\s+you\s+remember|consultar?\s+memoria|mi\s+memoria)\b", low):
        items = recall(space=space, limit=8, db_path=db_path)
        if not items:
            return {"ok": True, "action": "memory_recalled", "items": [], "reply": "🧠 Aún no hay recuerdos guardados en ese espacio."}
        bullets = " · ".join(f"[{x['space']}] {x['content']}" for x in items[:5])
        return {"ok": True, "action": "memory_recalled", "items": items, "reply": f"🧠 Memoria activa ({len(items)}): {bullets}"}

    # 2. Conflict-aware timeblocking ("organiza mi día", "timeblock")
    if re.search(r"\b(timeblock|bloques\s+libres|organiza\s+mi\s+d[ií]a|schedule\s+my\s+day)\b", low):
        tb = conflict_aware_timeblock(space=space, apply=True, db_path=db_path)
        return {"ok": True, "action": "timeblocked", **tb, "reply": f"📅 Agendé {tb['scheduled_count']} bloques libres sin conflictos para {tb['date']}."}

    # 3. Pre-meeting dossier ("prepárame para la reunión", "meeting prep")
    if re.search(r"\b(prep[aá]rame|meeting\s+prep|dossier|pr[oó]xima\s+reuni[oó]n)\b", low):
        prep = build_meeting_prep(db_path=db_path)
        return {"ok": True, "action": "meeting_prep", **prep, "reply": f"📋 Preparé {prep['count']} dossiers de reuniones próximas con correos, tareas y memoria vinculada."}

    # 4. Personal task ("tarea personal: ...")
    if space == "personal" or re.search(r"\b(tarea\s+personal|personal\s+task|vida\s+privada)\b", low):
        clean_t = re.sub(r"^(?:tarea\s+personal|personal\s+task)[:\-\s]*", "", txt, flags=re.I).strip()
        pt = add_personal_task(clean_t or txt, db_path=db_path)
        return {"ok": True, "action": "personal_task_added", "task": pt, "reply": f"🏡 Tarea personal guardada: «{pt['title']}»."}

    # 5. Browser portal automation queue ("portal https://... para ...")
    m_url = re.search(r"(https?://[^\s]+)", txt)
    if m_url and re.search(r"\b(portal|navegador|browser|descarga|download|revisa|automatiza)\b", low):
        bt = queue_browser_task(portal_url=m_url.group(1), goal=txt, space=(space if space != "all" else "business"), db_path=db_path)
        return {"ok": True, "action": "browser_task_queued", "browser_task": bt, "reply": f"🌐 Tarea de portal en cola de aprobación (#{bt['id']}): {bt['portal_url']}."}

    # 6. Delegate to Spark unified live turn
    import spark_followup_engine
    return spark_followup_engine.handle_live_turn(txt, channel=channel, lang=lang)


# ═══════════════════════════════════════════════════════════════════════════════
# WEARABLES LIVE SYNC (Oura Ring API v2 + Garmin Connect CSV Import)
# ═══════════════════════════════════════════════════════════════════════════════

WEARABLES_SECRET_FILE = os.path.join(ROOT, "data", "wellness_wearables.secret.json")


def _load_wearables_secret() -> dict[str, Any]:
    cfg = {
        "oura_token": os.environ.get("OURA_PERSONAL_ACCESS_TOKEN", "").strip(),
        "garmin_email": os.environ.get("GARMIN_EMAIL", "").strip(),
        "trainingpeaks_ical_url": os.environ.get("TRAININGPEAKS_ICAL_URL", "").strip(),
        "garmin_ical_url": os.environ.get("GARMIN_ICAL_URL", "").strip(),
        "last_oura_sync": "",
        "last_garmin_import": "",
        "last_garmin_activities_import": "",
        "last_trainingpeaks_sync": "",
        "last_trainingpeaks_csv_import": "",
    }
    if os.path.isfile(WEARABLES_SECRET_FILE):
        try:
            saved = json.loads(open(WEARABLES_SECRET_FILE, encoding="utf-8").read())
            for k in tuple(cfg.keys()):
                if saved.get(k):
                    cfg[k] = str(saved[k]).strip()
        except Exception:
            pass
    return cfg


def _save_wearables_secret(updates: dict[str, Any]) -> dict[str, Any]:
    cfg = _load_wearables_secret()
    for k, v in updates.items():
        if v is not None:
            cfg[k] = str(v).strip()
    os.makedirs(os.path.dirname(WEARABLES_SECRET_FILE), exist_ok=True)
    with open(WEARABLES_SECRET_FILE, "w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=2, ensure_ascii=False)
    return cfg


def get_wearables_status() -> dict[str, Any]:
    cfg = _load_wearables_secret()
    tok = cfg.get("oura_token", "")
    tp_url = cfg.get("trainingpeaks_ical_url", "")
    gm_url = cfg.get("garmin_ical_url", "")
    tp_conn = bool(tp_url or cfg.get("last_trainingpeaks_sync") or cfg.get("last_trainingpeaks_csv_import"))
    gm_conn = bool(gm_url or cfg.get("last_garmin_import") or cfg.get("last_garmin_activities_import"))
    return {
        "ok": True,
        "oura_connected": bool(tok),
        "oura_token_preview": (tok[:4] + "..." + tok[-4:]) if len(tok) > 10 else ("***" if tok else ""),
        "last_oura_sync": cfg.get("last_oura_sync", ""),
        "garmin_connected": gm_conn,
        "garmin_ical_configured": bool(gm_url),
        "garmin_email": cfg.get("garmin_email", ""),
        "last_garmin_import": cfg.get("last_garmin_import", ""),
        "last_garmin_activities_import": cfg.get("last_garmin_activities_import", ""),
        "trainingpeaks_connected": tp_conn,
        "trainingpeaks_ical_configured": bool(tp_url),
        "last_trainingpeaks_sync": cfg.get("last_trainingpeaks_sync", ""),
        "last_trainingpeaks_csv_import": cfg.get("last_trainingpeaks_csv_import", ""),
    }


def sync_oura_live(oura_token: str = "", days: int = 3, db_path: str | None = None) -> dict[str, Any]:
    """Save optional Oura Personal Access Token and pull real Sleep, HRV, and Readiness via Oura API v2."""
    import urllib.request
    import urllib.error

    cfg = _load_wearables_secret()
    tok = (oura_token or "").strip() or cfg.get("oura_token", "")
    if not tok:
        return {
            "ok": False,
            "error": "Pega tu Oura Personal Access Token (desde cloud.ouraring.com/personal-access-tokens) para sincronizar Oura en vivo.",
        }
    if oura_token and oura_token.strip():
        _save_wearables_secret({"oura_token": tok})
        save_wellness_profile({"wearable_source": "oura"}, db_path=db_path)

    end_d = datetime.utcnow().date()
    start_d = end_d - timedelta(days=max(1, min(int(days or 3), 14)))
    qs = f"start_date={start_d.isoformat()}&end_date={end_d.isoformat()}"

    def _oura_get(endpoint: str) -> list[dict[str, Any]]:
        req = urllib.request.Request(
            f"https://api.ouraring.com/v2/usercollection/{endpoint}?{qs}",
            headers={"Authorization": f"Bearer {tok}", "Accept": "application/json"},
        )
        with urllib.request.urlopen(req, timeout=12) as resp:
            return json.loads(resp.read().decode("utf-8", errors="replace")).get("data") or []

    try:
        readiness_rows = _oura_get("daily_readiness")
        sleep_daily_rows = _oura_get("daily_sleep")
        sleep_detail_rows = _oura_get("sleep")
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")[:200]
        return {"ok": False, "http_status": exc.code, "error": f"Oura API rechazó el token ({exc.code}): {body}"}
    except Exception as exc:
        return {"ok": False, "error": f"No se pudo conectar a Oura API v2: {exc}"}

    by_day: dict[str, dict[str, Any]] = {}
    for r in readiness_rows:
        day = str(r.get("day") or "")
        if day:
            by_day.setdefault(day, {})["readiness"] = r.get("score")
    for s in sleep_daily_rows:
        day = str(s.get("day") or "")
        if day:
            by_day.setdefault(day, {})["sleep_score"] = s.get("score")
    for s in sleep_detail_rows:
        day = str(s.get("day") or "")
        if not day:
            continue
        ent = by_day.setdefault(day, {})
        dur_sec = s.get("total_sleep_duration")
        if dur_sec and (ent.get("sleep_hours") or 0) < (float(dur_sec) / 3600.0):
            ent["sleep_hours"] = round(float(dur_sec) / 3600.0, 2)
        avg_hrv = s.get("average_hrv")
        if avg_hrv:
            ent["hrv_ms"] = round(float(avg_hrv), 1)

    synced = 0
    for day, vals in sorted(by_day.items()):
        payload: dict[str, Any] = {"log_date": day, "notes": "Sincronizado en vivo desde Oura Ring API v2"}
        if vals.get("sleep_hours") is not None:
            payload["sleep_hours"] = vals["sleep_hours"]
        if vals.get("sleep_score") is not None:
            sc_raw = float(vals["sleep_score"])
            payload["sleep_quality"] = max(1, min(10, int(round(sc_raw / 10.0)))) if sc_raw > 10 else max(1, min(10, int(round(sc_raw))))
        if vals.get("hrv_ms") is not None:
            payload["hrv_ms"] = vals["hrv_ms"]
        if len(payload) > 2:
            log_wellness_day(payload, db_path=db_path)
            synced += 1

    now_iso = datetime.utcnow().isoformat(timespec="seconds") + "Z"
    _save_wearables_secret({"last_oura_sync": now_iso})
    return {
        "ok": True,
        "provider": "oura",
        "days_synced": synced,
        "last_oura_sync": now_iso,
        "wellness": get_wellness_overview(db_path=db_path),
    }


def _normalize_sport(raw_sport: str = "", title: str = "") -> str:
    txt = f"{raw_sport or ''} {title or ''}".strip().lower()
    if re.search(r"\b(day\s*off|rest\s*day|descanso|libre)\b", txt):
        return "Rest"
    if re.search(r"\b(triathlon|triatl[oó]n|brick|multisport)\b", txt):
        return "Triathlon"
    if re.search(r"\b(bike|biking|cycling|ciclismo|bicicleta|mtb|gravel|spin|zwift|rodillo|ruta)\b", txt):
        return "Bike"
    if re.search(r"\b(run|running|treadmill|trail|carrera|correr|trote|5k|10k|21k|marat[oó]n)\b", txt):
        return "Run"
    if re.search(r"\b(swim|swimming|open\s*water|pool|nataci[oó]n|piscina|aguas\s*abiertas)\b", txt):
        return "Swim"
    if re.search(r"\b(strength|weights?|gym|fuerza|pesas|crossfit|core|functional|acondicionamiento)\b", txt):
        return "Strength"
    if re.search(r"\b(yoga|pilates|mobility|stretch|estiramiento|movilidad)\b", txt):
        return "Mobility"
    if re.search(r"\b(walk|walking|hike|hiking|caminata|senderismo)\b", txt):
        return "Walk/Hike"
    clean = (raw_sport or "").strip().title()
    return clean[:32] if clean else "Training"


def _parse_duration_to_minutes(raw: str) -> float | None:
    s = (raw or "").strip()
    if not s or s in ("--", "null", "n/a", "0", "0:00", "00:00:00"):
        return None
    m_hms = re.match(r"^(\d{1,3}):(\d{2})(?::(\d{2})(?:\.\d+)?)?$", s)
    if m_hms:
        hh = float(m_hms.group(1))
        mm = float(m_hms.group(2))
        ss = float(m_hms.group(3) or 0)
        # Note: Garmin short intervals sometimes format MM:SS.s when 2 parts; standard Activities.csv uses HH:MM:SS
        if m_hms.group(3) is not None:
            return round(hh * 60.0 + mm + ss / 60.0, 1)
        return round(hh * 60.0 + mm, 1)
    m_hm = re.search(r"(?:(\d+(?:\.\d+)?)\s*h(?:rs?|oras?)?)?\s*(?:(\d+(?:\.\d+)?)\s*m(?:in(?:s|utos?)?)?)?", s, flags=re.I)
    if m_hm and (m_hm.group(1) or m_hm.group(2)) and re.search(r"[hm]", s, flags=re.I):
        hh = float(m_hm.group(1) or 0)
        mm = float(m_hm.group(2) or 0)
        tot = round(hh * 60.0 + mm, 1)
        return tot if tot > 0 else None
    try:
        num = float(re.sub(r"[^\d.]", "", s))
        return round(num, 1) if num > 0 else None
    except Exception:
        return None


def _parse_any_date(raw: str) -> tuple[str, str]:
    """Extract (YYYY-MM-DD, HH:MM) from ISO, US MM/DD/YYYY, or iCal DTSTART strings."""
    s = (raw or "").strip()
    hhmm = ""
    m_time = re.search(r"[T\s](\d{1,2}):(\d{2})", s)
    if m_time:
        hhmm = f"{int(m_time.group(1)):02d}:{int(m_time.group(2)):02d}"
    m_iso = re.search(r"(\d{4})-(\d{2})-(\d{2})", s)
    if m_iso:
        return f"{m_iso.group(1)}-{m_iso.group(2)}-{m_iso.group(3)}", hhmm
    m_ical = re.search(r"(\d{4})(\d{2})(\d{2})(?:T(\d{2})(\d{2}))?", s)
    if m_ical:
        if m_ical.group(4) and m_ical.group(5):
            hhmm = f"{m_ical.group(4)}:{m_ical.group(5)}"
        return f"{m_ical.group(1)}-{m_ical.group(2)}-{m_ical.group(3)}", hhmm
    m_us = re.search(r"(\d{1,2})/(\d{1,2})/(\d{4})", s)
    if m_us:
        p1, p2, yr = int(m_us.group(1)), int(m_us.group(2)), m_us.group(3)
        if p1 > 12:
            return f"{yr}-{p2:02d}-{p1:02d}", hhmm
        return f"{yr}-{p1:02d}-{p2:02d}", hhmm
    return "", hhmm


def _safe_float(raw: Any, max_val: float = 100000.0) -> float | None:
    if raw is None:
        return None
    s = str(raw).strip().replace(",", "")
    if not s or s.lower() in ("--", "null", "none", "n/a", "nan"):
        return None
    m = re.search(r"-?\d+(?:\.\d+)?", s)
    if not m:
        return None
    try:
        v = float(m.group(0))
        if v < 0 or v > max_val or v != v:
            return None
        return round(v, 2)
    except Exception:
        return None


def upsert_training_workout(payload: dict[str, Any], db_path: str | None = None) -> dict[str, Any]:
    """Create or update a planned or completed workout (manual, TrainingPeaks, or Garmin)."""
    import hashlib

    if not isinstance(payload, dict):
        return {"ok": False, "error": "invalid_payload"}
    w_date, start_t = _parse_any_date(str(payload.get("workout_date") or payload.get("date") or ""))
    if not w_date:
        w_date = (datetime.utcnow() - timedelta(hours=5)).date().isoformat()
    if payload.get("start_time"):
        start_t = str(payload.get("start_time")).strip()[:5]
    raw_title = str(payload.get("title") or "").strip()
    sport = _normalize_sport(str(payload.get("sport") or ""), raw_title)
    title = (raw_title or f"Sesión de {sport}")[:180]
    status = str(payload.get("status") or "planned").strip().lower()
    if status not in ("planned", "completed", "skipped"):
        status = "planned"
    source = str(payload.get("source") or "manual").strip().lower()[:40]

    wid = str(payload.get("id") or "").strip()
    if not wid:
        sig = f"{source}:{w_date}:{sport}:{title.lower()}"
        wid = "TRW-" + hashlib.sha1(sig.encode("utf-8")).hexdigest()[:12]

    p_dur = _safe_float(payload.get("planned_duration_min"), 1440.0)
    a_dur = _safe_float(payload.get("actual_duration_min"), 1440.0)
    dist_km = _safe_float(payload.get("distance_km"), 2000.0)
    p_tss = _safe_float(payload.get("planned_tss"), 1500.0)
    a_tss = _safe_float(payload.get("actual_tss"), 1500.0)
    if_val = _safe_float(payload.get("intensity_factor"), 3.0)
    avg_hr = _safe_float(payload.get("avg_hr_bpm"), 260.0)
    max_hr = _safe_float(payload.get("max_hr_bpm"), 260.0)
    avg_pw = _safe_float(payload.get("avg_power_w"), 3000.0)
    kcal = _safe_float(payload.get("calories_kcal"), 25000.0)
    c_notes = str(payload.get("coach_notes") or "").strip()[:1200]
    a_comm = str(payload.get("athlete_comments") or "").strip()[:600]

    c = _con(db_path)
    # Auto-pair: if we are inserting a completed Garmin/TP session and an unpaired planned session exists on same date+sport, merge!
    existing = c.execute("SELECT * FROM personal_training_workouts WHERE id=?", (wid,)).fetchone()
    if not existing and status == "completed" and source in ("garmin_csv", "trainingpeaks_csv", "manual"):
        planned_match = c.execute(
            """SELECT * FROM personal_training_workouts
               WHERE workout_date=? AND sport=? AND status='planned'
               ORDER BY updated_at DESC LIMIT 1""",
            (w_date, sport),
        ).fetchone()
        if planned_match:
            existing = planned_match
            wid = str(planned_match["id"])

    if existing:
        ex = dict(existing)
        # Never downgrade a completed workout back to planned during an iCal re-sync
        if ex.get("status") == "completed" and status == "planned" and source.endswith("_ical"):
            status = "completed"
        p_dur = p_dur if p_dur is not None else ex.get("planned_duration_min")
        a_dur = a_dur if a_dur is not None else ex.get("actual_duration_min")
        dist_km = dist_km if dist_km is not None else ex.get("distance_km")
        p_tss = p_tss if p_tss is not None else ex.get("planned_tss")
        a_tss = a_tss if a_tss is not None else ex.get("actual_tss")
        if_val = if_val if if_val is not None else ex.get("intensity_factor")
        avg_hr = avg_hr if avg_hr is not None else ex.get("avg_hr_bpm")
        max_hr = max_hr if max_hr is not None else ex.get("max_hr_bpm")
        avg_pw = avg_pw if avg_pw is not None else ex.get("avg_power_w")
        kcal = kcal if kcal is not None else ex.get("calories_kcal")
        c_notes = c_notes or str(ex.get("coach_notes") or "")
        a_comm = a_comm or str(ex.get("athlete_comments") or "")
        start_t = start_t or str(ex.get("start_time") or "")

    now = time.time()
    c.execute(
        """INSERT INTO personal_training_workouts
           (id, workout_date, start_time, status, source, sport, title,
            planned_duration_min, actual_duration_min, distance_km,
            planned_tss, actual_tss, intensity_factor, avg_hr_bpm, max_hr_bpm,
            avg_power_w, calories_kcal, coach_notes, athlete_comments, updated_at)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
           ON CONFLICT(id) DO UPDATE SET
            workout_date=excluded.workout_date,
            start_time=excluded.start_time,
            status=excluded.status,
            source=excluded.source,
            sport=excluded.sport,
            title=excluded.title,
            planned_duration_min=excluded.planned_duration_min,
            actual_duration_min=excluded.actual_duration_min,
            distance_km=excluded.distance_km,
            planned_tss=excluded.planned_tss,
            actual_tss=excluded.actual_tss,
            intensity_factor=excluded.intensity_factor,
            avg_hr_bpm=excluded.avg_hr_bpm,
            max_hr_bpm=excluded.max_hr_bpm,
            avg_power_w=excluded.avg_power_w,
            calories_kcal=excluded.calories_kcal,
            coach_notes=excluded.coach_notes,
            athlete_comments=excluded.athlete_comments,
            updated_at=excluded.updated_at""",
        (
            wid, w_date, start_t, status, source, sport, title,
            p_dur, a_dur, dist_km, p_tss, a_tss, if_val, avg_hr, max_hr,
            avg_pw, kcal, c_notes, a_comm, now,
        ),
    )
    c.commit()
    c.close()
    return {"ok": True, "id": wid, "workout_date": w_date, "status": status, "sport": sport, "title": title}


def complete_training_workout(
    workout_id: str,
    actual_duration_min: float | None = None,
    actual_tss: float | None = None,
    distance_km: float | None = None,
    db_path: str | None = None,
) -> dict[str, Any]:
    wid = (workout_id or "").strip()
    if not wid:
        return {"ok": False, "error": "id_required"}
    c = _con(db_path)
    row = c.execute("SELECT * FROM personal_training_workouts WHERE id=?", (wid,)).fetchone()
    if not row:
        c.close()
        return {"ok": False, "error": "workout_not_found"}
    ex = dict(row)
    new_st = "planned" if ex.get("status") == "completed" and actual_duration_min is None else "completed"
    a_dur = actual_duration_min if actual_duration_min is not None else (ex.get("actual_duration_min") or ex.get("planned_duration_min"))
    a_tss = actual_tss if actual_tss is not None else (ex.get("actual_tss") or ex.get("planned_tss"))
    dist = distance_km if distance_km is not None else ex.get("distance_km")
    c.execute(
        """UPDATE personal_training_workouts
           SET status=?, actual_duration_min=?, actual_tss=?, distance_km=?, updated_at=?
           WHERE id=?""",
        (new_st, a_dur if new_st == "completed" else None, a_tss if new_st == "completed" else None, dist, time.time(), wid),
    )
    c.commit()
    c.close()
    return {"ok": True, "id": wid, "status": new_st}


def delete_training_workout(workout_id: str, db_path: str | None = None) -> dict[str, Any]:
    wid = (workout_id or "").strip()
    if not wid:
        return {"ok": False, "error": "id_required"}
    c = _con(db_path)
    cur = c.execute("DELETE FROM personal_training_workouts WHERE id=?", (wid,))
    c.commit()
    c.close()
    return {"ok": cur.rowcount > 0, "id": wid}


def sync_training_ical(
    ical_url: str = "",
    provider: str = "trainingpeaks",
    db_path: str | None = None,
) -> dict[str, Any]:
    """Fetch & parse live TrainingPeaks (webcal:// or https://) or Garmin Calendar iCal feed into personal_training_workouts."""
    import hashlib
    import ipaddress
    import socket
    import urllib.parse
    import urllib.request

    prov = "garmin" if str(provider or "").strip().lower() == "garmin" else "trainingpeaks"
    sec_key = "garmin_ical_url" if prov == "garmin" else "trainingpeaks_ical_url"
    sync_key = "last_garmin_activities_import" if prov == "garmin" else "last_trainingpeaks_sync"
    cfg = _load_wearables_secret()
    raw_url = (ical_url or "").strip() or cfg.get(sec_key, "")
    if not raw_url:
        return {
            "ok": False,
            "error": "Pega tu enlace Calendar Sync (webcal:// o https://) de TrainingPeaks o Garmin Connect.",
        }
    norm_url = re.sub(r"^webcals?://", "https://", raw_url, flags=re.I)
    parsed = urllib.parse.urlparse(norm_url)
    if parsed.scheme not in ("https", "http") or not parsed.hostname:
        return {"ok": False, "error": "URL iCal inválida (debe iniciar con webcal:// o https://)."}
    host_low = parsed.hostname.lower()
    if host_low in ("localhost", "0.0.0.0") or host_low.endswith(".local"):
        return {"ok": False, "error": "Host local no permitido por seguridad."}
    try:
        for info in socket.getaddrinfo(parsed.hostname, None):
            ip_obj = ipaddress.ip_address(info[4][0])
            if ip_obj.is_private or ip_obj.is_loopback or ip_obj.is_link_local:
                return {"ok": False, "error": "IP privada bloqueada por seguridad."}
    except Exception as exc:
        return {"ok": False, "error": f"No se pudo resolver el servidor del calendario: {exc}"}

    req = urllib.request.Request(
        norm_url,
        headers={"User-Agent": "LaJefatura-ElJefesito-TrainingSync/2.0", "Accept": "text/calendar,text/plain,*/*"},
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            ics_raw = resp.read().decode("utf-8", errors="replace")
    except Exception as exc:
        return {"ok": False, "error": f"No se pudo descargar el calendario iCal de {prov.title()}: {exc}"}

    if "BEGIN:VCALENDAR" not in ics_raw:
        return {"ok": False, "error": "El enlace no devolvió un archivo iCal (.ics) válido."}

    if ical_url and ical_url.strip():
        _save_wearables_secret({sec_key: norm_url})
        cur_src = (get_wellness_overview(db_path=db_path).get("profile") or {}).get("wearable_source") or "manual"
        new_src = "garmin_trainingpeaks" if cur_src in ("garmin", "trainingpeaks", "garmin_trainingpeaks") and cur_src != prov else prov
        if new_src in _WEARABLE_SOURCES:
            save_wellness_profile({"wearable_source": new_src}, db_path=db_path)

    # Unfold RFC-5545 folded lines
    unfolded = re.sub(r"\r?\n[ \t]", "", ics_raw)
    blocks = re.findall(r"BEGIN:VEVENT(.*?)END:VEVENT", unfolded, flags=re.S)
    count = 0
    for blk in blocks:
        fields: dict[str, str] = {}
        for ln in blk.splitlines():
            if ":" not in ln:
                continue
            k_part, v_part = ln.split(":", 1)
            k_base = k_part.split(";", 1)[0].strip().upper()
            if k_base in ("UID", "SUMMARY", "DESCRIPTION", "DTSTART", "DTEND"):
                fields[k_base] = v_part.strip()
        summary = (
            fields.get("SUMMARY", "")
            .replace("\\n", " ")
            .replace("\\,", ",")
            .replace("\\;", ";")
            .strip()
        )
        desc = (
            fields.get("DESCRIPTION", "")
            .replace("\\n", "\n")
            .replace("\\,", ",")
            .replace("\\;", ";")
            .strip()
        )
        dt_start = fields.get("DTSTART", "")
        if not summary or not dt_start:
            continue
        w_date, start_t = _parse_any_date(dt_start)
        if not w_date:
            continue
        sport_raw = ""
        clean_title = summary
        if ":" in summary:
            maybe_sp, rest = summary.split(":", 1)
            if len(maybe_sp.strip()) <= 24:
                sport_raw = maybe_sp.strip()
                clean_title = rest.strip() or summary
        sport = _normalize_sport(sport_raw, summary)
        p_dur = _parse_duration_to_minutes(summary) or _parse_duration_to_minutes(desc)
        m_tss = re.search(r"(\d+(?:\.\d+)?)\s*tss|tss\s*[:=]?\s*(\d+(?:\.\d+)?)", f"{summary}\n{desc}", flags=re.I)
        p_tss = float(m_tss.group(1) or m_tss.group(2)) if m_tss else None
        m_if = re.search(r"\bIF\s*[:=]\s*(\d\.\d+)", f"{summary}\n{desc}")
        if_val = float(m_if.group(1)) if m_if else None
        m_km = re.search(r"(\d+(?:\.\d+)?)\s*km\b", f"{summary}\n{desc}", flags=re.I)
        dist_km = float(m_km.group(1)) if m_km else None

        uid_raw = fields.get("UID") or f"{prov}:{w_date}:{summary}"
        wid = "TRW-" + hashlib.sha1(f"{prov}:{uid_raw}".encode("utf-8")).hexdigest()[:12]
        upsert_training_workout(
            {
                "id": wid,
                "workout_date": w_date,
                "start_time": start_t,
                "status": "planned",
                "source": f"{prov}_ical",
                "sport": sport,
                "title": clean_title,
                "planned_duration_min": p_dur,
                "distance_km": dist_km,
                "planned_tss": p_tss,
                "intensity_factor": if_val,
                "coach_notes": desc[:1100],
            },
            db_path=db_path,
        )
        count += 1

    now_iso = datetime.utcnow().isoformat(timespec="seconds") + "Z"
    _save_wearables_secret({sync_key: now_iso})
    return {
        "ok": True,
        "provider": prov,
        "workouts_synced": count,
        "synced_at": now_iso,
        "wellness": get_wellness_overview(db_path=db_path),
    }


def import_trainingpeaks_csv(csv_text: str, db_path: str | None = None) -> dict[str, Any]:
    """Import TrainingPeaks Workout Summary CSV (both Planned & Completed workouts with TSS, IF, HR, Power & Coach Notes)."""
    import csv
    import io

    txt = (csv_text or "").lstrip("\ufeff").strip()
    if not txt:
        return {"ok": False, "error": "Sube el archivo CSV exportado desde TrainingPeaks (Settings → Export Data → Workout Summary)."}
    reader = csv.DictReader(io.StringIO(txt))
    planned_cnt = 0
    completed_cnt = 0
    for row in reader:
        low = {re.sub(r"[^a-z0-9]", "", str(k or "").lower()): str(v or "").strip() for k, v in row.items()}
        day_raw = low.get("workoutday") or low.get("date") or low.get("fecha") or low.get("day") or ""
        w_date, start_t = _parse_any_date(day_raw)
        if not w_date:
            continue
        if low.get("time") or low.get("starttime"):
            _, t_override = _parse_any_date("2026-01-01 " + (low.get("time") or low.get("starttime") or ""))
            if t_override:
                start_t = t_override
        sport_raw = low.get("workouttype") or low.get("sport") or low.get("type") or ""
        title_raw = low.get("title") or low.get("workoutname") or sport_raw or "Entrenamiento TrainingPeaks"
        sport = _normalize_sport(sport_raw, title_raw)

        # TrainingPeaks exports PlannedDuration and TotalTimeInHours in decimal hours
        p_hrs = _safe_float(low.get("plannedduration"), 48.0)
        a_hrs = _safe_float(low.get("totaltimeinhours") or low.get("actualduration"), 48.0)
        p_dur = round(p_hrs * 60.0, 1) if p_hrs is not None else _parse_duration_to_minutes(low.get("plannedtime") or "")
        a_dur = round(a_hrs * 60.0, 1) if a_hrs is not None else _parse_duration_to_minutes(low.get("actualtime") or "")

        dist_m = _safe_float(low.get("distanceinmeters") or low.get("planneddistanceinmeters"), 1_000_000.0)
        dist_km = round(dist_m / 1000.0, 2) if dist_m is not None and dist_m > 0 else _safe_float(low.get("distancekm") or low.get("distance"), 2000.0)

        p_tss = _safe_float(low.get("plannedtss"), 1500.0)
        a_tss = _safe_float(low.get("tss") or low.get("actualtss"), 1500.0)
        if_val = _safe_float(low.get("if") or low.get("plannedif") or low.get("intensityfactor"), 3.0)
        avg_hr = _safe_float(low.get("heartrateaverage") or low.get("avghr"), 260.0)
        max_hr = _safe_float(low.get("heartratemax") or low.get("maxhr"), 260.0)
        avg_pw = _safe_float(low.get("poweraverage") or low.get("avgpower"), 3000.0)
        kcal = _safe_float(low.get("energy") or low.get("calories"), 25000.0)

        desc_parts = [p for p in (low.get("workoutdescription"), low.get("coachcomments")) if p]
        coach_notes = " | ".join(desc_parts)[:1100]
        ath_comm = (low.get("athletecomments") or "")[:600]

        is_done = bool((a_dur and a_dur > 0) or (a_tss and a_tss > 0) or (avg_hr and avg_hr > 0))
        st = "completed" if is_done else "planned"
        upsert_training_workout(
            {
                "workout_date": w_date,
                "start_time": start_t,
                "status": st,
                "source": "trainingpeaks_csv",
                "sport": sport,
                "title": title_raw,
                "planned_duration_min": p_dur,
                "actual_duration_min": a_dur if is_done else None,
                "distance_km": dist_km,
                "planned_tss": p_tss,
                "actual_tss": a_tss if is_done else None,
                "intensity_factor": if_val,
                "avg_hr_bpm": avg_hr,
                "max_hr_bpm": max_hr,
                "avg_power_w": avg_pw,
                "calories_kcal": kcal,
                "coach_notes": coach_notes,
                "athlete_comments": ath_comm,
            },
            db_path=db_path,
        )
        if is_done:
            completed_cnt += 1
        else:
            planned_cnt += 1

    total = planned_cnt + completed_cnt
    if total > 0:
        now_iso = datetime.utcnow().isoformat(timespec="seconds") + "Z"
        _save_wearables_secret({"last_trainingpeaks_csv_import": now_iso})
        cur_src = (get_wellness_overview(db_path=db_path).get("profile") or {}).get("wearable_source") or "manual"
        new_src = "garmin_trainingpeaks" if cur_src in ("garmin", "garmin_trainingpeaks") else "trainingpeaks"
        save_wellness_profile({"wearable_source": new_src}, db_path=db_path)
    return {
        "ok": total > 0,
        "provider": "trainingpeaks",
        "total_imported": total,
        "planned_imported": planned_cnt,
        "completed_imported": completed_cnt,
        "error": "" if total > 0 else "No se detectaron columnas de TrainingPeaks (ej. WorkoutDay, WorkoutType, Title, PlannedDuration, TotalTimeInHours, TSS).",
        "wellness": get_wellness_overview(db_path=db_path),
    }


def get_training_intelligence(
    today_str: str | None = None,
    readiness: dict[str, Any] | None = None,
    profile: dict[str, Any] | None = None,
    db_path: str | None = None,
) -> dict[str, Any]:
    """Compute completed vs planned Garmin + TrainingPeaks training intelligence & Readiness crossover."""
    t_str = (today_str or (datetime.utcnow() - timedelta(hours=5)).date().isoformat()).strip()
    try:
        t_dt = datetime.strptime(t_str, "%Y-%m-%d").date()
    except Exception:
        t_dt = datetime.utcnow().date()
        t_str = t_dt.isoformat()
    past_7_str = (t_dt - timedelta(days=6)).isoformat()
    next_7_str = (t_dt + timedelta(days=7)).isoformat()

    c = _con(db_path)
    today_rows = [dict(r) for r in c.execute(
        "SELECT * FROM personal_training_workouts WHERE workout_date=? ORDER BY CASE status WHEN 'planned' THEN 0 ELSE 1 END, start_time ASC",
        (t_str,),
    ).fetchall()]
    upcoming_rows = [dict(r) for r in c.execute(
        "SELECT * FROM personal_training_workouts WHERE workout_date>=? AND workout_date<=? AND status='planned' ORDER BY workout_date ASC, start_time ASC LIMIT 16",
        (t_str, next_7_str),
    ).fetchall()]
    recent_completed = [dict(r) for r in c.execute(
        "SELECT * FROM personal_training_workouts WHERE status='completed' ORDER BY workout_date DESC, updated_at DESC LIMIT 14",
    ).fetchall()]
    window_7d = [dict(r) for r in c.execute(
        "SELECT * FROM personal_training_workouts WHERE workout_date>=? AND workout_date<=?",
        (past_7_str, t_str),
    ).fetchall()]
    c.close()

    comp_7d = [w for w in window_7d if w.get("status") == "completed" and w.get("sport") != "Rest"]
    plan_window_7d = [w for w in window_7d if w.get("sport") != "Rest" and (w.get("planned_duration_min") or w.get("status") == "planned")]
    comp_min = round(sum(float(w.get("actual_duration_min") or w.get("planned_duration_min") or 0.0) for w in comp_7d), 1)
    plan_min = round(sum(float(w.get("planned_duration_min") or w.get("actual_duration_min") or 0.0) for w in plan_window_7d), 1)
    dist_7d = round(sum(float(w.get("distance_km") or 0.0) for w in comp_7d), 1)
    tss_7d = round(sum(float(w.get("actual_tss") or w.get("planned_tss") or 0.0) for w in comp_7d), 1)
    plan_tss_7d = round(sum(float(w.get("planned_tss") or 0.0) for w in plan_window_7d), 1)
    hrs_list = [float(w["avg_hr_bpm"]) for w in comp_7d if w.get("avg_hr_bpm")]
    avg_hr_7d = int(round(sum(hrs_list) / len(hrs_list))) if hrs_list else None

    sports_bk: dict[str, int] = {}
    for w in comp_7d:
        sp = str(w.get("sport") or "Training")
        sports_bk[sp] = sports_bk.get(sp, 0) + 1

    if plan_min > 0:
        compliance_pct: int | None = int(round((comp_min / plan_min) * 100.0))
    elif len(plan_window_7d) > 0:
        compliance_pct = int(round((len(comp_7d) / len(plan_window_7d)) * 100.0))
    else:
        compliance_pct = None

    # Executive Readiness x Today's Planned Workout Recommendation
    r_score = (readiness or {}).get("score")
    today_active = [w for w in today_rows if w.get("sport") != "Rest"]
    today_pending = [w for w in today_active if w.get("status") != "completed"]
    today_done = [w for w in today_active if w.get("status") == "completed"]
    today_plan_min = sum(float(w.get("planned_duration_min") or w.get("actual_duration_min") or 0.0) for w in today_active)
    today_plan_tss = sum(float(w.get("planned_tss") or w.get("actual_tss") or 0.0) for w in today_active)
    high_load_today = today_plan_min >= 75 or today_plan_tss >= 75

    if not today_rows and not recent_completed and not upcoming_rows:
        coach_brief_es = "Conecta tu enlace iCal o CSV de TrainingPeaks y Garmin para que El Jefesito cruce tu carga realizada, tu plan de la semana y tu Readiness diario."
        decision_band = "setup"
    elif not today_active:
        coach_brief_es = (
            f"Hoy no tienes sesión exigente programada (día de recuperación o libre). Acumulas {len(comp_7d)} sesiones ({round(comp_min/60.0, 1)}h · {int(tss_7d)} TSS) en los últimos 7 días."
        )
        decision_band = "rest"
    elif not today_pending and today_done:
        done_titles = " + ".join(f"{w['sport']} ({w['title']})" for w in today_done[:2])
        rd_note = f" · Readiness {r_score}/100" if r_score is not None else ""
        fuel_done = " Prioriza proteína post-entreno y reposición de carbohidratos." if high_load_today else " Prioriza hidratación y proteína de recuperación."
        coach_brief_es = f"✅ Entrenamiento de hoy cumplido: {done_titles} ({int(today_plan_min)} min{rd_note}).{fuel_done}"
        decision_band = "green"
    else:
        titles_today = " + ".join(f"{w['sport']} ({w['title']})" for w in today_pending[:2])
        fuel_tip = " Día de carga alta: prioriza tu meta completa de carbohidratos e hidratación." if high_load_today else ""
        if r_score is None:
            coach_brief_es = f"Hoy pendiente en tu plan: {titles_today} ({int(today_plan_min)} min). Registra sueño/HRV (Oura o Garmin) para activar el semáforo de intensidad.{fuel_tip}"
            decision_band = "neutral"
        elif r_score >= 80:
            coach_brief_es = f"🟢 Luz verde ({r_score}/100): tu recuperación soporta al 100% la sesión pendiente de hoy ({titles_today}).{fuel_tip}"
            decision_band = "green"
        elif r_score >= 60:
            coach_brief_es = f"🟡 Readiness estable ({r_score}/100): ejecuta {titles_today} respetando zonas prescritas sin sobrepasar vatios/pulso.{fuel_tip}"
            decision_band = "amber"
        else:
            coach_brief_es = f"🟠 Readiness bajo ({r_score}/100): considera reducir intensidad de {titles_today} a Zona 2 regenerativa o acortar volumen 25%."
            decision_band = "caution"

    return {
        "today_workouts": today_rows,
        "upcoming_7d": upcoming_rows,
        "recent_completed": recent_completed,
        "summary_7d": {
            "completed_sessions": len(comp_7d),
            "planned_sessions": len(plan_window_7d),
            "completed_minutes": comp_min,
            "completed_hours": round(comp_min / 60.0, 1),
            "planned_minutes": plan_min,
            "distance_km": dist_7d,
            "tss_completed": tss_7d,
            "tss_planned": plan_tss_7d,
            "avg_hr_bpm": avg_hr_7d,
            "compliance_pct": compliance_pct,
            "sports_breakdown": sports_bk,
        },
        "decision_band": decision_band,
        "coach_brief_es": coach_brief_es,
    }


def import_garmin_csv(csv_text: str, db_path: str | None = None) -> dict[str, Any]:
    """Import Garmin Connect exported CSV: supports BOTH Activities.csv (completed workouts) AND Sleep/HRV summary CSVs."""
    import csv
    import io

    txt = (csv_text or "").lstrip("\ufeff").strip()
    if not txt:
        return {"ok": False, "error": "Pega o sube un archivo CSV exportado desde Garmin Connect (Activities.csv o Sueño/HRV)."}
    reader = csv.DictReader(io.StringIO(txt))
    imported_wellness = 0
    imported_activities = 0

    for row in reader:
        low = {str(k or "").strip().lower(): str(v or "").strip() for k, v in row.items()}
        day_raw = low.get("date") or low.get("fecha") or low.get("calendar date") or low.get("day") or ""
        log_date, start_t = _parse_any_date(day_raw)
        if not log_date:
            log_date = (datetime.utcnow() - timedelta(hours=5)).date().isoformat()

        # Branch A: Garmin Connect Activities.csv (completed workouts)
        act_type = low.get("activity type") or low.get("tipo de actividad") or low.get("deporte") or ""
        if act_type:
            sport = _normalize_sport(act_type, low.get("title") or low.get("título") or "")
            title = (low.get("title") or low.get("título") or act_type).strip()
            dur_min = (
                _parse_duration_to_minutes(low.get("time") or "")
                or _parse_duration_to_minutes(low.get("moving time") or "")
                or _parse_duration_to_minutes(low.get("tiempo") or "")
                or _parse_duration_to_minutes(low.get("elapsed time") or "")
            )
            dist_raw = _safe_float(low.get("distance") or low.get("distancia"), 500000.0)
            # Garmin Swim distance is usually exported in meters/yards (e.g., 2,500) whereas Run/Bike is km/mi
            dist_km = round(dist_raw / 1000.0, 2) if (dist_raw and sport == "Swim" and dist_raw > 50) else dist_raw
            avg_hr = _safe_float(low.get("avg hr") or low.get("frecuencia cardíaca media") or low.get("fc media"), 260.0)
            max_hr = _safe_float(low.get("max hr") or low.get("fc máxima"), 260.0)
            kcal = _safe_float(low.get("calories") or low.get("calorías"), 25000.0)
            avg_pw = _safe_float(
                low.get("avg power") or low.get("normalized power® (np®)") or low.get("normalized power (np)") or low.get("potencia media"),
                3000.0,
            )
            tss_val = _safe_float(
                low.get("training stress score®") or low.get("training stress score") or low.get("tss®") or low.get("tss"),
                1500.0,
            )
            upsert_training_workout(
                {
                    "workout_date": log_date,
                    "start_time": start_t,
                    "status": "completed",
                    "source": "garmin_csv",
                    "sport": sport,
                    "title": title,
                    "actual_duration_min": dur_min,
                    "distance_km": dist_km,
                    "actual_tss": tss_val,
                    "avg_hr_bpm": avg_hr,
                    "max_hr_bpm": max_hr,
                    "avg_power_w": avg_pw,
                    "calories_kcal": kcal,
                },
                db_path=db_path,
            )
            imported_activities += 1
            continue

        # Branch B: Garmin Sleep / HRV / Daily Wellness CSV
        payload: dict[str, Any] = {"log_date": log_date, "notes": "Importado desde Garmin Connect CSV"}
        for k, v in low.items():
            if not v or v in ("--", "n/a", "null"):
                continue
            if ("sleep" in k or "sueño" in k) and ("hour" in k or "dur" in k or "time" in k or "tiempo" in k):
                m_hm = re.search(r"(\d+)\s*h(?:\s*(\d+)\s*m)?", v, flags=re.I)
                m_col = re.search(r"^(\d{1,2}):(\d{2})(?::\d{2})?$", v.strip())
                if m_hm:
                    payload["sleep_hours"] = round(float(m_hm.group(1)) + float(m_hm.group(2) or 0) / 60.0, 2)
                    continue
                if m_col:
                    payload["sleep_hours"] = round(float(m_col.group(1)) + float(m_col.group(2)) / 60.0, 2)
                    continue
            num_m = re.search(r"(\d+(?:\.\d+)?)", v)
            if not num_m:
                continue
            val = float(num_m.group(1))
            if "hrv" in k:
                payload["hrv_ms"] = val
            elif "sleep" in k and ("score" in k or "quality" in k or "calidad" in k):
                payload["sleep_quality"] = max(1, min(10, int(round(val / 10.0)))) if val > 10 else max(1, min(10, int(round(val))))
            elif ("sleep" in k or "sueño" in k) and ("hour" in k or "dur" in k or "time" in k or "tiempo" in k):
                if val > 1440:
                    payload["sleep_hours"] = round(val / 3600.0, 2)
                elif val > 24:
                    payload["sleep_hours"] = round(val / 60.0, 2)
                else:
                    payload["sleep_hours"] = round(val, 2)
        if len(payload) > 2:
            log_wellness_day(payload, db_path=db_path)
            imported_wellness += 1

    total = imported_wellness + imported_activities
    if total:
        now_iso = datetime.utcnow().isoformat(timespec="seconds") + "Z"
        sec_upd: dict[str, Any] = {}
        if imported_wellness:
            sec_upd["last_garmin_import"] = now_iso
        if imported_activities:
            sec_upd["last_garmin_activities_import"] = now_iso
        _save_wearables_secret(sec_upd)
        cur_src = (get_wellness_overview(db_path=db_path).get("profile") or {}).get("wearable_source") or "manual"
        new_src = "garmin_trainingpeaks" if cur_src in ("trainingpeaks", "garmin_trainingpeaks") else "garmin"
        save_wellness_profile({"wearable_source": new_src}, db_path=db_path)
    return {
        "ok": total > 0,
        "provider": "garmin",
        "days_imported": imported_wellness,
        "activities_imported": imported_activities,
        "total_imported": total,
        "error": "" if total > 0 else "No se detectaron columnas de Actividades (Activity Type, Date, Time, Distance, Avg HR) ni Sueño/HRV en el CSV.",
        "wellness": get_wellness_overview(db_path=db_path),
    }
