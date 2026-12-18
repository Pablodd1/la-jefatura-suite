"""Open-Source Cloud Internet, Google Search & Documentation Browsing Skill (`server/web_research_skill.py`).

Equips El Jefecito / La Jefatura in the 24/7 cloud with live internet access:
  1. Multi-engine open-source search (`ddgs` MIT + Gemini Google Search Grounding + Google News RSS / HTML fallback).
  2. Live webpage, form, table, and PDF documentation reader (`requests` + `BeautifulSoup` + `pypdf` + Jina Reader SPA fallback).
  3. Strict SSRF protection (blocks loopback, private, link-local, and cloud metadata IPs before every outbound fetch).
  4. Grounded synthesis with real source URLs and optional checklist extraction for Yellow Paper Notes.
"""

from __future__ import annotations

import html as html_mod
import io
import ipaddress
import json
import os
import re
import socket
import sqlite3
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

import requests

try:
    from bs4 import BeautifulSoup  # type: ignore
except ImportError:
    BeautifulSoup = None  # type: ignore

try:
    from ddgs import DDGS  # type: ignore
except ImportError:
    try:
        from duckduckgo_search import DDGS  # type: ignore
    except ImportError:
        DDGS = None  # type: ignore

try:
    from pypdf import PdfReader  # type: ignore
except ImportError:
    PdfReader = None  # type: ignore

try:
    import llm_router  # type: ignore
except ImportError:
    llm_router = None  # type: ignore

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
DEFAULT_DB = str(ROOT / "data" / "mc.db")

MAX_DOWNLOAD_BYTES = 2_500_000
DEFAULT_TIMEOUT_SEC = 12.0
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36 LaJefaturaResearchBot/1.0"
)

SCHEMA = """
CREATE TABLE IF NOT EXISTS web_research_log (
    id TEXT PRIMARY KEY,
    query TEXT NOT NULL,
    answer TEXT NOT NULL,
    sources_json TEXT DEFAULT '[]',
    engines_json TEXT DEFAULT '[]',
    created_at REAL
);
"""

BLOCKED_HOST_SUFFIXES = (".local", ".internal", ".localhost", ".lan", ".home.arpa")


def _db_path(db_path: str | None = None) -> str:
    return str(db_path or os.environ.get("MC_DB_PATH") or DEFAULT_DB)


