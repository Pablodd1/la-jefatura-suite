"""
La Jefatura Suite — Google Workspace (Gmail + Google Calendar) Live Connector for Juan / CEO
Supports BOTH connection methods so onboarding takes under 2 minutes:
  1) Method A (Fastest — 2 min, Zero Google Cloud Console needed):
     - Gmail Address + 16-character Google App Password (`https://myaccount.google.com/apppasswords`)
     - Reads live unread/recent emails via `imap.gmail.com:993` -> creates AI drafts + tasks in `mc.db`
     - Sends approved email drafts directly from Juan's Gmail via `smtp.gmail.com:465`
     - Syncs Google Calendar via private iCal URL (`secret address in iCal format`) + CalDAV (`apidata.googleusercontent.com`)
  2) Method B (Google Cloud OAuth 2.0):
     - Uses `client_id` + `client_secret` + `refresh_token` (`gmail.readonly` + `gmail.send` + `calendar.events`)
     - Exposes `/api/google/auth_url` and `/api/google/oauth2callback` for 1-click browser consent.

All credentials are stored strictly in git-ignored `data/google_juan.secret.json`.
"""

import email
from email.header import decode_header
from email.mime.text import MIMEText
from email.utils import parsedate_to_datetime
import html as _html
import imaplib
import json
import os
import re
import smtplib
import ssl
import threading
import time
import urllib.parse
import urllib.request

import comms_brain
import knowledge_store

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SECRET_FILE = os.path.join(ROOT, "data", "google_juan.secret.json")
EXTRA_ACCOUNTS_FILE = os.path.join(ROOT, "data", "email_accounts.secret.json")

_SYNC_LOOP_LOCK = threading.Lock()
_SYNC_LOOP_STARTED = False

PROVIDER_DEFAULTS = {
    "gmail": {"imap_host": "imap.gmail.com", "imap_port": 993, "smtp_host": "smtp.gmail.com", "smtp_port": 465},
    "hotmail": {"imap_host": "outlook.office365.com", "imap_port": 993, "smtp_host": "smtp.office365.com", "smtp_port": 587},
    "hostinger": {"imap_host": "imap.hostinger.com", "imap_port": 993, "smtp_host": "smtp.hostinger.com", "smtp_port": 465},
    "yahoo": {"imap_host": "imap.mail.yahoo.com", "imap_port": 993, "smtp_host": "smtp.mail.yahoo.com", "smtp_port": 465},
}

SCOPES = [
    "https://www.googleapis.com/auth/gmail.readonly",
    "https://www.googleapis.com/auth/gmail.send",
    "https://www.googleapis.com/auth/calendar",
    "https://www.googleapis.com/auth/calendar.events",
]


def load_config() -> dict:
    cfg = {
        "account_owner": "Juan (CEO)",
        "gmail_address": os.environ.get("JUAN_GMAIL_ADDRESS", ""),
        "app_password": os.environ.get("JUAN_GMAIL_APP_PASSWORD", ""),
        "calendar_ical_url": os.environ.get("JUAN_GCAL_ICAL_URL", ""),
        "client_id": os.environ.get("GOOGLE_CLIENT_ID", ""),
        "client_secret": os.environ.get("GOOGLE_CLIENT_SECRET", ""),
        "refresh_token": os.environ.get("GOOGLE_REFRESH_TOKEN", ""),
        "access_token": "",
        "redirect_uri": os.environ.get("GOOGLE_REDIRECT_URI", ""),
        "last_sync_ts": 0,
        "last_sync_status": "waiting_credentials",
    }
    if os.path.isfile(SECRET_FILE):
        try:
            saved = json.load(open(SECRET_FILE, encoding="utf-8"))
            for k, v in saved.items():
                if v is not None and v != "":
                    cfg[k] = v
        except Exception:
            pass
    return cfg


