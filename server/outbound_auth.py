"""Centralized outbound authorization & recipient verification for La Jefatura.

Single source of truth shared across:
- `server/ceo_action_brain.py` (`/api/ceo/chat`)
- `server/spark_followup_engine.py` (`/api/assistant/live_turn` & `/api/assistant/item_action`)
- `scripts/demo_server.py` (`/api/assistant/company_delegate`)

Core invariants (fail-closed):
1. Typographic quotes/apostrophes (`’`, `‘`, `“`, `”`, `«`, `»`) are normalized
   before evaluating negation, draft language, questions, or send authorization.
2. One quote-boundary scanner splits `instruction_head` vs verbatim `body` and
   strips ALL double-quoted and single-quoted dictated spans (while preserving
   word-internal apostrophes like `don't`) so quoted `"send now:"` or `'send now:'`
   text NEVER authorizes dispatch.
3. Questions (`?`, `¿`, `should I`, `can you`, `debo`, `puedes`), explicit refusals
   (`do not dispatch now`, `no quiero enviar ahora`), draft words, and negation
   ALWAYS block dispatch.
4. Signed Telegram chat IDs (e.g. `-1001234567890`) are preserved verbatim and NEVER
   mangled into phone numbers (`+1001234567890`).
5. Body digits never resolve/override recipients; >1 candidate phone blocks with
   `conflict=True, needs_confirmation=True`; zero topic-based group routing or
   cross-channel fallbacks.
"""
from __future__ import annotations

import re
import unicodedata


ALLOWED_CHANNELS = ("sms", "whatsapp", "telegram", "email", "call")


def _norm(s: str) -> str:
    txt = str(s or "")
    txt = txt.replace("\u2019", "'").replace("\u2018", "'").replace("\u02bc", "'").replace("`", "'")
    txt = txt.replace("\u201c", '"').replace("\u201d", '"').replace("\u00ab", '"').replace("\u00bb", '"')
    txt = unicodedata.normalize("NFKD", txt)
    txt = "".join(ch for ch in txt if not unicodedata.combining(ch))
    return txt.lower().strip()


def _is_clock_colon(txt: str, pos: int) -> bool:
    """Return True only when `:` sits inside a standalone clock token like `10:30`."""
    if pos <= 0 or pos + 2 >= len(txt):
        return False
    h_start = pos - 1
    if not txt[h_start].isdigit():
        return False
    if h_start > 0 and txt[h_start - 1].isdigit():
        h_start -= 1
    if h_start > 0 and (txt[h_start - 1].isdigit() or txt[h_start - 1] in ("-", "+")):
        return False
    hh = txt[h_start:pos]
    mm = txt[pos + 1:pos + 3]
    if not (hh.isdigit() and 0 <= int(hh) <= 23 and mm.isdigit() and 0 <= int(mm) <= 59):
        return False
    if pos + 3 < len(txt) and txt[pos + 3].isdigit():
        return False
    return True


def _find_quote_spans(txt: str) -> list[tuple[int, int]]:
    """Find balanced double-quoted and single-quoted spans, ignoring word-internal apostrophes."""
    scan = txt.replace("\u201c", '"').replace("\u201d", '"').replace("\u00ab", '"').replace("\u00bb", '"')
    spans: list[tuple[int, int]] = []
    i = 0
    n = len(scan)
    while i < n:
        ch = scan[i]
        if ch == '"':
            j = i + 1
            while j < n and scan[j] != '"':
                j += 1
            if j < n:
                spans.append((i, j + 1))
                i = j + 1
                continue
        elif ch in ("'", "\u2019", "\u2018"):
            prev_alnum = i > 0 and scan[i - 1].isalnum()
            next_alnum = i + 1 < n and scan[i + 1].isalnum()
            if not (prev_alnum and next_alnum):
                # Opening single quote — find matching closing non-word-internal single quote
                j = i + 1
                while j < n:
                    if scan[j] in ("'", "\u2019", "\u2018"):
                        p_a = j > 0 and scan[j - 1].isalnum()
                        n_a = j + 1 < n and scan[j + 1].isalnum()
                        if not (p_a and n_a):
                            break
                    j += 1
                if j < n and j > i + 1:
                    spans.append((i, j + 1))
                    i = j + 1
                    continue
        i += 1
    return spans


def _strip_spans(txt: str, spans: list[tuple[int, int]]) -> str:
    if not spans:
        return txt
    parts: list[str] = []
    cursor = 0
    for s, e in spans:
        if s > cursor:
            parts.append(txt[cursor:s])
        parts.append(" ")
        cursor = max(cursor, e)
    if cursor < len(txt):
        parts.append(txt[cursor:])
    return "".join(parts)


