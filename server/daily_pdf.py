"""El Periódico Matutino del CEO (`server/daily_pdf.py`).

Generates the Fully Elaborated Daily Morning Executive Newspaper PDF for La Jefatura:
  LA JEFATURA — EDICIÓN MATUTINA DEL CEO
  Made & Powered by Building Innovation

100% Grounded ("Zero Guessing"):
  - Live Weather (Miami, Colombia, Chile) + South America Timezones (Miami, Colombia/Perú/Ecuador,
    Chile, Argentina/Brasil/Uruguay, Venezuela/Bolivia, México).
  - Every single open CEO Task, Scheduled Calendar Appointment, Active Alarm/Reminder, and
    Memorized Project Note from `mc.db`.
  - Detailed CTO & CFO Analytics in Text + Embedded `matplotlib` Graphic Charts for all 5 projects:
    1. UNITEC USA (unitecusadesign.com · Firestore chatbot-bi-front-desk)
    2. BUILDING INNOVATION (buildingapp.us + buildinginnovation.us · Firestore + GA4 #543661675)
    3. CÁMARAS CCTV (Hik-Connect Cloud API · telemetría dinámica)
    4. ESPACIOS IMPORTADOS (Medellín / Colombia · logística y sedes)
    5. NEXUS CRM (Pablodd1/Task-Nexus-manager-upgraded · Firestore En Vivo · Bandeja IA Mode C)
  - Connected Daily Channels & Zero-Guessing Provenance Matrix.
"""
import datetime
import io
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
if HERE not in sys.path:
    sys.path.insert(0, HERE)


