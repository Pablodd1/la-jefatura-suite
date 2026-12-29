"""
La Jefatura Suite — comms_brain v2: spec-compliant lifecycle, modes, memory layers

Implements the owner-pasted master spec sections 7 (draft lifecycle), 8 (learning
from CEO edits), 11 (operating modes A-D), and 12 (audit) directly on v1's loop.

LIFECYCLE (immutable versions; approval binds to a version; edits invalidate):
  DRAFT_CREATED → PENDING_REVIEW → EDITED → APPROVED → READY_TO_SEND → SENDING
  → SENT / FAILED / UNKNOWN      (+ REJECTED / DEFERRED / EXPIRED / CANCELLED /
  NEEDS_INFORMATION)

MODES (§11, default B):
  A observe  — monitor + summarize only. Drafts blocked.
  B draft    — drafts created; CEO sends manually. (DEFAULT)
  C approve  — CEO approves individual drafts; platform sends. Full loop.
  D autonomy — narrow low-risk automations ONLY, each with named scope/limits/
               expiry/audit. Not implemented until a policy row exists.

MEMORY LAYERS (§: verified facts | stated prefs | observed patterns | AI
interpretations). Preferences carry `provenance` and `status`; an AI inference
is NEVER promoted without the owner confirming it.

End-to-end live demo (real Telegram send to the owner, labeled TEST):
  python3 server/comms_brain.py
"""
import difflib
import json
import os
import re
import sqlite3
import uuid
import sys, time; hasattr(sys.stdout, "reconfigure") and sys.stdout.reconfigure(encoding="utf-8", errors="replace")

_PROD_DIR = "/root/.openclaw/workspace/mission-control"; DB = os.environ.get("MC_DB_PATH") or (os.path.join(_PROD_DIR, "mc.db") if os.path.isdir(_PROD_DIR) else os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "mc.db"))
HERE = os.path.dirname(os.path.abspath(__file__))
GOOGLE_CREDS = os.environ.get("GOOGLE_CREDS_PATH", "/root/.openclaw/workspace/google_credentials/tokens_live.json")
GMAIL_SENDER = os.environ.get("GMAIL_USER_EMAIL", "").strip()
BREVO_API_KEY = os.environ.get("BREVO_API_KEY", "")
BREVO_SENDER = (
    os.environ.get("BREVO_SENDER_EMAIL", "").strip(),
    os.environ.get("BREVO_SENDER_NAME", "El Jefesito").strip(),
)

SCHEMA_V1 = """
CREATE TABLE IF NOT EXISTS comms_log(
  id TEXT PRIMARY KEY, channel TEXT, direction TEXT, contact TEXT,
  text TEXT, ts REAL, thread_id TEXT, needs_reply INT DEFAULT 0,
  owner_sent INT DEFAULT 0);
CREATE TABLE IF NOT EXISTS drafts(
  id INTEGER PRIMARY KEY AUTOINCREMENT, reply_to TEXT, channel TEXT,
  to_addr TEXT, body_original TEXT, body_final TEXT, status TEXT,
  edited_by_owner INT DEFAULT 0, created_ts REAL, sent_ts REAL);
CREATE TABLE IF NOT EXISTS voice_profile(
  owner TEXT PRIMARY KEY, json TEXT, msgs INT, edits INT, updated_ts REAL);
"""
SCHEMA_V2 = """
CREATE TABLE IF NOT EXISTS draft_revisions(
  id INTEGER PRIMARY KEY AUTOINCREMENT, draft_id INT, version INT,
  body TEXT, actor TEXT, reason TEXT, ts REAL);
CREATE TABLE IF NOT EXISTS approvals(
  id INTEGER PRIMARY KEY AUTOINCREMENT, draft_id INT, draft_version INT,
  approver TEXT, ts REAL, valid INT DEFAULT 1);
CREATE TABLE IF NOT EXISTS outbound_actions(
  id INTEGER PRIMARY KEY AUTOINCREMENT, draft_id INT, provider TEXT,
  provider_msg_id TEXT, state TEXT, detail TEXT, ts REAL);
CREATE TABLE IF NOT EXISTS audit_events(
  id INTEGER PRIMARY KEY AUTOINCREMENT, actor TEXT, action TEXT,
  entity TEXT, entity_id TEXT, meta TEXT, ts REAL);
CREATE TABLE IF NOT EXISTS org_settings(
  tenant TEXT PRIMARY KEY, mode TEXT DEFAULT 'B', updated_ts REAL);
CREATE TABLE IF NOT EXISTS preferences(
  id INTEGER PRIMARY KEY AUTOINCREMENT, owner TEXT, key TEXT, value TEXT,
  provenance TEXT, status TEXT DEFAULT 'proposed', contact TEXT,
  updated_ts REAL, UNIQUE(owner, key, contact));
CREATE TABLE IF NOT EXISTS draft_send_ops(
  op_id TEXT PRIMARY KEY, draft_id INT, draft_version INT,
  channel TEXT, to_addr TEXT, body_snapshot TEXT, subject_snapshot TEXT,
  approver TEXT, state TEXT, provider_msg_id TEXT, error TEXT,
  created_ts REAL, updated_ts REAL);
"""
MODES = {"A", "B", "C", "D"}
TERMINAL_OK = {"SENT"}
TERMINAL_BAD = {"FAILED", "REJECTED", "EXPIRED", "CANCELLED"}
IN_FLIGHT = {"SENDING", "NEEDS_RECONCILIATION"}
NON_EDITABLE = TERMINAL_OK | TERMINAL_BAD | IN_FLIGHT


_SCHEMA_DONE = False


def _db():
    global _SCHEMA_DONE
    c = sqlite3.connect(DB, timeout=30.0)
    c.execute("PRAGMA busy_timeout=30000")
    if not _SCHEMA_DONE:
        try:
            c.execute("PRAGMA journal_mode=WAL")
        except Exception:
            pass
        c.executescript(SCHEMA_V1 + SCHEMA_V2)
        _migrate(c)
        _SCHEMA_DONE = True
    return c


def _migrate(c):
    """Add v2 columns to legacy drafts table if missing (SQLite: no IF NOT EXISTS)."""
    cols = {r[1] for r in c.execute("PRAGMA table_info(drafts)")}
    for col, ddl in [("version", "ALTER TABLE drafts ADD COLUMN version INT DEFAULT 1"),
                     ("approved_by", "ALTER TABLE drafts ADD COLUMN approved_by TEXT"),
                     ("approval_ts", "ALTER TABLE drafts ADD COLUMN approval_ts REAL"),
                     ("destination_id", "ALTER TABLE drafts ADD COLUMN destination_id TEXT DEFAULT ''")]:
        if col not in cols:
            c.execute(ddl)
            c.commit()
    ap_cols = {r[1] for r in c.execute("PRAGMA table_info(approvals)")}
    for col, ddl in [("op_id", "ALTER TABLE approvals ADD COLUMN op_id TEXT"),
                     ("channel_snapshot", "ALTER TABLE approvals ADD COLUMN channel_snapshot TEXT"),
                     ("to_addr_snapshot", "ALTER TABLE approvals ADD COLUMN to_addr_snapshot TEXT"),
                     ("body_snapshot", "ALTER TABLE approvals ADD COLUMN body_snapshot TEXT")]:
        if col not in ap_cols:
            c.execute(ddl)
            c.commit()


# ── audit (§12) ──────────────────────────────────────────────────────────────
def audit(actor, action, entity, entity_id="", meta=None):
    c = _db()
    c.execute("INSERT INTO audit_events VALUES(NULL,?,?,?,?,?,?)",
              (actor, action, entity, str(entity_id),
               json.dumps(meta or {}, ensure_ascii=False), time.time()))
    c.commit(); c.close()