def split_instruction_and_body(raw_msg: str) -> tuple[str, str]:
    """Split `(instruction_head, body)` using unified quote boundaries and clock tokens."""
    txt = str(raw_msg or "").strip()
    if not txt:
        return "", ""
    spans = _find_quote_spans(txt)

    def _in_quote(idx: int) -> bool:
        return any(s <= idx < e for s, e in spans)

    # First check unquoted `saying` / `diciendo` introducing dictated text
    dict_match = None
    for m in re.finditer(r"\b(?:saying|diciendo)\b\s*[:\-]?\s*", txt, re.I):
        if not _in_quote(m.start()):
            dict_match = m
            break

    split_idx = -1
    for m in re.finditer(r":", txt):
        pos = m.start()
        if _in_quote(pos):
            continue
        if pos + 2 < len(txt) and txt[pos + 1:pos + 3] == "//":
            continue
        if _is_clock_colon(txt, pos):
            continue
        split_idx = pos
        break

    if dict_match and (split_idx < 0 or dict_match.start() <= split_idx):
        head_raw = txt[:dict_match.start()].strip()
        body_raw = txt[dict_match.end():].strip().strip('"“”«»\'’‘')
    elif split_idx >= 0:
        head_raw = txt[:split_idx].strip()
        body_raw = txt[split_idx + 1:].strip()
    elif spans:
        # Un-delimited quoted segment (e.g. `SMS to +1... 'send now: invoice estimate'`)
        head_raw = _strip_spans(txt, spans)
        first_s, first_e = spans[0]
        body_raw = txt[first_s + 1:first_e - 1].strip()
    else:
        head_raw = txt
        body_raw = ""

    # Strip any remaining quoted spans from `head_raw` using the exact same scanner
    head_spans = _find_quote_spans(head_raw)
    head_clean = _strip_spans(head_raw, head_spans)
    head_clean = head_clean.replace("\u2019", "'").replace("\u2018", "'")
    head_clean = re.sub(r"\s+", " ", head_clean).strip()
    return head_clean, body_raw


def normalize_destination(raw: str, channel: str = "sms") -> str:
    """Normalize destination while preserving signed Telegram chat IDs verbatim."""
    val = str(raw or "").strip()
    if not val:
        return ""
    ch = str(channel or "").strip().lower()
    if ch == "email":
        return val.lower() if re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", val) else ""
    if val.startswith("@"):
        return val if re.match(r"^@[A-Za-z0-9_]{3,64}$", val) else ""
    # Signed Telegram chat ID (e.g. `-1001234567890`) — preserve `-` verbatim!
    if re.match(r"^-\d{6,15}$", val):
        return val if ch == "telegram" else ""
    if ch == "telegram" and re.match(r"^\d{6,15}$", val):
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
    sa = str(a or "").strip()
    sb = str(b or "").strip()
    # Preserve sign distinction for Telegram chat IDs (`-100...` != `+100...`)
    if sa.startswith("-") or sb.startswith("-"):
        return sa == sb
    if sa.startswith("@") or sb.startswith("@"):
        return sa.lower() == sb.lower()
    da = re.sub(r"\D", "", sa)
    db = re.sub(r"\D", "", sb)
    if not da or not db:
        return sa.lower() == sb.lower()
    if da == db:
        return True
    if len(da) == 11 and da.startswith("1") and da[1:] == db:
        return True
    if len(db) == 11 and db.startswith("1") and db[1:] == da:
        return True
    return False


def extract_explicit_phones_from_head(head: str, channel: str = "sms") -> list[str]:
    """Collect ALL distinct candidate destinations strictly from the unquoted header.

    Preserves signed Telegram group IDs (`-1001234567890`) intact instead of
    stripping the leading `-` into a fake phone number (`+1001234567890`).
    """
    src = str(head or "")
    ch = str(channel or "sms").strip().lower()
    found: list[str] = []
    # Match signed negative Telegram IDs first so `-1001234567890` is never split into `1001234567890`!
    pattern = (
        r"(?<![A-Za-z0-9])("
        r"-\d{6,15}"
        r"|\+\d[\d\s\-().]{6,18}\d"
        r"|\(\d{3}\)\s*\d{3}[\s\-]\d{4}"
        r"|\d{3}[\s\-]\d{3}[\s\-]\d{4}"
        r"|\b\d{10,15}\b"
        r")(?![A-Za-z0-9])"
    )
    for m in re.finditer(pattern, src):
        tok = m.group(1)
        prefix = _norm(src[max(0, m.start() - 20):m.start()])
        if re.search(r"\b(order|orden|invoice|factura|pedido|ref|referencia|ticket|folio|id|cotizacion|quote)\s*#?\s*$", prefix):
            continue
        if tok.startswith("-"):
            if ch == "telegram":
                if not any(_phones_match(tok, ex) for ex in found):
                    found.append(tok)
            else:
                # Preserve ambiguous signed ID marker so non-Telegram route refuses rather than mangling
                if tok not in found:
                    found.append(tok)
            continue
        norm_p = normalize_destination(tok, channel=ch)
        if norm_p and not any(_phones_match(norm_p, ex) for ex in found):
            found.append(norm_p)
    return found


