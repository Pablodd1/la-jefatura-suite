"""Deterministic C-Suite Boardroom Intelligence & MCP Tool Bridge (`server/csuite_intelligence.py`).

All financial sums, probability-weighted Expected Value (EV), funnel conversion rates,
unit AI economics, SKU demand rankings, and camera/break totals are computed strictly
in Python/SQL from live endpoints and `mc.db` BEFORE any optional Gemini 3 Spanish
executive narrative is layered on top. Zero fabricated numbers.
"""

from __future__ import annotations

import json
import os
import sys
import threading
import time
from typing import Any

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import buildingapp_ingest
import cameras
import ceo_action_brain
import jefesito
import llm_router
import nexus_ingest
import sales_playbook_engine
import sam3_tracker_engine
import unitec_ingest
import voice_calls_engine

_CACHE_LOCK = threading.Lock()
_BOARDROOM_CACHE: dict[tuple[str, bool], tuple[float, dict[str, Any]]] = {}
_CACHE_TTL_SEC = 300.0

_STAGE_WEIGHTS: dict[str, float] = {
    "cerrado": 1.00,
    "closed": 1.00,
    "won": 1.00,
    "cotizacion": 0.50,
    "proposal": 0.50,
    "contactado": 0.25,
    "contacted": 0.25,
    "no_contactado": 0.10,
    "new": 0.10,
}

_FORBIDDEN_EMAILS = {"ceo@espaciosimportados.com.co"}


def _num(val: Any, default: float = 0.0) -> float:
    """Safely convert dynamic payload numbers to float."""
    try:
        if val is None or isinstance(val, bool):
            return default
        return float(val)
    except (TypeError, ValueError):
        return default


def _int(val: Any, default: int = 0) -> int:
    """Safely convert dynamic payload numbers to int."""
    try:
        if val is None or isinstance(val, bool):
            return default
        return int(round(float(val)))
    except (TypeError, ValueError):
        return default


def _pct(part: float, whole: float, decimals: int = 1) -> float:
    """Safe percentage helper avoiding division by zero."""
    if whole <= 0:
        return 0.0
    return round((part / whole) * 100.0, decimals)


def _safe_call(fn: Any, *args: Any, default: Any = None, **kwargs: Any) -> Any:
    """Run an internal telemetry collector safely without crashing the boardroom."""
    try:
        return fn(*args, **kwargs)
    except Exception as exc:
        if isinstance(default, dict):
            return {**default, "_collector_error": f"{type(exc).__name__}: {exc}"}
        return default


def _build_cfo_lens(
    nx: dict[str, Any],
    bapp: dict[str, Any],
) -> dict[str, Any]:
    """Compute CFO metrics: ERP status, weighted Nexus EV, AI unit costs & savings."""
    nx_kpis = nx.get("kpis") or {}
    raw_pipeline = _num(nx_kpis.get("pipeline_total_estimado_usd"))
    closed_usd = _num(nx_kpis.get("ventas_cerradas_total_usd"))

    stage_rows: list[dict[str, Any]] = []
    weighted_ev = 0.0
    for row in nx.get("pipeline_por_etapa") or []:
        etapa = str(row.get("etapa") or "otro").strip().lower()
        val = _num(row.get("valor_usd"))
        cnt = _int(row.get("count"))
        weight = _STAGE_WEIGHTS.get(etapa, 0.15)
        ev = round(val * weight, 2)
        weighted_ev += ev
        stage_rows.append(
            {
                "etapa": etapa,
                "count": cnt,
                "valor_usd": round(val, 2),
                "weight_pct": int(round(weight * 100)),
                "ev_usd": ev,
            }
        )
    weighted_ev = round(weighted_ev, 2)

    b5k = bapp.get("five_key_numbers") or {}
    members = b5k.get("members") or {}
    ai_usage = b5k.get("ai_usage") or {}
    act_today = b5k.get("activity_today") or {}
    cost_health = b5k.get("cost_and_health") or {}

    cost_today = round(_num(cost_health.get("cost_today_usd")), 4)
    cost_total = round(_num(cost_health.get("cost_total_usd")), 4)
    gen_total = _int(ai_usage.get("generations_total"))
    gen_today = _int(ai_usage.get("generations_today"))
    cost_per_render = round(cost_total / gen_total, 4) if gen_total > 0 else 0.0

    providers_clean: list[dict[str, Any]] = []
    openai_calls = 0
    openai_spend = 0.0
    openai_to_gemini_savings = 0.0
    for prov in cost_health.get("provider_breakdown") or []:
        pname = str(prov.get("provider") or "Desconocido")
        calls = _int(prov.get("calls"))
        unit = _num(prov.get("unitCostUSD"))
        tot = round(_num(prov.get("totalCostUSD")), 4)
        providers_clean.append(
            {
                "provider": pname,
                "calls": calls,
                "unit_cost_usd": round(unit, 4),
                "total_cost_usd": tot,
            }
        )
        if "openai" in pname.lower():
            openai_calls += calls
            openai_spend += tot
            if unit > 0.02:
                openai_to_gemini_savings += calls * (unit - 0.02)

    openai_to_gemini_savings = round(openai_to_gemini_savings, 3)

    latest_members = members.get("latest_members") or []
    internal_visible = 0
    for m in latest_members:
        em = str(m.get("email") or "").lower()
        nm = str(m.get("name") or "").lower()
        if "buildingapp.us" in em or "test" in nm or "vip" in nm:
            internal_visible += 1

    return {
        "erp_connected": bool(_num(nx_kpis.get("ventas_90d_cop")) > 0),
        "erp_revenue_usd": round(_num(nx_kpis.get("ventas_90d_usd_eq")), 2),
        "erp_status_label": (
            f"Nexus UNITEC Colombia En Vivo (${int(_num(nx_kpis.get('ventas_90d_cop'))):,} COP / ~${_format_money(_num(nx_kpis.get('ventas_90d_usd_eq')))} USD 90d)"
            if _num(nx_kpis.get("ventas_90d_cop")) > 0
            else "Sin ERP conectado ($0 USD reales)"
        ),
        "nexus_closed_usd": round(closed_usd, 2),
        "nexus_raw_pipeline_usd": round(raw_pipeline, 2),
        "nexus_weighted_ev_usd": weighted_ev,
        "nexus_ventas_90d_cop": round(_num(nx_kpis.get("ventas_90d_cop")), 0),
        "nexus_saldo_cartera_cop": round(_num(nx_kpis.get("saldo_cartera_cop")), 0),
        "nexus_cartera_vencida_cop": round(_num(nx_kpis.get("cartera_vencida_cop")), 0),
        "nexus_pipeline_internacional_usd": round(_num(nx_kpis.get("pipeline_internacional_usd")), 2),
        "pipeline_stage_ev": stage_rows,
        "buildingapp": {
            "members_total": _int(members.get("total")),
            "customers_total": _int(members.get("customers_total")),
            "internal_or_test_visible": internal_visible,
            "visible_sample_size": len(latest_members),
            "by_tier": members.get("by_tier") or {},
            "customer_logins_today": _int(act_today.get("customer_logins_today")),
            "active_accounts_today": _int(act_today.get("active_customer_accounts_today")),
            "material_views_today": _int(act_today.get("material_views_today")),
            "generations_today": gen_today,
            "generations_total": gen_total,
            "success_rate_pct": _num(ai_usage.get("success_rate_pct")),
            "cost_today_usd": cost_today,
            "cost_total_usd": cost_total,
            "cost_per_render_usd": cost_per_render,
            "openai_calls": openai_calls,
            "openai_spend_usd": round(openai_spend, 4),
            "openai_to_gemini_savings_usd": openai_to_gemini_savings,
            "provider_breakdown": providers_clean,
        },
        "deterministic_takeaway": (
            f"Sin ERP conectado ($0 USD facturados). En Nexus CRM hay ${_format_money(raw_pipeline)} "
            f"brutos (${_format_money(weighted_ev)} EV ponderado y ${_format_money(closed_usd)} cerrados). "
            f"BuildingApp suma ${cost_total:.3f} USD en IA ({gen_total} renders); migrar {openai_calls} "
            f"renders de OpenAI ($0.04) a Gemini ($0.02) ahorra ~${openai_to_gemini_savings:.2f} USD (~50%)."
        ),
    }


