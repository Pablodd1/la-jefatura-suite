"""
La Jefatura Suite — Live Nexus CRM Sync & Read API (`Pablodd1/Task-Nexus-manager-upgraded`)

Replaces the retired legacy `nexus-crm-global.ai.studio` IndexedDB bridge completely.
Connects directly in real time to the active Nexus CRM repository:
  - Repo: `github.com/Pablodd1/Task-Nexus-manager-upgraded` ("2 Task manager Sellers / Nexus unitec")
  - Cloud Firestore Project: `gen-lang-client-0329981830`
  - Named Firestore Database: `ai-studio-2taskmanagersell-5a8c1bad-2c9d-47c1-ba8d-c26cb9582d25`
  - Collections synced live via Firestore `:runQuery`:
      * `leads` (2,500+ UNITEC Colombia & International B2B accounts, excluding `system/deleted_records` & soft-deleted rows)
      * `users` (17 real sales advisors & admins, mapping `assignedTo` IDs -> full advisor names)
      * `tasks` (open & completed commercial follow-up tasks)

Currency normalization:
  - `Base Clientes UNITEC Colombia` ERP records store monetary fields (`valorEstimado`, `ventaUltimos90Dias`,
    `saldoCartera`, `carteraVencida`) in Colombian Pesos (`COP`), whereas international B2B quotes (`Paraguay`,
    `Argentina`, `Ecuador`, `USA`) store `valorEstimado` in `USD`.
  - Both exact native `COP` totals and `USD`-equivalent totals (`COP_PER_USD = 4200.0`) are preserved transparently.
"""
from __future__ import annotations

import json
import os
import sqlite3
import threading
import time
import urllib.request
from typing import Any

_PROD_DIR = "/root/.openclaw/workspace/mission-control"
ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_DEFAULT_DB = (
    os.path.join(_PROD_DIR, "mc.db")
    if os.path.isdir(_PROD_DIR)
    else os.path.join(ROOT_DIR, "data", "mc.db")
)
DB = os.environ.get("MC_DB_PATH") or _DEFAULT_DB

NEW_NEXUS_REPO = "github.com/Pablodd1/Task-Nexus-manager-upgraded"
NEW_NEXUS_FIRESTORE_PROJECT = os.environ.get("NEXUS_FIREBASE_PROJECT", "gen-lang-client-0329981830")
NEW_NEXUS_FIRESTORE_DB = os.environ.get(
    "NEXUS_FIRESTORE_DB",
    "ai-studio-2taskmanagersell-5a8c1bad-2c9d-47c1-ba8d-c26cb9582d25",
)
# Published Firebase Web Client API key from Pablodd1/Task-Nexus-manager-upgraded/firebase-applet-config.json
NEW_NEXUS_WEB_API_KEY = os.environ.get(
    "NEXUS_FIREBASE_API_KEY",
    "AIzaSyBI97-vP0oBbHwtFRM_zZNVeC82mVeNQGk",
)
NEXUS_SA_CANDIDATES = [
    os.environ.get("NEXUS_FIREBASE_SA_PATH", ""),
    os.path.join(ROOT_DIR, "data", "nexus-firebase-sa.json"),
    "/root/.openclaw/workspace/google_credentials/nexus-firebase-sa.json",
]
COP_PER_USD = float(os.environ.get("NEXUS_COP_PER_USD", "4200.0") or 4200.0)
AUTO_SYNC_TTL_SEC = 300.0
_SYNC_LOCK = threading.Lock()

