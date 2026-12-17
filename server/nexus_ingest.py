"""
La Jefatura Suite — Nexus CRM ingestion + read API

PROBLEM THIS SOLVES (read docs/JASMEL_REQUESTS.md first):
  Nexus CRM (https://nexus-crm-global.ai.studio/) stores ALL its data in the
  browser's IndexedDB. There is no server database — Juan's data on his laptop
  never reaches Jasmel, and vice versa. Nothing to extract remotely.

  This module gives Nexus a shared brain: Mission Control becomes the sync
  target. Two integration paths (pick one):

  PATH A — "Wire the repo" (best): the next developer gets the Nexus source,
           replaces its IndexedDB persistence layer with POST calls to
           POST /api/nexus/push (schema below matches the Nexus UI exactly:
           leads have empresa/contacto/pais/etapa/valor_usd, visits have
           cliente/objetivo/resultado/nota).

  PATH B — "Browser bridge" (no repo needed): ship sellers a tiny userscript/
           bookmarklet that reads IndexedDB (Dexie table names are visible in
           the app bundle) and POSTs deltas to /api/nexus/push every N minutes.
           See scripts/nexus_bridge_snippet.js.

Storage: SQLite (same mc.db as Mission Control) — tables nexus_leads,
nexus_visits, nexus_sync_log.
"""

import json
import sqlite3
import time
import urllib.request

import os; _PROD_DIR = "/root/.openclaw/workspace/mission-control"; ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__))); DB = os.environ.get("MC_DB_PATH") or (os.path.join(_PROD_DIR, "mc.db") if os.path.isdir(_PROD_DIR) else os.path.join(ROOT_DIR, "data", "mc.db"))

NEW_NEXUS_REPO = "github.com/Pablodd1/Task-Nexus-manager-upgraded"
NEW_NEXUS_FIRESTORE_PROJECT = os.environ.get("NEXUS_FIREBASE_PROJECT", "gen-lang-client-0329981830")
NEW_NEXUS_FIRESTORE_DB = os.environ.get("NEXUS_FIRESTORE_DB", "ai-studio-2taskmanagersell-5a8c1bad-2c9d-47c1-ba8d-c26cb9582d25")
NEXUS_SA_CANDIDATES = [
    os.environ.get("NEXUS_FIREBASE_SA_PATH", ""),
    os.path.join(ROOT_DIR, "data", "nexus-firebase-sa.json"),
    "/root/.openclaw/workspace/google_credentials/nexus-firebase-sa.json",
]

SCHEMA = """
CREATE TABLE IF NOT EXISTS nexus_leads (
    id TEXT PRIMARY KEY,
    empresa TEXT, contacto TEXT, pais TEXT,
    etapa TEXT, valor_usd REAL, probabilidad_pct INTEGER,
    dias INTEGER, vendedor TEXT, ultima_nota TEXT,
    updated_at REAL
);
CREATE TABLE IF NOT EXISTS nexus_visits (
    id TEXT PRIMARY KEY,
    cliente TEXT, pais TEXT, vendedor TEXT, fecha TEXT,
    objetivo TEXT, resultado TEXT, nota TEXT,
    updated_at REAL
);
CREATE TABLE IF NOT EXISTS nexus_sync_log (
    ts REAL, source TEXT, leads INT, visits INT, status TEXT
);
"""


def db():
    c = sqlite3.connect(DB, timeout=30.0)
    c.executescript(SCHEMA)
    return c


# ── Write ────────────────────────────────────────────────────────────────────