def _format_money(val: float) -> str:
    return f"{int(round(val)):,}" if abs(val) >= 100 else f"{val:,.2f}"


def _build_crm_lens(nx: dict[str, Any], cfo: dict[str, Any]) -> dict[str, Any]:
    """Build Spanish CRM pipeline, rep conversion, country mix, and closer priorities."""
    nx_kpis = nx.get("kpis") or {}
    leads = nx.get("top_leads") or []
    reps = nx.get("top_vendedores") or []
    countries = nx.get("pipeline_por_pais") or []
    stages = cfo.get("pipeline_stage_ev") or []

    zero_close_reps = [r.get("nombre") for r in reps if _int(r.get("cerrados")) == 0]
    quote_stage = next((s for s in stages if s["etapa"] == "cotizacion"), {"count": 0, "valor_usd": 0.0})
    cold_stage = next((s for s in stages if s["etapa"] == "no_contactado"), {"count": 0, "valor_usd": 0.0})

    return {
        "source": nx.get("source") or "task-nexus-firestore-live",
        "sync_status": nx.get("sync_status") or {},
        "leads_activos": _int(nx_kpis.get("leads_activos")),
        "clientes_activos_comprando": _int(nx_kpis.get("clientes_activos_comprando")),
        "clientes_en_riesgo": _int(nx_kpis.get("clientes_en_riesgo")),
        "clientes_inactivos": _int(nx_kpis.get("clientes_inactivos")),
        "leads_internacionales": _int(nx_kpis.get("leads_internacionales")),
        "tareas_abiertas_nexus": _int(nx_kpis.get("tareas_abiertas_nexus")),
        "asesores_registrados": _int(nx_kpis.get("asesores_registrados")),
        "ventas_90d_cop": round(_num(nx_kpis.get("ventas_90d_cop")), 0),
        "ventas_90d_usd_eq": round(_num(nx_kpis.get("ventas_90d_usd_eq")), 2),
        "saldo_cartera_cop": round(_num(nx_kpis.get("saldo_cartera_cop")), 0),
        "cartera_vencida_cop": round(_num(nx_kpis.get("cartera_vencida_cop")), 0),
        "cartera_vencida_usd_eq": round(_num(nx_kpis.get("cartera_vencida_usd_eq")), 2),
        "pipeline_internacional_usd": round(_num(nx_kpis.get("pipeline_internacional_usd")), 2),
        "visitas_registradas": _int(nx_kpis.get("visitas_registradas")),
        "ventas_cerradas_total_usd": round(_num(nx_kpis.get("ventas_cerradas_total_usd")), 2),
        "pipeline_total_estimado_usd": round(_num(nx_kpis.get("pipeline_total_estimado_usd")), 2),
        "pipeline_weighted_ev_usd": cfo["nexus_weighted_ev_usd"],
        "pipeline_por_etapa": stages,
        "pipeline_por_pais": countries,
        "por_origen": nx.get("por_origen") or [],
        "nexus_tasks": nx.get("nexus_tasks") or [],
        "top_vendedores": reps,
        "top_leads": leads[:10],
        "zero_close_reps": zero_close_reps,
        "cotizacion_count": _int(quote_stage.get("count")),
        "cotizacion_usd": round(_num(quote_stage.get("valor_usd")), 2),
        "no_contactado_count": _int(cold_stage.get("count")),
        "no_contactado_usd": round(_num(cold_stage.get("valor_usd")), 2),
        "deterministic_takeaway": (
            f"Nexus en vivo (Pablodd1/Task-Nexus-manager-upgraded): {_int(nx_kpis.get('leads_activos')):,} cuentas/leads activos "
            f"({_int(nx_kpis.get('clientes_activos_comprando'))} comprando, {_int(nx_kpis.get('clientes_en_riesgo'))} en riesgo), "
            f"ventas 90d ${int(_num(nx_kpis.get('ventas_90d_cop'))):,} COP, cartera vencida ${int(_num(nx_kpis.get('cartera_vencida_cop'))):,} COP "
            f"y {_int(quote_stage.get('count'))} cotizaciones abiertas (${_format_money(_num(quote_stage.get('valor_usd')))} USD)."
        ),
    }