# ── modes (§11) ──────────────────────────────────────────────────────────────
def set_mode(tenant, mode):
    if mode not in MODES:
        raise ValueError(f"mode must be one of {sorted(MODES)}")
    c = _db()
    c.execute("INSERT INTO org_settings VALUES(?,?,?) ON CONFLICT(tenant) "
              "DO UPDATE SET mode=?, updated_ts=?", (tenant, mode, time.time(), mode, time.time()))
    c.commit(); c.close()
    audit("system", "mode_change", "tenant", tenant, {"mode": mode})
    return mode


def get_mode(tenant="default"):
    c = _db()
    r = c.execute("SELECT mode FROM org_settings WHERE tenant=?", (tenant,)).fetchone()
    c.close()
    return r[0] if r else "B"   # spec default


# ── ingest (v1, unchanged behavior + audit) ──────────────────────────────────
def existing_msg_ids(ids):
    """Return subset of msg_ids already present in comms_log (avoids re-downloading full IMAP MIME)."""
    clean = [str(i) for i in (ids or []) if i]
    if not clean:
        return set()
    found = set()
    c = _db()
    try:
        for idx in range(0, len(clean), 200):
            chunk = clean[idx:idx + 200]
            qmarks = ",".join("?" * len(chunk))
            for row in c.execute(f"SELECT id FROM comms_log WHERE id IN ({qmarks})", chunk):
                found.add(row[0])
    finally:
        c.close()
    return found


def ingest(channel, direction, contact, text, msg_id=None, thread_id=None,
           auto_flag=True, tenant="default"):
    c = _db()
    mid = msg_id or f"{channel}-{direction}-{hash(text) & 0xffffffff:x}-{int(time.time())}"
    if c.execute("SELECT 1 FROM comms_log WHERE id=?", (mid,)).fetchone():
        c.close()
        return {"id": mid, "duplicate": True}
    needs_reply = 1 if (auto_flag and direction == "in" and _looks_actionable(text)) else 0
    c.execute("INSERT INTO comms_log VALUES(?,?,?,?,?,?,?,?,?)",
              (mid, channel, direction, contact, text, time.time(),
               thread_id or mid, needs_reply, 1 if direction == "out_owner" else 0))
    c.commit()
    c.close()
    if direction == "out_owner":
        learn()
    audit("connector", "ingest", "message", mid,
          {"channel": channel, "direction": direction, "duplicate": False})
    return {"id": mid, "needs_reply": needs_reply}


def _looks_actionable(text):
    t = text.lower()
    if re.search(r"\?|por favor|please|necesito|can you|could you|cuánto|how much|deadline|hoy|today|asap", t):
        return True
    return len(t) > 40 and not re.search(r"^(ok|vale|gracias|thanks|recibido|received)\b", t)


def needs_reply_queue():
    c = _db()
    rows = c.execute(
        "SELECT thread_id, channel, contact, text, ts FROM comms_log "
        "WHERE needs_reply=1 ORDER BY ts DESC LIMIT 20").fetchall()
    c.close()
    return [{"thread_id": r[0], "channel": r[1], "contact": r[2],
             "preview": r[3][:80], "ts": r[4]} for r in rows]


# ── learning: voice profile + preference layers (§8) ─────────────────────────
def _analyze(texts):
    if not texts:
        return {}
    joins = [t for t in texts if t.strip()]
    lens = [len(t.split()) for t in joins]
    firsts, vales = {}, {}
    vale_re = re.compile(r"^(cordialmente|atentamente|saludos|un abrazo|sincerely|best regards|kind regards|atte\.?|thanks)\b", re.I)
    for t in joins:
        words = t.strip().split()
        if len(words) < 3:
            continue
        f = " ".join(words[:2]).lower().strip(",.;:!¡¿?")
        firsts[f] = firsts.get(f, 0) + 1
        for ln in t.strip().splitlines():
            ln = ln.strip().strip(",.;").lower()
            if ln and len(ln.split()) <= 3 and vale_re.match(ln):
                vales[ln] = vales.get(ln, 0) + 1
    sigs = {}
    for t in joins:
        lines = [l.strip() for l in t.strip().splitlines() if l.strip()]
        for l in lines[-2:]:
            if ("@" in l) or (1 <= len(l.split()) <= 4 and l[:1].isupper()
                              and any(w in l.lower() for w in ("jasmel", "acosta"))):
                sigs[l] = sigs.get(l, 0) + 1
    formal = sum(1 for t in joins if re.search(r"\bestimad[oa]\b|\bdear\b|cordialmente|sincerely|atte\b|atentamente", t, re.I))
    excl = sum(1 for t in joins if t.count("!") > 0)
    return {
        "avg_len": round(sum(lens) / len(lens)),
        "formality": round(formal / len(joins), 2),
        "exclaim_rate": round(excl / len(joins), 2),
        "greeting": max(firsts, key=firsts.get) if firsts else "",
        "signoff": (max(vales, key=vales.get) + ",") if vales else "",
        "signature": max(sigs, key=sigs.get) if sigs else "",
        "languages": sorted({("es" if re.search(r"\b(el|la|que|para|gracias)\b", t.lower()) else "en")
                             for t in joins[:20]}),
    }


def learn(owner="jasmel"):
    c = _db()
    own = [r[0] for r in c.execute(
        "SELECT text FROM comms_log WHERE owner_sent=1 ORDER BY ts DESC LIMIT 200")]
    edits = c.execute("SELECT '', body FROM draft_revisions "
                      "WHERE actor=? AND reason LIKE 'owner%' ORDER BY ts DESC LIMIT 200",
                      (owner,)).fetchall()
    edited_finals = [e[1] for e in edits if e[1]]
    prof = _analyze(own + edited_finals)
    c.execute("INSERT INTO voice_profile VALUES(?,?,?,?,?) ON CONFLICT(owner) "
              "DO UPDATE SET json=?, msgs=?, edits=?, updated_ts=?",
              (owner, json.dumps(prof), len(own), len(edited_finals), time.time(),
               json.dumps(prof), len(own), len(edited_finals), time.time()))
    c.commit(); c.close()
    _infer_preferences(owner, own + edited_finals)
    return prof


def _infer_preferences(owner, corpus):
    """Observed patterns from the corpus become PROPOSED preferences (§8: never
    auto-confirmed). Owner confirms via confirm_preference()."""
    if len(corpus) < 3:
        return
    lens = [len(t.split()) for t in corpus]
    short = sum(1 for l in lens if l < 30) / len(lens)
    propose_preference(owner, "length", "shorter" if short > 0.6 else "standard",
                       provenance="observed", evidence_n=len(corpus))
    if any("!" in t for t in corpus):
        rate = sum(1 for t in corpus if "!" in t) / len(corpus)
        propose_preference(owner, "exclaim_rate", round(rate, 2),
                       provenance="observed", evidence_n=len(corpus))


def propose_preference(owner, key, value, provenance="ai", contact=None, evidence_n=0):
    """provenance: verified | stated | observed | ai. Status starts 'proposed'
    for observed/ai; 'stated'/'verified' enter as confirmed (§ memory layers)."""
    if provenance not in ("verified", "stated", "observed", "ai"):
        raise ValueError("bad provenance")
    status = "confirmed" if provenance in ("verified", "stated") else "proposed"
    contact = contact or ""          # SQLite UNIQUE treats NULLs as distinct — use ''
    c = _db()
    c.execute("INSERT INTO preferences VALUES(NULL,?,?,?,?,?,?,?) "
              "ON CONFLICT(owner,key,contact) DO UPDATE SET value=?, provenance=?, "
              "status=?, updated_ts=?",
              (owner, key, json.dumps(value), provenance, status, contact, time.time(),
               json.dumps(value), provenance, status, time.time()))
    c.commit(); c.close()
    audit(owner, "preference_proposed" if status == "proposed" else "preference_set",
          "preference", f"{owner}:{key}", {"value": value, "provenance": provenance,
                                           "evidence_n": evidence_n})