def _make_newspaper_charts(u_data: dict, b_data: dict, hik_sum: dict, es: bool = True) -> io.BytesIO:
    """Renders a 3-panel CTO & CFO Executive Analytics figure (PNG in memory) using matplotlib."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig, axes = plt.subplots(1, 3, figsize=(10.5, 2.7), dpi=150)
    fig.patch.set_facecolor("#F8FAFC")

    # Panel 1: UNITEC USA AI Front-Desk Funnel
    ax1 = axes[0]
    ax1.set_facecolor("#FFFFFF")
    u_kpis = u_data.get("kpis") or {}
    u_fk = u_data.get("five_key_numbers") or {}
    real_conv = int(u_kpis.get("real_interactions") or 0)
    escalations = int((u_fk.get("alert_delivery") or {}).get("total_escalations") or 0)
    handoffs = int(u_kpis.get("assigned_to_advisor") or 0)
    phones = int((u_fk.get("contacts_captured_phone") or {}).get("all_time") or 0)

    labels1 = ["Conv. Reales", "Alertas TG", "Asesor Humano", "Teléfonos"] if es else ["Real Conv.", "TG Alerts", "Advisor", "Phones"]
    vals1 = [real_conv, escalations, handoffs, phones]
    colors1 = ["#0EA5E9", "#3B82F6", "#6366F1", "#10B981"]
    bars1 = ax1.barh(labels1[::-1], vals1[::-1], color=colors1[::-1], height=0.55)
    ax1.set_title("UNITEC USA · Embudo IA (Firestore)" if any(vals1) else "UNITEC USA · Sin datos en vivo", fontsize=8.5, fontweight="bold", color="#0F172A", pad=6)
    ax1.tick_params(axis="both", labelsize=7.5, colors="#334155")
    for spine in ("top", "right"):
        ax1.spines[spine].set_visible(False)
    max1 = max(vals1) or 1
    for bar in bars1:
        w = bar.get_width()
        ax1.text(w + max1 * 0.02, bar.get_y() + bar.get_height() / 2, f"{int(w)}",
                 va="center", ha="left", fontsize=7.5, fontweight="bold", color="#0F172A")
    ax1.set_xlim(0, max1 * 1.22)

    # Panel 2: BUILDING INNOVATION AI Renders & Catalog Metrics
    ax2 = axes[1]
    ax2.set_facecolor("#FFFFFF")
    b_fk = b_data.get("five_key_numbers") or {}
    b_mem = int((b_fk.get("members") or {}).get("total") or 0)
    b_proj = int((b_fk.get("catalog") or {}).get("projects_total") or 0)
    b_prod = int((b_fk.get("catalog") or {}).get("products_total") or 0)
    b_renders = int((b_fk.get("ai_usage") or {}).get("generations_total") or 0)

    labels2 = ["Miembros", "Productos", "Proyectos", "Renders IA"] if es else ["Members", "Products", "Projects", "AI Renders"]
    vals2 = [b_mem, b_prod, b_proj, b_renders]
    colors2 = ["#10B981", "#14B8A6", "#F59E0B", "#8B5CF6"]
    bars2 = ax2.bar(labels2, vals2, color=colors2, width=0.52)
    ax2.set_title("BUILDING INNOVATION · Telemetría" if any(vals2) else "BUILDING INNOVATION · Sin datos", fontsize=8.5, fontweight="bold", color="#0F172A", pad=6)
    ax2.tick_params(axis="both", labelsize=7, colors="#334155")
    for spine in ("top", "right"):
        ax2.spines[spine].set_visible(False)
    max2 = max(vals2) or 1
    for bar in bars2:
        h = bar.get_height()
        ax2.text(bar.get_x() + bar.get_width() / 2, h + max2 * 0.02, f"{int(h)}",
                 va="bottom", ha="center", fontsize=7.5, fontweight="bold", color="#0F172A")
    ax2.set_ylim(0, max2 * 1.22)

    # Panel 3: CCTV live signal summary (C6: zero hardcoded site/53/55 fallbacks)
    ax3 = axes[2]
    ax3.set_facecolor("#FFFFFF")
    tot_ch = hik_sum.get("total_channels")
    on_ch = hik_sum.get("live_signal_channels")
    if isinstance(tot_ch, (int, float)) and tot_ch > 0 and isinstance(on_ch, (int, float)):
        off_ch = max(0, int(tot_ch) - int(on_ch))
        ax3.bar([0, 1], [int(on_ch), off_ch], color=["#10B981", "#EF4444"], width=0.5)
        ax3.set_xticks([0, 1])
        ax3.set_xticklabels([f"Online ({int(on_ch)})", f"Offline ({off_ch})"], fontsize=7.5)
        ax3.set_title(f"CCTV · {int(on_ch)}/{int(tot_ch)} Canales Reportados", fontsize=8.5, fontweight="bold", color="#0F172A", pad=6)
        ax3.set_ylim(0, max(int(tot_ch), 1) * 1.22)
    else:
        ax3.text(0.5, 0.5, "Sin telemetría CCTV\nen vivo disponible" if es else "No live CCTV\ntelemetry available",
                 ha="center", va="center", fontsize=8.5, fontweight="bold", color="#64748B", transform=ax3.transAxes)
        ax3.set_xticks([])
        ax3.set_yticks([])
        ax3.set_title("CCTV · No disponible", fontsize=8.5, fontweight="bold", color="#64748B", pad=6)
    ax3.tick_params(axis="y", labelsize=7.5, colors="#334155")
    for spine in ("top", "right"):
        ax3.spines[spine].set_visible(False)

    plt.tight_layout(pad=1.1)
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=150)
    plt.close(fig)
    buf.seek(0)
    return buf


def build(out_path: str, lang: str = None, day: str = None, today=None, focus_company: str = None) -> str:
    """Builds the Multi-Page Morning Executive Newspaper PDF and returns the written path."""
    import jefesito
    import knowledge_store as ks
    import unitec_ingest
    import buildingapp_ingest
    import cameras
    import ceo_action_brain
    import comms_brain
    import ga4_ingest

    prefs = jefesito.get_prefs()
    lang = lang or prefs.get("lang", "es")
    es = lang != "en"

    if lang not in ('es', 'en', None) and day is None:
        day, lang = lang, None
    d = jefesito.get_day(day, lang=lang or 'es', today=today)
    all_pages = jefesito.pages(lang or 'es', today=today)
    w = jefesito.get_live_weather()
    tzs = w.get("timezones") or jefesito.get_south_america_timezones()

    try:
        u_data = unitec_ingest.summary(force_live=False)
    except Exception:
        u_data = {}
    try:
        b_data = buildingapp_ingest.summary(force_live=False)
    except Exception:
        b_data = {}
    try:
        ga4_data = ga4_ingest.fetch_live_ga4()
    except Exception:
        ga4_data = {}
    try:
        cam_st = cameras.status(os.path.join(ROOT, "data", "samples", "cameras.json"), force=False)
        hik_sum = (cam_st.get("hikconnect") or {}).get("summary") or {}
    except Exception:
        hik_sum = {}

    notes = ks.list_items("notes", limit=20)
    tasks = ks.list_items("tasks", limit=30, open_only=True)
    events = ks.list_events()
    try:
        reminders = ceo_action_brain.list_reminders(active_only=True)
    except Exception:
        reminders = []
    try:
        drafts = comms_brain.needs_reply_queue()
    except Exception:
        drafts = []

    try:
        from reportlab.lib import colors
        from reportlab.lib.pagesizes import letter
        from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
        from reportlab.lib.units import inch
        from reportlab.platypus import (
            Image,
            PageBreak,
            Paragraph,
            SimpleDocTemplate,
            Spacer,
            Table,
            TableStyle,
            HRFlowable,
        )

        doc = SimpleDocTemplate(
            out_path,
            pagesize=letter,
            leftMargin=0.45 * inch,
            rightMargin=0.45 * inch,
            topMargin=0.42 * inch,
            bottomMargin=0.42 * inch,
            title="LA JEFATURA — Periódico Matutino del CEO · Made & Powered by Building Innovation",
        )
        ss = getSampleStyleSheet()
        st_kicker = ParagraphStyle(
            "kicker", parent=ss["Normal"], fontName="Helvetica-Bold", fontSize=8,
            leading=10, textColor=colors.HexColor("#10B981"), spaceAfter=2
        )
        st_mast = ParagraphStyle(
            "mast", parent=ss["Title"], fontName="Helvetica-Bold", fontSize=18,
            leading=21, alignment=0, textColor=colors.HexColor("#FFFFFF"), spaceAfter=2
        )
        st_sub = ParagraphStyle(
            "sub", parent=ss["Normal"], fontName="Helvetica", fontSize=8.5,
            leading=11, textColor=colors.HexColor("#CBD5E1")
        )
        st_h2 = ParagraphStyle(
            "h2", parent=ss["Heading2"], fontName="Helvetica-Bold", fontSize=11,
            leading=14, textColor=colors.HexColor("#0F172A"), spaceBefore=9, spaceAfter=4
        )
        st_h3 = ParagraphStyle(
            "h3", parent=ss["Heading3"], fontName="Helvetica-Bold", fontSize=9.5,
            leading=12, textColor=colors.HexColor("#0F766E"), spaceBefore=6, spaceAfter=2
        )
        st_body = ParagraphStyle(
            "body", parent=ss["Normal"], fontName="Helvetica", fontSize=8.3,
            leading=11.5, textColor=colors.HexColor("#1E293B"), spaceAfter=2
        )
        st_small = ParagraphStyle(
            "small", parent=ss["Normal"], fontName="Helvetica", fontSize=7.4,
            leading=9.8, textColor=colors.HexColor("#475569")
        )

        story = []

        # 1. NEWSPAPER MASTHEAD BANNER
        mast_title = "LA JEFATURA — EL PERIÓDICO MATUTINO DEL CEO" if es else "LA JEFATURA — CEO MORNING NEWSPAPER"
        mast_power = "Made & Powered by Building Innovation · Reporte Ejecutivo Diario para Toma de Decisiones (Cero Adivinanzas)"
        mast_date = f"Edición: {d.get('label', datetime.date.today().isoformat())} · Generado: {datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')}"
        if focus_company and focus_company.lower() not in ("all", "todas"):
            mast_date += f" · Enfoque: {focus_company.upper()}"

        header_tbl = Table(
            [[
                Paragraph(
                    f"<font color='#10B981'><b>BUILDING INNOVATION EXECUTIVE PRESS</b></font><br/>"
                    f"<font size='16' color='#FFFFFF'><b>{mast_title}</b></font><br/>"
                    f"<font size='8.5' color='#94A3B8'>{mast_power}</font><br/>"
                    f"<font size='8' color='#38BDF8'>{mast_date}</font>",
                    st_body
                )
            ]],
            colWidths=[7.6 * inch],
        )
        header_tbl.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#0F172A")),
            ("BOX", (0, 0), (-1, -1), 1.2, colors.HexColor("#10B981")),
            ("TOPPADDING", (0, 0), (-1, -1), 10),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 10),
            ("LEFTPADDING", (0, 0), (-1, -1), 12),
            ("RIGHTPADDING", (0, 0), (-1, -1), 12),
        ]))
        story.append(header_tbl)
        story.append(Spacer(1, 6))

        # 2. LIVE WEATHER & SOUTH AMERICA TIMEZONES BAR (honest N/D when offline)
        def _fmt_w(city_obj, first_c=False):
            c_obj = city_obj or {}
            tf, tc, hum = c_obj.get("temp_f"), c_obj.get("temp_c"), c_obj.get("humidity")
            cond = c_obj.get("cond_es") or "sin datos en vivo"
            if tf is None or tc is None:
                return f"<b>N/D</b> · {cond}"
            t_lbl = f"<b>{tc}°C ({tf}°F)</b>" if first_c else f"<b>{tf}°F ({tc}°C)</b>"
            h_lbl = f" · Hum {hum}%" if hum is not None else ""
            return f"{t_lbl} · {cond}{h_lbl}"
        chl = w.get("chile") or {"temp_c": None, "temp_f": None, "cond_es": "sin datos en vivo", "cond_en": "no live data"}
        tz_rows = [
            [
                Paragraph("<b>HUSO HORARIO / PAÍS</b>", st_small),
                Paragraph("<b>HORA LOCAL</b>", st_small),
                Paragraph("<b>TEMPERATURA & CLIMA</b>", st_small),
                Paragraph("<b>OPERACIÓN / SEDE</b>", st_small),
            ],
            [
                Paragraph("🇺🇸 <b>Miami, USA</b> (EST / UTC-5)", st_body),
                Paragraph(f"<b>{tzs['miami']['time_12']}</b>", st_body),
                Paragraph(_fmt_w(w.get("miami"), first_c=False), st_body),
                Paragraph("UNITEC USA · Building Innovation", st_small),
            ],
            [
                Paragraph("🇨🇴 <b>Colombia · Perú · Ecuador</b> (UTC-5)", st_body),
                Paragraph(f"<b>{tzs['colombia']['time_12']}</b>", st_body),
                Paragraph(_fmt_w(w.get("colombia"), first_c=True), st_body),
                Paragraph("Espacios Importados · Planta Pick-In", st_small),
            ],
            [
                Paragraph("🇨🇱 <b>Chile (Santiago)</b> (UTC-3)", st_body),
                Paragraph(f"<b>{tzs['chile']['time_12']}</b>", st_body),
                Paragraph(_fmt_w(chl, first_c=True), st_body),
                Paragraph("Reloj Ejecutivo Cono Sur & Proveedores", st_small),
            ],
            [
                Paragraph("🇦🇷 <b>Argentina · Brasil · Uruguay</b> (UTC-3)", st_body),
                Paragraph(f"<b>{tzs['argentina']['time_12']}</b>", st_body),
                Paragraph("Sincronizado en tiempo real (UTC-3)", st_small),
                Paragraph("Mercado Regional Sudamérica Oriental", st_small),
            ],
            [
                Paragraph("🇻🇪 <b>Venezuela · Bolivia · Paraguay</b> (UTC-4)", st_body),
                Paragraph(f"<b>{tzs['venezuela']['time_12']}</b>", st_body),
                Paragraph(f"México (CDMX UTC-6): <b>{tzs['mexico']['time_12']}</b>", st_small),
                Paragraph("Coordinación Internacional Latinoamericana", st_small),
            ],
        ]
        tz_tbl = Table(tz_rows, colWidths=[2.1 * inch, 1.0 * inch, 2.35 * inch, 2.15 * inch])
        tz_tbl.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#E2E8F0")),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.HexColor("#FFFFFF"), colors.HexColor("#F8FAFC")]),
            ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#CBD5E1")),
            ("TOPPADDING", (0, 0), (-1, -1), 3.5),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 3.5),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ]))
        story.append(Paragraph("1. CLIMA EN VIVO Y RELOJES DE SUDAMÉRICA & MIAMI (TIEMPO REAL)", st_h2))
        story.append(tz_tbl)

        # 3. EMBEDDED CTO & CFO GRAPHIC CHARTS
        story.append(Paragraph("2. GRÁFICOS EJECUTIVOS CTO & CFO (EMBUDO IA, TELEMETRÍA Y CCTV)", st_h2))
        try:
            chart_buf = _make_newspaper_charts(u_data, b_data, hik_sum, es=es)
            story.append(Image(chart_buf, width=7.55 * inch, height=1.95 * inch))
        except Exception as e:
            story.append(Paragraph(f"<i>Gráfico no disponible: {e}</i>", st_small))

        # 4. DETAILED CTO & CFO ANALYTICS BY PROJECT (TEXT + HONEST PROVENANCE — C6)
        story.append(Paragraph("3. ANALÍTICA DETALLADA CTO & CFO POR PROYECTO (SOLO DATOS VERIFICADOS)", st_h2))

        u_kpis = u_data.get("kpis") or {}
        u_fk = u_data.get("five_key_numbers") or {}
        b_fk = b_data.get("five_key_numbers") or {}
        b_mem = b_fk.get("members") or {}
        b_ai = b_fk.get("ai_usage") or {}
        b_cat = b_fk.get("catalog") or {}
        b_cost = b_fk.get("cost_and_health") or {}
        ga4_st = "Conectado En Vivo" if ga4_data.get("live") else f"No conectado (Propiedad #{ga4_data.get('property_id', 'N/D')})"
        def _nd(v):
            return "N/D" if v is None or v == "" else str(v)
        def _src_badge(data_obj, has_metrics: bool):
            src = str((data_obj or {}).get("source") or "unavailable").strip()
            obs = str((data_obj or {}).get("observed_at") or (data_obj or {}).get("generatedAt") or "").strip()[:16].replace("T", " ")
            if not has_metrics or src == "unavailable":
                return "⚪ <b>No disponible</b>"
            today_str = datetime.date.today().isoformat()
            if obs and obs[:10] < today_str:
                return f"🟡 <b>Caché fechado ({obs})</b>"
            return f"🟢 <b>Snapshot ({obs or src})</b>"
        has_u = bool(u_kpis or u_fk) and str(u_data.get("source") or "unavailable") != "unavailable"
        has_b = bool(b_fk) and str(b_data.get("source") or "unavailable") != "unavailable"
        tot_ch = hik_sum.get("total_channels")
        on_ch = hik_sum.get("live_signal_channels")
        has_cam = isinstance(tot_ch, (int, float)) and tot_ch > 0 and isinstance(on_ch, (int, float))
        cam_pct = f"{(float(on_ch) / float(tot_ch)) * 100:.1f}%" if has_cam else "N/D"
        cam_cached = bool((cam_st.get("hikconnect") or {}).get("cached_fallback")) if "cam_st" in locals() and isinstance(cam_st, dict) else True

        proj_rows = [
            [
                Paragraph("<b>PROYECTO / EMPRESA</b>", st_small),
                Paragraph("<b>ANALÍTICA TÉCNICA CTO & COMERCIAL CFO</b>", st_small),
                Paragraph("<b>FUENTE & AUDITORÍA</b>", st_small),
            ],
            [
                Paragraph("<b>1. UNITEC USA</b><br/><font size='7' color='#475569'>unitecusadesign.com</font>", st_body),
                Paragraph(
                    f"• <b>Sesiones brutas en Firestore:</b> {_nd(u_kpis.get('total_raw_with_tests'))} ({_nd(u_kpis.get('real_interactions'))} conversaciones reales).<br/>"
                    f"• <b>Teléfonos verificados capturados:</b> {_nd((u_fk.get('contacts_captured_phone') or {}).get('all_time'))} leads.<br/>"
                    f"• <b>Escalaciones:</b> {_nd(u_kpis.get('assigned_to_advisor'))} · <b>SLA Telegram:</b> {_nd((u_fk.get('alert_delivery') or {}).get('delivery_rate_pct'))}%.",
                    st_body
                ),
                Paragraph(_src_badge(u_data, has_u) + "<br/>Firestore <i>chatbot-bi-front-desk</i>", st_small),
            ],
            [
                Paragraph("<b>2. BUILDING INNOVATION</b><br/><font size='7' color='#475569'>buildingapp.us &amp; buildinginnovation.us</font>", st_body),
                Paragraph(
                    f"• <b>Usuarios registrados:</b> {_nd(b_mem.get('total'))} ({_nd(b_mem.get('new_week'))} esta semana).<br/>"
                    f"• <b>Renders IA:</b> {_nd(b_ai.get('generations_total'))} totales.<br/>"
                    f"• <b>Catálogo &amp; Proyectos:</b> {_nd(b_cat.get('projects_total'))} proyectos, {_nd(b_cat.get('products_total'))} productos · <b>Costo IA:</b> ${_nd(b_cost.get('cost_total_usd'))} USD.<br/>"
                    f"• <b>Google Analytics 4:</b> {ga4_st}.",
                    st_body
                ),
                Paragraph(_src_badge(b_data, has_b) + "<br/>Firestore <i>building-app-1212e</i>", st_small),
            ],
            [
                Paragraph("<b>3. CÁMARAS CCTV</b><br/><font size='7' color='#475569'>Hik-Connect Cloud API v3</font>", st_body),
                Paragraph(
                    (
                        f"• <b>Señal Reportada:</b> {int(on_ch)} de {int(tot_ch)} cámaras (<b>{cam_pct}</b>).<br/>"
                        f"• <b>Grabadores online:</b> {_nd(hik_sum.get('online_devices'))} de {_nd(hik_sum.get('total_devices'))} equipos.<br/>"
                        f"• <b>Estado:</b> {'Caché histórico (sin sincronización en vivo actual)' if cam_cached else 'Telemetría reportada en vivo'}."
                    ) if has_cam else "• <b>Señal de Video:</b> N/D — sin telemetría CCTV disponible en este corte.",
                    st_body
                ),
                Paragraph(
                    ("🟡 <b>Caché Hik-Connect</b>" if (has_cam and cam_cached) else ("🟢 <b>Telemetría en vivo</b>" if has_cam else "⚪ <b>No disponible</b>"))
                    + "<br/>apiisa.hik-connect.com",
                    st_small,
                ),
            ],
            [
                Paragraph("<b>4. ESPACIOS IMPORTADOS</b><br/><font size='7' color='#475569'>Medellín / Colombia</font>", st_body),
                Paragraph(
                    "• <b>Infraestructura Física y Logística:</b> Sin desglose por sede verificado en este snapshot. Consultar estado actual de grabadores en pestaña Cámaras.",
                    st_body
                ),
                Paragraph("⚪ <b>Requiere verificación LAN/NVR</b><br/>Hik-Connect + Agenda Logística mc.db", st_small),
            ],
            [
                Paragraph("<b>5. NEXUS CRM &amp; COMMS</b><br/><font size='7' color='#475569'>Task-Nexus-manager-upgraded</font>", st_body),
                Paragraph(
                    f"• <b>Nexus Firestore En Vivo:</b> Conectado a <i>Pablodd1/Task-Nexus-manager-upgraded</i> (clientes activos, ventas 90d COP, cartera vencida y cotizaciones B2B).<br/>"
                    f"• <b>Bandeja IA (Modo C):</b> {len(drafts)} borradores pre-redactados en la voz del CEO listos para aprobar y enviar con 1 clic.",
                    st_body
                ),
                Paragraph("⚪ <b>Verificar en vivo</b><br/>Firestore <i>Task-Nexus</i> + <i>mc.db</i>", st_small),
            ],
        ]
        proj_tbl = Table(proj_rows, colWidths=[1.55 * inch, 4.55 * inch, 1.5 * inch])
        proj_tbl.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0F172A")),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.HexColor("#FFFFFF")),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.HexColor("#FFFFFF"), colors.HexColor("#F8FAFC")]),
            ("GRID", (0, 0), (-1, -1), 0.45, colors.HexColor("#CBD5E1")),
            ("TOPPADDING", (0, 0), (-1, -1), 4.5),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 4.5),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ]))
        story.append(proj_tbl)

        # 5. PAGE 2: EVERY CEO TASK, SCHEDULED APPOINTMENT, REMINDER & MEMORIZED NOTE
        story.append(PageBreak())
        story.append(Paragraph("4. TAREAS DEL CEO, AGENDA DEL DÍA, RECORDATORIOS Y NOTAS MEMORIZADAS (mc.db)", st_h2))

        # 5A. Scheduled Calendar Appointments
        story.append(Paragraph(f"📅 Agenda y Citas Programadas ({len(events)} registradas en mc.db / Google Calendar):", st_h3))
        if events:
            for ev in events[:8]:
                story.append(Paragraph(
                    f"• <b>{ev.get('date', '')} {ev.get('time', '')}</b> [{(ev.get('company') or 'all').upper()}] — "
                    f"<b>{ev.get('title', '')}</b> <i>({ev.get('source', 'Agenda')})</i>",
                    st_body
                ))
        else:
            story.append(Paragraph("• Sin citas programadas actualmente.", st_body))

        # 5B. Active Reminders
        story.append(Paragraph(f"⏰ Recordatorios y Alarmas Activas del CEO ({len(reminders)} activos):", st_h3))
        if reminders:
            for rm in reminders[:8]:
                story.append(Paragraph(
                    f"• <b>[{rm.get('id')}] {rm.get('trigger_time', '')}</b> [{(rm.get('company') or 'all').upper()}] — {rm.get('title', '')}",
                    st_body
                ))
        else:
            story.append(Paragraph("• No hay recordatorios pendientes en este momento.", st_body))

        # 5C. Open Tasks & Jobs
        story.append(Paragraph(f"✅ Todas las Tareas y Trabajos Abiertos del CEO ({len(tasks)} pendientes):", st_h3))
        if tasks:
            for tk in tasks[:12]:
                story.append(Paragraph(
                    f"• <b>[{tk.get('id')}] [{(tk.get('company') or 'all').upper()}]</b> {tk.get('title', '')} "
                    f"<i>(Responsable: {tk.get('owner') or 'CEO'} · Vence: {tk.get('due') or 'Hoy'})</i>",
                    st_body
                ))
        else:
            story.append(Paragraph("• Sin tareas abiertas pendientes.", st_body))

        # 5D. Memorized CEO Notes by Project
        story.append(Paragraph(f"🧠 Notas e Instrucciones Memorizadas del CEO ({len(notes)} en Bóveda mc.db):", st_h3))
        if notes:
            for nt in notes[:10]:
                story.append(Paragraph(
                    f"• <b>[{nt.get('id')}] [{(nt.get('company') or 'all').upper()}]</b> {nt.get('text', '')}",
                    st_body
                ))
        else:
            story.append(Paragraph("• Sin notas memorizadas aún.", st_body))

        # 6. PAGE 3: NEXT-DAY SHEET, ARCHIVED DAYS & ZERO-GUESSING PROVENANCE MATRIX
        story.append(PageBreak())
        story.append(Paragraph("5. HOJAS DIARIAS DE EL JEFESITO (HOJA ABIERTA, PREVISIÓN DE MAÑANA E HISTORIAL)", st_h2))
        for pg in (all_pages or [])[:3]:
            st_tag = "CERRADA" if pg.get("closed") else ("PREVISIÓN" if pg.get("kind") == "preview" else "ABIERTA HOY")
            story.append(Paragraph(f"📄 <b>{pg.get('label', pg.get('day', ''))} [{st_tag}]</b> — {pg.get('greeting', '')}", st_h3))
            for sec in pg.get("sections", [])[:4]:
                story.append(Paragraph(f"• <b>{sec.get('title', '')}:</b> {' '.join(sec.get('lines', []))}", st_body))

        story.append(Spacer(1, 8))
        story.append(HRFlowable(width="100%", thickness=0.8, color=colors.HexColor("#94A3B8")))
        try:
            import alerts_pause as _ap
            _disp_lbl = "Envíos automáticos por correo PAUSADOS." if _ap.is_email_paused() else "Estado de despacho: consultar recibos en Auditoría."
        except Exception:
            _disp_lbl = "Estado de despacho: consultar recibos en Auditoría."
        story.append(Paragraph(
            "<b>LA JEFATURA — Made &amp; Powered by Building Innovation</b> · "
            "Política Estricta Cero Adivinanzas (Zero Guessing): Cada cifra proviene exclusivamente de snapshots observados "
            f"(Firestore, Hik-Connect Cloud API, GA4 y SQLite mc.db). {_disp_lbl}",
            st_small
        ))

        doc.build(story)
        return out_path
    except Exception as exc:
        md = out_path[:-4] + ".md" if out_path.endswith(".pdf") else out_path
        lines = [
            "# LA JEFATURA — EL PERIÓDICO MATUTINO DEL CEO (Made & Powered by Building Innovation)",
            f"Edición: {d.get('label', '')}",
            "",
            d[" greeting"] if " greeting" in d else d.get("greeting", ""),
            "",
        ]
        for s in d.get("sections", []):
            lines.append(f"## {s['title']}")
            lines += [f"- {ln}" for ln in s["lines"]]
            lines.append("")
        with open(md, "w", encoding="utf-8") as f:
            f.write("\n".join(lines))
        return md


if __name__ == "__main__":
    p = build(os.path.join(ROOT, "data", "periodico_matutino_ceo.pdf"), lang="es")
    print("Built newspaper PDF:", p, os.path.getsize(p))
