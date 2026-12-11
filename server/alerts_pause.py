"""Centralized Outbound Email & Automated Push Alerts Pause Switch (`server/alerts_pause.py`).

Enforces an immediate, reliable kill-switch across all outbound email transports
(Gmail SMTP, Hotmail/Hostinger SMTP, Resend API, Brevo API) and automated background
schedulers (`daily_brief_pusher`, `daily_company_reports`, `spark_followup_engine`),
plus pins an explicit persistent reminder in the CEO Yellow Sticky Note & Reminders DB.
"""
from __future__ import annotations

import json
import os
import sqlite3
import time
from typing import Any

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
PAUSE_FILE = os.path.join(ROOT, "data", "outbound_alerts_pause.json")

DEFAULT_PAUSE_REASON = (
    "Paused all outbound email alerts & automated pushes on 2026-12-11 by Jasmel Acosta "
    "while realigning website, videos, manual, legend, voice, and reports (waiting on Juan to communicate)."
)

REMINDER_TEXT_ES = (
    "⏸️ RECORDATORIO (11 Dic 2026): Alertas por correo y envíos automáticos PAUSADOS por Jasmel "
    "mientras mejoramos web, videos, manual, leyenda, voz y reportes (esperando comunicación de Juan). "
    "Reactivar en /api/alerts/pause cuando decida continuar."
)


def _parse_bool_env(name: str) -> bool | None:
    raw = os.environ.get(name)
    if raw is None or str(raw).strip() == "":
        return None
    return str(raw).strip().lower() in ("1", "true", "yes", "on", "paused")


def get_pause_status() -> dict[str, Any]:
    state: dict[str, Any] = {
        "email_alerts_paused": True,
        "auto_pushes_paused": True,
        "paused_at": "2026-12-11",
        "paused_by": "Jasmel Acosta",
        "reason": DEFAULT_PAUSE_REASON,
        "reminder_es": REMINDER_TEXT_ES,
    }
    if os.path.isfile(PAUSE_FILE):
        try:
            with open(PAUSE_FILE, encoding="utf-8") as f:
                saved = json.load(f)
            if isinstance(saved, dict):
                for k in ("email_alerts_paused", "auto_pushes_paused", "paused_at", "paused_by", "reason"):
                    if k in saved and saved[k] is not None:
                        state[k] = saved[k]
        except Exception:
            pass
    env_email = _parse_bool_env("OUTBOUND_EMAIL_ALERTS_PAUSED")
    if env_email is not None:
        state["email_alerts_paused"] = env_email
    env_auto = _parse_bool_env("OUTBOUND_AUTO_ALERTS_PAUSED")
    if env_auto is not None:
        state["auto_pushes_paused"] = env_auto
    return state


def is_email_paused() -> bool:
    return bool(get_pause_status().get("email_alerts_paused", True))


def is_auto_push_paused() -> bool:
    return bool(get_pause_status().get("auto_pushes_paused", True))


def set_pause_status(
    email_alerts_paused: bool,
    auto_pushes_paused: bool | None = None,
    reason: str = "",
    paused_by: str = "Jasmel Acosta",
) -> dict[str, Any]:
    cur = get_pause_status()
    new_state = {
        "email_alerts_paused": bool(email_alerts_paused),
        "auto_pushes_paused": bool(email_alerts_paused if auto_pushes_paused is None else auto_pushes_paused),
        "paused_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "paused_by": paused_by or cur.get("paused_by", "Jasmel Acosta"),
        "reason": (reason or "").strip() or cur.get("reason", DEFAULT_PAUSE_REASON),
        "reminder_es": REMINDER_TEXT_ES,
    }
    os.makedirs(os.path.dirname(PAUSE_FILE), exist_ok=True)
    with open(PAUSE_FILE, "w", encoding="utf-8") as f:
        json.dump(new_state, f, indent=2, ensure_ascii=False)
    return get_pause_status()


def ensure_pause_reminder_pinned(db_path: str | None = None) -> dict[str, Any]:
    """Idempotently pin the pause reminder into the CEO Yellow Sticky Note & reminders table."""
    if not is_email_paused():
        return {"ok": True, "pinned": False, "reason": "not_paused"}
    target_db = db_path or os.environ.get("MC_DB_PATH") or os.path.join(ROOT, "data", "mc.db")
    pinned_item = False
    try:
        import yellow_note_checklist
        bundle = yellow_note_checklist.get_task_note_bundle("PINNED-MASTER", db_path=target_db)
        existing_texts = [str(it.get("text") or "") for it in (bundle.get("items") or [])]
        if not any("Alertas por correo y envíos automáticos PAUSADOS" in t for t in existing_texts):
            yellow_note_checklist.add_checklist_item(
                task_id="PINNED-MASTER",
                text=REMINDER_TEXT_ES,
                channel_tag="urgent",
                contact="Jasmel / Juan",
                pin_on_screen=True,
                db_path=target_db,
            )
            pinned_item = True
    except Exception:
        pass

    try:
        os.makedirs(os.path.dirname(target_db), exist_ok=True)
        conn = sqlite3.connect(target_db, timeout=20.0)
        conn.execute(
            """CREATE TABLE IF NOT EXISTS reminders (
                id TEXT PRIMARY KEY,
                title TEXT NOT NULL,
                trigger_time TEXT,
                category TEXT DEFAULT 'general',
                company TEXT DEFAULT 'all',
                status TEXT DEFAULT 'active',
                recurrence TEXT DEFAULT 'once',
                created_at REAL
            )"""
        )
        conn.execute(
            """INSERT OR IGNORE INTO reminders (id, title, trigger_time, category, company, status, recurrence, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                "R-PAUSE-EMAIL-20261211",
                REMINDER_TEXT_ES,
                "2026-12-11 09:35",
                "system_pause",
                "all",
                "active",
                "pinned",
                time.time(),
            ),
        )
        conn.commit()
        conn.close()
    except Exception:
        pass
    return {"ok": True, "pinned": True, "newly_added": pinned_item}