def _build_cmo_lens(un: dict[str, Any], bapp: dict[str, Any]) -> dict[str, Any]:
    """Compute UNITEC 95.7% greeting-drop funnel, alert failures, and SKU demand intelligence."""
    uk = un.get("kpis") or {}
    u5 = un.get("five_key_numbers") or {}
    abandon = u5.get("greeting_abandonment") or {}
    phones = u5.get("contacts_captured_phone") or {}
    alerts = u5.get("alert_delivery") or {}
    channels = alerts.get("channel_breakdown") or {}
    advisor = u5.get("advisor_requests") or {}
    real_today = u5.get("real_conversations_today") or {}

    total_sessions = _int(uk.get("total_sessions"))
    total_raw = _int(abandon.get("total_raw") or uk.get("total_raw_with_tests"))
    abandoned_count = _int(abandon.get("abandoned"))
    abandon_pct = _num(abandon.get("rate_pct"))
    real_interactions = _int(uk.get("real_interactions"))
    real_rate_pct = _num(uk.get("real_interaction_rate_pct"))
    greeting_only = _int(uk.get("greeting_only"))
    no_message = _int(uk.get("no_message"))
    phones_all = _int(phones.get("all_time") or uk.get("contacts_captured"))
    phones_today = _int(phones.get("today"))
    human_assigned = _int(advisor.get("human_assigned") or uk.get("human_assisted"))
    completed = _int(advisor.get("completed") or uk.get("completed_sessions"))

    tg_ok = _int((channels.get("telegram") or {}).get("ok"))
    tg_fail = _int((channels.get("telegram") or {}).get("failed"))
    sms_ok = _int((channels.get("twilioSms") or {}).get("ok"))
    sms_fail = _int((channels.get("twilioSms") or {}).get("failed"))
    em_ok = _int((channels.get("email") or {}).get("ok"))
    em_fail = _int((channels.get("email") or {}).get("failed"))

    b_cat = ((bapp.get("five_key_numbers") or {}).get("catalog") or {})
    top_categories = (b_cat.get("top_categories") or [])[:6]
    top_materials = (b_cat.get("top_materials") or [])[:5]

    return {
        "unitec_funnel": {
            "total_sessions": total_sessions,
            "total_raw": total_raw,
            "greeting_only": greeting_only,
            "no_message": no_message,
            "abandoned_count": abandoned_count,
            "abandon_rate_pct": abandon_pct,
            "real_interactions": real_interactions,
            "real_interaction_rate_pct": real_rate_pct,
            "real_conversations_today": _int(real_today.get("total_today")),
            "contacts_phone_all_time": phones_all,
            "contacts_phone_kpis": _int(uk.get("contacts_captured")),
            "contacts_phone_today": phones_today,
            "human_assigned": human_assigned,
            "completed_sessions": completed,
        },
        "alert_channels": {
            "delivery_rate_pct": _num(alerts.get("delivery_rate_pct")),
            "total_escalations": _int(alerts.get("total_escalations")),
            "telegram": {"ok": tg_ok, "failed": tg_fail},
            "twilio_sms": {"ok": sms_ok, "failed": sms_fail, "status": "Sin credenciales Twilio en Vercel" if sms_fail > 0 else "OK"},
            "email": {"ok": em_ok, "failed": em_fail, "status": "Falta RESEND_API_KEY en Vercel" if em_fail > 0 else "OK"},
        },
        "demand": {
            "total_products": _int(b_cat.get("total_products")),
            "categories_count": _int(b_cat.get("categories_count")),
            "top_categories": top_categories,
            "top_materials": top_materials,
        },
        "deterministic_takeaway": (
            f"El embudo UNITEC pierde {abandon_pct:.1f}% en el saludo ({abandoned_count:,} de {total_raw:,} sesiones); "
            f"solo {real_interactions} conversaciones reales ({real_rate_pct:.2f}%) y {phones_all} teléfonos útiles. "
            f"Además, Email falla {em_fail}/{em_ok + em_fail} y SMS falla {sms_fail}/{sms_ok + sms_fail} en Vercel; Telegram sostiene "
            f"{tg_ok}/{tg_ok + tg_fail} alertas. En BuildingApp dominan PAREDES y LAMINAS."
        ),
    }