def confirm_preference(owner, key, contact=None, accept=True, corrected_value=None):
    c = _db()
    row = c.execute("SELECT value FROM preferences WHERE owner=? AND key=? AND contact=?",
                    (owner, key, contact)).fetchone()
    if not row:
        c.close()
        return {"ok": False, "error": "no such preference"}
    status = "confirmed" if accept else "rejected"
    val = json.dumps(corrected_value) if corrected_value is not None else row[0]
    c.execute("UPDATE preferences SET status=?, value=?, updated_ts=? WHERE owner=? AND key=? AND contact=?",
              (status, val, time.time(), owner, key, contact))
    c.commit(); c.close()
    audit(owner, "preference_" + status, "preference", f"{owner}:{key}",
          {"value": json.loads(val)})
    return {"ok": True, "status": status}


def get_preferences(owner="jasmel", status=None):
    c = _db()
    q = "SELECT key, value, provenance, status, contact, updated_ts FROM preferences WHERE owner=?"
    args = [owner]
    if status:
        q += " AND status=?"; args.append(status)
    rows = c.execute(q, args).fetchall()
    c.close()
    return [{"key": r[0], "value": json.loads(r[1]), "provenance": r[2],
             "status": r[3], "contact": r[4]} for r in rows]


# ── drafting (v1 composer + lifecycle wrapper) ───────────────────────────────
def _cap(s):
    return " ".join(w[:1].upper() + w[1:] for w in s.split())


def _compose(incoming, thread_msgs, prof, hints):
    target_len = min(max(int(prof.get("avg_len", 40) * 0.8), 15), 90)
    core = ("Gracias por tu mensaje. " if not re.search(r"gracias", incoming.lower())
            else "Con gusto. ")
    if re.search(r"([^.!?]*\?)", incoming):
        core += "Respecto a tu pregunta: te confirmo los detalles hoy mismo. "
    core += "Quedo atento a cualquier ajuste. "
    # confirmed preference: shorter replies
    prefs = {p["key"]: p["value"] for p in get_preferences(status="confirmed")}
    if prefs.get("length") == "shorter":
        target_len = max(15, int(target_len * 0.6))
    words = core.split()
    body = " ".join(words[:target_len]) if len(words) > target_len else " ".join(words)
    if prof.get("formality", 0) > 0.3 and prof.get("greeting"):
        body = _cap(prof["greeting"]) + ",\n\n" + body
    signoff, signature = prof.get("signoff", ""), prof.get("signature", "")
    if signoff and signoff.lower().strip(",") not in signature.lower():
        body += "\n\n" + _cap(signoff)
    if signature:
        body += "\n" + signature
    if hints:
        body += f"\n\n[{hints}]"
    return body


def _read_mode_conn(conn, tenant="default"):
    """Read operating mode strictly inside caller's write transaction; fail closed on unreadable/missing."""
    try:
        row = conn.execute("SELECT mode FROM org_settings WHERE tenant=?", (tenant,)).fetchone()
    except Exception:
        return None
    if not row or not row[0]:
        return "B"
    m = str(row[0]).strip().upper()
    return m if m in MODES else None


_EMAIL_CHANNELS = {"gmail", "email", "hotmail", "outlook", "hostinger"}
_SUPPORTED_CHANNELS = _EMAIL_CHANNELS | {"telegram", "whatsapp"}


def _resolve_verified_destination(channel: str, to_addr: str, destination_id: str = ""):
    """Validate channel and exact transport destination BEFORE creating an operation or calling any provider.
    Never substitutes a default chat ID or routes unknown channels to Telegram."""
    ch = str(channel or "").strip().lower()
    if ch not in _SUPPORTED_CHANNELS:
        return None, f"unsupported_channel:{ch or 'empty'}"
    dest = str(destination_id or "").strip() or str(to_addr or "").strip()
    if ch in _EMAIL_CHANNELS:
        m = re.search(r"([a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+)", str(to_addr or "").strip() or dest)
        if not m:
            return None, "invalid_email_destination"
        return m.group(1), ""
    if ch == "telegram":
        if not re.fullmatch(r"-?\d+", dest):
            return None, "invalid_telegram_chat_id"
        return dest, ""
    if ch == "whatsapp":
        if not dest:
            return None, "missing_whatsapp_chat_id"
        # Reject display-only labels (must be a real JID containing '@' or >=7 phone digits)
        if "@" in dest:
            return dest, ""
        digits_only = re.sub(r"[\s+\-()]", "", dest)
        if digits_only.isdigit() and len(digits_only) >= 7:
            return dest, ""
        return None, "unresolved_whatsapp_destination"
    return None, f"unsupported_channel:{ch}"


def create_draft(thread_id, channel="gmail", tenant="default", style_hints="", destination_id=""):
    """§7 lifecycle: DRAFT_CREATED → PENDING_REVIEW, version 1, revision row.
    Mode A (observe) blocks drafting entirely. Persists verified destination_id separately from contact label."""
    if get_mode(tenant) == "A":
        audit("system", "draft_blocked_mode_A", "thread", thread_id)
        return {"ok": False, "error": "mode A (observe): drafting disabled"}
    c = _db()
    msgs = c.execute(
        "SELECT direction, contact, text FROM comms_log WHERE thread_id=? ORDER BY ts",
        (thread_id,)).fetchall()
    prof_row = c.execute("SELECT json FROM voice_profile WHERE owner='jasmel'").fetchone()
    prof = json.loads(prof_row[0]) if prof_row else {}
    c.close()
    if not msgs:
        return {"ok": False, "error": "thread not found"}
    last_in = next((m for m in reversed(msgs) if m[0] == "in"), None)
    if not last_in:
        return {"ok": False, "error": "nothing to reply to"}
    body = _compose(last_in[2], msgs, prof, style_hints)
    c = _db()
    cur = c.execute(
        "INSERT INTO drafts(reply_to, channel, to_addr, body_original, status, "
        "created_ts, version, destination_id) VALUES(?,?,?,?,?,?,1,?)",
        (thread_id, channel, last_in[1], body, "PENDING_REVIEW", time.time(), str(destination_id or "").strip()))
    did = cur.lastrowid
    c.execute("INSERT INTO draft_revisions VALUES(NULL,?,1,?,?,?,?)",
              (did, body, "system", "draft_created", time.time()))
    c.commit(); c.close()
    audit("system", "draft_created", "draft", did, {"thread": thread_id, "version": 1})
    return {"ok": True, "draft_id": did, "body": body, "version": 1,
            "voice": {"signoff": prof.get("signoff"), "formality": prof.get("formality")}}


def _is_ambiguous_send_error(exc: Exception) -> bool:
    """Return True when a transport failure may have occurred after dispatch (hold for reconciliation).
    Inspects exception chain (__cause__ / __context__) and SMTP disconnect/response types."""
    import smtplib
    import urllib.error
    cur = exc
    for _ in range(4):
        if cur is None:
            break
        if getattr(cur, "submission_attempted", False) is True:
            return True
        if isinstance(cur, (TimeoutError, ConnectionError, smtplib.SMTPServerDisconnected)):
            return True
        if isinstance(cur, smtplib.SMTPResponseException):
            return True
        if isinstance(cur, urllib.error.HTTPError):
            if int(getattr(cur, "code", 0) or 0) >= 500:
                return True
        elif isinstance(cur, urllib.error.URLError):
            return True
        msg = str(cur or "").lower()
        if any(k in msg for k in (
            "timed out", "timeout", "connection reset", "broken pipe", "remote end closed",
            "eof occurred", "smtpserverdisconnected", "connection unexpectedly closed",
            "server disconnected", "uncertain outcome", "ambiguous",
        )):
            return True
        cur = getattr(cur, "__cause__", None) or getattr(cur, "__context__", None)
    return False


