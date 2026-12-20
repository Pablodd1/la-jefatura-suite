"""Centralized outbound authorization & recipient verification for La Jefatura.

Single source of truth shared across:
- `server/ceo_action_brain.py` (`/api/ceo/chat`)
- `server/spark_followup_engine.py` (`/api/assistant/live_turn` & `/api/assistant/item_action`)
- `scripts/demo_server.py` (`/api/assistant/company_delegate`)

Core invariants (fail-closed):
1. Typographic quotes/apostrophes (`’`, `‘`, `“`, `”`, `«`, `»`) are normalized
   before evaluating negation, draft language, or send authorization.
2. Instruction header (`head`) and dictated/quoted body (`body`) are separated
   while tracking quote state so `:` inside quotes (e.g. `"send now: invoice"`)
   or after a phone number (`+12025550123: 10% off`) is handled accurately.
3. Body digits (e.g. order/invoice numbers) NEVER resolve or override recipients.
4. ALL candidate phone numbers in the header are collected; disagreement across
   typed numbers, directory phone, or classifier `to` blocks dispatch with ZERO
   provider calls (`conflict=True, needs_confirmation=True`).
5. Draft keywords, negation, or `draft_only=True` ALWAYS block dispatch; positive
   immediate-send phrases MUST appear un-negated in the unquoted instruction header.
6. Zero topic-based group routing (`new products` never picks a default group ID),
   zero cross-channel fallbacks, and zero default-chat substitutions.
"""
from __future__ import annotations

import re
import unicodedata


ALLOWED_CHANNELS = ("sms", "whatsapp", "telegram", "email", "call")


def _norm(s: str) -> str:
    txt = str(s or "")
    # Normalize typographic apostrophes & quotes before accent folding
    txt = txt.replace("\u2019", "'").replace("\u2018", "'").replace("\u02bc", "'").replace("`", "'")
    txt = txt.replace("\u201c", '"').replace("\u201d", '"').replace("\u00ab", '"').replace("\u00bb", '"')
    txt = unicodedata.normalize("NFKD", txt)
    txt = "".join(ch for ch in txt if not unicodedata.combining(ch))
    return txt.lower().strip()


def _is_clock_colon(txt: str, pos: int) -> bool:
    """Return True only when `:` sits inside a standalone clock token like `10:30` or `9:05pm`."""
    if pos <= 0 or pos + 2 >= len(txt):
        return False
    # Must match `(?<![\d\-+])(\d{1,2}):([0-5]\d)(?![\d])`
    h_start = pos - 1
    if not txt[h_start].isdigit():
        return False
    if h_start > 0 and txt[h_start - 1].isdigit():
        h_start -= 1
    # Reject if preceded by more digits, `-`, or `+` (e.g. phone number `555-0123:10`)
    if h_start > 0 and (txt[h_start - 1].isdigit() or txt[h_start - 1] in ("-", "+")):
        return False
    hh = txt[h_start:pos]
    mm = txt[pos + 1:pos + 3]
    if not (hh.isdigit() and 0 <= int(hh) <= 23 and mm.isdigit() and 0 <= int(mm) <= 59):
        return False
    if pos + 3 < len(txt) and txt[pos + 3].isdigit():
        return False
    return True