def _normalize_lead_record(L: dict) -> dict | None:
    """Normalize both legacy Nexus CRM records and new Task-Nexus-manager-upgraded Firestore records."""
    if not isinstance(L, dict):
        return None
    if L.get("deleted") is True or L.get("isDeleted") is True:
        return None
    nombre = str(L.get("nombre") or "").strip()
    apellido = str(L.get("apellido") or "").strip()
    full_contact = (f"{nombre} {apellido}".strip()) or str(L.get("contacto") or L.get("contact") or "").strip() or "Contacto"
    empresa = str(L.get("empresa") or L.get("company") or full_contact).strip()
    pais = str(L.get("pais") or L.get("country") or "USA").strip()
    etapa_raw = str(L.get("etapa") or L.get("estado") or "no_contactado").strip().lower()
    if etapa_raw == "perdido":
        return None
    stage_prob = {"no_contactado": 15, "contactado": 35, "cotizacion": 65, "cerrado": 100}
    val_raw = L.get("valor_usd") if L.get("valor_usd") is not None else L.get("valorEstimado")
    try:
        valor_usd = float(val_raw or 0.0)
    except Exception:
        valor_usd = 0.0
    prob = L.get("probabilidad_pct")
    if prob is None:
        prob = stage_prob.get(etapa_raw, 35)
    vendedor = str(L.get("vendedor") or L.get("createdByName") or L.get("assignedTo") or "Equipo").strip()
    notas_val = L.get("ultima_nota")
    if not notas_val:
        raw_notas = L.get("notas")
        if isinstance(raw_notas, list) and raw_notas:
            last_n = raw_notas[-1]
            notas_val = last_n.get("text") or last_n.get("content") if isinstance(last_n, dict) else str(last_n)
        else:
            notas_val = L.get("detalles") or ""
    lid = str(L.get("id") or f"{empresa}|{full_contact}")
    return {
        "id": lid,
        "empresa": empresa,
        "contacto": full_contact,
        "pais": pais,
        "etapa": etapa_raw,
        "valor_usd": valor_usd,
        "probabilidad_pct": int(prob or 0),
        "dias": int(L.get("dias") or 1),
        "vendedor": vendedor,
        "ultima_nota": str(notas_val or "")[:500],
    }


def push(payload: dict, source: str = "nexus") -> dict:
    """Bulk upsert from a Nexus client/bridge (legacy or Task-Nexus-manager-upgraded schema).

    payload = {"leads": [...], "visits": [...]}
    Records carry their natural key (id or empresa+contacto). Upsert semantics:
    last write wins per id — the bridge sends the current state.
    """
    now = time.time()
    raw_leads = payload.get("leads") or []
    visits = payload.get("visits") or payload.get("visitas") or []
    leads = [nl for nl in (_normalize_lead_record(x) for x in raw_leads) if nl is not None]
    c = db()
    for L in leads:
        lid = L["id"]
        c.execute(
            "INSERT INTO nexus_leads VALUES(?,?,?,?,?,?,?,?,?,?,?) "
            "ON CONFLICT(id) DO UPDATE SET empresa=excluded.empresa, "
            "contacto=excluded.contacto, pais=excluded.pais, etapa=excluded.etapa, "
            "valor_usd=excluded.valor_usd, probabilidad_pct=excluded.probabilidad_pct, "
            "dias=excluded.dias, vendedor=excluded.vendedor, "
            "ultima_nota=excluded.ultima_nota, updated_at=excluded.updated_at",
            (lid, L.get("empresa"), L.get("contacto"), L.get("pais"),
             L.get("etapa"), L.get("valor_usd"), L.get("probabilidad_pct"),
             L.get("dias"), L.get("vendedor"), L.get("ultima_nota"), now))
    for V in visits:
        vid = str(V.get("id") or f"{V.get('cliente','?')}|{V.get('fecha','?')}")
        c.execute(
            "INSERT INTO nexus_visits VALUES(?,?,?,?,?,?,?,?,?) "
            "ON CONFLICT(id) DO UPDATE SET cliente=excluded.cliente, "
            "pais=excluded.pais, vendedor=excluded.vendedor, fecha=excluded.fecha, "
            "objetivo=excluded.objetivo, resultado=excluded.resultado, "
            "nota=excluded.nota, updated_at=excluded.updated_at",
            (vid, V.get("cliente"), V.get("pais"), V.get("vendedor"),
             V.get("fecha"), V.get("objetivo"), V.get("resultado"),
             V.get("nota"), now))
    c.execute("INSERT INTO nexus_sync_log VALUES(?,?,?,?,?)",
              (now, source, len(leads), len(visits), "ok"))
    c.commit(); c.close()
    return {"ok": True, "leads": len(leads), "visits": len(visits)}


# ── Read ─────────────────────────────────────────────────────────────────────