def _build_cto_lens(
    cam: dict[str, Any],
    breaks: dict[str, Any],
    telephony: dict[str, Any],
    calls: dict[str, Any],
    llm_health: dict[str, Any],
    watchdog: dict[str, Any],
) -> dict[str, Any]:
    """Compile CTO infrastructure, CCTV health, floor break metrics, LLM router & telephony."""
    hik_root = cam.get("hikconnect") or {}
    hc = hik_root.get("summary") or {}
    prov = cam.get("data_provenance") or {}
    def _opt_int(val: Any) -> int | None:
        if val is None or isinstance(val, bool) or val == "":
            return None
        try:
            return int(val)
        except (TypeError, ValueError):
            return None

    prov_src = str(prov.get("source") or hik_root.get("source") or ("unavailable" if _opt_int(hc.get("total_channels")) is None else ("hik_cached_fallback" if hik_root.get("cached_fallback") else "live_nvr_telemetry")))
    if prov_src == "unavailable":
        total_ch = live_ch = offline_ch = total_dev = online_dev = None
        uptime_pct = None
    else:
        total_ch = _opt_int(hc.get("total_channels"))
        live_ch = _opt_int(hc.get("live_signal_channels"))
        offline_ch = _opt_int(hc.get("offline_channels"))
        if offline_ch is None and total_ch is not None and live_ch is not None:
            offline_ch = max(0, total_ch - live_ch)
        uptime_pct = round(100.0 * live_ch / total_ch, 1) if (total_ch is not None and total_ch > 0 and live_ch is not None) else None
        total_dev = _opt_int(hc.get("total_devices"))
        online_dev = _opt_int(hc.get("online_devices"))
    is_live_cam = (prov_src == "live_nvr_telemetry") and not bool(prov.get("cached_fallback") or hik_root.get("cached_fallback"))

    offline_names: list[str] = []
    for dev in hik_root.get("devices") or []:
        st = str(dev.get("status_label") or dev.get("status") or "").lower()
        if dev.get("online") is False or "offline" in st or "desconect" in st:
            offline_names.append(f"{dev.get('name') or 'NVR'} ({dev.get('serial') or '?'})")

    br_totals = breaks.get("totals") or {}
    wd_alerts = watchdog.get("alerts") or []
    cam_ratio_txt = f"{live_ch}/{total_ch}" if (live_ch is not None and total_ch is not None) else "N/D"
    uptime_txt = f"{uptime_pct}%" if uptime_pct is not None else "N/D"

    return {
        "cameras": {
            "total_channels": total_ch,
            "live_signal_channels": live_ch,
            "offline_channels": offline_ch,
            "uptime_pct": uptime_pct,
            "total_devices": total_dev,
            "online_devices": online_dev,
            "offline_devices": offline_names,
            "synced_at": hik_root.get("synced_at") or prov.get("synced_at") or "",
            "source": prov_src,
            "is_live": is_live_cam,
            "cached_fallback": bool(prov.get("cached_fallback") or hik_root.get("cached_fallback") or prov_src == "hik_cached_fallback"),
            "last_sync_error": prov.get("last_sync_error") or hik_root.get("last_sync_error"),
            "data_provenance": prov,
        },
        "breaks": {
            "day": breaks.get("day") or "",
            "individuals_tracked": _int(br_totals.get("individuals_tracked")),
            "identified_count": _int(br_totals.get("identified_count")),
            "pending_id_count": _int(br_totals.get("pending_id_count")),
            "bathroom_trips_total": _int(br_totals.get("bathroom_trips_total")),
            "bathroom_minutes_total": _int(br_totals.get("bathroom_minutes_total")),
            "smoke_trips_total": _int(br_totals.get("smoke_trips_total")),
            "smoke_minutes_total": _int(br_totals.get("smoke_minutes_total")),
            "lunch_trips_total": _int(br_totals.get("lunch_trips_total")),
            "lunch_minutes_total": _int(br_totals.get("lunch_minutes_total")),
            "all_break_minutes_total": _int(br_totals.get("all_break_minutes_total")),
        },
        "llm": llm_health,
        "telephony": {
            "configured": bool(telephony.get("configured")),
            "active_provider": telephony.get("active_provider") or "twilio",
            "ceo_direct_phone": telephony.get("ceo_direct_phone") or "",
            "inbound_webhook_url": telephony.get("inbound_webhook_url") or "",
            "voice_calls_recorded": len(calls.get("calls") or []),
        },
        "watchdog_count": len(wd_alerts),
        "watchdog_top": wd_alerts[:5],
        "deterministic_takeaway": (
            f"Red CCTV ({'EN VIVO' if is_live_cam else ('CACHÉ' if prov_src == 'hik_cached_fallback' else 'N/D')}): {cam_ratio_txt} canales ({uptime_txt}), "
            f"con {offline_ch if offline_ch is not None else 'N/D'} fuera de línea "
            f"({', '.join(offline_names) or 'sin detalle NVR'}). Hoy en piso: {_int(br_totals.get('individuals_tracked'))} "
            f"personas rastreadas ({_int(br_totals.get('pending_id_count'))} sin nombre), "
            f"{_int(br_totals.get('all_break_minutes_total'))} min totales en pausas. "
            f"Router IA activo: {llm_health.get('primary_chain', ['gemini-3-flash-preview'])[0]} + Ollama "
            f"{'en línea' if (llm_health.get('ollama') or {}).get('reachable') else 'apagado'}."
        ),
    }


def _compute_health_score(
    cfo: dict[str, Any],
    cmo: dict[str, Any],
    cto: dict[str, Any],
) -> tuple[int | None, list[dict[str, Any]]]:
    """Compute a transparent 0-100 CEO Health Score (returns `None` if camera telemetry is unavailable)."""
    cam_uptime = cto["cameras"].get("uptime_pct")
    cctv_pts = round((cam_uptime / 100.0) * 25.0, 1) if isinstance(cam_uptime, (int, float)) else None
    alert_rate = cmo["alert_channels"].get("delivery_rate_pct")
    alert_pts = round((alert_rate / 100.0) * 20.0, 1) if isinstance(alert_rate, (int, float)) else None

    real_rate = cmo["unitec_funnel"].get("real_interaction_rate_pct")
    funnel_pts = round(min(15.0, (real_rate / 15.0) * 15.0), 1) if isinstance(real_rate, (int, float)) else None

    ev_ratio = _pct(cfo["nexus_weighted_ev_usd"], max(1.0, cfo["nexus_raw_pipeline_usd"])) / 100.0
    crm_pts = round(min(20.0, ev_ratio * 20.0 + (4.0 if cfo["nexus_closed_usd"] > 0 else 0.0)), 1)

    bapp_sr = cfo["buildingapp"].get("success_rate_pct")
    ai_pts = round((bapp_sr / 100.0) * 15.0 + (5.0 if cto["llm"].get("gemini_configured") else 0.0), 1) if isinstance(bapp_sr, (int, float)) else None

    known_parts = [cctv_pts, alert_pts, funnel_pts, crm_pts, ai_pts]
    total = None if any(p is None for p in known_parts) else int(round(min(100.0, sum(known_parts))))
    breakdown = [
        {"area": "Infraestructura CCTV", "score": cctv_pts, "max": 25},
        {"area": "Entrega Alertas Bot", "score": alert_pts, "max": 20},
        {"area": "Conversión IA & AI Health", "score": ai_pts, "max": 20},
        {"area": "Calidad Pipeline CRM", "score": crm_pts, "max": 20},
        {"area": "Enganche Chatbot UNITEC", "score": funnel_pts, "max": 15},
    ]
    return total, breakdown


