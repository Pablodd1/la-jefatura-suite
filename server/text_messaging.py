"""Official Telegram & Text Messaging Hub (`server/text_messaging.py`).

WhatsApp has been completely removed per CEO directive.
All text and instant messaging operations run exclusively through:
  1. Official Telegram Bot API (`@Pegantebot` Chat 8897658040 & `@ceojefesitobot` Chat 7838956683)
     and SMS/Text channels (`telegram` / `sms`).
  2. Selective Contact & Group Watchlist (`telegram_watchlist` / `whatsapp_watchlist` table):
     — Tracks Telegram groups, channels, and direct executive contacts across
       UNITEC USA, Building Innovation, Espacios Importados, BuildingApp, and Saleinn.
  3. Unified Auto-Draft + Voice Delegation + Auto-Task Pipeline:
     — Incoming texts/Telegram messages automatically receive a pre-drafted reply in CEO
       Juan David García Montoya's voice (`Mode C` — Edit, Review, or 1-Click Approve & Send).
     — Outgoing voice/text delegations ("Go to Telegram and send a message to all asking what
       happened with the new products") are drafted and queued for CEO approval or sent live.
"""
from __future__ import annotations

import json
import os
import re
import sqlite3
import time
import urllib.request
from typing import Any

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
DB = os.environ.get("MC_DB_PATH") or os.path.join(ROOT, "data", "mc.db")
os.makedirs(os.path.dirname(DB), exist_ok=True)

SCHEMA = """
CREATE TABLE IF NOT EXISTS text_messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    company TEXT DEFAULT 'espacios_importados',
    channel TEXT DEFAULT 'telegram', -- 'telegram', 'sms'
    direction TEXT DEFAULT 'in',     -- 'in', 'out'
    contact_name TEXT,
    contact_phone TEXT,
    chat_type TEXT DEFAULT 'group',  -- 'contact' or 'group'
    message_text TEXT NOT NULL,
    ai_draft_reply TEXT,
    linked_task_id TEXT DEFAULT '',
    linked_task_title TEXT DEFAULT '',
    status TEXT DEFAULT 'unread',    -- 'unread', 'read', 'drafted', 'replied', 'sent'
    ts REAL
);

CREATE TABLE IF NOT EXISTS whatsapp_watchlist (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    label TEXT NOT NULL,
    identifier TEXT NOT NULL UNIQUE,
    chat_type TEXT DEFAULT 'group',
    company TEXT DEFAULT 'espacios_importados',
    monitored INTEGER DEFAULT 1,
    auto_draft INTEGER DEFAULT 1,
    auto_task INTEGER DEFAULT 1,
    notes TEXT DEFAULT '',
    created_at REAL
);
"""

DEFAULT_WATCHLIST = [
    {
        "label": "Telegram · Grupo General Nuevos Productos & Importaciones (@Pegantebot)",
        "identifier": "8897658040",
        "chat_type": "group",
        "company": "espacios_importados",
        "monitored": 1,
        "auto_draft": 1,
        "auto_task": 1,
        "notes": "Canal principal Telegram de dirección, bodega Muelle 1 y seguimiento de nuevos productos",
    },
    {
        "label": "Telegram · UNITEC USA · Miami Design District & Ventas WPC",
        "identifier": "tg-unitec-miami",
        "chat_type": "group",
        "company": "unitec_usa",
        "monitored": 1,
        "auto_draft": 1,
        "auto_task": 1,
        "notes": "Equipo comercial Miami, inventario WPC Exterior y despachos Florida",
    },
    {
        "label": "Telegram · Building Innovation · Proyectos & Arquitectos",
        "identifier": "tg-building-innovation",
        "chat_type": "group",
        "company": "building_innovation",
        "monitored": 1,
        "auto_draft": 1,
        "auto_task": 1,
        "notes": "Especificación arquitectónica, cotizaciones B2B y muestras",
    },
    {
        "label": "Carlos Méndez (Logística Aduanas & Contenedores Muelle 1)",
        "identifier": "+573104458920",
        "chat_type": "contact",
        "company": "espacios_importados",
        "monitored": 1,
        "auto_draft": 1,
        "auto_task": 1,
        "notes": "Liberación DIAN, contenedores WPC/PVC y descargue en bodega",
    },
    {
        "label": "Roberto Silva (Director Comercial Miami — UNITEC USA)",
        "identifier": "+13058904412",
        "chat_type": "contact",
        "company": "unitec_usa",
        "monitored": 1,
        "auto_draft": 1,
        "auto_task": 1,
        "notes": "Cierres mayoristas WPC Miami, proformas y entregas Brickell",
    },
    {
        "label": "Telegram · Directivo CEO Alertas (@ceojefesitobot)",
        "identifier": "7838956683",
        "chat_type": "contact",
        "company": "buildingapp",
        "monitored": 1,
        "auto_draft": 1,
        "auto_task": 1,
        "notes": "Canal directo ejecutivo CEO Juan David García Montoya",
    },
]

DEFAULT_TEXTS = [
    {
        "company": "espacios_importados",
        "channel": "telegram",
        "direction": "in",
        "contact_name": "Telegram · Grupo Nuevos Productos & Bodega (Diana Sofía)",
        "contact_phone": "8897658040",
        "chat_type": "group",
        "message_text": "Jefe Juan David, ya ingresaron las 18 referencias de los nuevos productos WPC y Lambrines Acústicos al sistema, pero faltan las fotos de showroom y validar precios de lista mayorista.",
        "ai_draft_reply": "Equipo, por favor infórmenme qué pasó exactamente con las fotos y la lista de precios de los nuevos productos. Necesito el catálogo mayorista validado hoy antes de las 4:00 PM sin falta. — Juan David",
        "linked_task_id": "T-TG-01",
        "linked_task_title": "Validar catálogo y precios mayoristas de las 18 referencias de nuevos productos WPC",
        "status": "drafted",
    },
    {
        "company": "unitec_usa",
        "channel": "telegram",
        "direction": "in",
        "contact_name": "Roberto Silva · Telegram UNITEC USA Miami",
        "contact_phone": "+13058904412",
        "chat_type": "contact",
        "message_text": "Juan David, el grupo constructor de Brickell pregunta si podemos despachar las muestras de la nueva línea WPC Exterior mañana mismo y confirmar stock de 1,400 m².",
        "ai_draft_reply": "Hola Roberto, confirmado el bloqueo de los 1,400 m² de WPC Exterior. Despachen las muestras a Brickell primera hora mañana y envíame el guía de tracking por Telegram. — Juan David",
        "linked_task_id": "T-TG-02",
        "linked_task_title": "Despachar muestras WPC Exterior a Brickell y confirmar guía en Telegram",
        "status": "drafted",
    },
    {
        "company": "building_innovation",
        "channel": "telegram",
        "direction": "in",
        "contact_name": "Andrés Gómez · Telegram Building Innovation",
        "contact_phone": "tg-building-innovation",
        "chat_type": "group",
        "message_text": "CEO, cerramos especificación con 3 firmas de arquitectura en Medellín. Piden autorización de descuento del 6% por volumen pago de contado.",
        "ai_draft_reply": "Andrés, autorizado el 6% de descuento únicamente para pago 100% de contado antes del viernes. Emitan las órdenes de pedido hoy mismo. — Juan David",
        "linked_task_id": "T-TG-03",
        "linked_task_title": "Auditar recaudo de contado con 6% descuento en 3 firmas de arquitectura",
        "status": "drafted",
    },
    {
        "company": "espacios_importados",
        "channel": "telegram",
        "direction": "in",
        "contact_name": "Carlos Méndez · Aduanas & Muelle 1",
        "contact_phone": "+573104458920",
        "chat_type": "contact",
        "message_text": "Juan David, contenedor liberado en puerto. Mañana 7:30 AM entra a Muelle 1 con el lote nuevo de paneles.",
        "ai_draft_reply": "Excelente Carlos. Ya ordené cuadrilla completa en Muelle 1 a las 7:00 AM y monitoreo activo por cámaras Vigilant Mode. Avísame apenas rompan precinto. — Juan David",
        "linked_task_id": "T-TG-04",
        "linked_task_title": "Supervisar descargue de contenedor mañana 7:30 AM en Muelle 1",
        "status": "drafted",
    },
]