def split_instruction_and_body(raw_msg: str) -> tuple[str, str]:
    """Split a command into `(instruction_head, body)` tracking quotes and clock tokens.

    - Quotes (`"..."`, `“...”`, `«...»`, and word-bounded `'...'`) inside `head`
      are removed from `instruction_head` so quoted text never authorizes sends,
      alters channels, or injects phone numbers.
    - When no unquoted `:` delimiter exists, a quoted segment after `saying` /
      `diciendo` (or any double-quoted span) is extracted as `body`.
    """
    txt = str(raw_msg or "").strip()
    if not txt:
        return "", ""
    # Normalize curly quotes for accurate quote-boundary scanning while keeping verbatim slice
    scan = txt.replace("\u201c", '"').replace("\u201d", '"').replace("\u00ab", '"').replace("\u00bb", '"')
    in_dq = False
    in_sq = False
    split_idx = -1
    for i, ch in enumerate(scan):
        if ch == '"' and not in_sq:
            in_dq = not in_dq
            continue
        if ch in ("'", "\u2019", "\u2018") and not in_dq:
            prev_alnum = i > 0 and scan[i - 1].isalnum()
            next_alnum = i + 1 < len(scan) and scan[i + 1].isalnum()
            if prev_alnum and next_alnum:
                # Word-internal apostrophe like `don't` / `can't` — never toggle quote state
                continue
            in_sq = not in_sq
            continue
        if ch == ":" and not in_dq and not in_sq:
            # Skip URL schemes like http:// or https://
            if i + 2 < len(scan) and scan[i + 1:i + 3] == "//":
                continue
            # Skip standalone clock tokens like `10:30`
            if _is_clock_colon(scan, i):
                continue
            split_idx = i
            break

    if split_idx >= 0:
        head_raw = txt[:split_idx].strip()
        body_raw = txt[split_idx + 1:].strip()
    else:
        head_raw = txt
        body_raw = ""
        # Extract first double-quoted / guillemet span as dictated body if present
        qm = re.search(r'"([^"]+)"|“([^”]+)”|«([^»]+)»', txt)
        if qm:
            body_raw = (qm.group(1) or qm.group(2) or qm.group(3) or "").strip()
        else:
            sm = re.search(r"\b(?:saying|diciendo)\s+(.+)$", txt, re.I)
            if sm:
                body_raw = sm.group(1).strip().strip('"“”«»\'')
                head_raw = txt[:sm.start()].strip()

    # Strip quoted spans from `head_raw` so dictated content never triggers authorization
    head_clean = re.sub(r'"[^"]*"|“[^”]*”|«[^»]*»', " ", head_raw)
    head_clean = re.sub(r"(?:^|\s)'[^']{2,}'(?=\s|$|[,.!?])", " ", head_clean)
    head_clean = re.sub(r"\u2019", "'", head_clean).replace("\u2018", "'")
    head_clean = re.sub(r"\s+", " ", head_clean).strip()
    return head_clean, body_raw


def normalize_destination(raw: str, channel: str = "sms") -> str:
    """Normalize a full phone number, `@handle`, Telegram chat ID, or email address.

    Strictly rejects strings containing extraneous labels like `Order 2025550142`
    or mixed prose so order/invoice IDs can never masquerade as destinations.
    """
    val = str(raw or "").strip()
    if not val:
        return ""
    ch = str(channel or "").strip().lower()
    if ch == "email":
        return val.lower() if re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", val) else ""
    if val.startswith("@"):
        return val if re.match(r"^@[A-Za-z0-9_]{3,64}$", val) else ""
    # Telegram numeric chat IDs may be negative (`-100...`)
    if ch == "telegram" and re.match(r"^-?\d{6,15}$", val):
        return val
    # Reject arbitrary words/labels before or after phone digits
    if not re.match(r"^\+?[\d\s\-().]{7,22}$", val):
        return ""
    digits = re.sub(r"[^\d+]", "", val)
    if digits.count("+") > 1 or ("+" in digits and not digits.startswith("+")):
        return ""
    only_d = re.sub(r"\D", "", digits)
    if len(only_d) < 7 or len(only_d) > 15:
        return ""
    if not digits.startswith("+"):
        digits = "+1" + only_d if len(only_d) == 10 else "+" + only_d
    return digits


def _phones_match(a: str, b: str) -> bool:
    da = re.sub(r"\D", "", str(a or ""))
    db = re.sub(r"\D", "", str(b or ""))
    if not da or not db:
        return str(a or "").strip().lower() == str(b or "").strip().lower()
    if da == db:
        return True
    if len(da) == 11 and da.startswith("1") and da[1:] == db:
        return True
    if len(db) == 11 and db.startswith("1") and db[1:] == da:
        return True
    return False


