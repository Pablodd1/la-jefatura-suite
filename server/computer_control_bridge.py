"""Paired CEO Multi-Device Control Bridge (`server/computer_control_bridge.py`).

Lets the CEO control their paired **Windows**, **macOS (with Freefall UI / AppleScript)**,
**Apple iPhone (iOS Shortcuts Webhook & Poll)**, and **Linux** devices directly via
Voice, Chat, or Responsive Mobile UI in La Jefatura / El Jefecito:
  - Tier 1 (`safe_auto` — instant execution on paired device):
      * `system_status`: CPU, RAM, disk free, OS, battery, Freefall/UIA capabilities
      * `take_screenshot`: Live desktop screen capture (base64 JPEG/PNG)
      * `open_url`: Open a URL/dashboard/document on the device browser (Mac/Win/iPhone/Linux)
      * `open_app`: Launch allowlisted apps (Excel, Word, Chrome, Edge, Safari, Notes, Calendar, Finder, Explorer, VS Code, Zoom, Teams)
      * `find_files`: Read-only filename search in Desktop / Documents / Downloads
      * `clipboard_copy`: Copy text/draft directly to the device clipboard
      * `lock_screen`: Immediately lock the workstation screen
  - Tier 2 (`requires_approval` — Mode C 1-Click CEO confirmation required first):
      * `desktop_ui_task`: Multi-step GUI automation (`freefall run` on macOS Apple Silicon or PowerShell UIA / AppleScript fallback; supports `dry_run=true` safe smoke/simulation)
      * `run_shell`: Run an explicit PowerShell / Bash command on the paired machine
      * `save_file`: Save a text/markdown report directly into ~/Desktop/LaJefatura

Security architecture:
  - Outbound-only HTTPS polling from `site_agent/ceo_computer_agent.py` (zero open ports) + token-authenticated iOS Shortcuts webhook.
  - Short-lived 15-minute pairing codes exchange for a 256-bit machine token stored only as SHA-256 hash.
  - High-impact actions (`desktop_ui_task`, `run_shell`, `save_file`) never auto-execute without explicit Mode C approval (`pending_approval` -> `queued`).
  - Instant Emergency Stop (`emergency_stop_all`) cancels all queued/pending device commands across Windows, Mac, Linux, and iPhone.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
import secrets
import sqlite3
import tempfile
import time
import urllib.parse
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
    "explorer": {"label": "Explorador / Finder", "win": "explorer", "mac": "Finder", "linux": "xdg-open ."},
    "vscode": {"label": "VS Code", "win": "code", "mac": "Visual Studio Code", "linux": "code"},
    "zoom": {"label": "Zoom", "win": "zoom", "mac": "zoom.us", "linux": "zoom"},
    "teams": {"label": "Microsoft Teams", "win": "ms-teams:", "mac": "Microsoft Teams", "linux": "teams"},
    "spotify": {"label": "Spotify", "win": "spotify", "mac": "Spotify", "linux": "spotify"},
    "safari": {"label": "Safari / Navegador", "win": "msedge", "mac": "Safari", "linux": "xdg-open https://"},
    "whatsapp": {"label": "WhatsApp Desktop", "win": "whatsapp:", "mac": "WhatsApp", "linux": "whatsapp-for-linux"},
    "calendar": {"label": "Calendario / Calendar", "win": "outlookcal:", "mac": "Calendar", "linux": "gnome-calendar"},
    "mail": {"label": "Correo / Mail", "win": "mailto:", "mac": "Mail", "linux": "thunderbird"},
    "pages": {"label": "Apple Pages / Word", "win": "winword", "mac": "Pages", "linux": "libreoffice --writer"},
    "numbers": {"label": "Apple Numbers / Excel", "win": "excel", "mac": "Numbers", "linux": "libreoffice --calc"},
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
    "safari": "safari",
    "whatsapp": "whatsapp",
    "calendar": "calendar",
    "calendario app": "calendar",
    "mail": "mail",
    "correo app": "mail",
    "pages": "pages",
    "numbers": "numbers",
    "freefall": "freefall",
}

ALLOWLISTED_APPS["freefall"] = {"label": "Freefall Voice & UI (macOS)", "win": "powershell", "mac": "Freefall", "linux": "bash"}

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
    "desktop_ui_task",
    "browser_task_run",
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


def _infer_platform_family(os_platform: str, machine_id: str = "", capabilities: list[Any] | dict[str, Any] | None = None) -> str:
    os_low = str(os_platform or "").lower()
    mid_low = str(machine_id or "").lower()
    if mid_low.startswith("ios-") or any(k in os_low for k in ("iphone", "ipad", "ios", "shortcut")):
        return "iphone"
    if any(k in os_low for k in ("darwin", "mac", "osx", "apple silicon")):
        return "macos"
    if any(k in os_low for k in ("win", "windows", "pc")):
        return "windows"
    if any(k in os_low for k in ("linux", "ubuntu", "debian")):
        return "linux"
    if isinstance(capabilities, dict):
        pf = str(capabilities.get("platform_family") or "").lower()
        if pf in ("windows", "macos", "iphone", "linux"):
            return pf
    return "unknown"


def _format_machine(row: sqlite3.Row | dict[str, Any], now: float | None = None) -> dict[str, Any]:
    d = dict(row)
    ts_now = now if now is not None else time.time()
    hb = float(d.get("last_heartbeat") or 0)
    try:
        caps = json.loads(d.get("capabilities_json") or "[]")
    except Exception:
        caps = []
    try:
        metrics = json.loads(d.get("metrics_json") or "{}")
    except Exception:
        metrics = {}
    platform_family = _infer_platform_family(d.get("os_platform") or "", d.get("machine_id") or "", caps)
    is_iphone = platform_family == "iphone"
    online = True if (is_iphone and d.get("created_at")) else ((ts_now - hb) <= ONLINE_TTL_SEC if hb > 0 else False)
    caps_dict = caps if isinstance(caps, dict) else (metrics.get("capabilities") if isinstance(metrics.get("capabilities"), dict) else {})
    freefall_ready = bool((caps_dict or {}).get("freefall_cli") or (isinstance(caps, list) and "freefall" in caps))
    return {
        "machine_id": d["machine_id"],
        "label": d["label"],
        "os_platform": d.get("os_platform") or "unknown",
        "platform_family": platform_family,
        "connection_mode": "ios_shortcuts_webhook" if is_iphone else "outbound_https_agent",
        "freefall_ready": freefall_ready,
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
    win_cmd = f"curl -fsSL {portal}/api/computer/agent.py -o ceo_computer_agent.py ; python ceo_computer_agent.py --server {portal} --pair-code {code}"
    unix_cmd = f"curl -fsSL {portal}/api/computer/agent.py -o ceo_computer_agent.py && python3 ceo_computer_agent.py --server {portal} --pair-code {code}"
    return {
        "ok": True,
        "pair_code": code,
        "label": clean_lbl,
        "expires_in_sec": int(exp - now),
        "install_command_win": win_cmd,
        "install_command_unix": unix_cmd,
        "install_command_mac": unix_cmd,
        "install_command_linux": unix_cmd,
        "mac_freefall_setup_command": f"curl -fsSL {portal}/api/computer/mac_freefall_setup.sh | bash",
        "smoke_test_command_win": f"curl -fsSL {portal}/api/computer/agent.py -o ceo_computer_agent.py ; python ceo_computer_agent.py --smoke-test --dry-run --server {portal}",
        "smoke_test_command_mac": f"curl -fsSL {portal}/api/computer/agent.py -o ceo_computer_agent.py && python3 ceo_computer_agent.py --smoke-test --dry-run --server {portal}",
        "device_profiles": {
            "windows": "PowerShell UIA / SendKeys + Captura nativa + Apps Office + Modo Seguro (Esc / Freno 1-Clic)",
            "macos": "Apple Silicon Freefall (UI + Voz) o AppleScript + screencapture + pbcopy (`python3` requerido)",
            "iphone": "Atajos Apple (Shortcuts) via Webhook HTTPS (/api/computer/iphone_webhook) + Siri + PWA Responsive",
            "linux": "xdotool + xclip + LibreOffice + Python 3 agente HTTPS saliente",
        },
    }


def get_mac_freefall_setup_script(portal_url: str = "") -> str:
    """Return a clean macOS helper script verifying Apple Silicon, Freefall CLI, permissions & companion agent."""
    portal = (portal_url or os.environ.get("PUBLIC_PORTAL_URL", "https://la-jefatura-portal.vercel.app")).rstrip("/")
    return f"""#!/usr/bin/env bash