def _db(db_path: str | None = None):
    target = str(db_path or DB)
    c = sqlite3.connect(target, timeout=30.0)
    c.row_factory = sqlite3.Row
    c.executescript(SCHEMA)
    cols = {r["name"] for r in c.execute("PRAGMA table_info(text_messages)").fetchall()}
    if "chat_type" not in cols:
        c.execute("ALTER TABLE text_messages ADD COLUMN chat_type TEXT DEFAULT 'group'")
    if "linked_task_id" not in cols:
        c.execute("ALTER TABLE text_messages ADD COLUMN linked_task_id TEXT DEFAULT ''")
    if "linked_task_title" not in cols:
        c.execute("ALTER TABLE text_messages ADD COLUMN linked_task_title TEXT DEFAULT ''")
    c.commit()
    return c


def ensure_seeded():
    c = _db()
    seed_demo = os.environ.get("SEED_DEMO_DATA", "").strip().lower() in ("1", "true", "yes")
    if not seed_demo:
        # Purge legacy synthetic seed contacts & demo messages (keep real sent/received traffic)
        demo_ids = ("tg-unitec-miami", "tg-building-innovation", "+573104458920", "+13058904412")
        c.execute(f"DELETE FROM whatsapp_watchlist WHERE identifier IN ({','.join('?' for _ in demo_ids)})", demo_ids)
        demo_names = (
            "Telegram · Grupo Nuevos Productos & Bodega (Diana Sofía)",
            "Roberto Silva · Telegram UNITEC USA Miami",
            "Andrés Gómez · Telegram Building Innovation",
            "Carlos Méndez · Aduanas & Muelle 1",
        )
        c.execute(f"DELETE FROM text_messages WHERE contact_name IN ({','.join('?' for _ in demo_names)})", demo_names)
        c.commit()
    w_cnt = c.execute("SELECT COUNT(*) FROM whatsapp_watchlist").fetchone()[0]
    if w_cnt == 0 and seed_demo:
        now = time.time()
        for w in DEFAULT_WATCHLIST:
            c.execute(
                """INSERT OR IGNORE INTO whatsapp_watchlist
                   (label, identifier, chat_type, company, monitored, auto_draft, auto_task, notes, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    w["label"],
                    w["identifier"],
                    w["chat_type"],
                    w["company"],
                    w["monitored"],
                    w["auto_draft"],
                    w["auto_task"],
                    w["notes"],
                    now,
                ),
            )
        c.commit()

    cnt = c.execute("SELECT COUNT(*) FROM text_messages").fetchone()[0]
    if cnt == 0 and os.environ.get("SEED_DEMO_DATA", "").strip().lower() in ("1", "true", "yes"):
        now = time.time()
        for idx, t in enumerate(DEFAULT_TEXTS):
            ts = now - (idx * 1200)
            c.execute(
                """INSERT INTO text_messages
                   (company, channel, direction, contact_name, contact_phone, chat_type,
                    message_text, ai_draft_reply, linked_task_id, linked_task_title, status, ts)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    t["company"],
                    "telegram",
                    t["direction"],
                    t["contact_name"],
                    t["contact_phone"],
                    t.get("chat_type", "group"),
                    t["message_text"],
                    t["ai_draft_reply"],
                    t.get("linked_task_id", ""),
                    t.get("linked_task_title", ""),
                    t["status"],
                    ts,
                ),
            )
        c.commit()
    c.close()


def _load_env_map() -> dict[str, str]:
    env = dict(os.environ)
    env_p = os.path.join(ROOT, ".env")
    if os.path.isfile(env_p):
        for line in open(env_p, encoding="utf-8", errors="ignore"):
            s = line.strip()
            if s and not s.startswith("#") and "=" in s:
                k, v = s.split("=", 1)
                k = k.strip()
                v = v.strip().strip('"').strip("'")
                if k and v and k not in env:
                    env[k] = v
    return env


def get_meta_status() -> dict[str, Any]:
    """Return Official Telegram Bot API, Telnyx SMS, and Text Hub connection status (no hardcoded secrets)."""
    env = _load_env_map()
    tg_token = (env.get("TELEGRAM_BOT_TOKEN") or env.get("TG_BOT_TOKEN") or "").strip()
    tg_chat = (env.get("TELEGRAM_CHAT_ID") or env.get("TG_CHAT_ID") or "7838956683").strip()
    sms_ready = bool(env.get("TELNYX_API_KEY", "").strip() and env.get("TELNYX_FROM_NUMBER", "").strip())
    return {
        "provider": "telegram_and_telnyx_sms",
        "whatsapp_removed": False,
        "configured": bool(tg_token),
        "sms_configured": sms_ready,
        "sms_from_number": env.get("TELNYX_FROM_NUMBER", "").strip(),
        "primary_bot": "@ceojefesitobot",
        "primary_chat_id": tg_chat,
        "channels_supported": ["telegram", "sms", "whatsapp"],
    }


_SMS_STATUS_RANK = {
    "pending": 1,
    "accepted": 2,
    "sent": 2,
    "replied": 2,
    "delivered": 3,
    "failed": 3,
}


def _ensure_sms_tables(conn) -> None:
    conn.execute(
        "CREATE TABLE IF NOT EXISTS sms_provider_receipts (provider_msg_id TEXT PRIMARY KEY, text_id INTEGER, status TEXT, updated_at REAL, reply_to_id INTEGER DEFAULT NULL, followup_id TEXT DEFAULT '', reminder_id TEXT DEFAULT '', chase_stage INTEGER DEFAULT 0)"
    )
    for ddl in (
        "ALTER TABLE sms_provider_receipts ADD COLUMN reply_to_id INTEGER DEFAULT NULL",
        "ALTER TABLE sms_provider_receipts ADD COLUMN followup_id TEXT DEFAULT ''",
        "ALTER TABLE sms_provider_receipts ADD COLUMN reminder_id TEXT DEFAULT ''",
        "ALTER TABLE sms_provider_receipts ADD COLUMN chase_stage INTEGER DEFAULT 0",
    ):
        try:
            conn.execute(ddl)
        except Exception:
            pass
    conn.execute(
        "CREATE TABLE IF NOT EXISTS sms_pending_webhook_events (provider_msg_id TEXT, event_id TEXT PRIMARY KEY, status TEXT, created_at REAL)"
    )
    conn.execute(
        "CREATE TABLE IF NOT EXISTS sms_webhook_events (event_id TEXT PRIMARY KEY, provider_msg_id TEXT, status TEXT, created_at REAL)"
    )