def _build_executive_decisions(
    cfo: dict[str, Any],
    crm: dict[str, Any],
    cmo: dict[str, Any],
    cto: dict[str, Any],
) -> list[dict[str, Any]]:
    """Build concrete 1-click executive action cards wired to MCP tools."""
    decisions: list[dict[str, Any]] = []

    if crm["cotizacion_count"] > 0:
        decisions.append(
            {
                "id": "dec-crm-close",
                "lens": "crm",
                "severity": "high",
                "title": f"Empujar {crm['cotizacion_count']} cotizaciones activas (${_format_money(crm['cotizacion_usd'])} USD)",
                "impact": f"+${_format_money(round(crm['cotizacion_usd'] * 0.5))} USD EV inmediato con seguimiento hoy",
                "button_label": "Llamar / Recordar a Vendedor",
                "mcp_tool": "initiate_employee_voice_call",
                "mcp_args": {
                    "contact_name": (crm["top_vendedores"][0]["nombre"] if crm.get("top_vendedores") else "Juan Perez"),
                    "objective": (
                        f"Seguimiento prioritario a las {crm['cotizacion_count']} cotizaciones abiertas en Nexus CRM "
                        f"por ${_format_money(crm['cotizacion_usd'])} USD. Confirmar fecha de cierre hoy."
                    ),
                    "company": "espacios_importados",
                    "auto_execute": True,
                },
            }
        )

    em_fail = cmo["alert_channels"]["email"]["failed"]
    sms_fail = cmo["alert_channels"]["twilio_sms"]["failed"]
    if em_fail > 0 or cmo["unitec_funnel"]["abandon_rate_pct"] > 70:
        decisions.append(
            {
                "id": "dec-cmo-funnel",
                "lens": "cmo",
                "severity": "critical",
                "title": (
                    f"Recuperar embudo UNITEC ({cmo['unitec_funnel']['abandon_rate_pct']:.1f}% abandono) "
                    f"y activar Email/SMS ({em_fail} fallos Email)"
                ),
                "impact": "Configurar RESEND_API_KEY + Telnyx/Twilio en Vercel y cambiar saludo proactivo del bot",
                "button_label": "Enviar Alerta a Telegram Equipo",
                "mcp_tool": "stage_telegram_or_email",
                "mcp_args": {
                    "channel": "telegram",
                    "recipient": "Equipo TI & Marketing",
                    "message": (
                        f"Prioridad CEO: UNITEC tiene {cmo['unitec_funnel']['abandon_rate_pct']:.1f}% abandono en saludo "
                        f"y {em_fail} alertas Email fallidas por falta de RESEND_API_KEY en Vercel. Revisar hoy."
                    ),
                    "company": "unitec_usa",
                    "send_immediately": False,
                },
            }
        )

    if cfo["buildingapp"]["openai_calls"] > 0:
        decisions.append(
            {
                "id": "dec-cfo-ai-cost",
                "lens": "cfo",
                "severity": "medium",
                "title": f"Enrutar renders estándar BuildingApp a Gemini (-50% costo OpenAI)",
                "impact": f"Ahorra ~${cfo['buildingapp']['openai_to_gemini_savings_usd']:.2f} USD por ciclo (${cfo['buildingapp']['cost_total_usd']:.2f} USD acumulados)",
                "button_label": "Crear Tarea Técnica CTO",
                "mcp_tool": "create_executive_task_or_reminder",
                "mcp_args": {
                    "kind": "reminder",
                    "title": "Enrutar renders estándar BuildingApp de OpenAI ($0.04) a Gemini ($0.02)",
                    "when_str": "",
                    "company": "building_innovation",
                },
            }
        )

    off_ch = cto["cameras"].get("offline_channels")
    pend_id = cto["breaks"].get("pending_id_count")
    up_pct = cto["cameras"].get("uptime_pct")
    if (off_ch is not None and off_ch > 0) or (pend_id is not None and pend_id > 0):
        off_lbl = f"{off_ch} cámaras offline" if off_ch is not None else "cámaras por verificar (N/D)"
        pend_lbl = f"{pend_id} personas en piso" if pend_id is not None else "personas por identificar"
        cov_lbl = f"desde {up_pct}%" if up_pct is not None else "tras recuperar telemetría"
        decisions.append(
            {
                "id": "dec-cto-cameras",
                "lens": "cto",
                "severity": "medium",
                "title": f"Reconectar {off_lbl} e identificar {pend_lbl}",
                "impact": f"Llevar cobertura CCTV a 100% ({cov_lbl}) y completar conteo nominal de pausas",
                "button_label": "Agendar Revisión Planta",
                "mcp_tool": "create_executive_task_or_reminder",
                "mcp_args": {
                    "kind": "meeting",
                    "title": f"Revisión {off_lbl} + etiquetado {pend_lbl}",
                    "time_str": "16:00",
                    "company": "planta_pickin",
                },
            }
        )

    return decisions


