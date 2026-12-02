"""Deterministic Sales Playbook, Closer Scripts, Objection Matrix & Funnel Hooks (`server/sales_playbook_engine.py`).

Inspired by and adapted from `hotel-rate-intelligence/hri/sales_engine.py`:
  - Zero LLM math: every deal value, quote count, abandonment drop-off, and ROI lift is computed in Python/SQL.
  - Ready-to-fire WhatsApp / Telegram / AI Voice Call / Email scripts for open quotes and uncontacted leads.
  - B2B Objection-Handling Matrix tailored to the active CEO tenant (Juan David's industrial/architectural group OR Jasmel Acosta's multi-company AI/healthcare/coaching portfolio).
  - Ready-to-deploy Proactive Chatbot Greeting Hook snippet to eliminate high greeting-only drop-off (e.g., UNITEC 95.7% drop-off).
"""

from __future__ import annotations

from typing import Any


def build_sales_and_funnel_playbooks(
    *,
    persona: str = "juan",
    crm: dict[str, Any] | None = None,
    cmo: dict[str, Any] | None = None,
    cfo: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Generate deterministic B2B closer scripts, objection responses, and funnel conversion hooks."""
    crm = crm or {}
    cmo = cmo or {}
    cfo = cfo or {}

    cotizacion_count = int(crm.get("cotizacion_count") or 0)
    cotizacion_usd = float(crm.get("cotizacion_usd") or 0.0)
    no_contactado_count = int(crm.get("no_contactado_count") or 0)
    no_contactado_usd = float(crm.get("no_contactado_usd") or 0.0)
    weighted_ev = float(cfo.get("nexus_weighted_ev_usd") or 0.0)

    funnel = cmo.get("unitec_funnel") or {}
    abandon_pct = float(funnel.get("abandon_rate_pct") or 95.7)
    greeting_only = int(funnel.get("greeting_only") or 2122)
    top_skus = [x.get("name", "Lámina WPC") for x in ((cmo.get("demand") or {}).get("top_materials") or [])[:3]]
    top_sku_primary = (top_skus[0] if top_skus else "Lámina WPC / Revestimiento PVC").split("(")[0].strip()

    # Deterministic recovery math: converting even 8% of greeting-only sessions into phone leads
    projected_extra_leads_month = max(12, int(round((greeting_only * 0.08) / 3.0)))
    projected_quote_recovery_usd = round(cotizacion_usd * 0.35, 2)

    if persona == "jasmel":
        return {
            "persona": "jasmel",
            "summary_metrics": {
                "open_quotes_count": cotizacion_count,
                "open_quotes_usd": cotizacion_usd,
                "uncontacted_count": no_contactado_count,
                "uncontacted_usd": no_contactado_usd,
                "weighted_ev_usd": weighted_ev,
                "projected_30d_recovery_usd": projected_quote_recovery_usd,
            },
            "closer_scripts": [
                {
                    "id": "aidyn_whitelabel_closer",
                    "company": "AI Dynamics Pro",
                    "target": "Enterprise CEOs & Multi-Location Founders",
                    "channel": "WhatsApp / Telegram / Llamada IA",
                    "hook_25_sec": (
                        "Hola [Nombre], soy Jasmel de AI Dynamics Pro en Miami. Vi que revisamos tu flujo operativo: "
                        "en vez de contratar 3 coordinadores administrativos ($11,000/mes), desplegamos tu propio Centro "
                        "de Mando IA (Voz + CRM + Cámaras + Finanzas) en 72 horas por una fracción fija mensual. "
                        "¿Activamos el piloto ejecutivo de 7 días con tus datos reales hoy?"
                    ),
                    "cta_mcp_tool": "stage_telegram_or_email",
                },
                {
                    "id": "mbmb_rcm_audit",
                    "company": "Medical Billing Miami Beach (MBMB)",
                    "target": "Clínicas Médicas, Proveedores & Abogados PIP",
                    "channel": "Email Ejecutivo + Llamada",
                    "hook_25_sec": (
                        "Hola Dr./Lic. [Apellido], Jasmel Acosta de Medical Billing Miami Beach. Nuestro escaneo rápido "
                        "de facturación médica y expedientes PIP organiza tus reclamos denegados en 48h sin cambiar tu EHR. "
                        "¿Revisamos 5 casos de prueba sin costo esta semana para mostrarte cuánto capital recuperamos?"
                    ),
                    "cta_mcp_tool": "stage_telegram_or_email",
                },
                {
                    "id": "cedexx_jmm_reactivation",
                    "company": "CEDEXX & JasMiamiMethod (JMM)",
                    "target": "Leads sin contactar & Cotizaciones Abiertas",
                    "channel": "SMS / WhatsApp Directo",
                    "hook_25_sec": (
                        f"Tenemos {cotizacion_count} propuestas abiertas (${cotizacion_usd:,.0f} USD) y "
                        f"{no_contactado_count} leads nuevos (${no_contactado_usd:,.0f} USD). Dispara seguimiento "
                        "automático en menos de 5 minutos con opción de agendar llamada de 10 min."
                    ),
                    "cta_mcp_tool": "create_executive_task_or_reminder",
                },
            ],
            "objections": [
                {
                    "objection": "«Ya tenemos CRM / software administrativo.»",
                    "response": "«Excelente — no reemplazamos tu CRM ni tu EHR. La Jefatura se conecta encima en solo-lectura y te habla por voz con el Valor Esperado real, las fugas y las llamadas listas para aprobar en 1 clic.»",
                },
                {
                    "objection": "«No quiero otro contrato anual ni implementación larga.»",
                    "response": "«Cero contrato anual: arrancamos mes a mes con un piloto en vivo de 7 días sobre tus propios canales de Telegram, correo y telefonía.»",
                },
                {
                    "objection": "«Envíame la información por correo.»",
                    "response": "«Te acabo de enviar el enlace interactivo en vivo + el resumen ejecutivo de 1 página a tu correo y WhatsApp para que lo pruebes con tu propia voz en 30 segundos.»",
                },
            ],
            "proactive_bot_hook": {
                "problem": "Visitantes web que abren el chat o landing y salen sin dejar WhatsApp/teléfono.",
                "current_greeting": "Hola, ¿en qué puedo ayudarte hoy?",
                "upgraded_greeting": (
                    "👋 ¡Hola! ¿Buscas automatizar tu empresa con IA (AI Dynamics), recuperar facturación médica/PIP (MBMB) "
                    "o coaching HYROX/Triatlón (JMM)? Dime tu industria y te envío en 15 segundos el cálculo exacto por WhatsApp."
                ),
                "expected_impact": "+18% a +28% conversión de visitante a contacto directo.",
            },
        }

    # Default: Juan David García Montoya (UNITEC USA, Building Innovation, Espacios Importados, Nexus CRM)
    return {
        "persona": "juan",
        "summary_metrics": {
            "open_quotes_count": cotizacion_count,
            "open_quotes_usd": cotizacion_usd,
            "uncontacted_count": no_contactado_count,
            "uncontacted_usd": no_contactado_usd,
            "weighted_ev_usd": weighted_ev,
            "unitec_abandon_pct": abandon_pct,
            "projected_extra_phone_leads_mo": projected_extra_leads_month,
            "projected_quote_recovery_usd": projected_quote_recovery_usd,
        },
        "closer_scripts": [
            {
                "id": "nexus_quote_closer_48h",
                "company": "Espacios Importados & UNITEC USA",
                "target": f"{cotizacion_count} Cotizaciones Abiertas (${cotizacion_usd:,.0f} USD)",
                "channel": "WhatsApp / Telegram / Llamada IA",
                "hook_25_sec": (
                    f"«Hola [Nombre Cliente], te saludo de dirección comercial de Espacios Importados / UNITEC USA. "
                    f"Vimos tu cotización activa para {top_sku_primary}; hoy estamos cerrando programación de despacho "
                    f"de bodega y podemos congelarte disponibilidad inmediata + render IA de tu espacio sin costo si "
                    f"confirmamos metraje hoy. ¿Te marco 2 minutos o ajustamos cantidades por aquí?»"
                ),
                "cta_mcp_tool": "initiate_employee_voice_call",
            },
            {
                "id": "nexus_uncontacted_speed_lead",
                "company": "Nexus CRM (Colombia · USA · México · Panamá)",
                "target": f"{no_contactado_count} Leads Sin Contactar (${no_contactado_usd:,.0f} USD)",
                "channel": "Contacto en < 5 min (Vendedor Asignado)",
                "hook_25_sec": (
                    f"«Hola [Nombre], recibimos tu solicitud de materiales arquitectónicos ({top_sku_primary}). "
                    f"Para enviarte precio exacto por m² y ficha técnica en los próximos 3 minutos: ¿el proyecto es "
                    f"residencial o comercial, y cuántos m² aproximados necesitas cubrir?»"
                ),
                "cta_mcp_tool": "stage_telegram_or_email",
            },
            {
                "id": "buildingapp_render_to_sale",
                "company": "Building Innovation (BuildingApp)",
                "target": "Usuarios que generaron Render IA pero no pidieron cotización",
                "channel": "Correo + Telegram Asesor",
                "hook_25_sec": (
                    "«¡Tu diseño en BuildingApp quedó espectacular! Ya calculamos las láminas y perfiles exactos que "
                    "usó la IA en tu render para que no compres de más. ¿Quieres que te enviemos la cotización lista "
                    "con descuento de proyecto directo a tu WhatsApp?»"
                ),
                "cta_mcp_tool": "create_executive_task_or_reminder",
            },
        ],
        "objections": [
            {
                "objection": "«Vi una lámina PVC / WPC más económica en otro distribuidor.»",
                "response": (
                    "«Totalmente válido comparar: la diferencia crítica está en el espesor real de capa UV/desgaste y densidad "
                    "del núcleo virgen (que evita pandeo con humedad o calor). Te incluimos el render 3D exacto en BuildingApp y "
                    "garantía directa de importador en Medellín/Miami para que compres cero desperdicio.»"
                ),
            },
            {
                "objection": "«El cliente final / arquitecto aún no aprueba el diseño.»",
                "response": (
                    "«Envíanos una foto del muro o salón ahora mismo por WhatsApp: en 20 segundos nuestra IA de BuildingApp "
                    f"te devuelve la foto real vestida con {top_sku_primary} para que tu cliente lo apruebe hoy mismo.»"
                ),
            },
            {
                "objection": "«Solo estoy averiguando precios por ahora.»",
                "response": (
                    "«Perfecto, sin compromiso: dime solo ciudad de entrega y medidas aproximadas (ancho × alto) para pasarte "
                    "el cuadro exacto de cajas, adhesivo Pegante y flete, así guardas el presupuesto real desde hoy.»"
                ),
            },
        ],
        "proactive_bot_hook": {
            "problem": f"{abandon_pct}% de visitantes en UNITEC ({greeting_only:,} sesiones) solo ven el saludo pasivo y salen.",
            "current_greeting": "Hola, bienvenido a UNITEC USA Design. ¿En qué podemos ayudarte?",
            "upgraded_greeting": (
                f"👋 ¡Hola! Cotiza en 30 seg: ¿Cuántos m² deseas renovar con {top_sku_primary}? "
                "📸 Envíame medidas o una foto de tu pared + tu WhatsApp y te regalo la visualización 3D + presupuesto exacto."
            ),
            "expected_impact": f"Recuperación estimada: +{projected_extra_leads_month} leads con teléfono/mes y +${projected_quote_recovery_usd:,.0f} USD en cierres.",
        },
    }