def _resolve_legacy_stage(conn, followup_id: str, text_id: int) -> int:
    """For legacy receipts with chase_stage==0, resolve exact stage via auto_chase_attempts or word-bounded outbound_id=<int>."""
    if not text_id:
        return 0
    try:
        arow = conn.execute(
            "SELECT MAX(stage) FROM auto_chase_attempts WHERE followup_id=? AND outbound_id=?",
            (followup_id, int(text_id)),
        ).fetchone()
        if arow and arow[0] is not None and int(arow[0]) > 0:
            return int(arow[0])
    except Exception:
        pass
    try:
        lrows = conn.execute("SELECT stage, notes FROM auto_chase_log WHERE followup_id=?", (followup_id,)).fetchall()
        for lr in lrows:
            l_stg = int(lr[0] or 0)
            m_oid = re.search(r"\boutbound_id=(\d+)\b", str(lr[1] or ""))
            if m_oid and int(m_oid.group(1)) == int(text_id):
                return l_stg
    except Exception:
        pass
    return 0


def _is_superseded_stage(conn, followup_id: str, chase_stage: int, text_id: int = 0) -> bool:
    """Return True if a newer stage (> chase_stage) already exists in auto_chase_attempts or auto_chase_log."""
    fid = str(followup_id or "").strip()
    stg = int(chase_stage or 0)
    if not fid:
        return False
    if stg == 0 and text_id:
        stg = _resolve_legacy_stage(conn, fid, int(text_id))
    try:
        row = conn.execute("SELECT MAX(stage) FROM auto_chase_attempts WHERE followup_id=?", (fid,)).fetchone()
        max_stg = int(row[0] or 0) if row and row[0] is not None else 0
        if max_stg > stg:
            return True
    except Exception:
        pass
    try:
        lrow = conn.execute("SELECT MAX(stage) FROM auto_chase_log WHERE followup_id=?", (fid,)).fetchone()
        log_stg = int(lrow[0] or 0) if lrow and lrow[0] is not None else 0
        if log_stg > stg:
            return True
    except Exception:
        pass
    return False


def _sync_chase_terminal_state(conn, followup_id: str, chase_stage: int, text_id: int, term_status: str) -> None:
    """Propagate terminal SMS status (`delivered` or `failed`) strictly to exact matching `(followup_id, stage)` records."""
    fid = str(followup_id or "").strip()
    if not fid:
        return
    st_low = str(term_status or "").strip().lower()
    if st_low not in ("delivered", "failed"):
        return
    attempt_st = "delivered" if st_low == "delivered" else "failed_delivery"
    card_word = "entregado" if st_low == "delivered" else "entrega fallida"
    note_val = f"status={attempt_st};outbound_id={text_id}"
    stg = int(chase_stage or 0)
    matched_legacy_stages: list[int] = []
    try:
        if stg > 0:
            conn.execute(
                "UPDATE auto_chase_log SET notes=? WHERE followup_id=? AND stage=?",
                (note_val, fid, stg),
            )
        else:
            # Legacy upgraded receipt (chase_stage == 0): parse exact `outbound_id=<int>` — NEVER substring LIKE!
            lrows = conn.execute("SELECT stage, notes FROM auto_chase_log WHERE followup_id=?", (fid,)).fetchall()
            for lr in lrows:
                l_stg = int(lr[0] or 0)
                l_notes = str(lr[1] or "")
                m_oid = re.search(r"\boutbound_id=(\d+)\b", l_notes)
                if m_oid and int(m_oid.group(1)) == int(text_id):
                    conn.execute(
                        "UPDATE auto_chase_log SET notes=? WHERE followup_id=? AND stage=?",
                        (note_val, fid, l_stg),
                    )
                    matched_legacy_stages.append(l_stg)
                    if stg == 0:
                        stg = l_stg
    except Exception:
        pass
    target_stages = [stg] if int(chase_stage or 0) > 0 else matched_legacy_stages
    for ts in target_stages:
        if ts <= 0:
            continue
        try:
            conn.execute(
                "UPDATE auto_chase_attempts SET status=?, updated_at=? WHERE followup_id=? AND stage=?",
                (attempt_st, time.time(), fid, ts),
            )
        except Exception:
            pass
    if stg > 0:
        fp = f"autochase:{fid}:s{stg}"
        try:
            row = conn.execute("SELECT title FROM spark_items WHERE fingerprint=?", (fp,)).fetchone()
            if row:
                old_t = str(row[0] or "")
                new_t = re.sub(
                    r"\s*·\s*(?:aceptado\s*\(pendiente entrega\)|entregado|enviado|entrega fallida)$",
                    f" · {card_word}",
                    old_t,
                )
                if new_t == old_t and card_word not in old_t:
                    new_t = f"{old_t} · {card_word}"
                conn.execute("UPDATE spark_items SET title=?, updated_at=? WHERE fingerprint=?", (new_t, time.time(), fp))
        except Exception:
            pass


def link_sms_followup(text_id: int, followup_id: str, reminder_id: str = "", chase_stage: int = 0, db_path: str | None = None) -> dict[str, Any]:
    """Attach exact `followup_id` (plus optional `reminder_id` and `chase_stage`) to a unique outbound SMS receipt.

    Requires exactly 1 matching receipt row (`rowcount == 1`); otherwise returns
    `ok=False` so unmapped/missing provider IDs never silently enable auto-chase.
    """
    fid = str(followup_id or "").strip()
    rid = str(reminder_id or "").strip()
    stg = int(chase_stage or 0)
    if not fid or not text_id:
        return {"ok": False, "error": "missing_ids"}
    c = _db(db_path)
    try:
        _ensure_sms_tables(c)
        c.execute("BEGIN IMMEDIATE")
        cur = c.execute(
            "UPDATE sms_provider_receipts SET followup_id=?, reminder_id=?, chase_stage=? WHERE text_id=?",
            (fid, rid, stg, int(text_id)),
        )
        if cur.rowcount != 1:
            c.rollback()
            return {
                "ok": False,
                "error": "receipt_row_not_found" if cur.rowcount == 0 else f"ambiguous_receipt_rows:{cur.rowcount}",
                "rowcount": cur.rowcount,
                "text_id": int(text_id),
                "followup_id": fid,
            }
        row = c.execute(
            "SELECT status FROM sms_provider_receipts WHERE text_id=? LIMIT 1",
            (int(text_id),),
        ).fetchone()
        rec_st = str(row[0] or "").strip().lower() if row else ""
        reconciled_failed = False
        reconciled_delivered = False
        if rec_st == "failed":
            reconciled_failed = True
            if not _is_superseded_stage(c, fid, stg, int(text_id)):
                try:
                    c.execute("UPDATE followups SET status='failed_delivery' WHERE id=? AND status IN ('pending','open','awaiting_dispatch')", (fid,))
                except Exception:
                    pass
                if rid:
                    try:
                        c.execute("UPDATE reminders SET status='cancelled' WHERE id=? AND status='active'", (rid,))
                    except Exception:
                        pass
            _sync_chase_terminal_state(c, fid, stg, int(text_id), "failed")
        elif rec_st == "delivered":
            reconciled_delivered = True
            _sync_chase_terminal_state(c, fid, stg, int(text_id), "delivered")
        c.commit()
        return {
            "ok": True,
            "text_id": int(text_id),
            "followup_id": fid,
            "reminder_id": rid,
            "chase_stage": stg,
            "rowcount": 1,
            "receipt_status": rec_st,
            "reconciled_failed": reconciled_failed,
            "reconciled_delivered": reconciled_delivered,
        }
    finally:
        c.close()


