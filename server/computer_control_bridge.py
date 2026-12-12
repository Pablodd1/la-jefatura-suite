"""Paired CEO Computer & Desktop Control Bridge (`server/computer_control_bridge.py`).

Lets the CEO control their paired Windows / macOS / Linux computer directly via
Voice or Chat commands in La Jefatura / El Jefecito:
  - Tier 1 (`safe_auto` — instant execution on paired machine):
      * `system_status`: CPU, RAM, disk free, OS, battery, active host telemetry
      * `take_screenshot`: Live desktop screen capture (base64 JPEG/PNG)
      * `open_url`: Open a URL/dashboard/document on the CEO's computer browser
      * `open_app`: Launch allowlisted apps (Excel, Word, Chrome, Edge, Notepad, Calculator, Explorer, VS Code, Zoom, Teams)
      * `find_files`: Read-only filename search in Desktop / Documents / Downloads
      * `clipboard_copy`: Copy text/draft directly to the CEO's computer clipboard
      * `lock_screen`: Immediately lock the CEO's workstation screen
  - Tier 2 (`requires_approval` — Mode C 1-Click CEO confirmation required first):
      * `run_shell`: Run an explicit PowerShell / Bash command on the paired machine
      * `save_file`: Save a text/markdown report directly onto the CEO's Desktop

Security architecture:
  - Outbound-only HTTPS polling from `site_agent/ceo_computer_agent.py` (zero open ports).
  - Short-lived 10-minute pairing codes exchange for a 256-bit machine token stored only as SHA-256 hash.
  - High-impact actions never auto-execute without explicit Mode C approval (`pending_approval` -> `queued`).
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
import secrets
import sqlite3
import time
import uuid
from typing import Any

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
DEFAULT_DB = os.path.join(ROOT, "data", "mc.db")

ONLINE_TTL_SEC = 25.0

ALLOWLISTED_APPS: dict[str, dict[str, str]] = {
    "excel": {"label": "Microsoft Excel", "win": "excel", "mac": "Microsoft Excel", "linux": "libreoffice --calc"},
    "word": {"label": "Microsoft Word", "win": "winword", "mac": "Microsoft Word", "linux": "libreoffice --writer"},
    "powerpoint": {"label": "PowerPoint", "win": "powerpnt", "mac": "Microsoft PowerPoint", "linux": "libreoffice --impress"},
    "outlook": {"label": "Outlook", "win": "outlook", "mac": "Microsoft Outlook", "linux": "thunderbird"},
    "chrome": {"label": "Google Chrome", "win": "chrome", "mac": "Google Chrome", "linux": "google-chrome"},
    "edge": {"label": "Microsoft Edge", "win": "msedge", "mac": "Microsoft Edge", "linux": "microsoft-edge"},
    "notepad": {"label": "Bloc de Notas", "win": "notepad", "mac": "TextEdit", "linux": "gedit"},
    "calculator": {"label": "Calculadora", "win": "calc", "mac": "Calculator", "linux": "gnome-calculator"},
    "explorer": {"label": "Explorador de Archivos", "win": "explorer", "mac": "Finder", "linux": "xdg-open ."},
    "vscode": {"label": "VS Code", "win": "code", "mac": "Visual Studio Code", "linux": "code"},
    "zoom": {"label": "Zoom", "win": "zoom", "mac": "zoom.us", "linux": "zoom"},
    "teams": {"label": "Microsoft Teams", "win": "ms-teams:", "mac": "Microsoft Teams", "linux": "teams"},
    "spotify": {"label": "Spotify", "win": "spotify", "mac": "Spotify", "linux": "spotify"},
}

APP_SYNONYMS: dict[str, str] = {
    "excel": "excel",
    "hoja de calculo": "excel",
    "spreadsheet": "excel",
    "word": "word",
    "powerpoint": "powerpoint",
    "presentacion": "powerpoint",
    "outlook": "outlook",
    "chrome": "chrome",
    "google chrome": "chrome",
    "navegador": "chrome",
    "browser": "chrome",
    "edge": "edge",
    "bloc de notas": "notepad",
    "notas": "notepad",
    "notepad": "notepad",
    "textedit": "notepad",
    "calculadora": "calculator",
    "calculator": "calculator",
    "calc": "calculator",
    "explorador": "explorer",
    "archivos": "explorer",
    "carpetas": "explorer",
    "finder": "explorer",
    "explorer": "explorer",
    "vscode": "vscode",
    "vs code": "vscode",
    "visual studio code": "vscode",
    "zoom": "zoom",
    "teams": "teams",
    "spotify": "spotify",
}

SAFE_AUTO_ACTIONS = {
    "system_status",
    "take_screenshot",
    "open_url",
    "open_app",
    "find_files",
    "clipboard_copy",
    "lock_screen",
}

APPROVAL_REQUIRED_ACTIONS = {
    "run_shell",
    "save_file",
}

SCHEMA = """
CREATE TABLE IF NOT EXISTS paired_machines (
    machine_id TEXT PRIMARY KEY,
    label TEXT NOT NULL,
    os_platform TEXT DEFAULT '',
    hostname TEXT DEFAULT '',
    token_hash TEXT NOT NULL,
    approval_mode TEXT DEFAULT 'safe_auto_risky_confirm',
    capabilities_json TEXT DEFAULT '[]',
    metrics_json TEXT DEFAULT '{}',
    last_heartbeat REAL DEFAULT 0,
    created_at REAL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS machine_pairing_codes (
    pair_code TEXT PRIMARY KEY,
    label TEXT NOT NULL,
    created_at REAL NOT NULL,
    expires_at REAL NOT NULL,
    claimed_machine_id TEXT DEFAULT ''
);

CREATE TABLE IF NOT EXISTS machine_commands (
    cmd_id TEXT PRIMARY KEY,
    machine_id TEXT NOT NULL,
    action_type TEXT NOT NULL,
    risk_tier TEXT NOT NULL,
    title TEXT NOT NULL,
    instruction TEXT DEFAULT '',
    params_json TEXT DEFAULT '{}',
    status TEXT NOT NULL,
    output_text TEXT DEFAULT '',
    screenshot_b64 TEXT DEFAULT '',
    requested_via TEXT DEFAULT 'chat',
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_machine_cmds_mid_st ON machine_commands(machine_id, status, created_at);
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


def _hash_token(raw_token: str) -> str:
    return hashlib.sha256((raw_token or "").encode("utf-8")).hexdigest()


def _format_machine(row: sqlite3.Row | dict[str, Any], now: float | None = None) -> dict[str, Any]:
    d = dict(row)
    ts_now = now if now is not None else time.time()
    hb = float(d.get("last_heartbeat") or 0)
    online = (ts_now - hb) <= ONLINE_TTL_SEC if hb > 0 else False
    try:
        caps = json.loads(d.get("capabilities_json") or "[]")
    except Exception:
        caps = []
    try:
        metrics = json.loads(d.get("metrics_json") or "{}")
    except Exception:
        metrics = {}
    return {
        "machine_id": d["machine_id"],
        "label": d["label"],
        "os_platform": d.get("os_platform") or "unknown",
        "hostname": d.get("hostname") or "",
        "approval_mode": d.get("approval_mode") or "safe_auto_risky_confirm",
        "capabilities": caps,
        "metrics": metrics,
        "online": online,
        "seconds_since_heartbeat": round(ts_now - hb, 1) if hb > 0 else None,
        "last_heartbeat": hb,
        "created_at": d.get("created_at"),
    }


def _format_command(row: sqlite3.Row | dict[str, Any], include_screenshot: bool = True) -> dict[str, Any]:
    d = dict(row)
    try:
        params = json.loads(d.get("params_json") or "{}")
    except Exception:
        params = {}
    shot = d.get("screenshot_b64") or ""
    return {
        "cmd_id": d["cmd_id"],
        "machine_id": d["machine_id"],
        "action_type": d["action_type"],
        "risk_tier": d["risk_tier"],
        "title": d["title"],
        "instruction": d.get("instruction") or "",
        "params": params,
        "status": d["status"],
        "output_text": d.get("output_text") or "",
        "has_screenshot": bool(shot),
        "screenshot_b64": shot if include_screenshot else "",
        "requested_via": d.get("requested_via") or "chat",
        "created_at": d.get("created_at"),
        "updated_at": d.get("updated_at"),
    }


# ── 1. Pairing & Machine Lifecycle ────────────────────────────────────────────

def create_pairing_invite(label: str = "Computadora Principal del CEO", ttl_sec: int = 900, db_path: str | None = None) -> dict[str, Any]:
    """Generate a one-time 8-char pairing code valid for 15 minutes."""
    clean_lbl = (label or "Computadora Principal del CEO").strip()[:80]
    code = f"{secrets.token_hex(2).upper()}-{secrets.token_hex(2).upper()}"
    now = time.time()
    exp = now + max(60, int(ttl_sec))
    conn = _con(db_path)
    conn.execute(
        "INSERT INTO machine_pairing_codes (pair_code, label, created_at, expires_at, claimed_machine_id) VALUES (?,?,?,?,?)",
        (code, clean_lbl, now, exp, ""),
    )
    conn.commit()
    conn.close()
    portal = os.environ.get("PUBLIC_PORTAL_URL", "https://la-jefatura-portal.vercel.app").rstrip("/")
    return {
        "ok": True,
        "pair_code": code,
        "label": clean_lbl,
        "expires_in_sec": int(exp - now),
        "install_command_win": f"curl -fsSL {portal}/api/computer/agent.py -o ceo_computer_agent.py ; python ceo_computer_agent.py --server {portal} --pair-code {code}",
        "install_command_unix": f"curl -fsSL {portal}/api/computer/agent.py -o ceo_computer_agent.py && python3 ceo_computer_agent.py --server {portal} --pair-code {code}",
    }


def claim_pairing_code(
    pair_code: str,
    hostname: str = "",
    os_platform: str = "",
    capabilities: list[str] | None = None,
    db_path: str | None = None,
) -> dict[str, Any]:
    """Exchange a valid one-time pairing code for a persistent machine_id + secret token."""
    code = (pair_code or "").strip().upper()
    if not code:
        return {"ok": False, "error": "pair_code_required"}
    now = time.time()
    conn = _con(db_path)
    row = conn.execute("SELECT * FROM machine_pairing_codes WHERE pair_code=?", (code,)).fetchone()
    if not row:
        conn.close()
        return {"ok": False, "error": "invalid_pair_code"}
    if row["claimed_machine_id"]:
        conn.close()
        return {"ok": False, "error": "pair_code_already_claimed"}
    if float(row["expires_at"]) < now:
        conn.close()
        return {"ok": False, "error": "pair_code_expired"}

    mid = "MAC-" + uuid.uuid4().hex[:8].upper()
    raw_token = "ljm_" + secrets.token_urlsafe(32)
    tok_hash = _hash_token(raw_token)
    caps = capabilities or sorted(list(SAFE_AUTO_ACTIONS | APPROVAL_REQUIRED_ACTIONS))
    conn.execute(
        """INSERT INTO paired_machines
           (machine_id, label, os_platform, hostname, token_hash, approval_mode, capabilities_json, metrics_json, last_heartbeat, created_at)
           VALUES (?,?,?,?,?,?,?,?,?,?)""",
        (mid, row["label"], (os_platform or "")[:80], (hostname or "")[:120], tok_hash, "safe_auto_risky_confirm", json.dumps(caps), "{}", now, now),
    )
    conn.execute("UPDATE machine_pairing_codes SET claimed_machine_id=? WHERE pair_code=?", (mid, code))
    # Reassign any waiting 'UNPAIRED-DEFAULT' commands to this newly paired machine!
    conn.execute("UPDATE machine_commands SET machine_id=? WHERE machine_id='UNPAIRED-DEFAULT' AND status IN ('queued', 'pending_approval')", (mid,))
    conn.commit()
    conn.close()
    return {
        "ok": True,
        "machine_id": mid,
        "machine_token": raw_token,
        "label": row["label"],
    }


def _verify_machine_auth(conn: sqlite3.Connection, machine_id: str, raw_token: str) -> sqlite3.Row | None:
    mid = (machine_id or "").strip()
    tok = (raw_token or "").strip()
    if not (mid and tok):
        return None
    row = conn.execute("SELECT * FROM paired_machines WHERE machine_id=?", (mid,)).fetchone()
    if not row:
        return None
    if not hmac.compare_digest(row["token_hash"], _hash_token(tok)):
        return None
    return row


def agent_heartbeat_and_poll(
    machine_id: str,
    machine_token: str,
    metrics: dict[str, Any] | None = None,
    os_platform: str = "",
    hostname: str = "",
    db_path: str | None = None,
) -> dict[str, Any]:
    """Authenticated agent heartbeat: updates telemetry and claims up to 3 queued commands."""
    conn = _con(db_path)
    row = _verify_machine_auth(conn, machine_id, machine_token)
    if not row:
        conn.close()
        return {"ok": False, "error": "unauthorized_machine"}
    now = time.time()
    m_json = json.dumps(metrics or {}, ensure_ascii=False)[:4000]
    conn.execute(
        """UPDATE paired_machines
           SET last_heartbeat=?,
               metrics_json=CASE WHEN ?!='{}' THEN ? ELSE metrics_json END,
               os_platform=CASE WHEN ?!='' THEN ? ELSE os_platform END,
               hostname=CASE WHEN ?!='' THEN ? ELSE hostname END
           WHERE machine_id=?""",
        (now, m_json, m_json, os_platform[:80], os_platform[:80], hostname[:120], hostname[:120], machine_id),
    )
    cmd_rows = conn.execute(
        "SELECT * FROM machine_commands WHERE machine_id=? AND status='queued' ORDER BY created_at ASC LIMIT 3",
        (machine_id,),
    ).fetchall()
    claimed = []
    for cr in cmd_rows:
        conn.execute("UPDATE machine_commands SET status='running', updated_at=? WHERE cmd_id=?", (now, cr["cmd_id"]))
        claimed.append(_format_command(cr, include_screenshot=False))
    conn.commit()
    conn.close()
    return {"ok": True, "machine_id": machine_id, "commands": claimed, "server_ts": now}


def agent_report_result(
    machine_id: str,
    machine_token: str,
    cmd_id: str,
    ok: bool = True,
    output_text: str = "",
    screenshot_b64: str = "",
    db_path: str | None = None,
) -> dict[str, Any]:
    """Authenticated agent callback storing command execution output & optional screenshot."""
    conn = _con(db_path)
    row = _verify_machine_auth(conn, machine_id, machine_token)
    if not row:
        conn.close()
        return {"ok": False, "error": "unauthorized_machine"}
    cid = (cmd_id or "").strip()
    st = "completed" if ok else "failed"
    now = time.time()
    cur = conn.execute(
        """UPDATE machine_commands
           SET status=?, output_text=?, screenshot_b64=?, updated_at=?
           WHERE cmd_id=? AND machine_id=?""",
        (st, (output_text or "")[:8000], (screenshot_b64 or "")[:900000], now, cid, machine_id),
    )
    conn.commit()
    updated = cur.rowcount > 0
    conn.close()
    return {"ok": updated, "cmd_id": cid, "status": st}


# ── 2. Queueing, Approving & Querying Commands ───────────────────────────────

def _pick_target_machine(conn: sqlite3.Connection, machine_id: str = "") -> tuple[str, dict[str, Any] | None]:
    now = time.time()
    if machine_id:
        row = conn.execute("SELECT * FROM paired_machines WHERE machine_id=?", (machine_id.strip(),)).fetchone()
        if row:
            return row["machine_id"], _format_machine(row, now=now)
    rows = conn.execute("SELECT * FROM paired_machines ORDER BY last_heartbeat DESC, created_at DESC").fetchall()
    if rows:
        m = _format_machine(rows[0], now=now)
        return m["machine_id"], m
    return "UNPAIRED-DEFAULT", None


def queue_command(
    action_type: str,
    params: dict[str, Any] | None = None,
    instruction: str = "",
    title: str = "",
    machine_id: str = "",
    requested_via: str = "chat",
    force_approval: bool = False,
    db_path: str | None = None,
) -> dict[str, Any]:
    act = (action_type or "").strip().lower()
    if act not in SAFE_AUTO_ACTIONS and act not in APPROVAL_REQUIRED_ACTIONS:
        return {"ok": False, "error": f"unsupported_action_type:{act}"}
    params = dict(params or {})
    if act == "open_app":
        raw_app = str(params.get("app") or "").strip().lower()
        canonical = APP_SYNONYMS.get(raw_app, raw_app)
        if canonical not in ALLOWLISTED_APPS:
            return {"ok": False, "error": f"app_not_in_safe_allowlist:{raw_app}", "allowed_apps": sorted(ALLOWLISTED_APPS.keys())}
        params["app"] = canonical
        params["app_meta"] = ALLOWLISTED_APPS[canonical]

    needs_approval = force_approval or (act in APPROVAL_REQUIRED_ACTIONS)
    risk_tier = "requires_approval" if needs_approval else "safe_auto"
    status = "pending_approval" if needs_approval else "queued"
    cid = "CMD-" + uuid.uuid4().hex[:8].upper()
    now = time.time()

    conn = _con(db_path)
    target_mid, target_machine = _pick_target_machine(conn, machine_id=machine_id)
    clean_title = (title or f"{act.replace('_', ' ').title()}").strip()[:140]
    conn.execute(
        """INSERT INTO machine_commands
           (cmd_id, machine_id, action_type, risk_tier, title, instruction, params_json, status, output_text, screenshot_b64, requested_via, created_at, updated_at)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (cid, target_mid, act, risk_tier, clean_title, (instruction or "")[:600], json.dumps(params, ensure_ascii=False), status, "", "", requested_via, now, now),
    )
    conn.commit()
    row = conn.execute("SELECT * FROM machine_commands WHERE cmd_id=?", (cid,)).fetchone()
    conn.close()
    return {
        "ok": True,
        "command": _format_command(row),
        "machine": target_machine,
        "machine_paired": target_machine is not None,
        "machine_online": bool(target_machine and target_machine.get("online")),
    }


def decide_command(cmd_id: str, decision: str = "approve", db_path: str | None = None) -> dict[str, Any]:
    cid = (cmd_id or "").strip()
    dec = (decision or "approve").strip().lower()
    if not cid:
        return {"ok": False, "error": "cmd_id_required"}
    conn = _con(db_path)
    row = conn.execute("SELECT * FROM machine_commands WHERE cmd_id=?", (cid,)).fetchone()
    if not row:
        conn.close()
        return {"ok": False, "error": "command_not_found"}
    now = time.time()
    if dec in ("approve", "approved", "run", "execute"):
        new_st = "queued"
    elif dec in ("cancel", "reject", "remove", "delete"):
        new_st = "cancelled"
    else:
        conn.close()
        return {"ok": False, "error": f"invalid_decision:{dec}"}
    conn.execute("UPDATE machine_commands SET status=?, updated_at=? WHERE cmd_id=?", (new_st, now, cid))
    conn.commit()
    updated = conn.execute("SELECT * FROM machine_commands WHERE cmd_id=?", (cid,)).fetchone()
    conn.close()
    return {"ok": True, "command": _format_command(updated)}


def get_overview(limit_commands: int = 20, include_screenshots: bool = True, db_path: str | None = None) -> dict[str, Any]:
    conn = _con(db_path)
    now = time.time()
    m_rows = conn.execute("SELECT * FROM paired_machines ORDER BY last_heartbeat DESC, created_at DESC").fetchall()
    c_rows = conn.execute(
        "SELECT * FROM machine_commands WHERE status!='cancelled' ORDER BY created_at DESC LIMIT ?",
        (max(1, int(limit_commands)),),
    ).fetchall()
    conn.close()
    machines = [_format_machine(r, now=now) for r in m_rows]
    commands = [_format_command(r, include_screenshot=include_screenshots) for r in c_rows]
    online_cnt = sum(1 for m in machines if m["online"])
    pending_appr = sum(1 for c in commands if c["status"] == "pending_approval")
    queued_cnt = sum(1 for c in commands if c["status"] in ("queued", "running"))
    return {
        "ok": True,
        "machines": machines,
        "commands": commands,
        "counts": {
            "machines_total": len(machines),
            "machines_online": online_cnt,
            "pending_approval": pending_appr,
            "queued_or_running": queued_cnt,
        },
        "allowed_apps": ALLOWLISTED_APPS,
    }


def unpair_machine(machine_id: str, db_path: str | None = None) -> dict[str, Any]:
    mid = (machine_id or "").strip()
    if not mid:
        return {"ok": False, "error": "machine_id_required"}
    conn = _con(db_path)
    cur = conn.execute("DELETE FROM paired_machines WHERE machine_id=?", (mid,))
    conn.commit()
    removed = cur.rowcount > 0
    conn.close()
    return {"ok": removed, "machine_id": mid}


# ── 3. Natural Language Voice & Chat Intent Detection & Execution ─────────────

_COMPUTER_NOUN_RE = re.compile(
    r"\b(mi\s+(?:pc|computadora|computador|laptop|mac|port[aá]til|m[aá]quina|escritorio|ordenador)|"
    r"my\s+(?:pc|computer|laptop|mac|macbook|machine|desktop|workstation)|"
    r"en\s+la\s+(?:pc|computadora|laptop|m[aá]quina)|on\s+the\s+(?:pc|computer|laptop|machine))\b",
    re.I,
)

_DIRECT_DESKTOP_CMD_RE = re.compile(
    r"\b(captura\s+de\s+(?:mi\s+)?pantalla|screenshot\s+(?:of\s+)?my\s+(?:screen|pc|computer|laptop)|"
    r"take\s+a\s+screenshot\s+of\s+my|bloquea(?:r)?\s+mi\s+(?:pc|computadora|pantalla|laptop)|"
    r"lock\s+my\s+(?:pc|computer|screen|laptop))\b",
    re.I,
)


def is_computer_command(text: str) -> bool:
    s = (text or "").strip()
    if not s:
        return False
    if _DIRECT_DESKTOP_CMD_RE.search(s):
        return True
    if not _COMPUTER_NOUN_RE.search(s):
        return False
    return bool(
        re.search(
            r"\b(abre|abrir|open|lanza|launch|inicia|start|captura|pantalla|screenshot|screen|"
            r"bloquea|bloquear|lock|busca|buscar|find|search|archivo|file|documento|"
            r"estado|salud|bater[ií]a|disco|ram|cpu|status|health|battery|disk|"
            r"copia|portapapeles|clipboard|ejecuta|corre|run|execute|terminal|powershell|comando|command|guarda|save)\b",
            s,
            re.I,
        )
    )


def execute_natural_command(
    text: str,
    requested_via: str = "voice",
    lang: str = "es",
    db_path: str | None = None,
) -> dict[str, Any]:
    """Parse natural voice/chat CEO request for their computer and queue/stage it safely."""
    raw = (text or "").strip()
    low = raw.lower()
    is_en = str(lang).lower().startswith("en")

    action_type = "system_status"
    params: dict[str, Any] = {}
    title = ""

    # 1. Lock screen
    if re.search(r"\b(bloquea|bloquear|lock)\b", low):
        action_type = "lock_screen"
        title = "🔒 Lock CEO Computer Screen" if is_en else "🔒 Bloquear Pantalla de Mi Computadora"

    # 2. Screenshot
    elif re.search(r"\b(captura|pantalla|screenshot|screen|qu[eé]\s+hay\s+en\s+mi\s+pantalla)\b", low):
        action_type = "take_screenshot"
        title = "📸 Desktop Screenshot" if is_en else "📸 Captura de Pantalla en Vivo"

    # 3. Open URL
    elif re.search(r"https?://[^\s]+", raw) and re.search(r"\b(abre|abrir|open|lanza|ve\s+a)\b", low):
        m_url = re.search(r"(https?://[^\s]+)", raw)
        url = m_url.group(1) if m_url else "https://la-jefatura-portal.vercel.app"
        action_type = "open_url"
        params = {"url": url}
        title = f"🌐 {'Open' if is_en else 'Abrir'} {url[:55]}"

    # 4. Open allowlisted application
    elif re.search(r"\b(abre|abrir|open|lanza|launch|inicia|start)\b", low):
        matched_app = ""
        for syn, canon in sorted(APP_SYNONYMS.items(), key=lambda kv: -len(kv[0])):
            if re.search(r"\b" + re.escape(syn) + r"\b", low):
                matched_app = canon
                break
        if matched_app:
            action_type = "open_app"
            params = {"app": matched_app}
            lbl = ALLOWLISTED_APPS[matched_app]["label"]
            title = f"🚀 {'Open' if is_en else 'Abrir'} {lbl}"
        else:
            # If opening a named website like "abre gmail / youtube / google docs en mi pc"
            site_Shortcuts = {
                "gmail": "https://mail.google.com",
                "calendar": "https://calendar.google.com",
                "calendario": "https://calendar.google.com",
                "drive": "https://drive.google.com",
                "docs": "https://docs.google.com",
                "youtube": "https://www.youtube.com",
                "jefatura": "https://la-jefatura-portal.vercel.app/demo.html?nosplash=1",
            }
            found_url = ""
            for kw, u in site_Shortcuts.items():
                if kw in low:
                    found_url = u
                    break
            if found_url:
                action_type = "open_url"
                params = {"url": found_url}
                title = f"🌐 {'Open' if is_en else 'Abrir'} {found_url}"
            else:
                action_type = "run_shell"
                params = {"command": raw}
                title = f"⚡ {'Custom Computer Task' if is_en else 'Tarea en Computadora'}: {raw[:55]}"

    # 5. Find files
    elif re.search(r"\b(busca|buscar|encuentra|find|search|archivo|file|documento|pdf|contrato|factura)\b", low):
        # Extract query keywords
        cleaned = re.sub(
            r"\b(en|mi|la|el|pc|computadora|computador|laptop|mac|m[aá]quina|on|my|computer|machine|busca|buscar|encuentra|find|search|archivo|archivos|file|files|documento|por\s+favor|please)\b",
            " ",
            low,
            flags=re.I,
        )
        q_term = re.sub(r"\s+", " ", cleaned).strip(" :.-'\"«»") or "pdf"
        action_type = "find_files"
        params = {"query": q_term[:80]}
        title = f"📂 {'Find files matching' if is_en else 'Buscar archivos'}: «{q_term[:45]}»"

    # 6. Clipboard
    elif re.search(r"\b(copia|portapapeles|clipboard)\b", low):
        parts = raw.split(":", 1)
        clip_txt = parts[1].strip() if len(parts) > 1 else raw
        action_type = "clipboard_copy"
        params = {"text": clip_txt[:4000]}
        title = "📋 Copy to Computer Clipboard" if is_en else "📋 Copiar al Portapapeles de Mi PC"

    # 7. Shell / custom script execution (Mode C Approval Gated!)
    elif re.search(r"\b(ejecuta|corre|run|execute|powershell|terminal|comando|command|script)\b", low):
        parts = raw.split(":", 1)
        sh_cmd = parts[1].strip() if len(parts) > 1 else raw
        action_type = "run_shell"
        params = {"command": sh_cmd[:500]}
        title = f"🛡️ {'Run Command (Approval Required)' if is_en else 'Ejecutar Comando (Requiere Aprobación)'}: {sh_cmd[:45]}"

    # 8. Default: System health / battery / disk / CPU check
    else:
        action_type = "system_status"
        title = "💻 Check Computer Health (CPU/RAM/Disk)" if is_en else "💻 Salud de Mi Computadora (CPU · RAM · Disco)"

    res = queue_command(
        action_type=action_type,
        params=params,
        instruction=raw,
        title=title,
        requested_via=requested_via,
        db_path=db_path,
    )
    if not res.get("ok"):
        err = res.get("error", "error")
        return {"ok": False, "reply": f"No pude enviar la orden a tu computadora ({err}).", "result": res}

    cmd_obj = res["command"]
    paired = res["machine_paired"]
    online = res["machine_online"]
    m_lbl = (res.get("machine") or {}).get("label") or ("your computer" if is_en else "tu computadora")

    if cmd_obj["status"] == "pending_approval":
        reply = (
            f"🛡️ Orden #{cmd_obj['cmd_id']} («{cmd_obj['title']}») preparada para {m_lbl}. Como es una acción avanzada, apruébala en 1 clic para ejecutarla."
            if not is_en
            else f"🛡️ Command #{cmd_obj['cmd_id']} ('{cmd_obj['title']}') staged for {m_lbl}. Approve in 1 click to execute."
        )
    elif not paired:
        reply = (
            f"💻 Orden #{cmd_obj['cmd_id']} («{cmd_obj['title']}») en cola. Vincula tu PC o Mac en la pestaña «💻 Mi PC» con el comando de 1 clic y se ejecutará al instante."
            if not is_en
            else f"💻 Command #{cmd_obj['cmd_id']} ('{cmd_obj['title']}') queued. Pair your PC or Mac in the '💻 My PC' tab and it will run immediately."
        )
    elif online:
        reply = (
            f"💻 Enviado en vivo a {m_lbl}: «{cmd_obj['title']}» (#{cmd_obj['cmd_id']}). Ejecutándose ahora mismo."
            if not is_en
            else f"💻 Sent live to {m_lbl}: '{cmd_obj['title']}' (#{cmd_obj['cmd_id']}). Running right now."
        )
    else:
        reply = (
            f"💻 Orden #{cmd_obj['cmd_id']} («{cmd_obj['title']}») en cola para {m_lbl} (actualmente desconectada; correrá apenas tu agente local esté encendido)."
            if not is_en
            else f"💻 Command #{cmd_obj['cmd_id']} ('{cmd_obj['title']}') queued for {m_lbl} (currently offline; will run as soon as your desktop agent connects)."
        )

    card = {
        "kind": "computer_command",
        "id": cmd_obj["cmd_id"],
        "title": cmd_obj["title"],
        "summary": reply,
        "when": "Requiere Aprobación 1-Clic" if cmd_obj["status"] == "pending_approval" else ("En Vivo" if online else "En Cola"),
        "status": cmd_obj["status"],
        "can_complete": cmd_obj["status"] == "pending_approval",
        "can_remove": True,
    }
    return {
        "ok": True,
        "action": "computer_control",
        "reply": reply,
        "command": cmd_obj,
        "machine": res.get("machine"),
        "cards": [card],
        "ui": {"open_workspace_view": "co:computer", "refresh_computer": True},
    }
