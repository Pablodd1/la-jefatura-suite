"""Centralized outbound authorization & recipient verification for La Jefatura.

Single source of truth shared across:
- `server/ceo_action_brain.py` (`/api/ceo/chat`)
- `server/spark_followup_engine.py` (`/api/assistant/live_turn` & `/api/assistant/item_action`)
- `scripts/demo_server.py` (`/api/assistant/company_delegate`)

Core invariants (fail-closed):
1. Instruction header (`head`) and dictated/quoted body (`body`) are separated
   before reading recipient phone numbers, channel names, group directives, or
   immediate-send authorization phrases.
2. Body digits (e.g. order/invoice numbers) NEVER resolve or override recipients.
3. Conflicting destinations (typed phone vs directory phone vs classifier `to`)
   block dispatch and ask for confirmation with ZERO provider calls.
4. Draft keywords, negation, or `draft_only=True` ALWAYS block dispatch; positive
   immediate-send phrases MUST appear un-negated in the instruction header.
5. Zero cross-channel fallbacks and zero default-chat substitutions on blank
   recipient contacts.
"""
from __future__ import annotations

import re
import unicodedata


ALLOWED_CHANNELS = ("sms", "whatsapp", "telegram", "email", "call")


def _norm(s: str) -> str:
    txt = unicodedata.normalize("NFKD", str(s or ""))
    txt = "".join(ch for ch in txt if not unicodedata.combining(ch))
    return txt.lower().strip()


def split_instruction_and_body(raw_msg: str) -> tuple[str, str]:
    """Split a command into `(instruction_head, body)` without breaking timestamps (`10:30`).

    Quoted text inside the header (`"..."`, `“...”`, `«...»`) is stripped from
    `instruction_head` so dictated/quoted words never authorize sends, change
    channels, or inject phone numbers.
    """
    txt = str(raw_msg or "").strip()
    if not txt:
        return "", ""
    split_idx = -1
    for m in re.finditer(r":", txt):
        pos = m.start()
        # Skip HH:MM timestamps (digit before and two digits after `:`)
        if pos > 0 and pos + 2 < len(txt) and txt[pos - 1].isdigit() and txt[pos + 1:pos + 3].isdigit():
            continue
        # Skip URL schemes like http:// or https://
        if pos + 2 < len(txt) and txt[pos + 1:pos + 3] == "//":
            continue
        split_idx = pos
        break
    if split_idx >= 0:
        head_raw = txt[:split_idx].strip()
        body_raw = txt[split_idx + 1:].strip()
    else:
        head_raw = txt
        body_raw = ""
    # Strip quoted segments from instruction_head so quoted commands never trigger dispatch
    head_clean = re.sub(r'"[^"]*"|“[^”]*”|«[^»]*»', " ", head_raw)
    head_clean = re.sub(r"(?:^|\s)'[^']{2,}'(?=\s|$|[,.!?])", " ", head_clean)
    head_clean = re.sub(r"\s+", " ", head_clean).strip()
    return head_clean, body_raw


def normalize_destination(raw: str, channel: str = "sms") -> str:
    """Normalize a phone number, `@handle`, Telegram chat ID, or email address."""
    val = str(raw or "").strip()
    if not val:
        return ""
    ch = str(channel or "").strip().lower()
    if ch == "email":
        return val.lower() if re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", val) else ""
    if val.startswith("@"):
        return val if len(val) >= 3 else ""
    # Telegram numeric chat IDs may be negative (`-100...`)
    if ch == "telegram" and re.match(r"^-?\d{6,15}$", val):
        return val
    digits = re.sub(r"[^\d+]", "", val)
    only_d = re.sub(r"\D", "", digits)
    if len(only_d) < 7 or len(only_d) > 15:
        return ""
    if not digits.startswith("+"):
        if len(only_d) == 10:
            digits = "+1" + only_d
        else:
            digits = "+" + only_d
    return digits


def _phones_match(a: str, b: str) -> bool:
    da = re.sub(r"\D", "", str(a or ""))
    db = re.sub(r"\D", "", str(b or ""))
    if not da or not db:
        return str(a or "").strip().lower() == str(b or "").strip().lower()
    if da == db:
        return True
    # Treat 10-digit US/CA number and 11-digit `1XXXXXXXXXX` as equivalent
    if len(da) == 11 and da.startswith("1") and da[1:] == db:
        return True
    if len(db) == 11 and db.startswith("1") and db[1:] == da:
        return True
    return False