def _drain_pending_sms_events(conn, provider_msg_id: str, text_id: int, base_status: str) -> str:
    """Apply all queued webhook events for `provider_msg_id` monotonically inside caller's write tx."""
    effective_status = str(base_status or "pending").strip().lower()
    pending_rows = conn.execute(
        "SELECT event_id, status FROM sms_pending_webhook_events WHERE provider_msg_id=?",
        (provider_msg_id,),
    ).fetchall()
    for pr in pending_rows:
        p_eid, p_st = str(pr[0]), str(pr[1]).strip().lower()
        if _SMS_STATUS_RANK.get(p_st, 0) > _SMS_STATUS_RANK.get(effective_status, 0):
            effective_status = p_st
        conn.execute(
            "INSERT OR IGNORE INTO sms_webhook_events (event_id, provider_msg_id, status, created_at) VALUES (?, ?, ?, ?)",
            (p_eid, provider_msg_id, p_st, time.time()),
        )
    if pending_rows:
        conn.execute("DELETE FROM sms_pending_webhook_events WHERE provider_msg_id=?", (provider_msg_id,))
        conn.execute("UPDATE text_messages SET status=? WHERE id=?", (effective_status, int(text_id)))
    return effective_status


def _record_sms_receipt(conn, provider_msg_id: str, text_id: int, status: str, reply_to_id: int | None = None) -> str:
    """Persist provider_msg_id receipt AND reconcile any early-arriving webhook events atomically."""
    mid = str(provider_msg_id or "").strip()
    if not mid:
        return str(status or "pending").strip().lower()
    _ensure_sms_tables(conn)
    if not conn.in_transaction:
        conn.execute("BEGIN IMMEDIATE")
    effective_status = _drain_pending_sms_events(conn, mid, int(text_id), str(status))
    conn.execute(
        "INSERT OR REPLACE INTO sms_provider_receipts (provider_msg_id, text_id, status, updated_at, reply_to_id) VALUES (?, ?, ?, ?, ?)",
        (mid, int(text_id), effective_status, time.time(), int(reply_to_id) if reply_to_id is not None else None),
    )
    return effective_status


def verify_telnyx_webhook_signature(raw_body: bytes, headers: Any) -> tuple[bool, str]:
    """Verify Telnyx Ed25519 signature + timestamp freshness (FAIL-CLOSED by default).

    Set ``ALLOW_UNSIGNED_TELNYX_WEBHOOKS=1`` ONLY in isolated local dev/tests.
    """
    env = _load_env_map()
    pub_b64 = (env.get("TELNYX_PUBLIC_KEY") or os.environ.get("TELNYX_PUBLIC_KEY") or "").strip()
    allow_unsigned = (env.get("ALLOW_UNSIGNED_TELNYX_WEBHOOKS") or os.environ.get("ALLOW_UNSIGNED_TELNYX_WEBHOOKS") or "").strip().lower() in ("1", "true", "yes")
    if not pub_b64:
        if allow_unsigned:
            return True, "unsigned_allowed_dev_only"
        return False, "missing_telnyx_public_key"
    sig_b64 = (headers.get("Telnyx-Signature-Ed25519") or headers.get("telnyx-signature-ed25519") or "").strip()
    ts_str = (headers.get("Telnyx-Timestamp") or headers.get("telnyx-timestamp") or "").strip()
    if not (sig_b64 and ts_str):
        return False, "missing_telnyx_signature_headers"
    try:
        ts_val = int(ts_str)
        if abs(int(time.time()) - ts_val) > 300:
            return False, "stale_telnyx_webhook_timestamp"
        import base64 as _b64
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
        pk = Ed25519PublicKey.from_public_bytes(_b64.b64decode(pub_b64))
        pk.verify(_b64.b64decode(sig_b64), ts_str.encode("utf-8") + b"|" + (raw_body or b""))
        return True, "verified"
    except Exception:
        return False, "invalid_telnyx_signature"


def _dispatch_via_telnyx_sms(to_phone: str, message: str) -> dict[str, Any]:
    """Send a real SMS via Telnyx Messaging API v2 (`POST /v2/messages`)."""
    env = _load_env_map()
    api_key = env.get("TELNYX_API_KEY", "").strip()
    from_num = env.get("TELNYX_FROM_NUMBER", "").strip()
    digits = re.sub(r"[^\d+]", "", str(to_phone or ""))
    if digits and not digits.startswith("+"):
        digits = "+1" + digits if len(digits) == 10 else "+" + digits
    if not (api_key and from_num):
        return {
            "provider": "telnyx_sms_v2",
            "delivered": False,
            "error": "TELNYX_API_KEY or TELNYX_FROM_NUMBER not configured in .env",
        }
    if not digits or len(digits) < 10:
        return {
            "provider": "telnyx_sms_v2",
            "delivered": False,
            "error": f"Invalid destination phone number for SMS: {to_phone!r}",
        }
    try:
        import voice_calls_engine
        tel_st = voice_calls_engine.get_telephony_status()
        if tel_st.get("only_us_plus1", True) and not voice_calls_engine.is_us_plus1_phone(digits):
            return {
                "provider": "telnyx_sms_v2",
                "delivered": False,
                "blocked_non_us": True,
                "error": f"Bloqueo CEO (+1) activo: SMS a {digits} bloqueado por indicativo internacional.",
            }
    except Exception:
        # Fail closed on +1 guard check errors so international SMS cannot leak accidentally
        if not re.match(r"^\+1\d{10}$", digits):
            return {
                "provider": "telnyx_sms_v2",
                "delivered": False,
                "blocked_non_us": True,
                "error": f"Bloqueo de seguridad (+1): no se pudo verificar política internacional para {digits}.",
            }
    payload = json.dumps({"from": from_num, "to": digits, "text": message[:1500]}).encode("utf-8")
    req = urllib.request.Request(
        "https://api.telnyx.com/v2/messages",
        data=payload,
        headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=12) as r:
            resp = json.loads(r.read().decode("utf-8", errors="replace"))
            data = resp.get("data") or {}
            return {
                "provider": "telnyx_sms_v2",
                "accepted": True,
                "delivered": False,
                "delivery_confirmed": False,
                "delivery_status": "accepted",
                "message_id": str(data.get("id") or ""),
                "from": from_num,
                "to": digits,
            }
    except Exception as e:
        return {
            "provider": "telnyx_sms_v2",
            "delivered": False,
            "from": from_num,
            "to": digits,
            "error": str(e)[:300],
        }