def summary() -> dict:
    """Aggregates in the exact shape the Nexus dashboard shows (so the MC
    console and the PDF report render identically to the CRM the sellers use)."""
    c = db()
    stages = c.execute(
        "SELECT etapa, COUNT(*), COALESCE(SUM(valor_usd),0) "
        "FROM nexus_leads GROUP BY etapa").fetchall()
    countries = c.execute(
        "SELECT pais, COUNT(*), COALESCE(SUM(valor_usd),0) "
        "FROM nexus_leads GROUP BY pais ORDER BY 3 DESC").fetchall()
    sellers = c.execute(
        "SELECT vendedor, SUM(CASE WHEN etapa='cerrado' THEN 1 ELSE 0 END), "
        "COALESCE(SUM(valor_usd),0), "
        "ROUND(100.0*SUM(CASE WHEN etapa='cerrado' THEN 1 ELSE 0 END)/COUNT(*),1) "
        "FROM nexus_leads GROUP BY vendedor ORDER BY 3 DESC").fetchall()
    totals = c.execute(
        "SELECT COUNT(*), COALESCE(SUM(valor_usd),0), "
        "COALESCE(SUM(CASE WHEN etapa='cerrado' THEN valor_usd ELSE 0 END),0) "
        "FROM nexus_leads").fetchone()
    visits = c.execute("SELECT COUNT(*) FROM nexus_visits").fetchone()[0]
    recent_visits = [dict(zip(("id", "cliente", "pais", "vendedor", "fecha",
                               "objetivo", "resultado", "nota", "updated_at"), r))
                     for r in c.execute(
        "SELECT * FROM nexus_visits ORDER BY fecha DESC LIMIT 8")]
    top_leads = [dict(zip(("id", "empresa", "contacto", "pais", "etapa",
                           "valor_usd", "probabilidad_pct", "dias", "vendedor",
                           "ultima_nota", "updated_at"), r))
                 for r in c.execute(
        "SELECT * FROM nexus_leads ORDER BY valor_usd DESC LIMIT 10")]
    last_sync = c.execute("SELECT ts, source, leads, visits, status FROM nexus_sync_log ORDER BY ts DESC LIMIT 1").fetchone()
    c.close()
    st = get_sync_status(last_sync_row=last_sync)
    return {
        "source": st["active_source"],
        "sync_status": st,
        "kpis": {
            "leads_activos": totals[0],
            "pipeline_total_estimado_usd": totals[1],
            "ventas_cerradas_total_usd": totals[2],
            "visitas_registradas": visits,
        },
        "pipeline_por_etapa": [
            {"etapa": s, "count": n, "valor_usd": v} for s, n, v in stages],
        "pipeline_por_pais": [
            {"pais": p, "leads": n, "valor_usd": v} for p, n, v in countries],
        "top_vendedores": [
            {"nombre": n, "cerrados": w, "pipeline_usd": v, "conversion_pct": r}
            for n, w, v, r in sellers],
        "visitas_recientes": recent_visits,
        "top_leads": top_leads,
    }


def _find_nexus_sa_path() -> str:
    for p in NEXUS_SA_CANDIDATES:
        if p and os.path.isfile(p):
            return p
    return ""


def _parse_fs_value(v: dict):
    if not isinstance(v, dict):
        return v
    if "stringValue" in v:
        return v["stringValue"]
    if "integerValue" in v:
        return int(v["integerValue"])
    if "doubleValue" in v:
        return float(v["doubleValue"])
    if "booleanValue" in v:
        return bool(v["booleanValue"])
    if "nullValue" in v:
        return None
    if "arrayValue" in v:
        return [_parse_fs_value(x) for x in (v["arrayValue"].get("values") or [])]
    if "mapValue" in v:
        return {k: _parse_fs_value(val) for k, val in ((v["mapValue"].get("fields") or {}).items())}
    return None


def get_sync_status(last_sync_row=None) -> dict:
    sa_path = _find_nexus_sa_path()
    live_url = os.environ.get("NEXUS_LIVE_URL", "").strip()
    if last_sync_row is None:
        try:
            c = db()
            last_sync_row = c.execute("SELECT ts, source, leads, visits, status FROM nexus_sync_log ORDER BY ts DESC LIMIT 1").fetchone()
            c.close()
        except Exception:
            last_sync_row = None
    last_src = last_sync_row[1] if last_sync_row else "sqlite-nexus-crm"
    return {
        "new_repo": NEW_NEXUS_REPO,
        "firestore_project": NEW_NEXUS_FIRESTORE_PROJECT,
        "firestore_database": NEW_NEXUS_FIRESTORE_DB,
        "service_account_configured": bool(sa_path),
        "live_domain_configured": bool(live_url),
        "live_domain_url": live_url or None,
        "active_source": "live-firestore-sa" if sa_path else ("live-domain-api" if live_url else last_src),
        "last_sync_ts": last_sync_row[0] if last_sync_row else None,
        "last_sync_source": last_src,
        "push_webhook": "/api/nexus/push",
        "how_it_pulls": (
            "1) Direct Cloud Firestore pull via NEXUS_FIREBASE_SA_PATH (gen-lang-client-0329981830 / ai-studio-2taskmanagersell-*), "
            "2) Live domain pull via NEXUS_LIVE_URL, or 3) Real-time POST /api/nexus/push accepting Task-Nexus-manager-upgraded leads."
        ),
    }


