"""Centralized SSRF-safe URL validation & bounded HTTP fetch helper (`server/ssrf_guard.py`).

Enforces:
- Allowed schemes (`https` by default, optional `http`).
- Optional explicit hostname/suffix allowlist.
- Rejects non-global resolved IPs (private, loopback, link-local, multicast,
  reserved, unspecified, CGNAT 100.64.0.0/10, and IPv4-mapped IPv6 addresses).
- Disables automatic redirects and manually re-validates every redirect hop (max 3).
- Enforces hard byte-size caps and connect/read timeouts.
"""
from __future__ import annotations

import ipaddress
import socket
import urllib.error
import urllib.parse
import urllib.request
from typing import Iterable, Optional

_CGNAT_NET = ipaddress.ip_network("100.64.0.0/10")


class SSRFError(ValueError):
    """Raised when a URL fails SSRF validation."""


def _is_public_ip(ip_str: str) -> bool:
    try:
        ip = ipaddress.ip_address(ip_str)
    except ValueError:
        return False
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped
    if isinstance(ip, ipaddress.IPv4Address) and ip in _CGNAT_NET:
        return False
    return bool(
        ip.is_global
        and not ip.is_private
        and not ip.is_loopback
        and not ip.is_link_local
        and not ip.is_multicast
        and not ip.is_reserved
        and not ip.is_unspecified
    )


def _host_allowed(host: str, allowed_suffixes: Optional[Iterable[str]]) -> bool:
    if not allowed_suffixes:
        return True
    h = host.strip().lower().rstrip(".")
    for raw in allowed_suffixes:
        s = (raw or "").strip().lower().lstrip(".").rstrip(".")
        if not s:
            continue
        if h == s or h.endswith("." + s):
            return True
    return False


def validate_public_url(
    url: str,
    *,
    allowed_schemes: tuple[str, ...] = ("https", "http"),
    allowed_host_suffixes: Optional[Iterable[str]] = None,
) -> str:
    """Validate URL scheme, host allowlist, and ensure every resolved IP is globally routable."""
    raw = (url or "").strip()
    if not raw or len(raw) > 2048:
        raise SSRFError("empty_or_oversized_url")
    if any(ch in raw for ch in ("\r", "\n", "\x00")):
        raise SSRFError("invalid_control_chars_in_url")

    parsed = urllib.parse.urlparse(raw)
    scheme = (parsed.scheme or "").lower()
    if scheme not in allowed_schemes:
        raise SSRFError(f"disallowed_scheme:{scheme}")
    host = (parsed.hostname or "").strip().lower().rstrip(".")
    if not host:
        raise SSRFError("missing_hostname")
    if host in ("localhost", "localhost.localdomain") or host.endswith(".local") or host.endswith(".internal"):
        raise SSRFError("disallowed_local_hostname")
    if not _host_allowed(host, allowed_host_suffixes):
        raise SSRFError(f"disallowed_host:{host}")

    port = parsed.port or (443 if scheme == "https" else 80)
    try:
        ipaddress.ip_address(host)
        if not _is_public_ip(host):
            raise SSRFError(f"non_global_ip:{host}")
        return raw
    except ValueError:
        pass

    try:
        infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except OSError as exc:
        raise SSRFError(f"dns_resolution_failed:{exc}") from exc
    if not infos:
        raise SSRFError("dns_no_records")
    for info in infos:
        addr = info[4][0]
        if not _is_public_ip(addr):
            raise SSRFError(f"non_global_resolved_ip:{addr}")
    return raw


class _NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def safe_fetch_bytes(
    url: str,
    *,
    headers: Optional[dict[str, str]] = None,
    timeout: float = 15.0,
    max_bytes: int = 10 * 1024 * 1024,
    max_redirects: int = 3,
    allowed_schemes: tuple[str, ...] = ("https", "http"),
    allowed_host_suffixes: Optional[Iterable[str]] = None,
) -> tuple[bytes, str, dict[str, str]]:
    """Fetch a URL safely with per-hop SSRF validation and bounded memory reads.

    Returns ``(body_bytes, final_url, lower_headers)``.
    """
    cur_url = validate_public_url(
        url,
        allowed_schemes=allowed_schemes,
        allowed_host_suffixes=allowed_host_suffixes,
    )
    opener = urllib.request.build_opener(_NoRedirectHandler())
    req_headers = dict(headers or {})
    for hop in range(max_redirects + 1):
        req = urllib.request.Request(cur_url, headers=req_headers, method="GET")
        try:
            with opener.open(req, timeout=timeout) as resp:
                chunks = []
                total = 0
                while True:
                    chunk = resp.read(65536)
                    if not chunk:
                        break
                    total += len(chunk)
                    if total > max_bytes:
                        raise SSRFError(f"response_exceeds_max_bytes:{max_bytes}")
                    chunks.append(chunk)
                hdrs = {k.lower(): v for k, v in (resp.headers.items() if resp.headers else [])}
                return b"".join(chunks), cur_url, hdrs
        except urllib.error.HTTPError as he:
            if he.code in (301, 302, 303, 307, 308) and hop < max_redirects:
                loc = he.headers.get("Location") if he.headers else ""
                if not loc:
                    raise SSRFError("redirect_missing_location") from he
                next_url = urllib.parse.urljoin(cur_url, loc)
                cur_url = validate_public_url(
                    next_url,
                    allowed_schemes=allowed_schemes,
                    allowed_host_suffixes=allowed_host_suffixes,
                )
                continue
            raise
    raise SSRFError("too_many_redirects")