def _dispatch_via_telegram_bot(to_target: str, message: str, contact_name: str = "") -> dict[str, Any]:
    """Send message strictly to the exact requested numeric Telegram chat_id (zero silent rerouting or duplicate bot fan-out)."""
    env = _load_env_map()
    primary_tok = (env.get("TELEGRAM_BOT_TOKEN") or env.get("TG_BOT_TOKEN") or "").strip()
    secondary_tok = env.get("TG_SECONDARY_BOT_TOKEN", "").strip()
    secondary_chat = env.get("TG_SECONDARY_CHAT_ID", "").strip()
    raw_target = str(to_target or "").strip()
    raw_target = re.sub(r"^(?:tg|telegram):", "", raw_target, flags=re.I).strip()
    if not (raw_target and raw_target.lstrip("-").isdigit()):
        return {
            "provider": "telegram_bot_api",
            "delivered": False,
            "telegram_message_id": "",
            "target_chat": raw_target,
            "dispatched_chats": [],
            "errors": ["invalid_or_missing_telegram_chat_id"],
        }
    target_chat = raw_target
    chosen_tok = primary_tok
    bot_handle = "primary_bot"
    if secondary_tok and secondary_chat and target_chat == secondary_chat:
        chosen_tok = secondary_tok
        bot_handle = "secondary_bot"
    if not chosen_tok:
        return {
            "provider": "telegram_bot_api",
            "delivered": False,
            "telegram_message_id": "",
            "target_chat": target_chat,
            "dispatched_chats": [],
            "errors": ["TG_BOT_TOKEN / TELEGRAM_BOT_TOKEN not set in .env"],
        }

    full_text = str(message or "").strip()

    delivered_ok = False
    last_msg_id = ""
    dispatched_chats: list[str] = []
    errors: list[str] = []

    url = f"https://api.telegram.org/bot{chosen_tok}/sendMessage"
    payload = json.dumps(
        {
            "chat_id": target_chat,
            "text": full_text[:4000],
        }
    ).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            resp = json.loads(r.read().decode("utf-8"))
            if resp.get("ok"):
                delivered_ok = True
                dispatched_chats.append(target_chat)
                last_msg_id = str((resp.get("result") or {}).get("message_id", ""))
            else:
                errors.append(f"{bot_handle}: {resp.get('description') or 'telegram_rejected'}")
    except Exception as e:
        errors.append(f"{bot_handle}: {e}")

    return {
        "provider": "telegram_bot_api",
        "delivered": delivered_ok,
        "telegram_message_id": last_msg_id,
        "target_chat": target_chat,
        "dispatched_chats": dispatched_chats,
        "errors": errors,
    }


def list_watchlist() -> list[dict[str, Any]]:
    ensure_seeded()
    c = _db()
    rows = c.execute("SELECT * FROM whatsapp_watchlist ORDER BY monitored DESC, id ASC").fetchall()
    out = [dict(r) for r in rows]
    c.close()
    return out


def add_watchlist_item(
    label: str,
    identifier: str,
    chat_type: str = "group",
    company: str = "espacios_importados",
    auto_draft: int = 1,
    auto_task: int = 1,
    notes: str = "",
) -> dict[str, Any]:
    ensure_seeded()
    label = (label or "").strip()
    identifier = (identifier or "").strip()
    if not label or not identifier:
        return {"ok": False, "error": "label and identifier are required"}
    c = _db()
    c.execute(
        """INSERT OR REPLACE INTO whatsapp_watchlist
           (label, identifier, chat_type, company, monitored, auto_draft, auto_task, notes, created_at)
           VALUES (?, ?, ?, ?, 1, ?, ?, ?, ?)""",
        (label, identifier, chat_type, company, int(bool(auto_draft)), int(bool(auto_task)), notes, time.time()),
    )
    c.commit()
    c.close()
    return {"ok": True, "watchlist": list_watchlist()}


def toggle_watchlist_item(item_id: int, field: str = "monitored") -> dict[str, Any]:
    ensure_seeded()
    if field not in ("monitored", "auto_draft", "auto_task"):
        field = "monitored"
    c = _db()
    row = c.execute("SELECT * FROM whatsapp_watchlist WHERE id=?", (int(item_id),)).fetchone()
    if not row:
        c.close()
        return {"ok": False, "error": "Watchlist item not found"}
    new_val = 0 if row[field] else 1
    c.execute(f"UPDATE whatsapp_watchlist SET {field}=? WHERE id=?", (new_val, int(item_id)))
    c.commit()
    c.close()
    return {"ok": True, "id": item_id, "field": field, "value": new_val, "watchlist": list_watchlist()}


def delete_watchlist_item(item_id: int) -> dict[str, Any]:
    ensure_seeded()
    c = _db()
    c.execute("DELETE FROM whatsapp_watchlist WHERE id=?", (int(item_id),))
    c.commit()
    c.close()
    return {"ok": True, "watchlist": list_watchlist()}


def _generate_draft_and_task(
    sender_name: str,
    message_text: str,
    company: str,
    chat_type: str,
) -> dict[str, str]:
    """Compose CEO Juan David García Montoya's executive Telegram/Text reply AND extract a task."""
    _ = _load_env_map()
    first_word = (sender_name or "Equipo").split()[0]
    fallback_draft = (
        f"Recibido {first_word}. Por favor confírmame el estatus detallado hoy mismo "
        f"para cerrar este punto en {company.replace('_', ' ').upper()}. — Juan David"
    )
    fallback_task = f"[{company.upper()}] Seguimiento Telegram/Texto a {sender_name}: {message_text[:65]}"

    prompt = (
        "Eres La Jefatura, el asistente ejecutivo IA del CEO Juan David García Montoya.\n"
        f"Empresa: {company.upper()} (unitec_usa, building_innovation, espacios_importados, buildingapp, saleinn).\n"
        f"Tipo de chat Telegram/Texto: {chat_type} | Remitente/ Destinatario: {sender_name}\n"
        f"Mensaje o instrucción:\n\"{message_text}\"\n\n"
        "Devuelve estrictamente JSON con:\n"
        '1. "draft_reply": Un mensaje de Telegram/Texto directo, ejecutivo y natural en la voz de Juan David García Montoya (1-2 oraciones).\n'
        '2. "task_title": Título concreto de tarea o seguimiento (máx 14 palabras).\n'
        '3. "severity": "critical" | "high" | "medium"'
    )
    try:
        try:
            from server import llm_router
        except ImportError:
            import llm_router
        txt = llm_router.generate_text(
            prompt=prompt,
            max_tokens=600,
            temperature=0.2,
            json_mode=True,
        ) or ""
        parsed = json.loads(txt) if txt else {}
        return {
            "draft_reply": parsed.get("draft_reply") or fallback_draft,
            "task_title": parsed.get("task_title") or fallback_task,
            "severity": parsed.get("severity") or "high",
        }
    except Exception:
        return {"draft_reply": fallback_draft, "task_title": fallback_task, "severity": "high"}