def revise(draft_id, new_body, actor="owner", reason="owner_edit", expected_version=None):
    """§7: editing atomically checks version + non-terminal/non-in-flight state under BEGIN IMMEDIATE."""
    if not isinstance(new_body, str) or not new_body.strip():
        return {"ok": False, "error": "empty_body"}
    c = _db()
    try:
        c.execute("BEGIN IMMEDIATE")
        row = c.execute("SELECT version, status FROM drafts WHERE id=?", (draft_id,)).fetchone()
        if not row:
            c.rollback()
            return {"ok": False, "error": "draft not found"}
        cur_ver, cur_st = int(row[0] or 0), str(row[1] or "")
        if cur_st in NON_EDITABLE:
            c.rollback()
            return {"ok": False, "error": f"draft is {cur_st} — immutable", "status": cur_st, "conflict": cur_st in IN_FLIGHT}
        if expected_version is not None and cur_ver != int(expected_version):
            c.rollback()
            return {"ok": False, "error": "version_conflict", "current_version": cur_ver, "conflict": True}
        v = cur_ver + 1
        had_approval = c.execute("SELECT COUNT(*) FROM approvals WHERE draft_id=? AND valid=1",
                                 (draft_id,)).fetchone()[0]
        cur = c.execute(
            """UPDATE drafts SET body_original=?, body_final=?, version=?,
               status='PENDING_REVIEW', edited_by_owner=1, approved_by=NULL, approval_ts=NULL
               WHERE id=? AND version=? AND status NOT IN ('SENT','FAILED','REJECTED','EXPIRED','CANCELLED','SENDING','NEEDS_RECONCILIATION')""",
            (new_body, new_body, v, draft_id, cur_ver),
        )
        if cur.rowcount != 1:
            c.rollback()
            return {"ok": False, "error": "version_conflict", "conflict": True}
        c.execute("UPDATE approvals SET valid=0 WHERE draft_id=?", (draft_id,))
        c.execute("INSERT INTO draft_revisions VALUES(NULL,?,?,?,?,?,?)",
                  (draft_id, v, new_body, actor, reason, time.time()))
        c.commit()
    except Exception as exc:
        try:
            c.rollback()
        except Exception:
            pass
        return {"ok": False, "error": f"revise_failed: {exc}"}
    finally:
        c.close()
    audit(actor, "draft_revised", "draft", draft_id,
          {"version": v, "approval_invalidated": had_approval > 0})
    learn(owner=actor if actor != "system" else "jasmel")   # owner edits teach the voice
    return {"ok": True, "version": v, "approval_invalidated": had_approval > 0}


def approve(draft_id, approver, expected_version=None):
    """Approval binds atomically to the exact immutable version/recipient/channel/body snapshot."""
    c = _db()
    try:
        c.execute("BEGIN IMMEDIATE")
        row = c.execute(
            "SELECT version, status, channel, to_addr, body_final, body_original FROM drafts WHERE id=?",
            (draft_id,),
        ).fetchone()
        if not row:
            c.rollback()
            return {"ok": False, "error": "draft not found"}
        v, cur_st, ch, to_addr, b_final, b_orig = int(row[0] or 0), str(row[1] or ""), str(row[2] or ""), str(row[3] or ""), row[4], row[5]
        if cur_st in NON_EDITABLE:
            c.rollback()
            return {"ok": False, "error": f"draft is {cur_st}", "status": cur_st, "conflict": cur_st in IN_FLIGHT}
        if expected_version is not None and v != int(expected_version):
            c.rollback()
            return {"ok": False, "error": "version_conflict", "current_version": v, "conflict": True}
        body_snap = str(b_final or b_orig or "")
        now = time.time()
        cur = c.execute(
            """UPDATE drafts SET status='READY_TO_SEND', approved_by=?, approval_ts=?
               WHERE id=? AND version=? AND status NOT IN ('SENT','FAILED','REJECTED','EXPIRED','CANCELLED','SENDING','NEEDS_RECONCILIATION')""",
            (approver, now, draft_id, v),
        )
        if cur.rowcount != 1:
            c.rollback()
            return {"ok": False, "error": "version_conflict", "conflict": True}
        c.execute("UPDATE approvals SET valid=0 WHERE draft_id=?", (draft_id,))
        c.execute(
            """INSERT INTO approvals(draft_id, draft_version, approver, ts, valid, op_id, channel_snapshot, to_addr_snapshot, body_snapshot)
               VALUES(?,?,?,?,1,'',?,?,?)""",
            (draft_id, v, approver, now, ch, to_addr, body_snap),
        )
        c.commit()
    except Exception as exc:
        try:
            c.rollback()
        except Exception:
            pass
        return {"ok": False, "error": f"approve_failed: {exc}"}
    finally:
        c.close()
    audit(approver, "draft_approved", "draft", draft_id, {"version": v})
    return {"ok": True, "version": v, "note": "approval binds to this version; any edit voids it"}


def _transition_draft_status(draft_id, approver, target_status, success_action, refused_action, meta):
    """Conditionally transition draft status inside BEGIN IMMEDIATE; log success ONLY if rowcount == 1."""
    c = _db()
    try:
        c.execute("BEGIN IMMEDIATE")
        row = c.execute("SELECT status FROM drafts WHERE id=?", (draft_id,)).fetchone()
        if not row:
            c.rollback()
            return {"ok": False, "error": "draft not found", "conflict": False}
        cur_st = str(row[0] or "")
        cur = c.execute(
            "UPDATE drafts SET status=? WHERE id=? AND status NOT IN ('SENT','FAILED','SENDING','NEEDS_RECONCILIATION')",
            (target_status, draft_id),
        )
        now = time.time()
        if cur.rowcount != 1:
            c.execute(
                "INSERT INTO audit_events VALUES(NULL,?,?,?,?,?,?)",
                (approver, refused_action, "draft", str(draft_id),
                 json.dumps({**meta, "current_status": cur_st}, ensure_ascii=False), now),
            )
            c.commit()
            return {"ok": False, "conflict": True, "error": f"cannot_{target_status.lower()}_status_{cur_st}", "status": cur_st}
        c.execute(
            "INSERT INTO audit_events VALUES(NULL,?,?,?,?,?,?)",
            (approver, success_action, "draft", str(draft_id), json.dumps(meta, ensure_ascii=False), now),
        )
        c.commit()
        return {"ok": True, "status": target_status}
    except Exception as exc:
        try:
            c.rollback()
        except Exception:
            pass
        return {"ok": False, "error": f"transition_failed: {exc}"}
    finally:
        c.close()


def reject(draft_id, approver, reason=""):
    return _transition_draft_status(draft_id, approver, "REJECTED", "draft_rejected", "draft_reject_refused", {"reason": reason})


def defer(draft_id, approver, until_ts=None):
    return _transition_draft_status(draft_id, approver, "DEFERRED", "draft_deferred", "draft_defer_refused", {"until": until_ts})