SCHEMA = """
CREATE TABLE IF NOT EXISTS nexus_leads (
    id TEXT PRIMARY KEY,
    empresa TEXT,
    contacto TEXT,
    pais TEXT,
    etapa TEXT,
    valor_usd REAL,
    probabilidad_pct INTEGER,
    dias INTEGER,
    vendedor TEXT,
    ultima_nota TEXT,
    updated_at REAL,
    moneda TEXT DEFAULT 'USD',
    valor_original REAL DEFAULT 0,
    venta_90d_cop REAL DEFAULT 0,
    saldo_cartera_cop REAL DEFAULT 0,
    cartera_vencida_cop REAL DEFAULT 0,
    segmento TEXT DEFAULT '',
    origen TEXT DEFAULT '',
    telefono TEXT DEFAULT '',
    email TEXT DEFAULT ''
);
CREATE TABLE IF NOT EXISTS nexus_visits (
    id TEXT PRIMARY KEY,
    cliente TEXT,
    pais TEXT,
    vendedor TEXT,
    fecha TEXT,
    objetivo TEXT,
    resultado TEXT,
    nota TEXT,
    updated_at REAL
);
CREATE TABLE IF NOT EXISTS nexus_tasks (
    id TEXT PRIMARY KEY,
    title TEXT,
    lead_id TEXT,
    lead_empresa TEXT,
    due_date TEXT,
    priority TEXT,
    assigned_to TEXT,
    completed INT DEFAULT 0,
    updated_at REAL
);
CREATE TABLE IF NOT EXISTS nexus_users (
    id TEXT PRIMARY KEY,
    name TEXT,
    email TEXT,
    role TEXT,
    country TEXT,
    updated_at REAL
);
CREATE TABLE IF NOT EXISTS nexus_sync_log (
    ts REAL,
    source TEXT,
    leads INT,
    visits INT,
    status TEXT
);
"""

_EXTRA_LEAD_COLS = [
    ("moneda", "ALTER TABLE nexus_leads ADD COLUMN moneda TEXT DEFAULT 'USD'"),
    ("valor_original", "ALTER TABLE nexus_leads ADD COLUMN valor_original REAL DEFAULT 0"),
    ("venta_90d_cop", "ALTER TABLE nexus_leads ADD COLUMN venta_90d_cop REAL DEFAULT 0"),
    ("saldo_cartera_cop", "ALTER TABLE nexus_leads ADD COLUMN saldo_cartera_cop REAL DEFAULT 0"),
    ("cartera_vencida_cop", "ALTER TABLE nexus_leads ADD COLUMN cartera_vencida_cop REAL DEFAULT 0"),
    ("segmento", "ALTER TABLE nexus_leads ADD COLUMN segmento TEXT DEFAULT ''"),
    ("origen", "ALTER TABLE nexus_leads ADD COLUMN origen TEXT DEFAULT ''"),
    ("telefono", "ALTER TABLE nexus_leads ADD COLUMN telefono TEXT DEFAULT ''"),
    ("email", "ALTER TABLE nexus_leads ADD COLUMN email TEXT DEFAULT ''"),
]


def _active_db_path() -> str:
    if DB != _DEFAULT_DB:
        return DB
    return os.environ.get("MC_DB_PATH") or DB


def db() -> sqlite3.Connection:
    target = _active_db_path()
    os.makedirs(os.path.dirname(os.path.abspath(target)), exist_ok=True)
    c = sqlite3.connect(target, timeout=30.0)
    c.execute("PRAGMA busy_timeout=30000")
    c.executescript(SCHEMA)
    existing_cols = {r[1] for r in c.execute("PRAGMA table_info(nexus_leads)").fetchall()}
    for col_name, ddl in _EXTRA_LEAD_COLS:
        if col_name not in existing_cols:
            try:
                c.execute(ddl)
            except Exception:
                pass
    c.commit()
    return c


def _is_cop_record(L: dict, pais: str, origen: str, val_raw: float, venta90: float, saldo: float, vencida: float) -> bool:
    if str(L.get("moneda") or "").upper() == "COP":
        return True
    if str(L.get("moneda") or "").upper() == "USD":
        return False
    if "unitec colombia" in origen.lower():
        return True
    if pais.lower() == "colombia" and (val_raw >= 250000 or venta90 > 0 or saldo > 0 or vencida > 0 or bool(L.get("nit"))):
        return True
    return False