def extract_explicit_phones_from_head(head: str) -> list[str]:
    """Collect ALL distinct candidate phone numbers strictly from the unquoted header."""
    src = str(head or "")
    found: list[str] = []
    for m in re.finditer(
        r"(?<![A-Za-z0-9])(\+\d[\d\s\-().]{6,18}\d|\(\d{3}\)\s*\d{3}[\s\-]\d{4}|\d{3}[\s\-]\d{3}[\s\-]\d{4}|\b\d{10,15}\b)(?![A-Za-z0-9])",
        src,
    ):
        prefix = _norm(src[max(0, m.start() - 20):m.start()])
        if re.search(r"\b(order|orden|invoice|factura|pedido|ref|referencia|ticket|folio|id|cotizacion|quote)\s*#?\s*$", prefix):
            continue
        norm_p = normalize_destination(m.group(1), channel="sms")
        if norm_p and not any(_phones_match(norm_p, ex) for ex in found):
            found.append(norm_p)
    return found


def extract_explicit_phone_from_head(head: str) -> str:
    """Return a single unambiguous phone from the unquoted header, or `''` if 0 or >1 found."""
    cands = extract_explicit_phones_from_head(head)
    return cands[0] if len(cands) == 1 else ""


def is_explicit_group_request(head: str) -> bool:
    """Return True only when the instruction header explicitly addresses a group.

    Topic words like `new products` / `nuevos productos` NEVER select a group ID.
    """
    h_low = _norm(head)
    return bool(
        re.search(
            r"\b(al\s+grupo|to\s+the\s+group|to\s+everyone|a\s+todos|al\s+equipo|"
            r"to\s+the\s+team|team\s+group|grupo\s+general)\b",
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
    r"do\s+not\s+send|don'?t\s+send|dont\s+send|never\s+send|"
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
    """Fail-closed outbound authorization check on the unquoted instruction header."""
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
    """Return one unified authorization decision for a chat/voice text instruction."""
    head, body = split_instruction_and_body(raw_msg)
    channel = resolve_explicit_channel(head, classified_channel=classified_channel, default=default_channel)
    explicit_cands = extract_explicit_phones_from_head(head)
    allow_send, auth_reason = evaluate_send_authorization(head, draft_only_flag=draft_only_flag)

    if len(explicit_cands) > 1:
        return {
            "ok": False,
            "conflict": True,
            "needs_confirmation": True,
            "allow_send": False,
            "is_draft": True,
            "auth_reason": "multiple_candidate_phones_in_header",
            "channel": channel,
            "to": "",
            "candidates": explicit_cands,
            "head": head,
            "body": body,
            "is_group": False,
            "error": f"Detecté múltiples números en la instrucción ({', '.join(explicit_cands)}). Confirma exactamente a cuál enviar.",
        }

    explicit_phone = explicit_cands[0] if explicit_cands else ""
    ci = dict(contact_info or {})
    ci_source = str(ci.get("source") or "").strip().lower()
    is_dir_resolved = bool(ci.get("resolved")) or (ci_source not in ("", "unresolved"))
    dir_phone = ""
    if is_dir_resolved and ci.get("phone"):
        dir_phone = normalize_destination(str(ci.get("phone")), channel=channel)
    llm_to = normalize_destination(classified_to, channel=channel)
    is_group = (channel == "telegram") and (not explicit_phone) and (not dir_phone) and is_explicit_group_request(head)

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

    resolved_to = explicit_phone or dir_phone or ("8897658040" if (is_group and channel == "telegram") else "")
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
    if not ch or ch not in ALLOWED_CHANNELS:
        return {"ok": False, "http_code": 400, "error": f"unsupported_or_missing_channel:{ch}", "summary": f"Debes indicar un canal explícito válido ({', '.join(ALLOWED_CHANNELS)})."}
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