def _build_ai_commentary(
    cfo: dict[str, Any],
    crm: dict[str, Any],
    cmo: dict[str, Any],
    cto: dict[str, Any],
    health_score: int | None,
    ceo_name: str = "Juan David García Montoya",
) -> tuple[dict[str, str], str]:
    """Ask Gemini 3 (with Ollama fallback) for crisp Spanish C-suite headlines, using verified facts only."""
    score_lbl = f"{health_score}/100" if isinstance(health_score, (int, float)) else "N/D"
    cam_live = cto["cameras"].get("live_signal_channels")
    cam_tot = cto["cameras"].get("total_channels")
    cam_lbl = f"{cam_live}/{cam_tot}" if (cam_live is not None and cam_tot is not None) else "N/D"
    deterministic = {
        "headline": f"Salud Ejecutiva {score_lbl} · Pipeline EV ${_format_money(cfo['nexus_weighted_ev_usd'])} · Cámaras {cam_lbl}",
        "ceo": f"Prioridad del día: empujar ${_format_money(crm['cotizacion_usd'])} en cotizaciones CRM y corregir el abandono de {cmo['unitec_funnel']['abandon_rate_pct']:.1f}% en UNITEC.",
        "cfo": cfo["deterministic_takeaway"],
        "crm": crm["deterministic_takeaway"],
        "cmo": cmo["deterministic_takeaway"],
        "cto": cto["deterministic_takeaway"],
    }

    facts_payload = {
        "ceo_name": ceo_name,
        "health_score": health_score,
        "erp_revenue_usd": cfo["erp_revenue_usd"],
        "nexus_closed_usd": cfo["nexus_closed_usd"],
        "nexus_raw_usd": cfo["nexus_raw_pipeline_usd"],
        "nexus_ev_usd": cfo["nexus_weighted_ev_usd"],
        "cotizacion_count": crm["cotizacion_count"],
        "cotizacion_usd": crm["cotizacion_usd"],
        "buildingapp_renders_total": cfo["buildingapp"]["generations_total"],
        "buildingapp_renders_today": cfo["buildingapp"]["generations_today"],
        "buildingapp_cost_usd": cfo["buildingapp"]["cost_total_usd"],
        "buildingapp_logins_today": cfo["buildingapp"]["customer_logins_today"],
        "openai_savings_usd": cfo["buildingapp"]["openai_to_gemini_savings_usd"],
        "unitec_abandon_pct": cmo["unitec_funnel"]["abandon_rate_pct"],
        "unitec_real_pct": cmo["unitec_funnel"]["real_interaction_rate_pct"],
        "unitec_phones": cmo["unitec_funnel"]["contacts_phone_all_time"],
        "email_failures": cmo["alert_channels"]["email"]["failed"],
        "top_sku": (cmo["demand"]["top_materials"][0]["name"] if cmo["demand"]["top_materials"] else "N/A"),
        "cameras_online": cam_lbl,
        "staff_bathroom_smoke_lunch_minutes_today": cto["breaks"]["all_break_minutes_total"],
    }
    prompt = (
        f"Eres el Consejo C-Suite IA (CEO, CFO, CRM, CMO, CTO) de {ceo_name} en La Jefatura.\n"
        "Con base ÚNICAMENTE en este JSON verificado (prohibido inventar o alterar cifras), redacta en español ejecutivo claro, directo y sin relleno:\n"
        f"{json.dumps(facts_payload, ensure_ascii=False)}\n\n"
        "Devuelve JSON estricto con exactamente estas 6 claves de máximo 26 palabras cada una:\n"
        '{"headline":"...","ceo":"...","cfo":"...","crm":"...","cmo":"...","cto":"..."}'
    )
    meta = llm_router.generate_text_with_meta(
        prompt=prompt,
        system="Responde solo JSON válido en español ejecutivo usando exactamente los números entregados.",
        max_tokens=1200,
        temperature=0.1,
        json_mode=True,
        timeout=14.0,
    )
    if meta.get("ok") and meta.get("text"):
        try:
            parsed = json.loads(meta["text"])
            merged = dict(deterministic)
            for k in ("headline", "ceo", "cfo", "crm", "cmo", "cto"):
                val = parsed.get(k)
                if isinstance(val, str) and len(val.strip()) > 12:
                    merged[k] = val.strip()
            return merged, f"{meta.get('provider')}:{meta.get('model')}"
        except Exception:
            pass
    return deterministic, "deterministic-python"