def _normalize_lead_record(L: dict, user_map: dict[str, str] | None = None, deleted_ids: set[str] | None = None) -> dict | None:
    """Normalize Task-Nexus-manager-upgraded Firestore leads (and direct webhook pushes)."""
    if not isinstance(L, dict):
        return None
    doc_id = str(L.get("_doc_id") or L.get("id") or "").strip()
    rec_id = str(L.get("id") or doc_id or "").strip()
    if deleted_ids and (doc_id in deleted_ids or rec_id in deleted_ids):
        return None
    if L.get("deleted") is True or L.get("isDeleted") is True:
        return None

    nombre = str(L.get("nombre") or "").strip()
    apellido = str(L.get("apellido") or "").strip()
    full_contact = (f"{nombre} {apellido}".strip()) or str(L.get("contacto") or L.get("contact") or "").strip() or "Contacto"
    empresa = str(L.get("empresa") or L.get("nombreComercial") or L.get("company") or full_contact).strip()
    pais = str(L.get("pais") or L.get("country") or "Colombia").strip()
    etapa_raw = str(L.get("etapa") or L.get("estado") or "no_contactado").strip().lower()
    if etapa_raw == "perdido":
        return None

    stage_prob = {"no_contactado": 15, "contactado": 35, "cotizacion": 65, "cerrado": 100}
    raw_v = L.get("valor_usd") if L.get("valor_usd") is not None else L.get("valorEstimado")
    try:
        val_num = float(raw_v or 0.0)
    except Exception:
        val_num = 0.0
    try:
        venta90 = float(L.get("ventaUltimos90Dias") or L.get("venta_90d_cop") or 0.0)
    except Exception:
        venta90 = 0.0
    try:
        saldo = float(L.get("saldoCartera") or L.get("saldo_cartera_cop") or 0.0)
    except Exception:
        saldo = 0.0
    try:
        vencida = float(L.get("carteraVencida") or L.get("cartera_vencida_cop") or 0.0)
    except Exception:
        vencida = 0.0

    origen = str(L.get("categoriaOrigen") or L.get("origen") or "").strip()
    segmento = str(L.get("segmentoCliente") or L.get("segmento") or "").strip()

    # If explicitly pushed with `valor_usd` (and no valorEstimado), treat as USD
    explicit_usd = (L.get("valor_usd") is not None and L.get("valorEstimado") is None)
    is_cop = False if explicit_usd else _is_cop_record(L, pais, origen, val_num, venta90, saldo, vencida)
    moneda = "COP" if is_cop else "USD"
    valor_usd = round(val_num / COP_PER_USD, 2) if is_cop else round(val_num, 2)

    prob = L.get("probabilidad_pct")
    if prob is None:
        prob = stage_prob.get(etapa_raw, 35)

    umap = user_map or {}
    assigned_id = str(L.get("assignedTo") or "").strip()
    created_id = str(L.get("createdBy") or "").strip()
    vendedor = (
        umap.get(assigned_id)
        or str(L.get("vendedor") or "").strip()
        or str(L.get("createdByName") or "").strip()
        or umap.get(created_id)
        or assigned_id
        or "Sin Asignar"
    )

    notas_val = L.get("ultima_nota")
    if not notas_val:
        raw_notas = L.get("notas")
        if isinstance(raw_notas, list) and raw_notas:
            last_n = raw_notas[-1]
            notas_val = (last_n.get("content") or last_n.get("text")) if isinstance(last_n, dict) else str(last_n)
        else:
            notas_val = L.get("detalles") or L.get("estadoClienteLabel") or ""

    try:
        dias = int(L.get("dias") if L.get("dias") is not None else (L.get("diasSinComprar") or 1))
    except Exception:
        dias = 1

    lid = rec_id or f"{empresa}|{full_contact}"
    return {
        "id": lid,
        "empresa": empresa,
        "contacto": full_contact,
        "pais": pais,
        "etapa": etapa_raw,
        "valor_usd": valor_usd,
        "probabilidad_pct": int(prob or 0),
        "dias": max(0, dias),
        "vendedor": vendedor,
        "ultima_nota": str(notas_val or "")[:500],
        "moneda": moneda,
        "valor_original": val_num,
        "venta_90d_cop": venta90,
        "saldo_cartera_cop": saldo,
        "cartera_vencida_cop": vencida,
        "segmento": segmento,
        "origen": origen,
        "telefono": str(L.get("telefono") or L.get("celular") or "").strip()[:60],
        "email": str(L.get("email") or "").strip()[:120],
    }