def _con(db_path: str | None = None) -> sqlite3.Connection:
    target = _db_path(db_path)
    os.makedirs(os.path.dirname(target), exist_ok=True)
    conn = sqlite3.connect(target, timeout=30.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA busy_timeout=30000")
    conn.executescript(SCHEMA)
    try:
        conn.execute("DELETE FROM web_research_log WHERE lower(sources_json) LIKE '%pornhub%'")
        conn.commit()
    except Exception:
        pass
    return conn


def validate_public_url(raw_url: str) -> str:
    """Validate URL scheme and verify all resolved DNS IPs are globally routable (SSRF guard)."""
    cleaned = (raw_url or "").strip()
    if not cleaned:
        raise ValueError("URL vacía.")
    parsed = urllib.parse.urlparse(cleaned)
    if parsed.scheme.lower() not in ("http", "https"):
        raise ValueError("Solo se permiten URLs públicas http:// o https://.")
    host = (parsed.hostname or "").strip().lower()
    if not host or host in ("localhost", "0.0.0.0") or host.endswith(BLOCKED_HOST_SUFFIXES):
        raise ValueError(f"Host bloqueado por seguridad SSRF: {host or 'vacío'}")

    try:
        ip_literal = ipaddress.ip_address(host)
        if not ip_literal.is_global:
            raise ValueError(f"IP privada/interna bloqueada por seguridad SSRF: {host}")
        return cleaned
    except ValueError as exc:
        if "SSRF" in str(exc):
            raise

    try:
        infos = socket.getaddrinfo(host, parsed.port or (443 if parsed.scheme == "https" else 80))
    except socket.gaierror as exc:
        raise ValueError(f"No se pudo resolver el dominio '{host}': {exc}") from exc

    if not infos:
        raise ValueError(f"Sin registros DNS para '{host}'.")

    for info in infos:
        sockaddr = info[4]
        ip_str = sockaddr[0]
        ip_obj = ipaddress.ip_address(ip_str)
        if not ip_obj.is_global:
            raise ValueError(f"Destino interno bloqueado por seguridad SSRF ({host} -> {ip_str}).")

    return cleaned


def _load_gemini_key() -> str:
    if llm_router is not None and hasattr(llm_router, "_load_env_var"):
        return llm_router._load_env_var("GEMINI_API_KEY", "")
    return os.environ.get("GEMINI_API_KEY", "").strip()


NSFW_BLOCK_RE = re.compile(r"\b(pornhub|xvideos|xnxx|nsfw|onlyfans|xxx|adult\s+video|sex\s+cams?)\b", re.I)


def _is_relevant_and_safe(query: str, title: str, url: str, snippet: str) -> bool:
    blob = f"{title} {url} {snippet}".lower()
    if NSFW_BLOCK_RE.search(blob):
        return False
    q_tokens = [t for t in re.findall(r"[a-z0-9áéíóúñ]{3,}", (query or "").lower()) if t not in {"the", "and", "for", "with", "para", "con", "los", "las", "una", "como", "que", "del", "por"}]
    if not q_tokens:
        return True
    return any(tok in blob for tok in q_tokens)


def _search_ddgs(query: str, max_results: int = 6) -> list[dict[str, str]]:
    if DDGS is None:
        return []
    for attempt in range(2):
        out: list[dict[str, str]] = []
        try:
            client = DDGS()
            try:
                hits = list(client.text(query, region="us-en", safesearch="on", max_results=max_results + 4))
            except TypeError:
                hits = list(client.text(query, max_results=max_results + 4))
            for h in hits:
                href = str(h.get("href") or h.get("url") or "").strip()
                title = str(h.get("title") or "").strip()
                body = str(h.get("body") or h.get("snippet") or "").strip()
                if href.startswith(("http://", "https://")) and _is_relevant_and_safe(query, title, href, body):
                    out.append({
                        "title": title or href,
                        "url": href,
                        "snippet": body[:360],
                        "engine": "ddgs_opensource",
                    })
                if len(out) >= max_results:
                    break
            if out:
                return out
        except Exception:
            pass
        if attempt == 0:
            time.sleep(0.4)
    return []


def _search_google_grounded(query: str, lang: str = "es") -> tuple[str, list[dict[str, str]]]:
    """Use Gemini 3 / Vertex Express live Google Search Grounding (`google_search` tool)."""
    api_key = _load_gemini_key()
    if not api_key:
        return "", []
    models = ("gemini-3-flash-preview", "gemini-3.1-flash-lite", "gemini-2.5-flash")
    prompt = (
        f"Investiga en Google y responde con hechos verificados, cifras y enlaces oficiales ({'español' if lang != 'en' else 'English'}): {query}"
    )
    for model in models:
        payload = {
            "contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "tools": [{"google_search": {}}],
            "generationConfig": {"temperature": 0.15, "maxOutputTokens": 1800},
        }
        data = None
        try:
            try:
                from server import llm_router as _lr
            except ImportError:
                import llm_router as _lr
            data, _ep, _err = _lr.post_gemini_generate_content(
                model=model,
                payload=payload,
                api_key=api_key,
                timeout=16.0,
            )
        except Exception:
            endpoint = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
            req = urllib.request.Request(
                endpoint,
                data=json.dumps(payload).encode("utf-8"),
                headers={"Content-Type": "application/json", "x-goog-api-key": api_key},
                method="POST",
            )
            try:
                with urllib.request.urlopen(req, timeout=16.0) as resp:
                    data = json.loads(resp.read().decode("utf-8", errors="replace"))
            except Exception:
                data = None
        if not data:
            continue
        try:
            cands = data.get("candidates") or []
            if not cands:
                continue
            cand = cands[0]
            parts = (cand.get("content") or {}).get("parts") or []
            non_thought = [str(p.get("text") or "") for p in parts if isinstance(p, dict) and not p.get("thought") and p.get("text")]
            summary = "".join(non_thought).strip()
            chunks = ((cand.get("groundingMetadata") or {}).get("groundingChunks")) or []
            sources: list[dict[str, str]] = []
            for ch in chunks:
                web = ch.get("web") if isinstance(ch, dict) else None
                if isinstance(web, dict) and web.get("uri"):
                    sources.append({
                        "title": str(web.get("title") or web.get("uri")),
                        "url": str(web.get("uri")),
                        "snippet": summary[:240],
                        "engine": "google_search_grounding",
                    })
            if summary or sources:
                return summary, sources
        except Exception:
            continue
    return "", []


def _search_google_news_rss(query: str, max_results: int = 5) -> list[dict[str, str]]:
    """Zero-key stdlib fallback via Google News RSS."""
    hl = "es-419"
    rss_url = f"https://news.google.com/rss/search?q={urllib.parse.quote_plus(query)}&hl={hl}&gl=US&ceid=US:es-419"
    out: list[dict[str, str]] = []
    try:
        resp = requests.get(rss_url, headers={"User-Agent": USER_AGENT}, timeout=8.0)
        if resp.status_code != 200:
            return []
        root = ET.fromstring(resp.content)
        for item in root.findall(".//item")[:max_results]:
            title = (item.findtext("title") or "").strip()
            link = (item.findtext("link") or "").strip()
            pub = (item.findtext("pubDate") or "").strip()
            desc_raw = item.findtext("description") or ""
            desc_clean = re.sub(r"<[^>]+>", " ", html_mod.unescape(desc_raw))
            desc_clean = re.sub(r"\s+", " ", desc_clean).strip()
            if title and link:
                out.append({
                    "title": title,
                    "url": link,
                    "snippet": f"{pub} — {desc_clean}"[:320].strip(" —"),
                    "engine": "google_rss_opensource",
                })
    except Exception:
        return []
    return out


def _search_ddg_html_and_wiki(query: str, max_results: int = 5) -> list[dict[str, str]]:
    """Zero-key open-source fallback using DuckDuckGo HTML Lite + Wikipedia OpenSearch."""
    out: list[dict[str, str]] = []
    try:
        resp = requests.post(
            "https://lite.duckduckgo.com/lite/",
            data={"q": query},
            headers={"User-Agent": USER_AGENT},
            timeout=8.0,
        )
        if resp.status_code == 200 and BeautifulSoup is not None:
            soup = BeautifulSoup(resp.text, "html.parser")
            for a_tag in soup.select("a.result-link")[:max_results]:
                href = str(a_tag.get("href") or "").strip()
                title = re.sub(r"\s+", " ", a_tag.get_text(" ", strip=True))
                if href.startswith(("http://", "https://")) and title:
                    out.append({
                        "title": title,
                        "url": href,
                        "snippet": title,
                        "engine": "ddg_lite_opensource",
                    })
    except Exception:
        pass

    if len(out) < 2:
        try:
            wiki_ua = "LaJefaturaAssistant/1.0 (https://la-jefatura-portal.vercel.app; info@buildingapp.us)"
            w_url = (
                "https://en.wikipedia.org/w/api.php?action=opensearch&limit=3&namespace=0&format=json&search="
                + urllib.parse.quote_plus(query)
            )
            w_resp = requests.get(w_url, headers={"User-Agent": wiki_ua}, timeout=6.0)
            if w_resp.status_code == 200:
                w_data = w_resp.json()
                if isinstance(w_data, list) and len(w_data) >= 4:
                    for t, d, u in zip(w_data[1], w_data[2], w_data[3]):
                        if u:
                            out.append({
                                "title": str(t),
                                "url": str(u),
                                "snippet": str(d)[:300],
                                "engine": "wikipedia_opensearch",
                            })
        except Exception:
            pass
    return out


def search_online(query: str, max_results: int = 6, lang: str = "es") -> dict[str, Any]:
    """Run multi-engine open-source & Google grounded cloud search with deduplicated citations."""
    q = (query or "").strip()
    if not q:
        return {"ok": False, "error": "empty_query", "results": [], "engines_used": []}

    engines_used: list[str] = []
    merged: list[dict[str, str]] = []
    seen_urls: set[str] = set()

    def _append_items(items: list[dict[str, str]]) -> None:
        for it in items:
            u = it.get("url", "").strip()
            if not u or u in seen_urls:
                continue
            seen_urls.add(u)
            merged.append(it)
            eng = it.get("engine", "")
            if eng and eng not in engines_used:
                engines_used.append(eng)

    # 1. Primary: Live Google Search Grounding (authoritative, zero datacenter scraper spam)
    grounded_summary, g_hits = _search_google_grounded(q, lang=lang)
    if grounded_summary and "google_search_grounding" not in engines_used:
        engines_used.append("google_search_grounding")
    _append_items(g_hits)

    # 2. Secondary: Open-source DDGS with SafeSearch + strict query-token relevance filter
    ddg_hits = _search_ddgs(q, max_results=max_results)
    _append_items(ddg_hits)

    if len(merged) < 3:
        _append_items(_search_ddg_html_and_wiki(q, max_results=max_results))
    if len(merged) < 3:
        _append_items(_search_google_news_rss(q, max_results=max_results))

    return {
        "ok": bool(merged or grounded_summary),
        "query": q,
        "engines_used": engines_used,
        "grounded_summary": grounded_summary,
        "results": merged[: max(1, int(max_results))],
    }


def _extract_html_content(raw_html: str, base_url: str, max_chars: int) -> dict[str, Any]:
    if BeautifulSoup is None:
        plain = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", raw_html, flags=re.S | re.I)
        plain = re.sub(r"<[^>]+>", " ", html_mod.unescape(plain))
        plain = re.sub(r"\s+", " ", plain).strip()
        return {"title": base_url, "text": plain[:max_chars], "headings": [], "forms": [], "doc_links": []}

    soup = BeautifulSoup(raw_html, "html.parser")
    title = (soup.title.string.strip() if soup.title and soup.title.string else "") or base_url

    forms_summary: list[str] = []
    for idx, form in enumerate(soup.find_all("form")[:5], 1):
        fields: list[str] = []
        for inp in form.find_all(["input", "select", "textarea"])[:15]:
            nm = inp.get("aria-label") or inp.get("placeholder") or inp.get("name") or inp.get("id")
            tp = inp.get("type") or inp.name
            if nm and tp != "hidden":
                fields.append(f"{nm} ({tp})")
        if fields:
            forms_summary.append(f"Formulario #{idx}: " + ", ".join(fields))

    doc_links: list[dict[str, str]] = []
    seen_links: set[str] = set()
    base_host = urllib.parse.urlparse(base_url).hostname or ""
    for a_tag in soup.find_all("a", href=True):
        href = urllib.parse.urljoin(base_url, a_tag["href"].strip())
        if not href.startswith(("http://", "https://")) or href in seen_links:
            continue
        lbl = re.sub(r"\s+", " ", a_tag.get_text(" ", strip=True))
        if not lbl or len(lbl) < 3:
            continue
        link_host = urllib.parse.urlparse(href).hostname or ""
        if link_host == base_host or any(k in href.lower() for k in ("doc", "guide", "api", "manual", "pdf", "form", "spec")):
            seen_links.add(href)
            doc_links.append({"title": lbl[:90], "url": href})
            if len(doc_links) >= 10:
                break

    for tag in soup(["script", "style", "noscript", "svg", "iframe"]):
        tag.decompose()

    headings = [
        re.sub(r"\s+", " ", h.get_text(" ", strip=True))[:140]
        for h in soup.find_all(["h1", "h2", "h3"])[:18]
        if h.get_text(strip=True)
    ]

    blocks: list[str] = []
    root_node = soup.find("main") or soup.find("article") or soup.body or soup
    for el in root_node.find_all(["h1", "h2", "h3", "p", "li", "pre", "tr"]):
        txt = re.sub(r"\s+", " ", el.get_text(" ", strip=True)).strip()
        if len(txt) >= 18:
            prefix = "## " if el.name in ("h1", "h2", "h3") else ("• " if el.name == "li" else "")
            blocks.append(f"{prefix}{txt}")
        if sum(len(x) for x in blocks) >= max_chars:
            break

    joined = "\n".join(blocks).strip()
    if not joined:
        joined = re.sub(r"\s+", " ", soup.get_text(" ", strip=True)).strip()
    if forms_summary:
        joined = "CAMPOS DE FORMULARIO DETECTADOS:\n" + "\n".join(forms_summary) + "\n\n" + joined

    return {
        "title": title[:200],
        "text": joined[:max_chars],
        "headings": headings,
        "forms": forms_summary,
        "doc_links": doc_links,
    }


def browse_url(url: str, max_chars: int = 8500) -> dict[str, Any]:
    """Safely fetch and parse a public webpage, online documentation page, HTML form, or PDF."""
    safe_url = validate_public_url(url)
    session = requests.Session()
    resp = session.get(
        safe_url,
        headers={"User-Agent": USER_AGENT, "Accept": "text/html,application/pdf,application/xhtml+xml,text/plain;q=0.9,*/*;q=0.8"},
        timeout=DEFAULT_TIMEOUT_SEC,
        stream=True,
        allow_redirects=True,
    )
    validate_public_url(resp.url)

    chunks: list[bytes] = []
    total = 0
    for chunk in resp.iter_content(chunk_size=32768):
        if not chunk:
            continue
        total += len(chunk)
        chunks.append(chunk)
        if total >= MAX_DOWNLOAD_BYTES:
            break
    raw_bytes = b"".join(chunks)
    ctype = (resp.headers.get("Content-Type") or "").lower()

    if "application/pdf" in ctype or safe_url.lower().split("?")[0].endswith(".pdf"):
        if PdfReader is None:
            return {"ok": False, "url": resp.url, "error": "pypdf_not_installed"}
        reader = PdfReader(io.BytesIO(raw_bytes))
        pages_txt = []
        for idx, page in enumerate(reader.pages[:15], 1):
            ptxt = (page.extract_text() or "").strip()
            if ptxt:
                pages_txt.append(f"[Página PDF {idx}]\n{ptxt}")
            if sum(len(x) for x in pages_txt) >= max_chars:
                break
        full_pdf = "\n\n".join(pages_txt)[:max_chars]
        return {
            "ok": True,
            "url": resp.url,
            "content_type": "application/pdf",
            "title": Path(urllib.parse.urlparse(resp.url).path).name or "Documento PDF",
            "text": full_pdf,
            "headings": [],
            "forms": [],
            "doc_links": [],
        }

    decoded = raw_bytes.decode(resp.encoding or "utf-8", errors="replace")
    parsed = _extract_html_content(decoded, resp.url, max_chars=max_chars)

    # SPA fallback via open-source Jina Reader when static HTML has minimal text
    if len(parsed.get("text") or "") < 180:
        try:
            jina_url = f"https://r.jina.ai/{resp.url}"
            validate_public_url(jina_url)
            j_resp = session.get(jina_url, headers={"User-Agent": USER_AGENT}, timeout=10.0)
            if j_resp.status_code == 200 and len(j_resp.text.strip()) > len(parsed.get("text") or ""):
                parsed["text"] = j_resp.text.strip()[:max_chars]
        except Exception:
            pass

    return {
        "ok": True,
        "url": resp.url,
        "status_code": resp.status_code,
        "content_type": ctype or "text/html",
        **parsed,
    }


def research_and_answer(
    query: str,
    url: str = "",
    lang: str = "es",
    max_results: int = 5,
    db_path: str | None = None,
) -> dict[str, Any]:
    """Search Google/Web and/or read online documentation/forms, returning a cited executive response."""
    q = (query or url or "").strip()
    if not q:
        return {"ok": False, "error": "empty_query", "answer": "", "sources": []}

    inline_urls = re.findall(r"https?://[^\s<>\"')]+", f"{url} {q}".strip())
    browsed_pages: list[dict[str, Any]] = []
    sources: list[dict[str, str]] = []
    engines_used: list[str] = []

    for u in inline_urls[:2]:
        try:
            page = browse_url(u, max_chars=6500)
            if page.get("ok"):
                browsed_pages.append(page)
                sources.append({
                    "title": page.get("title") or page["url"],
                    "url": page["url"],
                    "snippet": (page.get("text") or "")[:280],
                })
                if "direct_url_reader" not in engines_used:
                    engines_used.append("direct_url_reader")
        except ValueError as sec_err:
            return {"ok": False, "error": str(sec_err), "answer": f"⚠️ {sec_err}", "sources": []}
        except Exception:
            continue

    clean_search_q = re.sub(r"https?://[^\s]+", "", q).strip()
    clean_search_q = re.sub(
        r"^(?:por favor\s+|please\s+)?(?:busca(?:r)?\s+en\s+(?:google|internet|la\s+web)|investiga(?:r)?(?:\s+en\s+internet)?|search\s+(?:google|online|the\s+web)(?:\s+for)?|googlea|revisa\s+la\s+documentaci[oó]n\s+de)\s*[:\-]?\s*",
        "",
        clean_search_q,
        flags=re.I,
    ).strip()

    grounded_note = ""
    if clean_search_q and (not browsed_pages or len(clean_search_q) > 8):
        s_res = search_online(clean_search_q, max_results=max_results, lang=lang)
        grounded_note = s_res.get("grounded_summary") or ""
        for eng in s_res.get("engines_used") or []:
            if eng not in engines_used:
                engines_used.append(eng)
        for item in s_res.get("results") or []:
            if not any(s["url"] == item["url"] for s in sources):
                sources.append({
                    "title": item["title"],
                    "url": item["url"],
                    "snippet": item.get("snippet", ""),
                })
        # Deep-browse top result when user asks about documentation, forms, requirements, or guides
        if not browsed_pages and sources and re.search(r"\b(doc|documentaci|manual|form|formulario|requisito|gu[ií]a|api|c[oó]mo|pasos|checklist|precio|tariff|arancel|permit|permiso)\b", q, re.I):
            try:
                top_page = browse_url(sources[0]["url"], max_chars=5000)
                if top_page.get("ok"):
                    browsed_pages.append(top_page)
                    if "open_doc_reader" not in engines_used:
                        engines_used.append("open_doc_reader")
            except Exception:
                pass

    context_blocks: list[str] = []
    if grounded_note:
        context_blocks.append(f"[Resumen Google Grounding]:\n{grounded_note}")
    for pg in browsed_pages:
        context_blocks.append(
            f"[Página Leída: {pg.get('title')} ({pg.get('url')})]:\n{(pg.get('text') or '')[:4200]}"
        )
    for idx, s in enumerate(sources[:6], 1):
        context_blocks.append(f"[Fuente #{idx}] {s['title']} — {s['url']}\n{s.get('snippet', '')}")

    evidence_blob = "\n\n".join(context_blocks).strip()
    answer = ""
    actionable_steps: list[str] = []

    if evidence_blob and llm_router is not None:
        sys_p = (
            "Eres El Jefecito (Asistente Ejecutivo IA de Juan David García). "
            "Responde ÚNICAMENTE con base en la evidencia web/documental en vivo proporcionada. "
            "Entrega un resumen ejecutivo claro, directo y accionable (con viñetas concretas si hay pasos, precios o requisitos) "
            "y menciona las fuentes verificadas. Nunca inventes enlaces."
            if lang != "en"
            else "You are El Jefecito (Executive AI Assistant). Answer strictly using the live web/documentation evidence provided. "
            "Deliver a concise BLUF executive summary with actionable bullets and cite verified sources."
        )
        llm_res = llm_router.generate_text_with_meta(
            prompt=f"Consulta del CEO: {q}\n\nEVIDENCIA WEB EN VIVO:\n{evidence_blob[:12000]}",
            system=sys_p,
            max_tokens=750,
            temperature=0.2,
            timeout=12.0,
        )
        if llm_res.get("ok") and llm_res.get("text"):
            answer = llm_res["text"].strip()

    if not answer:
        if grounded_note:
            answer = grounded_note
        elif browsed_pages:
            pg0 = browsed_pages[0]
            answer = f"🌐 **{pg0.get('title')}** ({pg0.get('url')})\n\n{(pg0.get('text') or '')[:900]}"
        elif sources:
            bullets = "\n".join(f"• {s['title']}: {s.get('snippet', '')[:160]} ({s['url']})" for s in sources[:4])
            answer = (
                f"🌐 Resultados verificados en vivo para «{clean_search_q or q}»:\n{bullets}"
                if lang != "en"
                else f"🌐 Live verified web results for '{clean_search_q or q}':\n{bullets}"
            )
        else:
            answer = (
                "No encontré resultados públicos verificables para esa búsqueda en este momento."
                if lang != "en"
                else "No verifiable public web results were found right now."
            )

    for line in answer.splitlines():
        cl = re.sub(r"^[\s•\-\*\d\.\)]+", "", line).strip()
        if 12 <= len(cl) <= 180 and not cl.startswith("http"):
            actionable_steps.append(cl)
        if len(actionable_steps) >= 6:
            break

    rid = "WEB-" + uuid.uuid4().hex[:8]
    try:
        conn = _con(db_path)
        conn.execute(
            "INSERT INTO web_research_log (id, query, answer, sources_json, engines_json, created_at) VALUES (?,?,?,?,?,?)",
            (rid, q[:500], answer[:6000], json.dumps(sources[:8], ensure_ascii=False), json.dumps(engines_used), time.time()),
        )
        conn.commit()
        conn.close()
    except Exception:
        pass

    return {
        "ok": True,
        "research_id": rid,
        "query": q,
        "answer": answer,
        "sources": sources[:8],
        "actionable_steps": actionable_steps,
        "engines_used": engines_used,
        "browsed_pages": [{"title": p.get("title"), "url": p.get("url"), "doc_links": p.get("doc_links", [])[:6], "forms": p.get("forms", [])} for p in browsed_pages],
    }


def get_skill_status(limit: int = 8, db_path: str | None = None) -> dict[str, Any]:
    """Return cloud open-source web research skill capabilities and recent queries."""
    recent: list[dict[str, Any]] = []
    try:
        conn = _con(db_path)
        rows = conn.execute(
            "SELECT id, query, answer, sources_json, engines_json, created_at FROM web_research_log ORDER BY created_at DESC LIMIT ?",
            (int(limit),),
        ).fetchall()
        conn.close()
        for r in rows:
            recent.append({
                "id": r["id"],
                "query": r["query"],
                "answer_preview": (r["answer"] or "")[:240],
                "sources": json.loads(r["sources_json"] or "[]"),
                "engines": json.loads(r["engines_json"] or "[]"),
                "created_at": r["created_at"],
            })
    except Exception:
        pass

    return {
        "ok": True,
        "skill": "open_source_cloud_web_and_docs",
        "engines": {
            "ddgs_opensource": DDGS is not None,
            "google_search_grounding": bool(_load_gemini_key()),
            "beautifulsoup_doc_reader": BeautifulSoup is not None,
            "pypdf_manual_reader": PdfReader is not None,
            "jina_spa_reader_fallback": True,
            "ssrf_guard": True,
        },
        "recent_research": recent,
    }