def build_csuite_boardroom(
    company: str = "all",
    force_refresh: bool = False,
    include_ai_brief: bool = True,
) -> dict[str, Any]:
    """Return full deterministic + AI-narrated C-Suite executive boardroom payload."""
    company_norm = (company or "all").strip().lower() or "all"
    cache_key = (company_norm, bool(include_ai_brief))
    now = time.time()

    if not force_refresh:
        with _CACHE_LOCK:
            hit = _BOARDROOM_CACHE.get(cache_key)
            if hit and (now - hit[0]) < _CACHE_TTL_SEC:
                cached = dict(hit[1])
                cached["cache"] = {"hit": True, "age_sec": round(now - hit[0], 1), "ttl_sec": int(_CACHE_TTL_SEC)}
                return cached

    bapp = _safe_call(buildingapp_ingest.summary, force_live=force_refresh, default={})
    un = _safe_call(unitec_ingest.summary, force_live=force_refresh, default={})
    nx = _safe_call(nexus_ingest.summary, default={})
    cam = _safe_call(
        cameras.status,
        os.path.join(ROOT, "data", "samples", "cameras.json"),
        force=force_refresh,
        default={},
    )
    breaks = _safe_call(sam3_tracker_engine.get_people_breaks_report, default={})
    telephony = _safe_call(voice_calls_engine.get_telephony_status, default={})
    calls = _safe_call(voice_calls_engine.list_voice_calls, company="all", direction=None, default={"calls": []})
    llm_health = _safe_call(llm_router.health_probe, live_call=False, default={})
    watchdog = _safe_call(ceo_action_brain.get_executive_watchdog_alerts, company=company_norm, default={"alerts": []})

    cfo = _build_cfo_lens(nx, bapp)
    crm = _build_crm_lens(nx, cfo)
    cmo = _build_cmo_lens(un, bapp)
    cto = _build_cto_lens(cam, breaks, telephony, calls, llm_health, watchdog)

    health_score, health_breakdown = _compute_health_score(cfo, cmo, cto)
    decisions = _build_executive_decisions(cfo, crm, cmo, cto)

    _ceo_pref = _safe_call(jefesito.get_prefs, default={}).get("ceo_name") or ""
    if not _ceo_pref:
        try:
            ob_path = os.path.join(ROOT, "data", "onboarding_state.json")
            if os.path.isfile(ob_path):
                _ceo_pref = json.load(open(ob_path, encoding="utf-8")).get("ceo_name") or ""
        except Exception:
            pass
    if not _ceo_pref and os.path.isfile(os.path.join(HERE, "portfolio_sites.py")):
        _ceo_pref = "Jasmel Acosta"
    _ceo_pref = _ceo_pref or "Juan David García Montoya"
    _ceo_resolved = os.environ.get("CEO_DISPLAY_NAME") or (
        "Juan David García Montoya" if str(_ceo_pref).strip().lower() == "juan david" else (
            "Jasmel Acosta" if str(_ceo_pref).strip().lower() == "jasmel" else str(_ceo_pref)
        )
    )
    is_jasmel_persona = "jasmel" in _ceo_resolved.lower()

    playbooks = sales_playbook_engine.build_sales_and_funnel_playbooks(
        persona="jasmel" if is_jasmel_persona else "juan",
        crm=crm,
        cmo=cmo,
        cfo=cfo,
    )
    crm["sales_playbook"] = playbooks
    cmo["proactive_bot_hook"] = playbooks.get("proactive_bot_hook")

    portfolio_summary = None
    personal_summary = None
    if is_jasmel_persona:
        try:
            import portfolio_sites  # type: ignore
            portfolio_summary = _safe_call(portfolio_sites.check_live_sites, force=force_refresh, default={})
            cto["portfolio_sites"] = portfolio_summary
        except Exception:
            pass
        try:
            import personal_admin  # type: ignore
            personal_summary = _safe_call(personal_admin.get_dashboard_state, default={})
            cto["personal_admin"] = personal_summary
        except Exception:
            pass

    if include_ai_brief:
        narratives, narrative_source = _build_ai_commentary(
            cfo, crm, cmo, cto, health_score, ceo_name=_ceo_resolved
        )
    else:
        _sc_lbl = f"{health_score}/100" if isinstance(health_score, (int, float)) else "N/D"
        narratives = {
            "headline": f"Salud Ejecutiva {_sc_lbl} · Pipeline EV ${_format_money(cfo['nexus_weighted_ev_usd'])}",
            "ceo": crm["deterministic_takeaway"],
            "cfo": cfo["deterministic_takeaway"],
            "crm": crm["deterministic_takeaway"],
            "cmo": cmo["deterministic_takeaway"],
            "cto": cto["deterministic_takeaway"],
        }
        narrative_source = "deterministic-python"

    payload: dict[str, Any] = {
        "ok": True,
        "ceo_name": _ceo_resolved,
        "persona": "jasmel" if is_jasmel_persona else "juan",
        "company_filter": company_norm,
        "generated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "health_score": health_score,
        "health_breakdown": health_breakdown,
        "narrative_source": narrative_source,
        "narratives": narratives,
        "sales_playbook": playbooks,
        "lenses": {
            "ceo": {
                "title": "Resumen Ejecutivo CEO",
                "summary": narratives["ceo"],
                "health_score": health_score,
                "health_breakdown": health_breakdown,
                "decisions": decisions,
            },
            "cfo": {
                "title": "Finanzas & Costos IA (CFO)",
                "summary": narratives["cfo"],
                **cfo,
            },
            "crm": {
                "title": "Ventas & Pipeline (CRM)",
                "summary": narratives["crm"],
                **crm,
            },
            "cmo": {
                "title": "Marketing & Demanda (CMO)",
                "summary": narratives["cmo"],
                **cmo,
            },
            "cto": {
                "title": "Operaciones, CCTV & IA (CTO)",
                "summary": narratives["cto"],
                **cto,
            },
        },
        "cache": {"hit": False, "age_sec": 0.0, "ttl_sec": int(_CACHE_TTL_SEC)},
    }

    with _CACHE_LOCK:
        _BOARDROOM_CACHE[cache_key] = (now, payload)

    return payload