set -euo pipefail
echo "══════════════════════════════════════════════════════════"
echo " 🍎 La Jefatura CEO — Mac & Freefall Setup + Smoke Test"
echo "══════════════════════════════════════════════════════════"
ARCH="$(uname -m)"
MAC_VER="$(sw_vers -productVersion 2>/dev/null || echo 'unknown')"
echo "• Arquitectura : $ARCH"
echo "• macOS        : $MAC_VER"
if [[ "$ARCH" != "arm64" ]]; then
  echo "⚠️  Freefall nativo requiere Apple Silicon (M1-M4) y macOS 14+."
  echo "   El agente de La Jefatura seguirá funcionando con AppleScript/screencapture."
fi
if ! command -v python3 >/dev/null 2>&1; then
  echo "❌ Falta python3. Instala Xcode Command Line Tools: xcode-select --install"
  exit 1
fi
echo "• Python3      : $(python3 --version)"
if ! command -v freefall >/dev/null 2>&1 && [[ ! -x /opt/homebrew/bin/freefall ]]; then
  if [[ "$ARCH" == "arm64" ]]; then
    echo "📦 Instalando Freefall (walidboulanouar/freefall)..."
    curl -fsSL https://walidboulanouar.github.io/freefall/install.sh | sh || true
  fi