def save_config(payload: dict) -> dict:
    cfg = load_config()
    for k in (
        "account_owner", "gmail_address", "app_password", "calendar_ical_url",
        "client_id", "client_secret", "refresh_token", "access_token", "redirect_uri"
    ):
        if k in payload and payload[k] is not None:
            val = str(payload[k]).strip()
            if k == "app_password":
                val = val.replace(" ", "")
            # Never wipe an existing secret credential with an empty string
            if not val and k in ("app_password", "client_secret", "refresh_token", "access_token") and cfg.get(k):
                continue
            cfg[k] = val
    os.makedirs(os.path.dirname(SECRET_FILE), exist_ok=True)
    with open(SECRET_FILE, "w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=2, ensure_ascii=False)
    return get_status()


def get_oauth_url(host_origin: str = "") -> dict:
    cfg = load_config()
    cid = cfg.get("client_id") or ""
    redirect = cfg.get("redirect_uri") or (f"{host_origin.rstrip('/')}/api/google/oauth2callback" if host_origin else "")
    if not cid:
        return {
            "ok": False,
            "error": "Falta GOOGLE_CLIENT_ID (o usa la Opción A con Contraseña de Aplicación de 16 letras sin consola OAuth).",
        }
    params = {
        "client_id": cid,
        "redirect_uri": redirect,
        "response_type": "code",
        "scope": " ".join(SCOPES),
        "access_type": "offline",
        "prompt": "consent",
    }
    return {
        "ok": True,
        "auth_url": "https://accounts.google.com/o/oauth2/v2/auth?" + urllib.parse.urlencode(params),
        "redirect_uri": redirect,
    }


def exchange_oauth_code(code: str, host_origin: str = "") -> dict:
    cfg = load_config()
    redirect = cfg.get("redirect_uri") or (f"{host_origin.rstrip('/')}/api/google/oauth2callback" if host_origin else "")
    data = urllib.parse.urlencode({
        "code": code,
        "client_id": cfg.get("client_id", ""),
        "client_secret": cfg.get("client_secret", ""),
        "redirect_uri": redirect,
        "grant_type": "authorization_code",
    }).encode("utf-8")
    req = urllib.request.Request(
        "https://oauth2.googleapis.com/token",
        data=data,
        headers={"Content-Type": "application/x-www-form-urlencoded"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=15) as r:
        tok = json.loads(r.read().decode("utf-8"))
    save_config({
        "access_token": tok.get("access_token", ""),
        "refresh_token": tok.get("refresh_token") or cfg.get("refresh_token", ""),
    })
    return {"ok": True, "token_saved": True}


def _decode_mime_words(s: str) -> str:
    if not s:
        return ""
    out = []
    for part, enc in decode_header(s):
        if isinstance(part, bytes):
            out.append(part.decode(enc or "utf-8", errors="replace"))
        else:
            out.append(str(part))
    return "".join(out)


def clean_email_preview(raw_text: str, max_len: int = 280) -> str:
    """Convert raw/escaped HTML, CSS rules, CID markers, or entities into clean readable plain text."""
    txt = str(raw_text or "")
    if not txt:
        return ""
    # Strip internal Gatekeeper tag prefixes saved at ingestion time
    txt = re.sub(r"^\s*\[(?:VIP_HUMAN|NEWSLETTER_DIGEST|AUTOMATED_RECEIPT)\]\s*", "", txt, flags=re.I)
    # Unescape HTML FIRST (twice) so double-escaped `&amp;lt;html...&amp;gt;` tags get stripped cleanly
    txt = _html.unescape(_html.unescape(txt))
    # Remove HTML/MSO comments, <style>/<script>/<head>/<xml>, complete tags, and unclosed truncated tags
    txt = re.sub(r"<!--[\s\S]*?(?:-->|$)", " ", txt)
    txt = re.sub(r"\[if[^\]]*\][\s\S]*?(?:\[endif\]|$)", " ", txt, flags=re.I)
    txt = re.sub(r"<(style|script|head|xml|title|meta|link)[^>]*>[\s\S]*?(?:</\1>|$)", " ", txt, flags=re.I)
    txt = re.sub(r"<br\s*/?>", " ", txt, flags=re.I)
    txt = re.sub(r"</?(p|div|li|tr|td|h[1-6])[^>]*>", " ", txt, flags=re.I)
    txt = re.sub(r"<[^>]+>", " ", txt)
    txt = re.sub(r"<[/!?a-zA-Z][^>]*$", " ", txt)
    # Strip inline CID/image placeholders (complete or truncated)
    txt = re.sub(r"\[(?:cid|image):[^\]]*(?:\]|$)", " ", txt, flags=re.I)
    # Strip bare CSS blocks (including class selectors like `li.firstListItem {margin-top: 0px !important;}` and truncated tails)
    txt = re.sub(r"@(?:media|font-face|keyframes|supports)[^{]*\{[^{}]*(?:\{[^{}]*\}[^{}]*)*(?:\}|$)", " ", txt, flags=re.I)
    css_sel = r"(?:[.#@*a-z0-9_:\-\[\]=,\"'>+~()]*(?:\.[a-z0-9_-]+|#[a-z0-9_-]+|:[a-z0-9_-]+|\b(?:html|body|ul|ol|li|p|a|div|span|table|tbody|thead|tr|td|th|img|h[1-6]|pre|code|button|input)\b)[a-z0-9_.*#:\-\[\]=,\"'>+~()]*)"
    css_props = r"(?:margin|padding|font-|color\s*:|background|display\s*:|border|width\s*:|height\s*:|text-align|text-decoration|text-transform|letter-spacing|vertical-align|white-space|border-collapse|line-height|!important|mso-|overflow|visibility|opacity)"
    txt = re.sub(rf"(?:{css_sel}\s*){{1,4}}\{{[^{{}}]*{css_props}[^{{}}]*(?:\}}|$)", " ", txt, flags=re.I)
    # Strip bare HTML/CSS selector list fragments (e.g. `table, td, tr, div, font, 96`)
    bare_tag = r"(?:html|body|table|tbody|thead|tfoot|tr|td|th|div|span|font|img|p|a|ul|ol|li|h[1-6]|br|hr|style|script)"
    txt = re.sub(rf"(?:^|(?<=[\s:]))(?:{bare_tag}\s*,\s*){{2,}}{bare_tag}(?:\s*,?\s*\d{{1,3}})?\s*,?(?=\s|$|[.;:])", " ", txt, flags=re.I)
    # Strip truncated/stray HTML entities (e.g. `&zwnj` missing semicolon) without harming `cierre & ventas` or `AT&T`
    txt = re.sub(r"&(?:zwnj|zwj|nbsp|shy|lrm|rlm|lt|gt|amp|quot|apos|mdash|ndash|hellip|copy|reg|trade|#\d+|#x[0-9a-f]+)\b;?", " ", txt, flags=re.I)
    txt = re.sub(r"[\u200b-\u200f\u2028-\u202f\u2060\ufeff\u034f\u00ad]+", " ", txt)
    txt = re.sub(r"\s+", " ", txt).strip()
    if max_len and len(txt) > max_len:
        txt = txt[:max_len].rstrip()
    return txt


def _extract_email_body_text(msg) -> str:
    """Extract clean readable text from MIME message (prefer text/plain, fallback stripped text/html)."""
    plain_txt = ""
    html_txt = ""
    if msg.is_multipart():
        for part in msg.walk():
            disp = str(part.get("Content-Disposition") or "")
            if "attachment" in disp.lower():
                continue
            ctype = (part.get_content_type() or "").lower()
            if ctype == "text/plain" and not plain_txt:
                payload = part.get_payload(decode=True)
                if payload:
                    plain_txt = payload.decode(part.get_content_charset() or "utf-8", errors="replace")
            elif ctype == "text/html" and not html_txt:
                payload = part.get_payload(decode=True)
                if payload:
                    html_txt = payload.decode(part.get_content_charset() or "utf-8", errors="replace")
    else:
        ctype = (msg.get_content_type() or "").lower()
        payload = msg.get_payload(decode=True)
        if payload:
            decoded = payload.decode(msg.get_content_charset() or "utf-8", errors="replace")
            if ctype == "text/html":
                html_txt = decoded
            else:
                plain_txt = decoded
    candidate = plain_txt if (plain_txt and not re.search(r"^\s*<!doctype|<html|<style|<table", plain_txt, re.I)) else (html_txt or plain_txt)
    return clean_email_preview(candidate, max_len=1200)


def _parse_email_date_ts(msg) -> float:
    """Parse real email Date header into Unix timestamp clamped <= now."""
    now = time.time()
    raw_date = msg.get("Date")
    if raw_date:
        try:
            dt = parsedate_to_datetime(raw_date)
            if dt is not None:
                val = dt.timestamp()
                if 1500000000 < val <= now + 300:
                    return min(val, now)
        except Exception:
            pass
    return now


def classify_email_gatekeeper(sender: str, subject: str, body: str = "") -> str:
    """Spark/Cora-style Gatekeeper classifier: separates VIP/human emails from automated noise."""
    s_low = (sender or "").lower()
    sub_low = (subject or "").lower()
    b_low = (body or "").lower()[:400]
    receipt_subject = ("receipt", "invoice", "factura", "statement", "otp", "verification code", "código", "payment")
    receipt_sender = ("billing@", "receipt", "invoices@")
    if any(tok in sub_low for tok in receipt_subject) or any(tok in s_low for tok in receipt_sender):
        return "automated_receipt"
    noise_sender = (
        "noreply", "no-reply", "donotreply", "do-not-reply", "notifications@",
        "newsletter", "marketing@", "promo@", "updates@", "mailer-daemon",
        "automated", "digest@", "alert@", "recommendations@", "offers@", "deals@",
        "news@", "events@", "@mcmap.", "@email.", "@discover.", "@e.", "@em.",
        "@mail.", "@m.", "feverup.com", "pinterest.com", "instacartemail.com",
        "doordash.com", "ubereats.com", "temu.com", "shein.com",
    )
    noise_body = ("unsubscribe", "dar de baja", "view in browser", "ver en navegador")
    if any(tok in s_low for tok in noise_sender) or any(tok in b_low for tok in noise_body):
        return "newsletter_digest"
    return "vip_human"


def _infer_email_company(sender: str, subject: str, body: str = "") -> str:
    blob = f"{sender} {subject} {body}".lower()
    if any(k in blob for k in ("unitec", "wpc", "miami design", "showroom")):
        return "unitec"
    if any(k in blob for k in ("espacios", "muelle", "contenedor", "aduana", "pick-in", "pickin")):
        return "espacios"
    if any(k in blob for k in ("buildingapp", "building innovation", "render", "arquitect")):
        return "building"
    if any(k in blob for k in ("mbmb", "medicaid", "billing", "clinic")):
        return "mbmb"
    if any(k in blob for k in ("cedexx", "telemed")):
        return "cedexx"
    if any(k in blob for k in ("personal", "family", "doctor", "dentist", "flight", "hotel", "bank", "gym")):
        return "personal"
    return "general"


def _fetch_recent_uids(M, sel_data, limit: int) -> list[bytes]:
    """Fetch only the newest `limit` UIDs using IMAP sequence range (avoids downloading 20k+ UIDs on Gmail)."""
    total = 0
    if sel_data and sel_data[0]:
        try:
            total = int(sel_data[0])
        except Exception:
            total = 0
    if total > 0 and limit > 0:
        start = max(1, total - limit + 1)
        try:
            typ, fdata = M.fetch(f"{start}:{total}", "(UID)")
            if typ == "OK" and fdata:
                found = []
                for row in fdata:
                    raw = row[0] if isinstance(row, tuple) else row
                    if isinstance(raw, (bytes, bytearray)):
                        m_u = re.search(rb"\bUID\s+(\d+)", raw)
                        if m_u:
                            found.append(m_u.group(1))
                if found:
                    return found[-limit:]
        except Exception:
            pass
    _, data = M.uid("search", None, "ALL")
    return (data[0].split() if data and data[0] else [])[-limit:]


def sync_gmail_and_calendar(limit: int = 25, include_sent: bool = True, timeout: int = 10) -> dict:
    """
    Connects to Gmail (via IMAP SSL 993 using stable UIDs) and Google Calendar (via iCal):
      - Classifies incoming mail via Spark/Cora Gatekeeper (auto-drafts human mail, quarantines newsletters).
      - Skips downloading full MIME for UIDs already stored in comms_log (fast steady-state sync).
      - Ingests recent Sent Mail (`out_owner`) when include_sent=True so comms_brain learns the CEO's real voice.
      - Parses ALL VEVENT blocks in `.ics` within a -7d..+60d window (instead of stale first 15).
    """
    cfg = load_config()
    addr = cfg.get("gmail_address", "").strip()
    app_pw = cfg.get("app_password", "").replace(" ", "").strip()
    ical_url = cfg.get("calendar_ical_url", "").strip()

    synced_emails = 0
    synced_drafts = 0
    quarantined_noise = 0
    synced_sent_voice = 0
    synced_events = 0
    errors = []

    if addr and app_pw:
        try:
            M = imaplib.IMAP4_SSL("imap.gmail.com", 993, timeout=timeout)
            M.login(addr, app_pw)
            # CRITICAL: readonly=True (IMAP EXAMINE) + BODY.PEEK[] so reading in El Jefecito NEVER marks Gmail emails as Read (\Seen)
            _, sel_data = M.select("INBOX", readonly=True)
            uids = _fetch_recent_uids(M, sel_data, limit)
            known_in = comms_brain.existing_msg_ids([f"gmail-uid-{u.decode()}" for u in uids]) if hasattr(comms_brain, "existing_msg_ids") else set()
            for uid in reversed(uids):
                tid = f"gmail-uid-{uid.decode()}"
                if tid in known_in:
                    continue
                typ, msg_data = M.uid("fetch", uid, "(BODY.PEEK[])")
                if not msg_data or not msg_data[0] or not isinstance(msg_data[0], tuple):
                    continue
                msg = email.message_from_bytes(msg_data[0][1])
                subj = _decode_mime_words(msg.get("Subject", "(Sin asunto)"))
                sender = _decode_mime_words(msg.get("From", ""))
                body_txt = _extract_email_body_text(msg)
                email_ts = _parse_email_date_ts(msg)
                snippet = clean_email_preview(body_txt or subj, max_len=280) or subj[:200]
                triage = classify_email_gatekeeper(sender, subj, body_txt)
                co_tag = _infer_email_company(sender, subj, snippet)
                is_human = triage == "vip_human"
                ing = comms_brain.ingest("gmail", "in", sender[:80], f"Asunto: {subj} | {snippet}", msg_id=tid, thread_id=tid, auto_flag=is_human)
                if not ing.get("duplicate"):
                    synced_emails += 1
                    if is_human:
                        dr = comms_brain.create_draft(tid, channel="gmail", tenant="default")
                        if dr.get("ok"):
                            synced_drafts += 1
                    else:
                        quarantined_noise += 1
                    knowledge_store.add_email_summary(
                        snippet[:260],
                        sender=sender[:80],
                        subject=subj[:120],
                        source="juan_gmail_live",
                        company=co_tag,
                        ts=email_ts,
                    )

            # Ingest up to 25 recent Sent messages to train CEO's real voice profile automatically
            if include_sent:
                for sent_box in ('"[Gmail]/Sent Mail"', '"[Gmail]/Enviados"', "Sent"):
                    try:
                        st_sel, s_sel_data = M.select(sent_box, readonly=True)
                        if st_sel == "OK":
                            suids = _fetch_recent_uids(M, s_sel_data, 25)
                            known_sent = comms_brain.existing_msg_ids([f"gmail-sent-uid-{u.decode()}" for u in suids]) if hasattr(comms_brain, "existing_msg_ids") else set()
                            for suid in reversed(suids):
                                stid = f"gmail-sent-uid-{suid.decode()}"
                                if stid in known_sent:
                                    continue
                                _, smsg_data = M.uid("fetch", suid, "(BODY.PEEK[])")
                                if not smsg_data or not smsg_data[0] or not isinstance(smsg_data[0], tuple):
                                    continue
                                smsg = email.message_from_bytes(smsg_data[0][1])
                                to_hdr = _decode_mime_words(smsg.get("To", ""))
                                sbody = ""
                                if smsg.is_multipart():
                                    for part in smsg.walk():
                                        if part.get_content_type() == "text/plain":
                                            p = part.get_payload(decode=True)
                                            if p:
                                                sbody = p.decode(part.get_content_charset() or "utf-8", errors="replace")
                                                break
                                else:
                                    p = smsg.get_payload(decode=True)
                                    if p:
                                        sbody = p.decode(smsg.get_content_charset() or "utf-8", errors="replace")
                                if sbody.strip():
                                    res_s = comms_brain.ingest(
                                        "gmail", "out_owner", to_hdr[:80], sbody.strip()[:600],
                                        msg_id=stid, auto_flag=False,
                                    )
                                    if not res_s.get("duplicate"):
                                        synced_sent_voice += 1
                            break
                    except Exception:
                        continue
            M.logout()
            if synced_sent_voice > 0:
                try:
                    comms_brain.learn(owner="jasmel")
                except Exception:
                    pass
        except Exception as e:
            errors.append(f"Gmail IMAP: {e}")

    if ical_url:
        try:
            from datetime import datetime, timedelta
            try:
                import ssrf_guard
            except ImportError:
                from server import ssrf_guard
            ics_bytes, _, _ = ssrf_guard.safe_fetch_bytes(
                ical_url,
                headers={"User-Agent": "LaJefatura-CalendarSync/2.0"},
                timeout=15,
                max_bytes=5 * 1024 * 1024,
                allowed_schemes=("https",),
            )
            ics_text = ics_bytes.decode("utf-8", errors="replace")
            today = datetime.now().date()
            win_start = (today - timedelta(days=7)).strftime("%Y-%m-%d")
            win_end = (today + timedelta(days=60)).strftime("%Y-%m-%d")
            existing_keys = {
                (str(e.get("date") or ""), str(e.get("time") or ""), str(e.get("title") or "").lower())
                for e in (knowledge_store.list_events() or [])
            }
            for block in ics_text.split("BEGIN:VEVENT")[1:]:
                s_m = re.search(r"SUMMARY[^:]*:(.+)", block)
                dt_m = re.search(r"DTSTART[^:]*:(\d{4})(\d{2})(\d{2})(?:T(\d{2})(\d{2}))?", block)
                if not (s_m and dt_m):
                    continue
                title = s_m.group(1).strip()
                d_str = f"{dt_m.group(1)}-{dt_m.group(2)}-{dt_m.group(3)}"
                if not (win_start <= d_str <= win_end):
                    continue
                t_str = f"{dt_m.group(4) or '09'}:{dt_m.group(5) or '00'}"
                key = (d_str, t_str, title.lower())
                if key in existing_keys:
                    continue
                existing_keys.add(key)
                co_tag = _infer_email_company("", title, "")
                knowledge_store.add_event(title, d_str, t_str, 30, co_tag, "Google Calendar (Live ICS)", "google_calendar_live")
                synced_events += 1
                if synced_events >= 40:
                    break
        except Exception as e:
            errors.append(f"Google Calendar ICS: {e}")

    new_status = "ok" if (synced_emails or synced_events or (addr and app_pw and not errors)) else ("error: " + "; ".join(errors) if errors else "waiting_credentials")
    if new_status == "ok":
        cfg["last_sync_ts"] = time.time()
    cfg["last_sync_status"] = new_status
    try:
        os.makedirs(os.path.dirname(SECRET_FILE), exist_ok=True)
        with open(SECRET_FILE, "w", encoding="utf-8") as f:
            json.dump(cfg, f, indent=2, ensure_ascii=False)
    except Exception:
        pass

    return {
        "ok": len(errors) == 0,
        "gmail_address": addr or "PENDIENTE_JUAN",
        "synced_emails": synced_emails,
        "synced_drafts": synced_drafts,
        "quarantined_noise": quarantined_noise,
        "synced_sent_voice": synced_sent_voice,
        "synced_calendar_events": synced_events,
        "errors": errors,
        "status": cfg["last_sync_status"],
    }


class SmtpAmbiguousError(RuntimeError):
    """Raised when SMTP submission failed after sendmail() started — outcome unknown, do NOT fall back."""
    submission_attempted = True


def _sendmail_strict(s, addr: str, rcpt: str, msg_str: str, label: str):
    try:
        s.sendmail(addr, [rcpt], msg_str)
    except Exception as exc:
        raise SmtpAmbiguousError(f"{label} sendmail uncertain outcome: {exc}") from exc


def send_provider_smtp(provider: str, to_addr: str, subject: str, body: str, manual_override: bool = False) -> str | None:
    """Send an email via Hotmail/Outlook (STARTTLS 587), Hostinger (SSL 465), or Yahoo (SSL 465)."""
    if not manual_override:
        try:
            import alerts_pause
            if alerts_pause.is_email_paused():
                return None
        except Exception:
            pass
    prov = _norm_provider(provider)
    if prov == "gmail":
        return send_gmail_smtp(to_addr, subject, body, manual_override=manual_override)
    accounts = _load_extra_accounts()
    cfg = accounts.get(prov) or {}
    addr = (cfg.get("email_address") or "").strip()
    pw = (cfg.get("password") or "").strip()
    if not (addr and pw):
        return None
    defaults = PROVIDER_DEFAULTS.get(prov, PROVIDER_DEFAULTS["hostinger"])
    smtp_host = cfg.get("smtp_host") or defaults["smtp_host"]
    smtp_port = int(cfg.get("smtp_port") or defaults["smtp_port"])
    m = re.search(r"([a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+)", to_addr or "")
    rcpt = m.group(1) if m else to_addr
    clean_subj = re.sub(r"[\r\n]+", " ", str(subject or "")).strip()
    clean_rcpt = re.sub(r"[\r\n]+", "", str(rcpt or "")).strip()
    msg = MIMEText(body, "plain", "utf-8")
    msg["Subject"] = clean_subj
    msg["From"] = addr
    msg["To"] = clean_rcpt
    ctx = ssl.create_default_context()
    if smtp_port == 587:
        with smtplib.SMTP(smtp_host, smtp_port, timeout=20) as s:
            s.starttls(context=ctx)
            s.login(addr, pw)
            _sendmail_strict(s, addr, rcpt, msg.as_string(), f"{prov}-smtp")
    else:
        with smtplib.SMTP_SSL(smtp_host, smtp_port, context=ctx, timeout=20) as s:
            s.login(addr, pw)
            _sendmail_strict(s, addr, rcpt, msg.as_string(), f"{prov}-smtp")
    return f"{prov}-smtp-{int(time.time() * 1000)}"


def send_gmail_smtp(to_addr: str, subject: str, body: str, manual_override: bool = False) -> str | None:
    """Sends an approved email directly from Juan's Gmail via SMTP SSL 465 if configured."""
    if not manual_override:
        try:
            import alerts_pause
            if alerts_pause.is_email_paused():
                return None
        except Exception:
            pass
    cfg = load_config()
    addr = cfg.get("gmail_address", "").strip()
    app_pw = cfg.get("app_password", "").replace(" ", "").strip()
    if not (addr and app_pw):
        return None
    m = re.search(r"([a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+)", to_addr or "")
    rcpt = m.group(1) if m else to_addr
    clean_subj = re.sub(r"[\r\n]+", " ", str(subject or "")).strip()
    clean_rcpt = re.sub(r"[\r\n]+", "", str(rcpt or "")).strip()
    msg = MIMEText(body, "plain", "utf-8")
    msg["Subject"] = clean_subj
    msg["From"] = f"{re.sub(r'[\r\n]+', ' ', str(cfg.get('account_owner', 'Owner'))).strip()} <{addr}>"
    msg["To"] = clean_rcpt
    ctx = ssl.create_default_context()
    with smtplib.SMTP_SSL("smtp.gmail.com", 465, context=ctx, timeout=20) as s:
        s.login(addr, app_pw)
        _sendmail_strict(s, addr, rcpt, msg.as_string(), "gmail-smtp")
    return f"gmail-smtp-{int(time.time() * 1000)}"


def _fmt_ts(ts) -> str:
    if not ts:
        return "Nunca"
    try:
        return time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(float(ts)))
    except Exception:
        return "Nunca"


def _load_extra_accounts() -> dict:
    base = {
        "hotmail": {"email_address": "", "password": "", "imap_host": "outlook.office365.com", "imap_port": 993, "smtp_host": "smtp.office365.com", "smtp_port": 587, "connected": False, "last_sync_ts": 0, "last_sync_status": "not_configured"},
        "hostinger": {"email_address": "", "password": "", "imap_host": "imap.hostinger.com", "imap_port": 993, "smtp_host": "smtp.hostinger.com", "smtp_port": 465, "connected": False, "last_sync_ts": 0, "last_sync_status": "not_configured"},
        "yahoo": {"email_address": "", "password": "", "imap_host": "imap.mail.yahoo.com", "imap_port": 993, "smtp_host": "smtp.mail.yahoo.com", "smtp_port": 465, "connected": False, "last_sync_ts": 0, "last_sync_status": "not_configured"},
    }
    if os.path.isfile(EXTRA_ACCOUNTS_FILE):
        try:
            saved = json.load(open(EXTRA_ACCOUNTS_FILE, encoding="utf-8"))
            for p, d in saved.items():
                if p in base and isinstance(d, dict):
                    base[p].update(d)
        except Exception:
            pass
    return base


def _save_extra_accounts(accounts: dict):
    os.makedirs(os.path.dirname(EXTRA_ACCOUNTS_FILE), exist_ok=True)
    with open(EXTRA_ACCOUNTS_FILE, "w", encoding="utf-8") as f:
        json.dump(accounts, f, indent=2, ensure_ascii=False)


def _norm_provider(p: str) -> str:
    low = (p or "gmail").strip().lower()
    if low in ("outlook", "live", "hotmail", "microsoft", "office365"):
        return "hotmail"
    if low in ("hostinger", "titan"):
        return "hostinger"
    if low in ("yahoo", "ymail", "yahoo.com"):
        return "yahoo"
    return "gmail"


def _sync_imap_mailbox(provider: str, addr: str, pw: str, imap_host: str, imap_port: int = 993, limit: int = 15, timeout: int = 10) -> dict:
    synced_emails = 0
    synced_drafts = 0
    quarantined_noise = 0
    errors = []
    try:
        M = imaplib.IMAP4_SSL(imap_host, int(imap_port or 993), timeout=timeout)
        M.login(addr, pw)
        # CRITICAL: readonly=True (IMAP EXAMINE) + BODY.PEEK[] so external mail inbox unread status is NEVER altered
        _, sel_data = M.select("INBOX", readonly=True)
        uids = _fetch_recent_uids(M, sel_data, limit)
        prefix = "gmail-juan-uid" if provider == "gmail" else f"{provider}-uid"
        known = comms_brain.existing_msg_ids([f"{prefix}-{u.decode()}" for u in uids]) if hasattr(comms_brain, "existing_msg_ids") else set()
        for uid in reversed(uids):
            tid = f"{prefix}-{uid.decode()}"
            if tid in known:
                continue
            typ, msg_data = M.uid("fetch", uid, "(BODY.PEEK[])")
            if not msg_data or not msg_data[0] or not isinstance(msg_data[0], tuple):
                continue
            msg = email.message_from_bytes(msg_data[0][1])
            subj = _decode_mime_words(msg.get("Subject", "(Sin asunto)"))
            sender = _decode_mime_words(msg.get("From", ""))
            body_txt = _extract_email_body_text(msg)
            email_ts = _parse_email_date_ts(msg)
            snippet = clean_email_preview(body_txt or subj, max_len=280) or subj[:200]
            triage = classify_email_gatekeeper(sender, subj, body_txt)
            co_tag = _infer_email_company(sender, subj, snippet)
            is_human = triage == "vip_human"
            ing = comms_brain.ingest(provider, "in", sender[:80], f"Asunto: {subj} | {snippet}", msg_id=tid, thread_id=tid, auto_flag=is_human)
            if not ing.get("duplicate"):
                synced_emails += 1
                if is_human:
                    dr = comms_brain.create_draft(tid, channel=provider, tenant="default")
                    if dr.get("ok"):
                        synced_drafts += 1
                else:
                    quarantined_noise += 1
                src_tag = "juan_gmail_live" if provider == "gmail" else f"{provider}_live"
                knowledge_store.add_email_summary(snippet[:260], sender=sender[:80], subject=subj[:120], source=src_tag, company=co_tag, ts=email_ts)
        M.logout()
    except Exception as e:
        errors.append(f"{provider.title()} IMAP ({imap_host}): {e}")
    return {"synced_emails": synced_emails, "synced_drafts": synced_drafts, "quarantined_noise": quarantined_noise, "errors": errors}


def sync_extra_email_providers(limit: int = 15, force_auth_retry: bool = False, timeout: int = 10) -> dict:
    accounts = _load_extra_accounts()
    out = {}
    changed = False
    for prov, cfg in accounts.items():
        if cfg.get("forwarding_to_gmail"):
            prev_ok = cfg.get("last_success_ts")
            out[prov] = {
                "connected": True,
                "forwarding_to_gmail": True,
                "is_live_poll": False,
                "email_address": (cfg.get("email_address") or "").strip(),
                "synced_emails": 0,
                "errors": [],
                "status": "forwarding_configured",
                "last_success_ts": prev_ok,
                "last_sync_ts": prev_ok,
                "last_sync_human": _fmt_ts(prev_ok) if prev_ok else "Sin poll directo",
            }
            continue
        addr = (cfg.get("email_address") or "").strip()
        pw = (cfg.get("password") or "").strip()
        if not (addr and pw):
            out[prov] = {"connected": False, "status": "not_configured"}
            continue
        # Avoid hammering Microsoft IMAP every 60s once Basic Auth is known to be disabled
        last_stat_low = str(cfg.get("last_sync_status") or "").lower()
        last_ts = float(cfg.get("last_sync_ts") or 0)
        if not force_auth_retry and prov == "hotmail" and "basic authentication is disabled" in last_stat_low and (time.time() - last_ts) < 3600:
            out[prov] = {
                "connected": False,
                "auth_blocked": True,
                "email_address": addr,
                "synced_emails": 0,
                "errors": [str(cfg.get("last_sync_status") or "")],
                "status": str(cfg.get("last_sync_status") or ""),
                "last_sync_ts": last_ts,
                "last_sync_human": _fmt_ts(last_ts),
            }
            continue
        defaults = PROVIDER_DEFAULTS.get(prov, PROVIDER_DEFAULTS["hostinger"])
        res = _sync_imap_mailbox(
            prov,
            addr,
            pw,
            cfg.get("imap_host") or defaults["imap_host"],
            int(cfg.get("imap_port") or defaults["imap_port"]),
            limit=limit,
            timeout=timeout,
        )
        now_att = time.time()
        cfg["last_attempt_ts"] = now_att
        poll_ok = len(res["errors"]) == 0
        cfg["connected"] = poll_ok
        prev_success = cfg.get("last_success_ts", cfg.get("last_sync_ts"))
        if poll_ok:
            cfg["last_success_ts"] = now_att
            cfg["last_sync_ts"] = now_att
            cfg["last_sync_status"] = "ok"
        else:
            cfg["last_sync_ts"] = prev_success
            cfg["last_sync_status"] = "error: " + "; ".join(res["errors"])
        changed = True
        out[prov] = {
            "connected": poll_ok,
            "is_live_poll": True,
            "email_address": addr,
            "synced_emails": res["synced_emails"],
            "errors": res["errors"],
            "status": cfg["last_sync_status"],
            "last_attempt_ts": now_att,
            "last_success_ts": cfg.get("last_success_ts", prev_success),
            "last_sync_ts": cfg.get("last_sync_ts"),
            "last_sync_human": _fmt_ts(cfg.get("last_sync_ts")) if cfg.get("last_sync_ts") else "Nunca",
        }
    if changed:
        _save_extra_accounts(accounts)
    return out


def save_provider_account(
    provider: str,
    email_address: str = "",
    password: str = "",
    imap_host: str = "",
    smtp_host: str = "",
    calendar_ical_url: str = "",
    forwarding_to_gmail: bool | None = None,
) -> dict:
    prov = _norm_provider(provider)
    addr = (email_address or "").strip()
    pw = (password or "").strip()
    if prov == "gmail":
        patch = {}
        if addr:
            patch["gmail_address"] = addr
        if pw:
            patch["app_password"] = pw
        if calendar_ical_url is not None and str(calendar_ical_url).strip():
            patch["calendar_ical_url"] = str(calendar_ical_url).strip()
        save_config(patch)
        sync_res = sync_gmail_and_calendar(limit=10)
        return {"ok": sync_res.get("ok", True), "provider": "gmail", "sync": sync_res, "providers": list_email_providers_status()}

    accounts = _load_extra_accounts()
    defaults = PROVIDER_DEFAULTS[prov]
    cur = accounts.get(prov, {})
    if addr:
        cur["email_address"] = addr
    if pw:
        cur["password"] = pw
    if forwarding_to_gmail is not None:
        cur["forwarding_to_gmail"] = bool(forwarding_to_gmail)
        if forwarding_to_gmail:
            cur["connected"] = True
            cur["last_sync_ts"] = time.time()
            cur["last_sync_status"] = "ok (forwarding_to_gmail)"
    cur["imap_host"] = (imap_host or "").strip() or cur.get("imap_host") or defaults["imap_host"]
    cur["smtp_host"] = (smtp_host or "").strip() or cur.get("smtp_host") or defaults["smtp_host"]
    cur["imap_port"] = int(cur.get("imap_port") or defaults["imap_port"])
    cur["smtp_port"] = int(cur.get("smtp_port") or defaults["smtp_port"])
    accounts[prov] = cur
    _save_extra_accounts(accounts)
    if cur.get("forwarding_to_gmail"):
        return {"ok": True, "provider": prov, "forwarding_to_gmail": True, "providers": list_email_providers_status()}
    sync_all = sync_extra_email_providers(limit=15, force_auth_retry=True)
    res_p = sync_all.get(prov, {})
    return {"ok": bool(res_p.get("connected")), "provider": prov, "sync": res_p, "providers": list_email_providers_status()}


def list_email_providers_status() -> dict:
    g_cfg = load_config()
    has_g_app = bool(g_cfg.get("gmail_address") and g_cfg.get("app_password"))
    has_g_oauth = bool(g_cfg.get("client_id") and g_cfg.get("refresh_token"))
    has_ical = bool(g_cfg.get("calendar_ical_url"))
    extra = _load_extra_accounts()
    hm = extra.get("hotmail", {})
    hs = extra.get("hostinger", {})
    yh = extra.get("yahoo", {})
    hm_stat = "ok (forwarding_to_gmail)" if hm.get("forwarding_to_gmail") else (hm.get("last_sync_status") or "not_configured")
    hm_err = (not hm.get("forwarding_to_gmail")) and any(w in hm_stat.lower() for w in ("error", "disabled", "auth"))
    hs_stat = hs.get("last_sync_status") or "not_configured"
    hs_err = any(w in hs_stat.lower() for w in ("error", "failed"))
    yh_stat = yh.get("last_sync_status") or "not_configured"
    yh_err = any(w in yh_stat.lower() for w in ("error", "failed"))
    return {
        "ok": True,
        "realtime_loop_active": _SYNC_LOOP_STARTED,
        "calendar_connected": has_ical or has_g_oauth,
        "calendar_method": "ical_feed" if has_ical else ("oauth2" if has_g_oauth else "pending_ical_url"),
        "last_sync_ts": g_cfg.get("last_sync_ts") or 0,
        "last_sync_human": _fmt_ts(g_cfg.get("last_sync_ts") or 0),
        "providers": {
            "gmail": {
                "connected": has_g_app or has_g_oauth,
                "email_address": g_cfg.get("gmail_address") or "PENDIENTE",
                "method": "app_password_imap_smtp" if has_g_app else ("oauth2" if has_g_oauth else "not_configured"),
                "imap_host": "imap.gmail.com",
                "has_password": bool(g_cfg.get("app_password")),
                "last_sync_ts": g_cfg.get("last_sync_ts") or 0,
                "last_sync_human": _fmt_ts(g_cfg.get("last_sync_ts") or 0),
                "last_sync_status": g_cfg.get("last_sync_status") or "waiting_credentials",
            },
            "hotmail": {
                "connected": bool(hm.get("forwarding_to_gmail") or (hm.get("connected") and not hm_err)),
                "auth_blocked": bool(hm_err),
                "forwarding_to_gmail": bool(hm.get("forwarding_to_gmail")),
                "email_address": hm.get("email_address") or "",
                "imap_host": hm.get("imap_host") or "outlook.office365.com",
                "has_password": bool(hm.get("password")),
                "last_sync_ts": hm.get("last_sync_ts") or 0,
                "last_sync_human": _fmt_ts(hm.get("last_sync_ts") or 0),
                "last_sync_status": hm_stat,
            },
            "hostinger": {
                "connected": bool((hs.get("connected") or (hs.get("email_address") and hs.get("password"))) and not hs_err),
                "auth_blocked": bool(hs_err),
                "email_address": hs.get("email_address") or "",
                "imap_host": hs.get("imap_host") or "imap.hostinger.com",
                "has_password": bool(hs.get("password")),
                "last_sync_ts": hs.get("last_sync_ts") or 0,
                "last_sync_human": _fmt_ts(hs.get("last_sync_ts") or 0),
                "last_sync_status": hs_stat,
            },
            "yahoo": {
                "connected": bool((yh.get("connected") or (yh.get("email_address") and yh.get("password"))) and not yh_err),
                "auth_blocked": bool(yh_err),
                "email_address": yh.get("email_address") or "",
                "imap_host": yh.get("imap_host") or "imap.mail.yahoo.com",
                "has_password": bool(yh.get("password")),
                "last_sync_ts": yh.get("last_sync_ts") or 0,
                "last_sync_human": _fmt_ts(yh.get("last_sync_ts") or 0),
                "last_sync_status": yh_stat,
            },
        },
    }


def start_realtime_sync_loop(interval_sec: int = 60, sync_fn=None):
    global _SYNC_LOOP_STARTED
    with _SYNC_LOOP_LOCK:
        if _SYNC_LOOP_STARTED:
            return
        _SYNC_LOOP_STARTED = True

    def _loop():
        time.sleep(5)
        while True:
            try:
                if callable(sync_fn):
                    sync_fn()
                else:
                    cfg = load_config()
                    if (cfg.get("gmail_address") and cfg.get("app_password")) or cfg.get("calendar_ical_url"):
                        sync_gmail_and_calendar(limit=25)
                    sync_extra_email_providers(limit=15)
            except Exception as e:
                print(f"[google-realtime-sync] warning: {e}", flush=True)
            time.sleep(interval_sec)

    threading.Thread(target=_loop, daemon=True, name="google-realtime-sync").start()


def get_status() -> dict:
    cfg = load_config()
    has_app_pw = bool(cfg.get("gmail_address") and cfg.get("app_password"))
    has_oauth = bool(cfg.get("client_id") and cfg.get("refresh_token"))
    has_ical = bool(cfg.get("calendar_ical_url"))
    prov_summary = list_email_providers_status()
    return {
        "ok": True,
        "account_owner": cfg.get("account_owner", "Juan (CEO)"),
        "gmail_address": cfg.get("gmail_address") or "PENDIENTE_JUAN",
        "gmail_connected": has_app_pw or has_oauth,
        "calendar_connected": has_ical or has_oauth,
        "method": "app_password_imap_smtp" if has_app_pw else ("oauth2" if has_oauth else "pending_juan_credentials"),
        "last_sync_ts": cfg.get("last_sync_ts") or 0,
        "last_sync_human": _fmt_ts(cfg.get("last_sync_ts") or 0),
        "last_sync_status": cfg.get("last_sync_status") or "waiting_credentials",
        "realtime_loop_active": _SYNC_LOOP_STARTED,
        "providers": prov_summary["providers"],
    }