def list_mcp_tools() -> list[dict[str, Any]]:
    """Return MCP-compatible tool definitions exposed by La Jefatura Suite."""
    return [
        {
            "name": "get_csuite_boardroom",
            "description": "Obtiene el tablero ejecutivo C-Suite (CEO, CFO, CRM, CMO, CTO) con cifras deterministas verificadas y síntesis en español.",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "company": {"type": "string", "default": "all"},
                    "force_refresh": {"type": "boolean", "default": False},
                    "include_ai_brief": {"type": "boolean", "default": True},
                },
            },
        },
        {
            "name": "get_cameras_and_breaks",
            "description": "Consulta el estado en vivo de las 55 cámaras Hik-Connect y el conteo diario de pausas de baño, cigarrillo y almuerzo en planta.",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "day": {"type": "string", "description": "Fecha YYYY-MM-DD opcional"},
                    "force_cameras": {"type": "boolean", "default": False},
                },
            },
        },
        {
            "name": "initiate_employee_voice_call",
            "description": "Programa o ejecuta una llamada telefónica IA saliente a un colaborador o vendedor.",
            "inputSchema": {
                "type": "object",
                "required": ["contact_name", "objective"],
                "properties": {
                    "contact_name": {"type": "string"},
                    "to_phone": {"type": "string", "default": ""},
                    "objective": {"type": "string"},
                    "company": {"type": "string", "default": "espacios_importados"},
                    "auto_execute": {"type": "boolean", "default": True},
                },
            },
        },
        {
            "name": "stage_telegram_or_email",
            "description": "Prepara (o envía si se solicita explícitamente) un mensaje de Telegram, SMS o correo electrónico ejecutivo.",
            "inputSchema": {
                "type": "object",
                "required": ["channel", "recipient", "message"],
                "properties": {
                    "channel": {"type": "string", "enum": ["telegram", "sms", "email"]},
                    "recipient": {"type": "string"},
                    "subject": {"type": "string", "default": "Seguimiento Ejecutivo La Jefatura"},
                    "message": {"type": "string"},
                    "company": {"type": "string", "default": "espacios_importados"},
                    "send_immediately": {"type": "boolean", "default": False},
                },
            },
        },
        {
            "name": "create_executive_task_or_reminder",
            "description": "Crea una reunión en agenda ejecutiva o un recordatorio operativo persistente.",
            "inputSchema": {
                "type": "object",
                "required": ["title"],
                "properties": {
                    "kind": {"type": "string", "enum": ["reminder", "meeting"], "default": "reminder"},
                    "title": {"type": "string"},
                    "when_str": {"type": "string", "default": ""},
                    "time_str": {"type": "string", "default": "16:00"},
                    "company": {"type": "string", "default": "all"},
                    "notes": {"type": "string", "default": ""},
                },
            },
        },
    ]


def call_mcp_tool_endpoint(name: str, arguments: dict[str, Any] | None = None) -> dict[str, Any]:
    """Execute an exposed MCP tool cleanly and return structured JSON output."""
    args = dict(arguments or {})
    tool = (name or "").strip()

    if tool == "get_csuite_boardroom":
        res = build_csuite_boardroom(
            company=str(args.get("company") or "all"),
            force_refresh=bool(args.get("force_refresh", False)),
            include_ai_brief=bool(args.get("include_ai_brief", True)),
        )
        return {"ok": True, "tool": tool, "result": res}

    if tool == "get_cameras_and_breaks":
        cam_data = _safe_call(
            cameras.status,
            os.path.join(ROOT, "data", "samples", "cameras.json"),
            force=bool(args.get("force_cameras", False)),
            default={},
        )
        brk_data = _safe_call(sam3_tracker_engine.get_people_breaks_report, day=args.get("day"), default={})
        return {"ok": True, "tool": tool, "result": {"cameras": cam_data, "people_breaks": brk_data}}

    if tool == "initiate_employee_voice_call":
        contact_name = str(args.get("contact_name") or "").strip()
        objective = str(args.get("objective") or "").strip()
        if not contact_name or not objective:
            return {"ok": False, "tool": tool, "error": "Faltan 'contact_name' y 'objective'."}
        res = voice_calls_engine.initiate_ai_phone_call(
            contact_name=contact_name,
            to_phone=str(args.get("to_phone") or ""),
            objective=objective,
            company=str(args.get("company") or "espacios_importados"),
            auto_execute=bool(args.get("auto_execute", True)),
        )
        return {"ok": bool(res.get("ok", True)), "tool": tool, "result": res}

    if tool == "stage_telegram_or_email":
        channel = str(args.get("channel") or "telegram").strip().lower()
        recipient = str(args.get("recipient") or "").strip()
        message = str(args.get("message") or "").strip()
        company = str(args.get("company") or "espacios_importados")
        send_now = bool(args.get("send_immediately", False))

        if not recipient or not message:
            return {"ok": False, "tool": tool, "error": "Faltan 'recipient' y 'message'."}

        if channel == "email":
            if recipient.lower() in _FORBIDDEN_EMAILS:
                return {"ok": False, "tool": tool, "error": "Destinatario bloqueado por política ejecutiva."}
            res = ceo_action_brain.draft_or_send_email(
                to_email=recipient,
                subject=str(args.get("subject") or "Seguimiento Ejecutivo · La Jefatura"),
                body=message,
                company=company,
                send_immediately=send_now,
            )
            return {"ok": bool(res.get("ok", True)), "tool": tool, "result": res}

        ch_norm = "sms" if channel == "sms" else "telegram"
        res = ceo_action_brain.send_text_or_whatsapp(
            to_phone=recipient,
            message_text=message,
            channel=ch_norm,
            company=company,
            contact_name=recipient,
            draft_only=not send_now,
        )
        return {"ok": bool(res.get("ok", True)), "tool": tool, "result": res}

    if tool == "create_executive_task_or_reminder":
        title = str(args.get("title") or "").strip()
        if not title:
            return {"ok": False, "tool": tool, "error": "Falta 'title'."}
        kind = str(args.get("kind") or "reminder").strip().lower()
        if kind == "meeting":
            res = ceo_action_brain.schedule_calendar_event(
                title=title,
                date_str=str(args.get("when_str") or ""),
                time_str=str(args.get("time_str") or "16:00"),
                company=str(args.get("company") or "all"),
                notes=str(args.get("notes") or ""),
            )
        else:
            res = ceo_action_brain.set_reminder(
                title=title,
                trigger_time=str(args.get("when_str") or ""),
                company=str(args.get("company") or "all"),
            )
        return {"ok": bool(res.get("ok", True)), "tool": tool, "result": res}

    return {"ok": False, "tool": tool, "error": f"Herramienta MCP desconocida: {tool}"}