fi
FF_BIN="$(command -v freefall || ([ -x /opt/homebrew/bin/freefall ] && echo /opt/homebrew/bin/freefall) || true)"
if [[ -n "$FF_BIN" ]]; then
  echo "✅ Freefall detectado: $FF_BIN"
  "$FF_BIN" doctor || true
else
  echo "ℹ️  Freefall CLI opcional no instalado (AppleScript fallback activo)."
fi
echo "⬇️  Descargando ceo_computer_agent.py y corriendo Smoke Test (Dry-Run)..."
curl -fsSL "{portal}/api/computer/agent.py" -o "$HOME/ceo_computer_agent.py"
python3 "$HOME/ceo_computer_agent.py" --smoke-test --dry-run --server "{portal}"
echo ""
echo "🔐 Permisos recomendados en macOS (Ajustes del Sistema -> Privacidad y Seguridad):"
echo "   1) Grabación de Pantalla -> Terminal / iTerm / Freefall"
echo "   2) Accesibilidad        -> Terminal / iTerm / Freefall"
echo "Para vincular esta Mac con tu Portal: abre {portal}/conectar"
"""


def pair_iphone_shortcut(
    label: str = "iPhone del CEO (Atajos & Siri)",
    shortcut_name: str = "El Jefecito CEO",
    phone_hint: str = "",
    db_path: str | None = None,
) -> dict[str, Any]:
    """Create/register an Apple iPhone Shortcuts bridge with 256-bit token (no Python needed on iOS)."""
    now = time.time()
    clean_lbl = (label or "iPhone del CEO").strip()[:80]
    clean_sc = (shortcut_name or "El Jefecito CEO").strip()[:80]
    clean_ph = (phone_hint or "").strip()[:32]
    mid = "IOS-" + uuid.uuid4().hex[:8].upper()
    raw_token = "ljm_" + secrets.token_urlsafe(32)
    tok_hash = _hash_token(raw_token)
    caps = {
        "platform_family": "iphone",
        "transport": "ios_shortcuts_webhook",
        "shortcut_name": clean_sc,
        "phone_hint": clean_ph,
        "actions": ["system_status", "open_url", "clipboard_copy", "ios_shortcut", "voice_command"],
    }
    conn = _con(db_path)
    conn.execute(
        """INSERT INTO paired_machines
           (machine_id, label, os_platform, hostname, token_hash, approval_mode, capabilities_json, metrics_json, last_heartbeat, created_at)
           VALUES (?,?,?,?,?,?,?,?,?,?)""",
        (mid, clean_lbl, "Apple iPhone (iOS Shortcuts)", clean_sc, tok_hash, "safe_auto_risky_confirm", json.dumps(caps, ensure_ascii=False), json.dumps({"phone_hint": clean_ph}), now, now),
    )
    conn.commit()
    row = conn.execute("SELECT * FROM paired_machines WHERE machine_id=?", (mid,)).fetchone()
    conn.close()
    portal = os.environ.get("PUBLIC_PORTAL_URL", "https://la-jefatura-portal.vercel.app").rstrip("/")
    webhook_url = f"{portal}/api/computer/iphone_webhook"
    poll_url = f"{portal}/api/computer/iphone_poll?machine_id={mid}&token={raw_token}"
    sample_payload = {
        "machine_id": mid,
        "machine_token": raw_token,
        "spoken_text": "Resumen del día y revisa mis pendientes en La Jefatura",
        "source": "apple_iphone_shortcut",
    }
    return {
        "ok": True,
        "machine": _format_machine(row, now=now),
        "machine_id": mid,
        "machine_token": raw_token,
        "shortcut_name": clean_sc,
        "webhook_url": webhook_url,
        "poll_url": poll_url,
        "sample_payload": sample_payload,
        "shortcuts_deep_link": f"shortcuts://run-shortcut?name={urllib.parse.quote(clean_sc)}",
        "setup_steps_es": [
            "1. Abre la app Atajos (Shortcuts) en tu Apple iPhone → '+' Nuevo Atajo → nómbralo 'El Jefecito CEO'.",
            "2. Agrega 'Dictar texto' (o 'Preguntar entrada') → conecta 'Obtener contenido de URL' (POST JSON) apuntando a la Webhook URL con machine_id y machine_token.",
            "3. Agrega 'Leer texto en voz alta' con el campo `reply` de la respuesta JSON. ¡Listo: di 'Oye Siri, El Jefecito CEO' o usa el botón Acción!",
        ],
    }


def handle_iphone_shortcut_webhook(
    machine_id: str,
    machine_token: str,
    spoken_text: str,
    lang: str = "es",
    db_path: str | None = None,
) -> dict[str, Any]:
    """Authenticate an Apple iPhone Shortcut call and execute via El Jefesito Unified Brain."""
    conn = _con(db_path)
    row = _verify_machine_auth(conn, machine_id, machine_token)
    if not row:
        conn.close()
        return {"ok": False, "error": "unauthorized_iphone_device"}
    now = time.time()
    conn.execute("UPDATE paired_machines SET last_heartbeat=? WHERE machine_id=?", (now, machine_id))
    conn.commit()
    conn.close()

    cmd_txt = (spoken_text or "").strip()
    if not cmd_txt:
        return {"ok": False, "error": "spoken_text_required"}

    try:
        import spark_followup_engine
        live = spark_followup_engine.handle_live_turn(cmd_txt, channel="iphone_shortcut", lang=lang or "es")
        reply = str(live.get("reply") or "Listo, ejecutado desde tu iPhone.")
        act = str(live.get("action") or "iphone_shortcut")
    except Exception as exc:
        reply = f"Orden recibida desde iPhone («{cmd_txt[:80]}»), procesada localmente ({exc})."
        act = "iphone_shortcut_fallback"

    return {
        "ok": True,
        "machine_id": machine_id,
        "action": act,
        "reply": reply,
        "spoken_text": re.sub(r"[*_`#•]+", " ", reply).strip(),
        "server_ts": now,
    }


def claim_pairing_code(
    pair_code: str,
    hostname: str = "",
    os_platform: str = "",
    capabilities: list[str] | dict[str, Any] | None = None,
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

    pf = _infer_platform_family(os_platform, "", capabilities)
    prefix = "IOS" if pf == "iphone" else ("WIN" if pf == "windows" else ("MAC" if pf == "macos" else "PC"))
    mid = f"{prefix}-" + uuid.uuid4().hex[:8].upper()
    raw_token = "ljm_" + secrets.token_urlsafe(32)
    tok_hash = _hash_token(raw_token)
    caps = capabilities if capabilities is not None else sorted(list(SAFE_AUTO_ACTIONS | APPROVAL_REQUIRED_ACTIONS))
    conn.execute(
        """INSERT INTO paired_machines
           (machine_id, label, os_platform, hostname, token_hash, approval_mode, capabilities_json, metrics_json, last_heartbeat, created_at)
           VALUES (?,?,?,?,?,?,?,?,?,?)""",
        (mid, row["label"], (os_platform or "")[:80], (hostname or "")[:120], tok_hash, "safe_auto_risky_confirm", json.dumps(caps, ensure_ascii=False), "{}", now, now),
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
    prev = conn.execute(
        "SELECT action_type, title, params_json FROM machine_commands WHERE cmd_id=? AND machine_id=?",
        (cid, machine_id),
    ).fetchone()
    cur = conn.execute(
        """UPDATE machine_commands
           SET status=?, output_text=?, screenshot_b64=?, updated_at=?
           WHERE cmd_id=? AND machine_id=?""",
        (st, (output_text or "")[:8000], (screenshot_b64 or "")[:900000], now, cid, machine_id),
    )
    conn.commit()
    updated = cur.rowcount > 0
    conn.close()
    # Sync completion/failure back to browser_tasks queue when action_type == browser_task_run
    if updated and prev and str(prev["action_type"] or "") == "browser_task_run":
        try:
            p_obj = json.loads(prev["params_json"] or "{}")
            bt_id = str(p_obj.get("browser_task_id") or "").strip()
            if bt_id:
                import unified_life_os
                unified_life_os.update_browser_task(
                    task_id=bt_id,
                    action="complete" if ok else "failed",
                    result_summary=(output_text or st)[:500],
                    db_path=db_path,
                )
        except Exception:
            pass
    if updated and (not db_path or os.path.abspath(db_path) == os.path.abspath(DEFAULT_DB)):
        try:
            import audit_ledger
            act_lbl = (prev["action_type"] if prev else "device_cmd") or "device_cmd"
            cmd_title = (prev["title"] if prev else cid) or cid
            shot_note = " + captura" if screenshot_b64 else ""
            audit_ledger.log_event(
                category="computer",
                action=f"computer_{st}",
                title=f"💻 {cmd_title[:70]}{shot_note}",
                detail=f"[{machine_id} · {act_lbl}] {(output_text or '')[:320]}",
                entity_type="machine_command",
                entity_id=cid,
                actor=machine_id,
                channel="device_agent",
                status=st,
            )
        except Exception:
            pass
    return {"ok": updated, "cmd_id": cid, "status": st}


# ── 2. Queueing, Approving & Querying Commands ───────────────────────────────

def _pick_target_machine(conn: sqlite3.Connection, machine_id: str = "", preferred_platform: str = "") -> tuple[str, dict[str, Any] | None]:
    now = time.time()
    if machine_id:
        row = conn.execute("SELECT * FROM paired_machines WHERE machine_id=?", (machine_id.strip(),)).fetchone()
        if row:
            return row["machine_id"], _format_machine(row, now=now)
    rows = conn.execute("SELECT * FROM paired_machines ORDER BY last_heartbeat DESC, created_at DESC").fetchall()
    if preferred_platform and rows:
        for r in rows:
            m = _format_machine(r, now=now)
            if m.get("platform_family") == preferred_platform:
                return m["machine_id"], m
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
    preferred_platform: str = "",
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
    target_mid, target_machine = _pick_target_machine(conn, machine_id=machine_id, preferred_platform=preferred_platform)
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
    r"\b(mi\s+(?:pc|computadora|computador|laptop|mac|macbook|imac|iphone|ipad|celular|tel[eé]fono|dispositivo|port[aá]til|m[aá]quina|escritorio|ordenador)|"
    r"my\s+(?:pc|computer|laptop|mac|macbook|imac|iphone|ipad|phone|device|machine|desktop|workstation|windows)|"
    r"en\s+(?:la|mi)\s+(?:pc|computadora|laptop|m[aá]quina|windows|mac|iphone)|on\s+(?:the|my)\s+(?:pc|computer|laptop|machine|windows|mac|iphone)|"
    r"freefall)\b",
    re.I,
)

_DIRECT_DESKTOP_CMD_RE = re.compile(
    r"\b(captura\s+de\s+(?:mi\s+)?pantalla|screenshot\s+(?:of\s+)?my\s+(?:screen|pc|computer|laptop|mac)|"
    r"take\s+a\s+screenshot\s+of\s+my|bloquea(?:r)?\s+mi\s+(?:pc|computadora|pantalla|laptop|mac)|"
    r"lock\s+my\s+(?:pc|computer|screen|laptop|mac)|"
    r"smoke\s+test\s+de\s+(?:pc|dispositivos|computadora|mac|windows|iphone)|"
    r"freno\s+de\s+emergencia\s+(?:pc|dispositivos)|emergency\s+stop\s+(?:devices|computer)|"
    r"freefall\s+(?:run|doctor|dry[-\s]?run|automate|automatiza))\b",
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
            r"copia|portapapeles|clipboard|ejecuta|corre|run|execute|terminal|powershell|comando|command|guarda|save|"
            r"automatiza|automate|freefall|click|clic|teclado|mouse|ui|interfaz|ventana|smoke\s+test|simula|dry[-\s]?run)\b",
            s,
            re.I,
        )
    )


def emergency_stop_all(db_path: str | None = None) -> dict[str, Any]:
    """Panic stop (like Freefall Esc x2): immediately cancel all pending/queued/running device commands."""
    now = time.time()
    conn = _con(db_path)
    cur = conn.execute(
        "UPDATE machine_commands SET status='cancelled', output_text='Detenido por Freno de Emergencia del CEO', updated_at=? "
        "WHERE status IN ('pending_approval', 'queued', 'running')",
        (now,),
    )
    conn.commit()
    cancelled = cur.rowcount or 0
    conn.close()
    return {"ok": True, "cancelled_count": cancelled, "stopped_at": now}


def run_smoke_test(include_live_probe: bool = True, db_path: str | None = None) -> dict[str, Any]:
    """Run the recommended cross-device Smoke Test (Windows + macOS/Freefall + Apple iPhone + Mode C).

    Uses an isolated temporary database for synthetic pairing & dry-run verification so
    live CEO device queues stay 100% clean while verifying real bridge & gate logic.
    """
    t0 = time.time()
    checks: list[dict[str, Any]] = []

    def _rec(name: str, platform_lbl: str, ok_val: bool, detail: str):
        checks.append({"check": name, "platform": platform_lbl, "ok": bool(ok_val), "detail": detail})

    with tempfile.TemporaryDirectory(prefix="lj_smoke_") as td:
        tmp_db = os.path.join(td, "smoke.db")

        # 1. Windows 11 pairing + Safe Auto action (open_app)
        try:
            inv_w = create_pairing_invite("Windows CEO Workstation", db_path=tmp_db)
            cl_w = claim_pairing_code(inv_w["pair_code"], hostname="CEO-WIN11", os_platform="Windows 11", db_path=tmp_db)
            cmd_w = execute_natural_command("Abre Excel en mi Windows", requested_via="smoke_test", lang="es", db_path=tmp_db)
            hb_w = agent_heartbeat_and_poll(cl_w["machine_id"], cl_w["machine_token"], metrics={"cpu_cores": 8, "disk_free_gb": 180.0}, db_path=tmp_db)
            rep_w = agent_report_result(cl_w["machine_id"], cl_w["machine_token"], cmd_w["command"]["cmd_id"], ok=True, output_text="Dry-Run OK: Excel allowlisted", db_path=tmp_db)
            ok1 = bool(inv_w["ok"] and cl_w["ok"] and hb_w["commands"] and rep_w["ok"])
            _rec("windows_pairing_safe_auto", "Windows", ok1, f"{cl_w.get('machine_id')} · open_app(excel) -> {rep_w.get('status')}")
        except Exception as exc:
            _rec("windows_pairing_safe_auto", "Windows", False, str(exc))

        # 2. macOS Apple Silicon + Freefall Mode C Dry-Run UI Automation
        try:
            inv_m = create_pairing_invite("MacBook Pro CEO (Freefall)", db_path=tmp_db)
            cl_m = claim_pairing_code(
                inv_m["pair_code"],
                hostname="MacBook-Pro-CEO",
                os_platform="Darwin 24.3.0 arm64",
                capabilities={"platform_family": "macos", "freefall_cli": True},
                db_path=tmp_db,
            )
            ui_m = execute_natural_command(
                "Simula (dry-run) en mi Mac con Freefall abrir Calendario",
                requested_via="smoke_test",
                lang="es",
                db_path=tmp_db,
            )
            cid_m = (ui_m.get("command") or {}).get("cmd_id", "")
            blocked_before = len((agent_heartbeat_and_poll(cl_m["machine_id"], cl_m["machine_token"], db_path=tmp_db)).get("commands") or []) == 0
            decide_command(cid_m, decision="approve", db_path=tmp_db)
            claimed_after = agent_heartbeat_and_poll(cl_m["machine_id"], cl_m["machine_token"], db_path=tmp_db).get("commands") or []
            ok2 = bool(
                cl_m["machine_id"].startswith("MAC-")
                and (ui_m.get("command") or {}).get("action_type") == "desktop_ui_task"
                and (ui_m.get("command") or {}).get("status") == "pending_approval"
                and blocked_before
                and len(claimed_after) == 1
                and claimed_after[0]["params"].get("dry_run") is True
            )
            _rec("macos_freefall_dry_run_mode_c", "macOS + Freefall", ok2, f"{cl_m.get('machine_id')} · desktop_ui_task(dry_run=True) Mode C bloqueado hasta 1-clic")
        except Exception as exc:
            _rec("macos_freefall_dry_run_mode_c", "macOS + Freefall", False, str(exc))

        # 3. Apple iPhone iOS Shortcuts pairing + poll + unauthorized token rejection
        try:
            ios = pair_iphone_shortcut("iPhone 16 Pro CEO", shortcut_name="El Jefecito CEO", db_path=tmp_db)
            ios_mid = ios["machine_id"]
            ios_tok = ios["machine_token"]
            q_ios = queue_command("open_url", {"url": "https://la-jefatura-portal.vercel.app"}, title="Abrir Dashboard en iPhone", machine_id=ios_mid, db_path=tmp_db)
            bad_auth = agent_heartbeat_and_poll(ios_mid, "ljm_invalid_token", db_path=tmp_db)
            good_poll = agent_heartbeat_and_poll(ios_mid, ios_tok, db_path=tmp_db)
            ok3 = bool(ios["ok"] and ios_mid.startswith("IOS-") and q_ios["ok"] and not bad_auth["ok"] and len(good_poll.get("commands") or []) == 1)
            _rec("apple_iphone_shortcuts_bridge", "Apple iPhone", ok3, f"{ios_mid} · auth SHA-256 + iOS Shortcuts poll 1/1 OK")
        except Exception as exc:
            _rec("apple_iphone_shortcuts_bridge", "Apple iPhone", False, str(exc))

        # 4. Emergency Stop panic gate & Zero-False-Positive NLU check
        try:
            sh_res = execute_natural_command("Ejecuta en mi PC: uptime", requested_via="smoke_test", lang="es", db_path=tmp_db)
            st_res = emergency_stop_all(db_path=tmp_db)
            zfp_ok = (
                is_computer_command("¿Cómo están las 55 cámaras de UNITEC?") is False
                and is_computer_command("Toma captura de pantalla de mi Mac") is True
                and is_computer_command("Abre Excel en mi Windows") is True
                and is_computer_command("Usa Freefall en mi Mac para revisar calendario") is True
            )
            ok4 = bool((sh_res.get("command") or {}).get("status") == "pending_approval" and st_res["cancelled_count"] >= 1 and zfp_ok)
            _rec("emergency_stop_and_nlu_guard", "Multi-Device Seguridad", ok4, f"Mode C + Freno de Emergencia canceló {st_res.get('cancelled_count', 0)} cmd · Cero falsos positivos")
        except Exception as exc:
            _rec("emergency_stop_and_nlu_guard", "Multi-Device Seguridad", False, str(exc))

        # 5. Freefall Target-App Scoping, Background Mode & Mac Setup Helper
        try:
            ff_sc = execute_natural_command(
                "Simula (dry-run) en segundo plano en mi Mac con Freefall abrir Calendario excluyendo 1password",
                requested_via="smoke_test",
                lang="es",
                db_path=tmp_db,
            )
            fp_params = (ff_sc.get("command") or {}).get("params") or {}
            setup_sh = get_mac_freefall_setup_script()
            ok5 = bool(
                fp_params.get("dry_run") is True
                and fp_params.get("background") is True
                and fp_params.get("target_app") == "Calendar"
                and "com.1password.1password" in (fp_params.get("exclude_apps") or [])
                and "walidboulanouar.github.io/freefall/install.sh" in setup_sh
                and "ceo_computer_agent.py" in setup_sh
            )
            _rec(
                "freefall_scoping_and_mac_setup",
                "macOS + Freefall",
                ok5,
                f"target_app={fp_params.get('target_app')} · background={fp_params.get('background')} · exclude_apps={len(fp_params.get('exclude_apps') or [])} · setup_sh OK",
            )
        except Exception as exc:
            _rec("freefall_scoping_and_mac_setup", "macOS + Freefall", False, str(exc))

    live_fleet = get_overview(limit_commands=10, include_screenshots=False, db_path=db_path) if include_live_probe else {"machines": [], "counts": {}}
    machines = live_fleet.get("machines") or []
    passed = sum(1 for c in checks if c["ok"])
    dur_ms = round((time.time() - t0) * 1000.0, 1)
    portal = os.environ.get("PUBLIC_PORTAL_URL", "https://la-jefatura-portal.vercel.app").rstrip("/")
    return {
        "ok": passed == len(checks),
        "passed": passed,
        "total": len(checks),
        "duration_ms": dur_ms,
        "mode": "dry_run_recommended_smoke_test",
        "checks": checks,
        "matrix": {
            "windows": any(c["platform"] == "Windows" and c["ok"] for c in checks),
            "macos_freefall": any(c["platform"] == "macOS + Freefall" and c["ok"] for c in checks),
            "apple_iphone": any(c["platform"] == "Apple iPhone" and c["ok"] for c in checks),
            "security_mode_c": any(c["platform"] == "Multi-Device Seguridad" and c["ok"] for c in checks),
        },
        "live_fleet": {
            "machines_total": len(machines),
            "machines_online": sum(1 for m in machines if m.get("online")),
            "windows_count": sum(1 for m in machines if m.get("platform_family") == "windows"),
            "macos_count": sum(1 for m in machines if m.get("platform_family") == "macos"),
            "iphone_count": sum(1 for m in machines if m.get("platform_family") == "iphone"),
            "freefall_macs": sum(1 for m in machines if m.get("freefall_ready")),
        },
        "recommended_cli_commands": {
            "mac_smoke_test": f"curl -fsSL {portal}/api/computer/agent.py -o ceo_computer_agent.py && python3 ceo_computer_agent.py --smoke-test --dry-run --server {portal}",
            "mac_freefall_setup": f"curl -fsSL {portal}/api/computer/mac_freefall_setup.sh | bash",
            "win_smoke_test": f"curl -fsSL {portal}/api/computer/agent.py -o ceo_computer_agent.py ; python ceo_computer_agent.py --smoke-test --dry-run --server {portal}",
            "freefall_dry_run": 'freefall run --provider fake:demo --decider local --text "Verifica permisos Mac para El Jefesito (dry-run)"',
        },
    }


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

    # 0. Emergency Stop ("freno de emergencia dispositivos", "emergency stop devices")
    if re.search(r"\b(freno\s+de\s+emergencia|emergency\s+stop|det[eé]n\s+todos\s+los\s+comandos)\b", low):
        st = emergency_stop_all(db_path=db_path)
        rep = (
            f"🛑 Freno de Emergencia ejecutado: {st['cancelled_count']} órdenes canceladas en Windows, Mac e iPhone."
            if not is_en
            else f"🛑 Emergency Stop executed: {st['cancelled_count']} commands cancelled across devices."
        )
        return {"ok": True, "action": "computer_emergency_stop", "reply": rep, "result": st, "cards": [], "ui": {"open_workspace_view": "co:computer", "refresh_computer": True}}

    # 0b. Cross-device Smoke Test ("corre smoke test dispositivos")
    if re.search(r"\b(smoke\s*test)\b", low) and re.search(r"\b(pc|mac|windows|iphone|dispositivos|computadora|computer|freefall|devices)\b", low):
        sm = run_smoke_test(include_live_probe=True, db_path=db_path)
        rep = (
            f"🧪 Smoke Test Multi-Dispositivo completado: {sm['passed']}/{sm['total']} pruebas OK en {sm['duration_ms']}ms (Windows + Mac/Freefall + iPhone Shortcuts + Seguridad Mode C)."
            if not is_en
            else f"🧪 Cross-Device Smoke Test finished: {sm['passed']}/{sm['total']} checks passed in {sm['duration_ms']}ms (Windows + Mac/Freefall + iPhone Shortcuts + Mode C Gate)."
        )
        return {"ok": sm["ok"], "action": "computer_smoke_test", "reply": rep, "smoke_test": sm, "cards": [], "ui": {"open_workspace_view": "co:computer", "refresh_computer": True}}

    preferred_platform = ""
    if re.search(r"\b(iphone|ipad|ios)\b", low):
        preferred_platform = "iphone"
    elif re.search(r"\b(mac|macbook|imac|darwin|freefall)\b", low):
        preferred_platform = "macos"
    elif re.search(r"\b(windows|win11|win10)\b", low):
        preferred_platform = "windows"

    action_type = "system_status"
    params: dict[str, Any] = {}
    title = ""

    # 1. Desktop UI Automation / Freefall (macOS Freefall or Windows PowerShell UIA; always Mode C gated!)
    if re.search(r"\b(freefall|automatiza\s+en\s+pantalla|ui\s+task|desktop\s+ui|simula\s*\(?\s*dry[-\s]?run|dry[-\s]?run|control\s+visual|interfaz\s+gr[aá]fica|usa\s+freefall)\b", low):
        is_dry = bool(re.search(r"\b(dry[-\s]?run|simula|simulaci[oó]n|prueba|smoke)\b", low))
        is_bg = bool(re.search(r"\b(segundo\s+plano|background|sin\s+robar\s+foco|without\s+stealing\s+focus)\b", low))
        target_map = {
            "calendario": "Calendar",
            "calendar": "Calendar",
            "excel": "Microsoft Excel",
            "chrome": "Google Chrome",
            "safari": "Safari",
            "whatsapp": "WhatsApp",
            "notas": "Notes",
            "notes": "Notes",
            "mail": "Mail",
            "correo": "Mail",
            "finder": "Finder",
            "hik-connect": "Hik-Connect",
            "terminal": "Terminal",
        }
        target_app = ""
        for kw, canonical in target_map.items():
            if re.search(r"\b" + re.escape(kw) + r"\b", low):
                target_app = canonical
                break
        exclude_apps = []
        if re.search(r"\b(1password|llavero|keychain|contrase[nñ]as|excluy|privacidad)\b", low):
            exclude_apps.extend(["com.1password.1password", "com.apple.keychainaccess"])
        action_type = "desktop_ui_task"
        params = {
            "goal": raw,
            "dry_run": is_dry,
            "engine": "auto_os_freefall",
            "target_app": target_app,
            "background": is_bg,
            "exclude_apps": exclude_apps,
            "capture_after": True,
            "stt_language": "en" if is_en else "es",
        }
        scope_tag = f" · {target_app}" if target_app else ""
        bg_tag = " [2º Plano]" if is_bg else ""
        title = (
            f"🧪 {'Dry-Run UI Preview' if is_en else 'Simulación UI Dry-Run'}{scope_tag}{bg_tag} (Freefall / OS)"
            if is_dry
            else (f"🤖 {'Desktop UI Automation' if is_en else 'Automatización Pantalla'}{scope_tag}{bg_tag}: {raw[:42]}")
        )

    # 2. Lock screen
    elif re.search(r"\b(bloquea|bloquear|lock)\b", low):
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
        preferred_platform=preferred_platform,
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