def push(
    payload: dict,
    source: str = "nexus",
    replace_all: bool = False,
    user_map: dict[str, str] | None = None,
    deleted_ids: set[str] | None = None,
) -> dict:
    """Bulk upsert (or atomic full-snapshot replace) into `mc.db`."""
    now = time.time()
    raw_leads = payload.get("leads") or []
    visits = payload.get("visits") or payload.get("visitas") or []
    tasks = payload.get("tasks") or []
    users = payload.get("users") or []

    umap = dict(user_map or {})
    for u in users:
        if isinstance(u, dict):
            uid = str(u.get("id") or u.get("_doc_id") or "").strip()
            uname = str(u.get("name") or u.get("username") or "").strip()
            if uid and uname:
                umap[uid] = uname

    leads = [nl for nl in (_normalize_lead_record(x, user_map=umap, deleted_ids=deleted_ids) for x in raw_leads) if nl is not None]
    c = db()
    if replace_all and leads:
        c.execute("DELETE FROM nexus_leads")
        if not visits:
            c.execute("DELETE FROM nexus_visits")
    elif source != "sample-seed":
        # Purge any leftover retired legacy sample-seed rows (`L-01`..`L-12`) automatically
        c.execute("DELETE FROM nexus_leads WHERE id GLOB 'L-[0-9][0-9]'")

    c.executemany(
        """INSERT INTO nexus_leads (
               id, empresa, contacto, pais, etapa, valor_usd, probabilidad_pct, dias,
               vendedor, ultima_nota, updated_at, moneda, valor_original, venta_90d_cop,
               saldo_cartera_cop, cartera_vencida_cop, segmento, origen, telefono, email
           ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
           ON CONFLICT(id) DO UPDATE SET
               empresa=excluded.empresa,
               contacto=excluded.contacto,
               pais=excluded.pais,
               etapa=excluded.etapa,
               valor_usd=excluded.valor_usd,
               probabilidad_pct=excluded.probabilidad_pct,
               dias=excluded.dias,
               vendedor=excluded.vendedor,
               ultima_nota=excluded.ultima_nota,
               updated_at=excluded.updated_at,
               moneda=excluded.moneda,
               valor_original=excluded.valor_original,
               venta_90d_cop=excluded.venta_90d_cop,
               saldo_cartera_cop=excluded.saldo_cartera_cop,
               cartera_vencida_cop=excluded.cartera_vencida_cop,
               segmento=excluded.segmento,
               origen=excluded.origen,
               telefono=excluded.telefono,
               email=excluded.email""",
        [
            (
                L["id"], L["empresa"], L["contacto"], L["pais"], L["etapa"], L["valor_usd"],
                L["probabilidad_pct"], L["dias"], L["vendedor"], L["ultima_nota"], now,
                L["moneda"], L["valor_original"], L["venta_90d_cop"], L["saldo_cartera_cop"],
                L["cartera_vencida_cop"], L["segmento"], L["origen"], L["telefono"], L["email"],
            )
            for L in leads
        ],
    )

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
             V.get("nota"), now),
        )

    if users:
        if replace_all:
            c.execute("DELETE FROM nexus_users")
        for u in users:
            if not isinstance(u, dict):
                continue
            uid = str(u.get("id") or u.get("_doc_id") or "").strip()
            if not uid:
                continue
            c.execute(
                "INSERT INTO nexus_users VALUES(?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET "
                "name=excluded.name, email=excluded.email, role=excluded.role, country=excluded.country, updated_at=excluded.updated_at",
                (uid, str(u.get("name") or ""), str(u.get("email") or ""), str(u.get("role") or "sales"), str(u.get("country") or ""), now),
            )

    if tasks:
        if replace_all:
            c.execute("DELETE FROM nexus_tasks")
        for t in tasks:
            if not isinstance(t, dict) or t.get("deleted") is True:
                continue
            tid = str(t.get("id") or t.get("_doc_id") or "").strip()
            if not tid:
                continue
            ass_raw = str(t.get("assignedTo") or "").strip()
            ass_name = umap.get(ass_raw) or ass_raw or "Equipo"
            c.execute(
                "INSERT INTO nexus_tasks VALUES(?,?,?,?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET "
                "title=excluded.title, lead_id=excluded.lead_id, lead_empresa=excluded.lead_empresa, "
                "due_date=excluded.due_date, priority=excluded.priority, assigned_to=excluded.assigned_to, "
                "completed=excluded.completed, updated_at=excluded.updated_at",
                (
                    tid,
                    str(t.get("title") or "")[:300],
                    str(t.get("leadId") or ""),
                    str(t.get("leadEmpresa") or t.get("leadNombre") or "")[:160],
                    str(t.get("dueDate") or ""),
                    str(t.get("priority") or "medium"),
                    ass_name,
                    1 if t.get("completed") else 0,
                    now,
                ),
            )

    c.execute("INSERT INTO nexus_sync_log VALUES(?,?,?,?,?)", (now, source, len(leads), len(visits), "ok"))
    c.commit()
    c.close()
    return {"ok": True, "leads": len(leads), "visits": len(visits), "tasks": len(tasks), "users": len(users)}