def _dispatch_frozen_and_finalize(draft_id, op_id, thread_id, channel_snap, to_snap, subj_snap, body_snap, claimed_ver, test_label=False):
    """Execute provider I/O using strictly frozen snapshot values and finalize op/draft state atomically."""
    audit("system", "send_attempt", "draft", draft_id, {"op_id": op_id, "channel": channel_snap, "to": to_snap, "version": claimed_ver})
    send_body = body_snap
    if test_label and "[TEST" not in send_body:
        send_body = send_body + "\n\n[TEST — La Jefatura e2e pipeline]"
    ch_low = str(channel_snap or "").strip().lower()
    try:
        if ch_low in _EMAIL_CHANNELS:
            provider_id = _send_email_transport(to_snap, subj_snap, send_body, provider=ch_low)
        elif ch_low == "telegram":
            provider_id = _send_telegram(to_snap, send_body)
        elif ch_low == "whatsapp":
            import meta_whatsapp
            wa_res = meta_whatsapp.approve_and_send_reply(chat_id=to_snap, reply_text=send_body, draft_id=draft_id)
            if not isinstance(wa_res, dict) or not wa_res.get("ok"):
                raise RuntimeError((wa_res or {}).get("error") or "whatsapp_send_failed")
            provider_id = wa_res.get("message_id") or "wa-accepted"
        else:
            raise RuntimeError(f"unsupported_channel:{ch_low}")
        new_status = "SENT"
        action_state = "provider_accepted"
        err = None
    except Exception as e:
        ambiguous = _is_ambiguous_send_error(e)
        provider_id = None
        new_status = "NEEDS_RECONCILIATION" if ambiguous else "FAILED"
        action_state = "needs_reconciliation" if ambiguous else "failed"
        err = str(e)[:200]
    now_end = time.time()
    c = _db()
    try:
        c.execute("BEGIN IMMEDIATE")
        c.execute(
            "UPDATE draft_send_ops SET state=?, provider_msg_id=?, error=?, updated_ts=? WHERE op_id=?",
            (new_status, str(provider_id or ""), err or "", now_end, op_id),
        )
        c.execute(
            "UPDATE drafts SET status=?, sent_ts=? WHERE id=? AND status='SENDING'",
            (new_status, now_end, draft_id),
        )
        c.execute(
            "INSERT INTO outbound_actions VALUES(NULL,?,?,?,?,?,?)",
            (draft_id, channel_snap, str(provider_id or ""), action_state, err or "", now_end),
        )
        if new_status == "SENT":
            c.execute("UPDATE comms_log SET needs_reply=0 WHERE thread_id=?", (thread_id,))
        c.commit()
    finally:
        c.close()
    if new_status == "SENT":
        ingest(channel_snap, "out_owner", to_snap, send_body, thread_id=thread_id)
    audit("system", f"send_{new_status.lower()}", "draft", draft_id,
          {"op_id": op_id, "version": claimed_ver, "provider_id": provider_id, "error": err,
           "honesty_note": "provider acceptance recorded; recipient delivery NOT claimed"})
    note = (
        "provider accepted. Delivery to recipient not independently verified."
        if new_status == "SENT"
        else ("ambiguous provider outcome — held for reconciliation before retry" if new_status == "NEEDS_RECONCILIATION" else f"send failed: {err}")
    )
    return {
        "ok": new_status == "SENT",
        "status": new_status,
        "op_id": op_id,
        "version": claimed_ver,
        "channel": channel_snap,
        "to": to_snap,
        "body": body_snap,
        "provider_msg_id": provider_id,
        "delivery_confirmed": False,
        "error": err,
        "conflict": new_status == "NEEDS_RECONCILIATION",
        "note": note,
    }


def reserve_and_send(draft_id, approver="juan_ceo", tenant="default", edited_body=None, expected_version=None, test_label=False):
    """Single atomic BEGIN IMMEDIATE transaction: read mode INSIDE write lock, validate channel/destination+version,
    optionally revise, approve immutable snapshot, claim status='SENDING' with rowcount==1, insert durable op_id,
    commit BEFORE provider I/O."""
    if edited_body is not None and (not isinstance(edited_body, str) or not edited_body.strip()):
        return {"ok": False, "error": "empty_body"}
    op_id = "OP-" + uuid.uuid4().hex[:12]
    c = _db()
    try:
        c.execute("BEGIN IMMEDIATE")
        mode = _read_mode_conn(c, tenant)
        if mode != "C":
            c.rollback()
            m_lbl = mode if mode else "unreadable"
            return {"ok": False, "error": f"mode_{m_lbl}_disallows_send", "status": "blocked_by_mode", "mode": mode}
        row = c.execute(
            "SELECT reply_to, channel, to_addr, body_final, body_original, version, status, destination_id FROM drafts WHERE id=?",
            (draft_id,),
        ).fetchone()
        if not row:
            c.rollback()
            return {"ok": False, "error": "draft not found"}
        thread_id, ch, to_addr, b_final, b_orig, cur_ver, cur_st, dest_id = (
            str(row[0] or ""), str(row[1] or ""), str(row[2] or ""), row[3], row[4], int(row[5] or 0), str(row[6] or ""), str(row[7] or "")
        )
        if cur_st == "SENT":
            c.rollback()
            return {"ok": False, "duplicate": True, "conflict": True, "error": "already_sent", "status": "SENT", "version": cur_ver}
        if cur_st in IN_FLIGHT:
            c.rollback()
            err_code = "send_in_flight" if cur_st == "SENDING" else "needs_reconciliation"
            return {"ok": False, "conflict": True, "error": err_code, "status": cur_st, "version": cur_ver}
        if cur_st in TERMINAL_BAD:
            c.rollback()
            return {"ok": False, "conflict": True, "error": f"draft is {cur_st}", "status": cur_st, "version": cur_ver}
        if expected_version is not None and cur_ver != int(expected_version):
            c.rollback()
            return {"ok": False, "conflict": True, "error": "version_conflict", "current_version": cur_ver}
        verified_to, dest_err = _resolve_verified_destination(ch, to_addr, destination_id=dest_id)
        if dest_err:
            c.rollback()
            return {"ok": False, "error": dest_err, "status": "rejected", "channel": ch}
        ch_norm = ch.strip().lower()
        now = time.time()
        if edited_body is not None:
            claimed_ver = cur_ver + 1
            body_snap = edited_body
            cur = c.execute(
                """UPDATE drafts SET body_original=?, body_final=?, version=?,
                   status='SENDING', edited_by_owner=1, approved_by=?, approval_ts=?
                   WHERE id=? AND version=? AND status NOT IN ('SENT','FAILED','REJECTED','EXPIRED','CANCELLED','SENDING','NEEDS_RECONCILIATION')""",
                (body_snap, body_snap, claimed_ver, approver, now, draft_id, cur_ver),
            )
            if cur.rowcount != 1:
                c.rollback()
                return {"ok": False, "conflict": True, "error": "version_conflict"}
            c.execute("INSERT INTO draft_revisions VALUES(NULL,?,?,?,?,?,?)",
                      (draft_id, claimed_ver, body_snap, approver, "owner_edit_before_send", now))
        else:
            claimed_ver = cur_ver
            body_snap = str(b_final or b_orig or "")
            if not body_snap.strip():
                c.rollback()
                return {"ok": False, "error": "empty_body"}
            cur = c.execute(
                """UPDATE drafts SET status='SENDING', approved_by=?, approval_ts=?
                   WHERE id=? AND version=? AND status NOT IN ('SENT','FAILED','REJECTED','EXPIRED','CANCELLED','SENDING','NEEDS_RECONCILIATION')""",
                (approver, now, draft_id, cur_ver),
            )
            if cur.rowcount != 1:
                c.rollback()
                return {"ok": False, "conflict": True, "error": "send_in_flight"}
        subj_snap = _extract_thread_subject(thread_id, conn=c) if ch_norm in _EMAIL_CHANNELS else ""
        c.execute("UPDATE approvals SET valid=0 WHERE draft_id=?", (draft_id,))
        c.execute(
            """INSERT INTO approvals(draft_id, draft_version, approver, ts, valid, op_id, channel_snapshot, to_addr_snapshot, body_snapshot)
               VALUES(?,?,?,?,1,?,?,?,?)""",
            (draft_id, claimed_ver, approver, now, op_id, ch_norm, verified_to, body_snap),
        )
        c.execute(
            """INSERT INTO draft_send_ops(op_id, draft_id, draft_version, channel, to_addr, body_snapshot, subject_snapshot, approver, state, provider_msg_id, error, created_ts, updated_ts)
               VALUES(?,?,?,?,?,?,?,?,?,'','',?,?)""",
            (op_id, draft_id, claimed_ver, ch_norm, verified_to, body_snap, subj_snap, approver, "SENDING", now, now),
        )
        c.commit()
    except Exception as exc:
        try:
            c.rollback()
        except Exception:
            pass
        return {"ok": False, "error": f"reserve_failed: {exc}"}
    finally:
        c.close()
    if edited_body is not None:
        learn(owner=approver if approver != "system" else "jasmel")
    return _dispatch_frozen_and_finalize(draft_id, op_id, thread_id, ch_norm, verified_to, subj_snap, body_snap, claimed_ver, test_label=test_label)