def extract_explicit_phone_from_head(head: str, channel: str = "sms") -> str:
    """Return a single unambiguous destination from the unquoted header, or `''`."""
    cands = extract_explicit_phones_from_head(head, channel=channel)
    return cands[0] if len(cands) == 1 else ""


def is_explicit_group_request(head: str) -> bool:
    """Return True only when the instruction header explicitly addresses a group."""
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
    r"no\s+despaches?|no\s+despachar|no\s+quiero\s+(?:enviar|mandar|despachar)|"
    r"no\s+deseo\s+(?:enviar|mandar|despachar)|antes\s+de\s+enviar|"
    r"do\s+not\s+(?:send|dispatch|text|message)|don'?t\s+(?:send|dispatch|text|message)|"
    r"dont\s+(?:send|dispatch|text|message)|never\s+(?:send|dispatch|text|message)|"
    r"cancel|cancelar|hold\s+off|wait\b|espera\b|"
    r"await(?:ing)?\s+approval|pendiente\s+(?:de\s+)?aprobacion"
    r")\b",
    re.I,
)

# Catch general nearby negation before any send/dispatch verb (e.g. `no quiero que envies`, `please not dispatch now`)
_GENERAL_NEG_SEND_RE = re.compile(
    r"\b(?:no|not|never|nunca|jamas|neither|ni)\b(?:\s+[a-z0-9']+){0,4}\s+\b(?:send|dispatch|text|message|envi\w*|mand\w*|despach\w*)\b",
    re.I,
)

_QUESTION_START_RE = re.compile(
    r"^(?:should\s+i|can\s+(?:i|you)|could\s+(?:i|you)|would\s+(?:i|you)|will\s+you|did\s+you|do\s+you|"
    r"debo|deberia|puedo|puedes|podrias|quisieras|quieres\s+que)\b",
    re.I,
)

_POSITIVE_SEND_RE = re.compile(
    r"\b("
    r"send\s+now|send\s+immediately|dispatch\s+now|dispatch\s+immediately|"
    r"enviar\s+ahora|envia\s+ahora|envialo\s+ahora|enviala\s+ahora|"
    r"manda\s+ya|mandar\s+ya|mandalo\s+ya|manda\s+ahora|mandar\s+ahora|"
    r"envia\s+ya|enviar\s+ya|despacha\s+ahora|despachar\s+ahora"
    r")\b",
    re.I,
)


def evaluate_send_authorization(head: str, draft_only_flag: bool | None = None) -> tuple[bool, str]:
    """Fail-closed outbound authorization check on the unquoted instruction header."""
    h_raw = str(head or "").strip()
    h_low = _norm(h_raw)
    if draft_only_flag is True:
        return False, "draft_only_flag"
    if "?" in h_raw or "¿" in h_raw or _QUESTION_START_RE.search(h_low):
        return False, "question_not_authorization"
    if _DRAFT_OR_NEGATION_RE.search(h_low) or _GENERAL_NEG_SEND_RE.search(h_low):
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
    explicit_cands = extract_explicit_phones_from_head(head, channel=channel)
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
    if explicit_phone.startswith("-") and channel != "telegram":
        return {
            "ok": False,
            "conflict": True,
            "needs_confirmation": True,
            "allow_send": False,
            "is_draft": True,
            "auth_reason": "signed_telegram_id_on_non_telegram_channel",
            "channel": channel,
            "to": "",
            "candidates": [explicit_phone],
            "head": head,
            "body": body,
            "is_group": False,
            "error": f"{explicit_phone} parece un chat ID de Telegram, no un teléfono de {channel.upper()}. Confirma canal y destinatario.",
        }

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