def _parse_fs_value(v: Any) -> Any:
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
    if "timestampValue" in v:
        return v["timestampValue"]
    if "arrayValue" in v:
        return [_parse_fs_value(x) for x in (v["arrayValue"].get("values") or [])]
    if "mapValue" in v:
        return {k: _parse_fs_value(val) for k, val in ((v["mapValue"].get("fields") or {}).items())}
    return None


def _firestore_run_query(collection_id: str, limit: int = 5000, bearer_token: str = "", where_filter: dict | None = None) -> list[dict]:
    base = (
        f"https://firestore.googleapis.com/v1/projects/{NEW_NEXUS_FIRESTORE_PROJECT}"
        f"/databases/{NEW_NEXUS_FIRESTORE_DB}/documents:runQuery"
    )
    require_sa = os.environ.get("REQUIRE_NEXUS_SA", "").strip().lower() in ("1", "true", "yes")
    if not bearer_token and (require_sa or not NEW_NEXUS_WEB_API_KEY):
        raise RuntimeError("sa_credentials_required")
    url = base if bearer_token else f"{base}?key={NEW_NEXUS_WEB_API_KEY}"
    sq: dict[str, Any] = {"from": [{"collectionId": collection_id}], "limit": int(limit)}
    if where_filter:
        sq["where"] = where_filter
    headers = {"Content-Type": "application/json"}
    if bearer_token:
        headers["Authorization"] = f"Bearer {bearer_token}"
    req = urllib.request.Request(url, data=json.dumps({"structuredQuery": sq}).encode("utf-8"), headers=headers)
    with urllib.request.urlopen(req, timeout=20) as resp:
        rows = json.loads(resp.read().decode("utf-8", errors="replace"))
    docs: list[dict] = []
    for r in rows if isinstance(rows, list) else []:
        d = r.get("document")
        if not d:
            continue
        fields = {k: _parse_fs_value(val) for k, val in (d.get("fields") or {}).items()}
        fields["_doc_id"] = (d.get("name") or "").rsplit("/", 1)[-1]
        fields.setdefault("id", fields["_doc_id"])
        docs.append(fields)
    return docs


def _find_nexus_sa_path() -> str:
    for p in NEXUS_SA_CANDIDATES:
        if p and os.path.isfile(p):
            return p
    return ""


