"""Spark / Dot Real-Time Proactive Follow-Up Engine & Unified Live Assistant.

Provides:
1. 60-second autonomous background sweeper (`start_sweeper`) scanning connected
   environments (Telnyx calls, pending emails, WhatsApp Anti-Ban groups,
   UNITEC leads, CRM untouched quotes, CCTV offline alerts) to idempotently
   populate proactive follow-up cards (`spark_items`) and trigger due reminders.
2. Unified conversational CRUD & environment router (`handle_live_turn`) shared
   by both the 3D Splash Voice Assistant (`ceo-splash-3d.js`) and the docked/
   floating Interactive Chat Workspace (`lajefatura-widget.js`):
   - Add / Schedule / Remind / Fill Calendar automatically
   - Fuzzy Remove / Delete / Cancel / Complete / Undo by natural name or ID
   - Talk directly to Companies, Calls (Telnyx), Texts/WhatsApp, Pending Emails
   - Persist shared conversation turns (`assistant_turns`) so Splash & Chat stay
     in 100% real-time sync.
3. Inline item action API (`handle_item_action`) for 1-click Done / Snooze /
   Remove / Undo / Approve-Send right from chat cards and the Active Queue tab.
"""

from datetime import datetime, timedelta
import json
import os
from pathlib import Path
import re
import sqlite3
import sys
import threading
import time
import unicodedata
import uuid

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
if HERE not in sys.path:
    sys.path.insert(0, HERE)

_DEFAULT_DB = os.path.join(ROOT, "data", "mc.db")
DB = os.environ.get("MC_DB_PATH") or _DEFAULT_DB
os.makedirs(os.path.dirname(DB), exist_ok=True)


def _db_path() -> str:
    if DB != _DEFAULT_DB:
        return DB
    return os.environ.get("MC_DB_PATH") or DB

_SWEEPER_STARTED = False
_SWEEPER_LOCK = threading.Lock()
_SCHEMA_READY = False

SCHEMA = """
CREATE TABLE IF NOT EXISTS spark_items (
    id TEXT PRIMARY KEY,
    fingerprint TEXT UNIQUE,
    kind TEXT NOT NULL,
    company TEXT DEFAULT 'all',
    title TEXT NOT NULL,
    summary TEXT DEFAULT '',
    channel TEXT DEFAULT 'followup',
    target TEXT DEFAULT '',
    draft_text TEXT DEFAULT '',
    due_at TEXT DEFAULT '',
    status TEXT DEFAULT 'pending',
    source TEXT DEFAULT 'spark_auto',
    created_at REAL,
    updated_at REAL
);

CREATE TABLE IF NOT EXISTS assistant_turns (
    id TEXT PRIMARY KEY,
    channel TEXT DEFAULT 'chat',
    role TEXT NOT NULL,
    text TEXT NOT NULL,
    cards_json TEXT DEFAULT '[]',
    lang TEXT DEFAULT 'es',
    created_at REAL
);

CREATE TABLE IF NOT EXISTS reminders (
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    trigger_time TEXT,
    category TEXT DEFAULT 'general',
    company TEXT DEFAULT 'all',
    status TEXT DEFAULT 'active',
    recurrence TEXT DEFAULT 'once',
    created_at REAL
);

CREATE TABLE IF NOT EXISTS followups (
    id TEXT PRIMARY KEY,
    who TEXT NOT NULL,
    what TEXT NOT NULL,
    deadline TEXT,
    company TEXT DEFAULT 'all',
    status TEXT DEFAULT 'pending',
    notes TEXT,
    created_at REAL
);
"""

# Known executive directory for instant voice/chat resolution
KNOWN_CONTACTS = {
    "juan": {"name": "Juan David García (CEO)", "phone": "+17866575441", "email": "juangerenciagarcia@gmail.com"},
    "juan david": {"name": "Juan David García (CEO)", "phone": "+17866575441", "email": "juangerenciagarcia@gmail.com"},
    "jasmel": {"name": "Jasmel Acosta", "phone": "+17869708366", "email": "jasmelacosta@gmail.com"},
    "unitec": {"name": "Equipo UNITEC USA", "phone": "+17869708366", "email": "jasmelacosta@gmail.com", "company": "unitec"},
    "buildingapp": {"name": "Equipo BuildingApp", "phone": "+17869708366", "email": "jasmelacosta@gmail.com", "company": "building"},
    "building": {"name": "Equipo BuildingApp", "phone": "+17869708366", "email": "jasmelacosta@gmail.com", "company": "building"},
    "espacios": {"name": "Equipo Espacios / CRM", "phone": "+17866575441", "email": "juangerenciagarcia@gmail.com", "company": "espacios"},
    "pick-in": {"name": "Planta Pick-In", "phone": "+17866575441", "email": "juangerenciagarcia@gmail.com", "company": "pickin"},
    "pickin": {"name": "Planta Pick-In", "phone": "+17866575441", "email": "juangerenciagarcia@gmail.com", "company": "pickin"},
    "camaras": {"name": "Soporte CCTV", "phone": "+17869708366", "email": "jasmelacosta@gmail.com", "company": "cameras"},
    "cctv": {"name": "Soporte CCTV", "phone": "+17869708366", "email": "jasmelacosta@gmail.com", "company": "cameras"},
    "obras": {"name": "Grupo Obras Espacios", "phone": "+17866575441", "email": "juangerenciagarcia@gmail.com", "company": "espacios"},
}

COMPANY_ALIASES = {
    "unitec": ["unitec", "uni ", "unitec usa"],
    "building": ["buildingapp", "building app", "building", "renders"],
    "espacios": ["espacios", "espacios importados", "nexus", "crm", "obras"],
    "pickin": ["pick-in", "pickin", "pick in", "planta"],
    "cameras": ["camaras", "cámaras", "cctv", "ideo", "hik"],
}


_LAST_DB_PATH = ""


def _con():
    global _SCHEMA_READY, _LAST_DB_PATH
    target = _db_path()
    os.makedirs(os.path.dirname(target), exist_ok=True)
    c = sqlite3.connect(target, timeout=30.0)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA busy_timeout=30000")
    if not _SCHEMA_READY or _LAST_DB_PATH != target:
        try:
            c.execute("PRAGMA journal_mode=WAL")
        except Exception:
            pass
        c.executescript(SCHEMA)
        _SCHEMA_READY = True
        _LAST_DB_PATH = target
    return c


def _norm(s: str) -> str:
    s = unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode()
    return re.sub(r"\s+", " ", s.lower()).strip()


def _detect_company(text: str) -> str:
    n = " " + _norm(text) + " "
    for key, terms in COMPANY_ALIASES.items():
        for t in terms:
            if t in n:
                return key
    return "all"


def _resolve_contact(text: str, fallback_contact: dict | None = None) -> dict:
    try:
        import ceo_action_brain
        return ceo_action_brain.resolve_contact_unified(
            text,
            company_hint=_detect_company(text),
            fallback_contact=fallback_contact,
            extra_directory=KNOWN_CONTACTS,
            db_path=_db_path(),
        )
    except Exception:
        pass
    low = _norm(text)
    phone_m = re.search(r"(\+?\d[\d\s\-]{8,16}\d)", text or "")
    email_m = re.search(r"([a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,})", text or "")
    found = {"name": "", "phone": "", "email": "", "company": _detect_company(text), "resolved": False, "source": "unresolved"}
    for k in sorted(KNOWN_CONTACTS.keys(), key=len, reverse=True):
        if re.search(r"\b" + re.escape(k) + r"\b", low):
            found.update(KNOWN_CONTACTS[k])
            found["resolved"] = True
            found["source"] = "directory"
            break
    if phone_m:
        digits = re.sub(r"[^\d+]", "", phone_m.group(1))
        if not digits.startswith("+"):
            digits = "+1" + digits if len(digits) == 10 else "+" + digits
        found["phone"] = digits
        found["resolved"] = True
        found["source"] = "explicit"
        if not found["name"]:
            found["name"] = digits
    if email_m:
        found["email"] = email_m.group(1)
        found["resolved"] = True
        found["source"] = "explicit"
        if not found["name"]:
            found["name"] = email_m.group(1)
    if not found["name"]:
        m_who = re.search(
            r"(?:a|to|con|with|para|for)\s+([a-záéíóúñ]{2,}(?:\s+[a-záéíóúñ]{2,})?)",
            text or "",
            flags=re.IGNORECASE,
        )
        if m_who:
            found["name"] = m_who.group(1).strip().title()
            found["source"] = "extracted"
    if not found["name"]:
        found["name"] = "Equipo Ejecutivo"
    return found


def _parse_date_time(text: str, default_minutes_ahead: int = 60):
    """Extract (YYYY-MM-DD, HH:MM) from Spanish/English natural text."""
    now = datetime.now()
    low = _norm(text)

    # 1. Relative: "en 30 minutos", "in 2 hours", "en 1 hora"
    rel_min = re.search(r"\b(?:en|in)\s+(\d+)\s*(?:min|mins|minuto|minutos|minute|minutes)\b", low)
    if rel_min:
        dt = now + timedelta(minutes=int(rel_min.group(1)))
        return dt.strftime("%Y-%m-%d"), dt.strftime("%H:%M")

    rel_hr = re.search(r"\b(?:en|in)\s+(\d+)\s*(?:h|hr|hrs|hora|horas|hour|hours)\b", low)
    if rel_hr:
        dt = now + timedelta(hours=int(rel_hr.group(1)))
        return dt.strftime("%Y-%m-%d"), dt.strftime("%H:%M")

    # 2. Explicit date
    target_date = now
    iso_d = re.search(r"\b(20\d{2}-\d{2}-\d{2})\b", low)
    if iso_d:
        try:
            target_date = datetime.strptime(iso_d.group(1), "%Y-%m-%d")
        except Exception:
            pass
    elif re.search(r"\b(manana|tomorrow)\b", low):
        target_date = now + timedelta(days=1)
    elif re.search(r"\b(pasado manana|day after tomorrow)\b", low):
        target_date = now + timedelta(days=2)
    elif re.search(r"\b(hoy|today|esta tarde|this afternoon|tonight|esta noche)\b", low):
        target_date = now

    # 3. Explicit time: "4:30 pm", "a las 10", "at 3pm", "16:30"
    tm = re.search(r"\b(\d{1,2})(?::(\d{2}))?\s*(am|pm|a\.m\.|p\.m\.)\b", low)
    hh, mm = None, 0
    if tm:
        hh = int(tm.group(1))
        mm = int(tm.group(2) or 0)
        ampm = tm.group(3).replace(".", "")
        if ampm == "pm" and hh < 12:
            hh += 12
        elif ampm == "am" and hh == 12:
            hh = 0
    else:
        tm2 = re.search(r"\b(?:a las|at|@)\s*(\d{1,2})(?::(\d{2}))?\b", low)
        if tm2:
            hh = int(tm2.group(1))
            mm = int(tm2.group(2) or 0)
            if hh < 7:
                hh += 12
        else:
            tm3 = re.search(r"\b([01]?\d|2[0-3]):([0-5]\d)\b", low)
            if tm3:
                hh = int(tm3.group(1))
                mm = int(tm3.group(2))

    if hh is None:
        if "manana" in low or "tomorrow" in low:
            hh, mm = 10, 0
        else:
            dt = now + timedelta(minutes=default_minutes_ahead)
            return dt.strftime("%Y-%m-%d"), dt.strftime("%H:%M")

    hh = max(0, min(23, hh))
    mm = max(0, min(59, mm))
    return target_date.strftime("%Y-%m-%d"), f"{hh:02d}:{mm:02d}"


# ─────────────────────────────────────────────────────────────────────────────
# Shared Splash <-> Chat Turn Persistence
# ─────────────────────────────────────────────────────────────────────────────
def record_turn(channel: str, role: str, text: str, cards=None, lang: str = "es") -> dict:
    tid = "TRN-" + uuid.uuid4().hex[:8]
    ts = time.time()
    cards_list = cards if isinstance(cards, list) else []
    c = _con()
    c.execute(
        "INSERT INTO assistant_turns (id, channel, role, text, cards_json, lang, created_at) VALUES (?,?,?,?,?,?,?)",
        (tid, channel or "chat", role, (text or "")[:3000], json.dumps(cards_list, ensure_ascii=False), lang or "es", ts),
    )
    c.commit()
    c.close()
    return {"id": tid, "channel": channel, "role": role, "text": text, "cards": cards_list, "lang": lang, "ts": ts}


def list_recent_turns(limit: int = 30) -> list:
    c = _con()
    rows = c.execute(
        "SELECT id, channel, role, text, cards_json, lang, created_at FROM assistant_turns ORDER BY created_at DESC LIMIT ?",
        (limit,),
    ).fetchall()
    c.close()
    out = []
    for r in reversed(rows):
        try:
            cards = json.loads(r["cards_json"] or "[]")
        except Exception:
            cards = []
        out.append({
            "id": r["id"],
            "channel": r["channel"],
            "role": r["role"],
            "text": r["text"],
            "cards": cards,
            "lang": r["lang"],
            "ts": r["created_at"],
            "time_label": time.strftime("%H:%M", time.localtime(r["created_at"])) if r["created_at"] else "",
        })
    return out


def list_command_log(limit: int = 30) -> list:
    """Pair recent CEO commands with their assistant execution/escalation outcomes from mc.db."""
    import knowledge_store

    c = _con()
    rows = c.execute(
        "SELECT id, channel, role, text, cards_json, lang, created_at FROM assistant_turns ORDER BY created_at ASC"
    ).fetchall()
    c.close()

    entries = []
    n = len(rows)
    for i, r in enumerate(rows):
        if r["role"] != "user":
            continue
        reply_row = None
        if i + 1 < n and rows[i + 1]["role"] == "assistant":
            reply_row = rows[i + 1]
        rep_txt = (reply_row["text"] if reply_row else "") or ""
        low = _norm(rep_txt)
        if "dev-" in low or "jamas adivino" in low or "never guess" in low or "no tengo ese dato" in low or "no encontre ese dato" in low:
            st_lbl = "ESCALADO · SIN ADIVINAR"
            st_cls = "warn"
        elif any(w in low for w in ("eliminado", "removed", "completado", "completed", "deshecho")):
            st_lbl = "ACTUALIZADO"
            st_cls = "acc"
        elif any(w in low for w in ("calendario", "calendar", "recordatorio", "reminder", "tarea", "task", "agregado")):
            st_lbl = "AGENDADO"
            st_cls = "ok"
        elif any(w in low for w in ("llamada", "correo enviado", "email dispatched", "whatsapp", "enviado")):
            st_lbl = "DESPACHADO"
            st_cls = "ok"
        else:
            st_lbl = "EJECUTADO"
            st_cls = "ok"

        entries.append({
            "id": r["id"],
            "channel": r["channel"] or "chat",
            "command": r["text"],
            "outcome": rep_txt[:240],
            "status_label": st_lbl,
            "status_cls": st_cls,
            "ts": float(r["created_at"] or 0),
            "time_label": time.strftime("%m-%d %H:%M", time.localtime(r["created_at"])) if r["created_at"] else "",
        })

    # Include recent dev_escalations not already represented
    seen_cmds = {_norm(e["command"]) for e in entries}
    try:
        for d in (knowledge_store.list_dev_escalations(limit=15) or []):
            req = d.get("request") or ""
            if _norm(req) in seen_cmds:
                continue
            entries.append({
                "id": d.get("id") or "DEV",
                "channel": d.get("channel") or "ask",
                "command": req,
                "outcome": f"[{d.get('id')}] {d.get('resolution') or d.get('status')}",
                "status_label": "ESCALADO · SIN ADIVINAR" if d.get("status") != "resolved" else "RESUELTO",
                "status_cls": "warn" if d.get("status") != "resolved" else "ok",
                "ts": float(d.get("ts") or 0),
                "time_label": str(d.get("date") or "")[:16],
            })
    except Exception:
        pass

    entries.sort(key=lambda x: x.get("ts", 0), reverse=True)
    return entries[:limit]


def build_unified_audit_log(limit: int = 40) -> list[dict]:
    """Unified chronological audit ledger across chat/voice turns, memory saves, PC commands, and auto-chases."""
    out: list[dict] = []
    for e in (list_command_log(limit=max(15, limit)) or []):
        item = dict(e)
        item.setdefault("source", "copilot")
        out.append(item)

    c = _con()
    try:
        m_rows = c.execute(
            "SELECT id, space, content, created_at FROM executive_memory WHERE status='active' ORDER BY created_at DESC LIMIT 12"
        ).fetchall()
        for r in m_rows:
            ts = float(r["created_at"] or 0)
            out.append({
                "id": r["id"],
                "source": "memory",
                "channel": f"memoria:{r['space']}",
                "command": f"🧠 Memoria ({str(r['space'] or 'business').upper()}): {r['content']}",
                "outcome": "Guardado en memoria persistente",
                "status_label": "MEMORIA",
                "status_cls": "acc",
                "ts": ts,
                "time_label": time.strftime("%m-%d %H:%M", time.localtime(ts)) if ts else "",
            })
    except Exception:
        pass

    try:
        pc_rows = c.execute(
            "SELECT cmd_id, title, status, output_text, requested_via, updated_at FROM machine_commands WHERE status!='cancelled' ORDER BY updated_at DESC LIMIT 10"
        ).fetchall()
        for r in pc_rows:
            ts = float(r["updated_at"] or 0)
            st = str(r["status"] or "queued").upper()
            out.append({
                "id": r["cmd_id"],
                "source": "computer",
                "channel": f"pc:{r['requested_via'] or 'chat'}",
                "command": f"💻 {r['title']}",
                "outcome": str(r["output_text"] or st)[:180],
                "status_label": f"PC · {st}",
                "status_cls": "ok" if st == "COMPLETED" else ("crit" if st in ("FAILED", "PENDING_APPROVAL") else "warn"),
                "ts": ts,
                "time_label": time.strftime("%m-%d %H:%M", time.localtime(ts)) if ts else "",
            })
    except Exception:
        pass

    try:
        ac_rows = c.execute(
            "SELECT followup_id, stage, last_channel, notes, last_chased_at FROM auto_chase_log ORDER BY last_chased_at DESC LIMIT 10"
        ).fetchall()
        for r in ac_rows:
            ts = float(r["last_chased_at"] or 0)
            out.append({
                "id": r["followup_id"],
                "source": "auto_chase",
                "channel": f"auto-chase:{r['last_channel']}",
                "command": f"⚡ Auto-Chase Etapa #{r['stage']} ({r['followup_id']})",
                "outcome": str(r["notes"] or ""),
                "status_label": f"CHASE #{r['stage']}",
                "status_cls": "warn" if int(r["stage"] or 1) >= 3 else "ok",
                "ts": ts,
                "time_label": time.strftime("%m-%d %H:%M", time.localtime(ts)) if ts else "",
            })
    except Exception:
        pass
    c.close()

    out.sort(key=lambda x: float(x.get("ts") or 0), reverse=True)
    return out[:limit]