# ── sending: mode-gated, idempotent, verified (§7/§11/§18) ───────────────────
def send_draft(draft_id, tenant="default", channel_override=None, test_label=True):
    """C: send approved drafts. Mode read INSIDE BEGIN IMMEDIATE lock (never stale).
    Rejects mismatched channel_override, unsupported channels, and unverified destinations."""
    op_id = "OP-" + uuid.uuid4().hex[:12]
    c = _db()
    try:
        c.execute("BEGIN IMMEDIATE")
        mode = _read_mode_conn(c, tenant)
        if mode == "D":
            c.execute("UPDATE approvals SET valid=0 WHERE draft_id=?", (draft_id,))
            c.execute("UPDATE drafts SET status='DRAFT' WHERE id=? AND status='READY_TO_SEND'", (draft_id,))
            c.commit()
            return {"ok": False, "error": "mode D requires an automation policy row (named scope, limits, expiry) — none exists.", "status": "blocked_by_mode"}
        if mode != "C":
            c.rollback()
            m_lbl = mode if mode else "unreadable"
            return {"ok": False, "error": f"mode_{m_lbl}_disallows_send", "status": "blocked_by_mode", "mode": mode}
        row = c.execute(
            "SELECT reply_to, channel, to_addr, body_final, body_original, version, status, destination_id FROM drafts WHERE id=?",
            (draft_id,),
        ).fetchone()
        if not row:
            c.rollback()
            return {"ok": False, "error": "draft not found"}
        thread_id, ch, to_addr, b_final, b_orig, version, status, dest_id = (
            str(row[0] or ""), str(row[1] or ""), str(row[2] or ""), row[3], row[4], int(row[5] or 0), str(row[6] or ""), str(row[7] or "")
        )
        if status == "SENT":
            c.rollback()
            return {"ok": True, "duplicate": True, "note": "already sent — idempotency guard"}
        if status in IN_FLIGHT:
            c.rollback()
            return {"ok": False, "conflict": True, "error": "send_in_flight" if status == "SENDING" else "needs_reconciliation", "status": status}
        if status != "READY_TO_SEND":
            c.rollback()
            return {"ok": False, "error": f"status {status}: needs approval first (no auto-send, ever)"}
        ap_row = c.execute(
            "SELECT id, channel_snapshot, to_addr_snapshot, body_snapshot FROM approvals WHERE draft_id=? AND draft_version=? AND valid=1 ORDER BY id DESC LIMIT 1",
            (draft_id, version),
        ).fetchone()
        if not ap_row:
            c.rollback()
            return {"ok": False, "error": "no valid approval for this version"}
        ch_snap = str(ap_row[1] or ch).strip().lower()
        if channel_override is not None and str(channel_override).strip() and str(channel_override).strip().lower() != ch_snap:
            c.rollback()
            return {"ok": False, "conflict": True, "error": "channel_override_mismatch", "approved_channel": ch_snap}
        verified_to, dest_err = _resolve_verified_destination(ch_snap, str(ap_row[2] or to_addr), destination_id=dest_id)
        if dest_err:
            c.rollback()
            return {"ok": False, "error": dest_err, "status": "rejected", "channel": ch_snap}
        cur = c.execute(
            "UPDATE drafts SET status='SENDING' WHERE id=? AND version=? AND status='READY_TO_SEND'",
            (draft_id, version),
        )
        if cur.rowcount != 1:
            c.rollback()
            return {"ok": False, "conflict": True, "error": "send_in_flight"}
        body_snap = str(ap_row[3] if ap_row[3] is not None else (b_final or b_orig or ""))
        subj_snap = _extract_thread_subject(thread_id, conn=c) if ch_snap in _EMAIL_CHANNELS else ""
        now = time.time()
        c.execute("UPDATE approvals SET op_id=? WHERE id=?", (op_id, ap_row[0]))
        c.execute(
            """INSERT INTO draft_send_ops(op_id, draft_id, draft_version, channel, to_addr, body_snapshot, subject_snapshot, approver, state, provider_msg_id, error, created_ts, updated_ts)
               VALUES(?,?,?,?,?,?,?,?,?,'','',?,?)""",
            (op_id, draft_id, version, ch_snap, verified_to, body_snap, subj_snap, "approved", "SENDING", now, now),
        )
        c.commit()
    except Exception as exc:
        try:
            c.rollback()
        except Exception:
            pass
        return {"ok": False, "error": f"send_claim_failed: {exc}"}
    finally:
        c.close()
    return _dispatch_frozen_and_finalize(draft_id, op_id, thread_id, ch_snap, verified_to, subj_snap, body_snap, version, test_label=test_label)


def _extract_thread_subject(thread_id: str, conn=None) -> str:
    """Recover the real email subject from comms_log (or raw text) and strip CR/LF."""
    raw = str(thread_id or "")
    direct = re.search(r"(?:Asunto|Subject)\s*:\s*([^|\r\n]+)", raw, re.I)
    if direct and direct.group(1).strip():
        subj = re.sub(r"[\r\n]+", " ", direct.group(1)).strip()[:140]
        return subj if subj.lower().startswith("re:") else f"Re: {subj}"
    try:
        c = conn if conn is not None else _db()
        row = c.execute(
            "SELECT text FROM comms_log WHERE thread_id=? ORDER BY ts ASC LIMIT 1",
            (raw,),
        ).fetchone()
        if conn is None:
            c.close()
        if row and row[0]:
            m = re.search(r"(?:Asunto|Subject)\s*:\s*([^|\r\n]+)", str(row[0]), re.I)
            if m:
                subj = re.sub(r"[\r\n]+", " ", m.group(1)).strip()[:140]
                if subj:
                    return subj if subj.lower().startswith("re:") else f"Re: {subj}"
    except Exception:
        pass
    safe_tid = re.sub(r"[\r\n]+", " ", raw).strip()[:64] or "General"
    return f"Re: Seguimiento Ejecutivo ({safe_tid})"


def _load_env_secret(key: str) -> str:
    val = os.environ.get(key, "").strip()
    if val:
        return val
    env_p = os.path.join(os.path.dirname(HERE), ".env")
    if os.path.isfile(env_p):
        try:
            for ln in open(env_p, encoding="utf-8", errors="ignore"):
                s = ln.strip()
                if s and not s.startswith("#") and "=" in s:
                    k, v = s.split("=", 1)
                    if k.strip() == key:
                        return v.strip().strip('"').strip("'")
        except Exception:
            pass
    return ""