def sync_live_nexus() -> dict:
    """Pull real-time leads, advisors, tasks & soft-delete list from Pablodd1/Task-Nexus-manager-upgraded."""
    if not _SYNC_LOCK.acquire(blocking=False):
        return {"ok": True, "mode": "sync_in_progress"}
    try:
        bearer = ""
        sa_path = _find_nexus_sa_path()
        if sa_path:
            try:
                from google.auth.transport.requests import Request as GRequest
                from google.oauth2 import service_account

                creds = service_account.Credentials.from_service_account_file(
                    sa_path, scopes=["https://www.googleapis.com/auth/datastore"]
                )
                creds.refresh(GRequest())
                bearer = creds.token or ""
            except Exception as sa_exc:
                # H1: Never silently downgrade a configured Service Account failure to the public browser API key
                return {"ok": False, "mode": "sa_token_refresh_failed", "error": str(sa_exc)[:240]}

        # H1: Require bearer token (never silently run unauthenticated / key-only when SA is required or key is empty)
        require_sa = os.environ.get("REQUIRE_NEXUS_SA", "").strip().lower() in ("1", "true", "yes")
        if not bearer and (require_sa or not NEW_NEXUS_WEB_API_KEY):
            return {"ok": False, "mode": "sa_credentials_required", "error": "NEXUS workload identity (service account) required"}

        # 1. Direct Cloud Firestore :runQuery on gen-lang-client-0329981830 / ai-studio-2taskmanagersell-*
        try:
            users = _firestore_run_query("users", limit=300, bearer_token=bearer)
            del_ref = (
                f"projects/{NEW_NEXUS_FIRESTORE_PROJECT}/databases/{NEW_NEXUS_FIRESTORE_DB}"
                "/documents/system/deleted_records"
            )
            del_docs = _firestore_run_query(
                "system",
                limit=5,
                bearer_token=bearer,
                where_filter={
                    "fieldFilter": {
                        "field": {"fieldPath": "__name__"},
                        "op": "EQUAL",
                        "value": {"referenceValue": del_ref},
                    }
                },
            )
            deleted_ids: set[str] = set()
            for dd in del_docs:
                for x in dd.get("deletedLeadIds") or []:
                    deleted_ids.add(str(x))

            leads = _firestore_run_query("leads", limit=6000, bearer_token=bearer)
            tasks = _firestore_run_query("tasks", limit=1000, bearer_token=bearer)

            res = push(
                {"leads": leads, "users": users, "tasks": tasks, "visits": []},
                source="task-nexus-firestore-live",
                replace_all=True,
                deleted_ids=deleted_ids,
            )
            return {
                "ok": True,
                "mode": "firestore_live_runquery",
                "repo": NEW_NEXUS_REPO,
                "firestore_project": NEW_NEXUS_FIRESTORE_PROJECT,
                "firestore_database": NEW_NEXUS_FIRESTORE_DB,
                "deleted_excluded": len(deleted_ids),
                **res,
            }
        except Exception as fs_err:
            live_url = os.environ.get("NEXUS_LIVE_URL", "").strip().rstrip("/")
            if live_url:
                try:
                    with urllib.request.urlopen(f"{live_url}/api/leads", timeout=10) as resp:
                        data = json.loads(resp.read().decode("utf-8", errors="replace"))
                    leads = data.get("leads") if isinstance(data, dict) else (data if isinstance(data, list) else [])
                    res = push({"leads": leads, "visits": []}, source="nexus-domain-live", replace_all=True)
                    return {"ok": True, "mode": "live_domain_api", **res}
                except Exception as dom_err:
                    return {"ok": False, "error": f"Firestore: {fs_err} | Domain: {dom_err}"}
            return {"ok": False, "mode": "firestore_live_runquery", "error": str(fs_err)}
    finally:
        try:
            _SYNC_LOCK.release()
        except Exception:
            pass


def get_sync_status(last_sync_row=None) -> dict:
    sa_path = _find_nexus_sa_path()
    live_url = os.environ.get("NEXUS_LIVE_URL", "").strip()
    if last_sync_row is None:
        try:
            c = db()
            last_sync_row = c.execute(
                "SELECT ts, source, leads, visits, status FROM nexus_sync_log ORDER BY ts DESC LIMIT 1"
            ).fetchone()
            c.close()
        except Exception:
            last_sync_row = None
    last_src = last_sync_row[1] if last_sync_row else "uninitialized"
    last_ts = float(last_sync_row[0]) if (last_sync_row and last_sync_row[0]) else None
    return {
        "new_repo": NEW_NEXUS_REPO,
        "legacy_nexus_retired": True,
        "firestore_project": NEW_NEXUS_FIRESTORE_PROJECT,
        "firestore_database": NEW_NEXUS_FIRESTORE_DB,
        "live_connected": last_src == "task-nexus-firestore-live",
        "service_account_configured": bool(sa_path),
        "live_domain_configured": bool(live_url),
        "live_domain_url": live_url or None,
        "active_source": last_src,
        "fx_cop_per_usd": COP_PER_USD,
        "last_sync_ts": last_ts,
        "last_sync_human": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(last_ts)) if last_ts else None,
        "last_sync_leads": int(last_sync_row[2]) if (last_sync_row and last_sync_row[2] is not None) else 0,
        "push_webhook": "/api/nexus/push",
        "how_it_pulls": (
            f"Live Cloud Firestore :runQuery from {NEW_NEXUS_REPO} "
            f"(project {NEW_NEXUS_FIRESTORE_PROJECT} / db {NEW_NEXUS_FIRESTORE_DB}), auto-refreshed every 5 min."
        ),
    }