def extract_explicit_phone_from_head(head: str) -> str:
    """Extract an explicit recipient phone strictly from the unquoted instruction header.

    Ignores numbers immediately preceded by order/invoice/ticket/reference labels.
    """
    src = str(head or "")
    for m in re.finditer(
        r"(?<![A-Za-z0-9])(\+\d[\d\s\-()]{6,17}\d|\(\d{3}\)\s*\d{3}[\s\-]\d{4}|\d{3}[\s\-]\d{3}[\s\-]\d{4}|\b\d{10,15}\b)(?![A-Za-z0-9])",
        src,
    ):
        prefix = _norm(src[max(0, m.start() - 18):m.start()])
        if re.search(r"\b(order|orden|invoice|factura|pedido|ref|referencia|ticket|folio|id|cotizacion|quote)\s*#?\s*$", prefix):
            continue
        norm_p = normalize_destination(m.group(1), channel="sms")
        if norm_p:
            return norm_p
    return ""


def is_explicit_group_request(head: str) -> bool:
    """Return True only when the instruction header explicitly addresses a group."""
    h_low = _norm(head)
    return bool(
        re.search(
            r"\b(al\s+grupo|to\s+the\s+group|to\s+everyone|a\s+todos|al\s+equipo|"
            r"to\s+the\s+team|team\s+group|grupo\s+general|nuevos\s+productos|new\s+products)\b",
            h_low,
        )
    )


def resolve_explicit_channel(head: str, classified_channel: str = "", default: str = "whatsapp") -> str:
    """Honor explicit channel requested in instruction header first, then classifier."""
    h_low = _norm(head)
    if re.search(r"\b(whatsapp|wa)\b", h_low):
        return "whatsapp"
    if re.search(r"\bsms\b", h_low):
        return "sms"
    if re.search(r"\btelegram\b", h_low):
        return "telegram"
    c_ch = str(classified_channel or "").strip().lower()
    if c_ch in ("sms", "whatsapp", "telegram"):
        return c_ch
    return default


_DRAFT_OR_NEGATION_RE = re.compile(
    r"\b("
    r"draft|drafts|borrador|borradores|prepara|preparar|prepare|redacta|redactar|"
    r"solo\s+guarda(?:r)?|save\s+only|sin\s+enviar|not\s+now|no\s+ahora|"
    r"no\s+envies|no\s+enviar|no\s+lo\s+envies|no\s+mandes|no\s+mandar|"
    r"do\s+not\s+send|don'?t\s+send|never\s+send|"
    r"await(?:ing)?\s+approval|pendiente\s+(?:de\s+)?aprobacion"
    r")\b",
    re.I,
)

_POSITIVE_SEND_RE = re.compile(
    r"\b("
    r"send\s+now|send\s+immediately|dispatch\s+now|"
    r"enviar\s+ahora|envia\s+ahora|envialo\s+ahora|enviala\s+ahora|"
    r"manda\s+ya|mandar\s+ya|mandalo\s+ya|manda\s+ahora|mandar\s+ahora|"
    r"envia\s+ya|enviar\s+ya|despacha\s+ahora|despachar\s+ahora"
    r")\b",
    re.I,
)


def evaluate_send_authorization(head: str, draft_only_flag: bool | None = None) -> tuple[bool, str]:
    """Fail-closed outbound authorization check on the unquoted instruction header.

    Returns `(allow_immediate_send, reason)`.
    """
    h_low = _norm(head)
    if draft_only_flag is True:
        return False, "draft_only_flag"
    if _DRAFT_OR_NEGATION_RE.search(h_low):
        return False, "draft_or_negation_in_header"
    if _POSITIVE_SEND_RE.search(h_low):
        return True, "explicit_send_now_in_header"
    return False, "no_positive_send_authorization"