def process_monitored_inbound(
    identifier: str,
    sender_name: str,
    message_text: str,
    company_override: str | None = None,
    chat_type_override: str | None = None,
    strict_whitelist: bool = False,
    group_subject: str = "",
) -> dict[str, Any]:
    """Process incoming Telegram or SMS message, auto-draft reply in CEO voice, and create task."""
    ensure_seeded()
    c = _db()
    rows = c.execute("SELECT * FROM whatsapp_watchlist").fetchall()
    norm_in = re.sub(r"\D+", "", identifier or "")

    matched = None
    for r in rows:
        w = dict(r)
        w_norm = re.sub(r"\D+", "", w["identifier"] or "")
        if w["identifier"].lower() == (identifier or "").lower() or (norm_in and w_norm and norm_in[-8:] == w_norm[-8:]):
            matched = w
            break

    company = company_override or (matched["company"] if matched else "espacios_importados")
    chat_type = chat_type_override or (matched["chat_type"] if matched else "group")
    display_name = matched["label"] if (matched and chat_type == "group") else (sender_name or (matched["label"] if matched else identifier))
    do_draft = bool(matched["auto_draft"]) if matched else True

    ai_out = _generate_draft_and_task(display_name, message_text, company, chat_type)
    draft_reply = ai_out["draft_reply"] if do_draft else ""
    linked_task_title = ai_out.get("task_title", "")
    linked_task_id = f"T-TG-{int(time.time()) % 10000}"

    cursor = c.execute(
        """INSERT INTO text_messages
           (company, channel, direction, contact_name, contact_phone, chat_type,
            message_text, ai_draft_reply, linked_task_id, linked_task_title, status, ts)
           VALUES (?, 'telegram', 'in', ?, ?, ?, ?, ?, ?, ?, 'drafted', ?)""",
        (
            company,
            display_name,
            identifier or "8897658040",
            chat_type,
            message_text,
            draft_reply,
            linked_task_id,
            linked_task_title,
            time.time(),
        ),
    )
    msg_id = cursor.lastrowid
    c.commit()
    c.close()

    return {
        "ok": True,
        "message_id": msg_id,
        "company": company,
        "channel": "telegram",
        "chat_type": chat_type,
        "contact_name": display_name,
        "contact_phone": identifier or "8897658040",
        "message_text": message_text,
        "ai_draft_reply": draft_reply,
        "linked_task_id": linked_task_id,
        "linked_task_title": linked_task_title,
    }