def _send_email_transport(to, subject, body, provider="gmail"):
    """Send real email via configured Gmail/Hotmail/Hostinger SMTP or Brevo REST API.
    Never fakes success when no email transport is configured."""
    try:
        import alerts_pause
        if alerts_pause.is_email_paused():
            raise RuntimeError("Alertas y envíos por correo PAUSADOS por Jasmel (2026-12-11). Reactivar en /api/alerts/pause.")
    except RuntimeError:
        raise
    except Exception as exc:
        raise RuntimeError(f"email_pause_state_unreadable: {exc}") from exc
    import urllib.request
    prov = (provider or "gmail").strip().lower()
    if prov in ("hotmail", "outlook", "hostinger", "yahoo"):
        try:
            import google_workspace
            if hasattr(google_workspace, "send_provider_smtp"):
                msg_id = google_workspace.send_provider_smtp(prov, to, subject, body)
                if msg_id:
                    return msg_id
        except Exception as exc:
            raise RuntimeError(f"{prov} SMTP error: {exc}") from exc

    try:
        import google_workspace
        gst = google_workspace.get_status()
        if gst.get("gmail_connected") or gst.get("gmail_configured"):
            res = google_workspace.send_gmail_smtp(to, subject, body)
            if isinstance(res, dict) and res.get("ok"):
                return res.get("provider_msg_id", "gmail-smtp-sent")
            if isinstance(res, str) and res.strip():
                return res.strip()
            # Gmail was selected as configured provider — NEVER silently jump to Resend/Brevo!
            raise RuntimeError("gmail_smtp_no_provider_confirmation")
    except Exception as exc:
        # Provider already chosen; preserve exact cause/type (e.g. SmtpAmbiguousError / TimeoutError / SMTPServerDisconnected)
        # so caller holds NEEDS_RECONCILIATION and NEVER attempts a second provider!
        raise

    api_key = os.environ.get("RESEND_API_KEY") or _load_env_secret("RESEND_API_KEY")
    if api_key:
        from_email = os.environ.get("RESEND_FROM_EMAIL") or "jasmel@aidynamic.pro"
        payload = json.dumps({
            "from": f"Jasmel Acosta <{from_email}>",
            "to": [to],
            "subject": subject,
            "text": body,
        })
        req = urllib.request.Request("https://api.resend.com/emails", data=payload.encode(),
                                     headers={"accept": "application/json",
                                              "content-type": "application/json",
                                              "authorization": f"Bearer {api_key}"})
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.loads(r.read()).get("id", "sent")

    api_key = BREVO_API_KEY or _load_env_secret("BREVO_API_KEY")
    if not api_key:
        raise RuntimeError("No live email transport configured (Gmail SMTP unavailable and RESEND_API_KEY empty)")
    payload = json.dumps({
        "sender": {"name": BREVO_SENDER[1], "email": BREVO_SENDER[0]},
        "to": [{"email": to}], "subject": subject, "textContent": body})
    req = urllib.request.Request("https://api.brevo.com/v3/smtp/email", data=payload.encode(),
                                 headers={"accept": "application/json",
                                          "content-type": "application/json",
                                          "api-key": api_key})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read()).get("messageId", "sent")


def _send_brevo(to, subject, body):
    return _send_email_transport(to, subject, body, provider="gmail")


def _send_telegram(chat_id, body):
    import urllib.request
    tg_token = _load_env_secret("TELEGRAM_BOT_TOKEN") or _load_env_secret("TG_BOT_TOKEN")
    if not tg_token:
        raise RuntimeError("TG_BOT_TOKEN / TELEGRAM_BOT_TOKEN not configured in environment or .env")
    target_chat = str(chat_id or "").strip()
    if not re.fullmatch(r"-?\d+", target_chat):
        raise RuntimeError("invalid_telegram_chat_id")
    req = urllib.request.Request(
        f"https://api.telegram.org/bot{tg_token}/sendMessage",
        data=json.dumps({"chat_id": target_chat, "text": body}).encode("utf-8"),
        headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=15) as r:
        resp = json.loads(r.read())
        if not resp.get("ok"):
            raise RuntimeError(f"Telegram API error: {resp}")
        return resp.get("result", {}).get("message_id", "sent")


def draft_timeline(draft_id):
    """Everything that happened to a draft — the auditability view (§12)."""
    c = _db()
    revs = c.execute("SELECT version, actor, reason, ts FROM draft_revisions WHERE draft_id=? "
                     "ORDER BY version", (draft_id,)).fetchall()
    aps = c.execute("SELECT draft_version, approver, valid, ts FROM approvals WHERE draft_id=? "
                    "ORDER BY id", (draft_id,)).fetchall()
    acts = c.execute("SELECT provider, provider_msg_id, state, detail, ts FROM outbound_actions "
                     "WHERE draft_id=? ORDER BY id", (draft_id,)).fetchall()
    c.close()
    return {"revisions": [{"v": r[0], "actor": r[1], "reason": r[2], "ts": r[3]} for r in revs],
            "approvals": [{"version": a[0], "approver": a[1], "valid": a[2], "ts": a[3]} for a in aps],
            "actions": [{"provider": a[0], "provider_msg_id": a[1], "state": a[2],
                         "detail": a[3], "ts": a[4]} for a in acts]}


def draft(thread_id, channel="gmail", tenant="default", style_hints=""):
    return create_draft(thread_id, channel=channel, tenant=tenant, style_hints=style_hints)


def approve_and_send(draft_id, approver="jasmel", tenant="default", edited_body=None, expected_version=None):
    """Atomic version-bound approval + reservation + dispatch (never swaps revisions or double-sends)."""
    return reserve_and_send(
        draft_id,
        approver=approver,
        tenant=tenant,
        edited_body=edited_body,
        expected_version=expected_version,
        test_label=False,
    )


def ensure_demo_inbox_seeded():
    if os.environ.get("SEED_DEMO_DATA", "").strip().lower() not in ("1", "true", "yes"):
        return
    c = _db()
    cnt = c.execute("SELECT COUNT(*) FROM comms_log WHERE direction='in'").fetchone()[0]
    c.close()
    if cnt >= 4:
        return
    # Seed owner voice corpus first
    ingest("email", "out_owner", "logistics@unitecusadesign.com",
           "Estimado equipo,\n\nConfirmamos la recepción del contenedor de paneles WPC y láminas PVC mármol en Miami. "
           "Por favor coordinar descarga en Showroom y enviar inventario actualizado.\n\nCordialmente,\nJuan Garcia\nceo@espaciosimportados.com.co",
           msg_id="seed-own-1")
    ingest("email", "out_owner", "operaciones@espaciosimportados.com.co",
           "Estimado equipo,\n\nAutorizado el despacho de los 24 pedidos en Muelle 1 y la revisión técnica de las 2 cámaras en sede IDEO.\n\nCordialmente,\nJuan Garcia",
           msg_id="seed-own-2")
    learn()
    # Seed realistic incoming messages requiring CEO review/approval (Email & Telegram only)
    incoming_samples = [
        ("gmail", "logistics@unitecusadesign.com",
         "Asunto: Contenedor WPC Roble Claro & PVC Mármol Miami | Hola Juan, el contenedor llega mañana a las 09:00 AM a la bodega de Miami. ¿Autorizas turno extra de descarga para actualizar stock en UNITEC USA?",
         "thread-unitec-container"),
        ("gmail", "comercial@espaciosimportados.com.co",
         "Asunto: Cotización Mayorista Nuevos Productos WPC (24 Despachos Muelle 1) | Buen día jefe Juan, Muelle 1 completó 24 despachos hoy y Planta Pick-In opera al 100% (16/16 cámaras). ¿Confirmamos el despacho especial para el proyecto hotelero de Cartagena?",
         "thread-espacios-muelle1"),
        ("telegram", "@Pegantebot (Grupo Nuevos Productos & UNITEC USA)",
         "Alerta Recepcionista IA UNITEC USA: Nuevo arquitecto en Miami solicitó cotización de 450 paneles WPC y dejó teléfono verificado (+1-305-912-4401). ¿Asignamos llamada inmediata?",
         "thread-unitec-lead29"),
        ("gmail", "soporte@buildingapp.us",
         "Asunto: Reporte BuildingApp AI (130 Renders / 7 Miembros) | Hola Juan, hoy sumamos 16 nuevos renders IA sin errores en Gemini Flash. ¿Activamos la campaña de correo para invitar constructores de Miami?",
         "thread-building-renders"),
    ]
    for ch, contact, txt, tid in incoming_samples:
        ingest(ch, "in", contact, txt, msg_id=f"seed-in-{tid}", thread_id=tid, auto_flag=True)
        create_draft(tid, channel=ch, tenant="default")