def authorize_message_dispatch(
    raw_msg: str,
    *,
    classified_channel: str = "",
    classified_to: str = "",
    contact_info: dict | None = None,
    draft_only_flag: bool | None = None,
    default_channel: str = "telegram",
) -> dict:
    """Return one unified authorization decision for a chat/voice text instruction.

    Guarantees:
    - Body digits after `:` (or inside quotes) NEVER become a phone number.
    - Explicit typed phone vs directory contact phone vs classifier `to` conflicts
      block dispatch (`conflict=True, needs_confirmation=True, allow_send=False`).
    - Unresolved recipient with only an unverified classifier `to` blocks dispatch
      (`needs_confirmation=True`) rather than trusting an LLM-supplied number.
    - Group fallback requires explicit group language AND no phone/contact.
    - Draft wording, negation, or `draft_only=True` ALWAYS blocks dispatch.
    """
    head, body = split_instruction_and_body(raw_msg)
    channel = resolve_explicit_channel(head, classified_channel=classified_channel, default=default_channel)
    explicit_phone = extract_explicit_phone_from_head(head)
    ci = dict(contact_info or {})
    ci_source = str(ci.get("source") or "").strip().lower()
    is_dir_resolved = bool(ci.get("resolved")) or (ci_source not in ("", "unresolved"))
    dir_phone = ""
    if is_dir_resolved and ci.get("phone"):
        dir_phone = normalize_destination(str(ci.get("phone")), channel=channel)
    llm_to = normalize_destination(classified_to, channel=channel)
    is_group = (not explicit_phone) and (not dir_phone) and is_explicit_group_request(head)

    allow_send, auth_reason = evaluate_send_authorization(head, draft_only_flag=draft_only_flag)

    # Recipient conflict checks (zero provider calls on conflict or unverified LLM destination)
    if explicit_phone and llm_to and not _phones_match(explicit_phone, llm_to):
        return {
            "ok": False,
            "conflict": True,
            "needs_confirmation": True,
            "allow_send": False,
            "is_draft": True,
            "auth_reason": "recipient_conflict_typed_vs_classifier",
            "channel": channel,
            "to": "",
            "candidates": [explicit_phone, llm_to],
            "head": head,
            "body": body,
            "is_group": False,
            "error": f"Conflicto de destinatario: escribiste {explicit_phone}, pero el clasificador devolvió {llm_to}. Confirma a qué número enviar.",
        }
    if explicit_phone and dir_phone and not _phones_match(explicit_phone, dir_phone):
        return {
            "ok": False,
            "conflict": True,
            "needs_confirmation": True,
            "allow_send": False,
            "is_draft": True,
            "auth_reason": "recipient_conflict_typed_vs_directory",
            "channel": channel,
            "to": "",
            "candidates": [explicit_phone, dir_phone],
            "head": head,
            "body": body,
            "is_group": False,
            "error": f"Conflicto de destinatario: escribiste {explicit_phone}, pero el directorio tiene {dir_phone}. Confirma a qué número enviar.",
        }
    if (not explicit_phone) and dir_phone and llm_to and not _phones_match(dir_phone, llm_to):
        return {
            "ok": False,
            "conflict": True,
            "needs_confirmation": True,
            "allow_send": False,
            "is_draft": True,
            "auth_reason": "recipient_conflict_directory_vs_classifier",
            "channel": channel,
            "to": "",
            "candidates": [dir_phone, llm_to],
            "head": head,
            "body": body,
            "is_group": False,
            "error": f"Conflicto de destinatario: el directorio tiene {dir_phone}, pero el clasificador devolvió {llm_to}. Confirma a qué número enviar.",
        }
    if (not explicit_phone) and (not dir_phone) and llm_to and not is_group:
        return {
            "ok": False,
            "conflict": False,
            "needs_confirmation": True,
            "allow_send": False,
            "is_draft": True,
            "auth_reason": "unverified_classifier_destination",
            "channel": channel,
            "to": "",
            "candidates": [llm_to],
            "head": head,
            "body": body,
            "is_group": False,
            "error": f"No encontré ese contacto en tu directorio; el clasificador propuso {llm_to}. Confirma el número antes de enviar.",
        }

    resolved_to = explicit_phone or dir_phone or ("8897658040" if is_group else "")
    if not resolved_to:
        return {
            "ok": False,
            "conflict": False,
            "needs_contact_info": True,
            "needs_confirmation": False,
            "allow_send": False,
            "is_draft": True,
            "auth_reason": "missing_recipient",
            "channel": channel,
            "to": "",
            "candidates": [],
            "head": head,
            "body": body,
            "is_group": False,
            "error": "Falta un destinatario válido en tu directorio o instrucción.",
        }

    return {
        "ok": True,
        "conflict": False,
        "needs_confirmation": False,
        "needs_contact_info": False,
        "allow_send": allow_send,
        "is_draft": not allow_send,
        "auth_reason": auth_reason,
        "channel": channel,
        "to": resolved_to,
        "candidates": [resolved_to],
        "head": head,
        "body": body,
        "is_group": is_group,
        "error": "",
    }


def validate_delegation_request(channel: str, contact: str, message: str) -> dict:
    """Validate `/api/assistant/company_delegate` strictly before creating follow-ups or sending."""
    ch = str(channel or "").strip().lower()
    raw_contact = str(contact or "").strip()
    msg_txt = str(message or "").strip()
    if not msg_txt:
        return {"ok": False, "http_code": 400, "error": "empty_message", "summary": "Mensaje vacío; no se creó tarea ni se envió nada."}
    if ch not in ALLOWED_CHANNELS:
        return {"ok": False, "http_code": 400, "error": f"unsupported_channel:{ch}", "summary": f"Canal no soportado: {ch}. Usa whatsapp, telegram, sms, email o call."}
    norm_dest = normalize_destination(raw_contact, channel=ch)
    if not norm_dest:
        hint = "correo válido (@)" if ch == "email" else ("teléfono (+57/+1)" if ch in ("call", "sms", "whatsapp") else "chat ID o @usuario de Telegram")
        return {
            "ok": False,
            "http_code": 400,
            "error": "missing_or_invalid_recipient",
            "channel": ch,
            "summary": f"Falta un {hint} válido para delegar por {ch.upper()}. No se usó ningún canal ni destinatario alterno.",
        }
    return {"ok": True, "http_code": 200, "channel": ch, "destination": norm_dest, "message": msg_txt}