def create_outgoing_text_draft(
    contact_name: str,
    message_text: str,
    to_phone: str = "",
    company: str = "espacios_importados",
    channel: str = "telegram",
    chat_type: str = "group",
    auto_send: bool = False,
    db_path: str | None = None,
) -> dict[str, Any]:
    """
    Create a CEO-delegated Telegram or SMS draft.
    If auto_send=False, saves as 'drafted' ready for 1-click CEO approval.
    If auto_send=True, validates channel+recipient, inserts 'pending', dispatches, and records actual 'sent'/'failed'.
    """
    ensure_seeded()
    raw_ch = (channel or "telegram").strip().lower()
    allowed_ch = ("sms", "telegram") if auto_send else ("sms", "telegram", "whatsapp")
    if raw_ch not in allowed_ch:
        return {"ok": False, "error": f"unsupported_channel:{raw_ch}", "status": "failed"}
    clean_channel = raw_ch
    contact = (contact_name or "Contacto").strip()
    target = (to_phone or "").strip()
    body = (message_text or "").strip()
    if not body:
        return {"ok": False, "error": "empty_message", "status": "failed"}
    if auto_send and not target:
        return {"ok": False, "error": "missing_recipient", "status": "failed"}
    now = time.time()

    status = "pending" if auto_send else "drafted"
    context_prompt = f"[Delegado por voz/chat para {contact}]"

    c = _db(db_path)
    cursor = c.execute(
        """INSERT INTO text_messages
           (company, channel, direction, contact_name, contact_phone, chat_type,
            message_text, ai_draft_reply, linked_task_id, linked_task_title, status, ts)
           VALUES (?, ?, 'out', ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (
            company or "espacios_importados",
            clean_channel,
            contact,
            target,
            chat_type,
            body if auto_send else context_prompt,
            body,
            f"T-OUT-{int(now) % 10000}",
            f"Seguimiento a respuesta de {contact}: {body[:55]}",
            status,
            now,
        ),
    )
    msg_id = cursor.lastrowid
    c.commit()
    c.close()

    gw: dict[str, Any] = {}
    ok_res = True
    if auto_send:
        gw = _dispatch_via_telnyx_sms(target, body) if clean_channel == "sms" else _dispatch_via_telegram_bot(target, body, contact_name=contact)
        if clean_channel == "sms":
            ok_res = bool(gw.get("accepted") or gw.get("delivered"))
            status = "delivered" if gw.get("delivered") else ("accepted" if gw.get("accepted") else "failed")
        else:
            ok_res = bool(gw.get("delivered", False))
            status = "sent" if ok_res else "failed"
        c2 = _db(db_path)
        try:
            _ensure_sms_tables(c2)
            c2.execute("BEGIN IMMEDIATE")
            c2.execute("UPDATE text_messages SET status=? WHERE id=?", (status, msg_id))
            status = _record_sms_receipt(c2, gw.get("message_id") or "", msg_id, status)
            c2.execute("UPDATE text_messages SET status=? WHERE id=?", (status, msg_id))
            c2.commit()
        finally:
            c2.close()
        if clean_channel == "sms":
            ok_res = status in ("accepted", "delivered")
            deliv_conf = status == "delivered"
        else:
            ok_res = status in ("sent", "accepted", "delivered")
            deliv_conf = ok_res
    else:
        deliv_conf = False

    return {
        "ok": ok_res,
        "id": msg_id,
        "company": company or "espacios_importados",
        "channel": clean_channel,
        "contact_name": contact,
        "contact_phone": target,
        "ai_draft_reply": body,
        "status": status,
        "delivery_confirmed": deliv_conf,
        "gateway": gw,
        "error": gw.get("error") or ("; ".join(gw.get("errors", [])) if gw.get("errors") else (f"status_{status}" if not ok_res else None)),
    }


def verify_meta_webhook(qs: dict[str, list[str]]) -> tuple[int, str]:
    challenge = (qs.get("hub.challenge") or ["telegram_ok"])[0]
    return 200, challenge


def ingest_meta_webhook(payload: dict[str, Any]) -> dict[str, Any]:
    return {"ok": True, "provider": "telegram_only", "processed_count": 0, "items": []}


def list_messages(company=None, channel=None):
    ensure_seeded()
    c = _db()
    query = "SELECT * FROM text_messages WHERE 1=1"
    params = []
    if company and str(company).lower() not in ("all", "todas", "general", ""):
        query += " AND lower(company) LIKE ?"
        params.append(f"%{str(company).lower().split('_')[0]}%")
    if channel and channel != "all":
        query += " AND channel=?"
        params.append(channel)
    query += " ORDER BY ts DESC LIMIT 60"
    rows = c.execute(query, params).fetchall()
    msgs = [dict(r) for r in rows]
    c.close()
    return msgs


def send_text_message(
    to_phone,
    message="",
    company="espacios_importados",
    channel="telegram",
    contact_name="",
    body="",
    db_path=None,
):
    """Send Telegram or SMS text message (rejecting unsupported channels and missing recipients honestly)."""
    ensure_seeded()
    actual_msg = (message or body or "").strip()
    raw_ch = str(channel or "telegram").strip().lower()
    if raw_ch not in ("sms", "telegram"):
        return {"ok": False, "channel": raw_ch, "status": "failed", "error": f"unsupported_channel:{raw_ch}"}
    target = str(to_phone or "").strip()
    if not target:
        return {"ok": False, "channel": raw_ch, "status": "failed", "error": "missing_recipient"}
    if not actual_msg:
        return {"ok": False, "channel": raw_ch, "status": "failed", "error": "empty_message"}
    clean_channel = raw_ch
    c = _db(db_path)
    now = time.time()
    cursor = c.execute(
        """INSERT INTO text_messages
           (company, channel, direction, contact_name, contact_phone, message_text, ai_draft_reply, status, ts)
           VALUES (?, ?, 'out', ?, ?, ?, '', 'pending', ?)""",
        (
            company or "espacios_importados",
            clean_channel,
            contact_name or target,
            target,
            actual_msg,
            now,
        ),
    )
    new_id = cursor.lastrowid
    c.commit()
    c.close()
    if clean_channel == "sms":
        gw = _dispatch_via_telnyx_sms(target, actual_msg)
        ok_res = bool(gw.get("accepted") or gw.get("delivered"))
        final_status = "delivered" if gw.get("delivered") else ("accepted" if gw.get("accepted") else "failed")
    else:
        gw = _dispatch_via_telegram_bot(
            target,
            actual_msg,
            contact_name=contact_name or target,
        )
        ok_res = bool(gw.get("delivered", False))
        final_status = "sent" if ok_res else "failed"
    c2 = _db(db_path)
    try:
        _ensure_sms_tables(c2)
        c2.execute("BEGIN IMMEDIATE")
        c2.execute("UPDATE text_messages SET status=? WHERE id=?", (final_status, new_id))
        final_status = _record_sms_receipt(c2, gw.get("message_id") or "", new_id, final_status)
        c2.execute("UPDATE text_messages SET status=? WHERE id=?", (final_status, new_id))
        c2.commit()
    finally:
        c2.close()
    if clean_channel == "sms":
        ok_res = final_status in ("accepted", "delivered")
        deliv_conf = final_status == "delivered"
    else:
        ok_res = final_status in ("sent", "accepted", "delivered")
        deliv_conf = ok_res
    return {
        "ok": ok_res,
        "id": new_id,
        "channel": clean_channel,
        "gateway": gw,
        "status": final_status,
        "delivery_confirmed": deliv_conf,
        "to": target,
        "contact_name": contact_name or target,
        "msg": actual_msg,
        "company": company,
        "error": gw.get("error") or ("; ".join(gw.get("errors", [])) if gw.get("errors") else (f"status_{final_status}" if not ok_res else None)),
    }


def reconcile_telnyx_sms_status(provider_msg_id: str, event_status: str, event_id: str = "", db_path: str | None = None) -> dict[str, Any]:
    """Reconcile Telnyx `message.finalized` delivery status monotonically under BEGIN IMMEDIATE write lock."""
    mid = str(provider_msg_id or "").strip()
    ev_id = str(event_id or "").strip()
    raw_st = str(event_status or "").strip().lower()
    if not mid:
        return {"ok": False, "error": "missing_message_id"}
    term_status = "delivered" if raw_st == "delivered" else ("failed" if raw_st in ("delivery_failed", "undelivered", "failed", "sending_failed") else "accepted")
    c = _db(db_path)
    try:
        _ensure_sms_tables(c)
        c.execute("BEGIN IMMEDIATE")
        if ev_id and c.execute("SELECT 1 FROM sms_webhook_events WHERE event_id=?", (ev_id,)).fetchone():
            c.rollback()
            return {"ok": True, "duplicate": True, "message_id": mid, "status": term_status}
        row = c.execute("SELECT text_id, status, reply_to_id, followup_id, reminder_id, chase_stage FROM sms_provider_receipts WHERE provider_msg_id=?", (mid,)).fetchone()
        if not row:
            p_key = ev_id or f"early:{mid}:{term_status}"
            c.execute(
                "INSERT OR REPLACE INTO sms_pending_webhook_events (provider_msg_id, event_id, status, created_at) VALUES (?, ?, ?, ?)",
                (mid, p_key, term_status, time.time()),
            )
            c.commit()
            return {"ok": False, "queued_pending_receipt": True, "error": "receipt_not_found", "message_id": mid, "status": term_status}
        tid = int(row[0])
        reply_to_id = row[2]
        linked_fid = str(row[3] or "").strip()
        linked_rid = str(row[4] or "").strip()
        linked_stage = int(row[5] or 0)
        cur_st = _drain_pending_sms_events(c, mid, tid, str(row[1] or "pending").strip().lower())
        if ev_id:
            c.execute(
                "INSERT OR IGNORE INTO sms_webhook_events (event_id, provider_msg_id, status, created_at) VALUES (?, ?, ?, ?)",
                (ev_id, mid, term_status, time.time()),
            )
        if _SMS_STATUS_RANK.get(term_status, 0) < _SMS_STATUS_RANK.get(cur_st, 0) or cur_st in ("delivered", "failed"):
            c.execute("UPDATE sms_provider_receipts SET status=?, updated_at=? WHERE provider_msg_id=?", (cur_st, time.time(), mid))
            c.execute("UPDATE text_messages SET status=? WHERE id=?", (cur_st, tid))
            if cur_st == "failed" and reply_to_id is not None:
                c.execute("UPDATE text_messages SET status='failed' WHERE id=? AND status='replied'", (int(reply_to_id),))
            if cur_st == "failed" and linked_fid and not _is_superseded_stage(c, linked_fid, linked_stage, tid):
                try:
                    c.execute("UPDATE followups SET status='failed_delivery' WHERE id=? AND status IN ('pending','open','awaiting_dispatch')", (linked_fid,))
                except Exception:
                    pass
                if linked_rid:
                    try:
                        c.execute("UPDATE reminders SET status='cancelled' WHERE id=? AND status='active'", (linked_rid,))
                    except Exception:
                        pass
            if cur_st in ("delivered", "failed") and linked_fid:
                _sync_chase_terminal_state(c, linked_fid, linked_stage, tid, cur_st)
            c.commit()
            return {"ok": True, "ignored_stale": True, "text_id": tid, "message_id": mid, "status": cur_st}
        c.execute("UPDATE sms_provider_receipts SET status=?, updated_at=? WHERE provider_msg_id=?", (term_status, time.time(), mid))
        c.execute("UPDATE text_messages SET status=? WHERE id=?", (term_status, tid))
        if term_status == "failed":
            if reply_to_id is not None:
                c.execute("UPDATE text_messages SET status='failed' WHERE id=? AND status='replied'", (int(reply_to_id),))
            if linked_fid and not _is_superseded_stage(c, linked_fid, linked_stage, tid):
                try:
                    c.execute("UPDATE followups SET status='failed_delivery' WHERE id=? AND status IN ('pending','open','awaiting_dispatch')", (linked_fid,))
                except Exception:
                    pass
                if linked_rid:
                    try:
                        c.execute("UPDATE reminders SET status='cancelled' WHERE id=? AND status='active'", (linked_rid,))
                    except Exception:
                        pass
            if linked_fid:
                _sync_chase_terminal_state(c, linked_fid, linked_stage, tid, "failed")
        elif term_status == "delivered" and linked_fid:
            _sync_chase_terminal_state(c, linked_fid, linked_stage, tid, "delivered")
        c.commit()
        if term_status == "failed":
            try:
                import audit_ledger
                audit_ledger.log_event(
                    "change",
                    "sms_delivery_failed_final",
                    f"Entrega SMS fallida (recibo tardío {mid})",
                    f"Outbound #{tid}, inbound #{reply_to_id}",
                    "text_message",
                    str(tid),
                    actor="carrier_webhook",
                    channel="sms",
                    status="failed",
                    db_path=db_path,
                )
            except Exception:
                pass
        return {"ok": True, "text_id": tid, "reply_to_id": reply_to_id, "message_id": mid, "status": term_status}
    except Exception as exc:
        try:
            c.rollback()
        except Exception:
            pass
        return {"ok": False, "error": f"reconcile_failed:{exc}", "message_id": mid}
    finally:
        c.close()


def approve_text_draft(message_id, edited_text: str | None = None, db_path: str | None = None):
    """Approve drafted SMS/Telegram message, dispatch via matching channel ONLY, prevent double-send, and persist true status."""
    ensure_seeded()
    c = _db(db_path)
    row = c.execute(
        "SELECT * FROM text_messages WHERE id=?", (int(message_id),)
    ).fetchone()
    if not row:
        c.close()
        return {"ok": False, "error": "Message not found", "status": "not_found"}

    m = dict(row)
    cur_status = str(m.get("status") or "").strip().lower()
    if cur_status in ("sent", "accepted", "delivered", "replied", "pending"):
        c.close()
        return {"ok": False, "error": f"already_{cur_status}", "status": cur_status, "duplicate": True}

    raw_ch = str(m.get("channel") or "").strip().lower()
    if raw_ch not in ("sms", "telegram", "whatsapp"):
        c.close()
        return {"ok": False, "error": f"unsupported_channel:{raw_ch}", "status": "failed"}

    target = str(m.get("contact_phone") or "").strip()
    if not target:
        c.close()
        return {"ok": False, "error": "missing_recipient", "status": "failed"}

    draft_reply = (edited_text if edited_text is not None else m.get("ai_draft_reply", "")).strip()
    if not draft_reply:
        c.close()
        return {"ok": False, "error": "No draft text to approve", "status": cur_status}

    now = time.time()
    is_outgoing_draft = m.get("direction") == "out" and cur_status == "drafted"
    out_row_id = int(message_id)
    if is_outgoing_draft:
        cur_claim = c.execute(
            "UPDATE text_messages SET message_text=?, ai_draft_reply=?, status='pending', ts=? WHERE id=? AND status='drafted'",
            (draft_reply, draft_reply, now, int(message_id)),
        )
        if cur_claim.rowcount == 0:
            c.close()
            return {"ok": False, "error": "already_claimed", "status": "pending", "duplicate": True}
    else:
        cur_claim = c.execute(
            "UPDATE text_messages SET ai_draft_reply=?, status='pending' WHERE id=? AND status NOT IN ('sent','accepted','delivered','replied','pending')",
            (draft_reply, int(message_id)),
        )
        if cur_claim.rowcount == 0:
            c.close()
            return {"ok": False, "error": "already_claimed", "status": "pending", "duplicate": True}
        cur_ins = c.execute(
            """INSERT INTO text_messages
               (company, channel, direction, contact_name, contact_phone, chat_type, message_text, status, ts)
               VALUES (?, ?, 'out', ?, ?, ?, ?, 'pending', ?)""",
            (
                m["company"],
                raw_ch,
                m["contact_name"],
                target,
                m.get("chat_type", "group"),
                draft_reply,
                now,
            ),
        )
        out_row_id = cur_ins.lastrowid
    c.commit()
    c.close()

    if raw_ch == "sms":
        gw = _dispatch_via_telnyx_sms(target, draft_reply)
        delivered_ok = bool(gw.get("accepted") or gw.get("delivered"))
        final_status = "delivered" if gw.get("delivered") else ("accepted" if gw.get("accepted") else "failed")
    elif raw_ch == "whatsapp":
        import meta_whatsapp
        wa_r = meta_whatsapp.approve_and_send_reply(chat_id=target, reply_text=draft_reply)
        gw = {
            "provider": "baileys_multidevice",
            "delivered": bool(wa_r.get("ok")),
            "message_id": wa_r.get("message_id") or "",
            "error": wa_r.get("error") or "",
        }
        delivered_ok = bool(wa_r.get("ok"))
        final_status = "sent" if delivered_ok else "failed"
    else:
        gw = _dispatch_via_telegram_bot(target, draft_reply, contact_name=m.get("contact_name") or "")
        delivered_ok = bool(gw.get("delivered", False))
        final_status = "sent" if delivered_ok else "failed"

    c2 = _db(db_path)
    try:
        _ensure_sms_tables(c2)
        c2.execute("BEGIN IMMEDIATE")
        final_status = _record_sms_receipt(
            c2,
            gw.get("message_id") or "",
            out_row_id,
            final_status,
            reply_to_id=(None if is_outgoing_draft else int(message_id)),
        )
        if raw_ch == "sms":
            delivered_ok = final_status in ("accepted", "delivered")
            deliv_conf = final_status == "delivered"
        else:
            delivered_ok = final_status in ("sent", "accepted", "delivered")
            deliv_conf = delivered_ok
        c2.execute("UPDATE text_messages SET status=? WHERE id=?", (final_status, out_row_id))
        if not is_outgoing_draft:
            c2.execute("UPDATE text_messages SET status=? WHERE id=?", ("replied" if delivered_ok else "failed", int(message_id)))
        c2.commit()
    finally:
        c2.close()

    return {
        "ok": delivered_ok,
        "status": final_status,
        "delivery_confirmed": deliv_conf,
        "channel": raw_ch,
        "to": target,
        "replied_to_id": int(message_id),
        "outbound_id": out_row_id,
        "contact_name": m.get("contact_name"),
        "reply_text": draft_reply,
        "gateway": gw,
        "error": gw.get("error") or ("; ".join(gw.get("errors", [])) if gw.get("errors") else (f"status_{final_status}" if not delivered_ok else None)),
    }


def update_text_draft(message_id, new_draft_text, db_path: str | None = None):
    ensure_seeded()
    c = _db(db_path)
    try:
        row = c.execute("SELECT status FROM text_messages WHERE id=?", (int(message_id),)).fetchone()
        if not row:
            return {"ok": False, "error": "Message not found", "status": "not_found"}
        cur_status = str(row[0] or "").strip().lower()
        if cur_status in ("sent", "accepted", "delivered", "replied", "pending"):
            return {"ok": False, "error": f"cannot_edit_{cur_status}", "status": cur_status}
        c.execute(
            "UPDATE text_messages SET ai_draft_reply=?, status='drafted' WHERE id=? AND status NOT IN ('sent','accepted','delivered','replied','pending')",
            (new_draft_text, int(message_id)),
        )
        c.commit()
        return {"ok": True, "id": int(message_id), "ai_draft_reply": new_draft_text, "status": "drafted"}
    finally:
        c.close()