# ─────────────────────────────────────────────────────────────────────────────
# 60-Second Autonomous "Spark / Dot" Background Sweeper
# ─────────────────────────────────────────────────────────────────────────────
def _upsert_spark_conn(conn, fingerprint: str, kind: str, company: str, title: str, summary: str,
                       channel: str, target: str, draft_text: str, due_at: str = "", update_title: bool = True) -> bool:
    """Transaction-aware Spark card upsert using caller's open SQLite connection."""
    now_ts = time.time()
    existing = conn.execute("SELECT id FROM spark_items WHERE fingerprint=?", (fingerprint,)).fetchone()
    if existing:
        if update_title:
            conn.execute(
                "UPDATE spark_items SET title=?, updated_at=? WHERE fingerprint=?",
                (title[:220], now_ts, fingerprint),
            )
        return False
    sid = "SPK-" + uuid.uuid4().hex[:8]
    conn.execute(
        """INSERT INTO spark_items
           (id, fingerprint, kind, company, title, summary, channel, target, draft_text, due_at, status, source, created_at, updated_at)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (sid, fingerprint, kind, company, title[:220], summary[:420], channel, target[:180], draft_text[:600], due_at, "pending", "spark_auto", now_ts, now_ts),
    )
    return True


def _upsert_spark(fingerprint: str, kind: str, company: str, title: str, summary: str,
                  channel: str, target: str, draft_text: str, due_at: str = "") -> bool:
    """Insert a Spark card once per fingerprint (idempotent — never duplicates)."""
    c = _con()
    try:
        inserted = _upsert_spark_conn(c, fingerprint, kind, company, title, summary, channel, target, draft_text, due_at=due_at, update_title=False)
        c.commit()
        return inserted
    finally:
        c.close()


def run_sweep() -> dict:
    """Scan connected environments and populate proactive follow-ups idempotently."""
    created = 0
    today_str = datetime.now().strftime("%Y-%m-%d")

    # 1. Scan recent Telnyx voice calls for follow-up items
    try:
        import voice_calls_engine
        calls = voice_calls_engine.list_calls(limit=8) or []
        for call in calls[:4]:
            cid = str(call.get("id") or call.get("call_id") or "")
            if not cid:
                continue
            status = str(call.get("status") or "").lower()
            if status in ("queued", "ringing", "in_progress"):
                continue
            who = call.get("contact_name") or call.get("to_number") or call.get("from_number") or "Contacto"
            num = call.get("to_number") or call.get("from_number") or ""
            tx_raw = call.get("summary") or call.get("objective") or ""
            if not tx_raw and isinstance(call.get("transcript"), list):
                tx_raw = " · ".join(
                    (t.get("text") or t.get("content") or "") if isinstance(t, dict) else str(t)
                    for t in call["transcript"]
                )
            tx_clean = str(tx_raw or "Llamada completada — confirmar próximos pasos.").strip()[:220]
            if _upsert_spark(
                fingerprint=f"call:{cid}",
                kind="call_followup",
                company=call.get("company") or "all",
                title=f"Seguimiento Llamada #{cid} · {who}",
                summary=tx_clean,
                channel="whatsapp",
                target=f"{who} {num}".strip(),
                draft_text=f"Hola {who.split()[0]}, dando seguimiento a nuestra llamada (#{cid}) para confirmar los próximos pasos y horarios.",
                due_at=today_str,
            ):
                created += 1
    except Exception:
        pass

    # 2. Scan pending emails in knowledge_store
    try:
        import knowledge_store
        emails = knowledge_store.list_items("emails", limit=8) or []
        for em in emails[:4]:
            eid = str(em.get("id") or "")
            if not eid:
                continue
            sender = em.get("sender") or "Remitente"
            subj = em.get("subject") or "Correo pendiente"
            summ = str(em.get("summary") or "")[:220]
            if _upsert_spark(
                fingerprint=f"email:{eid}",
                kind="email_followup",
                company=em.get("company") or "all",
                title=f"Responder correo: {subj[:70]}",
                summary=f"De {sender}: {summ}",
                channel="email",
                target=sender,
                draft_text=f"Gracias por tu mensaje sobre «{subj}». Revisado — confirmamos avance y El Jefesito dará seguimiento puntual.",
                due_at=today_str,
            ):
                created += 1
    except Exception:
        pass

    # 3. Scan WhatsApp Anti-Ban monitored groups
    try:
        import meta_whatsapp
        st = meta_whatsapp.get_status() or {}
        events = st.get("recent_events") or []
        watch = st.get("watchlist") or []
        if events:
            ev = events[0]
            ev_id = str(ev.get("id") or ev.get("ts") or today_str)
            grp = ev.get("group") or ev.get("sender") or (watch[0].get("label") if watch else "Grupo WhatsApp")
            txt = str(ev.get("text") or ev.get("summary") or "Mensaje nuevo en grupo monitoreado")[:220]
            if _upsert_spark(
                fingerprint=f"wa:{ev_id}",
                kind="whatsapp_reply",
                company="espacios",
                title=f"WhatsApp Grupo · {grp}",
                summary=txt,
                channel="whatsapp",
                target=str(grp),
                draft_text="Recibido equipo. Por favor confirmen estado con fecha exacta; mi asistente registra el seguimiento.",
                due_at=today_str,
            ):
                created += 1
    except Exception:
        pass

    # 4. Scan connected companies (UNITEC phones, CRM untouched quotes, CCTV offline)
    try:
        import csuite_intelligence
        intel = csuite_intelligence.build_csuite_boardroom(company="all", force_refresh=False, include_ai_brief=False) or {}
        lenses = intel.get("lenses") or {}
        cmo = lenses.get("cmo") or {}
        crm = lenses.get("crm") or {}
        cto = lenses.get("cto") or {}

        uf = cmo.get("unitec_funnel") or {}
        phones = int(uf.get("contacts_phone_all_time") or 0)
        if phones > 0:
            if _upsert_spark(
                fingerprint=f"company:unitec:{today_str}",
                kind="company_alert",
                company="unitec",
                title=f"UNITEC USA · Seguimiento a {phones} teléfonos",
                summary=f"Embudo con {uf.get('abandon_rate_pct', 0)}% abandono en saludo y {phones} teléfonos listos para contacto.",
                channel="whatsapp",
                target="Equipo UNITEC USA",
                draft_text=f"Equipo UNITEC: contactar hoy los {phones} teléfonos capturados y reportar cierre antes de las 5:00 PM.",
                due_at=today_str,
            ):
                created += 1

        untouched = int(crm.get("no_contactado_count") or 0)
        if untouched > 0:
            if _upsert_spark(
                fingerprint=f"company:crm:{today_str}",
                kind="company_alert",
                company="espacios",
                title=f"CRM Espacios · {untouched} leads sin contactar",
                summary=f"Hay {untouched} oportunidades sin primer contacto y {crm.get('cotizacion_count', 0)} cotizaciones abiertas.",
                channel="call",
                target="Ventas Espacios / CRM",
                draft_text=f"Contactar hoy los {untouched} leads pendientes en Nexus CRM y actualizar estado de cotizaciones.",
                due_at=today_str,
            ):
                created += 1

        offline = int((cto.get("cameras") or {}).get("offline_channels") or 0)
        if offline > 0:
            if _upsert_spark(
                fingerprint=f"company:cctv:{today_str}",
                kind="company_alert",
                company="cameras",
                title=f"CCTV · {offline} cámaras IDEO Wi-Fi offline",
                summary=f"Red en {(cto.get('cameras') or {}).get('live_signal_channels', 53)}/{(cto.get('cameras') or {}).get('total_channels', 55)} canales activos.",
                channel="whatsapp",
                target="Soporte Técnico CCTV",
                draft_text=f"Favor reiniciar/reconectar las {offline} cámaras IDEO Wi-Fi offline y confirmar señal completa 55/55.",
                due_at=today_str,
            ):
                created += 1
    except Exception:
        pass

    chase_res = {"chased": 0}
    prep_res = {"pushed": 0}
    try:
        chase_res = run_auto_chase_ladder()
    except Exception:
        pass
    try:
        prep_res = push_upcoming_meeting_dossiers()
    except Exception:
        pass

    return {
        "ok": True,
        "created": created,
        "auto_chased": chase_res.get("chased", 0),
        "meeting_dossiers_pushed": prep_res.get("pushed", 0),
        "swept_at": time.strftime("%H:%M:%S"),
    }


def _ceo_local_now() -> datetime:
    try:
        from zoneinfo import ZoneInfo
        tz_name = os.environ.get("CEO_TIMEZONE", "America/New_York").strip() or "America/New_York"
        return datetime.now(ZoneInfo(tz_name)).replace(tzinfo=None)
    except Exception:
        return datetime.now()


def _parse_deadline_ts(deadline_str: str) -> float | None:
    s = (deadline_str or "").strip()
    if not s:
        return None
    for fmt in ("%Y-%m-%d %H:%M", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d"):
        try:
            dt = datetime.strptime(s[:len(fmt) + 2].strip(), fmt)
            return dt.timestamp()
        except Exception:
            continue
    return None


def record_staff_reply(
    sender: str,
    contact_id: str,
    message_text: str,
    channel: str,
    company: str = "all",
    db_path: str | None = None,
) -> dict:
    """Match an inbound staff reply (Telegram / SMS / WhatsApp) to open delegated follow-ups & Yellow Note items.
    Closes follow-up (disabling AUTO-CHASE), logs reply under the Yellow Note checklist item,
    updates spark_items, and writes a 'reply' row into the Master Audit Ledger.
    """
    msg = (message_text or "").strip()
    if not msg:
        return {"ok": False, "matched": False, "reason": "empty_message"}
    ch = (channel or "telegram").strip().lower()
    snd_clean = (sender or contact_id or "Equipo").strip()
    cid_clean = (contact_id or "").strip()
    cid_bare = re.sub(r"^(?:tg:|wa:|sms:)", "", cid_clean, flags=re.I).split("@", 1)[0].strip()
    phone_digits = re.sub(r"\D+", "", cid_bare)
    if len(phone_digits) < 10:
        snd_digits = re.sub(r"\D+", "", snd_clean)
        if len(snd_digits) >= 10:
            phone_digits = snd_digits
    phone_tail = phone_digits[-10:] if len(phone_digits) >= 10 else ""
    msg_low = _norm(msg)
    snd_low = _norm(snd_clean)
    generic_names = {"equipo", "contacto", "telegram", "whatsapp", "sms", "user", "usuario", "group", "grupo", "ceo", "juan"}
    snd_tokens = [
        tok for tok in re.findall(r"[a-z0-9]+", snd_low)
        if len(tok) >= 3 and tok not in generic_names and not tok.isdigit()
    ]
    explicit_fid_m = re.search(r"\b(F-[a-f0-9]{6,10})\b", msg, flags=re.I)
    explicit_fid = explicit_fid_m.group(1).upper() if explicit_fid_m else ""

    target_db = db_path or _db_path()
    c = sqlite3.connect(target_db, timeout=30.0)
    c.row_factory = sqlite3.Row
    matched_fus: list[dict] = []
    yn_logged: list[dict] = []
    now = time.time()
    try:
        has_fu = bool(c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='followups'").fetchone())
        if has_fu:
            open_rows = c.execute(
                "SELECT id, who, what, deadline, company, status, notes FROM followups "
                "WHERE status IN ('open', 'pending', 'escalated_to_ceo') ORDER BY created_at DESC LIMIT 80"
            ).fetchall()
            for r in open_rows:
                fid = str(r["id"] or "")
                who = str(r["who"] or "")
                notes = str(r["notes"] or "")
                hay = _norm(who + " " + notes)
                hay_digits = re.sub(r"\D+", "", who + " " + notes)
                hit = False
                if explicit_fid and fid.upper() == explicit_fid:
                    hit = True
                elif phone_tail and phone_tail in hay_digits:
                    hit = True
                elif cid_bare and len(cid_bare) >= 4 and cid_bare.lower() in (who + " " + notes).lower():
                    hit = True
                elif snd_tokens and any(re.search(r"\b" + re.escape(tok) + r"\b", _norm(who)) for tok in snd_tokens):
                    hit = True
                if hit:
                    matched_fus.append(dict(r))
                    new_notes = re.sub(r"AUTO-CHASE=ON", "AUTO-CHASE=OFF", notes)
                    new_notes = f"{new_notes} | REPLY[{ch.upper()} {time.strftime('%Y-%m-%d %H:%M')}]: {msg[:180]}".strip()[:950]
                    c.execute(
                        "UPDATE followups SET status='replied', notes=? WHERE id=? AND status IN ('open','pending','escalated_to_ceo')",
                        (new_notes, fid),
                    )
                    if c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='auto_chase_log'").fetchone():
                        c.execute(
                            "UPDATE auto_chase_log SET notes=? WHERE followup_id=?",
                            (f"status=replied;channel={ch};at={int(now)}", fid),
                        )
                    if c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='spark_items'").fetchone():
                        c.execute(
                            "UPDATE spark_items SET status='replied', updated_at=? WHERE fingerprint LIKE ? OR fingerprint=?",
                            (now, f"autochase:{fid}:%", f"followup:{fid}"),
                        )
                    # Record a fresh CEO notification Spark card
                    try:
                        _upsert_spark_conn(
                            c,
                            fingerprint=f"staff_reply:{fid}:{int(now)}",
                            kind="staff_reply",
                            company=str(r["company"] or company or "all"),
                            title=f"💬 Respuesta de {who.split('(')[0].strip() or snd_clean} ({fid})",
                            summary=f"[{ch.upper()}] {msg[:200]}",
                            channel=ch,
                            target=cid_bare or who,
                            draft_text=msg[:300],
                            due_at=datetime.fromtimestamp(now).strftime("%Y-%m-%d"),
                            update_title=True,
                        )
                    except Exception:
                        pass
            c.commit()
    finally:
        c.close()

    # Link & log reply into Yellow Note Checklist (by explicit yn_item_id=CHK-... OR matching contact/assignee)
    try:
        import yellow_note_checklist
        logged_item_ids: set[str] = set()
        for fu in matched_fus:
            m_yn = re.search(r"yn_item_id=(CHK-[A-Za-z0-9]+)", str(fu.get("notes") or ""))
            if m_yn:
                iid = m_yn.group(1)
                yellow_note_checklist.log_task_reply(
                    task_id="",
                    message=f"[{fu['id']} · {ch.upper()}] {msg}",
                    item_id=iid,
                    sender=snd_clean,
                    channel=ch,
                    direction="reply",
                    db_path=target_db,
                )
                logged_item_ids.add(iid)
                yn_logged.append({"followup_id": fu["id"], "item_id": iid})

        # Fallback: match open Yellow Note checklist items by contact phone / name when no explicit yn_item_id
        if not logged_item_ids:
            yn_conn = sqlite3.connect(target_db, timeout=20.0)
            yn_conn.row_factory = sqlite3.Row
            try:
                has_chk = bool(yn_conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='task_checklists'").fetchone())
                chk_rows = yn_conn.execute(
                    "SELECT item_id, task_id, contact, assigned_to, dispatch_status FROM task_checklists "
                    "WHERE COALESCE(archived,0)=0 AND COALESCE(checked,0)=0 ORDER BY updated_at DESC LIMIT 40"
                ).fetchall() if has_chk else []
            finally:
                yn_conn.close()
            for cr in chk_rows:
                c_hay = f"{cr['contact'] or ''} {cr['assigned_to'] or ''}"
                c_digits = re.sub(r"\D+", "", c_hay)
                hit_yn = False
                if phone_tail and phone_tail in c_digits:
                    hit_yn = True
                elif cid_bare and len(cid_bare) >= 4 and cid_bare.lower() in c_hay.lower():
                    hit_yn = True
                elif snd_tokens and cr["dispatch_status"] in ("sent", "replied") and any(
                    re.search(r"\b" + re.escape(tok) + r"\b", _norm(c_hay)) for tok in snd_tokens
                ):
                    hit_yn = True
                if hit_yn:
                    yellow_note_checklist.log_task_reply(
                        task_id=str(cr["task_id"]),
                        message=msg,
                        item_id=str(cr["item_id"]),
                        sender=snd_clean,
                        channel=ch,
                        direction="reply",
                        db_path=target_db,
                    )
                    logged_item_ids.add(str(cr["item_id"]))
                    yn_logged.append({"task_id": str(cr["task_id"]), "item_id": str(cr["item_id"])})
                    break
        # Even if matched_fus exists without a checklist item, log under PINNED-MASTER
        if matched_fus and not yn_logged:
            yellow_note_checklist.log_task_reply(
                task_id="PINNED-MASTER",
                message=f"[{matched_fus[0]['id']} · {ch.upper()}] {msg}",
                sender=snd_clean,
                channel=ch,
                direction="reply",
                db_path=target_db,
            )
            yn_logged.append({"followup_id": matched_fus[0]["id"], "task_id": "PINNED-MASTER"})
    except Exception:
        pass

    matched_any = bool(matched_fus or yn_logged)
    if matched_any:
        # Ensure at least one 'reply' row lands in Master Audit Ledger even if Yellow Note had an issue
        if not yn_logged:
            try:
                import audit_ledger
                audit_ledger.log_event(
                    category="reply",
                    action="staff_reply_matched",
                    title=f"💬 Respuesta de {snd_clean} ({matched_fus[0]['id']})",
                    detail=f"[{ch.upper()}] {msg[:300]}",
                    entity_type="followup",
                    entity_id=matched_fus[0]["id"],
                    actor=snd_clean,
                    channel=ch,
                    status="replied",
                    db_path=target_db,
                )
            except Exception:
                pass
    return {
        "ok": True,
        "matched": matched_any,
        "channel": ch,
        "sender": snd_clean,
        "message": msg[:300],
        "matched_followups": [f["id"] for f in matched_fus],
        "yellow_note_logged": yn_logged,
    }


def run_auto_chase_ladder(now_ts: float | None = None, dry_run: bool = False) -> dict:
    """Execute 3-stage autonomous follow-up escalation for [AUTO-CHASE=ON] items:
    - Stage 1 (T+0h past deadline / ~2h after delegation): polite reminder via delegated channel (Telegram/WhatsApp/SMS)
    - Stage 2 (T+2h past deadline / ~4h after delegation): AI Voice Call (if +1 US phone available; else firm Telegram reminder)
    - Stage 3 (T+4h past deadline / ~6h after delegation): CEO Telegram escalation alert + status='escalated_to_ceo'
    """
    now = float(now_ts if now_ts is not None else time.time())
    c = _con()
    has_log_tbl = bool(c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='auto_chase_log'").fetchone())
    has_att_tbl = bool(c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='auto_chase_attempts'").fetchone())
    if not dry_run:
        if not has_log_tbl:
            c.execute(
                """CREATE TABLE IF NOT EXISTS auto_chase_log (
                    followup_id TEXT PRIMARY KEY,
                    stage INTEGER DEFAULT 0,
                    last_chased_at REAL DEFAULT 0,
                    last_channel TEXT DEFAULT '',
                    notes TEXT DEFAULT ''
                )"""
            )
            has_log_tbl = True
        if not has_att_tbl:
            c.execute(
                """CREATE TABLE IF NOT EXISTS auto_chase_attempts (
                    followup_id TEXT,
                    stage INTEGER,
                    outbound_id INTEGER DEFAULT 0,
                    channel TEXT DEFAULT '',
                    status TEXT DEFAULT '',
                    updated_at REAL DEFAULT 0,
                    PRIMARY KEY (followup_id, stage)
                )"""
            )
            has_att_tbl = True
        c.commit()
    rows = c.execute(
        "SELECT id, who, what, deadline, company, status, notes FROM followups "
        "WHERE status IN ('open', 'pending') AND notes LIKE '%AUTO-CHASE=ON%' "
        "AND notes NOT LIKE '%AUTO-CHASE=OFF%'"
    ).fetchall()
    actions = []
    for r in rows:
        fid = r["id"]
        who = str(r["who"] or "Equipo")
        what = str(r["what"] or "")
        company = str(r["company"] or "all")
        notes = str(r["notes"] or "")
        due_ts = _parse_deadline_ts(str(r["deadline"] or ""))
        if due_ts is None:
            continue
        elapsed_h = (now - due_ts) / 3600.0
        if elapsed_h < 0:
            continue
        if has_log_tbl:
            log_row = c.execute("SELECT stage, last_chased_at FROM auto_chase_log WHERE followup_id=?", (fid,)).fetchone()
            cur_stage = int(log_row["stage"]) if log_row else 0
        else:
            cur_stage = 0
        target_stage = 3 if elapsed_h >= 4.0 else (2 if elapsed_h >= 2.0 else 1)
        if target_stage <= cur_stage:
            continue

        m_ch = re.search(r"Canal=([A-Z]+)", notes)
        ch_raw = (m_ch.group(1).lower() if m_ch else "")
        m_ct = re.search(r"Contacto=([^\]·|]+)", notes)
        contact_target = (m_ct.group(1).strip() if m_ct else "").strip()
        if ch_raw not in ("sms", "whatsapp", "telegram", "call"):
            actions.append({"followup_id": fid, "stage": target_stage, "channel": ch_raw, "delivered": False, "suppressed": True, "reason": "invalid_channel"})
            continue
        dispatch_ch = "telegram" if ch_raw == "call" else ch_raw

        # Extract valid +1 US phone for Stage 2 AI Voice Call escalation
        call_phone_m = re.search(r"(\+?1[\d\s\-]{9,14}\d)", f"{contact_target} {who} {notes}")
        call_phone = ""
        if call_phone_m:
            dg = re.sub(r"\D+", "", call_phone_m.group(1))
            if len(dg) == 10:
                call_phone = "+1" + dg
            elif len(dg) == 11 and dg.startswith("1"):
                call_phone = "+" + dg

        if target_stage == 1:
            msg = f"⚡ Recordatorio 2h ({fid}) para {who}: ¿cómo avanzamos con «{what[:120]}»?"
            card_title_base = f"Auto-Chase #1 (2h) · {who}"
        elif target_stage == 2:
            if call_phone:
                dispatch_ch = "call"
                contact_target = call_phone
                msg = f"Hola {who.split('(')[0].strip()}, soy El Jefesito llamando de parte de Juan David para dar seguimiento a la tarea {fid}: {what[:140]}. ¿Ya tienes confirmación o algún avance?"
                card_title_base = f"Auto-Chase #2 (4h · Llamada IA) · {who}"
            else:
                msg = f"🔔 Segundo recordatorio 4h ({fid}) para {who}: seguimos atentos a tu confirmación sobre «{what[:120]}»."
                card_title_base = f"Auto-Chase #2 (4h) · {who}"
        else:
            msg = f"🚨 ESCALACIÓN CEO 6h ({fid}): {who} aún sin respuesta sobre «{what[:120]}». Revisa o interviene directamente."
            card_title_base = f"🚨 Escalación CEO 6h sin respuesta · {who}"
            dispatch_ch = "telegram"
            contact_target = "7838956683"

        # Fail-closed pause guard: ANY exception reading pause state suppresses outbound dispatch!
        try:
            import alerts_pause as _ap
            _push_paused = bool(_ap.is_auto_push_paused())
        except Exception:
            _push_paused = True

        if dry_run:
            actions.append({"followup_id": fid, "stage": target_stage, "channel": dispatch_ch, "delivered": False, "dry_run": True, "suppressed": bool(_push_paused)})
            continue
        if _push_paused:
            actions.append({"followup_id": fid, "stage": target_stage, "channel": dispatch_ch, "delivered": False, "suppressed": True, "reason": "auto_push_paused"})
            continue

        # Atomic reservation before contacting provider — re-reads active follow-up, authorization, and prior unresolved attempts!
        try:
            c.execute("BEGIN IMMEDIATE")
            fu_live = c.execute("SELECT status, notes FROM followups WHERE id=?", (fid,)).fetchone()
            if not fu_live or str(fu_live["status"] or "") not in ("open", "pending"):
                c.rollback()
                continue
            fu_notes_live = str(fu_live["notes"] or "")
            if "AUTO-CHASE=ON" not in fu_notes_live or "AUTO-CHASE=OFF" in fu_notes_live:
                c.rollback()
                continue
            live_row = c.execute("SELECT stage, notes FROM auto_chase_log WHERE followup_id=?", (fid,)).fetchone()
            live_stage = int(live_row["stage"]) if live_row else 0
            live_note = str(live_row["notes"] or "") if live_row else ""
            if "suspended_link_error" in live_note or "review_required" in live_note or "status=in_flight" in live_note:
                c.rollback()
                actions.append({"followup_id": fid, "stage": target_stage, "channel": dispatch_ch, "accepted": False, "delivered": False, "suppressed": True, "reason": "previous_attempt_unresolved"})
                continue
            if target_stage <= live_stage:
                c.rollback()
                continue
            prior_bad = c.execute(
                "SELECT status FROM auto_chase_attempts WHERE followup_id=? AND status IN ('suspended_link_error','review_required','in_flight') LIMIT 1",
                (fid,),
            ).fetchone()
            if prior_bad:
                c.rollback()
                actions.append({"followup_id": fid, "stage": target_stage, "channel": dispatch_ch, "accepted": False, "delivered": False, "suppressed": True, "reason": "previous_attempt_unresolved"})
                continue
            c.execute(
                """INSERT INTO auto_chase_log(followup_id, stage, last_chased_at, last_channel, notes)
                   VALUES(?,?,?,?,?)
                   ON CONFLICT(followup_id) DO UPDATE SET stage=excluded.stage, last_chased_at=excluded.last_chased_at,
                   last_channel=excluded.last_channel, notes=excluded.notes""",
                (fid, target_stage, now, dispatch_ch, "status=in_flight"),
            )
            c.execute(
                """INSERT INTO auto_chase_attempts(followup_id, stage, outbound_id, channel, status, updated_at)
                   VALUES(?,?,0,?,'in_flight',?)
                   ON CONFLICT(followup_id, stage) DO UPDATE SET status='in_flight', updated_at=excluded.updated_at""",
                (fid, target_stage, dispatch_ch, now),
            )
            c.commit()
        except Exception:
            try:
                c.rollback()
            except Exception:
                pass
            continue

        # Provider dispatch runs strictly OUTSIDE the DB transaction
        accepted = False
        delivered = False
        delivery_status = "failed"
        outbound_id = None
        link_failed_review = False
        try:
            if dispatch_ch == "call":
                import voice_calls_engine
                c_res = voice_calls_engine.initiate_ai_phone_call(
                    contact_name=who.split("(")[0].strip() or "Equipo",
                    to_phone=contact_target,
                    objective=msg,
                    company=company,
                    auto_execute=True,
                )
                accepted = bool(c_res and c_res.get("ok"))
                delivered = bool(c_res and c_res.get("live_dispatched"))
                outbound_id = c_res.get("call_id") if isinstance(c_res, dict) else None
                delivery_status = "delivered" if delivered else ("initiated" if accepted else "failed")
            elif dispatch_ch == "whatsapp":
                import meta_whatsapp
                wa_res = meta_whatsapp.approve_and_send_reply(target=contact_target, reply_text=msg, human_delay_sec=0)
                accepted = bool(wa_res and wa_res.get("ok"))
                delivered = accepted and str((wa_res or {}).get("status") or "").lower() == "delivered"
                delivery_status = "delivered" if delivered else ("sent" if accepted else "failed")
            else:
                import text_messaging
                res = text_messaging.send_text_message(
                    to_phone=contact_target,
                    message=msg,
                    company=company if company != "all" else "espacios_importados",
                    channel=dispatch_ch,
                    contact_name=who,
                )
                res_st = str(res.get("status") or "").strip().lower()
                outbound_id = res.get("id")
                if dispatch_ch == "sms":
                    accepted = bool(res.get("ok")) and res_st in ("accepted", "delivered")
                    delivered = bool(res.get("delivery_confirmed", False)) and res_st == "delivered"
                    delivery_status = "delivered" if delivered else ("accepted" if accepted else "failed")
                    if accepted and outbound_id:
                        lnk = text_messaging.link_sms_followup(int(outbound_id), fid, chase_stage=target_stage)
                        if not lnk.get("ok"):
                            accepted = False
                            delivered = False
                            delivery_status = "suspended_link_error"
                            link_failed_review = True
                        elif lnk.get("reconciled_failed"):
                            accepted = False
                            delivered = False
                            delivery_status = "failed_delivery"
                        elif lnk.get("reconciled_delivered"):
                            accepted = True
                            delivered = True
                            delivery_status = "delivered"
                else:
                    accepted = bool(res.get("ok")) and res_st in ("sent", "accepted", "delivered")
                    delivered = bool(res.get("delivery_confirmed", False)) or res_st == "delivered"
                    delivery_status = "delivered" if delivered else ("sent" if accepted else "failed")
        except Exception:
            accepted = False
            delivered = False
            delivery_status = "failed"

        # Re-read authoritative receipt inside short transaction so late worker never overwrites terminal state!
        try:
            c.execute("BEGIN IMMEDIATE")
            if dispatch_ch == "sms" and outbound_id:
                try:
                    rr = c.execute("SELECT status FROM sms_provider_receipts WHERE text_id=? LIMIT 1", (int(outbound_id),)).fetchone()
                    if rr:
                        auth_st = str(rr[0] or "").strip().lower()
                        if auth_st == "failed":
                            accepted = False
                            delivered = False
                            delivery_status = "failed_delivery"
                        elif auth_st == "delivered":
                            accepted = True
                            delivered = True
                            delivery_status = "delivered"
                except Exception:
                    pass
            cur_att = c.execute("SELECT status FROM auto_chase_attempts WHERE followup_id=? AND stage=?", (fid, target_stage)).fetchone()
            cur_att_st = str(cur_att[0] if cur_att else "").strip().lower()
            if cur_att_st in ("delivered", "failed_delivery"):
                delivery_status = cur_att_st
                delivered = (cur_att_st == "delivered")
                accepted = delivered
            c.execute(
                """UPDATE auto_chase_attempts SET outbound_id=?, status=?, updated_at=?
                   WHERE followup_id=? AND stage=?""",
                (int(outbound_id or 0), delivery_status, time.time(), fid, target_stage),
            )
            c.execute(
                """UPDATE auto_chase_log SET notes=?, last_chased_at=?
                   WHERE followup_id=? AND stage=?""",
                (f"status={delivery_status};outbound_id={outbound_id or ''}", time.time(), fid, target_stage),
            )
            if link_failed_review:
                c.execute(
                    "UPDATE followups SET status='review_required', notes=REPLACE(notes, 'AUTO-CHASE=ON', 'AUTO-CHASE=OFF') WHERE id=? AND status IN ('open','pending')",
                    (fid,),
                )
            elif target_stage == 3 and accepted:
                c.execute(
                    "UPDATE followups SET status='escalated_to_ceo', notes=REPLACE(notes, 'AUTO-CHASE=ON', 'AUTO-CHASE=OFF') WHERE id=? AND status IN ('open','pending')",
                    (fid,),
                )
            # Upsert Spark card INSIDE the SAME transaction so callbacks cannot land between commit & card creation!
            if accepted or delivery_status == "failed_delivery":
                card_word = "entrega fallida" if delivery_status == "failed_delivery" else ("entregado" if delivered else ("aceptado (pendiente entrega)" if delivery_status == "accepted" else "enviado"))
                _upsert_spark_conn(
                    c,
                    fingerprint=f"autochase:{fid}:s{target_stage}",
                    kind="auto_chase_escalation" if target_stage == 3 else "auto_chase_nudge",
                    company=company,
                    title=f"{card_title_base} · {card_word}",
                    summary=msg[:220],
                    channel="call" if target_stage == 3 else dispatch_ch,
                    target=contact_target or who,
                    draft_text=msg,
                    due_at=datetime.fromtimestamp(now).strftime("%Y-%m-%d"),
                    update_title=True,
                )
            c.commit()
        except Exception:
            try:
                c.rollback()
            except Exception:
                pass
        if not accepted:
            actions.append({"followup_id": fid, "stage": target_stage, "channel": dispatch_ch, "accepted": False, "delivered": False, "delivery_status": delivery_status, "reason": "dispatch_failed" if not link_failed_review else "suspended_link_error"})
            continue

        # Audit + Yellow Note log for every completed escalation stage
        try:
            import audit_ledger
            audit_ledger.log_event(
                category="call" if dispatch_ch == "call" else "sent",
                action=f"auto_chase_stage_{target_stage}",
                title=f"{card_title_base} ({delivery_status})",
                detail=f"[{dispatch_ch.upper()} → {contact_target}] {msg[:240]}",
                entity_type="followup",
                entity_id=fid,
                actor="El Jefesito",
                channel=dispatch_ch,
                status=delivery_status,
            )
            m_yn_esc = re.search(r"yn_item_id=(CHK-[A-Za-z0-9]+)", notes)
            if m_yn_esc:
                import yellow_note_checklist
                yellow_note_checklist.log_task_reply(
                    task_id="",
                    message=f"⚡ Escalación Etapa {target_stage} ({dispatch_ch.upper()}): {msg[:200]}",
                    item_id=m_yn_esc.group(1),
                    sender="El Jefesito",
                    channel=dispatch_ch,
                    direction="sent",
                )
        except Exception:
            pass

        actions.append({"followup_id": fid, "stage": target_stage, "channel": dispatch_ch, "accepted": accepted, "delivered": delivered, "delivery_status": delivery_status, "outbound_id": outbound_id})
    c.close()
    return {"ok": True, "chased": len(actions), "actions": actions}


def push_upcoming_meeting_dossiers(now_dt: datetime | None = None, dry_run: bool = False) -> dict:
    """Push an automatic T-30 min pre-meeting dossier to Telegram & Spark queue once per upcoming event."""
    now = now_dt or _ceo_local_now()
    today_s = now.strftime("%Y-%m-%d")
    c = _con()
    has_ds_tbl = bool(c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='meeting_dossier_sent'").fetchone())
    if not dry_run and not has_ds_tbl:
        c.execute(
            """CREATE TABLE IF NOT EXISTS meeting_dossier_sent (
                event_key TEXT PRIMARY KEY,
                sent_at REAL,
                title TEXT
            )"""
        )
        c.commit()
        has_ds_tbl = True
    pushed = []
    try:
        import knowledge_store
        import unified_life_os
        events = knowledge_store.list_events() or []
        prep = unified_life_os.build_meeting_prep(hours=3) or {}
        prep_by_title = {str(m.get("title") or "").strip().lower(): m for m in (prep.get("meetings") or [])}
        for ev in events:
            ev_date = str(ev.get("date") or "").strip()
            ev_time = str(ev.get("time") or "").strip()
            ev_title = str(ev.get("title") or "").strip()
            if ev_date != today_s or not re.match(r"^\d{2}:\d{2}", ev_time) or not ev_title:
                continue
            try:
                ev_dt = datetime.strptime(f"{ev_date} {ev_time[:5]}", "%Y-%m-%d %H:%M")
            except Exception:
                continue
            mins_until = (ev_dt - now).total_seconds() / 60.0
            if not (15.0 <= mins_until <= 40.0):
                continue
            ekey = f"{ev_date}|{ev_time[:5]}|{ev_title.lower()[:60]}"
            if has_ds_tbl and c.execute("SELECT 1 FROM meeting_dossier_sent WHERE event_key=?", (ekey,)).fetchone():
                continue
            dossier = prep_by_title.get(ev_title.lower()) or {}
            ctx_notes = str(ev.get("notes") or "").strip()
            rel_tasks = dossier.get("related_tasks") or []
            rel_emails = dossier.get("related_emails") or []
            msg_lines = [
                f"📋 DOSSIER PRE-REUNIÓN (en {int(round(mins_until))} min · {ev_time[:5]}): {ev_title}",
                f"• Empresa: {ev.get('company') or 'all'}",
            ]
            if ctx_notes:
                msg_lines.append(f"• Notas: {ctx_notes[:180]}")
            if rel_tasks:
                msg_lines.append(f"• Tareas relacionadas: {len(rel_tasks)} abierta(s)")
            if rel_emails:
                msg_lines.append(f"• Correos recientes vinculados: {len(rel_emails)}")
            msg_txt = "\n".join(msg_lines)
            # Fail-closed pause guard: ANY exception reading pause state suppresses push!
            try:
                import alerts_pause as _ap2
                _dossier_paused = bool(_ap2.is_auto_push_paused())
            except Exception:
                _dossier_paused = True
            if dry_run:
                pushed.append({"event_key": ekey, "title": ev_title, "mins_until": round(mins_until, 1), "delivered": False, "dry_run": True, "suppressed": bool(_dossier_paused)})
                continue
            if _dossier_paused:
                pushed.append({"event_key": ekey, "title": ev_title, "mins_until": round(mins_until, 1), "delivered": False, "suppressed": True, "reason": "auto_push_paused"})
                continue
            delivered = False
            try:
                import text_messaging
                res = text_messaging.send_text_message(
                    to_phone="7838956683",
                    message=msg_txt,
                    company=str(ev.get("company") or "espacios_importados"),
                    channel="telegram",
                    contact_name="Juan David García (CEO)",
                )
                delivered = bool(res.get("ok"))
            except Exception:
                delivered = False
            if not delivered:
                pushed.append({"event_key": ekey, "title": ev_title, "mins_until": round(mins_until, 1), "delivered": False, "suppressed": False, "reason": "dispatch_failed"})
                continue
            c.execute("INSERT OR IGNORE INTO meeting_dossier_sent(event_key, sent_at, title) VALUES(?,?,?)", (ekey, time.time(), ev_title))
            c.commit()
            _upsert_spark(
                fingerprint=f"meeting_prep:{ekey}",
                kind="meeting_dossier",
                company=str(ev.get("company") or "all"),
                title=f"📋 Dossier en {int(round(mins_until))}m · {ev_title}",
                summary=msg_txt[:220],
                channel="telegram",
                target="7838956683",
                draft_text=msg_txt,
                due_at=today_s,
            )
            pushed.append({"event_key": ekey, "title": ev_title, "mins_until": round(mins_until, 1), "delivered": True})
    finally:
        c.close()
    return {"ok": True, "pushed": len(pushed), "items": pushed}


def start_sweeper(interval_sec: int = 60):
    global _SWEEPER_STARTED
    with _SWEEPER_LOCK:
        if _SWEEPER_STARTED:
            return
        _SWEEPER_STARTED = True

    def _loop():
        time.sleep(3)
        while True:
            try:
                run_sweep()
                # Safe: run_auto_chase_ladder is fail-closed when auto_pushes_paused is ON
                run_auto_chase_ladder()
            except Exception as e:
                print(f"[spark-sweeper] warning: {e}", flush=True)
            time.sleep(interval_sec)

    threading.Thread(target=_loop, daemon=True, name="spark-followup-sweeper").start()


# ─────────────────────────────────────────────────────────────────────────────
# Active Queue & Real-Time Pulse Reader
# ─────────────────────────────────────────────────────────────────────────────
def get_active_queue(include_turns: bool = True) -> dict:
    import knowledge_store

    events = knowledge_store.list_events() or []
    tasks = knowledge_store.list_items("tasks", limit=40, open_only=True) or []
    emails = knowledge_store.list_items("emails", limit=15) or []

    c = _con()
    reminders = [
        dict(r) for r in c.execute(
            "SELECT * FROM reminders WHERE status='active' ORDER BY trigger_time ASC LIMIT 30"
        ).fetchall()
    ]
    followups = [
        dict(r) for r in c.execute(
            "SELECT * FROM followups WHERE status IN ('pending', 'open') ORDER BY created_at DESC LIMIT 30"
        ).fetchall()
    ]
    sparks = [
        dict(r) for r in c.execute(
            "SELECT * FROM spark_items WHERE status='pending' ORDER BY created_at DESC LIMIT 20"
        ).fetchall()
    ]
    c.close()

    now_hm = datetime.now().strftime("%Y-%m-%d %H:%M")
    due_reminders = []
    for rem in reminders:
        tt = str(rem.get("trigger_time") or "").strip()
        if tt and len(tt) >= 10 and tt <= now_hm:
            due_reminders.append(rem)

    yellow_items = []
    try:
        import yellow_note_checklist
        yn_all = yellow_note_checklist.list_all_yellow_notes(db_path=_db_path()) or {}
        for bundle in (yn_all.get("tasks_with_notes") or []):
            t_title = ((bundle.get("task") or {}).get("title") or "Nota Amarilla").strip()
            for it in (bundle.get("items") or []):
                if not it.get("checked"):
                    yellow_items.append({**it, "task_title": t_title})
    except Exception:
        pass

    personal_tasks = []
    memories = []
    try:
        import unified_life_os
        ps = unified_life_os.get_personal_space(db_path=_db_path()) or {}
        personal_tasks = [pt for pt in (ps.get("tasks") or []) if pt.get("status") != "completed"]
        memories = unified_life_os.recall(space="all", limit=25, db_path=_db_path()) or []
    except Exception:
        pass

    pending_calls = 0
    try:
        import voice_calls_engine
        vc_info = voice_calls_engine.list_voice_calls(company="all", db_path=Path(_db_path())) or {}
        pending_calls = int(vc_info.get("pending_decisions") or 0)
    except Exception:
        pass

    pending_vip_emails = []
    try:
        import comms_brain
        inb = comms_brain.list_inbox_with_drafts(include_noise=False) or {}
        pending_vip_emails = [
            it for it in (inb.get("items") or [])
            if ((it.get("draft") or {}).get("status") or "").upper() != "SENT"
        ][:8]
    except Exception:
        pass

    computer_commands = []
    computer_pending_cnt = 0
    try:
        import computer_control_bridge
        cov = computer_control_bridge.get_overview(limit_commands=10, include_screenshots=False, db_path=_db_path()) or {}
        computer_commands = cov.get("commands") or []
        computer_pending_cnt = int((cov.get("counts") or {}).get("pending_approval") or 0) + int((cov.get("counts") or {}).get("queued_or_running") or 0)
    except Exception:
        pass

    recent_staff_replies = []
    try:
        import audit_ledger
        al_rep = audit_ledger.list_events(category="reply", limit=10, db_path=_db_path()) or {}
        recent_staff_replies = al_rep.get("events") or []
    except Exception:
        pass

    audit_entries = build_unified_audit_log(limit=40)
    cmd_log = [e for e in audit_entries if e.get("source") == "copilot"][:30] if include_turns else []
    counts = {
        "calendar": len(events),
        "tasks": len(tasks),
        "yellow_note_items": len(yellow_items),
        "personal_tasks": len(personal_tasks),
        "memories": len(memories),
        "reminders": len(reminders),
        "followups": len(followups),
        "emails": len(emails),
        "pending_vip_emails": len(pending_vip_emails),
        "pending_calls": pending_calls,
        "computer_pending": computer_pending_cnt,
        "staff_replies": len(recent_staff_replies),
        "sparks": len(sparks),
        "due_reminders": len(due_reminders),
        "command_log_count": len(audit_entries),
        "total_actionable": len(tasks) + len(reminders) + len(followups) + len(sparks) + len(yellow_items) + len(personal_tasks),
    }

    res = {
        "ok": True,
        "generated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "counts": counts,
        "calendar": events[-15:],
        "tasks": tasks[:25],
        "yellow_note_items": yellow_items[:20],
        "personal_tasks": personal_tasks[:15],
        "memories": memories[:25],
        "reminders": reminders[:20],
        "followups": followups[:20],
        "recent_staff_replies": recent_staff_replies,
        "emails": emails[:10],
        "pending_vip_emails": pending_vip_emails[:6],
        "computer_commands": computer_commands[:8],
        "sparks": sparks[:15],
        "due_reminders": due_reminders[:10],
        "audit_log": audit_entries,
    }
    if include_turns:
        res["recent_turns"] = list_recent_turns(25)
        res["command_log"] = audit_entries[:30]
    return res


def get_pulse() -> dict:
    q = get_active_queue(include_turns=False)
    return {
        "ok": True,
        "ts": time.strftime("%H:%M:%S"),
        "counts": q["counts"],
        "due_reminders": q["due_reminders"],
        "top_sparks": q["sparks"][:5],
        "recent_turns": list_recent_turns(8),
    }


def build_splash_proactive_brief(lang: str = "es") -> dict:
    """Generate a concise proactive opening summary including daily results + pending follow-ups."""
    q = get_active_queue(include_turns=False)
    cnt = q["counts"]
    top_sparks = q["sparks"][:2]
    due = q["due_reminders"]
    next_ev = q["calendar"][-1] if q["calendar"] else None

    if lang == "en":
        parts = [
            f"You have {cnt['calendar']} calendar items, {cnt['tasks']} open tasks, {cnt['emails']} tracked emails, {cnt['pending_calls']} calls needing decision, and {cnt['sparks']} proactive follow-ups ready."
        ]
        if q.get("recent_staff_replies"):
            rep0 = q["recent_staff_replies"][0]
            rep_actor = str(rep0.get("actor") or "Team").strip()
            rep_txt = str(rep0.get("title") or rep0.get("detail") or "")
            rep_txt = re.sub(r"Tarea=[^·]+·\s*", "", rep_txt)
            rep_txt = re.sub(r"Item=[^·]+·\s*", "", rep_txt).strip()
            if rep_txt.lower().startswith(rep_actor.lower() + ":"):
                parts.append(f"Latest staff reply: {rep_txt[:110]}.")
            else:
                parts.append(f"Latest staff reply: {rep_actor} — {rep_txt[:100]}.")
        if due:
            parts.append(f"Due reminder now: {due[0].get('title')}.")
        if next_ev:
            parts.append(f"Latest scheduled event: {next_ev.get('title')} on {next_ev.get('date')} at {next_ev.get('time')}.")
        if top_sparks:
            parts.append(f"Top priority: {top_sparks[0].get('title')}.")
        parts.append("Tell me to call, text, email, add, remind, or remove anything.")
    else:
        parts = [
            f"Tienes {cnt['calendar']} eventos en calendario, {cnt['tasks']} tareas abiertas, {cnt['emails']} correos registrados, {cnt['pending_calls']} llamadas por decidir y {cnt['sparks']} seguimientos proactivos listos."
        ]
        if q.get("recent_staff_replies"):
            rep0 = q["recent_staff_replies"][0]
            rep_actor = str(rep0.get("actor") or "Equipo").strip()
            rep_txt = str(rep0.get("title") or rep0.get("detail") or "")
            rep_txt = re.sub(r"Tarea=[^·]+·\s*", "", rep_txt)
            rep_txt = re.sub(r"Item=[^·]+·\s*", "", rep_txt).strip()
            if rep_txt.lower().startswith(rep_actor.lower() + ":"):
                parts.append(f"Última respuesta del equipo: {rep_txt[:110]}.")
            else:
                parts.append(f"Última respuesta del equipo: {rep_actor} — {rep_txt[:100]}.")
        if due:
            parts.append(f"Recordatorio vencido ahora: {due[0].get('title')}.")
        if next_ev:
            parts.append(f"Próximo en agenda: {next_ev.get('title')} el {next_ev.get('date')} a las {next_ev.get('time')}.")
        if top_sparks:
            parts.append(f"Prioridad inmediata: {top_sparks[0].get('title')}.")
        parts.append("Pídeme llamar, enviar texto o correo, agendar, recordar o quitar cualquier pendiente.")

    return {
        "ok": True,
        "lang": lang,
        "spoken": " ".join(parts),
        "counts": cnt,
        "sparks": q["sparks"][:4],
        "due_reminders": due[:3],
    }


# ─────────────────────────────────────────────────────────────────────────────
# Direct Environment Dispatch Helpers (Explicit CEO Order -> Execute Now)
# ─────────────────────────────────────────────────────────────────────────────
def _dispatch_to_channel(channel: str, target: str, message: str, company: str = "all",
                         contact: dict = None, immediate: bool = True,
                         is_group_target: bool | None = None) -> dict:
    contact = contact or _resolve_contact(target)
    ch = (channel or "whatsapp").lower()
    summary = ""
    ok = True
    extra = {}
    is_resolved_contact = (contact.get("resolved") is not False) and (contact.get("source") != "unresolved")
    raw_cname = str(contact.get("name") or "").strip()
    if not is_resolved_contact and not is_group_target and ("equipo ejecutivo" in raw_cname.lower() or not raw_cname):
        clean_target = "" if "equipo ejecutivo" in str(target or "").lower() else str(target or "").strip()
        target_name = clean_target or "ese contacto"
    else:
        target_name = raw_cname or target or "Contacto"

    if not immediate and ch in ("sms", "whatsapp", "telegram"):
        phone_d = str(contact.get("phone") or "").strip()
        dest_d = phone_d or target_name
        try:
            import text_messaging
            r_dr = text_messaging.create_outgoing_text_draft(
                contact_name=target_name,
                message_text=message,
                to_phone=dest_d,
                company=company,
                channel=ch,
                auto_send=False,
            )
            dr_id = r_dr.get("id")
            if r_dr.get("ok") and dr_id:
                return {
                    "ok": True,
                    "status": "draft",
                    "draft_only": True,
                    "channel": ch,
                    "target": target_name,
                    "draft_id": dr_id,
                    "summary": f"Borrador guardado en {ch.upper()} (#{dr_id}) para {target_name} (no enviado; pendiente aprobación).",
                }
            return {
                "ok": False,
                "status": "failed",
                "draft_only": True,
                "channel": ch,
                "target": target_name,
                "summary": f"No se pudo guardar el borrador en {ch.upper()}: {r_dr.get('error', 'sin ID')}.",
            }
        except Exception as e:
            return {"ok": False, "status": "failed", "draft_only": True, "channel": ch, "target": target_name, "summary": f"Error guardando borrador ({e})."}

    if ch == "call":
        phone = str(contact.get("phone") or "").strip()
        if not phone:
            return {
                "ok": False,
                "channel": ch,
                "target": target_name,
                "unresolved_contact": True,
                "summary": f"No tengo el teléfono de {target_name} registrado. Indícame su número para poder llamar.",
            }
        try:
            import voice_calls_engine
            r = voice_calls_engine.initiate_ai_phone_call(
                contact_name=target_name,
                to_phone=phone,
                objective=message,
                company=company,
                auto_execute=True,
                db_path=Path(_db_path()),
            )
            ok = bool(r.get("ok", False))
            extra["call_id"] = r.get("call_id") or r.get("id")
            extra["live_dispatched"] = bool(r.get("live_dispatched", False))
            if ok:
                summary = f"Llamada IA iniciada a {target_name} ({phone})."
            else:
                summary = f"No se pudo iniciar llamada a {phone}: {r.get('error', 'error de telefonía')}."
        except Exception as e:
            ok = False
            summary = f"Error al iniciar llamada a {phone}: {e}."
    elif ch == "sms":
        phone = str(contact.get("phone") or "").strip()
        if not phone:
            return {
                "ok": False,
                "channel": ch,
                "target": target_name,
                "unresolved_contact": True,
                "summary": f"No tengo el teléfono de {target_name} registrado. Compárteme su número para enviar el SMS.",
            }
        try:
            import text_messaging
            r_sms = text_messaging.send_text_message(
                to_phone=phone,
                message=message,
                company=company,
                channel="sms",
                contact_name=target_name,
            )
            ok = bool(r_sms.get("ok", False))
            dispatch_status = str(r_sms.get("status") or ("accepted" if ok else "failed"))
            gw = r_sms.get("gateway") or {}
            extra["outbound_id"] = r_sms.get("id")
            extra["delivery_confirmed"] = bool(r_sms.get("delivery_confirmed", False))
            summary = (
                f"SMS {'entregado' if dispatch_status == 'delivered' else 'aceptado'} vía {gw.get('provider', 'telnyx')} a {target_name} ({phone})."
                if ok and dispatch_status in ("accepted", "delivered")
                else f"SMS no entregado a {phone}: {gw.get('error') or r_sms.get('error', 'sin configuración SMS')}."
            )
        except Exception as e:
            ok = False
            dispatch_status = "failed"
            summary = f"Error enviando SMS a {phone}: {e}."
    elif ch == "email":
        to_email = str(contact.get("email") or (target if "@" in (target or "") else "")).strip()
        if not to_email:
            return {
                "ok": False,
                "status": "unresolved",
                "channel": ch,
                "target": target_name,
                "unresolved_contact": True,
                "summary": f"No tengo el correo de {target_name} registrado. Dime su email para preparar o enviar el correo.",
            }
        try:
            import ceo_action_brain
            r = ceo_action_brain.draft_or_send_email(
                to_email=to_email,
                subject=f"Seguimiento Ejecutivo · La Jefatura ({company.upper()})",
                body=message,
                company=company,
                send_immediately=immediate,
            )
            ok = bool(r.get("ok", False))
            if immediate:
                sent_ok = bool(r.get("sent_immediately", False))
                ok = ok and sent_ok
                dispatch_status = "sent" if ok else "failed"
            else:
                dispatch_status = "draft" if ok else "failed"
            extra["draft_id"] = r.get("draft_id")
            summary = r.get("message") or (f"Correo enviado a {to_email}." if ok else f"Correo rechazado hacia {to_email}.")
        except Exception as e:
            ok = False
            dispatch_status = "failed"
            summary = f"Error enviando correo a {to_email} ({e})."
    else:
        phone_val = str(contact.get("phone") or "").strip()
        if is_group_target is None:
            is_group_target = is_resolved_contact and bool(re.search(r"\b(all|todos|grupo|group|equipo|team)\b", _norm(target_name)))
        if not phone_val and not is_group_target:
            disp_target = target_name if (is_resolved_contact or target_name != "Equipo Ejecutivo") else "ese contacto"
            return {
                "ok": False,
                "status": "unresolved",
                "channel": ch,
                "target": disp_target,
                "unresolved_contact": True,
                "summary": f"No tengo el teléfono o contacto de {disp_target} registrado. Compárteme su número para enviarle el mensaje.",
            }
        # Strict explicit channel routing — ZERO cross-channel fallback
        dispatch_status = "failed"
        ok = False
        if ch == "whatsapp":
            try:
                import meta_whatsapp
                r_wa = meta_whatsapp.approve_and_send_reply(
                    target=target_name,
                    reply_text=message,
                    human_delay_sec=5,
                )
                ok = bool(r_wa and r_wa.get("ok"))
                dispatch_status = "sent" if ok else "failed"
                summary = (
                    f"WhatsApp enviado a {target_name}."
                    if ok
                    else f"WhatsApp no enviado a {target_name}: {(r_wa or {}).get('error', 'canal no disponible')}."
                )
            except Exception as e:
                ok = False
                dispatch_status = "failed"
                summary = f"Error enviando WhatsApp a {target_name} ({e})."
        elif ch == "telegram":
            try:
                import ceo_action_brain
                r_tx = ceo_action_brain.send_text_or_whatsapp(
                    to_phone=phone_val,
                    message_text=message,
                    channel="telegram",
                    company=company,
                    contact_name=target_name,
                    draft_only=False,
                )
                ok = bool(r_tx.get("ok", False))
                dispatch_status = str(r_tx.get("status") or ("sent" if ok else "failed")).lower()
                summary = r_tx.get("message") or (f"Telegram enviado a {target_name}." if ok else f"Telegram fallido para {target_name}.")
            except Exception as e:
                ok = False
                dispatch_status = "failed"
                summary = f"Error enviando Telegram a {target_name} ({e})."
        else:
            return {"ok": False, "status": "failed", "channel": ch, "target": target_name, "summary": f"Canal no soportado: {ch}"}

    final_status = locals().get("dispatch_status") or ("sent" if ok else "failed")
    if ok and final_status in ("sent", "accepted", "delivered"):
        # Log linked follow-up tracker + active reminder + pending task only on confirmed dispatch
        mon = log_and_arm_followup(
            channel=ch,
            target=target_name,
            message=message,
            company=company,
            summary=summary,
            kind=ch,
            entity_id=str(extra.get("outbound_id") or ""),
            create_pending_task=True,
        )
        if ch == "sms" and extra.get("outbound_id") and mon.get("followup_id"):
            try:
                import text_messaging
                link_res = text_messaging.link_sms_followup(
                    int(extra["outbound_id"]),
                    str(mon["followup_id"]),
                    reminder_id=str(mon.get("reminder_id") or ""),
                )
                extra["followup_link"] = link_res
                if link_res.get("reconciled_failed"):
                    final_status = "failed"
                    ok = False
            except Exception as _lnk_e:
                extra["followup_link"] = {"ok": False, "error": str(_lnk_e)}
        extra.update(mon)
    return {"ok": ok, "status": final_status, "channel": ch, "target": target_name, "summary": summary, **extra}


def log_and_arm_followup(
    channel: str,
    target: str,
    message: str,
    company: str = "all",
    summary: str = "",
    kind: str = "message",
    entity_id: str = "",
    create_pending_task: bool = True,
    hours_ahead: int = 2,
) -> dict:
    """Unified outbound guarantee:
    1) Logs permanently to Audit Ledger (`Bitácora`) when on default DB.
    2) Creates a `followups` monitor (`status='pending'`).
    3) Creates an active `reminders` notification (`status='active'`) so the CEO is alerted if no reply arrives.
    4) Ensures a pending follow-up task exists in `tasks` so nothing sent is left unmonitored.
    """
    ch_clean = str(channel or "message").lower().strip()
    tgt = str(target or "Contacto").strip()[:120]
    msg_preview = str(message or "").strip().replace("\n", " ")[:180]
    due_dt = datetime.now() + timedelta(hours=max(1, int(hours_ahead or 2)))
    due_str = due_dt.strftime("%Y-%m-%d %H:%M")
    due_day = due_dt.strftime("%Y-%m-%d")
    now_ts = time.time()

    fid = "F-" + uuid.uuid4().hex[:8]
    rid = "R-" + uuid.uuid4().hex[:8]
    c = _con()
    c.execute(
        "INSERT INTO followups (id, who, what, deadline, company, status, notes, created_at) VALUES (?,?,?,?,?,?,?,?)",
        (fid, tgt, f"[{ch_clean.upper()}] {msg_preview}", due_str, company or "all", "pending", summary or "Enviado · esperando respuesta", now_ts),
    )
    c.execute(
        "INSERT INTO reminders (id, title, trigger_time, category, company, status, recurrence, created_at) VALUES (?,?,?,?,?,?,?,?)",
        (rid, f"Seguimiento respuesta ({ch_clean.upper()}) de {tgt}: {msg_preview[:75]}", due_str, "followup_monitor", company or "all", "active", "once", now_ts),
    )
    c.commit()
    c.close()

    task_id = ""
    if create_pending_task:
        try:
            import knowledge_store
            task_title = f"Seguimiento [{ch_clean.upper()}] {tgt}: {msg_preview[:72]}"
            existing = [
                t for t in (knowledge_store.list_items("tasks", limit=40) or [])
                if str(t.get("status") or "open") != "done" and tgt.lower() in str(t.get("title") or "").lower() and ch_clean.upper() in str(t.get("title") or "")
            ]
            if existing:
                task_id = str(existing[0].get("id") or "")
            else:
                tk = knowledge_store.add_task(
                    title=task_title,
                    company=company or "all",
                    owner=tgt,
                    due=due_day,
                    source=f"followup_{ch_clean}",
                )
                task_id = str(tk.get("id") or "")
        except Exception:
            task_id = ""

    cur_db = os.path.abspath(_db_path())
    if cur_db == os.path.abspath(_DEFAULT_DB):
        try:
            import audit_ledger
            cat = "call" if ch_clean in ("call", "voice_call", "phone") else "sent"
            audit_ledger.log_event(
                category=cat,
                action=f"sent_with_followup_{ch_clean}",
                title=f"📤 [{ch_clean.upper()}] → {tgt}",
                detail=f"{msg_preview} | Monitoreo: {fid} · Recordatorio: {rid}{f' · Tarea: {task_id}' if task_id else ''}",
                entity_type=kind or ch_clean,
                entity_id=str(entity_id or fid),
                actor="ceo",
                channel=ch_clean,
                status="sent_monitoring",
            )
        except Exception:
            pass

    return {"followup_id": fid, "reminder_id": rid, "followup_task_id": task_id, "followup_due": due_str}


# ─────────────────────────────────────────────────────────────────────────────
# Inline Item Mutations (Remove / Done / Snooze / Approve / Undo / Quick Add)
# ─────────────────────────────────────────────────────────────────────────────
def _mark_turn_cards(item_id: str, new_status: str, undoable: bool = False):
    if not item_id:
        return
    c = _con()
    rows = c.execute("SELECT id, cards_json FROM assistant_turns ORDER BY created_at DESC LIMIT 40").fetchall()
    for r in rows:
        try:
            cards = json.loads(r["cards_json"] or "[]")
        except Exception:
            continue
        changed = False
        for card in cards:
            if str(card.get("id") or "") == str(item_id):
                card["status"] = new_status
                if undoable:
                    card["undoable"] = True
                changed = True
        if changed:
            c.execute("UPDATE assistant_turns SET cards_json=? WHERE id=?", (json.dumps(cards, ensure_ascii=False), r["id"]))
    c.commit()
    c.close()


def handle_item_action(body: dict) -> dict:
    import knowledge_store

    action = str(body.get("action") or "").lower().strip()
    kind = str(body.get("kind") or "").lower().strip()
    item_id = str(body.get("id") or "").strip()

    if action in ("remove", "delete", "cancel"):
        if kind in ("calendar", "event"):
            r = knowledge_store.delete_event(item_id)
            _mark_turn_cards(item_id, "removed", undoable=True)
            return {"ok": bool(r.get("ok", True)), "action": "removed", "kind": "event", "id": item_id}
        if kind == "task":
            r = knowledge_store.delete_task(item_id)
            _mark_turn_cards(item_id, "removed", undoable=True)
            return {"ok": bool(r.get("ok", True)), "action": "removed", "kind": "task", "id": item_id}
        c = _con()
        if kind == "reminder":
            c.execute("DELETE FROM reminders WHERE id=?", (item_id,))
        elif kind == "followup":
            c.execute("DELETE FROM followups WHERE id=?", (item_id,))
        elif kind == "spark":
            c.execute("UPDATE spark_items SET status='dismissed', updated_at=? WHERE id=?", (time.time(), item_id))
        elif kind == "email":
            c.execute("DELETE FROM email_summaries WHERE id=?", (item_id,))
        elif kind == "memory":
            import unified_life_os
            unified_life_os.forget(str(item_id))
        elif kind == "browser_task":
            import unified_life_os
            unified_life_os.update_browser_task(str(item_id), action="cancel")
        elif kind == "computer_command":
            import computer_control_bridge
            computer_control_bridge.decide_command(str(item_id), decision="cancel")
        elif kind == "personal_task":
            c.execute("DELETE FROM personal_tasks WHERE id=?", (int(item_id or 0),))
        c.commit()
        c.close()
        _mark_turn_cards(item_id, "removed", undoable=True)
        return {"ok": True, "action": "removed", "kind": kind, "id": item_id}

    if action in ("done", "complete"):
        if kind == "personal_task":
            import unified_life_os
            r = unified_life_os.toggle_personal_task(int(item_id or 0))
            _mark_turn_cards(str(item_id), "completed", undoable=False)
            return {"ok": bool(r.get("ok", True)), "action": "completed", "kind": "personal_task", "id": item_id}
        if kind == "browser_task":
            import unified_life_os
            r = unified_life_os.update_browser_task(str(item_id), action="approve")
            _mark_turn_cards(str(item_id), "completed", undoable=False)
            return {"ok": bool(r.get("ok", True)), "action": "approved", "kind": "browser_task", "id": item_id}
        if kind == "computer_command":
            import computer_control_bridge
            r = computer_control_bridge.decide_command(str(item_id), decision="approve")
            _mark_turn_cards(str(item_id), "completed", undoable=False)
            return {"ok": bool(r.get("ok", True)), "action": "approved", "kind": "computer_command", "id": item_id}
        if kind == "task":
            r = knowledge_store.update_task(item_id, status="done")
            _mark_turn_cards(item_id, "completed", undoable=False)
            return {"ok": bool(r.get("ok", True)), "action": "completed", "kind": "task", "id": item_id}
        c = _con()
        if kind == "reminder":
            c.execute("UPDATE reminders SET status='done' WHERE id=?", (item_id,))
        elif kind == "followup":
            c.execute("UPDATE followups SET status='done' WHERE id=?", (item_id,))
        elif kind == "spark":
            c.execute("UPDATE spark_items SET status='done', updated_at=? WHERE id=?", (time.time(), item_id))
        c.commit()
        c.close()
        _mark_turn_cards(item_id, "completed", undoable=False)
        return {"ok": True, "action": "completed", "kind": kind, "id": item_id}

    if action in ("update", "edit", "reschedule"):
        new_title = str(body.get("title") or body.get("content") or "").strip()
        new_when = str(body.get("when") or body.get("date") or "").strip()
        new_date, new_time = ("", "")
        if new_when:
            if re.fullmatch(r"\d{4}-\d{2}-\d{2}\s+\d{2}:\d{2}", new_when):
                new_date, new_time = new_when.split()[:2]
            elif re.fullmatch(r"\d{4}-\d{2}-\d{2}", new_when):
                new_date = new_when
            else:
                new_date, new_time = _parse_date_time(new_when, default_minutes_ahead=60)

        if kind in ("calendar", "event"):
            upd = knowledge_store.update_event(
                item_id,
                title=new_title or None,
                date=new_date or None,
                time=new_time or None,
            )
            return {"ok": bool(upd.get("ok")), "action": "updated", "kind": "event", "id": item_id, "title": new_title, "when": new_when}
        if kind == "task":
            upd = knowledge_store.update_task(item_id, title=new_title or None, due=new_date or None)
            return {"ok": bool(upd.get("ok")), "action": "updated", "kind": "task", "id": item_id, "title": new_title, "when": new_date}
        if kind == "personal_task":
            import unified_life_os
            upd = unified_life_os.update_personal_task(int(item_id or 0), title=new_title or None, due_date=new_date or None)
            return {"ok": bool(upd.get("ok")), "action": "updated", "kind": "personal_task", "id": item_id, "title": upd.get("title"), "when": upd.get("due_date")}
        if kind == "memory":
            import unified_life_os
            upd = unified_life_os.update_memory(item_id, content=new_title or None)
            return {"ok": bool(upd.get("ok")), "action": "updated", "kind": "memory", "id": item_id, "title": upd.get("content")}
        c = _con()
        changed = 0
        if kind == "reminder":
            sets, vals = [], []
            if new_title:
                sets.append("title=?"); vals.append(new_title[:220])
            if new_date:
                trig = f"{new_date} {new_time}".strip() if new_time else new_when
                sets.append("trigger_time=?"); vals.append(trig)
            if sets:
                vals.append(item_id)
                changed = c.execute(f"UPDATE reminders SET {', '.join(sets)} WHERE id=?", vals).rowcount
        elif kind == "followup":
            sets, vals = [], []
            if new_title:
                sets.append("what=?"); vals.append(new_title[:220])
            if new_when:
                sets.append("deadline=?"); vals.append(new_when[:32])
            if sets:
                vals.append(item_id)
                changed = c.execute(f"UPDATE followups SET {', '.join(sets)} WHERE id=?", vals).rowcount
        c.commit()
        c.close()
        return {"ok": changed > 0, "action": "updated", "kind": kind, "id": item_id, "title": new_title, "when": new_when}

    if action == "snooze":
        mins = int(body.get("minutes") or 60)
        new_dt = (datetime.now() + timedelta(minutes=mins)).strftime("%Y-%m-%d %H:%M")
        c = _con()
        if kind == "reminder":
            c.execute("UPDATE reminders SET trigger_time=?, status='active' WHERE id=?", (new_dt, item_id))
        elif kind == "followup":
            c.execute("UPDATE followups SET deadline=? WHERE id=?", (new_dt, item_id))
        elif kind == "spark":
            c.execute("UPDATE spark_items SET due_at=?, updated_at=? WHERE id=?", (new_dt, time.time(), item_id))
        c.commit()
        c.close()
        return {"ok": True, "action": "snoozed", "kind": kind, "id": item_id, "new_time": new_dt}

    if action == "approve_send":
        import hashlib as _hl
        import json as _json
        c = _con()
        try:
            c.execute(
                """CREATE TABLE IF NOT EXISTS approval_idempotency (
                    idem_key TEXT PRIMARY KEY,
                    item_id TEXT,
                    channel TEXT,
                    target TEXT,
                    status TEXT,
                    response_json TEXT DEFAULT '',
                    request_fingerprint TEXT DEFAULT '',
                    created_at REAL,
                    updated_at REAL
                )"""
            )
            try:
                c.execute("ALTER TABLE approval_idempotency ADD COLUMN request_fingerprint TEXT DEFAULT ''")
            except Exception:
                pass
            c.commit()
            c.execute("BEGIN IMMEDIATE")
            row = c.execute("SELECT * FROM spark_items WHERE id=?", (item_id,)).fetchone()
            channel = str(body.get("channel") or (row["channel"] if row else "whatsapp")).strip().lower()
            target = str(body.get("target") or (row["target"] if row else "")).strip()
            if "draft_text" in body:
                draft = str(body.get("draft_text") or "").strip()
            else:
                draft = str(row["draft_text"] if row else "").strip()
            company = str(body.get("company") or (row["company"] if row else "all")).strip()
            if not draft:
                c.rollback()
                return {"ok": False, "action": "rejected", "status": "draft", "error": "empty draft", "kind": kind or "spark", "id": item_id}
            if not target:
                c.rollback()
                return {"ok": False, "action": "rejected", "status": "draft", "error": "missing recipient", "kind": kind or "spark", "id": item_id}
            req_fp = _hl.sha256(f"{item_id}|{channel}|{target}|{company}|{draft}".encode("utf-8")).hexdigest()
            idem_key = str(body.get("idempotency_key") or f"appr:{item_id}:{req_fp[:16]}").strip()
            existing_idem = c.execute(
                "SELECT status, response_json, request_fingerprint FROM approval_idempotency WHERE idem_key=?",
                (idem_key,),
            ).fetchone()
            if existing_idem:
                ex_st = str(existing_idem[0] or "").lower()
                stored_raw = existing_idem[1] or ""
                ex_fp = str(existing_idem[2] or "")
                if (not ex_fp) or (ex_fp != req_fp):
                    c.rollback()
                    prev_summary = ""
                    if stored_raw:
                        try:
                            prev_obj = _json.loads(stored_raw)
                            prev_summary = str(prev_obj.get("summary") or prev_obj.get("error") or prev_obj.get("status") or "")
                        except Exception:
                            prev_summary = ""
                    return {
                        "ok": False,
                        "conflict": True,
                        "action": "conflict",
                        "status": "conflict",
                        "error": "idempotency_key_unverified_legacy" if not ex_fp else "idempotency_key_payload_mismatch",
                        "previous_status": ex_st,
                        "previous_summary": prev_summary,
                        "idempotency_key": idem_key,
                    }
                if ex_st in ("in_flight", "sent", "accepted", "delivered"):
                    c.rollback()
                    if stored_raw:
                        try:
                            prev_resp = _json.loads(stored_raw)
                            return {**prev_resp, "duplicate": True, "idempotency_key": idem_key}
                        except Exception:
                            pass
                    return {"ok": False, "duplicate": True, "action": "already_claimed", "status": ex_st, "idempotency_key": idem_key}
            if row and str(row["status"] or "").lower() == "done":
                c.rollback()
                return {"ok": False, "duplicate": True, "action": "already_sent", "status": "done", "kind": kind or "spark", "id": item_id}
            now_idem = time.time()
            c.execute(
                "INSERT OR REPLACE INTO approval_idempotency (idem_key, item_id, channel, target, status, response_json, request_fingerprint, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, 'in_flight', '', ?, ?, ?)",
                (idem_key, item_id, channel, target, req_fp, now_idem, now_idem),
            )
            c.commit()
        except Exception as exc:
            try:
                c.rollback()
            except Exception:
                pass
            return {"ok": False, "action": "failed", "status": "failed", "error": f"idempotency_guard_error:{exc}"}
        finally:
            c.close()

        res = _dispatch_to_channel(channel, target, draft, company=company, immediate=True)
        disp_ok = bool(res.get("ok", False))
        disp_status = str(res.get("status") or ("sent" if disp_ok else "failed")).strip().lower()
        if not disp_ok or disp_status not in ("sent", "accepted", "delivered"):
            fail_payload = {
                "ok": False,
                "action": "failed",
                "status": disp_status if disp_status != "sent" else "failed",
                "error": str(res.get("summary") or res.get("error") or "dispatch_failed"),
                "kind": kind or "spark",
                "id": item_id,
                "dispatch": res,
                "idempotency_key": idem_key,
            }
            c_upd = _con()
            try:
                c_upd.execute(
                    "UPDATE approval_idempotency SET status='failed', response_json=?, updated_at=? WHERE idem_key=?",
                    (_json.dumps(fail_payload, ensure_ascii=False), time.time(), idem_key),
                )
                c_upd.commit()
            finally:
                c_upd.close()
            return fail_payload

        ok_payload = {
            "ok": True,
            "action": disp_status,
            "status": disp_status,
            "kind": kind or "spark",
            "id": item_id,
            "dispatch": res,
            "followup_id": res.get("followup_id"),
            "reminder_id": res.get("reminder_id"),
            "followup_task_id": res.get("followup_task_id"),
            "idempotency_key": idem_key,
        }
        c = _con()
        try:
            c.execute("BEGIN IMMEDIATE")
            if row:
                c.execute("UPDATE spark_items SET status='done', draft_text=?, updated_at=? WHERE id=?", (draft, time.time(), item_id))
            c.execute(
                "UPDATE approval_idempotency SET status=?, response_json=?, updated_at=? WHERE idem_key=?",
                (disp_status, _json.dumps(ok_payload, ensure_ascii=False), time.time(), idem_key),
            )
            c.commit()
        finally:
            c.close()
        _mark_turn_cards(item_id, "completed", undoable=False)
        return ok_payload

    if action == "quick_add":
        title = str(body.get("title") or "").strip()
        if not title:
            return {"ok": False, "error": "empty title"}
        company = str(body.get("company") or _detect_company(title))
        d_str, t_str = _parse_date_time(body.get("when") or title, default_minutes_ahead=60)
        if kind in ("event", "calendar"):
            ev = knowledge_store.add_event(title=title, date=d_str, time_=t_str, duration=30, company=company, source="chat_workspace")
            return {"ok": bool(ev.get("ok")), "action": "added", "kind": "event", "id": ev.get("id"), "title": title, "when": f"{d_str} {t_str}"}
        if kind == "reminder":
            rid = "R-" + uuid.uuid4().hex[:8]
            c = _con()
            c.execute(
                "INSERT INTO reminders (id, title, trigger_time, category, company, status, recurrence, created_at) VALUES (?,?,?,?,?,?,?,?)",
                (rid, title, f"{d_str} {t_str}", "ceo", company, "active", "once", time.time()),
            )
            c.commit()
            c.close()
            return {"ok": True, "action": "added", "kind": "reminder", "id": rid, "title": title, "when": f"{d_str} {t_str}"}
        tk = knowledge_store.add_task(title=title, company=company, owner="CEO", due=d_str, source="chat_workspace")
        return {"ok": bool(tk.get("ok")), "action": "added", "kind": "task", "id": tk.get("id"), "title": title, "when": d_str}

    if action == "undo":
        # Restore a recently removed task/event/reminder/followup
        title = str(body.get("title") or "").strip()
        if not title:
            return {"ok": False, "error": "nothing to undo"}
        return handle_item_action({"action": "quick_add", "kind": kind or "task", "title": title, "when": body.get("when", "")})

    return {"ok": False, "error": f"unknown action: {action}"}


# ─────────────────────────────────────────────────────────────────────────────
# Fuzzy Removal / Completion Engine (Natural Language in Chat & Splash Voice)
# ─────────────────────────────────────────────────────────────────────────────
def _fuzzy_remove_or_complete(cmd: str, is_complete: bool = False, lang: str = "es") -> dict:
    import knowledge_store

    low = _norm(cmd)
    want_event = bool(re.search(r"\b(cita|reunion|evento|calendario|agenda|meeting|event|calendar|appointment)\b", low))
    want_rem = bool(re.search(r"\b(recordatorio|alarma|aviso|reminder|alarm)\b", low))
    want_fu = bool(re.search(r"\b(seguimiento|follow.?up|pendiente)\b", low))
    want_task = bool(re.search(r"\b(tarea|task|to.?do|pendiente)\b", low))
    want_last = bool(re.search(r"\b(ultimo|ultima|reciente|last|latest|newest)\b", low))
    want_first = bool(re.search(r"\b(primero|primera|first)\b", low))

    # Build searchable candidate pool
    q = get_active_queue(include_turns=False)
    pool = []
    if want_event or not (want_rem or want_task or want_fu):
        for ev in q["calendar"]:
            pool.append(("event", ev.get("id"), f"{ev.get('title','')} ({ev.get('date','')} {ev.get('time','')})".strip(), ev.get("title", ""), f"{ev.get('date','')} {ev.get('time','')}"))
    if want_rem or not (want_event or want_task or want_fu):
        for r in q["reminders"]:
            pool.append(("reminder", r.get("id"), f"{r.get('title','')} ({r.get('trigger_time','')})".strip(), r.get("title", ""), r.get("trigger_time", "")))
    if want_task or not (want_event or want_rem or want_fu):
        for t in q["tasks"]:
            pool.append(("task", t.get("id"), f"{t.get('title','')} ({t.get('due','')})".strip(), t.get("title", ""), t.get("due", "")))
    if want_fu or not (want_event or want_rem or want_task):
        for f in q["followups"]:
            pool.append(("followup", f.get("id"), f"{f.get('who','')}: {f.get('what','')}", f"{f.get('who','')} {f.get('what','')}", f.get("deadline", "")))
        for sp in q["sparks"]:
            pool.append(("spark", sp.get("id"), sp.get("title", ""), f"{sp.get('title','')} {sp.get('summary','')}", sp.get("due_at", "")))

    if not pool:
        msg = "No encontré elementos activos para modificar." if lang == "es" else "No active items found to update."
        return {"ok": True, "matched": False, "reply": msg, "cards": []}

    # Strip command filler words to extract target tokens
    stop = {
        "quita", "quitar", "elimina", "eliminar", "borra", "borrar", "cancela", "cancelar",
        "remueve", "remover", "saca", "sacar", "marca", "marcar", "completa", "completar",
        "como", "hecha", "hecho", "listo", "lista", "remove", "delete", "cancel", "clear",
        "drop", "mark", "done", "complete", "finish", "la", "el", "los", "las", "de", "del",
        "en", "mi", "the", "my", "from", "tarea", "task", "cita", "reunion", "evento",
        "meeting", "event", "calendario", "calendar", "recordatorio", "reminder", "seguimiento",
        "followup", "por", "favor", "please", "chat", "area", "ultimo", "ultima", "last", "first",
    }
    tokens = [tok for tok in re.findall(r"[a-z0-9:]+", low) if len(tok) >= 2 and tok not in stop]

    chosen = None
    best_score = -1
    for item in pool:
        kind, iid, label, raw_title, when_str = item
        if iid and iid.lower() in low:
            chosen = item
            best_score = 999
            break
        hay = _norm(label + " " + raw_title + " " + when_str)
        score = sum(2 if tok in hay else 0 for tok in tokens)
        if score > best_score:
            best_score = score
            chosen = item

    if best_score <= 0:
        if want_last:
            chosen = pool[-1]
        elif want_first:
            chosen = pool[0]
        else:
            # Show top 4 candidates as clickable cards so the CEO can remove with 1 tap!
            cards = [
                {
                    "kind": it[0], "id": it[1], "title": it[3] or it[2], "when": it[4],
                    "status": "candidate", "can_remove": True, "can_complete": it[0] != "event",
                }
                for it in pool[:4]
            ]
            msg = (
                "No estoy 100% seguro cuál quieres quitar; aquí tienes los elementos activos para borrar en 1 clic:"
                if lang == "es"
                else "Here are your active items — tap ✕ on the one you want to remove:"
            )
            return {"ok": True, "matched": False, "reply": msg, "cards": cards}

    kind, iid, label, raw_title, when_str = chosen
    act = "done" if (is_complete and kind != "event") else "remove"
    handle_item_action({"action": act, "kind": kind, "id": iid})

    verb_es = "Completado" if act == "done" else "Eliminado"
    verb_en = "Completed" if act == "done" else "Removed"
    reply = (
        f"✅ {verb_es} ({kind}): «{raw_title or label}»."
        if lang == "es"
        else f"✅ {verb_en} ({kind}): '{raw_title or label}'."
    )
    card = {
        "kind": kind,
        "id": iid,
        "title": raw_title or label,
        "when": when_str,
        "status": "completed" if act == "done" else "removed",
        "undoable": act == "remove",
    }
    return {"ok": True, "matched": True, "reply": reply, "cards": [card]}


def _fuzzy_update_item(cmd: str, lang: str = "es") -> dict:
    """Match an existing event/task/reminder/memory by name and update it in place without creating duplicates."""
    low = _norm(cmd)
    want_event = bool(re.search(r"\b(cita|reunion|evento|calendario|agenda|meeting|event|calendar|appointment)\b", low))
    want_rem = bool(re.search(r"\b(recordatorio|alarma|aviso|reminder|alarm)\b", low))
    want_task = bool(re.search(r"\b(tarea|task|pendiente|to.?do)\b", low))
    want_mem = bool(re.search(r"\b(memoria|recuerdo|memory)\b", low))

    q = get_active_queue(include_turns=False)
    pool = []
    if want_event or not (want_rem or want_task or want_mem):
        for ev in q.get("calendar") or []:
            pool.append(("event", ev.get("id"), ev.get("title", ""), f"{ev.get('date','')} {ev.get('time','')}".strip()))
    if want_rem or not (want_event or want_task or want_mem):
        for r in q.get("reminders") or []:
            pool.append(("reminder", r.get("id"), r.get("title", ""), r.get("trigger_time", "")))
    if want_task or not (want_event or want_rem or want_mem):
        for t in q.get("tasks") or []:
            pool.append(("task", t.get("id"), t.get("title", ""), t.get("due", "")))
        for pt in q.get("personal_tasks") or []:
            pool.append(("personal_task", pt.get("id"), pt.get("title", ""), pt.get("due_date", "")))
    if want_mem or not (want_event or want_rem or want_task):
        for m in q.get("memories") or []:
            pool.append(("memory", m.get("id"), m.get("content", ""), m.get("space", "business")))

    if not pool:
        msg = "No encontré ningún elemento activo para actualizar." if lang == "es" else "No active items found to update."
        return {"ok": True, "matched": False, "reply": msg, "cards": [], "ui": {"refresh_workspace": True}}

    stop = {
        "mueve", "mover", "reprograma", "reprogramar", "cambia", "cambiar", "actualiza", "actualizar",
        "edita", "editar", "pospon", "posponer", "reschedule", "move", "change", "update", "edit",
        "la", "el", "los", "las", "de", "del", "al", "a", "para", "por", "mi", "my", "the", "to",
        "cita", "reunion", "evento", "calendario", "meeting", "appointment", "event", "tarea", "task",
        "recordatorio", "reminder", "memoria", "memory", "hora", "fecha", "time", "date", "manana", "tomorrow", "hoy", "today",
    }
    tokens = [tok for tok in re.findall(r"[a-z0-9]+", low) if len(tok) >= 2 and tok not in stop and not tok.isdigit()]

    chosen = None
    best_score = -1.0
    for item in reversed(pool):
        kind, iid, raw_title, old_when = item
        if iid and str(iid).lower() in low:
            chosen = item
            best_score = 999.0
            break
        hay = _norm(f"{raw_title} {old_when}")
        hits = sum(1 for tok in tokens if tok in hay)
        sc = hits * 2.0 + (hits / max(1, len(raw_title.split())))
        if hits > 0 and sc > best_score:
            best_score = sc
            chosen = item

    if best_score <= 0 and len(pool) > 0:
        chosen = pool[-1] if chosen is None else chosen
    if not chosen or (best_score <= 0 and len(tokens) > 0 and len(pool) > 1):
        cards = [
            {"kind": it[0], "id": it[1], "title": it[2], "when": it[3], "status": "candidate", "can_edit": True, "can_remove": True}
            for it in pool[:4]
        ]
        msg = (
            "Dime cuál de estos quieres modificar, o pulsa ✏️ Editar en la tarjeta:"
            if lang == "es"
            else "Tap ✏️ Edit on the item you want to update:"
        )
        return {"ok": True, "matched": False, "reply": msg, "cards": cards, "ui": {"refresh_workspace": True}}

    kind, iid, old_title, old_when = chosen
    new_d, new_t = _parse_date_time(cmd, default_minutes_ahead=60)
    has_time_hint = bool(re.search(r"(\d{1,2}(?::\d{2})?\s*(?:am|pm)?|\bmanana\b|\btomorrow\b|\bpasado\b|\bhoy\b|\btoday\b|20\d{2}-\d{2}-\d{2})", low))
    new_when = (f"{new_d} {new_t}" if kind in ("event", "reminder") else new_d) if has_time_hint else ""

    m_ren = re.search(r"(?:por|nuevo(?:\s+t[ií]tulo)?|rename(?:\s+to)?|to:)\s*[«\"']?([^»\"'\n]{3,120})[»\"']?$", cmd, re.I)
    new_title = m_ren.group(1).strip() if m_ren else ""
    if kind == "memory" and not new_title:
        m_mem = re.search(r"(?:memoria|recuerdo|memory)[^:]*[:\-]\s*(.+)$", cmd, re.I)
        if m_mem:
            new_title = m_mem.group(1).strip()

    if not new_when and not new_title:
        return {
            "ok": True,
            "matched": True,
            "reply": (
                f"Encontré «{old_title}» ({old_when}). Usa el botón ✏️ Editar abajo o dime a qué fecha/hora quieres moverlo."
                if lang == "es"
                else f"Found '{old_title}' ({old_when}). Tap ✏️ Edit below or tell me the new date/time."
            ),
            "cards": [{"kind": kind, "id": iid, "title": old_title, "when": old_when, "can_edit": True, "can_remove": True}],
            "ui": {"refresh_workspace": True},
        }

    handle_item_action({"action": "update", "kind": kind, "id": iid, "title": new_title, "when": new_when})
    final_title = new_title or old_title
    final_when = new_when or old_when
    reply = (
        f"✏️ Actualizado ({kind}): «{final_title}» → {final_when}."
        if lang == "es"
        else f"✏️ Updated ({kind}): '{final_title}' → {final_when}."
    )
    target_view = "co:personal" if kind in ("memory", "personal_task") else "tab:tasks_cal"
    return {
        "ok": True,
        "matched": True,
        "reply": reply,
        "cards": [{"kind": kind, "id": iid, "title": final_title, "when": final_when, "status": "updated", "can_edit": True, "can_remove": True}],
        "ui": {"refresh_workspace": True, "refresh_calendar": True, "open_workspace_view": target_view},
    }


# ─────────────────────────────────────────────────────────────────────────────
# Auto-Fill Calendar from Open Tasks & Follow-Ups
# ─────────────────────────────────────────────────────────────────────────────
def _autofill_calendar(lang: str = "es") -> dict:
    import knowledge_store

    q = get_active_queue(include_turns=False)
    existing_titles = {_norm(e.get("title", "")) for e in q["calendar"]}
    candidates = []
    for sp in q["sparks"][:3]:
        candidates.append((sp.get("title", ""), sp.get("company", "all"), sp.get("summary", "")))
    for t in q["tasks"][:3]:
        if len(candidates) >= 4:
            break
        candidates.append((t.get("title", ""), t.get("company", "all"), "Bloque agendado automáticamente desde tareas abiertas."))

    slot_dt = (datetime.now() + timedelta(hours=1)).replace(minute=0, second=0, microsecond=0)
    if slot_dt.hour >= 19:
        slot_dt = (datetime.now() + timedelta(days=1)).replace(hour=9, minute=30, second=0, microsecond=0)

    created_cards = []
    for title, comp, notes in candidates:
        clean_t = re.sub(r"^⏰\s*\[REMINDER\]\s*", "", str(title or "")).strip()
        if not clean_t or _norm(clean_t) in existing_titles:
            continue
        d_str = slot_dt.strftime("%Y-%m-%d")
        t_str = slot_dt.strftime("%H:%M")
        ev = knowledge_store.add_event(
            title=clean_t[:110], date=d_str, time_=t_str, duration=30, company=comp,
            notes=notes[:240], source="spark_autofill",
        )
        if ev.get("ok"):
            existing_titles.add(_norm(clean_t))
            created_cards.append({
                "kind": "event",
                "id": ev.get("id"),
                "title": clean_t[:110],
                "when": f"{d_str} {t_str}",
                "company": comp,
                "status": "added",
                "can_remove": True,
            })
            slot_dt += timedelta(minutes=45)

    if not created_cards:
        msg = (
            "Tu calendario ya tiene cubiertos tus pendientes prioritarios de hoy."
            if lang == "es"
            else "Your calendar already covers today's priority items."
        )
        return {"ok": True, "reply": msg, "cards": []}

    msg = (
        f"📅 Listo: llené tu calendario con {len(created_cards)} bloques de seguimiento basados en tus pendientes reales."
        if lang == "es"
        else f"📅 Done: filled your calendar with {len(created_cards)} follow-up blocks from your active priorities."
    )
    return {"ok": True, "reply": msg, "cards": created_cards}


# ─────────────────────────────────────────────────────────────────────────────
# Unified Live Turn Router (Splash 3D Voice + Interactive Chat Workspace)
# ─────────────────────────────────────────────────────────────────────────────
def _build_all_pending_roll_up(lang: str = "es") -> tuple[str, list[dict], dict]:
    """Assemble ALL pending items across Calendar, Tasks, Yellow Note, Reminders, Follow-ups, Personal, Emails, Calls & PC."""
    q = get_active_queue(include_turns=False)
    cnt = q.get("counts") or {}
    cards: list[dict] = []

    for r in (q.get("reminders") or [])[:4]:
        cards.append({"kind": "reminder", "id": r.get("id"), "title": r.get("title"), "when": r.get("trigger_time"), "status": "active", "can_snooze": True, "can_complete": True, "can_edit": True, "can_remove": True})
    for ev in (q.get("calendar") or [])[-4:]:
        cards.append({"kind": "event", "id": ev.get("id"), "title": ev.get("title"), "when": f"{ev.get('date','')} {ev.get('time','')}".strip(), "status": "scheduled", "can_edit": True, "can_remove": True})
    for yn in (q.get("yellow_note_items") or [])[:4]:
        cards.append({"kind": "yellow_note", "id": yn.get("item_id"), "title": f"📒 {yn.get('text')}", "summary": f"{yn.get('tag_label_es') or ''} · {yn.get('task_title') or ''}", "when": "Nota Amarilla"})
    for t in (q.get("tasks") or [])[:4]:
        cards.append({"kind": "task", "id": t.get("id"), "title": t.get("title"), "when": t.get("due") or "Hoy", "status": "pending", "can_complete": True, "can_edit": True, "can_remove": True})
    for pt in (q.get("personal_tasks") or [])[:3]:
        cards.append({"kind": "personal_task", "id": pt.get("id"), "title": f"🏡 {pt.get('title')}", "when": pt.get("due_date") or "Vida Privada", "status": "pending", "can_complete": True, "can_edit": True, "can_remove": True})
    for f in (q.get("followups") or [])[:3]:
        cards.append({"kind": "followup", "id": f.get("id"), "title": f"{f.get('who','')}: {f.get('what','')}", "when": f.get("deadline") or "", "status": f.get("status") or "open", "can_complete": True, "can_edit": True, "can_remove": True})
    for pc in (q.get("computer_commands") or [])[:2]:
        if pc.get("status") in ("pending_approval", "queued"):
            cards.append({"kind": "computer_command", "id": pc.get("cmd_id"), "title": pc.get("title"), "when": pc.get("status"), "status": pc.get("status"), "can_complete": pc.get("status") == "pending_approval", "can_remove": True})

    if lang == "en":
        reply = (
            f"📌 Full Pending Summary: {cnt.get('tasks', 0)} tasks, {cnt.get('yellow_note_items', 0)} Yellow Note items, "
            f"{cnt.get('calendar', 0)} appointments, {cnt.get('reminders', 0)} reminders, "
            f"{cnt.get('followups', 0)} follow-ups, {cnt.get('personal_tasks', 0)} personal tasks, "
            f"{cnt.get('pending_vip_emails', 0)} VIP emails, {cnt.get('pending_calls', 0)} pending calls, "
            f"and {cnt.get('computer_pending', 0)} PC actions. Edit, complete, or remove any item right here:"
        )
    else:
        reply = (
            f"📌 Resumen Total Pendiente: {cnt.get('tasks', 0)} tareas, {cnt.get('yellow_note_items', 0)} puntos en Nota Amarilla, "
            f"{cnt.get('calendar', 0)} citas en calendario, {cnt.get('reminders', 0)} recordatorios, "
            f"{cnt.get('followups', 0)} seguimientos, {cnt.get('personal_tasks', 0)} personales, "
            f"{cnt.get('pending_vip_emails', 0)} correos VIP, {cnt.get('pending_calls', 0)} llamadas por decidir "
            f"y {cnt.get('computer_pending', 0)} órdenes PC. Puedes editar, completar o quitar cualquiera aquí:"
        )
    return reply, cards, {"refresh_workspace": True, "refresh_calendar": True}


_STOP_VOICE_RE = re.compile(
    r"^(?:por\s+favor\s+|oye\s+|hey\s+|ok\s+|okay\s+|ya\s+)?(?:stop|parar|para|pausa|callate|cállate|silencio|basta|detente|espera|quiet|shut\s+up|mute|no\s+hables|calla|shh)(?:\s+(?:por\s+favor|please|ya|ahora|now|talking|speaking))?[!.\s]*$",
    re.I,
)


def _make_spoken_summary(text: str, lang: str = "es", max_chars: int = 340) -> str:
    """Distill a structured display reply into a concise, human-paced spoken summary."""
    raw = (text or "").strip()
    if not raw:
        return ""
    lines = [re.sub(r"^\s*[-•*✅📌📋📞📅⏰🌐💻🧠⚠️🔇]+\s*", "", ln).strip() for ln in raw.splitlines() if ln.strip()]
    joined = ". ".join(lines)
    joined = re.sub(r"\s+", " ", joined)
    joined = re.sub(r"\.{2,}", ".", joined).strip()
    if len(joined) <= max_chars:
        return joined
    cut = joined[:max_chars]
    last_dot = max(cut.rfind(". "), cut.rfind("! "), cut.rfind("? "))
    if last_dot > 120:
        return cut[: last_dot + 1].strip()
    return cut.rsplit(" ", 1)[0].strip() + "."


def handle_live_turn(command: str, channel: str = "chat", lang: str = "es", samples_dir: str = "") -> dict:
    import ceo_action_brain
    import knowledge_store

    cmd = (command or "").strip()
    if not cmd:
        return {"ok": False, "error": "empty command", "channel": channel, "dev_escalation": None}

    lang = "en" if str(lang).lower().startswith("en") else "es"
    low = _norm(cmd)

    # 0. Instant Stop / Silence Guard ("stop", "parar", "cállate", "silencio", "basta")
    if _STOP_VOICE_RE.match(low):
        reply = (
            "🔇 En silencio. Toca o háblame cuando quieras continuar."
            if lang == "es"
            else "🔇 Paused and silent. Tap or speak whenever you're ready."
        )
        queue_counts = get_active_queue(include_turns=False)["counts"]
        return {
            "ok": True,
            "action": "stop_voice",
            "silent": True,
            "reply": reply,
            "spoken_summary": "",
            "cards": [],
            "ui": {"stop_audio": True},
            "counts": queue_counts,
            "grounded": True,
            "channel": channel,
            "dev_escalation": None,
        }

    record_turn(channel, "user", cmd, cards=[], lang=lang)

    reply = ""
    cards: list[dict] = []
    action = "live_turn"
    ui_hints: dict = {"refresh_calendar": True, "refresh_memory": True, "refresh_queue": True, "refresh_workspace": True}
    dev_esc_or_none = None

    # 0a. Fast El Jefesito UI/system control commands (theme, lang, close day, print, name)
    try:
        import jefesito
        ctl = jefesito.control(cmd, lang=lang)
    except Exception:
        ctl = None
    if ctl and isinstance(ctl, dict) and ctl.get("reply"):
        reply = ctl["reply"]
        action = "control"
        if ctl.get("ui"):
            ui_hints.update(ctl["ui"])
        turn = record_turn(channel, "assistant", reply, cards=cards, lang=lang)
        queue_counts = get_active_queue(include_turns=False)["counts"]
        return {
            "ok": True,
            "action": action,
            "reply": reply,
            "cards": cards,
            "turn": turn,
            "ui": ui_hints,
            "counts": queue_counts,
            "grounded": True,
            "channel": channel,
            "dev_escalation": None,
        }

    # 0a-2. Paired CEO Computer / Machine Control ("abre excel en mi pc", "toma captura de mi computadora", "lock my pc")
    try:
        import computer_control_bridge
        if computer_control_bridge.is_computer_command(cmd):
            cc = computer_control_bridge.execute_natural_command(cmd, requested_via=channel, lang=lang)
            reply = cc.get("reply") or ""
            cards = cc.get("cards") or []
            if cc.get("ui"):
                ui_hints.update(cc["ui"])
            turn = record_turn(channel, "assistant", reply, cards=cards, lang=lang)
            queue_counts = get_active_queue(include_turns=False)["counts"]
            return {
                "ok": bool(cc.get("ok", True)),
                "action": "computer_control",
                "command_record": cc.get("command"),
                "reply": reply,
                "cards": cards,
                "turn": turn,
                "ui": ui_hints,
                "counts": queue_counts,
                "grounded": True,
                "channel": channel,
                "dev_escalation": None,
            }
    except Exception:
        pass

    # 0b. Approval-gated browser portal automation ("portal https://...", "automatiza en navegador...")
    if re.search(r"https?://", cmd) and re.search(r"\b(portal|navegador|browser|descarga|download|automatiza)\b", low):
        import unified_life_os
        m_u = re.search(r"(https?://[^\s]+)", cmd)
        bt = unified_life_os.queue_browser_task(portal_url=m_u.group(1), goal=cmd, space="business")
        cards = [{"kind": "browser_task", "id": bt["id"], "title": f"🌐 {bt['portal_url']}", "summary": bt["goal"], "when": "Pendiente Aprobación CEO", "can_complete": True, "can_remove": True}]
        reply = f"🌐 Tarea de portal web #{bt['id']} en cola de aprobación Mode C ({bt['portal_url']}). Aprueba en 1 clic para ejecutar."
        action = "browser_task_queued"
        turn = record_turn(channel, "assistant", reply, cards=cards, lang=lang)
        queue_counts = get_active_queue(include_turns=False)["counts"]
        return {
            "ok": True,
            "action": action,
            "reply": reply,
            "cards": cards,
            "turn": turn,
            "ui": ui_hints,
            "counts": queue_counts,
            "grounded": True,
            "channel": channel,
            "dev_escalation": None,
        }

    # 0b-1b. Full Executive Assistant Help / Nexus Repo / Real-Time Camera Architecture Q&A
    if re.search(r"\b(que\s+puedes\s+hacer|como\s+me\s+ayudas|ayuda\s+completa|full\s+help|what\s+can\s+you\s+do|capabilities|funciones\s+del\s+asistente)\b", low):
        import nexus_ingest
        nx_s = (nexus_ingest.summary() or {}).get("kpis") or {}
        reply = (
            "🤖 Soy tu Asistente Ejecutivo Virtual con control completo y seguro:\n"
            f"• Empresas en vivo: UNITEC USA, BuildingApp, Espacios Importados, 55 Cámaras Hik-Connect y Nexus CRM ({nx_s.get('leads_activos', 0)} leads · ${nx_s.get('pipeline_total_estimado_usd', 0):,.0f} USD).\n"
            "• Correos y Mensajes: Refresco Gmail/Hotmail/Hostinger sin marcar como leído (BODY.PEEK) y preparo borradores editables en Email, WhatsApp, Telegram y SMS.\n"
            "• Seguimiento Total: Todo correo, mensaje, llamada o tarea enviada queda en Bitácora con monitor de seguimiento, recordatorio automático (+2h) y tarea pendiente hasta recibir respuesta.\n"
            "• Control de Dispositivos: Manejo tu Mac (Freefall), Windows y Apple iPhone (Atajos Siri) con aprobación Mode C de 1 clic y Freno de Emergencia."
            if lang == "es"
            else
            "🤖 I am your Executive Virtual Assistant with full security-gated control:\n"
            f"• Live Companies: UNITEC USA, BuildingApp, Espacios Importados, 55 Hik-Connect Cameras, and Nexus CRM ({nx_s.get('leads_activos', 0)} leads · ${nx_s.get('pipeline_total_estimado_usd', 0):,.0f} USD).\n"
            "• Unread-Safe Email & Texts: I auto-refresh IMAP via readonly BODY.PEEK and prepare editable drafts across Email, WhatsApp, Telegram, and SMS.\n"
            "• Follow-Up Monitor: Every sent message, email, call, or task logs to the Audit Ledger with an active follow-up reminder and pending task.\n"
            "• Computer & Phone Control: Windows, Mac (Freefall), and iPhone (Siri Shortcuts) protected by 1-click Mode C approval and Emergency Stop."
        )
        turn = record_turn(channel, "assistant", reply, cards=[], lang=lang)
        queue_counts = get_active_queue(include_turns=False)["counts"]
        return {
            "ok": True,
            "action": "executive_help",
            "reply": reply,
            "spoken_summary": _make_spoken_summary(reply, lang=lang, max_chars=380),
            "cards": [],
            "turn": turn,
            "ui": ui_hints,
            "counts": queue_counts,
            "grounded": True,
            "channel": channel,
            "dev_escalation": None,
        }
    # 0b-1c. Garmin + TrainingPeaks + Readiness + Vida Privada Executive Coach Q&A
    if re.search(r"\b(training\s*peaks?|trainingpeaks|garmin|oura|readiness|hrv|entreno|entrenamiento|entrenar|tss|vida\s+privada|suplementos?|macros)\b", low):
        import unified_life_os
        w_ov = unified_life_os.get_wellness_overview()
        tr = w_ov.get("training") or {}
        s7 = tr.get("summary_7d") or {}
        rd = w_ov.get("readiness") or {}
        td = w_ov.get("today") or {}
        today_w = tr.get("today_workouts") or []
        up_w = tr.get("upcoming_7d") or []
        rd_txt = f"{rd['score']}/100 ({rd.get('label_es','')})" if rd.get("score") is not None else "Sin datos hoy (conecta Oura/Garmin o registra sueño/HRV)"
        today_plan_txt = (
            ", ".join(f"{w['sport']}: {w['title']} ({int(w.get('planned_duration_min') or w.get('actual_duration_min') or 0)} min, {w['status']})" for w in today_w)
            if today_w
            else "Sin sesión cargada para hoy"
        )
        comp_txt = f" · Cumplimiento plan: {s7['compliance_pct']}%" if s7.get("compliance_pct") is not None else ""
        reply = (
            f"🏃‍♂️ Resumen Vida Privada · Garmin & TrainingPeaks:\n"
            f"• Readiness Hoy: {rd_txt} (Sueño: {td.get('sleep_hours') or 'N/D'}h · HRV: {td.get('hrv_ms') or 'N/D'} ms).\n"
            f"• Entrenamiento Hoy: {today_plan_txt}.\n"
            f"• Realizado (Últimos 7 días): {s7.get('completed_sessions', 0)} sesiones · {s7.get('completed_hours', 0)}h · {s7.get('distance_km', 0)} km · {int(s7.get('tss_completed') or 0)} TSS{comp_txt}.\n"
            f"• Próximas sesiones planificadas (7d): {len(up_w)} en cola.\n"
            f"• Recomendación IA: {tr.get('coach_brief_es', '')}"
        )
        ui_hints["open_workspace_view"] = "co:personal"
        turn = record_turn(channel, "assistant", reply, cards=[], lang=lang)
        queue_counts = get_active_queue(include_turns=False)["counts"]
        return {
            "ok": True,
            "action": "training_wellness_brief",
            "reply": reply,
            "spoken_summary": _make_spoken_summary(reply, lang=lang, max_chars=360),
            "cards": [],
            "turn": turn,
            "ui": ui_hints,
            "counts": queue_counts,
            "grounded": True,
            "channel": channel,
            "dev_escalation": None,
        }
    if re.search(r"\b(muestrame|revisa|ver|ensename|traeme|show|review|open|check)\b.*\b(logs?|auditoria|audit|historial|registro)\b|\b(que\s+hiciste\s+hoy|what\s+did\s+you\s+do|activity\s+log)\b", low):
        import unified_life_os
        audit = build_unified_audit_log(limit=25)
        mems = unified_life_os.recall(space="all", limit=15)
        cards = [
            {"kind": "memory", "id": m["id"], "title": m["content"], "when": f"Memoria · {m['space'].upper()}", "can_edit": True, "can_remove": True}
            for m in mems[:3]
        ] + [
            {"kind": "spark", "id": a.get("id"), "title": a.get("command", "")[:95], "summary": a.get("outcome", "")[:140], "when": f"{a.get('status_label','')} · {a.get('time_label','')}"}
            for a in audit[:4]
        ]
        reply = (
            f"📋 Auditoría Lista: {len(audit)} eventos en registro y {len(mems)} recuerdos en memoria. Abrí la pestaña «📋 Registro» para ver y editar todo:"
            if lang == "es"
            else f"📋 Audit Ledger Ready: {len(audit)} logged actions and {len(mems)} saved memories. Opened the '📋 Log' tab for you:"
        )
        ui_hints["open_copilot_tab"] = "log"
        turn = record_turn(channel, "assistant", reply, cards=cards, lang=lang)
        queue_counts = get_active_queue(include_turns=False)["counts"]
        return {"ok": True, "action": "review_logs", "reply": reply, "cards": cards, "audit_log": audit, "memories": mems, "turn": turn, "ui": ui_hints, "counts": queue_counts, "grounded": True, "channel": channel, "dev_escalation": None}

    # 0b-2. Deterministic All-Pending Roll-up ("bring all tasks, appointments, reminders, pending")
    if (
        re.search(r"\b(traeme|muestrame|dame|cuales\s+son|bring|show|list|get|what\s+are)\b", low)
        and re.search(r"\b(pendientes?|tareas?|citas?|recordatorios?|appointments?|reminders?|pending|everything|todo)\b", low)
        and not re.search(r"\b(agrega|crea|anade|pon|agenda|nueva|add|create|schedule|set|llama|call|envia|send|quita|borra|elimina|mueve|reprograma)\b", low)
    ):
        reply, cards, extra_ui = _build_all_pending_roll_up(lang=lang)
        ui_hints.update(extra_ui)
        turn = record_turn(channel, "assistant", reply, cards=cards, lang=lang)
        queue_counts = get_active_queue(include_turns=False)["counts"]
        return {"ok": True, "action": "list_queue", "reply": reply, "cards": cards, "turn": turn, "ui": ui_hints, "counts": queue_counts, "grounded": True, "channel": channel, "dev_escalation": None}

    # 0b-3. Deterministic In-Place Reschedule / Edit ("move meeting to 4pm", "reprograma la cita", "edita la memoria")
    if re.search(r"\b(reprograma(?:r)?|mueve|mover|cambia(?:r)?\s+(?:la\s+)?(?:hora|fecha|cita|reunion|tarea|recordatorio)|pospon(?:er)?|actualiza(?:r)?\s+(?:la\s+|el\s+)?(?:cita|reunion|tarea|recordatorio|memoria|recuerdo)|reschedule|move\s+(?:the\s+|my\s+)?(?:meeting|appointment|event|task|reminder)|update\s+(?:the\s+|my\s+)?(?:meeting|appointment|task|reminder|memory))\b", low):
        u_res = _fuzzy_update_item(cmd, lang=lang)
        reply = u_res["reply"]
        cards = u_res.get("cards") or []
        if u_res.get("ui"):
            ui_hints.update(u_res["ui"])
        turn = record_turn(channel, "assistant", reply, cards=cards, lang=lang)
        queue_counts = get_active_queue(include_turns=False)["counts"]
        return {"ok": True, "action": "update_item", "matched": u_res.get("matched", False), "reply": reply, "cards": cards, "turn": turn, "ui": ui_hints, "counts": queue_counts, "grounded": True, "channel": channel, "dev_escalation": None}

    # 0b-4. Deterministic Web Search Guard ("check online", "busca en google/internet")
    if re.search(r"\b(check\s+online|search\s+(?:google|online|the\s+web)|look\s+up\s+online|busca(?:r)?\s+en\s+(?:google|internet|la\s+web|linea)|investiga(?:r)?\s+(?:online|en\s+internet)|chequea\s+online|googlea)\b", low):
        import web_research_skill
        w_res = web_research_skill.research_and_answer(query=cmd, lang=lang, db_path=_db_path())
        reply = w_res.get("answer") or ""
        cards = [
            {"kind": "web_source", "id": w_res.get("research_id"), "title": f"🌐 {src.get('title') or src.get('url')}", "summary": (src.get("snippet") or "")[:160], "url": src.get("url"), "when": "Fuente Web en Vivo"}
            for src in (w_res.get("sources") or [])[:4]
        ]
        turn = record_turn(channel, "assistant", reply, cards=cards, lang=lang)
        queue_counts = get_active_queue(include_turns=False)["counts"]
        return {"ok": True, "action": "web_research", "reply": reply, "cards": cards, "turn": turn, "ui": ui_hints, "counts": queue_counts, "grounded": True, "channel": channel, "dev_escalation": None}

    # 0b-5. Deterministic Explicit Memory Save Prefix ("recuerda que...", "remember that...")
    if re.match(r"^(?:por\s+favor\s+|please\s+)?(?:recuerda\s+que|guarda(?:r)?\s+en\s+(?:tu\s+|la\s+)?memoria(?:\s+que)?|memoriza(?:\s+que)?|remember\s+that|save\s+to\s+memory[:\s]+)\b", low):
        clauses_check = ceo_action_brain.split_compound_commands(cmd)
        if len(clauses_check) <= 1:
            import unified_life_os
            content_clean = re.sub(
                r"^(?:por\s+favor\s+|please\s+)?(?:recuerda\s+que|guarda(?:r)?\s+en\s+(?:tu\s+|la\s+)?memoria(?:\s+que)?|memoriza(?:\s+que)?|remember\s+that|save\s+to\s+memory)[:\-\s]*",
                "",
                cmd,
                flags=re.I,
            ).strip() or cmd
            sp_mem = "personal" if any(k in low for k in ("personal", "familia", "doctor", "cafe", "gym", "casa", "esposa", "hijo", "wife", "mom", "birthday", "cumpleanos")) else "business"
            m = unified_life_os.remember(content_clean, space=sp_mem, category="preference", provenance="stated")
            cards = [{"kind": "memory", "id": m["id"], "title": m["content"], "when": f"Memoria · {sp_mem.upper()}", "can_edit": True, "can_remove": True}]
            reply = f"🧠 Guardado en memoria ({sp_mem.upper()}): «{m['content']}»." if lang == "es" else f"🧠 Saved to memory ({sp_mem.upper()}): '{m['content']}'."
            turn = record_turn(channel, "assistant", reply, cards=cards, lang=lang)
            queue_counts = get_active_queue(include_turns=False)["counts"]
            return {"ok": True, "action": "memory_saved", "reply": reply, "cards": cards, "turn": turn, "ui": ui_hints, "counts": queue_counts, "grounded": True, "channel": channel, "dev_escalation": None}

    # 0c. Multi-intent compound orders -> delegate directly to ceo_action_brain (LLM-enabled)
    clauses = ceo_action_brain.split_compound_commands(cmd)
    if len(clauses) > 1:
        comp_res = ceo_action_brain.execute_ceo_chat(cmd, company="all", lang=lang)
        reply = comp_res.get("reply") or ""
        action = "compound_execution"
        for ic in (comp_res.get("inline_cards") or []):
            cards.append({
                "kind": ic.get("card_type") or "followup",
                "id": ic.get("id"),
                "title": ic.get("title"),
                "summary": ic.get("subtitle") or ic.get("body_preview") or "",
                "status": "staged",
                "can_remove": True,
            })
        turn = record_turn(channel, "assistant", reply, cards=cards, lang=lang)
        queue_counts = get_active_queue(include_turns=False)["counts"]
        return {
            "ok": True,
            "action": action,
            "is_compound": True,
            "compound": True,
            "steps_executed": len(comp_res.get("actions_executed") or []),
            "reply": reply,
            "cards": cards,
            "turn": turn,
            "ui": ui_hints,
            "counts": queue_counts,
            "grounded": True,
            "channel": channel,
            "dev_escalation": None,
        }

    # 1. Unified 21-intent NLU (llm_router.generate_text_with_meta + deterministic fallback)
    classified = ceo_action_brain.classify_ceo_intent(cmd, company="all", lang=lang, use_gemini=True)
    intent = classified.get("intent") or "conversational_chat"
    target_co = classified.get("company") or _detect_company(cmd)
    if target_co == "all":
        target_co = _detect_company(cmd)
    import outbound_auth as _oa
    cmd_head_clean, cmd_body_verbatim = _oa.split_instruction_and_body(cmd)
    tc = classified.get("target_contact") or {}
    # Resolve contact strictly from the user's original header — never mix model-suggested names/emails!
    tc_hint = cmd_head_clean

    if intent == "autofill_calendar":
        import unified_life_os
        tb = unified_life_os.conflict_aware_timeblock(space="all", apply=True)
        cards = [
            {
                "kind": "event",
                "id": b.get("id"),
                "title": b.get("title"),
                "when": f"{b.get('date','')} {b.get('time','')}".strip(),
                "company": b.get("company", "all"),
                "status": "added",
                "can_remove": True,
            }
            for b in (tb.get("scheduled") or [])
        ]
        if not cards:
            res_fb = _autofill_calendar(lang=lang)
            reply, cards = res_fb["reply"], res_fb["cards"]
        else:
            reply = (
                f"📅 Agendé {len(cards)} bloques libres sin conflictos en tu calendario ({tb['date']})."
                if lang == "es"
                else f"📅 Scheduled {len(cards)} conflict-free blocks on your calendar ({tb['date']})."
            )
        action = "autofill_calendar"

    elif intent == "memory_save":
        import unified_life_os
        m_args = classified.get("memory") or {}
        sp_mem = m_args.get("space") or (
            "personal" if any(k in low for k in ("personal", "familia", "doctor", "cafe", "gym", "casa", "esposa", "hijo", "wife", "mom", "birthday", "cumpleanos")) else "business"
        )
        m = unified_life_os.remember(m_args.get("content") or cmd, space=sp_mem, category="preference", provenance="stated")
        cards = [{"kind": "memory", "id": m["id"], "title": m["content"], "when": f"Espacio: {sp_mem.upper()}", "can_edit": True, "can_remove": True}]
        reply = (
            f"🧠 Guardado en memoria ejecutiva ({sp_mem.upper()}): «{m['content']}»."
            if lang == "es"
            else f"🧠 Saved to executive memory ({sp_mem.upper()}): '{m['content']}'."
        )
        action = "memory_saved"

    elif intent == "memory_recall":
        import unified_life_os
        mems = unified_life_os.recall(space="all", limit=6)
        cards = [{"kind": "memory", "id": m["id"], "title": m["content"], "when": f"{m['space'].upper()} · {m.get('valid_from','')}", "can_edit": True, "can_remove": True} for m in mems]
        reply = (
            f"🧠 Tengo {len(mems)} recuerdos activos en tu memoria ejecutiva (Personal + Empresas)."
            if mems
            else "🧠 Aún no tienes recuerdos guardados. Di «Recuerda que...» para guardar cualquier preferencia o dato."
        )
        action = "memory_recalled"

    elif intent == "meeting_prep":
        import unified_life_os
        prep = unified_life_os.build_meeting_prep(hours=48)
        dossiers = prep.get("dossiers") or []
        cards = [
            {
                "kind": "event",
                "id": d.get("event_id"),
                "title": f"📋 {d.get('title')} ({d.get('date')} {d.get('time')})",
                "summary": f"Tareas: {len(d.get('related_tasks') or [])} · Correos: {len(d.get('related_emails') or [])} · Memoria: {len(d.get('related_memories') or [])}",
                "when": f"{d.get('date','')} {d.get('time','')}".strip(),
            }
            for d in dossiers[:5]
        ]
        reply = (
            f"📋 Dossier ejecutivo listo para {len(dossiers)} reunión(es) próxima(s), cruzando correos, tareas abiertas y memoria."
            if dossiers
            else "📋 No hay reuniones próximas agendadas en las siguientes 48h."
        )
        action = "meeting_prep"

    elif intent == "email_gatekeeper":
        import unified_life_os
        gk = unified_life_os.get_email_gatekeeper_summary()
        cnt_gk = gk.get("counts") or {}
        reply = (
            f"🛡️ Email Gatekeeper activo: {cnt_gk.get('vip_human', 0)} correos VIP/Humanos prioritarios · "
            f"{cnt_gk.get('newsletter_digest', 0)} boletines/newsletters en cuarentena · "
            f"{cnt_gk.get('automated_receipt', 0)} recibos automáticos filtrados."
        )
        action = "email_gatekeeper"

    elif intent in ("remove_item", "complete_item"):
        is_done = intent == "complete_item"
        res = _fuzzy_remove_or_complete(cmd, is_complete=is_done, lang=lang)
        reply, cards, action = res["reply"], res["cards"], ("complete_item" if is_done else "remove_item")

    elif intent == "set_reminder":
        r_args = classified.get("reminder") or {}
        d_str, t_str = _parse_date_time(cmd, default_minutes_ahead=60)
        trig = str(r_args.get("trigger_time") or "").strip()
        if not trig:
            trig = f"{d_str} {t_str}"
        title = str(r_args.get("title") or "").strip() or re.sub(
            r"^(?:por favor\s+|please\s+)?(?:recu[eé]rdame|recuerda me|pon(?:me)?\s+un\s+recordatorio(?:\s+de)?|recordatorio(?:\s+de)?|remind\s+me(?:\s+to)?|set\s+(?:a\s+)?reminder(?:\s+to)?|add\s+(?:a\s+)?reminder(?:\s+to)?)\s*",
            "",
            cmd,
            flags=re.IGNORECASE,
        ).strip(" .,:;-") or cmd
        rid = "R-" + uuid.uuid4().hex[:8]
        c = _con()
        c.execute(
            "INSERT INTO reminders (id, title, trigger_time, category, company, status, recurrence, created_at) VALUES (?,?,?,?,?,?,?,?)",
            (rid, title[:220], trig, "ceo", target_co, "active", r_args.get("recurrence", "once"), time.time()),
        )
        c.commit()
        c.close()
        knowledge_store.add_task(title=f"⏰ {title[:180]} ({trig})", company=target_co, owner="CEO", due=trig.split(" ")[0], source="chat_reminder")
        reply = (
            f"⏰ Recordatorio guardado para {trig}: «{title}»."
            if lang == "es"
            else f"⏰ Reminder set for {trig}: '{title}'."
        )
        cards = [{"kind": "reminder", "id": rid, "title": title, "when": trig, "company": target_co, "status": "active", "can_edit": True, "can_remove": True, "can_snooze": True, "can_complete": True}]
        action = "add_reminder"

    elif intent == "schedule_calendar":
        c_args = classified.get("calendar") or {}
        d_str, t_str = _parse_date_time(cmd, default_minutes_ahead=120)
        ev_date = c_args.get("date") or d_str
        ev_time = c_args.get("time") or t_str
        title = str(c_args.get("title") or "").strip() or re.sub(
            r"^(?:por favor\s+|please\s+)?(?:agenda(?:r)?|pon(?:er)?\s+en\s+(?:el\s+)?calendario|agrega(?:r)?\s+(?:al\s+|en\s+el\s+)?calendario|schedule(?:\s+a)?|add\s+to\s+(?:my\s+)?calendar|book(?:\s+a)?)\s*",
            "",
            cmd,
            flags=re.IGNORECASE,
        ).strip(" .,:;-") or "Reunión Ejecutiva"
        ev = knowledge_store.add_event(title=title[:140], date=ev_date, time_=ev_time, duration=int(c_args.get("duration_min") or 30), company=target_co, notes=cmd, source=channel)
        reply = (
            f"📅 Agregado al calendario ({ev_date} {ev_time}): «{title}»."
            if lang == "es"
            else f"📅 Added to calendar ({ev_date} {ev_time}): '{title}'."
        )
        cards = [{"kind": "event", "id": ev.get("id"), "title": title, "when": f"{ev_date} {ev_time}", "company": target_co, "status": "added", "can_edit": True, "can_remove": True}]
        action = "add_calendar"

    elif intent == "save_task":
        tk_args = classified.get("task") or {}
        d_str, _ = _parse_date_time(cmd, default_minutes_ahead=180)
        due = tk_args.get("due") or d_str
        is_personal = bool(tk_args.get("is_personal")) or bool(re.search(r"\b(tarea\s+personal|personal\s+task|vida\s+privada)\b", low))
        title = str(tk_args.get("title") or "").strip() or re.sub(
            r"^(?:por favor\s+|please\s+)?(?:agrega(?:r)?\s+(?:una?\s+)?tarea(?:\s+de)?|crea(?:r)?\s+(?:una?\s+)?tarea(?:\s+de)?|nueva\s+tarea|tarea\s+personal|personal\s+task|add\s+(?:a\s+)?task(?:\s+to)?|create\s+(?:a\s+)?task(?:\s+to)?|new\s+task)[:\-\s]*",
            "",
            cmd,
            flags=re.IGNORECASE,
        ).strip(" .,:;-") or cmd
        if is_personal:
            import unified_life_os
            pt = unified_life_os.add_personal_task(title, due_date=due)
            cards = [{"kind": "personal_task", "id": pt["id"], "title": f"🏡 {pt['title']}", "when": "Vida Privada", "can_complete": True, "can_edit": True, "can_remove": True}]
            reply = f"🏡 Tarea personal guardada en Vida Privada: «{pt['title']}»."
            action = "personal_task_added"
        else:
            tk = knowledge_store.add_task(title=title[:220], company=target_co, owner="CEO", due=due, source=channel)
            reply = (
                f"✅ Tarea agregada (vence {due}): «{title}»."
                if lang == "es"
                else f"✅ Task added (due {due}): '{title}'."
            )
            cards = [{"kind": "task", "id": tk.get("id"), "title": title, "when": due, "company": target_co, "status": "pending", "can_complete": True, "can_edit": True, "can_remove": True}]
            action = "add_task"

    elif intent == "save_note":
        n_args = classified.get("note") or {}
        res_n = ceo_action_brain.save_ceo_note(text=n_args.get("text") or cmd, company=target_co)
        reply = classified.get("executive_reply") or res_n.get("message") or "📝 Nota ejecutiva guardada."
        cards = [{"kind": "note", "id": res_n.get("note_id"), "title": (n_args.get("text") or cmd)[:100], "company": target_co, "status": "saved"}]
        action = "save_note"

    elif intent == "save_idea":
        i_args = classified.get("idea") or {}
        res_i = ceo_action_brain.save_idea(
            title=i_args.get("title") or cmd[:60],
            description=i_args.get("description") or cmd,
            company=target_co,
            potential=i_args.get("potential", "high"),
        )
        reply = classified.get("executive_reply") or res_i.get("message") or "💡 Idea guardada en Bóveda."
        cards = [{"kind": "idea", "id": res_i.get("idea_id"), "title": i_args.get("title") or cmd[:60], "company": target_co, "status": "idea"}]
        action = "save_idea"

    elif intent == "add_followup":
        f_args = classified.get("followup") or {}
        res_f = ceo_action_brain.add_followup(
            who=f_args.get("who") or "Contacto clave",
            what=f_args.get("what") or cmd,
            deadline=f_args.get("deadline", ""),
            company=target_co,
        )
        reply = classified.get("executive_reply") or res_f.get("message") or "📌 Seguimiento registrado."
        cards = [{"kind": "followup", "id": res_f.get("followup_id"), "title": f_args.get("who") or "Seguimiento", "summary": cmd, "status": "pending"}]
        action = "add_followup"

    elif intent == "list_pending_emails":
        cards = ceo_action_brain.gather_pending_emails(limit=6)
        reply = (
            f"✉️ Tienes {len(cards)} correos pendientes para revisar o responder en 1 clic:"
            if lang == "es"
            else f"✉️ You have {len(cards)} pending emails ready for 1-click reply:"
        ) if cards else ("✉️ No tienes correos pendientes por responder ahora mismo." if lang == "es" else "✉️ You have no pending emails right now.")
        action = "list_pending_emails"

    elif intent == "send_email":
        e_args = classified.get("email") or {}
        contact = _resolve_contact(tc_hint)
        to_addr = str(e_args.get("to") or "").strip()
        if to_addr and "@" in to_addr and to_addr not in ("client@example.com", "user@example.com", "..."):
            contact["email"] = to_addr
            contact["resolved"] = True
        body_txt = str(e_args.get("body") or cmd)
        immediate = bool(e_args.get("send_now", False))
        disp = _dispatch_to_channel("email", contact.get("email") or contact.get("name") or cmd, body_txt, company=contact.get("company") or target_co, contact=contact, immediate=immediate)
        if disp.get("unresolved_contact"):
            reply = disp["summary"]
            action = "needs_contact_info"
        else:
            d_ok = bool(disp.get("ok", False))
            d_st = str(disp.get("status") or ("sent" if d_ok else "failed")).lower()
            if not d_ok or d_st == "failed":
                reply = (
                    f"❌ No se pudo enviar el correo a {disp['target']}: {disp.get('summary') or 'error de envío'}."
                    if lang == "es"
                    else f"❌ Could not send email to {disp['target']}: {disp.get('summary') or 'dispatch failed'}."
                )
                cards = [{"kind": "email", "id": disp.get("draft_id"), "title": f"Email fallido → {disp['target']}", "summary": disp.get("summary", ""), "status": "failed", "can_complete": False, "can_remove": True}]
                action = "send_email_failed"
            elif d_st == "draft" or not immediate:
                reply = (
                    f"📝 Borrador de correo guardado para {disp['target']} (no enviado; pendiente aprobación)."
                    if lang == "es"
                    else f"📝 Email draft saved for {disp['target']} (not sent; awaiting approval)."
                )
                cards = [{"kind": "email", "id": disp.get("draft_id"), "title": f"Borrador → {disp['target']}", "summary": disp.get("summary", ""), "status": "draft", "can_complete": False, "can_remove": True}]
                action = "draft_email"
            else:
                reply = (
                    f"✉️ {disp['summary']} Seguimiento automático registrado."
                    if lang == "es"
                    else f"✉️ Email sent to {disp['target']}. Automatic follow-up logged."
                )
                cards = [{"kind": "followup", "id": disp.get("followup_id"), "title": f"Email → {disp['target']}", "summary": disp["summary"], "status": d_st, "can_complete": True, "can_remove": True}]
                action = "send_email"

    elif intent == "make_voice_call":
        v_args = classified.get("voice_call") or {}
        contact = _resolve_contact(tc_hint)
        v_to_ph = str(v_args.get("to_phone") or "").strip()
        if v_to_ph and len(re.sub(r"\D", "", v_to_ph)) >= 7:
            contact["phone"] = v_to_ph
            contact["resolved"] = True
        v_cname = str(v_args.get("contact_name") or "").strip()
        if v_cname and not contact.get("resolved") and "equipo ejecutivo" not in v_cname.lower():
            contact["name"] = v_cname
        obj = str(v_args.get("objective") or cmd)
        disp = _dispatch_to_channel("call", contact.get("phone") or contact.get("name") or cmd, obj, company=contact.get("company") or target_co, contact=contact, immediate=True)
        if disp.get("unresolved_contact"):
            reply = disp["summary"]
            action = "needs_contact_info"
        else:
            reply = (
                f"📞 {disp['summary']} Quedó seguimiento activo en tu cola."
                if lang == "es"
                else f"📞 AI call initiated to {disp['target']}. Follow-up logged in your queue."
            )
            cards = [{"kind": "followup", "id": disp.get("followup_id"), "title": f"Llamada IA → {disp['target']}", "summary": obj, "status": "calling", "can_complete": True, "can_remove": True}]
            action = "initiate_call"

    elif intent == "send_text":
        t_args = classified.get("text") or {}
        contact = _resolve_contact(tc_hint)
        t_to = str(t_args.get("to") or "").strip()
        auth = _oa.authorize_message_dispatch(
            cmd,
            classified_channel=str(t_args.get("channel") or ""),
            classified_to=t_to,
            contact_info=contact,
            draft_only_flag=t_args.get("draft_only"),
            default_channel="whatsapp",
        )
        explicit_group = bool(auth.get("is_group"))
        if auth.get("conflict") or auth.get("needs_confirmation"):
            reply = auth.get("error") or "Confirma el destinatario exacto antes de enviar."
            action = "needs_confirmation"
            cards = [{"kind": "confirmation", "id": None, "title": "Confirmar destinatario", "summary": reply, "candidates": auth.get("candidates") or [], "status": "needs_confirmation", "can_complete": False, "can_remove": True}]
        elif auth.get("needs_contact_info") or not auth.get("to"):
            c_disp = contact.get("name") or "ese contacto"
            reply = (
                f"No tengo el teléfono o contacto de {c_disp} registrado. Compárteme su número para enviarle el mensaje."
                if lang == "es"
                else f"I don't have a verified phone number on file for {c_disp}. Please share their number before sending."
            )
            action = "needs_contact_info"
        else:
            contact["phone"] = str(auth["to"])
            contact["resolved"] = True
            t_cname = str(t_args.get("contact_name") or "").strip()
            if t_cname and not contact.get("name") and (explicit_group or "equipo ejecutivo" not in t_cname.lower()):
                contact["name"] = t_cname
            if explicit_group and not contact.get("name"):
                contact["name"] = "Equipo Ejecutivo (@Pegantebot)"
            c_disp = contact.get("name") or ("Equipo Ejecutivo" if explicit_group else str(auth["to"]))
            extracted_body = cmd_body_verbatim or ceo_action_brain._extract_text_message_body(cmd, c_disp)
            raw_t_msg = str(t_args.get("message") or "").strip()
            if raw_t_msg.startswith("["):
                raw_t_msg = ""
            is_np_only = bool(re.search(r"\b(new\s+products|nuevos\s+productos)\b", _oa._norm(cmd_head_clean))) and not cmd_body_verbatim
            if not explicit_group and not extracted_body and not raw_t_msg and not is_np_only:
                exec_q = str(classified.get("executive_reply") or "").strip()
                reply = exec_q if ("?" in exec_q or "¿" in exec_q) else (
                    f"💬 Listo para escribirle a {c_disp}. ¿Qué mensaje te gustaría enviarle?"
                    if lang == "es"
                    else f"💬 Ready to message {c_disp}. What message would you like to send?"
                )
                action = "needs_message_body"
            else:
                # Prefer supplied verbatim body so classifier output can NEVER replace dictated text!
                msg_body = cmd_body_verbatim or extracted_body or raw_t_msg or cmd
                is_draft_only = bool(auth["is_draft"])
                req_ch = str(auth["channel"])
                disp = _dispatch_to_channel(
                    req_ch,
                    c_disp,
                    msg_body,
                    company=contact.get("company") or target_co,
                    contact=contact,
                    immediate=not is_draft_only,
                    is_group_target=explicit_group,
                )
                if disp.get("unresolved_contact"):
                    reply = disp["summary"]
                    action = "needs_contact_info"
                else:
                    d_ok = bool(disp.get("ok", False))
                    d_st = str(disp.get("status") or ("sent" if d_ok else "failed")).lower()
                    if (is_draft_only or d_st == "draft") and d_ok and disp.get("draft_id"):
                        reply = (
                            f"📝 Borrador guardado ({req_ch.upper()} #{disp.get('draft_id')}) para {disp['target']} (no enviado)."
                            if lang == "es"
                            else f"📝 Draft saved ({req_ch.upper()} #{disp.get('draft_id')}) for {disp['target']} (not sent)."
                        )
                        cards = [{"kind": "text_draft", "id": disp.get("draft_id"), "title": f"Borrador {req_ch.upper()} → {disp['target']}", "summary": msg_body, "status": "draft", "can_complete": False, "can_remove": True}]
                        action = "draft_text"
                    elif not d_ok or d_st == "failed" or ((is_draft_only or d_st == "draft") and not disp.get("draft_id")):
                        reply = (
                            f"❌ No se pudo enviar por {req_ch.upper()} a {disp['target']}: {disp.get('summary') or 'error'}."
                            if lang == "es"
                            else f"❌ Could not send via {req_ch.upper()} to {disp['target']}: {disp.get('summary') or 'failed'}."
                        )
                        cards = [{"kind": "text", "id": disp.get("draft_id"), "title": f"Envío fallido {req_ch.upper()} → {disp['target']}", "summary": disp.get("summary", ""), "status": "failed", "can_complete": False, "can_remove": True}]
                        action = "send_text_failed"
                    else:
                        reply = (
                            f"💬 {disp['summary']} Seguimiento programado en tu cola."
                            if lang == "es"
                            else f"💬 Sent to {disp['target']} via {req_ch.upper()}. Follow-up logged."
                        )
                        cards = [{"kind": "followup", "id": disp.get("followup_id"), "title": f"Mensaje → {disp['target']}", "summary": msg_body, "status": d_st, "can_complete": True, "can_remove": True}]
                        action = "send_text_company"

    elif intent == "list_queue":
        reply, cards, extra_ui = _build_all_pending_roll_up(lang=lang)
        ui_hints.update(extra_ui)
        action = "list_queue"

    elif intent == "yellow_note_checklist":
        import yellow_note_checklist
        yn = yellow_note_checklist.create_or_append_from_natural_text(command_text=cmd, company=target_co, db_path=_db_path())
        cnt_yn = yn.get("counts") or {}
        tk_obj = yn.get("task") or {}
        ui_hints["open_yellow_note_task_id"] = yn.get("task_id")
        ui_hints["refresh_yellow_notes"] = True
        cards = [{
            "kind": "task",
            "id": yn.get("task_id"),
            "title": f"📒 {tk_obj.get('title') or 'Nota Amarilla'}",
            "summary": f"{cnt_yn.get('pending', 0)} pendientes · Guardada y fijada en pantalla",
            "when": "Nota Amarilla Fijada",
            "company": target_co,
            "status": "pending",
            "can_complete": True,
            "can_remove": True,
        }]
        reply = (
            f"📒 Nota Amarilla fijada en pantalla y guardada ({cnt_yn.get('pending', 0)} puntos pendientes en checklist): «{tk_obj.get('title', '')}»."
            if lang == "es"
            else f"📒 Yellow Sticky Note pinned on screen & saved ({cnt_yn.get('pending', 0)} pending checklist items): '{tk_obj.get('title', '')}'."
        )
        action = "yellow_note_checklist"

    elif intent == "web_research":
        import web_research_skill
        w_res = web_research_skill.research_and_answer(query=cmd, lang=lang, db_path=_db_path())
        reply = w_res.get("answer") or ""
        for src in (w_res.get("sources") or [])[:4]:
            cards.append({
                "kind": "web_source",
                "id": w_res.get("research_id"),
                "title": f"🌐 {src.get('title') or src.get('url')}",
                "summary": (src.get("snippet") or "")[:160],
                "url": src.get("url"),
                "when": "Fuente Web en Vivo",
            })
        action = "web_research"

    elif intent == "query_metrics_or_knowledge":
        try:
            import voice_commands
            v_res = voice_commands.execute(
                cmd,
                lang=lang,
                samples_dir=samples_dir,
                channel=channel,
                auto_escalate=False,
                allow_unknown_ask=False,
            )
        except Exception:
            v_res = None
        if v_res and v_res.get("action") and v_res.get("action") not in ("unknown", "catalog_function") and v_res.get("grounded"):
            reply = v_res.get("reply") or ""
            action = v_res.get("action")
            if v_res.get("ui"):
                ui_hints.update(v_res["ui"])
        else:
            a_res = knowledge_store.ask(cmd, lang=lang, auto_escalate=False)
            if a_res.get("grounded") and a_res.get("answer"):
                reply = a_res["answer"]
                action = "query_metrics_or_knowledge"
            elif re.search(r"\b(google|internet|online|web|documentaci[oó]n|docs|manual|formulario|https?://|busca|investiga|search|precio|arancel|tariff|permit|permiso|competencia|qu[eé]\s+es|c[oó]mo\s+funciona)\b", cmd, re.I):
                import web_research_skill
                w_res = web_research_skill.research_and_answer(query=cmd, lang=lang, db_path=_db_path())
                reply = w_res.get("answer") or classified.get("executive_reply") or ""
                for src in (w_res.get("sources") or [])[:4]:
                    cards.append({
                        "kind": "web_source",
                        "id": w_res.get("research_id"),
                        "title": f"🌐 {src.get('title') or src.get('url')}",
                        "summary": (src.get("snippet") or "")[:160],
                        "url": src.get("url"),
                        "when": "Fuente Web en Vivo",
                    })
                action = "web_research"
            else:
                reply = classified.get("executive_reply") or a_res.get("answer") or ""
                action = "query_metrics_or_knowledge"

    elif intent == "explicit_dev_escalation":
        d_args = classified.get("dev_escalation") or {}
        esc_res = knowledge_store.log_dev_escalation(
            d_args.get("summary") or cmd,
            reason="ceo_explicit_dev_escalation",
            channel=channel or "ceo_copilot",
        )
        dev_esc_or_none = esc_res
        tid_str = esc_res.get("id") or "DEV-0001"
        reply = (
            f"🛠️ Notificado al desarrollador (Jasmel · Ticket #{tid_str}): «{(d_args.get('summary') or cmd)[:120]}»."
            if lang == "es"
            else f"🛠️ Developer notified (Jasmel · Ticket #{tid_str}): '{(d_args.get('summary') or cmd)[:120]}'."
        )
        action = "explicit_dev_escalation"

    elif intent == "brainstorm":
        b_args = classified.get("brainstorm") or {}
        res_b = ceo_action_brain.run_brainstorming_session(
            topic=b_args.get("topic") or cmd,
            company=target_co,
            goal=b_args.get("goal", ""),
        )
        reply = res_b.get("blueprint") or classified.get("executive_reply") or ""
        action = "brainstorm"

    else:
        # conversational_chat (never logs #DEV tickets or triggers "Activando función")
        action = "conversational_chat"
        ceo_name = os.environ.get("CEO_DISPLAY_NAME", "Juan David")
        reply = (classified.get("executive_reply") or "").strip() or (
            f"¡Hola, {ceo_name}! Estoy listo. ¿Revisamos correos pendientes, agenda, empresas o delegamos alguna llamada o mensaje?"
            if lang == "es"
            else f"Hi {ceo_name}! Ready to help. Should we check pending emails, your calendar, companies, or delegate a call or message?"
        )

    if not reply:
        ceo_name = os.environ.get("CEO_DISPLAY_NAME", "Juan David")
        reply = (
            f"Te escucho, {ceo_name}. Puedo ayudarte con correos pendientes, llamadas, mensajes, agenda o métricas de tus empresas."
            if lang == "es"
            else f"I'm listening, {ceo_name}. I can help with pending emails, calls, messages, calendar, or company metrics."
        )
        action = "conversational_chat"

    turn = record_turn(channel, "assistant", reply, cards=cards, lang=lang)
    queue_counts = get_active_queue(include_turns=False)["counts"]

    return {
        "ok": True,
        "action": action,
        "reply": reply,
        "spoken_summary": _make_spoken_summary(reply, lang=lang, max_chars=380),
        "cards": cards,
        "turn": turn,
        "ui": ui_hints,
        "counts": queue_counts,
        "grounded": True,
        "channel": channel,
        "dev_escalation": dev_esc_or_none,
    }