def _maybe_auto_sync() -> None:
    """Auto-sync from live Firestore when operating on the primary DB (skips isolated unit-test temp DBs)."""
    cur_db = os.path.abspath(_active_db_path())
    if cur_db != os.path.abspath(_DEFAULT_DB):
        return
    try:
        c = db()
        last_sync = c.execute("SELECT ts, source, leads FROM nexus_sync_log ORDER BY ts DESC LIMIT 1").fetchone()
        lead_cnt = c.execute("SELECT COUNT(*) FROM nexus_leads").fetchone()[0]
        c.close()
    except Exception:
        return

    now = time.time()
    last_src = last_sync[1] if last_sync else ""
    last_ts = float(last_sync[0]) if (last_sync and last_sync[0]) else 0.0

    # Synchronous initial pull if DB is empty or still holds retired sample-seed data
    if lead_cnt == 0 or last_src == "sample-seed":
        sync_live_nexus()
    elif (now - last_ts) > AUTO_SYNC_TTL_SEC:
        threading.Thread(target=sync_live_nexus, daemon=True).start()


def summary(auto_sync: bool = True) -> dict:
    """Aggregate real Nexus CRM pipeline, Colombia A/R (COP), international quotes (USD), advisors & tasks."""
    if auto_sync:
        _maybe_auto_sync()

    c = db()
    stages = c.execute(
        "SELECT etapa, COUNT(*), COALESCE(SUM(valor_usd),0) FROM nexus_leads GROUP BY etapa"
    ).fetchall()
    countries = c.execute(
        "SELECT pais, COUNT(*), COALESCE(SUM(valor_usd),0) FROM nexus_leads GROUP BY pais ORDER BY 2 DESC, 3 DESC"
    ).fetchall()
    sellers = c.execute(
        "SELECT vendedor, SUM(CASE WHEN etapa='cerrado' THEN 1 ELSE 0 END), "
        "COALESCE(SUM(valor_usd),0), "
        "ROUND(100.0*SUM(CASE WHEN etapa='cerrado' THEN 1 ELSE 0 END)/MAX(1,COUNT(*)),1), "
        "COUNT(*), COALESCE(SUM(cartera_vencida_cop),0), COALESCE(SUM(venta_90d_cop),0) "
        "FROM nexus_leads GROUP BY vendedor ORDER BY 3 DESC LIMIT 20"
    ).fetchall()
    totals = c.execute(
        "SELECT COUNT(*), COALESCE(SUM(valor_usd),0), "
        "COALESCE(SUM(CASE WHEN etapa='cerrado' THEN valor_usd ELSE 0 END),0), "
        "COALESCE(SUM(venta_90d_cop),0), COALESCE(SUM(saldo_cartera_cop),0), "
        "COALESCE(SUM(cartera_vencida_cop),0), "
        "COALESCE(SUM(CASE WHEN moneda='USD' THEN valor_original ELSE 0 END),0), "
        "SUM(CASE WHEN segmento='activo' THEN 1 ELSE 0 END), "
        "SUM(CASE WHEN segmento='en_riesgo' THEN 1 ELSE 0 END), "
        "SUM(CASE WHEN segmento='inactivo' THEN 1 ELSE 0 END), "
        "SUM(CASE WHEN lower(pais)!='colombia' THEN 1 ELSE 0 END) "
        "FROM nexus_leads"
    ).fetchone()
    origins = c.execute(
        "SELECT CASE WHEN origen='' THEN 'Directo' ELSE origen END, COUNT(*) FROM nexus_leads GROUP BY 1 ORDER BY 2 DESC"
    ).fetchall()
    visits = c.execute("SELECT COUNT(*) FROM nexus_visits").fetchone()[0]
    open_tasks_cnt = c.execute("SELECT COUNT(*) FROM nexus_tasks WHERE completed=0").fetchone()[0]
    users_cnt = c.execute("SELECT COUNT(*) FROM nexus_users").fetchone()[0]
    nexus_open_tasks = [
        dict(zip(("id", "title", "lead_id", "lead_empresa", "due_date", "priority", "assigned_to", "completed"), r))
        for r in c.execute(
            "SELECT id, title, lead_id, lead_empresa, due_date, priority, assigned_to, completed "
            "FROM nexus_tasks WHERE completed=0 ORDER BY due_date ASC LIMIT 12"
        ).fetchall()
    ]
    recent_visits = [
        dict(zip(("id", "cliente", "pais", "vendedor", "fecha", "objetivo", "resultado", "nota", "updated_at"), r))
        for r in c.execute("SELECT * FROM nexus_visits ORDER BY fecha DESC LIMIT 8")
    ]
    top_leads = [
        dict(
            zip(
                (
                    "id", "empresa", "contacto", "pais", "etapa", "valor_usd",
                    "probabilidad_pct", "dias", "vendedor", "ultima_nota",
                    "moneda", "valor_original", "venta_90d_cop", "cartera_vencida_cop", "segmento",
                ),
                r,
            )
        )
        for r in c.execute(
            "SELECT id, empresa, contacto, pais, etapa, valor_usd, probabilidad_pct, dias, vendedor, ultima_nota, "
            "moneda, valor_original, venta_90d_cop, cartera_vencida_cop, segmento "
            "FROM nexus_leads ORDER BY valor_usd DESC LIMIT 12"
        )
    ]
    last_sync = c.execute(
        "SELECT ts, source, leads, visits, status FROM nexus_sync_log ORDER BY ts DESC LIMIT 1"
    ).fetchone()
    c.close()

    st = get_sync_status(last_sync_row=last_sync)
    venta_90d_cop = float(totals[3] or 0.0)
    saldo_cartera_cop = float(totals[4] or 0.0)
    cartera_vencida_cop = float(totals[5] or 0.0)
    intl_pipeline_usd = float(totals[6] or 0.0)

    return {
        "source": st["active_source"],
        "sync_status": st,
        "kpis": {
            "leads_activos": int(totals[0] or 0),
            "pipeline_total_estimado_usd": round(float(totals[1] or 0.0), 2),
            "ventas_cerradas_total_usd": round(float(totals[2] or 0.0), 2),
            "visitas_registradas": int(visits or 0),
            "ventas_90d_cop": round(venta_90d_cop, 0),
            "ventas_90d_usd_eq": round(venta_90d_cop / COP_PER_USD, 2),
            "saldo_cartera_cop": round(saldo_cartera_cop, 0),
            "saldo_cartera_usd_eq": round(saldo_cartera_cop / COP_PER_USD, 2),
            "cartera_vencida_cop": round(cartera_vencida_cop, 0),
            "cartera_vencida_usd_eq": round(cartera_vencida_cop / COP_PER_USD, 2),
            "pipeline_internacional_usd": round(intl_pipeline_usd, 2),
            "clientes_activos_comprando": int(totals[7] or 0),
            "clientes_en_riesgo": int(totals[8] or 0),
            "clientes_inactivos": int(totals[9] or 0),
            "leads_internacionales": int(totals[10] or 0),
            "tareas_abiertas_nexus": int(open_tasks_cnt or 0),
            "asesores_registrados": int(users_cnt or 0),
            "fx_cop_per_usd": COP_PER_USD,
        },
        "por_origen": [{"origen": o, "count": cnt} for o, cnt in origins],
        "pipeline_por_etapa": [{"etapa": s, "count": n, "valor_usd": round(float(v or 0), 2)} for s, n, v in stages],
        "pipeline_por_pais": [{"pais": p, "leads": n, "valor_usd": round(float(v or 0), 2)} for p, n, v in countries],
        "top_vendedores": [
            {
                "nombre": n,
                "cerrados": int(w or 0),
                "pipeline_usd": round(float(v or 0), 2),
                "conversion_pct": float(r or 0.0),
                "leads_asignados": int(cnt or 0),
                "cartera_vencida_cop": round(float(venc or 0), 0),
                "venta_90d_cop": round(float(v90 or 0), 0),
            }
            for n, w, v, r, cnt, venc, v90 in sellers
        ],
        "nexus_tasks": nexus_open_tasks,
        "visitas_recientes": recent_visits,
        "top_leads": top_leads,
    }


def load_sample(path: str) -> dict:
    """Deprecated compatibility stub — attempts live Firestore sync first instead of retired sample seed."""
    live = sync_live_nexus()
    if live.get("ok"):
        return live
    if os.path.isfile(path):
        data = json.load(open(path, encoding="utf-8"))
        return push({"leads": data.get("leads", []), "visits": data.get("visitas", [])}, source="fallback-offline")
    return {"ok": False, "leads": 0, "visits": 0}


ROUTES = {
    ("POST", "/api/nexus/push"): push,
    ("POST", "/api/nexus/sync"): sync_live_nexus,
    ("GET", "/api/nexus/summary"): summary,
    ("GET", "/api/nexus/status"): get_sync_status,
}

if __name__ == "__main__":
    res = sync_live_nexus()
    s = summary(auto_sync=False)
    print("sync:", res)
    print("kpis:", json.dumps(s["kpis"], indent=2, ensure_ascii=False))