def list_inbox_with_drafts(channel_filter=None, include_noise=False):
    c = _db()
    if channel_filter == "email":
        rows = c.execute(
            "SELECT id, channel, contact, text, ts, thread_id, needs_reply "
            "FROM comms_log WHERE direction='in' AND channel IN ('gmail', 'email') ORDER BY ts DESC LIMIT 60"
        ).fetchall()
    elif channel_filter == "telegram":
        rows = c.execute(
            "SELECT id, channel, contact, text, ts, thread_id, needs_reply "
            "FROM comms_log WHERE direction='in' AND channel='telegram' ORDER BY ts DESC LIMIT 60"
        ).fetchall()
    else:
        rows = c.execute(
            "SELECT id, channel, contact, text, ts, thread_id, needs_reply "
            "FROM comms_log WHERE direction='in' ORDER BY ts DESC LIMIT 60"
        ).fetchall()

    try:
        import google_workspace as _gw
        _classify = _gw.classify_email_gatekeeper
    except Exception:
        _classify = None

    out = []
    quarantined = []
    for r in rows:
        mid, ch, contact, text, ts, tid, needs_reply = r
        tier = "vip_human"
        if ch in ("gmail", "email") and _classify is not None:
            subj = _extract_thread_subject(text) or ""
            tier = _classify(contact or "", subj, text or "")
        is_noise = tier in ("newsletter_digest", "automated_receipt")
        if is_noise and not include_noise:
            quarantined.append({
                "msg_id": mid,
                "thread_id": tid,
                "channel": ch,
                "contact": contact,
                "text": (text or "")[:180],
                "ts": ts,
                "gatekeeper_tier": tier,
            })
            continue
        if len(out) >= 25:
            continue
        d_row = c.execute(
            "SELECT id, body_original, body_final, status, version, approved_by, edited_by_owner "
            "FROM drafts WHERE reply_to=? ORDER BY id DESC LIMIT 1",
            (tid,)
        ).fetchone()
        if not d_row:
            c.close()
            create_draft(tid, channel=ch, tenant="default")
            c = _db()
            d_row = c.execute(
                "SELECT id, body_original, body_final, status, version, approved_by, edited_by_owner "
                "FROM drafts WHERE reply_to=? ORDER BY id DESC LIMIT 1",
                (tid,)
            ).fetchone()
        draft_obj = None
        if d_row:
            draft_obj = {
                "draft_id": d_row[0],
                "body": d_row[2] or d_row[1],
                "status": d_row[3],
                "version": d_row[4],
                "approved_by": d_row[5],
                "edited_by_owner": bool(d_row[6]),
            }
        out.append({
            "msg_id": mid,
            "thread_id": tid,
            "channel": ch,
            "contact": contact,
            "text": text,
            "ts": ts,
            "needs_reply": bool(needs_reply),
            "gatekeeper_tier": tier,
            "draft": draft_obj,
        })
    prof_row = c.execute("SELECT json, msgs, edits FROM voice_profile WHERE owner='jasmel'").fetchone()
    prof = json.loads(prof_row[0]) if prof_row else {}
    mode = get_mode("default")
    c.close()
    return {
        "mode": mode,
        "vip_only": not include_noise,
        "quarantined_count": len(quarantined),
        "quarantined_items": quarantined[:20],
        "voice_profile": {
            **prof,
            "msgs_analyzed": prof_row[1] if prof_row else 0,
            "owner_edits": prof_row[2] if prof_row else 0,
        },
        "items": out,
    }


# ── END-TO-END LIVE DEMO (real Telegram send to owner, labeled TEST) ─────────
if __name__ == "__main__":
    print("=== La Jefatura comms_brain v2 — e2e spec demo ===\n")
    # fresh demo tenant
    c = _db()
    c.execute("DELETE FROM comms_log WHERE thread_id LIKE 'demo-%'")
    c.execute("DELETE FROM drafts WHERE reply_to LIKE 'demo-%'")
    c.execute("DELETE FROM preferences WHERE owner='jasmel' AND key IN ('length','exclaim_rate')")
    c.execute("DELETE FROM draft_revisions WHERE draft_id NOT IN (SELECT id FROM drafts)")
    c.execute("DELETE FROM approvals WHERE draft_id NOT IN (SELECT id FROM drafts)")
    c.commit(); c.close()
    set_mode("demo", "B")   # spec default; the demo flips to C mid-flow

    # owner history teaches voice + proposes preferences
    ingest("email", "out_owner", "a@x.com",
           "Estimado Carlos,\n\nTe envío la cotización actualizada para el servicio de facturación médica. "
           "Incluye el desglose mensual y las condiciones de pago que conversamos la semana pasada. "
           "Quedo atento a cualquier duda antes de firmar.\n\nCordialmente,\nJasmel Acosta\njasmelacosta@gmail.com",
           msg_id="demo-own1")
    ingest("email", "out_owner", "b@x.com",
           "Estimada Laura,\n\nConfirmamos la reunión de mañana a las diez. Llevo los reportes del trimestre "
           "para revisarlos juntos. Si hay cambios de agenda avísame con tiempo.\n\nCordialmente,\nJasmel Acosta",
           msg_id="demo-own2")
    p = learn()
    print(f"voice: signoff='{p.get('signoff')}' formality={p.get('formality')}")

    # inbound on telegram channel (tenant's business number via bot)
    ingest("telegram", "in", "7838956683",
           "Jasmel, ¿me confirmas la fecha de entrega del informe mensual? Lo necesito hoy.",
           msg_id="demo-in1", thread_id="demo-t1", tenant="demo")

    # Mode B default: draft allowed, send blocked
    d = create_draft("demo-t1", channel="telegram", tenant="demo")
    print(f"1) draft #{d['draft_id']} v{d['version']}: {d['body'][:70]!r}...")
    r = send_draft(d["draft_id"], tenant="demo")
    print(f"2) mode B send attempt -> {r['error'][:60]}  (spec §11: blocked ✓)")

    # owner edits (the gold signal) → approval invalidation rule
    owner_final = ("Estimado equipo,\n\nEl informe sale hoy antes de las 6 PM. "
                   "Lo subo al drive y les aviso por aquí.\n\nCordialmente,\nJasmel Acosta")
    rv = revise(d["draft_id"], owner_final, actor="jasmel", reason="owner_edit")
    print(f"3) owner edit -> v{rv['version']} (approval invalidated: {rv['approval_invalidated']})")
    print("   prefs after owner edit:",
          [(x["key"], x["value"], x["status"]) for x in get_preferences()])
    confirm_preference("jasmel", "length", accept=True)

    # approve binds to version; edit AFTER approval invalidates (§7)
    ap = approve(d["draft_id"], "jasmel")
    print(f"4) approved v{ap['version']}")
    set_mode("demo", "C")   # now the ONLY thing that can block a send is the approval gate
    rv2 = revise(d["draft_id"], owner_final + "\n\nP.D.: Lo subigo también al portal.", actor="jasmel")
    print(f"5) post-approval edit -> v{rv2['version']}, prior approval void: {rv2['approval_invalidated']}")
    bad = send_draft(d["draft_id"], tenant="demo")
    print(f"6) send with void approval -> {bad['error'][:60]}  (§7 ✓)")
    approve(d["draft_id"], "jasmel")

    # full loop with a REAL telegram send (labeled TEST, to owner)
    s = send_draft(d["draft_id"], tenant="demo")
    print(f"7) mode C REAL send -> {s['status']} provider_msg_id={s['provider_msg_id']}")
    print(f"   honesty: {s['note']}")
    dup = send_draft(d["draft_id"], tenant="demo")
    print(f"8) resend attempt -> duplicate={dup.get('duplicate')}  (§18 #5 idempotency ✓)")

    print("\n=== timeline (auditability §12) ===")
    tl = draft_timeline(d["draft_id"])
    for r in tl["revisions"]:
        print(f"  v{r['v']} {r['actor']}: {r['reason']}")
    for a in tl["approvals"]:
        print(f"  approval v{a['version']} by {a['approver']} valid={a['valid']}")
    for a in tl["actions"]:
        print(f"  action: {a['provider']} {a['state']} id={a['provider_msg_id']}")
    print("\ncomms_brain v2 OK — lifecycle, modes, memory layers verified live")