def sync_live_nexus() -> dict:
    """Pull live leads from Task-Nexus-manager-upgraded Firestore SA or NEXUS_LIVE_URL if configured."""
    sa_path = _find_nexus_sa_path()
    if sa_path:
        try:
            from google.auth.transport.requests import Request as GRequest
            from google.oauth2 import service_account

            creds = service_account.Credentials.from_service_account_file(
                sa_path, scopes=["https://www.googleapis.com/auth/datastore"]
            )
            creds.refresh(GRequest())
            url = (
                f"https://firestore.googleapis.com/v1/projects/{NEW_NEXUS_FIRESTORE_PROJECT}"
                f"/databases/{NEW_NEXUS_FIRESTORE_DB}/documents/leads?pageSize=300"
            )
            req = urllib.request.Request(url, headers={"Authorization": f"Bearer {creds.token}"})
            with urllib.request.urlopen(req, timeout=12) as resp:
                raw = json.loads(resp.read().decode("utf-8", errors="replace"))
            docs = []
            for d in raw.get("documents") or []:
                fields = {k: _parse_fs_value(v) for k, v in (d.get("fields") or {}).items()}
                fields.setdefault("id", (d.get("name") or "").rsplit("/", 1)[-1])
                docs.append(fields)
            res = push({"leads": docs, "visits": []}, source="nexus-firestore-live")
            return {"ok": True, "mode": "firestore_service_account", **res}
        except Exception as exc:
            return {"ok": False, "mode": "firestore_service_account", "error": str(exc)}

    live_url = os.environ.get("NEXUS_LIVE_URL", "").strip().rstrip("/")
    if live_url:
        try:
            with urllib.request.urlopen(f"{live_url}/api/leads", timeout=10) as resp:
                data = json.loads(resp.read().decode("utf-8", errors="replace"))
            leads = data.get("leads") if isinstance(data, dict) else (data if isinstance(data, list) else [])
            res = push({"leads": leads, "visits": []}, source="nexus-domain-live")
            return {"ok": True, "mode": "live_domain_api", **res}
        except Exception as exc:
            return {"ok": False, "mode": "live_domain_api", "error": str(exc)}

    return {
        "ok": False,
        "mode": "awaiting_credentials_or_push",
        "status": get_sync_status(),
        "message": (
            "New repo Pablodd1/Task-Nexus-manager-upgraded uses Firestore project gen-lang-client-0329981830 "
            "(HTTP 403 without Service Account). Provide data/nexus-firebase-sa.json, set NEXUS_LIVE_URL, or POST to /api/nexus/push."
        ),
    }


def load_sample(path: str) -> dict:
    """One-shot: seed mc.db from data/samples/nexus_crm.json so the demo and
    the PDF work before any real Nexus client is wired."""
    data = json.load(open(path, encoding="utf-8"))
    return push({"leads": data["leads"], "visits": data["visitas"]},
                source="sample-seed")


# ── Mission Control route table ──────────────────────────────────────────────
# Integrate by adding to mission_control.py's do_POST/do_GET dispatch:
#   from server.nexus_ingest import push, summary   (path adjusted)
#   POST /api/nexus/push    -> push(json_body, source=headers.get('X-Bridge','nexus'))
#   GET  /api/nexus/summary -> summary()
ROUTES = {
    ("POST", "/api/nexus/push"): push,
    ("GET", "/api/nexus/summary"): summary,
}

if __name__ == "__main__":
    # Self-test: seed from sample, read back.
    r = load_sample("../data/samples/nexus_crm.json")
    s = summary()
    print("push:", r)
    print("leads_activos:", s["kpis"]["leads_activos"],
          "| pipeline: $", s["kpis"]["pipeline_total_estimado_usd"],
          "| visitas:", s["kpis"]["visitas_registradas"])
    assert s["kpis"]["leads_activos"] == 12, "sample has 12 leads"
    assert s["kpis"]["visitas_registradas"] == 8, "sample has 8 visits"
    print("nexus_ingest OK")
