/**
 * La Jefatura — Calm Single-Focus Workspace, Full Camera Surveillance, Provider-Filtered Comms & Live Badges
 * (`widgets/clean-workspace-ui.js`)
 * ============================================================================================================
 * 1. Retires the redundant collapsible left sidebar (`#ljGlassSidebar`) and reclaims full horizontal width.
 * 2. Provides a sticky Main Pane Bar (`#ljWorkspaceTabs`) with REAL live pending/unread/status counts across
 *    every company extremity and communication/planner tab, plus a compact "Más ▾" menu for admin panels.
 * 3. Renders per-company ("Extremities") and per-task real-time results on Home (`#ljExtremitiesResultsGrid`).
 * 4. Restores ALL real Camera Surveillance intelligence (`co:cameras`) from Hik-Connect (5 NVRs, 55 channels,
 *    11.04 TB disks, IDEO offline nodes), JEV AI + SAM 3.1, People Breaks roster, Vigilant alerts, and PDF.
 * 5. Adds real Email Provider filters (`Todos` | `Gmail` | `Hotmail` | `Hostinger`) + live Gmail/iCal sync
 *    strip, and real Text Channel filters (`Todos` | `WhatsApp` | `Telegram` | `SMS`).
 */
(function () {
  "use strict";

  if (window.__ljCleanWorkspaceMounted) return;
  window.__ljCleanWorkspaceMounted = true;

  const UI_STATE = {
    activeView: "home", // "home" | "co:unitec" | "co:building" | "co:espacios" | "co:saleinn" | "co:cameras" | "tab:comms" | "tab:texts" | "tab:calls" | "tab:tasks_cal"
    emailProviderFilter: "all", // "all" | "gmail" | "hotmail" | "hostinger"
    emailTriageFilter: "all", // "all" | "vip_human" | "newsletter_digest" | "automated_receipt"
    emailFilter: "all", // "all" | "pending" | "sent"
    emailSearch: "",
    selectedEmailIdx: 0,
    selectedEmailKey: "",
    emailDraftEdits: {},
    emailsCache: [],
    emailProviders: null,
    osSpaceCache: null,
    textChannelFilter: "all", // "all" | "whatsapp" | "telegram" | "sms"
    textFilter: "pending", // "pending" | "all" | "sent"
    textSearch: "",
    selectedTextIdx: 0,
    textsCache: [],
    waStatus: null,
    plannerSubTab: "all", // "all" | "tasks" | "calendar" | "meetings" | "reminders"
    cameraSubTab: "minimal", // "minimal" | "fleet" | "cv" | "ops" | "alerts"
    intelCache: null,
    camerasCache: null,
    camDeepCvCache: null,
    camMinKpiCache: null,
  };

  function esc(s) {
    return String(s == null ? "" : s)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function fmtMoney(n) {
    return "$" + Math.round(Number(n || 0)).toLocaleString("en-US");
  }

  function fmtDateTs(ts) {
    if (!ts) return "";
    try {
      const d = new Date(Number(ts) * 1000);
      return d.toLocaleDateString("es-CO", { month: "short", day: "numeric" }) + " · " + d.toLocaleTimeString("es-CO", { hour: "2-digit", minute: "2-digit" });
    } catch (_) {
      return "";
    }
  }

  function sumStorageTb(devices) {
    let totalGb = 0;
    (devices || []).forEach((dv) => {
      const raw = String(dv.disks_summary || "");
      const tbMatches = raw.match(/([\d.]+)\s*TB/gi) || [];
      const gbMatches = raw.match(/([\d.]+)\s*GB/gi) || [];
      tbMatches.forEach((m) => { totalGb += parseFloat(m) * 1024; });
      gbMatches.forEach((m) => { totalGb += parseFloat(m); });
    });
    return totalGb ? (totalGb / 1024).toFixed(2) + " TB" : "Sin dato";
  }

  // ───────────────────────────────────────────────────────────────────────────
  // 1. Calm Theme-Native CSS + Retire Redundant Sidebar + Reclaim Full Space
  // ───────────────────────────────────────────────────────────────────────────
  const css = document.createElement("style");
  css.id = "lj-clean-workspace-styles";
  css.textContent = `
    /* Permanently retire redundant left sidebar & reclaim 100% horizontal space */
    #ljGlassSidebar,
    .lj-glass-sidebar {
      display: none !important;
      visibility: hidden !important;
      width: 0 !important;
      pointer-events: none !important;
    }
    html body,
    html body.sidebar-collapsed,
    html body:not(.sidebar-collapsed),
    html body.sidebar-expanded {
      padding-left: 0 !important;
      margin-left: 0 !important;
    }

    header {
      position: relative !important;
      top: auto !important;
      z-index: 50 !important;
      padding: 8px 16px !important;
      gap: 7px !important;
      min-height: 52px;
      margin: 8px 14px 0 !important;
    }

    /* Real-Time World Countries Scrolling Ticker (Top Bar · Zero Weather) */
    #ljCountryClockTicker {
      width: 100%;
      height: 32px;
      overflow: hidden;
      background: var(--panel2, #faf7f0);
      border-bottom: 1px solid var(--hair, rgba(28, 25, 23, 0.12));
      display: flex;
      align-items: center;
      user-select: none;
    }
    .lj-ticker-track-wrap {
      display: flex;
      align-items: center;
      width: max-content;
      will-change: transform;
      animation: ljTickerScrollLeft 42s linear infinite;
    }
    #ljCountryClockTicker:hover .lj-ticker-track-wrap {
      animation-play-state: paused;
    }
    @keyframes ljTickerScrollLeft {
      from { transform: translateX(0); }
      to { transform: translateX(-50%); }
    }
    .lj-ticker-track {
      display: inline-flex;
      align-items: center;
      gap: 24px;
      padding-right: 24px;
      white-space: nowrap;
    }
    .lj-ticker-item {
      display: inline-flex;
      align-items: center;
      gap: 6px;
      font-size: 11.5px;
      font-weight: 700;
      color: var(--txt2, #44403c);
    }
    .lj-ticker-time {
      font-family: 'JetBrains Mono', monospace;
      font-weight: 800;
      color: var(--acc, #b45309);
      font-variant-numeric: tabular-nums;
    }
    .lj-ticker-dot {
      opacity: 0.35;
      font-size: 10px;
    }

    /* Hide Home-only header clutter on ANY specific Company or Service/Task tab */
    body.lj-subview-active #slotPill,
    body.lj-subview-active #clock,
    body.lj-subview-active #hdrMinimalBtn,
    body.lj-subview-active #headerStopVoiceBtn,
    body.lj-subview-active #headerPlayBriefBtn,
    body.lj-subview-active #jfGreetPill,
    body.lj-subview-active #langBtn,
    body.lj-subview-active #pdfBtn,
    body.lj-subview-active #brandSub,
    body.lj-subview-active #reopenCeoSplash3DBtn,
    body.lj-subview-active header button[onclick*="/website"],
    body.lj-subview-active header button[onclick*="/instagram"],
    body.lj-subview-active #ljWorldTimeWeatherStrip,
    body.lj-subview-active #mcVoiceChatBarSection,
    body.lj-subview-active #ljActiveViewBanner,
    body.lj-subview-active #jfGreeting,
    body.lj-subview-active #ljCtoExecutiveHub {
      display: none !important;
    }

    body.lj-company-focus #ceoMinimalCockpit,
    body.lj-company-focus #overviewForeseenStrip,
    body.lj-company-focus #allCompaniesSummarySection,
    body.lj-company-focus #overviewMainGrid {
      display: none !important;
    }

    #ljSubBackBtn {
      display: none;
      align-items: center;
      gap: 6px;
      padding: 6px 12px;
      border-radius: 999px;
      background: var(--inset);
      color: var(--txt);
      border: 1px solid var(--hair);
      font-size: 12px;
      font-weight: 800;
      cursor: pointer;
    }
    #ljSubBackBtn:hover { border-color: var(--acc); color: var(--acc); }
    body.lj-subview-active #ljSubBackBtn { display: inline-flex; }

    #ljSubCurrentTitle {
      display: none;
      font-size: 13.5px;
      font-weight: 900;
      color: var(--acc);
      padding-left: 6px;
      white-space: nowrap;
    }
    body.lj-subview-active #ljSubCurrentTitle { display: inline-flex; align-items: center; gap: 6px; }

    /* Single-Row Main Pane Navigation Bar with Live Counts */
    #ljWorkspaceTabs {
      position: sticky;
      top: 0;
      z-index: 55;
      background: var(--hdr, var(--panel));
      backdrop-filter: blur(10px);
      border-bottom: 1px solid var(--hair);
      padding: 7px 14px;
      display: flex;
      align-items: center;
      flex-wrap: wrap;
      gap: 5px;
    }
    .lj-wtab {
      display: inline-flex;
      align-items: center;
      gap: 5px;
      padding: 5px 10px;
      border-radius: 999px;
      border: 1px solid var(--hair);
      background: var(--panel);
      color: var(--txt2);
      font-size: 11.5px;
      font-weight: 700;
      cursor: pointer;
      white-space: nowrap;
      transition: all 0.14s ease;
    }
    .lj-wtab:hover { border-color: var(--acc); color: var(--txt); }
    .lj-wtab:focus { outline: none; }
    .lj-wtab:focus-visible { outline: 2px solid var(--acc); outline-offset: 2px; }
    .lj-wtab.active {
      background: var(--acc);
      color: var(--onacc);
      border-color: var(--acc);
      font-weight: 800;
    }
    .lj-wtab-sep {
      width: 1px;
      height: 18px;
      background: var(--hair);
      margin: 0 3px;
      flex-shrink: 0;
    }
    .lj-wtab-badge {
      padding: 1px 6px;
      border-radius: 999px;
      font-size: 10px;
      font-weight: 800;
      background: rgba(0, 0, 0, 0.12);
      font-variant-numeric: tabular-nums;
    }
    .lj-wtab-badge:empty { display: none; }
    .lj-wtab.active .lj-wtab-badge {
      background: rgba(0, 0, 0, 0.24);
      color: #ffffff;
    }

    /* Compact "Más ▾" Dropdown for Secondary Admin Views */
    .lj-more-wrap {
      position: relative;
      margin-left: auto;
    }
    .lj-more-menu {
      position: absolute;
      right: 0;
      top: calc(100% + 6px);
      width: 245px;
      background: var(--panel);
      border: 1px solid var(--hair);
      border-radius: 13px;
      box-shadow: 0 12px 30px rgba(0,0,0,0.22);
      padding: 6px;
      display: none;
      flex-direction: column;
      gap: 3px;
      z-index: 200;
    }
    .lj-more-menu.open { display: flex; }
    .lj-more-item {
      text-align: left;
      width: 100%;
      padding: 7px 10px;
      border-radius: 8px;
      border: 0;
      background: transparent;
      color: var(--txt);
      font-size: 12px;
      font-weight: 700;
      cursor: pointer;
    }
    .lj-more-item:hover { background: var(--inset); color: var(--acc); }

    /* Expanded Full-Space Containers */
    #ljCompanyFocusPane {
      display: none;
      max-width: 1440px;
      margin: 16px auto 36px;
      padding: 0 16px;
    }
    body.lj-company-focus #ljCompanyFocusPane { display: block; }

    .lj-focus-shell {
      background: var(--panel);
      border: 1px solid var(--hair);
      border-radius: 18px;
      padding: 20px 22px 84px;
      display: flex;
      flex-direction: column;
      gap: 16px;
    }
    .lj-focus-head {
      display: flex;
      justify-content: space-between;
      align-items: flex-start;
      gap: 12px;
      flex-wrap: wrap;
      border-bottom: 1px solid var(--hair);
      padding-bottom: 14px;
    }
    .lj-kpi-strip, .lj-kpi-row {
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(185px, 1fr));
      gap: 12px;
    }
    .lj-kpi-box {
      background: var(--inset);
      border: 1px solid var(--hair);
      border-radius: 13px;
      padding: 13px 15px;
    }
    .lj-kpi-box .k-lbl { font-size: 11px; font-weight: 800; text-transform: uppercase; letter-spacing: 0.04em; color: var(--dim); }
    .lj-kpi-box .k-val { font-size: 23px; font-weight: 900; color: var(--txt); margin-top: 4px; }
    .lj-kpi-box .k-sub { font-size: 11.5px; color: var(--txt2); margin-top: 3px; }
    .lj-two-col {
      display: grid;
      grid-template-columns: 1.2fr 1fr;
      gap: 14px;
    }
    @media (max-width: 960px) { .lj-two-col { grid-template-columns: 1fr; } }
    .lj-subcard {
      background: var(--inset);
      border: 1px solid var(--hair);
      border-radius: 14px;
      padding: 15px 16px;
      display: flex;
      flex-direction: column;
      gap: 10px;
    }
    .lj-subcard h4 { margin: 0; font-size: 13.5px; font-weight: 900; color: var(--txt); }

    /* Home Extremities Grid (suppress legacy duplicate summary rows) */
    #ceoDailyResultsRows {
      display: none !important;
    }
    #ljExtremitiesResultsGrid {
      margin-top: 14px;
      display: flex;
      flex-direction: column;
      gap: 12px;
    }
    .lj-ext-sec-lbl {
      font-size: 11px;
      font-weight: 900;
      letter-spacing: 0.06em;
      text-transform: uppercase;
      color: var(--dim);
      margin-bottom: 6px;
    }
    .lj-ext-grid {
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(230px, 1fr));
      gap: 10px;
    }
    .lj-ext-card {
      background: var(--inset);
      border: 1px solid var(--hair);
      border-radius: 13px;
      padding: 12px 14px;
      display: flex;
      flex-direction: column;
      justify-content: space-between;
      gap: 8px;
    }
    .lj-ext-top {
      display: flex;
      justify-content: space-between;
      align-items: center;
      gap: 6px;
    }
    .lj-ext-title { font-size: 13px; font-weight: 900; color: var(--txt); }
    .lj-ext-metric { font-size: 20px; font-weight: 900; color: var(--acc); line-height: 1.15; }
    .lj-ext-sub { font-size: 11.5px; color: var(--txt2); line-height: 1.4; }
    .lj-ext-btns { display: flex; gap: 6px; flex-wrap: wrap; }

    /* Sync Strip for Email & Texts */
    .lj-sync-strip {
      background: var(--panel);
      border: 1px solid var(--hair);
      border-radius: 13px;
      padding: 10px 14px;
      margin-bottom: 12px;
      display: flex;
      align-items: center;
      justify-content: space-between;
      flex-wrap: wrap;
      gap: 10px;
      font-size: 12px;
    }
    .lj-sync-pills { display: flex; gap: 8px; flex-wrap: wrap; align-items: center; }
    .lj-sync-chip {
      display: inline-flex;
      align-items: center;
      gap: 6px;
      padding: 4px 10px;
      border-radius: 999px;
      background: var(--inset);
      border: 1px solid var(--hair);
      font-weight: 700;
      color: var(--txt);
    }

    /* Clean Master-Detail Split Layout for Email & Texts */
    .lj-split-hub {
      display: grid;
      grid-template-columns: 380px 1fr;
      gap: 14px;
      min-height: 420px;
      align-items: start;
    }
    @media (max-width: 980px) { .lj-split-hub { grid-template-columns: 1fr; } }
    .lj-list-pane {
      background: var(--panel);
      border: 1px solid var(--hair);
      border-radius: 16px;
      display: flex;
      flex-direction: column;
      overflow: hidden;
      min-height: 180px;
      max-height: min(690px, calc(100vh - 300px));
      align-self: start;
    }
    .lj-list-top {
      padding: 12px;
      border-bottom: 1px solid var(--hair);
      display: flex;
      flex-direction: column;
      gap: 8px;
      background: var(--panel2);
    }
    .lj-filter-row { display: flex; gap: 5px; flex-wrap: wrap; }
    .lj-fpill {
      padding: 4px 9px;
      border-radius: 999px;
      border: 1px solid var(--hair);
      background: var(--panel);
      color: var(--txt2);
      font-size: 11px;
      font-weight: 700;
      cursor: pointer;
    }
    .lj-fpill.active { background: var(--acc); color: var(--onacc); border-color: var(--acc); }
    .lj-search-in {
      width: 100%;
      box-sizing: border-box;
      padding: 7px 11px;
      border-radius: 9px;
      border: 1px solid var(--hair);
      background: var(--inset);
      color: var(--txt);
      font-size: 12px;
      outline: none;
    }
    .lj-list-scroll {
      flex: 1;
      min-height: 0;
      overflow-y: auto;
      padding: 8px 8px 12px;
      display: flex;
      flex-direction: column;
      gap: 6px;
    }
    .lj-item-row {
      text-align: left;
      width: 100%;
      padding: 10px 12px;
      border-radius: 11px;
      border: 1px solid transparent;
      background: var(--inset);
      cursor: pointer;
      display: flex;
      flex-direction: column;
      gap: 4px;
      transition: all 0.12s ease;
    }
    .lj-item-row:hover { border-color: var(--hair); }
    .lj-item-row.selected {
      background: var(--panel);
      border-color: var(--acc);
      box-shadow: 0 2px 10px rgba(0, 0, 0, 0.06);
    }
    .lj-item-top { display: flex; justify-content: space-between; align-items: center; gap: 6px; }
    .lj-item-sender { font-size: 12.5px; font-weight: 800; color: var(--txt); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
    .lj-item-subj { font-size: 12px; font-weight: 700; color: var(--txt2); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
    .lj-item-prev { font-size: 11.5px; color: var(--dim); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
    .lj-mini-btn:disabled { opacity: 0.45 !important; cursor: not-allowed !important; filter: grayscale(0.35); }
    @media (max-height: 820px) {
      .lj-list-top { padding: 8px 10px !important; gap: 5px !important; }
      .lj-filter-row { gap: 4px !important; }
      .lj-fpill { padding: 2px 7px !important; font-size: 10px !important; }
      .lj-search-in { padding: 5px 9px !important; font-size: 11px !important; }
      .lj-item-row { padding: 7px 10px !important; gap: 2px !important; }
    }

    .lj-detail-pane {
      background: var(--panel);
      border: 1px solid var(--hair);
      border-radius: 16px;
      padding: 18px 20px;
      display: flex;
      flex-direction: column;
      gap: 14px;
    }
    .lj-msg-bubble {
      padding: 14px 16px;
      border-radius: 13px;
      background: var(--inset);
      border: 1px solid var(--hair);
      font-size: 13px;
      line-height: 1.55;
      color: var(--txt);
      word-break: break-word;
    }
    .lj-reply-box {
      width: 100%;
      box-sizing: border-box;
      min-height: 92px;
      padding: 11px 13px;
      border-radius: 12px;
      border: 1.5px solid var(--hair);
      background: var(--panel2);
      color: var(--txt);
      font-family: inherit;
      font-size: 13px;
      line-height: 1.5;
      resize: vertical;
      outline: none;
    }
    .lj-reply-box:focus { border-color: var(--acc); }

    /* Camera Fleet Cards */
    .lj-cam-fleet {
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(280px, 1fr));
      gap: 10px;
    }
    .lj-cam-dev {
      background: var(--inset);
      border: 1px solid var(--hair);
      border-radius: 13px;
      padding: 12px 14px;
      display: flex;
      flex-direction: column;
      gap: 8px;
    }
    .lj-ch-grid {
      display: grid;
      grid-template-columns: repeat(auto-fill, minmax(175px, 1fr));
      gap: 6px;
      margin-top: 8px;
    }
    .lj-ch-pill {
      padding: 5px 8px;
      border-radius: 8px;
      background: var(--panel);
      border: 1px solid var(--hair);
      font-size: 11px;
      display: flex;
      justify-content: space-between;
      align-items: center;
      gap: 4px;
    }

    /* Clean Tasks · Calendar · Meetings Planner */
    .lj-planner-grid {
      display: grid;
      grid-template-columns: repeat(2, minmax(0, 1fr));
      gap: 14px;
    }
    @media (max-width: 1020px) { .lj-planner-grid { grid-template-columns: 1fr; } }
    .lj-planner-col {
      background: var(--panel);
      border: 1px solid var(--hair);
      border-radius: 16px;
      padding: 15px 16px;
      display: flex;
      flex-direction: column;
      gap: 10px;
    }
    .lj-planner-col-hdr {
      display: flex;
      justify-content: space-between;
      align-items: center;
      padding-bottom: 8px;
      border-bottom: 1px solid var(--hair);
    }
    .lj-planner-col-hdr h4 { margin: 0; font-size: 14px; font-weight: 900; color: var(--txt); }
    .lj-date-lbl {
      font-size: 10.5px;
      font-weight: 900;
      text-transform: uppercase;
      letter-spacing: 0.06em;
      color: var(--acc);
      margin-top: 6px;
    }
    .lj-cal-row, .lj-task-row, .lj-meet-card {
      padding: 10px 12px;
      border-radius: 11px;
      background: var(--inset);
      border: 1px solid var(--hair);
      display: flex;
      align-items: flex-start;
      gap: 10px;
    }
    .lj-time-chip {
      padding: 4px 8px;
      border-radius: 8px;
      background: var(--panel);
      border: 1px solid var(--hair);
      font-family: 'JetBrains Mono', monospace;
      font-size: 11.5px;
      font-weight: 800;
      color: var(--acc);
      white-space: nowrap;
      flex-shrink: 0;
    }
    .lj-check-btn {
      width: 22px;
      height: 22px;
      border-radius: 6px;
      border: 1.5px solid var(--hair);
      background: var(--panel);
      color: var(--ok);
      font-size: 12px;
      font-weight: 900;
      cursor: pointer;
      display: inline-flex;
      align-items: center;
      justify-content: center;
      flex-shrink: 0;
      margin-top: 1px;
    }
    .lj-check-btn.done { background: var(--ok); color: #fff; border-color: var(--ok); }
    .lj-del-x {
      background: transparent;
      border: 1px solid var(--hair);
      color: var(--dim);
      border-radius: 7px;
      padding: 3px 7px;
      font-size: 11px;
      font-weight: 800;
      cursor: pointer;
      flex-shrink: 0;
    }
    .lj-del-x:hover { border-color: var(--crit); color: var(--crit); }
    .lj-meet-card { flex-direction: column; gap: 6px; }
    .lj-details-clean {
      margin-top: 8px;
      padding: 10px 12px;
      border-radius: 11px;
      background: var(--inset);
      border: 1px solid var(--hair);
      font-size: 12px;
    }
    .lj-details-clean summary { cursor: pointer; font-weight: 800; color: var(--txt2); }

    /* Provenance Legend & Limestone-Safe Camera / Decision Styles */
    .lj-prov-legend {
      display: flex;
      align-items: center;
      gap: 8px;
      flex-wrap: wrap;
      padding: 10px 12px;
      border-radius: 12px;
      background: var(--inset);
      border: 1px solid var(--hair);
      font-size: 11.5px;
      color: var(--txt2);
    }
    .lj-prov-badge {
      display: inline-flex;
      align-items: center;
      gap: 4px;
      padding: 2px 8px;
      border-radius: 999px;
      font-size: 10px;
      font-weight: 800;
      letter-spacing: 0.03em;
      white-space: nowrap;
      border: 1px solid;
    }
    .lj-prov-badge.live { background: #dcfce7; color: #14532d; border-color: #86efac; }
    .lj-prov-badge.cache { background: #fef3c7; color: #78350f; border-color: #fcd34d; }
    .lj-prov-badge.sim { background: #f3e8ff; color: #581c87; border-color: #d8b4fe; }
    .lj-prov-badge.sqlite { background: #e0f2fe; color: #0c4a6e; border-color: #7dd3fc; }
    .lj-prov-badge.target { background: #dbeafe; color: #1e3a8a; border-color: #93c5fd; }
    .lj-prov-badge.crit { background: #fee2e2; color: #7f1d1d; border-color: #fca5a5; }
    .lj-table-wrap {
      overflow-x: auto;
      border: 1px solid var(--hair);
      border-radius: 12px;
      background: var(--panel);
    }
    .lj-cam-table {
      width: 100%;
      border-collapse: collapse;
      font-size: 11.5px;
    }
    .lj-cam-table th {
      background: var(--panel2);
      color: var(--txt2);
      font-size: 10.5px;
      font-weight: 800;
      text-transform: uppercase;
      padding: 8px 10px;
      text-align: left;
      border-bottom: 1px solid var(--hair);
      white-space: nowrap;
    }
    .lj-cam-table td {
      padding: 8px 10px;
      vertical-align: top;
      color: var(--txt);
      border-bottom: 1px solid var(--hair);
    }
    .lj-cam-toolbar {
      display: grid;
      gap: 8px;
      padding: 10px;
      border-radius: 12px;
      background: var(--panel2);
      border: 1px solid var(--hair);
    }
    @media (max-width: 960px) {
      .lj-cam-toolbar { grid-template-columns: 1fr !important; }
    }
    .lj-cam-code {
      background: var(--panel);
      border: 1px solid var(--hair);
      padding: 1px 5px;
      border-radius: 5px;
      font-family: 'JetBrains Mono', monospace;
      font-size: 10.5px;
      color: var(--txt);
    }
    .lj-hour-grid {
      display: grid;
      grid-template-columns: repeat(12, minmax(0, 1fr));
      gap: 4px;
    }
    @media (max-width: 720px) {
      .lj-hour-grid { grid-template-columns: repeat(6, minmax(0, 1fr)); }
    }
    .lj-hour-cell {
      background: var(--panel);
      border: 1px solid var(--hair);
      border-radius: 8px;
      padding: 5px 4px;
      text-align: center;
      font-size: 10px;
      color: var(--txt2);
    }
    .lj-hour-bar-wrap {
      height: 34px;
      display: flex;
      align-items: flex-end;
      justify-content: center;
      margin: 3px 0;
    }
    .lj-hour-bar {
      width: 68%;
      border-radius: 3px 3px 0 0;
      background: var(--acc, #b45309);
      min-height: 2px;
    }
    .lj-break-pill {
      display: inline-block;
      padding: 2px 6px;
      border-radius: 999px;
      font-size: 10px;
      font-weight: 700;
      border: 1px solid var(--hair);
      background: var(--panel);
      color: var(--txt);
      margin: 2px 3px 2px 0;
    }
    .lj-break-pill.exceeded {
      background: #fee2e2;
      color: #7f1d1d;
      border-color: #fca5a5;
    }
    .lj-dec-card {
      background: var(--panel);
      border: 1px solid var(--hair);
      border-left: 3px solid var(--acc);
      border-radius: 11px;
      padding: 10px 12px;
      display: flex;
      flex-direction: column;
      gap: 6px;
    }
    /* Minimalist Executive KPI Cards & Calm Dashboard */
    .lj-mkpi-grid {
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(220px, 1fr));
      gap: 12px;
    }
    .lj-mkpi-card {
      background: var(--panel);
      border: 1px solid var(--hair);
      border-radius: 16px;
      padding: 16px 18px;
      display: flex;
      flex-direction: column;
      justify-content: space-between;
      gap: 6px;
      box-shadow: 0 2px 10px rgba(28, 25, 23, 0.03);
    }
    .lj-mkpi-top {
      display: flex;
      justify-content: space-between;
      align-items: center;
      gap: 8px;
      font-size: 11px;
      font-weight: 800;
      text-transform: uppercase;
      letter-spacing: 0.05em;
      color: var(--txt2);
    }
    .lj-mkpi-val {
      font-size: 27px;
      font-weight: 900;
      letter-spacing: -0.02em;
      line-height: 1.15;
      color: var(--txt);
    }
    .lj-mkpi-sub {
      font-size: 12px;
      color: var(--txt2);
      line-height: 1.4;
    }
    .lj-mkpi-bar {
      height: 5px;
      border-radius: 999px;
      background: var(--inset);
      overflow: hidden;
      margin-top: 4px;
    }
    .lj-mkpi-bar > span {
      display: block;
      height: 100%;
      border-radius: 999px;
      background: var(--ok, #15803d);
    }
    .lj-site-row {
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(215px, 1fr));
      gap: 10px;
    }
    .lj-site-pill {
      background: var(--panel);
      border: 1px solid var(--hair);
      border-radius: 13px;
      padding: 12px 14px;
      display: flex;
      flex-direction: column;
      gap: 5px;
    }
    .lj-prio-item {
      background: var(--panel);
      border: 1px solid var(--hair);
      border-radius: 12px;
      padding: 11px 14px;
      display: flex;
      justify-content: space-between;
      align-items: center;
      gap: 10px;
      flex-wrap: wrap;
    }
    @keyframes ljSyncFlashPulse {
      0% { box-shadow: 0 0 0 0 rgba(212, 175, 55, 0.55); }
      45% { box-shadow: 0 0 0 6px rgba(212, 175, 55, 0.25); }
      100% { box-shadow: 0 0 0 0 rgba(212, 175, 55, 0); }
    }
    .lj-live-sync-flash {
      animation: ljSyncFlashPulse 1.1s ease-out;
    }

    /* ── Standardized Minimalist Typography, Bold Highlights & Mobile/iPhone UX ── */
    #ljWorkspaceTabs, .lj-focus-shell, .lj-subcard, .lj-mkpi-card, .lj-ext-card {
      font-family: 'Inter', -apple-system, BlinkMacSystemFont, 'SF Pro Text', 'Segoe UI', sans-serif;
      -webkit-font-smoothing: antialiased;
    }
    .lj-mkpi-val, .lj-kpi-box .k-val, .lj-ext-metric, .lj-time-chip, .lj-cam-table td, .lj-hour-cell {
      font-variant-numeric: tabular-nums;
    }
    .lj-b { font-weight: 700; color: var(--txt); }
    .lj-hi {
      display: inline-block;
      padding: 1px 6px;
      border-radius: 6px;
      background: rgba(180, 83, 9, 0.11);
      color: #78350f;
      border: 1px solid rgba(180, 83, 9, 0.24);
      font-weight: 700;
      font-variant-numeric: tabular-nums;
    }
    .lj-hi-ok {
      display: inline-block;
      padding: 1px 6px;
      border-radius: 6px;
      background: #dcfce7;
      color: #14532d;
      border: 1px solid #86efac;
      font-weight: 700;
    }
    .lj-hi-crit {
      display: inline-block;
      padding: 1px 6px;
      border-radius: 6px;
      background: #fee2e2;
      color: #7f1d1d;
      border: 1px solid #fca5a5;
      font-weight: 700;
    }
    .lj-kbd {
      font-family: 'JetBrains Mono', ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
      font-size: 11.5px;
      font-weight: 600;
      padding: 2px 6px;
      border-radius: 6px;
      background: var(--inset);
      color: var(--txt);
      border: 1px solid var(--hair);
      word-break: break-all;
    }
    .lj-dev-grid {
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(min(100%, 310px), 1fr));
      gap: 12px;
    }
    .lj-smoke-row {
      display: flex;
      justify-content: space-between;
      align-items: center;
      gap: 10px;
      flex-wrap: wrap;
      padding: 8px 10px;
      border-radius: 9px;
      background: var(--panel);
      border: 1px solid var(--hair);
      font-size: 12px;
    }
    @media (max-width: 768px) {
      #ljWorkspaceTabs {
        padding: 8px 10px !important;
        gap: 5px !important;
      }
      .lj-wtab {
        padding: 6px 10px !important;
        font-size: 11.5px !important;
        min-height: 36px;
      }
      .lj-focus-shell {
        padding: 13px 12px !important;
        border-radius: 14px !important;
      }
      .lj-mini-btn {
        min-height: 36px;
        padding: 6px 10px !important;
      }
      .lj-mkpi-grid, .lj-ext-grid, .lj-site-row, .lj-cam-fleet {
        grid-template-columns: 1fr !important;
      }
      .lj-split-hub {
        grid-template-columns: 1fr !important;
        min-height: 0 !important;
      }
    }
  `;
  document.head.appendChild(css);

  // ───────────────────────────────────────────────────────────────────────────
  // 2. Main Pane Bar + Real Live Counts + More Menu
  // ───────────────────────────────────────────────────────────────────────────
  const TABS_SPEC = [
    { id: "home", label: "🏠 Home" },
    { id: "co:personal", label: "🏡 Vida Privada", badgeId: "wtBadgePersonal" },
    { sep: true },
    { id: "co:unitec", label: "🏛️ UNITEC", badgeId: "wtBadgeUnitec" },
    { id: "co:building", label: "🏗️ BuildingApp", badgeId: "wtBadgeBuilding" },
    { id: "co:espacios", label: "🏭 Espacios", badgeId: "wtBadgeEspacios" },
    { id: "co:saleinn", label: "💼 Nexus", badgeId: "wtBadgeNexus" },
    { id: "co:cameras", label: "📹 Cámaras", badgeId: "wtBadgeCameras" },
    { sep: true },
    { id: "tab:comms", label: "✉️ Email", badgeId: "wtBadgeEmail" },
    { id: "tab:texts", label: "💬 Texts", badgeId: "wtBadgeText" },
    { id: "tab:calls", label: "📞 Calls", badgeId: "wtBadgeCalls" },
    { id: "tab:tasks_cal", label: "📅 Tasks & Cal", badgeId: "wtBadgePlan" },
    { id: "co:computer", label: "💻 Dispositivos", badgeId: "wtBadgeComputer" },
    { id: "co:connections", label: "🔌 Conexiones", badgeId: "wtBadgeConn" },
    { id: "co:audit", label: "📋 Auditoría", badgeId: "wtBadgeAudit" },
  ];

  const VIEW_TITLES = {
    "home": "Home · Resultados del Día",
    "co:personal": "🏡 Vida Privada · Memoria Ejecutiva & Portales",
    "co:computer": "💻 Dispositivos · Win · Mac · iPhone",
    "co:connections": "🔌 Conexiones Pendientes · Pasos & Confirmación En Vivo",
    "co:audit": "📋 Auditoría Total · Transacciones, Aprobados & Recuperación",
    "co:unitec": "🏛️ UNITEC USA",
    "co:building": "🏗️ BuildingApp AI",
    "co:espacios": "🏭 Espacios Importados & Pick-In",
    "co:saleinn": "💼 Nexus CRM · Pipeline & Ventas",
    "co:cameras": "📹 Camera Surveillance · 55 Cámaras",
    "tab:comms": "✉️ Email Inbox (Gmail · Hotmail · Hostinger)",
    "tab:texts": "💬 Texts (WhatsApp · Telegram · SMS)",
    "tab:calls": "📞 Llamadas IA & Transcripciones",
    "tab:tasks_cal": "📅 Tasks · Calendar · Meetings · Reminders",
    "tab:notes_vault": "📝 Notas & Memoria CEO",
    "tab:outcomes": "📈 Resultados & Monitoreo",
    "tab:behavior": "🧠 Cerebro Conductual",
    "tab:blogs": "📰 Periódico PDF & Guías",
    "tab:assistant": "🎙️ Super Asistente",
    "tab:setup": "🔌 Conexiones & Configuración",
  };

  function fitEmailListToViewportDock() {
    const dock = document.getElementById("ljYellowDockBar");
    const dockRect = dock ? dock.getBoundingClientRect() : null;
    document.querySelectorAll(".lj-list-pane").forEach((listPane) => {
      const paneRect = listPane.getBoundingClientRect();
      if (paneRect.width <= 0 || paneRect.height <= 0) return;
      let avail = Math.floor(window.innerHeight - paneRect.top - 24);
      if (dockRect && dockRect.width > 0 && dockRect.height > 0) {
        const horizOverlap = paneRect.left < dockRect.right + 8 && paneRect.right > dockRect.left - 8;
        if (horizOverlap && dockRect.top > paneRect.top) {
          avail = Math.min(avail, Math.floor(dockRect.top - paneRect.top - 14));
        }
      }
      const clamped = Math.max(180, Math.min(690, avail));
      listPane.style.maxHeight = clamped + "px";
    });
  }

  function setWorkspaceView(viewId) {
    UI_STATE.activeView = viewId;
    window.__ljActiveWorkspaceView = viewId;
    const isHome = viewId === "home";
    const isCo = viewId.startsWith("co:");
    const isTab = viewId.startsWith("tab:");
    const isMoreTab = ["tab:notes_vault", "tab:outcomes", "tab:behavior", "tab:blogs", "tab:assistant", "tab:setup"].includes(viewId);

    if (!isHome && window.LJVoice && window.LJVoice.activeOwner === "master") {
      try { window.LJVoice.stopAllMics(); } catch (_) {}
    }

    document.body.classList.toggle("lj-subview-active", !isHome);
    document.body.classList.toggle("lj-company-focus", isCo);

    const ttlEl = document.getElementById("ljSubCurrentTitle");
    if (ttlEl) ttlEl.textContent = VIEW_TITLES[viewId] || viewId.replace(/^(co|tab):/, "").toUpperCase();

    if (document.activeElement && document.activeElement.classList && document.activeElement.classList.contains("lj-wtab") && document.activeElement.dataset.vid !== viewId) {
      try { document.activeElement.blur(); } catch (_) {}
    }
    document.querySelectorAll("#ljWorkspaceTabs .lj-wtab").forEach((b) => {
      if (b.id === "ljMoreMenuBtn") {
        b.classList.toggle("active", isMoreTab);
      } else {
        b.classList.toggle("active", b.dataset.vid === viewId);
      }
    });

    if (isHome) {
      window.cur = "all";
      if (typeof window.setCurCompany === "function") try { window.setCurCompany("all"); } catch (_) {}
      if (typeof window._origSwitchTab === "function") window._origSwitchTab("overview");
      if (typeof window.selectCompany === "function") try { window.selectCompany("all"); } catch (_) {}
      document.body.classList.remove("lj-subview-active", "lj-company-focus");
      renderHomeExtremities();
    } else if (isCo) {
      const co = viewId.slice(3);
      window.cur = co;
      if (typeof window._origSwitchTab === "function") window._origSwitchTab("overview");
      if (typeof window.selectCompany === "function") try { window.selectCompany(co); } catch (_) {}
      document.body.classList.add("lj-subview-active", "lj-company-focus");
      renderCompanyFocusPane(co);
    } else if (isTab) {
      const tab = viewId.slice(4);
      window.cur = "all";
      if (typeof window.setCurCompany === "function") try { window.setCurCompany("all"); } catch (_) {}
      if (typeof window._origSwitchTab === "function") window._origSwitchTab(tab);
      document.body.classList.add("lj-subview-active");
      document.body.classList.remove("lj-company-focus");
      if (tab === "comms") renderCleanEmailHub();
      if (tab === "texts") renderCleanTextsHub();
      if (tab === "calls") {
        const dr = document.getElementById("liveVideoCallSetupDrawer");
        if (dr) dr.removeAttribute("open");
        if (typeof window._origSwitchTab !== "function" && typeof window.loadVoiceCallsHub === "function") {
          window.loadVoiceCallsHub(false);
        }
      }
      if (tab === "tasks_cal") renderCleanPlannerHub();
    }
    try { window.scrollTo({ top: 0, behavior: "smooth" }); } catch (_) {}
  }

  function refreshLivePaneBadges() {
    if (UI_STATE._badgePollInFlight) return;
    UI_STATE._badgePollInFlight = true;
    Promise.all([
      fetch("/api/assistant/queue").then((r) => r.json()).catch(() => ({})),
      fetch("/api/emails").then((r) => r.json()).catch(() => ({ emails: [] })),
      fetch("/api/texts/inbox?company=all").then((r) => r.json()).catch(() => ({ messages: [] })),
      fetch("/api/whatsapp/bridge_status").then((r) => r.json()).catch(() => ({})),
      fetch("/api/calls/list?company=all").then((r) => r.json()).catch(() => ({})),
      fetch("/api/cameras/status").then((r) => r.json()).catch(() => ({})),
      fetch("/api/ceo/csuite_intelligence?ai=0").then((r) => r.json()).catch(() => ({})),
      fetch("/api/os/space?space=all").then((r) => r.json()).catch(() => ({})),
      fetch("/api/connections/pending").then((r) => r.json()).catch(() => ({})),
      fetch("/api/audit/ledger?limit=5").then((r) => r.json()).catch(() => ({})),
      fetch("/api/computer/overview?screenshots=0").then((r) => r.json()).catch(() => ({})),
    ]).then(([q, em, tx, wa, cl, cam, intel, osSp, connPend, audLeg, pcOv]) => {
      if (intel && intel.ok) UI_STATE.intelCache = intel;
      if (cam && cam.ok) UI_STATE.camerasCache = cam;
      if (osSp && osSp.ok) UI_STATE.osSpaceCache = osSp;

      const L = (intel && intel.lenses) || {};
      const cfo = L.cfo || {}, crm = L.crm || {}, cmo = L.cmo || {};
      const ba = cfo.buildingapp || {}, uf = cmo.unitec_funnel || {};
      const hcSum = (cam && cam.hikconnect && cam.hikconnect.summary) || {};
      const camDevs = (cam && cam.hikconnect && Array.isArray(cam.hikconnect.devices)) ? cam.hikconnect.devices : null;

      const setB = (id, val) => {
        const el = document.getElementById(id);
        if (el) el.textContent = val == null ? "" : String(val);
      };

      const pCounts = (osSp && osSp.personal && osSp.personal.counts) || {};
      const memCount = ((osSp && osSp.memories) || []).length;
      const brwCount = ((osSp && osSp.browser_tasks && osSp.browser_tasks.items) || []).filter((b) => b.status === "pending_approval").length;
      setB("wtBadgePersonal", (pCounts.pending_tasks || 0) + memCount + brwCount);

      // Real pending Email count (VIP Human emails prioritized)
      const allEmails = em.emails || [];
      const vipCount = allEmails.filter((x) => (x.triage || "vip_human") === "vip_human").length;
      setB("wtBadgeEmail", vipCount ? `${vipCount} VIP` : allEmails.length);

      // Real unread / pending Text count (Telegram/SMS drafts + active WA watchlist)
      const msgs = tx.messages || [];
      const pendingMsgs = msgs.filter((m) => m.status !== "sent" && m.status !== "replied").length;
      const waListCount = ((wa && wa.watchlist) || []).filter((w) => w.enabled !== 0).length;
      setB("wtBadgeText", pendingMsgs + waListCount);

      // Real pending Calls decisions
      const calCount = cl.pending_decisions != null ? cl.pending_decisions : (cl.count || (cl.calls || []).length || 0);
      setB("wtBadgeCalls", calCount);

      // Real Tasks + Due Reminders + Calendar
      const qc = (q && q.counts) || {};
      setB("wtBadgePlan", (qc.tasks || 0) + (qc.calendar || 0) + (qc.reminders || 0));

      // Real Company / Extremity live badges (no stale hardcoded fallbacks)
      setB("wtBadgeUnitec", uf.contacts_phone_all_time != null ? `${uf.contacts_phone_all_time} Tel` : "—");
      setB("wtBadgeBuilding", `${ba.generations_total ?? 0} IA`);
      const epCams = camDevs ? camDevs.filter((d) => ["AF5246237", "L12154607"].includes(d.serial)).reduce((s, d) => s + Number(d.active_channels_count ?? 0), 0) : null;
      setB("wtBadgeEspacios", epCams != null ? `${epCams} Cám` : "—");
      setB("wtBadgeNexus", `${crm.leads_activos ?? 0} Leads`);
      setB("wtBadgeCameras", hcSum.total_channels != null ? `${hcSum.live_signal_channels ?? 0}/${hcSum.total_channels}` : "—");
      const pendConn = (connPend && connPend.counts && connPend.counts.pending_total != null) ? connPend.counts.pending_total : null;
      setB("wtBadgeConn", pendConn != null ? (pendConn > 0 ? `${pendConn} Pend` : "OK") : "—");
      const audTot = (audLeg && audLeg.counts && audLeg.counts.total != null) ? audLeg.counts.total : null;
      setB("wtBadgeAudit", audTot != null ? String(audTot) : "—");
      const pcCnt = (pcOv && pcOv.counts) || {};
      if (pcCnt.machines_total != null) {
        setB("wtBadgeComputer", `${pcCnt.machines_online || 0}/${pcCnt.machines_total}`);
      }

      if (UI_STATE.activeView === "home") {
        renderHomeExtremities(q, em, tx, wa, cl, cam, intel);
      } else if (UI_STATE.activeView === "tab:comms") {
        const ae = document.activeElement;
        const paneEl = document.getElementById("pane-comms");
        const isTyping = ae && paneEl && paneEl.contains(ae) && /^(INPUT|TEXTAREA|SELECT)$/.test(ae.tagName);
        if (!isTyping && em && Array.isArray(em.emails)) {
          const prevHead = (UI_STATE.emailsCache[0] && UI_STATE.emailsCache[0].id) || "";
          const nextHead = (em.emails[0] && em.emails[0].id) || "";
          if (em.emails.length !== UI_STATE.emailsCache.length || prevHead !== nextHead) {
            renderCleanEmailHub(false);
          }
        }
      }
    }).catch(() => {}).finally(() => {
      UI_STATE._badgePollInFlight = false;
    });
  }

  // ───────────────────────────────────────────────────────────────────────────
  // 3. Per-Company ("Extremities") & Per-Task Results Summary on Home
  // ───────────────────────────────────────────────────────────────────────────
  function renderHomeExtremities(qIn, emIn, txIn, waIn, clIn, camIn, intelIn) {
    const anchor = document.getElementById("ceoDailyResultsSection");
    if (!anchor) return;

    let wrap = document.getElementById("ljExtremitiesResultsGrid");
    if (!wrap) {
      wrap = document.createElement("div");
      wrap.id = "ljExtremitiesResultsGrid";
      anchor.appendChild(wrap);
    }

    const needFetch = !intelIn;
    if (needFetch) {
      Promise.all([
        fetch("/api/assistant/queue").then((r) => r.json()).catch(() => ({})),
        fetch("/api/emails").then((r) => r.json()).catch(() => ({ emails: [] })),
        fetch("/api/texts/inbox?company=all").then((r) => r.json()).catch(() => ({ messages: [] })),
        fetch("/api/whatsapp/bridge_status").then((r) => r.json()).catch(() => ({})),
        fetch("/api/calls/list?company=all").then((r) => r.json()).catch(() => ({})),
        fetch("/api/cameras/status").then((r) => r.json()).catch(() => ({})),
        fetch("/api/ceo/csuite_intelligence?ai=0").then((r) => r.json()).catch(() => ({})),
        fetch("/api/google/status").then((r) => r.json()).catch(() => ({})),
        fetch("/api/alerts/pause").then((r) => r.json()).catch(() => ({})),
      ]).then(([q, em, tx, wa, cl, cam, intel, gSt, pSt]) => {
        drawExtremities(wrap, q, em, tx, wa, cl, cam, intel, gSt, pSt);
      });
    } else {
      Promise.all([
        fetch("/api/google/status").then((r) => r.json()).catch(() => ({})),
        fetch("/api/alerts/pause").then((r) => r.json()).catch(() => ({})),
      ]).then(([gSt, pSt]) => {
        drawExtremities(wrap, qIn, emIn, txIn, waIn, clIn, camIn, intelIn, gSt, pSt);
      });
    }
  }

  function drawExtremities(wrap, q, em, tx, wa, cl, cam, intel, gSt, pSt) {
    const L = (intel && intel.lenses) || {};
    const cfo = L.cfo || {}, crm = L.crm || {}, cmo = L.cmo || {}, cto = L.cto || {};
    const ba = cfo.buildingapp || {}, uf = cmo.unitec_funnel || {}, br = cto.breaks || {};
    const hcSum = (cam && cam.hikconnect && cam.hikconnect.summary) || {};
    const camDevs = (cam && cam.hikconnect && Array.isArray(cam.hikconnect.devices)) ? cam.hikconnect.devices : [];
    const espDev = camDevs.find((d) => d.serial === "L12154607");
    const pickDev = camDevs.find((d) => d.serial === "AF5246237");
    const espLive = espDev ? (espDev.online ? (espDev.channels || []).filter((c) => c.signal_status === "OK").length : 0) : null;
    const espTot = espDev ? (espDev.active_channels_count ?? (espDev.channels || []).length) : null;
    const pickLive = pickDev ? (pickDev.online ? (pickDev.channels || []).filter((c) => c.signal_status === "OK").length : 0) : null;
    const pickTot = pickDev ? (pickDev.active_channels_count ?? (pickDev.channels || []).length) : null;
    const epLiveSum = (espLive != null && pickLive != null) ? (espLive + pickLive) : null;
    const epTotSum = (espTot != null && pickTot != null) ? (espTot + pickTot) : null;

    const qc = (q && q.counts) || {};
    const msgs = (tx && tx.messages) || [];
    const pendingTx = msgs.filter((m) => m.status !== "sent" && m.status !== "replied").length + (((wa && wa.watchlist) || []).filter((w) => w.enabled !== 0).length);

    const portfolioSites = (cto.portfolio_sites && Array.isArray(cto.portfolio_sites)) ? cto.portfolio_sites : [];
    const companies = portfolioSites.length ? portfolioSites.slice(0, 5).map((ps) => {
      const okUp = ps.reachable !== false && (ps.status_code || 200) < 400;
      const coSlug = ps.company_id || ps.slug || (String(ps.name || "").toLowerCase().includes("unitec") ? "unitec" : (String(ps.name || "").toLowerCase().includes("build") ? "building" : "saleinn"));
      return {
        title: `🌐 ${ps.name || ps.domain || "Empresa"}`,
        metric: okUp ? `Online (${ps.latency_ms ?? 0}ms)` : "Revisar",
        status: `${ps.domain || ps.role || "Portafolio Activo"} · EV ${fmtMoney(cfo.nexus_weighted_ev_usd ?? 0)} · ${crm.leads_activos ?? 0} leads`,
        cls: okUp ? "ok" : "warn",
        badge: okUp ? "ONLINE" : "REVISAR",
        view: `co:${coSlug}`,
        cmd: `Revisa los resultados diarios de ${ps.name || ps.domain || "este proyecto"}`,
      };
    }) : [
      {
        title: "🏛️ UNITEC USA",
        metric: `${uf.contacts_phone_all_time ?? 0} Teléfonos`,
        status: `${uf.real_interactions ?? 0} chats · ${uf.abandon_rate_pct ?? 0}% abandono`,
        cls: "warn",
        badge: `${uf.contacts_phone_today ?? 0} hoy`,
        view: "co:unitec",
        cmd: "Dame el resumen de leads pendientes en UNITEC USA",
      },
      {
        title: "🏗️ BuildingApp AI",
        metric: `${ba.generations_total ?? 0} Renders IA`,
        status: `${ba.success_rate_pct ?? 100}% éxito · ${ba.members_total ?? 0} miembros · $${Number(ba.cost_total_usd ?? 0).toFixed(2)}`,
        cls: "ok",
        badge: "ONLINE",
        view: "co:building",
        cmd: "Revisa el rendimiento y usuarios activos de BuildingApp",
      },
      {
        title: "🏭 Espacios & Pick-In",
        metric: epTotSum != null ? `${epLiveSum} / ${epTotSum} Cámaras` : "Sin dato cámaras",
        status: epTotSum != null
          ? `Medellín ${espLive}/${espTot} · Pick-In ${pickLive}/${pickTot} · ${br.all_break_minutes_total ?? 0}m pausas hoy`
          : `Sin telemetría NVR · ${br.all_break_minutes_total ?? 0}m pausas hoy`,
        cls: (epTotSum == null || epLiveSum === epTotSum) ? "ok" : "warn",
        badge: epTotSum != null ? (epLiveSum === epTotSum ? "ONLINE" : "ATENCIÓN") : "PENDIENTE",
        view: "co:espacios",
        cmd: "Dile a Espacios Importados que confirmen despachos de hoy",
      },
      {
        title: "💼 Nexus CRM (Nuevo En Vivo)",
        metric: `${Number(crm.leads_activos ?? 0).toLocaleString("en-US")} Cuentas`,
        status: Number(crm.ventas_90d_cop || 0) > 0
          ? `$${Math.round(Number(crm.ventas_90d_cop || 0) / 1e6).toLocaleString("en-US")}M COP 90d · $${Math.round(Number(crm.cartera_vencida_cop || 0) / 1e6).toLocaleString("en-US")}M vencida · ${crm.tareas_abiertas_nexus ?? 0} tareas`
          : `${crm.clientes_activos_comprando ?? 0} activas · ${crm.cotizacion_count ?? 0} cotiz. · ${crm.asesores_registrados ?? 0} asesores`,
        cls: "ok",
        badge: "FIRESTORE LIVE",
        view: "co:saleinn",
        cmd: "Dame el resumen real del nuevo Nexus CRM, cartera vencida y tareas abiertas",
      },
      {
        title: "📹 Red 55 Cámaras",
        metric: hcSum.total_channels != null ? `${hcSum.live_signal_channels ?? 0} / ${hcSum.total_channels}` : "Sin dato",
        status: `${hcSum.offline_devices ?? 0} nodos offline · ${sumStorageTb(camDevs)} NVR`,
        cls: (hcSum.offline_devices ?? 0) > 0 ? "crit" : "ok",
        badge: hcSum.offline_channels != null ? `${hcSum.offline_channels} OFFLINE` : "NVR",
        view: "co:cameras",
        cmd: "Recuérdame en 1 hora verificar las cámaras offline",
      },
    ];

    const tasksExt = [
      {
        title: "✉️ Correos (Gmail/Hotmail/Hostinger)",
        metric: `${(em && em.emails || []).length} Correos`,
        status: gSt && gSt.gmail_connected ? `Gmail en vivo · Sync: ${esc(fmtDateTs(gSt.last_sync_ts) || gSt.last_sync_human || gSt.last_sync_status || "ok")}` : "Gmail pendiente de conexión",
        cls: gSt && gSt.gmail_connected ? "ok" : "warn",
        badge: gSt && gSt.gmail_connected ? "SYNC REAL" : "PENDIENTE",
        view: "tab:comms",
        cmd: "¿Qué correos tengo pendientes?",
      },
      {
        title: "💬 Textos (WhatsApp · TG · SMS)",
        metric: `${pendingTx} Pendientes`,
        status: `${msgs.length} hilos Telegram/SMS + ${(wa && wa.monitored_total) ?? 0} grupos/chats WhatsApp`,
        cls: pendingTx > 0 ? "warn" : "ok",
        badge: "ANTI-BAN",
        view: "tab:texts",
        cmd: "¿Qué tengo pendiente hoy?",
      },
      {
        title: "📞 Llamadas IA (Telnyx)",
        metric: `${(cl && (cl.pending_decisions != null ? cl.pending_decisions : cl.count)) ?? 0} Llamadas`,
        status: `Grabación MP3 local + transcripción · Línea ${(cl && cl.telephony_status && cl.telephony_status.from_number) || "+14752198133"}`,
        cls: "ok",
        badge: "TELNYX VIVO",
        view: "tab:calls",
        cmd: "Llama a Juan y dile que revise los pendientes del día",
      },
      {
        title: "📅 Tareas, Agenda & Calendario",
        metric: `${qc.tasks ?? 0} Tareas · ${qc.calendar ?? 0} Citas`,
        status: gSt && gSt.calendar_connected ? `Google Calendar conectado · ${qc.due_reminders ?? 0} recordatorios vencidos` : `Calendar Google: Pendiente iCal · ${qc.reminders ?? 0} recordatorios en mc.db`,
        cls: gSt && gSt.calendar_connected ? "ok" : "warn",
        badge: gSt && gSt.calendar_connected ? "GCAL OK" : "FALTA iCal",
        view: "tab:tasks_cal",
        cmd: "Llena mi calendario con los pendientes",
      },
    ];

    const camUptimePct = (hcSum.total_channels > 0 && hcSum.live_signal_channels != null)
      ? Math.round((Number(hcSum.live_signal_channels) / Number(hcSum.total_channels)) * 1000) / 10
      : null;
    const camIsCache = !!(cam && (cam.cached_fallback || (cam.hikconnect && cam.hikconnect.cached_fallback)));
    const pendingMailCnt = (em && em.emails || []).filter((e) => e.status !== "sent").length;
    const totalAlertsCnt = (hcSum.offline_devices ?? 0) + (qc.due_reminders ?? 0);

    const cardHtml = (it) => `
      <div class="lj-ext-card">
        <div>
          <div class="lj-ext-top">
            <span class="lj-ext-title">${esc(it.title)}</span>
            <span class="lj-sem ${it.cls}" style="font-size:9.5px">${esc(it.badge)}</span>
          </div>
          <div class="lj-ext-metric" style="margin-top:6px">${esc(it.metric)}</div>
          <div class="lj-ext-sub" style="margin-top:4px">${esc(it.status)}</div>
        </div>
        <div class="lj-ext-btns">
          <button type="button" class="lj-mini-btn pri" onclick="ljSetWorkspaceView('${esc(it.view)}')">Abrir →</button>
          <button type="button" class="lj-mini-btn" onclick="ljDelegateToCopilot('${esc(it.cmd)}')">✨ Copilot</button>
        </div>
      </div>`;

    const pauseBannerHtml = (pSt && pSt.email_alerts_paused) ? `
      <div id="ljAlertsPauseBanner" style="margin-bottom:10px;padding:9px 13px;border-radius:11px;background:rgba(245,158,11,.14);border:1px solid rgba(245,158,11,.45);display:flex;justify-content:space-between;align-items:center;gap:10px;flex-wrap:wrap;font-size:12px;color:var(--txt)">
        <span><strong>⏸️ RECORDATORIO (${esc(pSt.paused_at || "2026-12-11")}):</strong> Alertas por correo y envíos automáticos a Juan están <strong>PAUSADOS</strong> por Jasmel mientras alineamos web, videos, manual, leyenda, voz y reportes.</span>
      </div>` : "";

    const homeMinimalPulseHtml = `
      <div style="margin-bottom:6px">
        ${pauseBannerHtml}
        <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;margin-bottom:8px">
          <div class="lj-ext-sec-lbl" style="margin:0">✨ Pulso Ejecutivo Minimalista (KPIs Clave)</div>
          <button type="button" class="lj-mini-btn" style="background:#fef08a;color:#422006;border-color:#ca8a04;font-weight:800" onclick="window.LJYellowNote && window.LJYellowNote.openForTask()">📒 Abrir Nota Amarilla</button>
        </div>
        <div class="lj-mkpi-grid">
          <div class="lj-mkpi-card" style="cursor:pointer" onclick="ljSetWorkspaceView('co:saleinn')">
            <div class="lj-mkpi-top"><span>💼 Nexus CRM (En Vivo)</span><span class="lj-sem ok">${Number(crm.leads_activos ?? 0).toLocaleString("en-US")} cuentas</span></div>
            <div class="lj-mkpi-val">${Number(crm.ventas_90d_cop || 0) > 0 ? "$" + Math.round(Number(crm.ventas_90d_cop || 0) / 1e6).toLocaleString("en-US") + "M COP" : fmtMoney(cfo.nexus_weighted_ev_usd ?? 0)}</div>
            <div class="lj-mkpi-sub">Ventas 90d (~${fmtMoney(crm.ventas_90d_usd_eq ?? 0)}) · Vencida $${Math.round(Number(crm.cartera_vencida_cop || 0) / 1e6).toLocaleString("en-US")}M COP · ${crm.clientes_activos_comprando ?? 0} activos</div>
          </div>
          <div class="lj-mkpi-card" style="cursor:pointer" onclick="ljSetWorkspaceView('co:building')">
            <div class="lj-mkpi-top"><span>🤖 BuildingApp IA</span><span class="lj-sem ok">${ba.success_rate_pct ?? 100}% éxito</span></div>
            <div class="lj-mkpi-val">${ba.generations_total ?? 0} Renders</div>
            <div class="lj-mkpi-sub">${ba.members_total ?? 0} miembros · Costo API $${Number(ba.cost_total_usd ?? 0).toFixed(2)}</div>
          </div>
          <div class="lj-mkpi-card" style="cursor:pointer" onclick="ljSetWorkspaceView('co:cameras')">
            <div class="lj-mkpi-top"><span>📹 Uptime Cámaras</span><span class="lj-sem ${(hcSum.offline_devices ?? 0) > 0 ? "crit" : "ok"}">${camIsCache ? "CACHÉ" : "HIK-CONNECT"}</span></div>
            <div class="lj-mkpi-val">${camUptimePct != null ? camUptimePct + "%" : "—"}</div>
            <div class="lj-mkpi-sub">${hcSum.live_signal_channels ?? 0}/${hcSum.total_channels ?? 0} canales · ${hcSum.offline_devices ?? 0} nodos offline · ${sumStorageTb(camDevs)}</div>
            ${camUptimePct != null ? `<div class="lj-mkpi-bar"><span style="width:${camUptimePct}%;background:${camUptimePct >= 95 ? "#15803d" : "#b45309"}"></span></div>` : ""}
          </div>
          <div class="lj-mkpi-card" style="cursor:pointer" onclick="ljSetWorkspaceView('tab:tasks_cal')">
            <div class="lj-mkpi-top"><span>⚡ Atención CEO Hoy</span><span class="lj-sem ${totalAlertsCnt > 0 ? "warn" : "ok"}">${totalAlertsCnt > 0 ? totalAlertsCnt + " alertas" : "Al día"}</span></div>
            <div class="lj-mkpi-val">${(qc.tasks ?? 0) + pendingMailCnt + pendingTx} Pend.</div>
            <div class="lj-mkpi-sub">${qc.tasks ?? 0} tareas · ${pendingMailCnt} correos · ${pendingTx} textos · ${qc.calendar ?? 0} citas</div>
          </div>
        </div>
      </div>
    `;

    wrap.innerHTML = `
      ${homeMinimalPulseHtml}
      <div>
        <div class="lj-ext-sec-lbl">🏢 Empresas &amp; Sistemas (Acceso Directo)</div>
        <div class="lj-ext-grid">${companies.map(cardHtml).join("")}</div>
      </div>
      <div>
        <div class="lj-ext-sec-lbl">⚡ Canales &amp; Operación Diaria</div>
        <div class="lj-ext-grid">${tasksExt.map(cardHtml).join("")}</div>
      </div>
    `;
  }

  window.ljDelegateToCopilot = function (cmd) {
    if (window.LJCopilot) {
      window.LJCopilot.open();
      window.LJCopilot.sendLiveTurn(cmd, "chat");
    }
  };

  // ───────────────────────────────────────────────────────────────────────────
  // 4. Dedicated Single-Company Focus Panes (Full Camera Intelligence Included)
  // ───────────────────────────────────────────────────────────────────────────
  function fetchIntel(force = false) {
    if (!force && UI_STATE.intelCache) return Promise.resolve(UI_STATE.intelCache);
    if (!force && window._boardroomData && window._boardroomData.lenses) {
      UI_STATE.intelCache = window._boardroomData;
      return Promise.resolve(UI_STATE.intelCache);
    }
    return fetch("/api/ceo/csuite_intelligence?ai=0")
      .then((r) => r.json())
      .then((d) => {
        if (d && d.ok) UI_STATE.intelCache = d;
        return UI_STATE.intelCache || d || {};
      })
      .catch(() => UI_STATE.intelCache || {});
  }

  function provBadge(kind, labelOverride) {
    const labels = {
      live: "TELEMETRÍA NVR EN VIVO",
      cache: "CACHÉ HIK-CONNECT",
      sim: "SIMULACIÓN IA",
      sqlite: "SQLITE (mc.db)",
      target: "META / LÍMITE RECOMENDADO",
      crit: "ALERTA CRÍTICA",
    };
    return `<span class="lj-prov-badge ${esc(kind)}">${esc(labelOverride || labels[kind] || String(kind).toUpperCase())}</span>`;
  }

  function normalizeCameraPayloads(st, vig, pb, sam3Raw, rep) {
    const hik = (st && st.hikconnect) || {};
    const hSum = hik.summary || {};
    const devices = Array.isArray(hik.devices) ? hik.devices : [];
    const acct = hik.account || {};
    const isCachedFallback = Boolean(
      hik.cached_fallback ||
      (st && (st.cached_fallback || (st.data_provenance && st.data_provenance.cached_fallback))) ||
      (vig && vig.cached_fallback) ||
      (rep && rep.cached_fallback)
    );
    const lastSyncErr =
      hik.last_sync_error ||
      (st && st.last_sync_error) ||
      (st && st.data_provenance && st.data_provenance.last_sync_error) ||
      "";
    const liveCh = hSum.live_signal_channels ?? null;
    const totCh = hSum.total_channels ?? null;
    const onDev = hSum.online_devices ?? null;
    const totDev = hSum.total_devices ?? null;
    const offlineDevs = devices.filter((d) => !d.online);
    const offDev = hSum.offline_devices ?? offlineDevs.length;
    const unencryptedDevs = devices.filter((d) => d.is_encrypted === false);
    const storageTb = sumStorageTb(devices);

    const ex = (rep && rep.example_report) || rep || {};
    const kpis = ex.kpis || {};
    const repLiveTotals = (rep && rep.totals) || {};
    const repLiveSources = (rep && rep.sources) || {};
    const docksSummary = Array.isArray(ex.docks_summary) ? ex.docks_summary : [];
    const siteSchedule = Array.isArray(ex.site_schedule) ? ex.site_schedule : [];
    const topCameras = Array.isArray(ex.top_cameras) ? ex.top_cameras : [];
    const afterHours = Array.isArray(ex.after_hours) ? ex.after_hours : [];
    const learnedPatterns = Array.isArray(ex.learned_patterns) ? ex.learned_patterns : [];
    const liveActivityCount = repLiveTotals.activity_events ?? 0;
    const hourlyCurve = (liveActivityCount > 0 && rep && rep.events_by_hour) ? rep.events_by_hour : (ex.events_by_hour || {});
    const hourlyIsLive = liveActivityCount > 0;

    const vigObj = (vig && vig.people_entries_exits ? vig : ex.vigilant_mode) || {};
    const vTot = vigObj.totals || {};
    const entriesExits = Array.isArray(vigObj.people_entries_exits) ? vigObj.people_entries_exits : [];
    const suspects = Array.isArray(vigObj.suspect_activities) ? vigObj.suspect_activities : [];
    const timeChecks = Array.isArray(vigObj.recommended_times_check) ? vigObj.recommended_times_check : [];
    const repostHistory = Array.isArray(vigObj.repost_history) ? vigObj.repost_history : [];
    const jevAi = vigObj.jev_ai || {};
    const jevSum = jevAi.summary || {};

    const sam3 = (sam3Raw && sam3Raw.traces ? sam3Raw : vigObj.sam3_tracker) || {};
    const sam3Meta = sam3.metadata || sam3.sam3_metadata || {};
    const sam3Sum = sam3.summary || sam3.kpis || {};
    const sam3Traces = Array.isArray(sam3.traces) ? sam3.traces : [];
    const sam3Audit = Array.isArray(sam3.audit_log) ? sam3.audit_log : [];

    const pbPrimaryLen = ((pb && (pb.roster || pb.people)) || []).length;
    const pbObj = (pb && pbPrimaryLen ? pb : (sam3.people_breaks || pb || {}));
    const pbRoster = Array.isArray(pbObj.roster) ? pbObj.roster : (Array.isArray(pbObj.people) ? pbObj.people : []);
    const pbRawTot = pbObj.totals || {};
    const pbSum = pbObj.summary || {};
    const bathMin = pbRawTot.bathroom_minutes_total ?? pbSum.total_bathroom_minutes ?? 0;
    const smokeMin = pbRawTot.smoke_minutes_total ?? pbSum.total_smoke_minutes ?? 0;
    const lunchMin = pbRawTot.lunch_minutes_total ?? pbSum.total_lunch_minutes ?? 0;
    const pbTot = {
      individuals_tracked: pbRawTot.individuals_tracked ?? pbSum.tracked_people_count ?? pbRoster.length,
      identified_count: pbRawTot.identified_count ?? pbSum.identified_people_count ?? 0,
      pending_id_count: pbRawTot.pending_id_count ?? pbSum.pending_id_people_count ?? 0,
      bathroom_trips_total: pbRawTot.bathroom_trips_total ?? pbSum.total_bathroom_trips ?? 0,
      bathroom_minutes_total: bathMin,
      smoke_trips_total: pbRawTot.smoke_trips_total ?? pbSum.total_smoke_trips ?? 0,
      smoke_minutes_total: smokeMin,
      lunch_trips_total: pbRawTot.lunch_trips_total ?? pbSum.total_lunch_trips ?? 0,
      lunch_minutes_total: lunchMin,
      all_break_minutes_total: pbRawTot.all_break_minutes_total ?? (bathMin + smokeMin + lunchMin),
    };
    const pbEvents = Array.isArray(pbObj.events) ? pbObj.events : (Array.isArray(pbObj.recent_events) ? pbObj.recent_events : []);
    const pbAvailable = pbRoster.length > 0 || pbTot.individuals_tracked > 0;

    return {
      hik, hSum, devices, acct, isCachedFallback, lastSyncErr, liveCh, totCh, onDev, totDev, offDev,
      offlineDevs, unencryptedDevs, storageTb,
      ex, kpis, repLiveTotals, repLiveSources, docksSummary, siteSchedule, topCameras,
      afterHours, learnedPatterns, hourlyCurve, hourlyIsLive,
      vigObj, vTot, entriesExits, suspects, timeChecks, repostHistory, jevAi, jevSum,
      sam3, sam3Meta, sam3Sum, sam3Traces, sam3Audit,
      pbObj, pbRoster, pbTot, pbEvents, pbAvailable,
    };
  }

  function renderCamerasFullPane(host) {
    const expectedView = "co:cameras";
    host.innerHTML = `<div class="lj-focus-shell"><div class="muted">Cargando tablero minimalista de cámaras, KPIs en vivo y Visión IA…</div></div>`;
    Promise.all([
      fetch("/api/cameras/status").then((r) => r.json()).catch(() => ({})),
      fetch("/api/cameras/vigilant").then((r) => r.json()).catch(() => ({})),
      fetch("/api/cameras/people_breaks").then((r) => r.json()).catch(() => ({})),
      fetch("/api/cameras/sam3").then((r) => r.json()).catch(() => ({})),
      fetch("/api/cameras/report").then((r) => r.json()).catch(() => ({})),
      fetch("/api/cameras/minimal_kpis").then((r) => r.json()).catch(() => ({})),
      fetch("/api/cameras/ceo_deep_report?site=all&lang=es").then((r) => r.json()).catch(() => ({})),
      fetch("/api/cameras/cv_latest_frame").then((r) => r.json()).catch(() => ({})),
    ]).then(([st, vig, pb, sam3Raw, rep, minKpi, cvDeep, cvLatest]) => {
      UI_STATE.camerasCache = st;
      UI_STATE.camMinKpiCache = minKpi;
      UI_STATE.camDeepCvCache = cvDeep;
      UI_STATE.camLatestFrameCache = cvLatest;
      if (UI_STATE.activeView !== expectedView) return;
      const n = normalizeCameraPayloads(st, vig, pb, sam3Raw, rep);
      const liveProv = n.isCachedFallback ? "cache" : (n.devices.length ? "live" : "crit");
      const recentEvs = (st && st.eventos_recientes) || [];
      const digestTxt = (st && st.digest_ia) || n.hik.expert_diagnosis_es || "Sin diagnóstico IA disponible.";
      const offlineListTxt = n.offlineDevs.length
        ? n.offlineDevs.map((d) => `${d.name || d.serial} (${d.serial}${d.offline_time ? " · desde " + d.offline_time : ""})`).join(", ")
        : "Todos los equipos online";
      const unencListTxt = n.unencryptedDevs.length
        ? n.unencryptedDevs.map((d) => d.serial || d.name).join(", ")
        : "0";

      const fleetKpi = (minKpi && minKpi.fleet) || {};
      const secRisk = (minKpi && minKpi.security_risk) || {};
      const cvVis = (minKpi && minKpi.vision_cv) || {};
      const cvStack = (cvDeep && cvDeep.cv_stack) || cvVis.cv_stack || {};
      const cvPerf = (cvDeep && cvDeep.performance_kpis) || cvVis.performance_kpis || {};
      const cvCounts = (cvDeep && cvDeep.counts) || {};
      const cvByClass = (cvDeep && Array.isArray(cvDeep.by_class)) ? cvDeep.by_class : [];
      const cvByCamera = (cvDeep && Array.isArray(cvDeep.by_camera)) ? cvDeep.by_camera : [];
      const cvRepeats = [].concat((cvDeep && cvDeep.repeat_people) || [], (cvDeep && cvDeep.repeat_vehicles) || [], (cvDeep && cvDeep.repeat_objects) || []);
      const cvAlerts = (cvDeep && cvDeep.behavior_alerts) || [];
      const liveFrameObj = (UI_STATE.lastCvAnalyzeResult && UI_STATE.lastCvAnalyzeResult.annotated_image_b64)
        ? UI_STATE.lastCvAnalyzeResult
        : ((cvLatest && cvLatest.has_frame) ? cvLatest : null);
      const isYolo80Ready = Boolean(cvStack.yolo_80_classes_ready || cvPerf.yolo_80_classes_ready);
      const activeDetName = cvStack.active_detector || cvPerf.active_detector || "yolo11n";
      const siteCards = (minKpi && Array.isArray(minKpi.sites) && minKpi.sites.length) ? minKpi.sites : n.devices.map((d) => ({
        serial: d.serial,
        name: d.name,
        site: d.site || d.company_label || d.name,
        online: !!d.online,
        channels_online: d.online ? (d.channels || []).filter((c) => c.signal_status === "OK").length : 0,
        channels_total: d.active_channels_count ?? (d.channels || []).length,
        uptime_pct: d.online ? 100 : 0,
        storage: d.disks_summary || "—",
        encrypted: d.is_encrypted !== false,
        offline_time: d.offline_time || "",
      }));
      const priorities = (minKpi && Array.isArray(minKpi.priorities)) ? minKpi.priorities : [];

      const uptimePct = fleetKpi.channel_availability_pct != null
        ? fleetKpi.channel_availability_pct
        : (n.totCh ? Math.round((Number(n.liveCh || 0) / Number(n.totCh)) * 1000) / 10 : null);
      const dockAvgUtil = n.docksSummary.length
        ? Math.round(n.docksSummary.reduce((acc, x) => acc + Number(x.utilization_pct || 0), 0) / n.docksSummary.length)
        : 0;
      const slaOkCount = n.timeChecks.filter((t) => t.status_code === "ok").length;
      const riskLvl = secRisk.risk_level || (n.offlineDevs.length ? "CRITICAL" : (n.unencryptedDevs.length ? "MEDIUM" : "LOW"));
      const curTab = UI_STATE.cameraSubTab || "minimal";

      const devCardsHtml = n.devices.length ? n.devices.map((dv) => {
        const chs = dv.channels || [];
        const onCls = dv.online ? "ok" : "crit";
        const encBadge = dv.is_encrypted === false
          ? provBadge("crit", `⚠️ SIN CIFRAR (${dv.encryption_label && /Abierto/i.test(dv.encryption_label) ? "Abierto" : "isEncrypt=0"})`)
          : provBadge("live", "🔒 Cifrado ON");
        return `
          <div class="lj-cam-dev">
            <div style="display:flex;justify-content:space-between;align-items:flex-start;gap:8px;flex-wrap:wrap">
              <div>
                <div style="font-size:14px;font-weight:900;color:var(--txt)">${esc(dv.name)} · <span class="muted">${esc(dv.model)}</span></div>
                <div class="muted" style="font-size:11.5px">${esc(dv.site || dv.company_label || "")}</div>
              </div>
              <div style="display:flex;gap:5px;flex-wrap:wrap;align-items:center">
                ${encBadge}
                <span class="lj-sem ${onCls}">${esc(dv.status_label || (dv.online ? "ONLINE" : "OFFLINE"))}</span>
              </div>
            </div>
            <div style="display:flex;flex-wrap:wrap;gap:6px;font-size:11px;color:var(--txt2)">
              <span><b>Canales:</b> ${dv.active_channels_count ?? chs.length}/${dv.max_channels_capacity ?? chs.length}</span>
              <span>· <b>Disco:</b> ${esc(dv.disks_summary || "N/D")}</span>
              <span>· <b>Serial:</b> <span class="lj-cam-code">${esc(dv.serial)}</span></span>
            </div>
            <div style="font-size:11px;color:var(--dim)">
              LAN <span class="lj-cam-code">${esc(dv.lan_ip || "N/D")}</span> · WAN <span class="lj-cam-code">${esc(dv.wan_ip_masked || "N/D")}</span> · FW ${esc(dv.firmware || "N/D")}
              ${!dv.online && dv.offline_time ? `<div style="color:var(--crit);font-weight:700;margin-top:3px">⚠️ Offline desde: ${esc(dv.offline_time)}</div>` : ""}
            </div>
            <details class="lj-details-clean" style="margin-top:2px">
              <summary>Ver ${chs.length} canales individuales (${esc(dv.name)})</summary>
              <div class="lj-ch-grid">
                ${chs.map((c) => `
                  <div class="lj-ch-pill">
                    <span style="overflow:hidden;text-overflow:ellipsis;white-space:nowrap"><b>CH${String(c.channel_no).padStart(2, "0")}</b> ${esc(c.name)}</span>
                    <span class="lj-sem ${c.signal_status === "OK" && dv.online ? "ok" : "crit"}" style="font-size:9px;padding:1px 5px">${dv.online ? esc(c.signal_status) : "OFF"}</span>
                  </div>`).join("")}
              </div>
            </details>
          </div>`;
      }).join("") : `<div class="muted" style="font-size:12px">Sin dispositivos Hik-Connect reportados.</div>`;

      const entriesTableHtml = n.entriesExits.length ? `
        <div class="lj-table-wrap">
          <table class="lj-cam-table">
            <thead>
              <tr>
                <th>Sede / Cámara / Acceso</th>
                <th>Personas &amp; Rol</th>
                <th>Entradas / Salidas</th>
                <th>Permanencia vs Meta</th>
                <th>JEV AI (/v1/decide)</th>
                <th>Comportamiento &amp; Qué Hicieron</th>
              </tr>
            </thead>
            <tbody>
              ${n.entriesExits.map((ee) => {
                const jd = ee.jev_decision || {};
                const urg = jd.urgency_score ?? (ee.suspect ? 1 : 0);
                const urgCls = urg >= 2 ? "crit" : (urg === 1 ? "warn" : "live");
                const susPct = jd.suspect_noul != null ? Math.round(Number(jd.suspect_noul) * 100) + "%" : "—";
                const dwPct = jd.dwell_violation_noul != null ? Math.round(Number(jd.dwell_violation_noul) * 100) + "%" : "—";
                return `
                  <tr>
                    <td>
                      <div style="font-weight:800;color:var(--txt)">${esc(ee.site || "")}</div>
                      <div class="lj-cam-code" style="margin-top:2px;display:inline-block">${esc(ee.cam || "")}</div>
                      ${ee.access_point ? `<div class="muted" style="font-size:10.5px;margin-top:2px">${esc(ee.access_point)}</div>` : ""}
                    </td>
                    <td>
                      <div><b>${ee.people_count ?? 0}</b> pers.</div>
                      <div style="font-size:10.5px;color:var(--txt2)">${esc(ee.role_es || "")}</div>
                    </td>
                    <td>
                      <div><b>${ee.entries ?? 0}</b> ent / <b>${ee.exits ?? 0}</b> sal</div>
                      <div class="muted" style="font-size:10.5px">Dentro: <b>${ee.currently_inside ?? 0}</b></div>
                      <div class="muted" style="font-size:10px">${esc(ee.first_entry || "—")} → ${esc(ee.last_exit || "—")}</div>
                    </td>
                    <td>
                      <div><b>${ee.avg_dwell_min ?? 0}m</b> prom</div>
                      <div style="margin-top:2px">${provBadge("target", `Meta <=${ee.recommended_max_min ?? 0}m`)}</div>
                      <div style="font-size:10px;color:${ee.suspect ? "var(--crit)" : "var(--ok)"};font-weight:800;margin-top:2px">${esc(ee.dwell_status || (ee.suspect ? "ALERTA" : "OK"))}</div>
                    </td>
                    <td>
                      <span class="lj-prov-badge ${urgCls}">Score L${esc(urg)}</span>
                      <div style="font-size:10.5px;color:var(--txt2);margin-top:3px">Suspect Noul: <b>${esc(susPct)}</b></div>
                      <div style="font-size:10.5px;color:var(--txt2)">Dwell Noul: <b>${esc(dwPct)}</b></div>
                      ${jd.behavior_choice ? `<div class="muted" style="font-size:10px">${esc(jd.behavior_choice)}</div>` : ""}
                    </td>
                    <td>
                      <div style="font-weight:700;color:var(--txt)">${esc(ee.behavior_es || "")}</div>
                      <div style="color:var(--txt2);margin-top:2px;line-height:1.38">${esc(ee.what_they_did_es || "")}</div>
                    </td>
                  </tr>`;
              }).join("")}
            </tbody>
          </table>
        </div>` : `<div class="muted" style="font-size:12px">Sin registros de entradas/salidas por cámara.</div>`;

      const hourKeys = Array.from({ length: 24 }, (_, idx) => idx);
      const hourValues = hourKeys.map((h) => {
        const padded = String(h).padStart(2, "0");
        return Number((n.hourlyCurve && (n.hourlyCurve[padded] ?? n.hourlyCurve[h] ?? n.hourlyCurve[String(h)])) ?? 0);
      });
      const maxHourVal = Math.max(1, ...hourValues);
      const hourGridHtml = `
        <div class="lj-hour-grid">
          ${hourKeys.map((h, i) => {
            const val = hourValues[i];
            const pct = Math.max(6, Math.round((val / maxHourVal) * 100));
            return `
              <div class="lj-hour-cell">
                <div style="font-weight:800">${String(h).padStart(2, "0")}h</div>
                <div class="lj-hour-bar-wrap"><div class="lj-hour-bar" style="height:${pct}%"></div></div>
                <div style="font-weight:900;color:var(--txt)">${val}</div>
              </div>`;
          }).join("")}
        </div>`;

      const siteScheduleHtml = n.siteSchedule.length ? n.siteSchedule.map((ss) => {
        const isRealSite =
          ss.telemetry_source === "live_nvr_telemetry" ||
          ss.telemetry_source === "hik_cached_fallback" ||
          ss.status === "critical" ||
          /OFFLINE|Dato Real Medido/i.test(String(ss.status_label || ss.punctuality_es || ""));
        const rowProv = ss.telemetry_source === "hik_cached_fallback"
          ? "cache"
          : (ss.telemetry_source === "live_nvr_telemetry" ? "live" : liveProv);
        return `
          <div class="lj-task-row" style="justify-content:space-between;align-items:center;flex-wrap:wrap">
            <div>
              <b style="font-size:12.5px;color:var(--txt)">${esc(ss.site || ss.name || "")}</b>
              <div class="muted" style="font-size:11px">${esc(ss.first_motion_time || "—")} → ${esc(ss.last_motion_time || "—")} (${esc(ss.active_span || "—")})</div>
              <div style="font-size:11px;color:var(--txt2)">${esc(ss.punctuality_es || ss.note_es || "")}</div>
            </div>
            ${provBadge(isRealSite ? rowProv : "sim", isRealSite ? (rowProv === "cache" ? "CACHÉ HIK-CONNECT" : "TELEMETRÍA EN VIVO") : "SIMULACIÓN IA")}
          </div>`;
      }).join("") : `<div class="muted" style="font-size:12px">Sin programación de sedes reportada.</div>`;

      const topCamHtml = n.topCameras.length ? n.topCameras.slice(0, 8).map((tc) => `
        <div class="lj-ch-pill">
          <span style="overflow:hidden;text-overflow:ellipsis;white-space:nowrap"><b>${esc(tc.cam || tc.name || "")}</b> <span class="muted">${esc(tc.site || "")}</span></span>
          <span class="lj-time-chip" style="padding:2px 6px;font-size:10px">${esc(tc.events ?? tc.count ?? 0)}</span>
        </div>`).join("") : `<div class="muted" style="font-size:12px">Sin ranking de cámaras aún.</div>`;

      const rosterTableHtml = n.pbRoster.length ? `
        <div class="lj-table-wrap">
          <table class="lj-cam-table">
            <thead>
              <tr>
                <th>ID / Persona / Seña Visual</th>
                <th>Entradas / Salidas</th>
                <th>🚻 Baño (Meta &lt;=10m)</th>
                <th>🚬 Fumar (Meta &lt;=8m)</th>
                <th>🍽️ Almuerzo (Meta &lt;=60m)</th>
                <th>Cronología &amp; Registro Rápido</th>
              </tr>
            </thead>
            <tbody>
              ${n.pbRoster.map((p) => {
                const evs = Array.isArray(p.events) ? p.events : [];
                const evPills = evs.length ? evs.map((ev) => {
                  const kindLbl = ev.event_kind === "bathroom" ? "🚻 Baño" : (ev.event_kind === "smoke" ? "🚬 Fumar" : (ev.event_kind === "lunch" ? "🍽️ Almuerzo" : esc(ev.event_kind)));
                  return `<span class="lj-break-pill ${ev.exceeded_flag ? "exceeded" : ""}">${kindLbl} ${esc(ev.start_time || "")}–${esc(ev.end_time || "")} (${ev.duration_min ?? 0}m)</span>`;
                }).join("") : `<span class="muted" style="font-size:11px">Sin pausas detalladas</span>`;
                return `
                  <tr>
                    <td>
                      <div style="display:flex;align-items:center;gap:6px;flex-wrap:wrap">
                        <span class="lj-cam-code">${esc(p.person_code || "")}</span>
                        <b>${esc(p.full_name || p.person_code)}</b>
                        <span class="lj-sem ${p.status_badge === "IDENTIFIED" ? "ok" : "warn"}" style="font-size:9px">${esc(p.status_badge || "PENDIENTE")}</span>
                      </div>
                      <div style="font-size:11px;color:var(--txt2);margin-top:2px">${esc(p.role_title || "")} · ${esc(p.company_site || "")} (${esc(p.primary_zone || "")})</div>
                      ${p.visual_cue_es ? `<div class="muted" style="font-size:10.5px;margin-top:2px">👁️ ${esc(p.visual_cue_es)}</div>` : ""}
                    </td>
                    <td>
                      <div><b>${p.entry_count ?? 0}</b> ent / <b>${p.exit_count ?? 0}</b> sal</div>
                      <div class="muted" style="font-size:10.5px">Activo: <b>${p.active_work_minutes ?? 0}m</b></div>
                      <div class="muted" style="font-size:10px">${esc(p.first_seen_time || "—")} → ${esc(p.last_seen_time || "—")}</div>
                    </td>
                    <td><b>${p.bathroom_count ?? 0}</b> (${p.bathroom_minutes ?? 0}m)</td>
                    <td><b>${p.smoke_count ?? 0}</b> (${p.smoke_minutes ?? 0}m)</td>
                    <td><b>${p.lunch_count ?? 0}</b> (${p.lunch_minutes ?? 0}m)<div class="muted" style="font-size:10px">Total: <b>${p.total_break_minutes ?? 0}m</b></div></td>
                    <td>
                      <div style="margin-bottom:5px">${evPills}</div>
                      <div style="display:flex;gap:4px;flex-wrap:wrap">
                        <button type="button" class="lj-mini-btn" data-pb-log="bathroom" data-pb-code="${esc(p.person_code)}" data-pb-dur="5" data-pb-cam="${esc(p.primary_zone || "")}">+Baño</button>
                        <button type="button" class="lj-mini-btn" data-pb-log="smoke" data-pb-code="${esc(p.person_code)}" data-pb-dur="6" data-pb-cam="${esc(p.primary_zone || "")}">+Fumar</button>
                        <button type="button" class="lj-mini-btn" data-pb-log="lunch" data-pb-code="${esc(p.person_code)}" data-pb-dur="35" data-pb-cam="${esc(p.primary_zone || "")}">+Almuerzo</button>
                        <button type="button" class="lj-mini-btn pri" data-pb-focus="${esc(p.person_code)}">✏️ Asignar</button>
                      </div>
                    </td>
                  </tr>`;
              }).join("")}
            </tbody>
          </table>
        </div>` : `<div class="lj-msg-bubble" style="font-size:12px">${esc(n.pbObj.note_es || "Sin registros individuales de pausas en mc.db hoy.")}</div>`;

      const checksHtml = n.timeChecks.length ? n.timeChecks.map((t) => `
        <div class="lj-task-row" style="justify-content:space-between;align-items:center;flex-wrap:wrap">
          <div>
            <b style="font-size:12px;color:var(--txt)">${esc(t.window_name_es)}</b>
            <div style="font-size:11px;color:var(--txt2);margin-top:2px">
              ${provBadge("target", `Meta: ${t.recommended_time || "—"}`)}
              <span style="margin-left:6px">Medido: <b>${esc(t.measured_time || "—")}</b></span>
            </div>
            ${t.note_es ? `<div class="muted" style="font-size:10.5px;margin-top:2px">${esc(t.note_es)}</div>` : ""}
          </div>
          <span class="lj-sem ${t.status_code === "critical" ? "crit" : (t.status_code === "warn" ? "warn" : "ok")}" style="font-size:9.5px">${esc(t.status)}</span>
        </div>`).join("") : `<div class="muted" style="font-size:12px">Sin controles de horario registrados.</div>`;

      const docksTableHtml = n.docksSummary.length ? `
        <div class="lj-table-wrap">
          <table class="lj-cam-table">
            <thead>
              <tr>
                <th>Zona / Cámara</th>
                <th>Operaciones</th>
                <th>Vehículos / Camiones</th>
                <th>Tiempo Activo &amp; Pico</th>
                <th>Ocupación %</th>
                <th>Nota</th>
              </tr>
            </thead>
            <tbody>
              ${n.docksSummary.map((dk) => {
                const pct = Math.max(0, Math.min(100, Number(dk.utilization_pct ?? 0)));
                return `
                  <tr>
                    <td><b>${esc(dk.zone || dk.dock || "")}</b><div class="lj-cam-code" style="margin-top:2px;display:inline-block">${esc(dk.cam || "")}</div></td>
                    <td><b>${dk.ops ?? 0}</b></td>
                    <td><b>${dk.vehicles ?? 0}</b></td>
                    <td><div>${esc(dk.active_time || "—")}</div><div class="muted" style="font-size:10.5px">Pico: ${esc(dk.peak || "—")}</div></td>
                    <td style="min-width:110px">
                      <div style="font-weight:800">${pct}%</div>
                      <div style="height:6px;background:var(--inset);border-radius:999px;overflow:hidden;margin-top:3px">
                        <div style="width:${pct}%;height:100%;background:${pct >= 80 ? "var(--acc)" : "var(--ok)"}"></div>
                      </div>
                    </td>
                    <td style="color:var(--txt2)">${esc(dk.note_es || "")}</td>
                  </tr>`;
              }).join("")}
            </tbody>
          </table>
        </div>` : `<div class="muted" style="font-size:12px">Sin resumen de muelles disponible.</div>`;

      const sam3TracesHtml = n.sam3Traces.length ? `
        <div class="lj-table-wrap">
          <table class="lj-cam-table">
            <thead>
              <tr>
                <th>Traza</th>
                <th>Sede / Cámara</th>
                <th>Concepto (PCS) / Categoría</th>
                <th>Instancias · IoU · Confianza</th>
                <th>Trayectoria</th>
                <th>Permanencia &amp; Detalle</th>
              </tr>
            </thead>
            <tbody>
              ${n.sam3Traces.map((tr) => `
                <tr>
                  <td><span class="lj-cam-code">${esc(tr.trace_code || "")}</span><div class="muted" style="font-size:10px;margin-top:2px">${esc(tr.severity || "")}</div></td>
                  <td><b>${esc(tr.site || "")}</b><div class="lj-cam-code" style="margin-top:2px;display:inline-block">${esc(tr.camera_id || "")}</div></td>
                  <td><b>${esc(tr.concept_prompt || "")}</b><div class="muted" style="font-size:10.5px">${esc(tr.object_category || "")}</div></td>
                  <td>
                    <div><b>${tr.instances_tracked ?? 0}</b> inst.</div>
                    <div class="muted" style="font-size:10.5px">Pres: ${Math.round(Number(tr.presence_score ?? 0) * 100)}% · IoU: ${Math.round(Number(tr.mask_iou ?? 0) * 100)}%</div>
                  </td>
                  <td><span class="lj-cam-code">${esc(tr.trajectory_path || "—")}</span></td>
                  <td>
                    <div><b>${tr.dwell_minutes ?? 0}m</b> ${provBadge("target", `Meta <=${tr.recommended_max_min ?? 0}m`)}</div>
                    <div style="color:var(--txt2);margin-top:2px">${esc(tr.what_happened_es || "")}</div>
                  </td>
                </tr>`).join("")}
            </tbody>
          </table>
        </div>` : `<div class="muted" style="font-size:12px">Sin trazas SAM 3.1 registradas.</div>`;

      const sam3AuditHtml = n.sam3Audit.length ? `
        <div style="display:flex;flex-direction:column;gap:6px;max-height:180px;overflow-y:auto">
          ${n.sam3Audit.slice(0, 12).map((au) => `
            <div class="lj-task-row" style="justify-content:space-between;align-items:center;flex-wrap:wrap">
              <div>
                <span class="lj-cam-code">${esc(au.event_type || "AUDIT")}</span>
                <b style="margin-left:6px;font-size:11.5px">${esc(au.site || "")} · ${esc(au.camera_id || "")}</b>
                <div style="font-size:11px;color:var(--txt2);margin-top:2px">${esc(au.detail_es || au.concept_prompt || "")}</div>
              </div>
              <span class="muted" style="font-size:10.5px">${esc(au.timestamp_iso || fmtDateTs(au.ts) || "")}</span>
            </div>`).join("")}
        </div>` : `<div class="muted" style="font-size:12px">Sin entradas en el audit log de SAM 3.1.</div>`;

      const vigHtml = n.suspects.length ? n.suspects.map((s) => {
        const isReal = /REAL|MEDIDO|HIK-CONNECT/i.test(String(s.provenance || ""));
        return `
          <div class="lj-task-row" style="flex-direction:column;gap:4px;border-left:3px solid ${s.severity === "CRITICAL" ? "var(--crit)" : "var(--warn)"}">
            <div style="display:flex;justify-content:space-between;align-items:center;width:100%;gap:6px;flex-wrap:wrap">
              <b>${esc(s.site)} · ${esc(s.cam)}</b>
              <div style="display:flex;gap:5px;align-items:center;flex-wrap:wrap">
                ${provBadge(isReal ? liveProv : "sim", s.provenance || (isReal ? "TELEMETRÍA EN VIVO" : "SIMULACIÓN IA"))}
                <span class="lj-sem ${s.severity === "CRITICAL" ? "crit" : "warn"}" style="font-size:9px">${esc(s.severity)}</span>
              </div>
            </div>
            <div style="font-size:12px;color:var(--txt)">${esc(s.what_happened_es || "")}</div>
            <div class="muted" style="font-size:11px">Hora: ${esc(s.time)} · Regla: ${esc(s.dwell_vs_recommended)} · ${esc(s.action_taken_es || "")}</div>
          </div>`;
      }).join("") : `<div class="muted" style="font-size:12px">Sin alertas de vigilancia activas.</div>`;

      const afterHoursHtml = n.afterHours.length ? n.afterHours.map((ah) => `
        <div class="lj-task-row" style="justify-content:space-between;align-items:center;flex-wrap:wrap">
          <div>
            <b style="font-size:12px;color:var(--txt)">${esc(ah.site || ah.cam || "")} · ${esc(ah.time || "")}</b>
            <div style="font-size:11px;color:var(--txt2)">${esc(ah.detail_es || ah.what_happened_es || ah.event || "")}</div>
          </div>
          <span class="lj-sem ${(ah.threat_level ?? 0) >= 2 ? "crit" : "warn"}" style="font-size:9.5px">Nivel ${esc(ah.threat_level ?? 0)}</span>
        </div>`).join("") : `<div class="muted" style="font-size:12px">Sin intrusiones fuera de horario reportadas.</div>`;

      const repostHtml = n.repostHistory.length ? n.repostHistory.slice(0, 6).map((rp) => `
        <div class="lj-task-row" style="flex-direction:column;gap:3px">
          <div style="display:flex;justify-content:space-between;width:100%;gap:6px">
            <b style="font-size:12px">${esc(rp.title_es || rp.trigger_type || "Repost")}</b>
            <span class="muted" style="font-size:10.5px">${esc(rp.time || rp.day || "")}</span>
          </div>
          <div style="font-size:11px;color:var(--txt2)">${esc(rp.summary_es || "")}</div>
        </div>`).join("") : `<div class="muted" style="font-size:12px">Sin reposts registrados todavía hoy.</div>`;

      const learnedHtml = n.learnedPatterns.length ? n.learnedPatterns.map((lp) => `
        <div class="lj-task-row" style="flex-direction:column;gap:2px">
          <b style="font-size:12px;color:var(--txt)">${esc(lp.title_es || lp.pattern || lp)}</b>
          ${lp.detail_es ? `<div style="font-size:11px;color:var(--txt2)">${esc(lp.detail_es)}</div>` : ""}
        </div>`).join("") : `<div class="muted" style="font-size:12px">Sin patrones aprendidos reportados.</div>`;

      const occStaff = (minKpi && minKpi.occupancy_and_staff) || {};
      const isLiveCounting = Boolean(occStaff.is_live_counting);
      const entriesTotal = Number(occStaff.total_entries ?? 0);
      const exitsTotal = Number(occStaff.total_exits ?? 0);
      const presentNow = Number(occStaff.currently_present ?? 0);
      const occBySite = Array.isArray(occStaff.by_site) ? occStaff.by_site : [];
      const staffWorkingList = Array.isArray(occStaff.staff_working) ? occStaff.staff_working : [];
      const workingNowCount = Number(occStaff.working_now_count ?? 0);
      const onBreakCount = Number(occStaff.on_break_count ?? 0);
      const refreshedAt = occStaff.refreshed_at || new Date().toLocaleTimeString();
      const workingNamesPreview = staffWorkingList.length
        ? (staffWorkingList.filter((w) => w.work_status_code === "working").slice(0, 3).map((w) => w.full_name).join(", ") || "Ver lista abajo")
        : "Sin personal real registrado hoy (0 ficticios)";

      const minimalTabHtml = `
        <div class="lj-subcard" style="border-left:4px solid ${isLiveCounting ? "var(--ok)" : "var(--warn)"}">
          <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;margin-bottom:8px">
            <div>
              <h4 style="margin:0">👥 Entradas, Salidas, Presentes Ahora &amp; Quién Está Trabajando (100% Real)</h4>
              <div class="muted" style="font-size:11px;margin-top:2px">Actualizado: <b>${esc(refreshedAt)}</b> · Cero nombres de ejemplo ni números simulados</div>
            </div>
            <div style="display:flex;gap:6px;align-items:center;flex-wrap:wrap">
              ${provBadge(isLiveCounting ? "live" : "warn", isLiveCounting ? "CONTEO REAL EN VIVO" : "ESPERANDO AGENTE ISAPI / CV")}
              <button type="button" class="lj-mini-btn pri" id="ljCamRefreshLiveOccBtn">🔄 Refrescar Conteo en Vivo</button>
              <button type="button" class="lj-mini-btn" data-camtab="ops">👷 Personal &amp; Pausas →</button>
            </div>
          </div>
          ${!isLiveCounting ? `
            <div style="padding:8px 11px;border-radius:9px;background:#fff7ed;border:1px solid #f59e0b66;color:#78350f;font-size:11.5px;margin-bottom:9px;line-height:1.45">
              <b>⚠️ Estado Honesto del Conteo en Vivo:</b> ${esc(occStaff.live_status_es || "0 eventos reales de entrada/salida recibidos hoy. Las cámaras Hik-Connect reportan estado online (53/55), pero para contar personas/entradas/salidas en vivo se requiere el agente local ISAPI/RTSP en la red de los NVRs o subir una captura CV.")}
            </div>` : ""}
          <div class="lj-mkpi-grid">
            <div class="lj-mkpi-card">
              <div class="lj-mkpi-top"><span>⬇️ Entradas Hoy</span></div>
              <div class="lj-mkpi-val" style="color:${entriesTotal > 0 ? "#15803d" : "var(--txt)"}">${entriesTotal}</div>
              <div class="lj-mkpi-sub">${isLiveCounting ? `Conteo real en ${occBySite.length || 1} sede(s)` : "0 ingresos reales recibidos hoy"}</div>
            </div>
            <div class="lj-mkpi-card">
              <div class="lj-mkpi-top"><span>⬆️ Salidas Hoy</span></div>
              <div class="lj-mkpi-val" style="color:${exitsTotal > 0 ? "#b45309" : "var(--txt)"}">${exitsTotal}</div>
              <div class="lj-mkpi-sub">${isLiveCounting ? "Egresos reales registrados hoy" : "0 salidas reales recibidas hoy"}</div>
            </div>
            <div class="lj-mkpi-card">
              <div class="lj-mkpi-top"><span>🟢 Presentes Ahora</span><span class="lj-sem ${isLiveCounting ? "ok" : "warn"}" style="font-size:9px">${isLiveCounting ? "EN SITIO" : "SIN STREAM"}</span></div>
              <div class="lj-mkpi-val">${presentNow}</div>
              <div class="lj-mkpi-sub">Personas presentes calculadas en vivo</div>
            </div>
            <div class="lj-mkpi-card">
              <div class="lj-mkpi-top"><span>👷 Trabajando Ahora</span><span class="lj-sem ${workingNowCount > 0 ? "ok" : "warn"}" style="font-size:9px">${workingNowCount}/${staffWorkingList.length}</span></div>
              <div class="lj-mkpi-val">${workingNowCount}</div>
              <div class="lj-mkpi-sub">${esc(workingNamesPreview)}${onBreakCount ? ` · 🟡 ${onBreakCount} en pausa` : ""}</div>
            </div>
          </div>

          ${occBySite.length ? `
            <div style="display:flex;gap:7px;flex-wrap:wrap;margin-top:8px">
              ${occBySite.map((s) => `
                <div style="background:var(--inset);border:1px solid var(--hair);border-radius:9px;padding:6px 10px;font-size:11.5px">
                  <b>${esc(s.site)}</b>: <span style="color:#15803d;font-weight:800">↓${s.entries} ent</span> · <span style="color:#b45309;font-weight:800">↑${s.exits} sal</span> · <b>🟢 ${s.currently_inside} presentes</b>
                </div>
              `).join("")}
            </div>
          ` : ""}

          <div style="margin-top:10px">
            <div style="font-size:12px;font-weight:800;color:var(--txt);margin-bottom:6px">👷 Personal Real Identificado en Turno (${staffWorkingList.length})</div>
            ${staffWorkingList.length ? `
              <div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(260px,1fr));gap:8px">
                ${staffWorkingList.map((sw) => {
                  const badgeCls = sw.work_status_code === "working" ? "ok" : (sw.work_status_code === "break" ? "warn" : "crit");
                  const dot = sw.work_status_code === "working" ? "🟢" : (sw.work_status_code === "break" ? "🟡" : "⚪");
                  return `
                    <div style="background:var(--panel);border:1px solid var(--hair);border-left:3px solid ${sw.work_status_code === "working" ? "var(--ok)" : (sw.work_status_code === "break" ? "var(--warn)" : "var(--dim)")};border-radius:10px;padding:8px 10px">
                      <div style="display:flex;justify-content:space-between;align-items:center;gap:6px">
                        <div style="font-size:12.5px;font-weight:900;color:var(--txt)">${dot} ${esc(sw.full_name)} <span class="lj-cam-code" style="font-size:9.5px">${esc(sw.person_code)}</span></div>
                        <span class="lj-sem ${badgeCls}" style="font-size:9px">${esc(sw.work_status_label)}</span>
                      </div>
                      <div style="font-size:11px;color:var(--txt2);margin-top:3px">${esc(sw.role_title || "Operario")} · <b>${esc(sw.company_site || "")}</b> ${sw.primary_zone ? `(${esc(sw.primary_zone)})` : ""}</div>
                      <div class="muted" style="font-size:10.5px;margin-top:3px">↓${sw.entry_count} ent / ↑${sw.exit_count} sal · Activo: <b>${sw.active_work_minutes}m</b> · ${esc(sw.first_seen_time)} → ${esc(sw.last_seen_time)}</div>
                    </div>`;
                }).join("")}
              </div>
            ` : `<div class="muted" style="font-size:12px">Ningún empleado real detectado hoy todavía (se ocultaron nombres de demostración). Al conectar el agente ISAPI local o identificar personal real, aparecerán aquí automáticamente.</div>`}
          </div>
        </div>

        <div class="lj-mkpi-grid">
          <div class="lj-mkpi-card">
            <div class="lj-mkpi-top"><span>Disponibilidad Flota</span>${provBadge(liveProv, n.isCachedFallback ? "CACHÉ" : (n.devices.length ? "EN VIVO" : "SIN SYNC"))}</div>
            <div class="lj-mkpi-val">${uptimePct != null ? esc(uptimePct + "%") : "—"}</div>
            <div class="lj-mkpi-sub"><b>${n.liveCh ?? 0}/${n.totCh ?? 0}</b> canales activos · ${n.onDev ?? 0}/${n.totDev ?? 0} NVRs · ${esc(n.storageTb || "0 TB")} HDD</div>
            ${uptimePct != null ? `<div class="lj-mkpi-bar"><span style="width:${Math.min(100, Math.max(4, uptimePct))}%;background:${uptimePct >= 95 ? "#15803d" : "#b45309"}"></span></div>` : ""}
          </div>
          <div class="lj-mkpi-card">
            <div class="lj-mkpi-top"><span>Riesgo &amp; Puntos Ciegos</span><span class="lj-sem ${riskLvl === "CRITICAL" ? "crit" : (riskLvl === "MEDIUM" ? "warn" : "ok")}">${esc(riskLvl)}</span></div>
            <div class="lj-mkpi-val" style="color:${n.offlineDevs.length ? "var(--crit)" : "var(--txt)"}">${n.offDev ?? 0} Offline</div>
            <div class="lj-mkpi-sub">${esc(offlineListTxt)} · Sin cifrar: <b>${n.unencryptedDevs.length}</b></div>
          </div>
          <div class="lj-mkpi-card">
            <div class="lj-mkpi-top"><span>Visión IA YOLO11 (80 Clases)</span>${provBadge((cvCounts.frames_analyzed || 0) > 0 ? "live" : (isYolo80Ready ? "live" : "sqlite"), (cvCounts.frames_analyzed || 0) > 0 ? "YOLO11 MEDIDO" : (isYolo80Ready ? "YOLO11 ONNX ACTIVO" : "LISTO CV"))}</div>
            <div class="lj-mkpi-val">${cvCounts.frames_analyzed ?? 0} <span style="font-size:13px;font-weight:700;color:var(--txt2)">frames</span></div>
            <div class="lj-mkpi-sub">Únicas: <b>${cvCounts.unique_people ?? 0}</b> pers. (Rep. ${cvCounts.repeat_people_entities ?? 0}) · <b>${cvCounts.unique_vehicles ?? 0}</b> veh. · <b>${cvCounts.object_detections ?? 0}</b> obj.</div>
          </div>
          <div class="lj-mkpi-card">
            <div class="lj-mkpi-top"><span>🔒 Cifrado &amp; Discos HDD</span>${provBadge(n.unencryptedDevs.length ? "warn" : "live", n.unencryptedDevs.length ? "REVISAR CIFRADO" : "CIFRADO OK")}</div>
            <div class="lj-mkpi-val">${esc(n.storageTb || "0 TB")}</div>
            <div class="lj-mkpi-sub">Cifrados: <b>${Math.max(0, (n.totDev ?? n.devices.length) - n.unencryptedDevs.length)}/${n.totDev ?? n.devices.length}</b> · Sin cifrar: <b>${n.unencryptedDevs.length}</b> · Reglas SLA: <b>${slaOkCount}/${n.timeChecks.length}</b></div>
          </div>
        </div>

        <div class="lj-subcard">
          <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap">
            <h4>📍 Salud por Sede y NVR (${siteCards.length})</h4>
            ${provBadge(liveProv)}
          </div>
          ${siteCards.length ? `
            <div class="lj-site-row">
              ${siteCards.map((sc) => `
                <div class="lj-site-pill" style="border-left:3px solid ${sc.online ? "var(--ok)" : "var(--crit)"}">
                  <div style="display:flex;justify-content:space-between;align-items:center;gap:6px">
                    <b style="font-size:13px;color:var(--txt)">${esc(sc.name || sc.serial)}</b>
                    <span class="lj-sem ${sc.online ? "ok" : "crit"}" style="font-size:9px">${sc.online ? "ONLINE" : "OFFLINE"}</span>
                  </div>
                  <div style="font-size:20px;font-weight:900;color:var(--txt)">${sc.channels_online}/${sc.channels_total} <span style="font-size:11.5px;font-weight:700;color:var(--txt2)">(${sc.uptime_pct}%)</span></div>
                  <div class="muted" style="font-size:11px">${esc(sc.site)} · HDD ${esc(sc.storage)} · ${sc.encrypted ? "🔒 Cifrado" : "⚠️ Sin cifrar"}</div>
                  ${!sc.online && sc.offline_time ? `<div style="font-size:10.5px;color:var(--crit);font-weight:700">Caída: ${esc(sc.offline_time)}</div>` : ""}
                </div>
              `).join("")}
            </div>
          ` : `<div class="muted" style="font-size:12.5px">Sin equipos cacheados ni sincronizados todavía en esta instancia. Usa <b>Sincronizar Hik-Connect</b> o revisa prioridades abajo.</div>`}
        </div>

        <div class="lj-subcard">
          <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap">
            <h4>⚡ Prioridades Accionables del CEO (${priorities.length})</h4>
            <div style="display:flex;gap:6px;flex-wrap:wrap">
              <input type="file" id="ljCamFocusPhotoIn" accept="image/*" style="display:none">
              <button type="button" class="lj-mini-btn pri" id="ljCamUploadCvBtn">📸 Analizar Captura con YOLO11/Re-ID</button>
            </div>
          </div>
          ${priorities.length ? priorities.map((pr, idx) => `
            <div class="lj-prio-item" style="border-left:3px solid ${pr.severity === "critical" ? "var(--crit)" : (pr.severity === "high" || pr.severity === "medium" ? "var(--warn)" : "var(--acc)")}">
              <div style="min-width:220px;flex:1">
                <div style="font-weight:800;font-size:13px;color:var(--txt)">${esc(pr.title)}</div>
                <div class="muted" style="font-size:11.5px;margin-top:2px">${esc(pr.detail)}</div>
              </div>
              <button type="button" class="lj-mini-btn" style="background:#fef08a;color:#422006;border-color:#ca8a04;font-weight:800" data-cam-ytnote="${idx}">📒 Fijar en Nota Amarilla</button>
            </div>
          `).join("") : `<div class="muted" style="font-size:12.5px">Todo en orden: sin acciones críticas pendientes.</div>`}
        </div>
      `;

      const cvClassRowsHtml = cvByClass.length ? `
        <div class="lj-table-wrap" style="margin-top:10px">
          <table class="lj-cam-table">
            <thead>
              <tr>
                <th>Clase Detectada (YOLO11 · 80 COCO)</th>
                <th>Categoría</th>
                <th>Detecciones</th>
                <th>Únicas (Re-ID)</th>
                <th>Repetidas</th>
                <th>Confianza Prom.</th>
                <th>Participación %</th>
              </tr>
            </thead>
            <tbody>
              ${cvByClass.map((cl) => {
                const catMap = { person: ["ok", "👥 Persona"], vehicle: ["warn", "🚗 Vehículo"], object: ["live", "📦 Objeto / Equipo"] };
                const cMeta = catMap[cl.category] || ["live", cl.category || "Objeto"];
                const sh = Math.max(0, Math.min(100, Number(cl.share_pct || 0)));
                return `
                  <tr>
                    <td><b>${esc(cl.label_es || cl.label)}</b> <span class="lj-cam-code" style="margin-left:4px">${esc(cl.label)}</span></td>
                    <td><span class="lj-sem ${cMeta[0]}" style="font-size:9px">${cMeta[1]}</span></td>
                    <td><b>${cl.detections ?? 0}</b></td>
                    <td><b>${cl.unique_entities ?? 0}</b></td>
                    <td>${(cl.repeat_entities || 0) > 0 ? `<b style="color:var(--warn)">${cl.repeat_entities}</b>` : "0"}</td>
                    <td><b>${cl.avg_confidence_pct ?? 0}%</b></td>
                    <td style="min-width:120px">
                      <div style="font-size:11px;font-weight:800">${sh}%</div>
                      <div style="height:5px;background:var(--inset);border-radius:999px;overflow:hidden;margin-top:2px">
                        <div style="width:${Math.max(4, sh)}%;height:100%;background:var(--acc)"></div>
                      </div>
                    </td>
                  </tr>`;
              }).join("")}
            </tbody>
          </table>
        </div>` : `<div class="muted" style="font-size:11.5px;margin-top:8px">Aún no hay clases cuantificadas hoy. Sube cualquier foto de bodega, oficina, calle o parqueadero arriba para ver el desglose exacto por clase YOLO11.</div>`;

      const cvCamRowsHtml = cvByCamera.length ? `
        <div class="lj-table-wrap" style="margin-top:10px">
          <table class="lj-cam-table">
            <thead>
              <tr>
                <th>Cámara</th>
                <th>Sede / Zona</th>
                <th>Fotogramas</th>
                <th>Personas</th>
                <th>Vehículos</th>
                <th>Objetos</th>
                <th>Latencia Prom.</th>
              </tr>
            </thead>
            <tbody>
              ${cvByCamera.map((cm) => `
                <tr>
                  <td><span class="lj-cam-code">${esc(cm.camera_id)}</span></td>
                  <td><b>${esc(cm.site)}</b> · <span class="muted">${esc(cm.zone)}</span></td>
                  <td><b>${cm.frames ?? 0}</b></td>
                  <td><b>${cm.people ?? 0}</b></td>
                  <td><b>${cm.vehicles ?? 0}</b></td>
                  <td><b>${cm.objects ?? 0}</b></td>
                  <td>${cm.avg_latency_ms ?? 0} ms</td>
                </tr>`).join("")}
            </tbody>
          </table>
        </div>` : "";

      const livePreviewHtml = (liveFrameObj && liveFrameObj.annotated_image_b64) ? `
        <div style="margin-top:12px;background:var(--inset);border:1px solid var(--hair);border-radius:12px;padding:12px">
          <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;margin-bottom:8px">
            <div>
              <b style="font-size:13px;color:var(--txt)">🖼️ Última Captura Analizada en Vivo con Cajas YOLO11 &amp; Re-ID</b>
              <div class="muted" style="font-size:11px;margin-top:2px">
                Cámara: <b>${esc(liveFrameObj.camera_id || "UPLOAD-CEO")}</b> (${esc(liveFrameObj.site || "espacios")} · ${esc(liveFrameObj.zone || "general")})
                · Hora: <b>${esc(liveFrameObj.time || "")}</b>
                · Motor: <span class="lj-cam-code">${esc(liveFrameObj.detector || activeDetName)}</span>
                · Latencia: <b>${liveFrameObj.latency_ms ?? 0} ms</b>
                ${liveFrameObj.resolution ? ` · Res: ${esc(liveFrameObj.resolution)}` : ""}
              </div>
            </div>
            <span class="lj-sem ok" style="font-size:9.5px">TOTAL DETECTADOS: ${(liveFrameObj.counts && liveFrameObj.counts.total) ?? (liveFrameObj.detections || []).length}</span>
          </div>
          <div style="text-align:center;background:#0b1020;border-radius:10px;overflow:hidden;border:1px solid var(--hair)">
            <img src="${esc(liveFrameObj.annotated_image_b64)}" alt="Captura YOLO11 anotada" style="max-width:100%;max-height:430px;object-fit:contain;display:block;margin:0 auto">
          </div>
          ${(liveFrameObj.detections && liveFrameObj.detections.length) ? `
            <div style="display:flex;flex-wrap:wrap;gap:6px;margin-top:9px">
              ${liveFrameObj.detections.slice(0, 18).map((dt) => `
                <span style="background:var(--panel);border:1px solid ${dt.is_repeat ? "var(--crit)" : "var(--hair)"};border-radius:8px;padding:4px 8px;font-size:11px;color:var(--txt)">
                  <b>${esc(dt.entity_id)}</b> · ${esc(dt.label_es || dt.label)} <b>${Math.round(Number(dt.confidence || 1) * 100)}%</b>
                  <span class="muted">[${esc(dt.dominant_color || "—")}]</span>
                  ${dt.is_repeat ? `<b style="color:var(--crit)"> · Repetido x${dt.visit_count}</b>` : ""}
                </span>`).join("")}
            </div>` : `<div class="muted" style="font-size:11.5px;margin-top:8px">Fotograma procesado correctamente (0 objetos por encima del umbral 30%).</div>`}
        </div>` : "";

      const cvDeepTabHtml = `
        <div class="lj-subcard">
          <div style="display:flex;justify-content:space-between;align-items:flex-start;gap:8px;flex-wrap:wrap">
            <div>
              <div style="display:flex;align-items:center;gap:7px;flex-wrap:wrap">
                <h4 style="margin:0">🎯 Visión IA YOLO11 (80 Clases COCO) + ByteTrack + OpenCV Re-ID</h4>
                <span class="lj-sem ${isYolo80Ready ? "ok" : "warn"}" style="font-size:9.5px">${isYolo80Ready ? `🟢 YOLO11 80-CLASES (${esc(activeDetName)})` : `🟡 ${esc(activeDetName)}`}</span>
              </div>
              <div class="muted" style="font-size:11.5px;margin-top:3px">${esc((cvDeep && cvDeep.provenance_note) || "Sin fotogramas analizados hoy.")}</div>
              <div class="muted" style="font-size:11px;margin-top:2px">
                Detecta en vivo: <b>Personas</b> (+ color de ropa y visitas repetidas), <b>Carros / Camiones / Autobuses / Motos / Bicicletas</b> y <b>71 Objetos</b> (morrales, maletas, portátiles, celulares, cajas, monitores, sillas) · Latencia prom.: <b>${cvPerf.avg_latency_ms ?? 0} ms</b> · Confianza prom.: <b>${cvPerf.avg_confidence_pct ?? 0}%</b>
              </div>
            </div>
            <div style="display:flex;gap:6px;flex-wrap:wrap;align-items:center">
              <select id="ljCamUploadSiteSel" class="lj-search-in" style="width:auto;padding:5px 8px;font-size:11.5px">
                <option value="espacios">Medellín · Espacios</option>
                <option value="miami">Miami · UNITEC USA</option>
                <option value="pickin">Planta Pick-In</option>
                <option value="ideo">Sede IDEO</option>
              </select>
              <input id="ljCamUploadCamId" class="lj-search-in" style="width:130px;padding:5px 8px;font-size:11.5px" value="UPLOAD-CEO" placeholder="Cámara ID…">
              <button type="button" class="lj-mini-btn pri" id="ljCamUploadCvBtn2">📸 Subir y Analizar Foto</button>
              <button type="button" class="lj-mini-btn" id="ljCamSpeakCvBtn">🔊 Escuchar Resumen CV</button>
            </div>
          </div>

          <div class="lj-mkpi-grid" style="margin-top:10px">
            <div class="lj-mkpi-card"><div class="lj-mkpi-top"><span>Fotogramas &amp; Total</span>${provBadge("sqlite")}</div><div class="lj-mkpi-val">${cvCounts.frames_analyzed ?? 0}</div><div class="lj-mkpi-sub"><b>${cvCounts.total_detections ?? 0}</b> cajas totales · <b>${cvCounts.active_cameras_count ?? 0}</b> cám. · ${cvPerf.avg_latency_ms ?? 0}ms</div></div>
            <div class="lj-mkpi-card"><div class="lj-mkpi-top"><span>👥 Personas</span></div><div class="lj-mkpi-val">${cvCounts.unique_people ?? 0}</div><div class="lj-mkpi-sub">${cvCounts.people_detections ?? 0} det. · <b>${cvCounts.repeat_people_entities ?? 0}</b> rep. · Pico: <b>${cvCounts.peak_people_in_frame ?? 0}</b></div></div>
            <div class="lj-mkpi-card"><div class="lj-mkpi-top"><span>🚗 Vehículos / Camiones</span></div><div class="lj-mkpi-val">${cvCounts.unique_vehicles ?? 0}</div><div class="lj-mkpi-sub">${cvCounts.vehicle_detections ?? 0} det. · <b>${cvCounts.repeat_vehicle_entities ?? 0}</b> rep. · Pico: <b>${cvCounts.peak_vehicles_in_frame ?? 0}</b></div></div>
            <div class="lj-mkpi-card"><div class="lj-mkpi-top"><span>📦 Objetos &amp; Alertas</span></div><div class="lj-mkpi-val">${cvCounts.object_detections ?? 0}</div><div class="lj-mkpi-sub"><b>${cvCounts.unique_objects ?? 0}</b> únicos · <b>${cvAlerts.length}</b> alertas · Máx ${Math.round(cvPerf.max_dwell_sec || 0)}s</div></div>
          </div>

          ${livePreviewHtml}

          <div style="margin-top:12px">
            <div class="lj-ext-sec-lbl">📊 Resumen Cuantificado por Clase Detectada (${cvByClass.length} clases activas hoy)</div>
            ${cvClassRowsHtml}
          </div>

          ${cvCamRowsHtml ? `<div style="margin-top:12px"><div class="lj-ext-sec-lbl">📹 Cuantificación por Cámara y Sede (${cvByCamera.length})</div>${cvCamRowsHtml}</div>` : ""}

          <div class="lj-two-col" style="margin-top:12px">
            <div class="lj-cam-dev">
              <b style="font-size:12.5px">🔁 Entidades Repetidas Re-ID (${cvRepeats.length})</b>
              ${cvRepeats.length ? cvRepeats.slice(0, 10).map((e) => `<div style="font-size:11.5px;border-top:1px solid var(--hair);padding-top:5px"><b>${esc(e.entity_id)}</b> (${esc(e.label_es || e.label)} · <b>${esc(e.dominant_color || "—")}</b>) — <b>${e.visit_count} visitas</b> · ${Math.round(e.total_dwell_sec || 0)}s · <span class="muted">${esc((e.cameras_seen || []).join(" → "))}</span></div>`).join("") : `<div class="muted" style="font-size:11.5px">Sin entidades repetidas aún hoy. Al detectar la misma persona o vehículo en otra cámara o tras 5+ min, queda registrado aquí.</div>`}
            </div>
            <div class="lj-cam-dev">
              <b style="font-size:12.5px">⚠️ Alertas CV de Comportamiento (${cvAlerts.length})</b>
              ${cvAlerts.length ? cvAlerts.slice(0, 10).map((a) => `<div style="font-size:11.5px;border-top:1px solid var(--hair);padding-top:5px"><b>${esc(a.time || "")}</b> <span class="lj-sem ${a.severity === "high" ? "crit" : (a.severity === "medium" ? "warn" : "ok")}" style="font-size:9px">${esc((a.severity || "info").toUpperCase())}</span> · ${esc(a.summary || "")}</div>`).join("") : `<div class="muted" style="font-size:11.5px">Sin alertas de merodeo (&gt;=180s), aforo (&gt;=5 personas) o fuera de horario (20:00–07:00) en capturas reales.</div>`}
            </div>
          </div>
        </div>
      `;

      host.innerHTML = `
        <div class="lj-focus-shell">
          <div class="lj-focus-head">
            <div>
              <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap">
                <h2 style="margin:0;font-size:19px;font-weight:900;color:var(--txt)">📹 Cámaras &amp; KPIs · ${n.liveCh ?? 0}/${n.totCh ?? 0} Canales</h2>
                ${provBadge(liveProv)}
              </div>
              <div class="muted" style="font-size:12px;margin-top:4px">
                Cuenta Hik-Connect: <b>${esc(n.acct.email_masked || "il6usm")}</b> · Última sincronización: <b>${esc(n.hik.synced_at || "En espera")}</b>
                ${n.isCachedFallback && n.lastSyncErr ? ` · <span style="color:var(--warn);font-weight:700">${esc(n.lastSyncErr)}</span>` : ""}
              </div>
            </div>
            <div style="display:flex;gap:7px;flex-wrap:wrap">
              <button type="button" class="lj-mini-btn pri" id="ljCamSyncNowBtn">🔄 Sincronizar</button>
              <button type="button" class="lj-mini-btn" id="ljCamPollNowBtn">⏱️ Poll SQLite</button>
              <button type="button" class="lj-mini-btn" id="ljCamRepostNowBtn">📡 Repostear (TG/Email)</button>
              <a href="/api/cameras/report.pdf?mode=live&lang=es" target="_blank" class="lj-mini-btn" style="text-decoration:none">📄 PDF</a>
              <button type="button" class="lj-mini-btn" id="ljCamAlertTechBtn">💬 Técnico</button>
              <button type="button" class="lj-mini-btn" id="ljCamBackHomeBtn">← Home</button>
            </div>
          </div>

          <div id="ljCamActionStatus" style="display:none;padding:9px 12px;border-radius:10px;background:var(--inset);border:1px solid var(--acc);font-size:12px;font-weight:700;color:var(--txt)"></div>

          <div class="lj-filter-row">
            <button type="button" class="lj-fpill ${curTab === "minimal" ? "active" : ""}" data-camtab="minimal">✨ KPIs Minimalistas</button>
            <button type="button" class="lj-fpill ${curTab === "fleet" ? "active" : ""}" data-camtab="fleet">📡 Flota (${n.totDev ?? n.devices.length} Equipos / ${n.totCh ?? 0} Canales)</button>
            <button type="button" class="lj-fpill ${curTab === "cv" ? "active" : ""}" data-camtab="cv">🎯 Visión IA &amp; Captura (${cvCounts.frames_analyzed ?? 0})</button>
            <button type="button" class="lj-fpill ${curTab === "ops" ? "active" : ""}" data-camtab="ops">👷 Personal &amp; Muelles</button>
            <button type="button" class="lj-fpill ${curTab === "alerts" ? "active" : ""}" data-camtab="alerts">🚨 Alertas &amp; Reportes (${n.suspects.length})</button>
          </div>

          ${curTab === "minimal" ? minimalTabHtml : ""}
          ${curTab === "fleet" ? `
            <div class="lj-subcard">
              <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap">
                <h4>📡 A. Salud de Cámaras · NVRs / DVRs / HDD / Cifrado</h4>
                ${provBadge(liveProv)}
              </div>
              <div class="lj-cam-fleet">${devCardsHtml}</div>
            </div>` : ""}
          ${curTab === "cv" ? cvDeepTabHtml : ""}

          ${curTab === "ops" ? `
            <div class="lj-subcard" id="ljCamEntriesCard">
              <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap">
                <h4>🚶 B. Entradas, Salidas, JEV AI (/v1/decide) &amp; Distribución 24h</h4>
                <div style="display:flex;gap:5px;flex-wrap:wrap">${provBadge(isLiveCounting ? "live" : "sqlite", isLiveCounting ? "TELEMETRÍA EN VIVO" : "SQLITE REAL (0 MOCK)")}${provBadge("target")}</div>
              </div>
              <div style="display:flex;gap:8px;flex-wrap:wrap;align-items:center;margin:6px 0 8px">
                <input id="ljCamEntriesSearch" class="lj-search-in" style="flex:1;min-width:190px" placeholder="🔍 Filtrar entradas (cámara, sede, persona, vehículo, alerta)..." oninput="window.ljFilterCamEntries && window.ljFilterCamEntries()">
                <select id="ljCamEntriesSiteFilter" class="lj-search-in" style="width:auto" onchange="window.ljFilterCamEntries && window.ljFilterCamEntries()">
                  <option value="ALL">Todas las sedes</option>
                  <option value="miami">Miami / UNITEC USA</option>
                  <option value="espacios">Medellín / Espacios</option>
                  <option value="pick">Planta Pick-In</option>
                  <option value="ideo">Sede IDEO</option>
                </select>
                <select id="ljCamEntriesSortSel" class="lj-search-in" style="width:auto" onchange="window.ljFilterCamEntries && window.ljFilterCamEntries()">
                  <option value="recent">🕒 Más recientes primero</option>
                  <option value="oldest">🕒 Más antiguos primero</option>
                </select>
              </div>
              <div id="ljCamEntriesTableWrap">${entriesTableHtml}</div>
              <div class="lj-two-col">
                <div style="display:flex;flex-direction:column;gap:8px">
                  <div class="lj-ext-sec-lbl">🕒 Horarios por Sede</div>
                  ${siteScheduleHtml}
                </div>
                <div style="display:flex;flex-direction:column;gap:8px">
                  <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:6px">
                    <span class="lj-ext-sec-lbl" style="margin:0">📊 Eventos por Hora (24h · Pico: ${esc(n.kpis.peak_hour || "—")})</span>
                    ${provBadge(n.hourlyIsLive ? liveProv : "sim", n.hourlyIsLive ? "ACTIVIDAD EN VIVO" : "CURVA EJEMPLO 24H")}
                  </div>
                  ${hourGridHtml}
                  <div class="lj-ext-sec-lbl" style="margin-top:4px">🎯 Top Cámaras por Actividad</div>
                  <div class="lj-ch-grid">${topCamHtml}</div>
                </div>
              </div>
            </div>

            <div class="lj-subcard">
              <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap">
                <h4>👷 C. Personal en Planta, Pausas Individuales (Baño / Fumar / Almuerzo) &amp; Metas</h4>
                <div style="display:flex;gap:5px;flex-wrap:wrap">${provBadge("sqlite")}${provBadge("target")}</div>
              </div>
              <div class="lj-cam-toolbar" style="grid-template-columns:135px 1fr 1fr 1fr auto">
                <select id="ljPbCodeSelect" class="lj-search-in">
                  ${(n.pbRoster.length ? n.pbRoster : [1, 2, 3, 4, 5, 6].map((i) => ({ person_code: "PER-00" + i }))).map((p) => `<option value="${esc(p.person_code)}">${esc(p.person_code)}</option>`).join("")}
                </select>
                <input id="ljPbNameInput" class="lj-search-in" placeholder="Nombre completo…">
                <input id="ljPbRoleInput" class="lj-search-in" placeholder="Cargo…">
                <input id="ljPbCueInput" class="lj-search-in" placeholder="Seña visual…">
                <button type="button" class="lj-mini-btn pri" id="ljPbIdentifyBtn">🏷️ Identificar</button>
              </div>
              ${rosterTableHtml}
              <div>
                <div class="lj-ext-sec-lbl">⏱️ Controles de Horario vs Meta Recomendada</div>
                <div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(280px,1fr));gap:8px">${checksHtml}</div>
              </div>
            </div>

            <div class="lj-subcard">
              <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap">
                <h4>🚛 D. Muelles de Carga &amp; Trazas Meta SAM 3.1</h4>
                <div style="display:flex;gap:5px;flex-wrap:wrap">${provBadge("sim")}${provBadge("sqlite")}</div>
              </div>
              ${docksTableHtml}
              <div class="lj-cam-toolbar" style="grid-template-columns:1fr 160px 140px 95px auto">
                <input id="ljSam3PromptIn" class="lj-search-in" placeholder="Concepto PCS a rastrear (ej. WPC pallets, forklift)…">
                <select id="ljSam3SiteSel" class="lj-search-in">
                  <option value="Medellín · Espacios">Medellín · Espacios</option>
                  <option value="Planta Pick-In">Planta Pick-In</option>
                  <option value="Miami · UNITEC USA">Miami · UNITEC USA</option>
                </select>
                <input id="ljSam3CamIn" class="lj-search-in" value="L12154607-CH04" placeholder="Cámara ID…">
                <input id="ljSam3DwellIn" class="lj-search-in" type="number" min="1" value="18" placeholder="Min">
                <button type="button" class="lj-mini-btn pri" id="ljSam3TrackBtn">🎯 Rastrear</button>
              </div>
              ${sam3TracesHtml}
              ${sam3AuditHtml}
            </div>` : ""}

          ${curTab === "alerts" ? `
            <div class="lj-two-col">
              <div class="lj-subcard">
                <div style="display:flex;justify-content:space-between;align-items:center;gap:6px;flex-wrap:wrap">
                  <h4>🚨 E1. Vigilancia, Perímetro &amp; Fuera de Horario</h4>
                  ${provBadge("sim", "MIXTO HIK + IA")}
                </div>
                ${vigHtml}
                <div class="lj-ext-sec-lbl" style="margin-top:6px">🌙 Eventos Fuera de Horario (19:00–06:30)</div>
                ${afterHoursHtml}
                <div style="display:flex;justify-content:space-between;align-items:center;margin-top:6px">
                  <span class="lj-ext-sec-lbl" style="margin:0">📡 Historial de Reposts</span>
                  <button type="button" class="lj-mini-btn pri" id="ljCamRepostInlineBtn">📡 Repostear Ahora</button>
                </div>
                ${repostHtml}
              </div>
              <div class="lj-subcard">
                <div style="display:flex;justify-content:space-between;align-items:center;gap:6px;flex-wrap:wrap">
                  <h4>🧠 E2. Patrones Aprendidos &amp; Reporte Determinístico</h4>
                  ${provBadge("sqlite")}
                </div>
                ${learnedHtml}
                <div style="margin-top:6px">
                  <div class="muted" style="font-size:10.5px;font-weight:800;text-transform:uppercase;margin-bottom:4px">Diagnóstico Técnico Hik-Connect</div>
                  <div class="lj-msg-bubble" style="font-size:12px">${esc(digestTxt)}</div>
                </div>
                <div style="margin-top:4px">
                  <div class="muted" style="font-size:10.5px;font-weight:800;text-transform:uppercase;margin-bottom:4px">Reporte Determinístico (${esc(rep.day || "Hoy")})</div>
                  <div class="lj-msg-bubble" style="font-size:11.5px">${esc(rep.text_es || "Sin mediciones continuas registradas hoy.")}</div>
                  <div class="muted" style="font-size:10.5px;margin-top:4px">Fuentes SQLite: polls=${n.repLiveSources.cloud_polls ?? 0} · activity=${n.repLiveSources.activity_events ?? 0} · site_agent=${n.repLiveSources.site_agent_events ?? 0}</div>
                </div>
                ${recentEvs.length ? `
                  <details class="lj-details-clean">
                    <summary>📜 Últimas ${recentEvs.length} Transiciones de Señal / Eventos</summary>
                    <div style="display:flex;flex-direction:column;gap:4px;margin-top:6px">
                      ${recentEvs.slice(0, 8).map((ev) => `<div style="font-size:11px"><b>${esc(ev.cam)}</b> · ${esc(ev.tipo)} (${esc(ev.zona)}) — ${fmtDateTs(ev.ts)}</div>`).join("")}
                    </div>
                  </details>` : ""}
              </div>
            </div>` : ""}
        </div>
      `;

      host.querySelectorAll("[data-camtab]").forEach((btn) => {
        btn.onclick = () => {
          UI_STATE.cameraSubTab = btn.dataset.camtab || "minimal";
          renderCamerasFullPane(host);
        };
      });

      const refLiveBtn = document.getElementById("ljCamRefreshLiveOccBtn");
      if (refLiveBtn) {
        refLiveBtn.onclick = () => {
          refLiveBtn.disabled = true;
          refLiveBtn.textContent = "⏳ Actualizando…";
          renderCamerasFullPane(host);
        };
      }

      host.querySelectorAll("[data-cam-ytnote]").forEach((btn) => {
        btn.onclick = () => {
          const pItem = priorities[Number(btn.dataset.camYtnote)];
          if (!pItem) return;
          fetch("/api/tasks/checklist/item", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
              task_id: "PINNED-MASTER",
              text: pItem.yellow_note || pItem.title,
              channel_tag: "urgent",
              pin_on_screen: true,
            }),
          }).then((r) => r.json()).then((res) => {
            if (window.LJYellowNote && res && res.task_id) window.LJYellowNote.openForTask(res.task_id);
          });
        };
      });

      const showCamStatus = (msg) => {
        const el = document.getElementById("ljCamActionStatus");
        if (el) { el.style.display = "block"; el.textContent = msg; }
        if (typeof window.showToast === "function") window.showToast(msg);
      };

      const wireUploadBtn = (btnId) => {
        const upBtn = document.getElementById(btnId);
        let fIn = document.getElementById("ljCamFocusPhotoIn");
        if (!fIn) {
          fIn = document.createElement("input");
          fIn.type = "file";
          fIn.accept = "image/*";
          fIn.id = "ljCamFocusPhotoIn";
          fIn.style.display = "none";
          host.appendChild(fIn);
        }
        fIn.onchange = () => {
          const file = fIn.files && fIn.files[0];
          if (!file) return;
          const siteSel = document.getElementById("ljCamUploadSiteSel");
          const camIn = document.getElementById("ljCamUploadCamId");
          const chosenSite = (siteSel && siteSel.value) || "espacios";
          const chosenCam = ((camIn && camIn.value) || "UPLOAD-CEO").trim() || "UPLOAD-CEO";
          showCamStatus("⏳ Analizando captura con YOLO11n (80 clases COCO) + OpenCV Re-ID…");
          const rd = new FileReader();
          rd.onload = () => {
            fetch("/api/cameras/cv_analyze", {
              method: "POST",
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify({
                camera_id: chosenCam,
                site: chosenSite,
                zone: "Revisión CEO",
                image_base64: String(rd.result || ""),
                return_annotated: true,
              }),
            }).then((r) => r.json()).then((res) => {
              if (res && res.ok) {
                UI_STATE.lastCvAnalyzeResult = res;
                const c = res.counts || {};
                showCamStatus(`✅ YOLO11 (${res.detector || "onnx"}) en ${res.latency_ms || 0}ms: ${c.people || 0} personas, ${c.vehicles || 0} vehículos, ${c.objects || 0} objetos.`);
              } else {
                showCamStatus("⚠️ No se pudo procesar la imagen seleccionada.");
              }
              UI_STATE.cameraSubTab = "cv";
              renderCamerasFullPane(host);
              refreshLivePaneBadges();
            }).catch(() => {
              showCamStatus("⚠️ Error de red enviando captura a /api/cameras/cv_analyze.");
            });
          };
          rd.readAsDataURL(file);
        };
        if (upBtn) upBtn.onclick = () => fIn.click();
      };
      wireUploadBtn("ljCamUploadCvBtn");
      wireUploadBtn("ljCamUploadCvBtn2");
      const spkCv = document.getElementById("ljCamSpeakCvBtn");
      if (spkCv) spkCv.onclick = () => {
        const txt = (cvDeep && (cvDeep.spoken_summary_es || cvDeep.ceo_summary_text)) || "";
        if (txt && typeof window.speakSpanishClean === "function") {
          window.speakSpanishClean(txt.replace(/[📹•⚠️🔁📸🚗👥📦]/g, " "));
        }
      };

      const syncBtn = document.getElementById("ljCamSyncNowBtn");
      if (syncBtn) syncBtn.onclick = () => {
        syncBtn.disabled = true; syncBtn.textContent = "Sincronizando en vivo…";
        fetch("/api/cameras/sync", { method: "POST", headers: { "Content-Type": "application/json" }, body: "{}" })
          .then((r) => r.json())
          .then(() => { renderCamerasFullPane(host); refreshLivePaneBadges(); })
          .finally(() => { syncBtn.disabled = false; });
      };

      const pollBtn = document.getElementById("ljCamPollNowBtn");
      if (pollBtn) pollBtn.onclick = () => {
        pollBtn.disabled = true; pollBtn.textContent = "Registrando poll…";
        fetch("/api/cameras/poll", { method: "POST", headers: { "Content-Type": "application/json" }, body: "{}" })
          .then((r) => r.json())
          .then(() => { renderCamerasFullPane(host); refreshLivePaneBadges(); })
          .finally(() => { pollBtn.disabled = false; });
      };

      const doRepost = (btn) => {
        if (btn) btn.disabled = true;
        fetch("/api/cameras/vigilant/trigger", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ reason: "CEO Vigilant Repost desde Camera Surveillance" }),
        })
          .then((r) => r.json())
          .then((res) => {
            showCamStatus(`📡 Alerta reposteada (${res.repost_id || "OK"}): ${(res.channels_sent || []).join(", ") || "Telegram + Email + PDF"}`);
            renderCamerasFullPane(host);
          })
          .catch(() => showCamStatus("⚠️ No se pudo ejecutar el repost de alerta."))
          .finally(() => { if (btn) btn.disabled = false; });
      };
      const repBtn = document.getElementById("ljCamRepostNowBtn");
      if (repBtn) repBtn.onclick = () => doRepost(repBtn);
      const repInBtn = document.getElementById("ljCamRepostInlineBtn");
      if (repInBtn) repInBtn.onclick = () => doRepost(repInBtn);

      const alertTechBtn = document.getElementById("ljCamAlertTechBtn");
      if (alertTechBtn) alertTechBtn.onclick = () => {
        const msg = n.offlineDevs.length
          ? `Revisar ${n.offlineDevs.length} equipos CCTV offline (${offlineListTxt}) y confirmar señal ${n.totCh ?? ""}/${n.totCh ?? ""}.`
          : `Confirmar estado operativo y cifrado de los ${n.totDev ?? ""} equipos CCTV.`;
        window.ljQuickSendFromFocus("whatsapp", "Soporte Técnico CCTV", msg);
      };

      const backHomeBtn = document.getElementById("ljCamBackHomeBtn");
      if (backHomeBtn) backHomeBtn.onclick = () => setWorkspaceView("home");

      const trackBtn = document.getElementById("ljSam3TrackBtn");
      if (trackBtn) trackBtn.onclick = () => {
        const concept_prompt = ((document.getElementById("ljSam3PromptIn") || {}).value || "").trim() || "WPC pallets";
        const site = (document.getElementById("ljSam3SiteSel") || {}).value || "Medellín · Espacios";
        const camera_id = ((document.getElementById("ljSam3CamIn") || {}).value || "").trim() || "L12154607-CH04";
        const dwell_minutes = Number((document.getElementById("ljSam3DwellIn") || {}).value || 18);
        trackBtn.disabled = true;
        fetch("/api/cameras/sam3/track", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ concept_prompt, site, camera_id, instances_tracked: 1, trajectory_path: `${camera_id} -> Zona`, dwell_minutes, recommended_max_min: 45, notes_es: `Rastreo manual PCS: ${concept_prompt}` }),
        })
          .then((r) => r.json())
          .then((res) => {
            showCamStatus(`🎯 Traza SAM 3.1 guardada en mc.db: ${res.trace_code || concept_prompt}`);
            renderCamerasFullPane(host);
          })
          .catch(() => showCamStatus("⚠️ Error guardando traza SAM 3.1."))
          .finally(() => { trackBtn.disabled = false; });
      };

      const idBtn = document.getElementById("ljPbIdentifyBtn");
      if (idBtn) idBtn.onclick = () => {
        const person_code = (document.getElementById("ljPbCodeSelect") || {}).value || "PER-001";
        const full_name = ((document.getElementById("ljPbNameInput") || {}).value || "").trim();
        const role_title = ((document.getElementById("ljPbRoleInput") || {}).value || "").trim();
        const visual_cue_es = ((document.getElementById("ljPbCueInput") || {}).value || "").trim();
        if (!full_name) {
          showCamStatus("⚠️ Ingresa el nombre completo para identificar a " + person_code + ".");
          const nmEl = document.getElementById("ljPbNameInput");
          if (nmEl) nmEl.focus();
          return;
        }
        idBtn.disabled = true;
        fetch("/api/cameras/people_breaks/identify", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ person_code, full_name, role_title, visual_cue_es, identified_by: "CEO" }),
        })
          .then((r) => r.json())
          .then(() => {
            showCamStatus(`🏷️ ${person_code} identificado como ${full_name} en mc.db.`);
            renderCamerasFullPane(host);
          })
          .catch(() => showCamStatus("⚠️ Error guardando identificación."))
          .finally(() => { idBtn.disabled = false; });
      };

      host.querySelectorAll("[data-pb-log]").forEach((btn) => {
        btn.onclick = () => {
          btn.disabled = true;
          fetch("/api/cameras/people_breaks/log", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
              person_code: btn.dataset.pbCode,
              event_kind: btn.dataset.pbLog,
              duration_min: Number(btn.dataset.pbDur || 5),
              camera_id: btn.dataset.pbCam || "L12154607-CH10",
            }),
          })
            .then((r) => r.json())
            .then(() => {
              showCamStatus(`⏱️ Pausa (${btn.dataset.pbLog}) registrada en mc.db para ${btn.dataset.pbCode}.`);
              renderCamerasFullPane(host);
            })
            .finally(() => { btn.disabled = false; });
        };
      });

      host.querySelectorAll("[data-pb-focus]").forEach((btn) => {
        btn.onclick = () => {
          const sel = document.getElementById("ljPbCodeSelect");
          const nm = document.getElementById("ljPbNameInput");
          if (sel) sel.value = btn.dataset.pbFocus || "PER-001";
          if (nm) nm.focus();
        };
      });
    });
  }

  function renderComputerControlPane(host) {
    const expectedView = "co:computer";
    host.innerHTML = `<div class="lj-focus-shell"><div class="muted">Cargando estado de Computadora Vinculada y cola de órdenes…</div></div>`;
    fetch("/api/computer/overview")
      .then((r) => r.json())
      .then((d) => {
        if (UI_STATE.activeView !== expectedView) return;
        const machines = (d && d.machines) || [];
        const cmds = (d && d.commands) || [];
        const cnt = (d && d.counts) || {};
        const topMac = machines[0] || null;
        const met = (topMac && topMac.metrics) || {};

        const setB = document.getElementById("wtBadgeComputer");
        if (setB) setB.textContent = cnt.machines_online ? "ON" : (cnt.pending_approval ? `${cnt.pending_approval}!` : "");

        host.innerHTML = `
          <div class="lj-focus-shell">
            <div style="display:flex;justify-content:space-between;align-items:flex-start;gap:12px;flex-wrap:wrap;margin-bottom:14px">
              <div>
                <h2 style="margin:0;font-size:20px;font-weight:900;color:var(--txt)">💻 Control de Mi Computadora (Voz y Chat)</h2>
                <div class="muted" style="font-size:12.5px;margin-top:3px">Ejecuta tareas reales en tu PC o Mac diciendo <em>«En mi computadora abre Excel»</em>, <em>«Toma captura de mi pantalla»</em>, <em>«Busca archivo contrato en mi laptop»</em> o <em>«Bloquea mi PC»</em>.</div>
              </div>
              <div style="display:flex;gap:8px;flex-wrap:wrap">
                <button type="button" class="lj-mini-btn pri" id="ljCompPairBtn">🔑 Vincular Mi PC / Mac (1-Clic)</button>
                <button type="button" class="lj-mini-btn" id="ljCompRefreshBtn">↻ Actualizar</button>
              </div>
            </div>

            <div id="ljCompPairBox" style="display:none;margin-bottom:14px;padding:14px 16px;border-radius:14px;background:var(--inset);border:1px solid var(--acc)"></div>

            <div class="lj-mkpi-grid" style="margin-bottom:14px">
              <div class="lj-mkpi-card">
                <div class="lj-mkpi-top"><span>💻 Equipo Vinculado</span><span class="lj-sem ${topMac && topMac.online ? "ok" : "warn"}">${topMac ? (topMac.online ? "ONLINE" : "OFFLINE") : "SIN VINCULAR"}</span></div>
                <div class="lj-mkpi-val" style="font-size:21px">${esc(topMac ? (topMac.hostname || topMac.label) : "Vincular en 30s")}</div>
                <div class="lj-mkpi-sub">${esc(topMac ? `${topMac.os_platform || ""} · ID ${topMac.machine_id}` : "Pulsa «Vincular Mi PC / Mac» arriba para conectar sin abrir puertos")}</div>
              </div>
              <div class="lj-mkpi-card">
                <div class="lj-mkpi-top"><span>⚡ CPU &amp; Memoria</span><span class="lj-sem ok">${met.cpu_cores ? met.cpu_cores + " núcleos" : "—"}</span></div>
                <div class="lj-mkpi-val" style="font-size:21px">${met.ram_used_pct != null ? `${met.ram_used_pct}% RAM` : "—"}</div>
                <div class="lj-mkpi-sub">${met.ram_total_gb ? `${met.ram_total_gb} GB totales` : "Esperando latido del agente local"}</div>
              </div>
              <div class="lj-mkpi-card">
                <div class="lj-mkpi-top"><span>💾 Disco Libre</span><span class="lj-sem ok">${met.disk_used_pct != null ? `${met.disk_used_pct}% usado` : "—"}</span></div>
                <div class="lj-mkpi-val" style="font-size:21px">${met.disk_free_gb != null ? `${met.disk_free_gb} GB` : "—"}</div>
                <div class="lj-mkpi-sub">${met.disk_total_gb ? `de ${met.disk_total_gb} GB totales` : "Telemetría local"}</div>
              </div>
              <div class="lj-mkpi-card">
                <div class="lj-mkpi-top"><span>🛡️ Seguridad Mode C</span><span class="lj-sem ${cnt.pending_approval ? "crit" : "ok"}">${cnt.pending_approval || 0} por aprobar</span></div>
                <div class="lj-mkpi-val" style="font-size:21px">${cmds.length} Órdenes</div>
                <div class="lj-mkpi-sub">Apps seguras automáticas · Shell requiere 1-clic CEO</div>
              </div>
            </div>

            <div class="lj-subcard" style="margin-bottom:14px;display:flex;flex-direction:column;gap:10px">
              <div style="display:flex;gap:8px;flex-wrap:wrap">
                <input id="ljCompNatInput" class="lj-search-in" style="flex:1;min-width:220px" placeholder="Escribe o pide por voz: «Abre Excel en mi PC», «Toma captura de mi pantalla», «Busca archivo contrato en mi laptop»…">
                <button type="button" class="lj-mini-btn pri" id="ljCompSendBtn">▶ Enviar a Mi PC</button>
              </div>
              <div style="display:flex;gap:7px;flex-wrap:wrap">
                <button type="button" class="lj-mini-btn" data-comp-quick="Toma captura de pantalla de mi PC">📸 Ver Mi Pantalla</button>
                <button type="button" class="lj-mini-btn" data-comp-quick="Revisa el estado y disco de mi PC">📊 Salud de Mi PC</button>
                <button type="button" class="lj-mini-btn" data-comp-quick="Abre Excel en mi computadora">📗 Abrir Excel</button>
                <button type="button" class="lj-mini-btn" data-comp-quick="Abre Chrome en mi computadora">🌐 Abrir Chrome</button>
                <button type="button" class="lj-mini-btn" data-comp-quick="Busca archivo pdf en mi computadora">📂 Buscar PDFs</button>
                <button type="button" class="lj-mini-btn" data-comp-quick="Bloquea mi computadora">🔒 Bloquear Pantalla</button>
              </div>
            </div>

            <div class="lj-subcard" style="display:flex;flex-direction:column;gap:9px">
              <h4 style="margin:0">📜 Historial y Cola en Tiempo Real</h4>
              ${cmds.length ? cmds.map((c) => {
                const stCls = c.status === "completed" ? "ok" : (c.status === "pending_approval" ? "crit" : (c.status === "failed" ? "crit" : "warn"));
                return `
                  <div class="lj-prio-item" style="flex-direction:column;align-items:stretch">
                    <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap">
                      <div>
                        <strong style="font-size:13.5px">${esc(c.title)}</strong>
                        <span class="muted" style="font-size:11.5px;margin-left:6px">#${esc(c.cmd_id)} · vía ${esc(c.requested_via)}</span>
                      </div>
                      <div style="display:flex;gap:6px;align-items:center">
                        <span class="lj-sem ${stCls}">${esc(c.status.toUpperCase())}</span>
                        ${c.status === "pending_approval" ? `<button type="button" class="lj-mini-btn pri" data-comp-dec="approve" data-comp-id="${esc(c.cmd_id)}">✅ Aprobar y Ejecutar</button>` : ""}
                        ${["pending_approval", "queued"].includes(c.status) ? `<button type="button" class="lj-mini-btn" data-comp-dec="cancel" data-comp-id="${esc(c.cmd_id)}">✕ Cancelar</button>` : ""}
                      </div>
                    </div>
                    ${c.output_text ? `<pre style="margin:6px 0 0;padding:9px 11px;border-radius:9px;background:var(--inset);font-size:11.5px;white-space:pre-wrap;color:var(--txt);max-height:180px;overflow:auto">${esc(c.output_text)}</pre>` : ""}
                    ${c.screenshot_b64 ? `<div style="margin-top:8px"><img src="data:image/png;base64,${c.screenshot_b64}" alt="Captura de pantalla CEO" style="max-width:100%;max-height:360px;border-radius:10px;border:1px solid var(--hair)"></div>` : ""}
                  </div>`;
              }).join("") : `<div class="muted" style="font-size:12.5px">Aún no hay órdenes registradas. Usa los botones rápidos arriba o pídelo por voz en el asistente.</div>`}
            </div>
          </div>`;

        const refreshBtn = document.getElementById("ljCompRefreshBtn");
        if (refreshBtn) refreshBtn.onclick = () => renderComputerControlPane(host);

        const pairBtn = document.getElementById("ljCompPairBtn");
        if (pairBtn) pairBtn.onclick = () => {
          const box = document.getElementById("ljCompPairBox");
          if (!box) return;
          box.style.display = "block";
          box.innerHTML = `<div class="muted">Generando código seguro de un solo uso…</div>`;
          fetch("/api/computer/pair_invite", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ label: "Computadora Principal del CEO" }) })
            .then((r) => r.json())
            .then((inv) => {
              const isMacOrUnix = /mac|linux/i.test(navigator.platform || navigator.userAgent || "");
              const unixBlock = `
                <div style="font-size:11.5px;font-weight:800;margin:6px 0 3px">🍎 Mac / Linux (Terminal · <code>python3</code>):</div>
                <pre style="margin:0 0 6px;padding:9px 11px;border-radius:8px;background:var(--panel);border:1px solid var(--hair);font-size:11.5px;white-space:pre-wrap;user-select:all">${esc(inv.install_command_unix || inv.install_command_win)}</pre>`;
              const winBlock = `
                <div style="font-size:11.5px;font-weight:800;margin:6px 0 3px">🪟 Windows (PowerShell · <code>python</code>):</div>
                <pre style="margin:0 0 6px;padding:9px 11px;border-radius:8px;background:var(--panel);border:1px solid var(--hair);font-size:11.5px;white-space:pre-wrap;user-select:all">${esc(inv.install_command_win)}</pre>`;
              box.innerHTML = `
                <div style="font-weight:800;font-size:13px;margin-bottom:6px">🔑 Código de Vinculación (válido 15 min): <span style="color:var(--acc);font-family:monospace;font-size:15px">${esc(inv.pair_code)}</span></div>
                <div class="muted" style="font-size:12px;margin-bottom:4px">Copia y pega el comando de tu sistema operativo una sola vez:</div>
                ${isMacOrUnix ? (unixBlock + winBlock) : (winBlock + unixBlock)}
                <div class="muted" style="font-size:11px">Conexión 100% saliente HTTPS (cero puertos abiertos en tu router).</div>`;
            });
        };

        const sendNatural = (txt) => {
          const clean = (txt || "").trim();
          if (!clean) return;
          fetch("/api/computer/command", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ natural_text: clean, requested_via: "portal_ui" }) })
            .then(() => renderComputerControlPane(host));
        };

        const sendBtn = document.getElementById("ljCompSendBtn");
        const natIn = document.getElementById("ljCompNatInput");
        if (sendBtn && natIn) {
          sendBtn.onclick = () => sendNatural(natIn.value);
          natIn.onkeydown = (e) => { if (e.key === "Enter") sendNatural(natIn.value); };
        }
        host.querySelectorAll("[data-comp-quick]").forEach((b) => {
          b.onclick = () => sendNatural(b.dataset.compQuick);
        });
        host.querySelectorAll("[data-comp-dec]").forEach((b) => {
          b.onclick = () => {
            fetch("/api/computer/decide", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ cmd_id: b.dataset.compId, decision: b.dataset.compDec }) })
              .then(() => renderComputerControlPane(host));
          };
        });
      })
      .catch(() => {
        host.innerHTML = `<div class="lj-focus-shell"><div class="muted">No se pudo cargar el módulo de Computadora Vinculada.</div></div>`;
      });
  }

  function renderPersonalLifePane(host) {
    const expectedView = "co:personal";
    host.innerHTML = `<div class="lj-focus-shell"><div class="muted">Cargando Vida Privada · Garmin &amp; TrainingPeaks (Realizado vs. Planificado), Readiness, Macros y Memoria…</div></div>`;
    fetch("/api/os/space?space=all")
      .then((r) => r.json())
      .then((sp) => {
        UI_STATE.osSpaceCache = sp;
        if (UI_STATE.activeView !== expectedView) return;
        const pers = (sp && sp.personal) || {};
        const pCnt = pers.counts || {};
        const pTasks = pers.tasks || [];
        const pContacts = pers.contacts || [];
        const well = pers.wellness || {};
        const wProf = well.profile || {};
        const wToday = well.today || {};
        const wRead = well.readiness || {};
        const wRems = well.reminders || [];
        const tr = well.training || {};
        const trSum = tr.summary_7d || {};
        const trToday = tr.today_workouts || [];
        const trUpcoming = tr.upcoming_7d || [];
        const trCompleted = tr.recent_completed || [];
        const wr = well.wearables || {};
        const mems = (sp && sp.memories) || [];
        const brw = ((sp && sp.browser_tasks && sp.browser_tasks.items) || []);
        const fmtNum = (v, u) => (v !== null && v !== undefined && v !== "" ? `${v}${u}` : "N/D");
        const wReadVal = wRead.score !== null && wRead.score !== undefined ? `${wRead.score}/100` : "N/D";
        const wReadSub = (wRead.basis && wRead.basis.length) ? `${wRead.label_es || ""} · ${wRead.basis.join(" · ")}` : "Conecta Oura/Garmin o registra sueño y HRV";
        const wProtTxt = `${fmtNum(wToday.protein_g, "g")} / ${fmtNum(wProf.protein_target_g, "g")}`;
        const wCarbTxt = `${fmtNum(wToday.carbs_g, "g")} / ${fmtNum(wProf.carbs_target_g, "g")}`;
        const wCalmSub = `Quiet/Med ${fmtNum(wToday.quiet_meditation_min, "m")} · Leer ${fmtNum(wToday.read_min, "m")} · Relax ${fmtNum(wToday.relax_min, "m")}`;
        const remKindLbl = { supplement: "💊 Suplemento", training: "🏋️ Entreno", quiet_time: "🤫 Quiet Time", meditation: "🧘 Meditación", read: "📖 Lectura", relax: "🛋️ Relax", sleep: "🌙 Sueño" };
        const sportIcon = (s) => {
          const map = { Bike: "🚴 Ciclismo", Run: "🏃 Running", Swim: "🏊 Natación", Strength: "🏋️ Fuerza", Triathlon: "🏅 Triatlón", Mobility: "🧘 Movilidad", "Walk/Hike": "🥾 Caminata", Rest: "🛋️ Descanso" };
          return map[s] || `⚡ ${s || "Entreno"}`;
        };
        const fmtDur = (m) => {
          if (m == null || m === "") return "";
          const n = Math.round(Number(m));
          if (!n) return "";
          return n >= 60 ? `${Math.floor(n / 60)}h ${n % 60 ? (n % 60) + "m" : ""}`.trim() : `${n} min`;
        };
        const todayPlanStr = trToday.length
          ? trToday.map((w) => `${sportIcon(w.sport).split(" ")[0]} ${w.title}${w.planned_duration_min ? " (" + fmtDur(w.planned_duration_min) + ")" : ""}`).join(" · ")
          : "Sin sesión hoy";
        const todayPlanSub = trToday.length
          ? trToday.map((w) => `${w.status === "completed" ? "✅ Cumplido" : "📅 Planificado"}${w.planned_tss ? " · " + Math.round(w.planned_tss) + " TSS" : ""}`).join(" · ")
          : "Sincroniza TrainingPeaks iCal/CSV o agrega abajo";
        const compPctStr = trSum.compliance_pct != null ? `${trSum.compliance_pct}%` : "N/D";
        const sportsBkKeys = Object.keys(trSum.sports_breakdown || {});
        const sportsBkStr = sportsBkKeys.length
          ? sportsBkKeys.map((k) => `${sportIcon(k).split(" ")[0]} ${k}: ${trSum.sports_breakdown[k]}`).join(" · ")
          : "Sin sesiones 7d";
        const coachBorder = tr.decision_band === "green" ? "var(--ok)" : (tr.decision_band === "caution" ? "#dc2626" : "var(--acc)");

        host.innerHTML = `
          <div class="lj-focus-shell">
            <div style="display:flex;justify-content:space-between;align-items:flex-start;gap:12px;flex-wrap:wrap;margin-bottom:10px">
              <div>
                <h2 style="margin:0;font-size:20px;font-weight:900;color:var(--txt)">🏡 Vida Privada del CEO · Entrenamiento (Garmin + TrainingPeaks), Salud &amp; Asuntos Personales</h2>
                <div class="muted" style="font-size:12.5px;margin-top:3px">Tu centro personal 100% separado de las 5 empresas: entiende <b>qué entrenaste</b>, <b>qué tienes planificado</b>, tu <b>recuperación real (Sueño/HRV)</b>, nutrición y agenda privada.</div>
              </div>
              <div style="display:flex;gap:7px;flex-wrap:wrap">
                <a class="lj-mini-btn pri" href="/conectar#wellnessBaselines" target="_blank" style="text-decoration:none">🔌 Conectar Garmin / TrainingPeaks / Oura</a>
                <a class="lj-mini-btn" href="/api/calendar.ics?space=personal" target="_blank" style="text-decoration:none">🏡 Calendario .ics Personal</a>
                <button type="button" class="lj-mini-btn" onclick="ljSetWorkspaceView('home')">← Home</button>
              </div>
            </div>

            <!-- GUÍA CLARA DE 4 PILARES: QUÉ HACE VIDA PRIVADA POR JUAN -->
            <div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(225px,1fr));gap:10px;margin-bottom:4px">
              <div class="lj-subcard" style="padding:11px 13px;gap:4px;border-left:3px solid var(--acc)">
                <div style="font-size:12.5px;font-weight:900;color:var(--txt)">1️⃣ ⌚ Garmin + 📈 TrainingPeaks</div>
                <div class="muted" style="font-size:11.5px;line-height:1.42">Lee <b>lo que ya entrenaste</b> (horas, km, pulso, vatios, TSS) y <b>tu plan de hoy y los próximos 7 días</b> (series y notas del coach), midiendo tu <b>% de cumplimiento</b>.</div>
              </div>
              <div class="lj-subcard" style="padding:11px 13px;gap:4px;border-left:3px solid var(--ok)">
                <div style="font-size:12.5px;font-weight:900;color:var(--txt)">2️⃣ 🔋 Semáforo Readiness × Carga</div>
                <div class="muted" style="font-size:11.5px;line-height:1.42">Cruza tu <b>Sueño + HRV</b> contra el entrenamiento prescrito hoy para decirte si tienes <b>luz verde</b> para series fuertes o conviene bajar a Zona 2.</div>
              </div>
              <div class="lj-subcard" style="padding:11px 13px;gap:4px;border-left:3px solid #0284c7">
                <div style="font-size:12.5px;font-weight:900;color:var(--txt)">3️⃣ 🥩 Combustible, Suplementos &amp; Calma</div>
                <div class="muted" style="font-size:11.5px;line-height:1.42">Ajusta <b>carbohidratos y proteína</b> según la carga TSS del día, más checklist con hora para suplementos, meditación/quiet time y lectura.</div>
              </div>
              <div class="lj-subcard" style="padding:11px 13px;gap:4px;border-left:3px solid #7c3aed">
                <div style="font-size:12.5px;font-weight:900;color:var(--txt)">4️⃣ 🛡️ Protección de Agenda &amp; Familia</div>
                <div class="muted" style="font-size:11.5px;line-height:1.42">Guarda reglas privadas en memoria (ej. <i>«No agendar llamadas en mis bloques de ciclismo»</i>), tareas de casa/salud y contactos familiares/médicos VIP.</div>
              </div>
            </div>

            <!-- KPI TOP ROW -->
            <div class="lj-kpi-row">
              <div class="lj-kpi-box"><div class="k-lbl">🔋 Readiness (Sueño + HRV)</div><div class="k-val">${esc(wReadVal)}</div><div class="k-sub">${esc(wReadSub)}</div></div>
              <div class="lj-kpi-box"><div class="k-lbl">📅 Entrenamiento Hoy</div><div class="k-val" style="font-size:18px">${esc(todayPlanStr)}</div><div class="k-sub">${esc(todayPlanSub)}</div></div>
              <div class="lj-kpi-box"><div class="k-lbl">✅ Entrenado (7 Días)</div><div class="k-val">${trSum.completed_sessions || 0} ses · ${trSum.completed_hours || 0}h</div><div class="k-sub">${trSum.distance_km || 0} km · ${Math.round(trSum.tss_completed || 0)} TSS${trSum.avg_hr_bpm ? " · " + trSum.avg_hr_bpm + " bpm" : ""}</div></div>
              <div class="lj-kpi-box"><div class="k-lbl">🎯 Cumplimiento Plan vs. Hecho</div><div class="k-val">${esc(compPctStr)}</div><div class="k-sub">${esc(sportsBkStr)}</div></div>
            </div>

            <!-- CENTRO GARMIN + TRAININGPEAKS (HECHO VS PLANIFICADO) -->
            <div class="lj-subcard" style="display:flex;flex-direction:column;gap:11px;border-left:4px solid ${coachBorder}">
              <div style="display:flex;justify-content:space-between;align-items:flex-start;gap:10px;flex-wrap:wrap">
                <div>
                  <h4 style="margin:0;font-size:15px">🏃‍♂️ Centro de Entrenamiento CEO · Garmin Connect &amp; TrainingPeaks (Realizado vs. Planificado)</h4>
                  <div style="font-size:12.5px;color:var(--txt);margin-top:4px;font-weight:700">${esc(tr.coach_brief_es || "")}</div>
                </div>
                <div style="display:flex;gap:6px;flex-wrap:wrap;align-items:center">
                  <span class="lj-sem ${wr.trainingpeaks_connected ? "ok" : "warn"}">📈 TrainingPeaks: ${wr.trainingpeaks_connected ? "CONECTADO" : "PENDIENTE"}</span>
                  <span class="lj-sem ${wr.garmin_connected ? "ok" : "warn"}">⌚ Garmin: ${wr.garmin_connected ? "CONECTADO" : "PENDIENTE"}</span>
                  <span class="lj-sem ${wr.oura_connected ? "ok" : "warn"}">💍 Oura: ${wr.oura_connected ? "CONECTADO" : "OPCIONAL"}</span>
                </div>
              </div>

              <details class="lj-details-clean" ${(!wr.trainingpeaks_connected && !wr.garmin_connected) ? "open" : ""}>
                <summary>🔌 Conectar o Actualizar Garmin Connect + TrainingPeaks + Oura Aquí Mismo (Sin salir de esta pestaña)</summary>
                <div style="display:flex;flex-direction:column;gap:9px;margin-top:10px;font-size:12px">
                  <div style="color:var(--txt2);line-height:1.45">
                    • <b>Tip Puente Garmin ↔ TrainingPeaks:</b> Si tu reloj Garmin ya sube tus entrenos a TrainingPeaks, al conectar TrainingPeaks (enlace Calendar Sync + Workout Summary CSV) El Jefesito ve automáticamente <b>tus entrenos planificados por el coach y tus sesiones reales registradas por Garmin</b>.
                  </div>
                  <div style="display:flex;gap:7px;flex-wrap:wrap;align-items:center">
                    <b style="min-width:195px">📈 1. TrainingPeaks Plan en Vivo (iCal):</b>
                    <input id="ljVpTpIcalIn" class="lj-search-in" style="flex:1;min-width:230px" placeholder="Pega tu URL Calendar Sync (webcal://app.trainingpeaks.com/ical/…)">
                    <button type="button" class="lj-mini-btn pri" id="ljVpTpIcalBtn">🔄 Sincronizar Plan TP</button>
                    <a href="https://app.trainingpeaks.com" target="_blank" rel="noopener" class="lj-mini-btn" style="text-decoration:none">Abrir TrainingPeaks ↗</a>
                  </div>
                  <div style="display:flex;gap:10px;flex-wrap:wrap;align-items:center">
                    <div style="display:flex;gap:6px;align-items:center;flex-wrap:wrap">
                      <b>📈 2. TrainingPeaks CSV (Hechos + Plan):</b>
                      <input id="ljVpTpCsvIn" type="file" accept=".csv,text/csv" class="lj-search-in" style="max-width:220px;padding:4px">
                      <button type="button" class="lj-mini-btn pri" id="ljVpTpCsvBtn">Importar TP CSV</button>
                    </div>
                    <div style="display:flex;gap:6px;align-items:center;flex-wrap:wrap">
                      <b>⌚ 3. Garmin CSV (Activities.csv / Sueño):</b>
                      <input id="ljVpGarminCsvIn" type="file" accept=".csv,text/csv" class="lj-search-in" style="max-width:220px;padding:4px">
                      <button type="button" class="lj-mini-btn" id="ljVpGarminCsvBtn">Importar Garmin CSV</button>
                    </div>
                  </div>
                  <div id="ljVpSyncMsg" style="display:none;padding:7px 10px;border-radius:8px;background:var(--panel);border:1px solid var(--acc);font-weight:700"></div>
                </div>
              </details>

              <div class="lj-two-col">
                <div style="background:var(--panel);border:1px solid var(--hair);border-radius:12px;padding:12px 14px;display:flex;flex-direction:column;gap:8px">
                  <div style="display:flex;justify-content:space-between;align-items:center">
                    <b style="font-size:13px;color:var(--txt)">📅 Entrenamientos Planificados (Hoy y Próximos 7 Días · ${trUpcoming.length})</b>
                    <span class="muted" style="font-size:11px">TrainingPeaks / Plan</span>
                  </div>
                  ${trUpcoming.length ? trUpcoming.map((w) => `
                    <div class="lj-task-row" style="flex-direction:column;align-items:stretch;gap:4px">
                      <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap">
                        <div>
                          <span class="lj-time-chip">${esc(w.workout_date)}${w.start_time ? " · " + esc(w.start_time) : ""}</span>
                          <b style="font-size:12.5px;margin-left:6px">${esc(sportIcon(w.sport))} · ${esc(w.title)}</b>
                        </div>
                        <div style="display:flex;gap:5px;align-items:center">
                          ${w.planned_duration_min ? `<span class="lj-sem warn" style="font-size:9px">${esc(fmtDur(w.planned_duration_min))}</span>` : ""}
                          ${w.planned_tss ? `<span class="lj-sem ok" style="font-size:9px">${Math.round(w.planned_tss)} TSS</span>` : ""}
                          <button type="button" class="lj-mini-btn pri" style="padding:3px 8px;font-size:11px" data-trw-done="${esc(w.id)}" title="Marcar sesión como realizada">✓ Hecho</button>
                          <button type="button" class="lj-del-x" data-trw-del="${esc(w.id)}" title="Quitar">✕</button>
                        </div>
                      </div>
                      ${w.coach_notes ? `<div class="muted" style="font-size:11.5px;line-height:1.4;white-space:pre-line">${esc(String(w.coach_notes).slice(0, 220))}</div>` : ""}
                    </div>`).join("") : `<div class="muted" style="font-size:12px;line-height:1.45">Sin sesiones planificadas cargadas todavía (cero datos falsos). Pega arriba tu enlace <b>TrainingPeaks Calendar Sync</b>, sube tu CSV o planifica una sesión abajo.</div>`}
                </div>

                <div style="background:var(--panel);border:1px solid var(--hair);border-radius:12px;padding:12px 14px;display:flex;flex-direction:column;gap:8px">
                  <div style="display:flex;justify-content:space-between;align-items:center">
                    <b style="font-size:13px;color:var(--txt)">✅ Entrenamientos Realizados (${trCompleted.length})</b>
                    <span class="muted" style="font-size:11px">Garmin / TrainingPeaks</span>
                  </div>
                  ${trCompleted.length ? trCompleted.slice(0, 8).map((w) => {
                    const durDone = w.actual_duration_min || w.planned_duration_min;
                    const vsPlan = (w.actual_duration_min && w.planned_duration_min)
                      ? ` (${Math.round((w.actual_duration_min / w.planned_duration_min) * 100)}% del plan ${fmtDur(w.planned_duration_min)})`
                      : "";
                    const metrics = [
                      durDone ? fmtDur(durDone) + vsPlan : "",
                      w.distance_km ? `${w.distance_km} km` : "",
                      w.avg_hr_bpm ? `FC ${Math.round(w.avg_hr_bpm)} bpm` : "",
                      w.avg_power_w ? `${Math.round(w.avg_power_w)} W` : "",
                      (w.actual_tss || w.planned_tss) ? `${Math.round(w.actual_tss || w.planned_tss)} TSS` : "",
                    ].filter(Boolean).join(" · ");
                    return `
                    <div class="lj-task-row" style="justify-content:space-between;align-items:center;flex-wrap:wrap">
                      <div style="flex:1;min-width:190px">
                        <div style="font-size:12.5px;font-weight:800;color:var(--txt)">${esc(sportIcon(w.sport))} · ${esc(w.title)}</div>
                        <div class="muted" style="font-size:11px;margin-top:2px">${esc(w.workout_date)} · ${esc(metrics || "Completado")} · <span style="text-transform:uppercase">${esc(String(w.source || "manual").replace(/_/g, " "))}</span></div>
                      </div>
                      <button type="button" class="lj-del-x" data-trw-del="${esc(w.id)}" title="Eliminar registro">✕</button>
                    </div>`;
                  }).join("") : `<div class="muted" style="font-size:12px;line-height:1.45">Sin entrenamientos realizados importados aún. Sube <b>Activities.csv</b> de Garmin Connect, <b>Workout Summary.csv</b> de TrainingPeaks o registra uno abajo.</div>`}
                </div>
              </div>

              <div style="display:flex;gap:6px;flex-wrap:wrap;align-items:center;padding-top:6px;border-top:1px solid var(--hair)">
                <select id="ljTrwStatus" class="lj-search-in" style="width:132px">
                  <option value="planned">📅 Planificar</option>
                  <option value="completed">✅ Ya Realizado</option>
                </select>
                <select id="ljTrwSport" class="lj-search-in" style="width:132px">
                  <option value="Bike">🚴 Ciclismo</option>
                  <option value="Run">🏃 Running</option>
                  <option value="Swim">🏊 Natación</option>
                  <option value="Strength">🏋️ Fuerza / Gym</option>
                  <option value="Triathlon">🏅 Triatlón / Brick</option>
                  <option value="Mobility">🧘 Movilidad</option>
                </select>
                <input id="ljTrwDate" type="date" class="lj-search-in" style="width:136px" value="${esc(well.date || new Date().toISOString().slice(0, 10))}">
                <input id="ljTrwTitle" class="lj-search-in" style="flex:1;min-width:170px" placeholder="Sesión (ej. Fondo Zona 2 / Series 4x8m umbral)…">
                <input id="ljTrwMin" type="number" min="1" step="1" class="lj-search-in" style="width:92px" placeholder="Minutos">
                <input id="ljTrwKm" type="number" min="0" step="0.1" class="lj-search-in" style="width:85px" placeholder="Km">
                <input id="ljTrwTss" type="number" min="0" step="1" class="lj-search-in" style="width:82px" placeholder="TSS">
                <button type="button" class="lj-mini-btn pri" id="ljTrwAddBtn">+ Guardar Entreno</button>
              </div>
            </div>

            <div class="lj-subcard" style="margin-top:4px;display:flex;flex-direction:column;gap:10px">
              <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap">
                <div>
                  <h4 style="margin:0">🥩 Macros del Día, HRV, Sueño, Hábitos de Calma &amp; Suplementos (${esc(wProtTxt)} Prot · ${esc(wCarbTxt)} Carbs)</h4>
                  <div class="muted" style="font-size:11.5px;margin-top:2px">${well.has_baseline ? `Baselines activos (${esc((wProf.wearable_source || "manual").toUpperCase())}) · Meta Sueño ${esc(fmtNum(wProf.sleep_target_h, "h"))} · Quiet ${esc(fmtNum(wProf.quiet_time_target_min, "m"))} · Leer ${esc(fmtNum(wProf.read_target_min, "m"))} · Relax ${esc(fmtNum(wProf.relax_target_min, "m"))}` : "Configura tus metas base de Proteína, Carbs, HRV y Sueño en Conexiones para personalizar tu semáforo."}</div>
                </div>
                <a class="lj-mini-btn" href="/conectar#wellnessBaselines" target="_blank" style="text-decoration:none">⚙️ Editar Metas Base ↗</a>
              </div>
              <div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(115px,1fr));gap:6px">
                <input id="ljWlProt" type="number" step="1" min="0" class="lj-search-in" value="${wToday.protein_g ?? ""}" placeholder="Proteína (g)">
                <input id="ljWlCarb" type="number" step="1" min="0" class="lj-search-in" value="${wToday.carbs_g ?? ""}" placeholder="Carbs (g)">
                <input id="ljWlHrv" type="number" step="1" min="0" class="lj-search-in" value="${wToday.hrv_ms ?? ""}" placeholder="HRV (ms)">
                <input id="ljWlSleep" type="number" step="0.1" min="0" max="24" class="lj-search-in" value="${wToday.sleep_hours ?? ""}" placeholder="Sueño (h)">
                <input id="ljWlQuiet" type="number" step="1" min="0" class="lj-search-in" value="${wToday.quiet_meditation_min ?? ""}" placeholder="Quiet/Med (m)">
                <input id="ljWlRead" type="number" step="1" min="0" class="lj-search-in" value="${wToday.read_min ?? ""}" placeholder="Leer (m)">
                <input id="ljWlRelax" type="number" step="1" min="0" class="lj-search-in" value="${wToday.relax_min ?? ""}" placeholder="Relax (m)">
                <button type="button" class="lj-mini-btn pri" id="ljWlSaveBtn">Guardar Hoy</button>
              </div>
              <div style="display:flex;gap:6px;flex-wrap:wrap;align-items:center;padding-top:6px;border-top:1px solid var(--hair)">
                <select id="ljWlRemKind" class="lj-search-in" style="width:140px">
                  <option value="supplement">💊 Suplemento</option>
                  <option value="training">🏋️ Entrenamiento</option>
                  <option value="quiet_time">🤫 Quiet Time</option>
                  <option value="meditation">🧘 Meditación</option>
                  <option value="read">📖 Lectura</option>
                  <option value="relax">🛋️ Relax</option>
                  <option value="sleep">🌙 Sueño</option>
                </select>
                <input id="ljWlRemTitle" class="lj-search-in" style="flex:1;min-width:160px" placeholder="Ej. Magnesio + Creatina / Electrolitos pre-bici / Meditar 15 min…">
                <input id="ljWlRemTime" type="time" class="lj-search-in" style="width:105px" value="07:30">
                <button type="button" class="lj-mini-btn pri" id="ljWlRemAddBtn">+ Recordatorio</button>
              </div>
              <div style="display:flex;flex-direction:column;gap:6px">
                ${wRems.length ? wRems.map((r) => `
                  <div class="lj-task-row" style="align-items:center">
                    <button type="button" class="lj-check-btn ${r.done_today ? "done" : ""}" data-wl-rem-tog="${esc(r.id)}">${r.done_today ? "✓" : ""}</button>
                    <div style="flex:1;min-width:0">
                      <div style="font-size:12.5px;font-weight:700;color:var(--txt);${r.done_today ? "text-decoration:line-through;opacity:.6" : ""}">${esc(remKindLbl[r.kind] || r.kind)} · ${esc(r.title)}</div>
                      <div class="muted" style="font-size:11px">${r.time_hhmm ? esc(r.time_hhmm) + " · " : ""}${esc(r.days || "daily")}${r.dosage_or_notes ? " · " + esc(r.dosage_or_notes) : ""}</div>
                    </div>
                    <button type="button" class="lj-del-x" data-wl-rem-del="${esc(r.id)}" title="Eliminar">✕</button>
                  </div>`).join("") : `<div class="muted" style="font-size:12px">Sin recordatorios de suplementos, entreno o descanso aún. Agrégalos arriba.</div>`}
              </div>
            </div>

            <div class="lj-two-col" style="margin-top:12px">
              <div class="lj-subcard" style="display:flex;flex-direction:column;gap:10px">
                <h4 style="margin:0">🏡 Tareas de Vida Privada (Salud · Suplementos · Entreno · Familia)</h4>
                <div style="display:flex;gap:6px;flex-wrap:wrap">
                  <select id="ljOsPtCat" class="lj-search-in" style="width:130px">
                    <option value="health">🩺 Salud</option>
                    <option value="supplements">💊 Suplementos</option>
                    <option value="training">🏋️ Entreno</option>
                    <option value="recovery">🧘 Descanso</option>
                    <option value="family">👨‍👩‍👧 Familia</option>
                    <option value="home">🏠 Hogar</option>
                    <option value="finance">💳 Finanzas</option>
                    <option value="travel">✈️ Viajes</option>
                  </select>
                  <input id="ljOsPtTitle" class="lj-search-in" style="flex:1;min-width:160px" placeholder="Ej. Cita odontólogo jueves / regalo aniversario…">
                  <button type="button" class="lj-mini-btn pri" id="ljOsPtAddBtn">+ Guardar</button>
                </div>
                <div style="display:flex;flex-direction:column;gap:7px">
                  ${pTasks.length ? pTasks.map((t) => {
                    const isDone = t.status === "completed";
                    return `<div class="lj-task-row">
                      <button type="button" class="lj-check-btn ${isDone ? "done" : ""}" data-os-pt="${t.id}">${isDone ? "✓" : ""}</button>
                      <div style="flex:1;min-width:0">
                        <div style="font-size:13px;font-weight:700;color:var(--txt);${isDone ? "text-decoration:line-through;opacity:.6" : ""}">${esc(t.title)}</div>
                        <div class="muted" style="font-size:11px">${esc((t.category || "general").toUpperCase())} ${t.due_date ? "· " + esc(t.due_date) : ""}</div>
                      </div>
                    </div>`;
                  }).join("") : `<div class="muted" style="font-size:12px">Sin tareas privadas aún. Agrégalas arriba o di «Tarea personal: …» en CEO Copilot.</div>`}
                </div>

                <h4 style="margin:10px 0 0">👨‍👩‍👧 Contactos VIP &amp; Familia (Deduplicados)</h4>
                <div style="display:flex;gap:6px;flex-wrap:wrap">
                  <input id="ljOsPcName" class="lj-search-in" style="flex:1;min-width:130px" placeholder="Nombre (ej. Dra. Elena Ruiz)…">
                  <input id="ljOsPcRel" class="lj-search-in" style="width:110px" placeholder="Rol (doctor/familia)…">
                  <input id="ljOsPcPhone" class="lj-search-in" style="width:125px" placeholder="+1 305…">
                  <button type="button" class="lj-mini-btn pri" id="ljOsPcAddBtn">+ VIP</button>
                </div>
                <div style="display:flex;flex-direction:column;gap:6px">
                  ${pContacts.length ? pContacts.map((c) => `
                    <div class="lj-task-row" style="justify-content:space-between;align-items:center">
                      <div><b style="font-size:12.5px">${esc(c.name)}</b> <span class="lj-sem ok" style="font-size:9px">${esc((c.relationship || "VIP").toUpperCase())}</span><div class="muted" style="font-size:11px">${esc(c.phone || "")} ${c.email ? "· " + esc(c.email) : ""}</div></div>
                    </div>`).join("") : `<div class="muted" style="font-size:12px">Sin contactos VIP privados registrados.</div>`}
                </div>
              </div>

              <div class="lj-subcard" style="display:flex;flex-direction:column;gap:10px">
                <h4 style="margin:0">🧠 Memoria Ejecutiva Temporal (Estilo Dot / Mem0)</h4>
                <div style="display:flex;gap:6px;flex-wrap:wrap">
                  <select id="ljOsMemSpace" class="lj-search-in" style="width:115px">
                    <option value="personal">🏡 Personal</option>
                    <option value="business">🏢 Empresas</option>
                  </select>
                  <input id="ljOsMemTxt" class="lj-search-in" style="flex:1;min-width:170px" placeholder="Ej. Nunca agendar llamadas antes de las 9:00 AM…">
                  <button type="button" class="lj-mini-btn pri" id="ljOsMemAddBtn">+ Memorizar</button>
                </div>
                <div style="display:flex;flex-direction:column;gap:6px">
                  ${mems.length ? mems.map((m) => `
                    <div class="lj-task-row" style="align-items:center">
                      <span class="lj-sem ${m.space === "personal" ? "ok" : "warn"}" style="font-size:9px">${esc((m.space || "business").toUpperCase())}</span>
                      <div style="flex:1;min-width:0;font-size:12.5px;color:var(--txt)">${esc(m.content)}</div>
                      <button type="button" class="lj-del-x" data-os-mem-del="${esc(m.id)}" title="Olvidar">✕</button>
                    </div>`).join("") : `<div class="muted" style="font-size:12px">Sin recuerdos guardados aún.</div>`}
                </div>

                <h4 style="margin:10px 0 0">🌐 Automatización de Portales Web (Cola Mode C · browser-use)</h4>
                <div style="display:flex;gap:6px;flex-wrap:wrap">
                  <input id="ljOsBrwUrl" class="lj-search-in" style="width:180px" placeholder="https://portal.ejemplo.com">
                  <input id="ljOsBrwGoal" class="lj-search-in" style="flex:1;min-width:160px" placeholder="Objetivo (ej. Descargar factura mensual)…">
                  <button type="button" class="lj-mini-btn pri" id="ljOsBrwAddBtn">+ Encolar</button>
                </div>
                <div style="display:flex;flex-direction:column;gap:6px">
                  ${brw.length ? brw.map((b) => `
                    <div class="lj-task-row" style="align-items:center;flex-wrap:wrap">
                      <div style="flex:1;min-width:180px">
                        <div style="font-size:12.5px;font-weight:800;color:var(--txt)">${esc(b.portal_url)}</div>
                        <div class="muted" style="font-size:11.5px">${esc(b.goal)}</div>
                      </div>
                      <span class="lj-sem ${b.status === "approved" || b.status === "completed" ? "ok" : "warn"}" style="font-size:9px">${esc((b.status || "pending").toUpperCase())}</span>
                      ${b.status === "pending_approval" ? `<button type="button" class="lj-mini-btn pri" data-os-brw-act="approve" data-os-brw-id="${esc(b.id)}">✓ Aprobar</button>` : ""}
                      <button type="button" class="lj-del-x" data-os-brw-act="cancel" data-os-brw-id="${esc(b.id)}">✕</button>
                    </div>`).join("") : `<div class="muted" style="font-size:12px">Sin tareas de portal en cola.</div>`}
                </div>
              </div>
            </div>
          </div>
        `;

        const wlSaveBtn = document.getElementById("ljWlSaveBtn");
        const showVpMsg = (txt, ok = true) => {
          const mEl = document.getElementById("ljVpSyncMsg");
          if (!mEl) return;
          mEl.style.display = "block";
          mEl.style.borderColor = ok ? "var(--ok)" : "#dc2626";
          mEl.textContent = txt;
        };
        const tpIcalBtn = document.getElementById("ljVpTpIcalBtn");
        if (tpIcalBtn) {
          tpIcalBtn.onclick = () => {
            const url = (document.getElementById("ljVpTpIcalIn")?.value || "").trim();
            tpIcalBtn.disabled = true;
            showVpMsg("⏳ Sincronizando plan de entrenamiento desde TrainingPeaks…");
            fetch("/api/os/wellness/trainingpeaks_ical", {
              method: "POST",
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify({ ical_url: url, provider: "trainingpeaks" }),
            }).then((r) => r.json()).then((res) => {
              if (res && res.ok) renderPersonalLifePane(host);
              else showVpMsg("⚠️ " + ((res && res.error) || "Verifica el enlace webcal:// o .ics"), false);
            }).finally(() => { tpIcalBtn.disabled = false; });
          };
        }
        const tpCsvBtn = document.getElementById("ljVpTpCsvBtn");
        if (tpCsvBtn) {
          tpCsvBtn.onclick = async () => {
            const fi = document.getElementById("ljVpTpCsvIn");
            if (!fi || !fi.files || !fi.files[0]) { showVpMsg("⚠️ Selecciona tu CSV Workout Summary de TrainingPeaks.", false); return; }
            tpCsvBtn.disabled = true;
            const csv_text = await fi.files[0].text();
            fetch("/api/os/wellness/trainingpeaks_import", {
              method: "POST",
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify({ csv_text }),
            }).then((r) => r.json()).then((res) => {
              if (res && res.ok) renderPersonalLifePane(host);
              else showVpMsg("⚠️ " + ((res && res.error) || "CSV inválido"), false);
            }).finally(() => { tpCsvBtn.disabled = false; });
          };
        }
        const gmCsvBtn = document.getElementById("ljVpGarminCsvBtn");
        if (gmCsvBtn) {
          gmCsvBtn.onclick = async () => {
            const fi = document.getElementById("ljVpGarminCsvIn");
            if (!fi || !fi.files || !fi.files[0]) { showVpMsg("⚠️ Selecciona tu CSV de Garmin Connect (Activities.csv o Sueño/HRV).", false); return; }
            gmCsvBtn.disabled = true;
            const csv_text = await fi.files[0].text();
            fetch("/api/os/wellness/garmin_import", {
              method: "POST",
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify({ csv_text }),
            }).then((r) => r.json()).then((res) => {
              if (res && res.ok) renderPersonalLifePane(host);
              else showVpMsg("⚠️ " + ((res && res.error) || "CSV inválido"), false);
            }).finally(() => { gmCsvBtn.disabled = false; });
          };
        }
        const trwAddBtn = document.getElementById("ljTrwAddBtn");
        if (trwAddBtn) {
          trwAddBtn.onclick = () => {
            const status = document.getElementById("ljTrwStatus")?.value || "planned";
            const sport = document.getElementById("ljTrwSport")?.value || "Bike";
            const workout_date = document.getElementById("ljTrwDate")?.value || "";
            const title = (document.getElementById("ljTrwTitle")?.value || "").trim();
            const mins = (document.getElementById("ljTrwMin")?.value || "").trim();
            const km = (document.getElementById("ljTrwKm")?.value || "").trim();
            const tss = (document.getElementById("ljTrwTss")?.value || "").trim();
            if (!title) return;
            const payload = {
              action: "upsert",
              status,
              sport,
              workout_date,
              title,
              source: "manual",
              distance_km: km === "" ? null : Number(km),
            };
            if (status === "completed") {
              payload.actual_duration_min = mins === "" ? null : Number(mins);
              payload.actual_tss = tss === "" ? null : Number(tss);
            } else {
              payload.planned_duration_min = mins === "" ? null : Number(mins);
              payload.planned_tss = tss === "" ? null : Number(tss);
            }
            fetch("/api/os/wellness/training_workout", {
              method: "POST",
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify(payload),
            }).then(() => renderPersonalLifePane(host));
          };
        }
        host.querySelectorAll("[data-trw-done]").forEach((b) => {
          b.onclick = () => {
            fetch("/api/os/wellness/training_workout", {
              method: "POST",
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify({ action: "complete", id: b.dataset.trwDone }),
            }).then(() => renderPersonalLifePane(host));
          };
        });
        host.querySelectorAll("[data-trw-del]").forEach((b) => {
          b.onclick = () => {
            fetch("/api/os/wellness/training_workout", {
              method: "POST",
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify({ action: "delete", id: b.dataset.trwDel }),
            }).then(() => renderPersonalLifePane(host));
          };
        });
        if (wlSaveBtn) wlSaveBtn.onclick = () => {
          const numOrNull = (id) => { const v = (document.getElementById(id)?.value || "").trim(); return v === "" ? null : Number(v); };
          fetch("/api/os/wellness/log", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
              protein_g: numOrNull("ljWlProt"),
              carbs_g: numOrNull("ljWlCarb"),
              hrv_ms: numOrNull("ljWlHrv"),
              sleep_hours: numOrNull("ljWlSleep"),
              quiet_meditation_min: numOrNull("ljWlQuiet"),
              read_min: numOrNull("ljWlRead"),
              relax_min: numOrNull("ljWlRelax"),
            }),
          }).then(() => renderPersonalLifePane(host));
        };
        const wlRemAddBtn = document.getElementById("ljWlRemAddBtn");
        if (wlRemAddBtn) wlRemAddBtn.onclick = () => {
          const title = (document.getElementById("ljWlRemTitle")?.value || "").trim();
          const kind = document.getElementById("ljWlRemKind")?.value || "supplement";
          const time_hhmm = (document.getElementById("ljWlRemTime")?.value || "").trim();
          if (!title) return;
          fetch("/api/os/wellness/reminder", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ action: "add", kind, title, time_hhmm }),
          }).then(() => renderPersonalLifePane(host));
        };
        host.querySelectorAll("[data-wl-rem-tog]").forEach((b) => {
          b.onclick = () => {
            fetch("/api/os/wellness/reminder", {
              method: "POST",
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify({ action: "toggle_done", id: b.dataset.wlRemTog }),
            }).then(() => renderPersonalLifePane(host));
          };
        });
        host.querySelectorAll("[data-wl-rem-del]").forEach((b) => {
          b.onclick = () => {
            fetch("/api/os/wellness/reminder", {
              method: "POST",
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify({ action: "delete", id: b.dataset.wlRemDel }),
            }).then(() => renderPersonalLifePane(host));
          };
        });
        const ptBtn = document.getElementById("ljOsPtAddBtn");
        if (ptBtn) ptBtn.onclick = () => {
          const title = (document.getElementById("ljOsPtTitle").value || "").trim();
          const category = document.getElementById("ljOsPtCat").value;
          if (!title) return;
          fetch("/api/os/personal_task", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ action: "add", title, category }) })
            .then(() => { renderPersonalLifePane(host); refreshLivePaneBadges(); });
        };
        host.querySelectorAll("[data-os-pt]").forEach((b) => {
          b.onclick = () => {
            fetch("/api/os/personal_task", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ action: "toggle", id: Number(b.dataset.osPt) }) })
              .then(() => { renderPersonalLifePane(host); refreshLivePaneBadges(); });
          };
        });
        const pcBtn = document.getElementById("ljOsPcAddBtn");
        if (pcBtn) pcBtn.onclick = () => {
          const name = (document.getElementById("ljOsPcName").value || "").trim();
          const relationship = (document.getElementById("ljOsPcRel").value || "vip").trim();
          const phone = (document.getElementById("ljOsPcPhone").value || "").trim();
          if (!name) return;
          fetch("/api/os/personal_contact", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ name, relationship, phone }) })
            .then(() => { renderPersonalLifePane(host); refreshLivePaneBadges(); });
        };
        const memBtn = document.getElementById("ljOsMemAddBtn");
        if (memBtn) memBtn.onclick = () => {
          const content = (document.getElementById("ljOsMemTxt").value || "").trim();
          const space = document.getElementById("ljOsMemSpace").value;
          if (!content) return;
          fetch("/api/os/memory", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ action: "remember", content, space }) })
            .then(() => { renderPersonalLifePane(host); refreshLivePaneBadges(); });
        };
        host.querySelectorAll("[data-os-mem-del]").forEach((b) => {
          b.onclick = () => {
            fetch("/api/os/memory", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ action: "forget", id: b.dataset.osMemDel }) })
              .then(() => { renderPersonalLifePane(host); refreshLivePaneBadges(); });
          };
        });
        const brwBtn = document.getElementById("ljOsBrwAddBtn");
        if (brwBtn) brwBtn.onclick = () => {
          const portal_url = (document.getElementById("ljOsBrwUrl").value || "").trim();
          const goal = (document.getElementById("ljOsBrwGoal").value || "").trim();
          if (!portal_url || !goal) return;
          fetch("/api/os/browser_task", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ portal_url, goal, space: "business" }) })
            .then(() => { renderPersonalLifePane(host); refreshLivePaneBadges(); });
        };
        host.querySelectorAll("[data-os-brw-act]").forEach((b) => {
          b.onclick = () => {
            fetch("/api/os/browser_task", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ action: b.dataset.osBrwAct, id: b.dataset.osBrwId }) })
              .then(() => { renderPersonalLifePane(host); refreshLivePaneBadges(); });
          };
        });
      });
  }

  function renderConnectionsCenterPane(host) {
    const expectedView = "co:connections";
    host.innerHTML = `<div class="lj-focus-shell"><div class="muted">Verificando estado real de todas las conexiones e integraciones…</div></div>`;
    fetch("/api/connections/pending")
      .then((r) => r.json())
      .then((res) => {
        if (UI_STATE.activeView !== expectedView) return;
        const conns = (res && Array.isArray(res.connections)) ? res.connections : [];
        const cnt = (res && res.counts) || { total: conns.length, connected: 0, pending: 0, action_required: 0, pending_total: 0 };
        const pendingList = conns.filter((c) => c.status !== "connected");
        const connectedList = conns.filter((c) => c.status === "connected");

        const renderConnCard = (c) => {
          const isOk = c.status === "connected";
          const isCrit = c.status === "action_required";
          const semCls = isOk ? "ok" : (isCrit ? "crit" : "warn");
          const borderCol = isOk ? "var(--ok)" : (isCrit ? "var(--crit)" : "var(--warn)");
          const stepsHtml = (c.steps || []).map((st) => `<div style="font-size:12px;color:var(--txt2);line-height:1.45">${esc(st)}</div>`).join("");

          let inlineTools = "";
          if (c.action_type === "ical_save") {
            inlineTools = `
              <div style="display:flex;gap:6px;flex-wrap:wrap;margin-top:6px">
                <input id="ljConnIcalIn" class="lj-search-in" style="flex:1;min-width:220px" placeholder="Pega aquí la URL secreta iCal (https://calendar.google.com/calendar/ical/...)">
                <button type="button" class="lj-mini-btn pri" id="ljConnIcalSaveBtn">💾 Guardar iCal</button>
                <a href="${esc(c.link || "https://calendar.google.com/calendar/u/0/r/settings")}" target="_blank" rel="noopener" class="lj-mini-btn" style="text-decoration:none">🔗 Abrir Google Calendar</a>
              </div>`;
          } else if (c.action_type === "whatsapp_pair") {
            inlineTools = `
              <div style="display:flex;gap:6px;flex-wrap:wrap;margin-top:6px">
                <input id="ljConnWaPhoneIn" class="lj-search-in" style="width:165px" value="${esc(c.phone_default || "17866575441")}" placeholder="17866575441">
                <button type="button" class="lj-mini-btn pri" id="ljConnWaPairBtn">📲 Generar QR + Código 8 Letras</button>
                <button type="button" class="lj-mini-btn" id="ljConnWaGroupsBtn">👥 Ver &amp; Elegir Grupos</button>
                <a href="/conectar#whatsappGroupsSetup" target="_blank" rel="noopener" class="lj-mini-btn" style="text-decoration:none">🔗 Guía Completa (/conectar)</a>
              </div>
              <div id="ljConnWaPairOut" style="display:none;margin-top:6px;padding:10px 12px;border-radius:10px;background:var(--panel);border:1px solid var(--acc);font-size:12px"></div>
              <div id="ljConnWaGroupsBox" style="display:none;margin-top:6px;padding:10px 12px;border-radius:10px;background:var(--panel);border:1px solid var(--hair);font-size:12px"></div>`;
          } else if (c.action_type === "open_personal") {
            inlineTools = `
              <div style="display:flex;gap:6px;flex-wrap:wrap;margin-top:6px">
                <button type="button" class="lj-mini-btn pri" onclick="ljSetWorkspaceView('co:personal')">🏡 Abrir Vida Privada (Garmin + TrainingPeaks)</button>
                <a href="/conectar#wellnessBaselines" target="_blank" rel="noopener" class="lj-mini-btn" style="text-decoration:none">⚙️ Configurar en /conectar</a>
              </div>`;
          } else if (c.action_type === "hotmail_forward") {
            inlineTools = `
              <div style="display:flex;gap:6px;flex-wrap:wrap;margin-top:6px">
                <a href="${esc(c.link)}" target="_blank" rel="noopener" class="lj-mini-btn pri" style="text-decoration:none">🔗 Abrir Reenvío Outlook Web</a>
                <button type="button" class="lj-mini-btn" id="ljConnHotmailConfirmBtn">✓ Confirmar Reenvío Activo</button>
              </div>`;
          } else if (c.action_type === "ga4_copy") {
            const svcMail = c.service_email || "firebase-adminsdk-fbsvc@chatbot-bi-front-desk.iam.gserviceaccount.com";
            inlineTools = `
              <div style="display:flex;gap:6px;flex-wrap:wrap;margin-top:6px">
                <button type="button" class="lj-mini-btn pri" data-copy-ga4="${esc(svcMail)}">📋 Copiar Correo Lector</button>
                <a href="${esc(c.link || "https://analytics.google.com/")}" target="_blank" rel="noopener" class="lj-mini-btn" style="text-decoration:none">📊 Abrir Google Analytics</a>
                <button type="button" class="lj-mini-btn" id="ljConnTestGa4Btn">🔄 Probar GA4 #533522460</button>
              </div>`;
          } else if (c.action_type === "open_cameras") {
            inlineTools = `
              <div style="display:flex;gap:6px;flex-wrap:wrap;margin-top:6px">
                <button type="button" class="lj-mini-btn pri" onclick="ljSetWorkspaceView('co:cameras')">📹 Abrir Cámaras &amp; Subir Captura CV</button>
              </div>`;
          } else if (c.action_type === "open_computer") {
            inlineTools = `
              <div style="display:flex;gap:6px;flex-wrap:wrap;margin-top:6px">
                <button type="button" class="lj-mini-btn pri" onclick="ljSetWorkspaceView('co:computer')">💻 Abrir Dispositivos (Mac · Win · iPhone)</button>
              </div>`;
          }

          return `
            <div class="lj-subcard" style="border-left:4px solid ${borderCol};gap:8px">
              <div style="display:flex;justify-content:space-between;align-items:flex-start;gap:8px;flex-wrap:wrap">
                <div>
                  <div style="font-size:15px;font-weight:900;color:var(--txt)">${esc(c.name)}</div>
                  <div class="muted" style="font-size:11px">${esc(c.category || "")}</div>
                </div>
                <span class="lj-sem ${semCls}">${esc(c.status_label || c.status)}</span>
              </div>
              <div style="font-size:12.5px;color:var(--txt);line-height:1.42">${esc(c.summary || "")}</div>
              ${stepsHtml ? `<div style="background:var(--inset);border:1px solid var(--hair);border-radius:10px;padding:9px 11px;display:flex;flex-direction:column;gap:4px">${stepsHtml}</div>` : ""}
              ${inlineTools}
            </div>`;
        };

        host.innerHTML = `
          <div class="lj-focus-shell">
            <div class="lj-focus-head">
              <div>
                <h2 style="margin:0;font-size:19px;font-weight:900;color:var(--txt)">🔌 Centro de Conexiones Pendientes &amp; Confirmación</h2>
                <div class="muted" style="font-size:12px;margin-top:3px">Qué falta conectar, paso a paso, enlaces directos y formularios para dejar el sistema al 100%.</div>
              </div>
              <div style="display:flex;gap:7px;flex-wrap:wrap">
                <button type="button" class="lj-mini-btn pri" id="ljConnRefreshBtn">🔄 Verificar Conexiones</button>
                <a href="/conectar" target="_blank" class="lj-mini-btn" style="text-decoration:none">🔗 Portal /conectar</a>
                <button type="button" class="lj-mini-btn" onclick="ljSetWorkspaceView('home')">← Home</button>
              </div>
            </div>

            <div class="lj-mkpi-grid">
              <div class="lj-mkpi-card"><div class="lj-mkpi-top"><span>Total Integraciones</span></div><div class="lj-mkpi-val">${cnt.total ?? conns.length}</div><div class="lj-mkpi-sub">Monitoreadas en vivo</div></div>
              <div class="lj-mkpi-card"><div class="lj-mkpi-top"><span>🟢 Conectadas</span></div><div class="lj-mkpi-val" style="color:#15803d">${cnt.connected ?? connectedList.length}</div><div class="lj-mkpi-sub">Operando en producción</div></div>
              <div class="lj-mkpi-card"><div class="lj-mkpi-top"><span>🟡 Pendientes Confirmar</span></div><div class="lj-mkpi-val" style="color:#b45309">${cnt.pending ?? 0}</div><div class="lj-mkpi-sub">Pasos listos abajo</div></div>
              <div class="lj-mkpi-card"><div class="lj-mkpi-top"><span>🔴 Acción Requerida</span></div><div class="lj-mkpi-val" style="color:#b91c1c">${cnt.action_required ?? 0}</div><div class="lj-mkpi-sub">Requiere ajuste del usuario</div></div>
            </div>

            ${pendingList.length ? `
              <div class="lj-ext-sec-lbl">⏳ Pendientes por Conectar o Confirmar (${pendingList.length})</div>
              <div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%, 340px),1fr));gap:12px">
                ${pendingList.map(renderConnCard).join("")}
              </div>` : `<div class="lj-subcard" style="border-left:4px solid var(--ok)"><b>🟢 ¡100% Conectado!</b> Todas las integraciones están activas y verificadas.</div>`}

            <div class="lj-ext-sec-lbl" style="margin-top:6px">🟢 Conectadas &amp; Operando en Vivo (${connectedList.length})</div>
            <div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%, 300px),1fr));gap:10px">
              ${connectedList.map(renderConnCard).join("")}
            </div>
          </div>`;

        const refBtn = document.getElementById("ljConnRefreshBtn");
        if (refBtn) refBtn.onclick = () => { renderConnectionsCenterPane(host); refreshLivePaneBadges(); };

        const icalSaveBtn = document.getElementById("ljConnIcalSaveBtn");
        if (icalSaveBtn) {
          icalSaveBtn.onclick = () => {
            const url = ((document.getElementById("ljConnIcalIn") || {}).value || "").trim();
            if (!url) return;
            icalSaveBtn.disabled = true;
            icalSaveBtn.textContent = "Guardando…";
            fetch("/api/emails/providers/save", {
              method: "POST", headers: { "Content-Type": "application/json" },
              body: JSON.stringify({ provider: "gmail", calendar_ical_url: url }),
            }).then(() => { renderConnectionsCenterPane(host); refreshLivePaneBadges(); });
          };
        }

        const loadInlineWaGroups = () => {
          const gBox = document.getElementById("ljConnWaGroupsBox");
          if (!gBox) return;
          gBox.style.display = "block";
          fetch("/api/whatsapp/bridge_status")
            .then((r) => r.json())
            .then((d) => {
              const md = (d && d.multidevice_bridge) || {};
              const groups = md.groups_discovered || [];
              const wl = (d && d.watchlist) || [];
              const qVal = (document.getElementById("ljInlineWaFilter")?.value || "").toLowerCase();
              const compVal = document.getElementById("ljInlineWaComp")?.value || "all";
              const shown = groups.filter((g) => !qVal || String(g.name || g.chat_id || "").toLowerCase().includes(qVal));
              gBox.innerHTML = `
                <div style="display:flex;justify-content:space-between;align-items:center;gap:6px;flex-wrap:wrap;margin-bottom:8px">
                  <b>👥 Seleccionar Grupos de WhatsApp (${wl.length} activos · ${groups.length} detectados)</b>
                  <div style="display:flex;gap:5px;flex-wrap:wrap">
                    <input id="ljInlineWaFilter" class="lj-search-in" style="width:165px;padding:4px 8px;font-size:11.5px" value="${esc(qVal)}" placeholder="🔍 Filtrar grupo…">
                    <select id="ljInlineWaComp" class="lj-search-in" style="width:145px;padding:4px 8px;font-size:11.5px">
                      <option value="all" ${compVal === "all" ? "selected" : ""}>Todas / CEO</option>
                      <option value="unitec" ${compVal === "unitec" ? "selected" : ""}>UNITEC USA</option>
                      <option value="espacios" ${compVal === "espacios" ? "selected" : ""}>Espacios Imp.</option>
                      <option value="building" ${compVal === "building" ? "selected" : ""}>Building App</option>
                      <option value="saleinn" ${compVal === "saleinn" ? "selected" : ""}>Saleinn / Nexus</option>
                    </select>
                  </div>
                </div>
                ${shown.length ? `<div style="max-height:210px;overflow:auto;display:flex;flex-direction:column;gap:5px">` + shown.map((g) => `
                  <div style="display:flex;justify-content:space-between;align-items:center;gap:6px;padding:5px 8px;border-radius:8px;background:var(--inset);border:1px solid var(--hair)">
                    <div><b>👥 ${esc(g.name || g.chat_id)}</b> <span class="muted">(${g.participants_count || 0})</span></div>
                    <button type="button" class="lj-mini-btn ${g.already_monitored ? "" : "pri"}" data-wa-tog-id="${esc(g.chat_id)}" data-wa-tog-nm="${esc(g.name || "Grupo")}" data-wa-tog-on="${g.already_monitored ? "0" : "1"}">${g.already_monitored ? "✓ Monitoreando (Pausar)" : "+ Monitorear Grupo"}</button>
                  </div>`).join("") + `</div>`
                  : `<div class="muted" style="margin-bottom:6px">${md.connection === "connected" ? "Sin grupos con ese filtro." : "Vincula primero tu WhatsApp con el QR o código arriba para ver todos tus grupos aquí."}</div>`}
                <div style="display:flex;gap:5px;flex-wrap:wrap;margin-top:8px;padding-top:8px;border-top:1px solid var(--hair)">
                  <input id="ljInlineWaManId" class="lj-search-in" style="width:150px;padding:4px 8px;font-size:11.5px" placeholder="+1305… o ID grupo">
                  <input id="ljInlineWaManNm" class="lj-search-in" style="flex:1;min-width:130px;padding:4px 8px;font-size:11.5px" placeholder="Nombre del grupo o contacto">
                  <select id="ljInlineWaManKind" class="lj-search-in" style="width:105px;padding:4px 8px;font-size:11.5px">
                    <option value="group">👥 Grupo</option>
                    <option value="direct">👤 1:1</option>
                  </select>
                  <button type="button" class="lj-mini-btn pri" id="ljInlineWaManBtn">+ Agregar</button>
                </div>`;
              const fIn = document.getElementById("ljInlineWaFilter");
              if (fIn) fIn.oninput = () => loadInlineWaGroups();
              gBox.querySelectorAll("[data-wa-tog-id]").forEach((btn) => {
                btn.onclick = () => {
                  const chosenComp = document.getElementById("ljInlineWaComp")?.value || "all";
                  fetch("/api/whatsapp/watchlist", {
                    method: "POST",
                    headers: { "Content-Type": "application/json" },
                    body: JSON.stringify({
                      chat_id: btn.dataset.waTogId,
                      name: btn.dataset.waTogNm,
                      kind: "group",
                      company: chosenComp,
                      enabled: btn.dataset.waTogOn === "1",
                      auto_draft: true,
                      auto_task: true,
                    }),
                  }).then(() => loadInlineWaGroups());
                };
              });
              const mBtn = document.getElementById("ljInlineWaManBtn");
              if (mBtn) {
                mBtn.onclick = () => {
                  const raw = (document.getElementById("ljInlineWaManId")?.value || "").trim();
                  const nm = (document.getElementById("ljInlineWaManNm")?.value || "").trim() || raw;
                  const knd = document.getElementById("ljInlineWaManKind")?.value || "group";
                  const chosenComp = document.getElementById("ljInlineWaComp")?.value || "all";
                  if (!raw) return;
                  const cid = raw.includes("@") ? raw : (knd === "group" ? raw : raw.replace(/\D/g, "") + "@s.whatsapp.net");
                  fetch("/api/whatsapp/watchlist", {
                    method: "POST",
                    headers: { "Content-Type": "application/json" },
                    body: JSON.stringify({ chat_id: cid, name: nm, kind: knd, company: chosenComp, enabled: true, auto_draft: true, auto_task: true }),
                  }).then(() => loadInlineWaGroups());
                };
              }
            });
        };
        const waGrpBtn = document.getElementById("ljConnWaGroupsBtn");
        if (waGrpBtn) waGrpBtn.onclick = loadInlineWaGroups;

        const waBtn = document.getElementById("ljConnWaPairBtn");
        if (waBtn) {
          waBtn.onclick = () => {
            const phone = ((document.getElementById("ljConnWaPhoneIn") || {}).value || "17866575441").trim();
            const outBox = document.getElementById("ljConnWaPairOut");
            waBtn.disabled = true;
            if (outBox) {
              outBox.style.display = "block";
              outBox.textContent = "⏳ Generando QR y código de 8 letras nuevo en vivo (5–8 seg)…";
            }
            const renderWaOut = (d) => {
              if (!outBox || !d) return false;
              const md = d.multidevice_bridge || {};
              if (d.connection === "connected" || md.connection === "connected") {
                outBox.innerHTML = `<div style="color:#15803d;font-weight:800">✅ ¡WhatsApp Conectado! Abriendo selector de Grupos abajo…</div>`;
                loadInlineWaGroups();
                refreshLivePaneBadges();
                return true;
              }
              const pCode = d.pairing_code || md.pairing_code;
              const qrUrl = d.qr_data_url || md.qr_data_url;
              if (pCode || qrUrl) {
                outBox.innerHTML = `
                  <div style="display:flex;gap:14px;align-items:center;flex-wrap:wrap">
                    ${qrUrl ? `<img src="${esc(qrUrl)}" alt="QR WhatsApp" style="width:142px;height:142px;border-radius:8px;background:#fff;padding:4px;border:1px solid var(--hair)">` : ""}
                    <div style="flex:1;min-width:200px">
                      <div style="font-weight:800">📲 Escanea el QR o usa el código de 8 letras:</div>
                      <div style="font-size:23px;font-weight:900;letter-spacing:2px;color:#15803d;margin:3px 0">${esc(pCode || "Generando código…")}</div>
                      <div class="muted" style="font-weight:600;font-size:11px">iPhone: WhatsApp → Configuración → Dispositivos vinculados → Vincular un dispositivo. Al conectar se abrirá la lista de Grupos automáticamente.</div>
                    </div>
                  </div>`;
                return true;
              }
              return false;
            };
            fetch("/api/whatsapp/request_pairing", {
              method: "POST", headers: { "Content-Type": "application/json" },
              body: JSON.stringify({ phone }),
            })
              .then((r) => r.json())
              .then((d) => {
                renderWaOut(d);
                if (window._ljInlineWaPoll) clearInterval(window._ljInlineWaPoll);
                let ticks = 0;
                window._ljInlineWaPoll = setInterval(() => {
                  ticks += 1;
                  fetch("/api/whatsapp/bridge_status").then((r) => r.json()).then((d2) => {
                    renderWaOut(d2);
                    const md2 = (d2 && d2.multidevice_bridge) || {};
                    if (md2.connection === "connected" || ticks >= 30) {
                      clearInterval(window._ljInlineWaPoll);
                      window._ljInlineWaPoll = null;
                    }
                  }).catch(() => {});
                }, 3000);
              })
              .finally(() => { waBtn.disabled = false; });
          };
        }

        const hmBtn = document.getElementById("ljConnHotmailConfirmBtn");
        if (hmBtn) {
          hmBtn.onclick = () => {
            hmBtn.disabled = true;
            hmBtn.textContent = "Guardando…";
            Promise.all([
              fetch("/api/emails/providers/save", {
                method: "POST", headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ provider: "hotmail", forwarding_to_gmail: true }),
              }),
              fetch("/api/audit/log_read", {
                method: "POST", headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ action: "confirm_hotmail_forwarding", title: "Hotmail: CEO confirmó reenvío automático hacia Gmail", channel: "connections" }),
              }),
            ]).then(() => {
              renderConnectionsCenterPane(host);
              refreshLivePaneBadges();
            });
          };
        }

        host.querySelectorAll("[data-copy-ga4]").forEach((btn) => {
          btn.onclick = () => {
            const em = btn.dataset.copyGa4 || "";
            if (navigator.clipboard) navigator.clipboard.writeText(em).catch(() => {});
            btn.textContent = "✓ Correo Copiado";
          };
        });
        const ga4TestBtn = document.getElementById("ljConnTestGa4Btn");
        if (ga4TestBtn) {
          ga4TestBtn.onclick = () => {
            ga4TestBtn.disabled = true;
            ga4TestBtn.textContent = "Probando…";
            fetch("/api/ceo/live_onboarding_save", {
              method: "POST", headers: { "Content-Type": "application/json" },
              body: JSON.stringify({ section: "ga4" }),
            }).then(() => { renderConnectionsCenterPane(host); refreshLivePaneBadges(); });
          };
        }
      });
  }

  function renderMasterAuditPane(host, catFilter = "all", queryStr = "") {
    const expectedView = "co:audit";
    host.innerHTML = `<div class="lj-focus-shell"><div class="muted">Cargando Auditoría Total (aprobados, cerrados, enviados, llamadas, lecturas y cambios)…</div></div>`;
    fetch(`/api/audit/ledger?category=${encodeURIComponent(catFilter)}&q=${encodeURIComponent(queryStr)}&limit=150`)
      .then((r) => r.json())
      .then((res) => {
        if (UI_STATE.activeView !== expectedView) return;
        const events = (res && Array.isArray(res.events)) ? res.events : [];
        const cnt = (res && res.counts) || { total: 0, approved_closed: 0, sent: 0, call: 0, change: 0, read: 0, reply: 0, computer: 0, connection: 0 };

        const cats = [
          { id: "all", lbl: `Todos (${cnt.total || 0})` },
          { id: "approved_closed", lbl: `✅ Aprobados/Cerrados (${cnt.approved_closed || 0})` },
          { id: "sent", lbl: `📤 Enviados (${cnt.sent || 0})` },
          { id: "call", lbl: `📞 Llamadas (${cnt.call || 0})` },
          { id: "reply", lbl: `💬 Respuestas (${cnt.reply || 0})` },
          { id: "change", lbl: `✏️ Cambios (${cnt.change || 0})` },
          { id: "read", lbl: `👁️ Lecturas (${cnt.read || 0})` },
          { id: "computer", lbl: `💻 Mi PC (${cnt.computer || 0})` },
          { id: "connection", lbl: `🔌 Conexiones (${cnt.connection || 0})` },
        ];

        const catBadge = (cat) => {
          const map = {
            approved_closed: ["ok", "✅ APROBADO / CERRADO"],
            sent: ["ok", "📤 ENVIADO"],
            call: ["warn", "📞 LLAMADA"],
            reply: ["ok", "💬 RESPUESTA"],
            change: ["warn", "✏️ CAMBIO"],
            read: ["ok", "👁️ LEÍDO"],
            computer: ["warn", "💻 MI PC"],
            connection: ["ok", "🔌 CONEXIÓN"],
          };
          const [cls, lbl] = map[cat] || ["ok", String(cat || "LOG").toUpperCase()];
          return `<span class="lj-sem ${cls}" style="font-size:9px">${lbl}</span>`;
        };

        host.innerHTML = `
          <div class="lj-focus-shell">
            <div class="lj-focus-head">
              <div>
                <h2 style="margin:0;font-size:19px;font-weight:900;color:var(--txt)">📋 Auditoría Total · Registro de Todo Lo Ocurrido</h2>
                <div class="muted" style="font-size:12px;margin-top:3px">Cada tarea aprobada/cerrada en Nota Amarilla, cambio, lectura, envío, texto, correo, llamada y comando PC queda guardado aquí para revisar o restaurar.</div>
              </div>
              <div style="display:flex;gap:7px;flex-wrap:wrap">
                <button type="button" class="lj-mini-btn pri" id="ljAuditRefreshBtn">🔄 Actualizar</button>
                <button type="button" class="lj-mini-btn" style="background:#fef08a;color:#422006;border-color:#ca8a04;font-weight:800" onclick="window.LJYellowNote && window.LJYellowNote.openForTask()">📒 Abrir Nota Amarilla</button>
                <button type="button" class="lj-mini-btn" onclick="ljSetWorkspaceView('home')">← Home</button>
              </div>
            </div>

            <div class="lj-mkpi-grid">
              <div class="lj-mkpi-card"><div class="lj-mkpi-top"><span>Total Transacciones</span></div><div class="lj-mkpi-val">${cnt.total || 0}</div><div class="lj-mkpi-sub">Historial persistente SQLite</div></div>
              <div class="lj-mkpi-card"><div class="lj-mkpi-top"><span>✅ Aprobados / Cerrados</span></div><div class="lj-mkpi-val" style="color:#15803d">${cnt.approved_closed || 0}</div><div class="lj-mkpi-sub">Restaurables en 1 clic si hubo error</div></div>
              <div class="lj-mkpi-card"><div class="lj-mkpi-top"><span>📤 Enviados &amp; Llamadas</span></div><div class="lj-mkpi-val">${(cnt.sent || 0) + (cnt.call || 0)}</div><div class="lj-mkpi-sub">${cnt.sent || 0} envíos · ${cnt.call || 0} llamadas · ${cnt.reply || 0} resp.</div></div>
              <div class="lj-mkpi-card"><div class="lj-mkpi-top"><span>👁️ Lecturas &amp; Cambios</span></div><div class="lj-mkpi-val">${(cnt.read || 0) + (cnt.change || 0)}</div><div class="lj-mkpi-sub">${cnt.read || 0} lecturas · ${cnt.change || 0} ediciones</div></div>
            </div>

            <div class="lj-subcard">
              <div style="display:flex;gap:8px;flex-wrap:wrap;align-items:center">
                <input id="ljAuditSearchIn" class="lj-search-in" style="flex:1;min-width:220px" value="${esc(queryStr)}" placeholder="🔍 Buscar por contacto, tarea, acción, canal o detalle…">
                <button type="button" class="lj-mini-btn pri" id="ljAuditSearchBtn">Buscar</button>
              </div>
              <div class="lj-filter-row" style="margin-top:4px">
                ${cats.map((c) => `<button type="button" class="lj-fpill ${catFilter === c.id ? "active" : ""}" data-audcat="${esc(c.id)}">${esc(c.lbl)}</button>`).join("")}
              </div>
              <div style="display:flex;flex-direction:column;gap:7px;margin-top:6px">
                ${events.length ? events.map((ev) => {
                  const canRestore = ev.category === "approved_closed" && !ev.undone && (ev.entity_type === "yellow_note_item" || ev.entity_type === "yellow_note_task");
                  return `
                    <div class="lj-task-row" style="align-items:center;flex-wrap:wrap;justify-content:space-between">
                      <div style="flex:1;min-width:240px">
                        <div style="display:flex;align-items:center;gap:7px;flex-wrap:wrap;margin-bottom:3px">
                          ${catBadge(ev.category)}
                          <span class="lj-cam-code">${esc(ev.channel || "web")}</span>
                          <span class="muted" style="font-size:11px">${esc(ev.time_str || "")} · Actor: <b>${esc(ev.actor || "CEO")}</b></span>
                          ${ev.undone ? `<span class="lj-sem warn" style="font-size:9px">RESTAURADO</span>` : ""}
                        </div>
                        <div style="font-size:13px;font-weight:800;color:var(--txt)">${esc(ev.title)}</div>
                        ${ev.detail ? `<div style="font-size:11.5px;color:var(--txt2);margin-top:2px">${esc(ev.detail)}</div>` : ""}
                      </div>
                      ${canRestore ? `<button type="button" class="lj-mini-btn pri" data-aud-restore="${esc(ev.event_id)}">↩ Restaurar a Nota Amarilla</button>` : ""}
                    </div>`;
                }).join("") : `<div class="muted" style="padding:14px;font-size:12.5px">No hay registros en esta categoría todavía. Cada lectura, envío, llamada, cambio y cierre se guardará aquí automáticamente.</div>`}
              </div>
            </div>
          </div>`;

        const refBtn = document.getElementById("ljAuditRefreshBtn");
        if (refBtn) refBtn.onclick = () => renderMasterAuditPane(host, catFilter, queryStr);
        const sBtn = document.getElementById("ljAuditSearchBtn");
        const sIn = document.getElementById("ljAuditSearchIn");
        if (sBtn && sIn) sBtn.onclick = () => renderMasterAuditPane(host, catFilter, sIn.value.trim());
        if (sIn) sIn.onkeydown = (e) => { if (e.key === "Enter") { e.preventDefault(); renderMasterAuditPane(host, catFilter, sIn.value.trim()); } };
        host.querySelectorAll("[data-audcat]").forEach((b) => {
          b.onclick = () => renderMasterAuditPane(host, b.dataset.audcat, (document.getElementById("ljAuditSearchIn") || {}).value || "");
        });
        host.querySelectorAll("[data-aud-restore]").forEach((b) => {
          b.onclick = () => {
            b.disabled = true;
            fetch("/api/audit/restore", {
              method: "POST", headers: { "Content-Type": "application/json" },
              body: JSON.stringify({ event_id: b.dataset.audRestore }),
            })
              .then((r) => r.json())
              .then(() => {
                if (window.LJYellowNote && typeof window.LJYellowNote.refresh === "function") window.LJYellowNote.refresh(true);
                refreshLivePaneBadges();
                renderMasterAuditPane(host, catFilter, queryStr);
              });
          };
        });
      });
  }

  function renderDevicesControlPane(host) {
    const expectedView = "co:computer";
    host.innerHTML = `<div class="lj-focus-shell"><div class="muted">Cargando Dispositivos CEO (Windows · Mac/Freefall · Apple iPhone · Smoke Test)…</div></div>`;
    fetch("/api/computer/overview?screenshots=1")
      .then((r) => r.json())
      .then((ov) => {
        if (UI_STATE.activeView !== expectedView) return;
        const machines = (ov && ov.machines) || [];
        const cmds = (ov && ov.commands) || [];
        const cnt = (ov && ov.counts) || {};
        const badgeEl = document.getElementById("wtBadgeComputer");
        if (badgeEl) badgeEl.textContent = `${cnt.machines_online || 0}/${machines.length || 0}`;

        const osBadge = (m) => {
          const pf = m.platform_family || "unknown";
          if (pf === "iphone") return `<span class="lj-sem ok">📱 Apple iPhone · Shortcuts</span>`;
          if (pf === "macos") return m.freefall_ready ? `<span class="lj-sem ok">🍎 Mac · Freefall Listo</span>` : `<span class="lj-sem warn">🍎 Mac · python3 / AppleScript</span>`;
          if (pf === "windows") return `<span class="lj-sem ok">🪟 Windows · PowerShell UIA</span>`;
          return `<span class="lj-sem ok">🐧 Linux · xdotool</span>`;
        };

        const machHtml = machines.length ? `
          <div class="lj-dev-grid">
            ${machines.map((m) => {
              const mx = m.metrics || {};
              const caps = (mx && mx.capabilities) || {};
              const diskTxt = mx.disk_free_gb != null ? `${mx.disk_free_gb} GB libres de ${mx.disk_total_gb || "?"} GB` : (m.platform_family === "iphone" ? "Webhook Atajos Apple activo" : "Esperando métricas");
              const ramTxt = mx.ram_used_pct != null ? ` · RAM ${mx.ram_used_pct}%` : "";
              const ffNote = caps.freefall_cli ? " · <span class='lj-hi-ok'>Freefall CLI OK</span>" : (m.platform_family === "macos" ? " · AppleScript Fallback" : "");
              return `
                <div class="lj-subcard" style="border-left:4px solid ${m.online ? "var(--ok)" : "var(--warn)"}">
                  <div style="display:flex;justify-content:space-between;align-items:flex-start;gap:8px;flex-wrap:wrap">
                    <div>
                      <div style="font-size:15px;font-weight:800;color:var(--txt)">${esc(m.label || m.hostname || m.machine_id)}</div>
                      <div style="font-size:11px;color:var(--txt2);margin-top:2px">${esc(m.os_platform || "")} · <code class="lj-kbd">${esc(m.machine_id)}</code></div>
                    </div>
                    <div style="display:flex;gap:5px;flex-wrap:wrap;align-items:center">
                      ${osBadge(m)}
                      <span class="lj-sem ${m.online ? "ok" : "warn"}">${m.online ? "🟢 ONLINE" : "🟡 OFFLINE"}</span>
                    </div>
                  </div>
                  <div style="font-size:12px;color:var(--txt2)">
                    <strong class="lj-b">Telemetría:</strong> ${esc(diskTxt)}${esc(ramTxt)}${ffNote}
                  </div>
                  <div style="display:flex;gap:6px;flex-wrap:wrap">
                    <button type="button" class="lj-mini-btn" data-pc-quick="system_status" data-pc-mid="${esc(m.machine_id)}">❤️ Salud</button>
                    <button type="button" class="lj-mini-btn" data-pc-quick="take_screenshot" data-pc-mid="${esc(m.machine_id)}">📸 Captura</button>
                    <button type="button" class="lj-mini-btn" data-pc-quick="open_excel" data-pc-mid="${esc(m.machine_id)}">📊 Excel</button>
                    <button type="button" class="lj-mini-btn" data-pc-quick="dry_run_ui" data-pc-mid="${esc(m.machine_id)}">🧪 Dry-Run UI</button>
                    <button type="button" class="lj-mini-btn" data-pc-quick="lock_screen" data-pc-mid="${esc(m.machine_id)}">🔒 Bloquear</button>
                    <button type="button" class="lj-mini-btn" style="color:var(--crit);border-color:rgba(185,28,28,.35)" data-pc-unpair="${esc(m.machine_id)}">✕ Quitar</button>
                  </div>
                </div>`;
            }).join("")}
          </div>` : `<div class="lj-subcard" style="border-left:4px solid var(--warn)"><div><strong class="lj-b">Sin dispositivos vinculados aún.</strong> Usa las tarjetas de arriba para conectar tu <span class="lj-hi">Windows</span>, <span class="lj-hi">Mac (Freefall / python3)</span> o <span class="lj-hi">Apple iPhone (Atajos)</span> en 1 minuto.</div></div>`;

        const cmdsHtml = cmds.length ? cmds.map((c) => {
          const isPend = c.status === "pending_approval";
          const isOk = c.status === "completed";
          const stCls = isOk ? "ok" : (isPend ? "warn" : (c.status === "failed" ? "crit" : "ok"));
          return `
            <div class="lj-subcard" style="padding:12px 14px;gap:6px">
              <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap">
                <div>
                  <strong class="lj-b" style="font-size:13.5px">${esc(c.title || c.action_type)}</strong>
                  <span class="lj-kbd" style="margin-left:6px">${esc(c.cmd_id)}</span>
                  <span class="muted" style="font-size:11px;margin-left:6px">→ ${esc(c.machine_id)}</span>
                </div>
                <span class="lj-sem ${stCls}">${esc(c.status)}</span>
              </div>
              ${c.instruction ? `<div style="font-size:12px;color:var(--txt2)">Orden: ${esc(c.instruction)}</div>` : ""}
              ${c.output_text ? `<div style="font-size:12px;color:var(--txt);background:var(--panel);border:1px solid var(--hair);border-radius:8px;padding:7px 9px;white-space:pre-wrap">${esc(c.output_text)}</div>` : ""}
              ${c.has_screenshot && c.screenshot_b64 ? `<img src="data:image/png;base64,${esc(c.screenshot_b64)}" alt="Captura" style="max-width:480px;width:100%;border-radius:10px;border:1px solid var(--hair);margin-top:4px">` : ""}
              ${isPend ? `
                <div style="display:flex;gap:6px;flex-wrap:wrap;margin-top:4px">
                  <button type="button" class="lj-mini-btn pri" data-pc-decide="approve" data-pc-cid="${esc(c.cmd_id)}">✅ Aprobar y Ejecutar (Mode C)</button>
                  <button type="button" class="lj-mini-btn" style="color:var(--crit)" data-pc-decide="cancel" data-pc-cid="${esc(c.cmd_id)}">✕ Cancelar</button>
                </div>` : ""}
            </div>`;
        }).join("") : `<div class="muted" style="font-size:12px">No hay órdenes recientes registradas. Prueba el Smoke Test o envía un comando arriba.</div>`;

        const winCount = machines.filter((m) => m.platform_family === "windows").length;
        const macCount = machines.filter((m) => m.platform_family === "macos").length;
        const iosCount = machines.filter((m) => m.platform_family === "iphone").length;

        host.innerHTML = `
          <div class="lj-focus-shell">
            <div class="lj-focus-head">
              <div>
                <h2 style="margin:0;font-size:20px;font-weight:800;letter-spacing:-0.02em;color:var(--txt)">💻 Dispositivos del CEO · Windows · Mac (Freefall) · Apple iPhone</h2>
                <div style="font-size:12.5px;color:var(--txt2);margin-top:3px">Control remoto unificado sin puertos abiertos, <span class="lj-hi">aprobación Mode C</span>, freno de emergencia instantáneo y <span class="lj-hi-ok">Smoke Test (Dry-Run)</span>.</div>
              </div>
              <div style="display:flex;gap:7px;flex-wrap:wrap">
                <button type="button" class="lj-mini-btn pri" id="ljDevSmokeBtn">🧪 Correr Smoke Test (Dry-Run)</button>
                <button type="button" class="lj-mini-btn" style="border-color:rgba(185,28,28,.45);color:var(--crit)" id="ljDevEstopBtn">🛑 Freno de Emergencia</button>
                <button type="button" class="lj-mini-btn" id="ljDevRefreshBtn">↻ Actualizar</button>
                <button type="button" class="lj-mini-btn" onclick="ljSetWorkspaceView('home')">← Home</button>
              </div>
            </div>

            <div class="lj-mkpi-grid">
              <div class="lj-mkpi-card"><div class="lj-mkpi-top"><span>Dispositivos Online</span></div><div class="lj-mkpi-val" style="color:var(--ok)">${cnt.machines_online || 0} / ${machines.length || 0}</div><div class="lj-mkpi-sub"><span class="lj-hi">Win ${winCount}</span> · <span class="lj-hi">Mac ${macCount}</span> · <span class="lj-hi">iPhone ${iosCount}</span></div></div>
              <div class="lj-mkpi-card"><div class="lj-mkpi-top"><span>Aprobación Mode C</span></div><div class="lj-mkpi-val" style="color:var(--warn)">${cnt.pending_approval || 0}</div><div class="lj-mkpi-sub">UI/Shell bloqueado hasta clic del CEO</div></div>
              <div class="lj-mkpi-card"><div class="lj-mkpi-top"><span>En Cola / Corriendo</span></div><div class="lj-mkpi-val">${cnt.queued_or_running || 0}</div><div class="lj-mkpi-sub">Polling HTTPS seguro sin puertos</div></div>
              <div class="lj-mkpi-card"><div class="lj-mkpi-top"><span>Failsafe Multi-OS</span></div><div class="lj-mkpi-val" style="font-size:19px">Freefall + iOS</div><div class="lj-mkpi-sub">Dry-Run sin riesgo + Atajos Apple</div></div>
            </div>

            <div id="ljDevSmokeOut" class="lj-subcard" style="display:none;border-left:4px solid var(--acc)"></div>

            <div class="lj-subcard">
              <h4>⚡ Enviar Orden por Texto o Automatización UI (Windows · Mac/Freefall · iPhone)</h4>
              <div style="display:flex;gap:8px;flex-wrap:wrap">
                <input id="ljDevCmdInput" class="lj-search-in" style="flex:1;min-width:220px" placeholder="Ej: «Toma captura de mi Mac», «Simula dry-run en Freefall abrir Calendario», «Abre Excel en mi Windows»…">
                <select id="ljDevTargetApp" class="lj-search-in" style="width:170px" title="App objetivo para Freefall">
                  <option value="">App: Automática</option>
                  <option value="Calendar">App: Calendario</option>
                  <option value="Microsoft Excel">App: Excel</option>
                  <option value="Google Chrome">App: Chrome</option>
                  <option value="Safari">App: Safari</option>
                  <option value="WhatsApp">App: WhatsApp</option>
                  <option value="Hik-Connect">App: Hik-Connect</option>
                  <option value="Notes">App: Notas</option>
                </select>
                <label style="display:inline-flex;align-items:center;gap:5px;font-size:12px;color:var(--txt2);padding:0 4px">
                  <input type="checkbox" id="ljDevBgMode"> 2º Plano
                </label>
                <button type="button" class="lj-mini-btn pri" id="ljDevCmdSendBtn">▶ Ejecutar Orden</button>
              </div>
              <div id="ljDevCmdFeedback" style="display:none;font-size:12px;padding:7px 10px;border-radius:8px;background:var(--panel);border:1px solid var(--acc)"></div>
            </div>

            <div class="lj-two-col">
              <div class="lj-subcard" style="border-left:4px solid var(--acc)">
                <h4>🖥️ Vincular Windows, Mac (Apple Silicon + Freefall) o Linux</h4>
                <div style="display:flex;gap:6px;flex-wrap:wrap">
                  <input id="ljDevPairLbl" class="lj-search-in" style="flex:1;min-width:170px" value="Computadora Principal del CEO" placeholder="Nombre del equipo…">
                  <button type="button" class="lj-mini-btn pri" id="ljDevGenPairBtn">+ Generar Código 1-Clic</button>
                  <button type="button" class="lj-mini-btn" id="ljDevFreefallHelpBtn">🍎 Setup Mac + Freefall</button>
                </div>
                <div id="ljDevPairBox" style="display:none;flex-direction:column;gap:8px;font-size:12px"></div>
                <div id="ljDevFreefallBox" style="display:none;flex-direction:column;gap:6px;font-size:12px;padding:8px 10px;border-radius:8px;background:var(--panel);border:1px solid var(--hair)">
                  <div><strong class="lj-b">Instalador Mac Freefall + Smoke Test (1 comando en Terminal):</strong></div>
                  <div><code class="lj-kbd">curl -fsSL https://la-jefatura-portal.vercel.app/api/computer/mac_freefall_setup.sh | bash</code></div>
                  <div style="color:var(--txt2);font-size:11.5px">Verifica Apple Silicon, macOS 14+, <code class="lj-kbd">python3</code>, instala Freefall CLI y revisa permisos de Grabación de Pantalla y Accesibilidad.</div>
                </div>
                <div style="font-size:11.5px;color:var(--txt2);line-height:1.45">
                  • <strong class="lj-b">macOS (Terminal):</strong> Usa siempre <code class="lj-kbd">python3</code> (no <code class="lj-kbd">python</code>). Compatible con <strong class="lj-b">Freefall</strong> (<code class="lj-kbd">--live</code> + scoping + prueba visual).<br>
                  • <strong class="lj-b">Windows (PowerShell):</strong> Usa <code class="lj-kbd">python ceo_computer_agent.py ...</code> (Cero dependencias extra).
                </div>
              </div>

              <div class="lj-subcard" style="border-left:4px solid var(--ok)">
                <h4>📱 Vincular Apple iPhone (Siri &amp; Atajos · Zero Código en Celular)</h4>
                <div style="display:flex;gap:6px;flex-wrap:wrap">
                  <input id="ljDevIosLbl" class="lj-search-in" style="flex:1;min-width:160px" value="iPhone 16 Pro CEO" placeholder="Nombre del iPhone…">
                  <input id="ljDevIosSc" class="lj-search-in" style="width:150px" value="El Jefecito CEO" placeholder="Nombre del Atajo">
                  <button type="button" class="lj-mini-btn pri" id="ljDevIosPairBtn">📲 Activar Webhook iPhone</button>
                </div>
                <div id="ljDevIosBox" style="display:none;flex-direction:column;gap:7px;font-size:12px"></div>
                <div style="font-size:11.5px;color:var(--txt2);line-height:1.45">
                  • Conecta tu <strong class="lj-b">iPhone</strong> con un <strong class="lj-b">Atajo de Apple (Shortcuts)</strong> para dictar órdenes con <span class="lj-hi">«Oye Siri, El Jefecito CEO»</span> y recibir respuestas habladas al instante.
                </div>
              </div>
            </div>

            <div>
              <div class="lj-ext-sec-lbl">📡 Dispositivos Vinculados (${machines.length})</div>
              ${machHtml}
            </div>

            <div>
              <div class="lj-ext-sec-lbl">🧾 Historial &amp; Aprobaciones Mode C (${cmds.length})</div>
              <div style="display:flex;flex-direction:column;gap:8px">${cmdsHtml}</div>
            </div>
          </div>`;

        const refBtn = document.getElementById("ljDevRefreshBtn");
        if (refBtn) refBtn.onclick = () => renderDevicesControlPane(host);

        const smokeBtn = document.getElementById("ljDevSmokeBtn");
        if (smokeBtn) {
          smokeBtn.onclick = () => {
            const box = document.getElementById("ljDevSmokeOut");
            smokeBtn.disabled = true;
            smokeBtn.textContent = "⏳ Corriendo Smoke Test…";
            fetch("/api/computer/smoke_test", { method: "POST", headers: { "Content-Type": "application/json" }, body: "{}" })
              .then((r) => r.json())
              .then((sm) => {
                if (!box) return;
                box.style.display = "flex";
                const rows = (sm.checks || []).map((c) => `
                  <div class="lj-smoke-row">
                    <div><span class="${c.ok ? "lj-hi-ok" : "lj-hi-crit"}">${c.ok ? "PASS" : "FAIL"}</span> <strong class="lj-b" style="margin-left:6px">${esc(c.platform)}</strong> · ${esc(c.check)}</div>
                    <div style="color:var(--txt2);font-size:11.5px">${esc(c.detail)}</div>
                  </div>`).join("");
                const cli = sm.recommended_cli_commands || {};
                box.innerHTML = `
                  <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:8px">
                    <strong class="lj-b" style="font-size:14px">🧪 Resultado Smoke Test Recomendado: <span class="${sm.ok ? "lj-hi-ok" : "lj-hi-crit"}">${sm.passed}/${sm.total} OK</span> (${sm.duration_ms} ms)</strong>
                    <span class="lj-sem ok">Dry-Run Seguro · Cero Clicks Destructivos</span>
                  </div>
                  <div style="display:flex;flex-direction:column;gap:6px">${rows}</div>
                  <div style="font-size:11.5px;color:var(--txt2)">
                    <strong class="lj-b">Setup Mac + Freefall (1-línea):</strong> <code class="lj-kbd">${esc(cli.mac_freefall_setup || "")}</code><br>
                    <strong class="lj-b">Prueba local en terminal (Mac / Freefall):</strong> <code class="lj-kbd">${esc(cli.mac_smoke_test || "")}</code><br>
                    <strong class="lj-b">Prueba local en terminal (Windows):</strong> <code class="lj-kbd">${esc(cli.win_smoke_test || "")}</code>
                  </div>`;
              })
              .finally(() => { smokeBtn.disabled = false; smokeBtn.textContent = "🧪 Correr Smoke Test (Dry-Run)"; });
          };
        }

        const estopBtn = document.getElementById("ljDevEstopBtn");
        if (estopBtn) {
          estopBtn.onclick = () => {
            estopBtn.disabled = true;
            fetch("/api/computer/emergency_stop", { method: "POST", headers: { "Content-Type": "application/json" }, body: "{}" })
              .then((r) => r.json())
              .then(() => renderDevicesControlPane(host));
          };
        }

        const cmdBtn = document.getElementById("ljDevCmdSendBtn");
        const cmdIn = document.getElementById("ljDevCmdInput");
        const runCmd = () => {
          let val = ((cmdIn && cmdIn.value) || "").trim();
          if (!val) return;
          const tApp = ((document.getElementById("ljDevTargetApp") || {}).value || "").trim();
          const bgOn = !!((document.getElementById("ljDevBgMode") || {}).checked);
          if (tApp && val.toLowerCase().indexOf(tApp.toLowerCase()) === -1) val += " en " + tApp;
          if (bgOn && val.toLowerCase().indexOf("segundo plano") === -1) val += " en segundo plano";
          cmdBtn.disabled = true;
          fetch("/api/computer/command", {
            method: "POST", headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ natural_text: val, requested_via: "devices_panel", lang: "es" }),
          })
            .then((r) => r.json())
            .then((res) => {
              const fb = document.getElementById("ljDevCmdFeedback");
              if (fb) { fb.style.display = "block"; fb.textContent = res.reply || "Orden enviada."; }
              if (cmdIn) cmdIn.value = "";
              renderDevicesControlPane(host);
            })
            .finally(() => { cmdBtn.disabled = false; });
        };
        if (cmdBtn) cmdBtn.onclick = runCmd;
        if (cmdIn) cmdIn.onkeydown = (e) => { if (e.key === "Enter") { e.preventDefault(); runCmd(); } };

        const ffHelpBtn = document.getElementById("ljDevFreefallHelpBtn");
        if (ffHelpBtn) {
          ffHelpBtn.onclick = () => {
            const fb = document.getElementById("ljDevFreefallBox");
            if (fb) fb.style.display = fb.style.display === "none" ? "flex" : "none";
          };
        }

        const pairBtn = document.getElementById("ljDevGenPairBtn");
        if (pairBtn) {
          pairBtn.onclick = () => {
            const lbl = ((document.getElementById("ljDevPairLbl") || {}).value || "Computadora Principal del CEO").trim();
            pairBtn.disabled = true;
            fetch("/api/computer/pair_invite", {
              method: "POST", headers: { "Content-Type": "application/json" },
              body: JSON.stringify({ label: lbl }),
            })
              .then((r) => r.json())
              .then((d) => {
                const box = document.getElementById("ljDevPairBox");
                if (!box) return;
                box.style.display = "flex";
                box.innerHTML = `
                  <div>Código 15 min: <span class="lj-hi">${esc(d.pair_code)}</span></div>
                  <div><strong class="lj-b">🍎 Mac / Freefall / Linux:</strong><br><code class="lj-kbd">${esc(d.install_command_mac || d.install_command_unix)}</code></div>
                  <div><strong class="lj-b">🚀 Setup Freefall Mac (1-línea):</strong><br><code class="lj-kbd">${esc(d.mac_freefall_setup_command || "")}</code></div>
                  <div><strong class="lj-b">🪟 Windows PowerShell:</strong><br><code class="lj-kbd">${esc(d.install_command_win)}</code></div>
                  <div><strong class="lj-b">🧪 Smoke Test Terminal (Dry-Run):</strong><br><code class="lj-kbd">${esc(d.smoke_test_command_mac)}</code></div>`;
              })
              .finally(() => { pairBtn.disabled = false; });
          };
        }

        const iosBtn = document.getElementById("ljDevIosPairBtn");
        if (iosBtn) {
          iosBtn.onclick = () => {
            const lbl = ((document.getElementById("ljDevIosLbl") || {}).value || "iPhone 16 Pro CEO").trim();
            const sc = ((document.getElementById("ljDevIosSc") || {}).value || "El Jefecito CEO").trim();
            iosBtn.disabled = true;
            fetch("/api/computer/iphone_pair", {
              method: "POST", headers: { "Content-Type": "application/json" },
              body: JSON.stringify({ label: lbl, shortcut_name: sc }),
            })
              .then((r) => r.json())
              .then((d) => {
                const box = document.getElementById("ljDevIosBox");
                if (!box || !d.ok) return;
                box.style.display = "flex";
                box.innerHTML = `
                  <div><span class="lj-hi-ok">✓ iPhone Registrado: ${esc(d.machine_id)}</span></div>
                  <div><strong class="lj-b">Webhook POST URL (Atajos):</strong><br><code class="lj-kbd">${esc(d.webhook_url)}</code></div>
                  <div><strong class="lj-b">Payload JSON:</strong><br><code class="lj-kbd">${esc(JSON.stringify(d.sample_payload))}</code></div>
                  <div><a href="${esc(d.shortcuts_deep_link)}" class="lj-mini-btn pri" style="text-decoration:none;display:inline-flex">📱 Abrir Atajo en iPhone</a></div>`;
                renderDevicesControlPane(host);
              })
              .finally(() => { iosBtn.disabled = false; });
          };
        }

        host.querySelectorAll("[data-pc-quick]").forEach((b) => {
          b.onclick = () => {
            const act = b.dataset.pcQuick;
            const mid = b.dataset.pcMid;
            let payload = { action_type: act, machine_id: mid, requested_via: "devices_panel" };
            if (act === "open_excel") payload = { action_type: "open_app", params: { app: "excel" }, title: "📊 Abrir Excel", machine_id: mid, requested_via: "devices_panel" };
            if (act === "dry_run_ui") payload = { action_type: "desktop_ui_task", params: { goal: "Smoke test Dry-Run en interfaz visual (sin clicks)", dry_run: true }, title: "🧪 Simulación Dry-Run UI (Freefall / OS)", machine_id: mid, requested_via: "devices_panel" };
            fetch("/api/computer/command", {
              method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload),
            }).then(() => renderDevicesControlPane(host));
          };
        });

        host.querySelectorAll("[data-pc-decide]").forEach((b) => {
          b.onclick = () => {
            fetch("/api/computer/decide", {
              method: "POST", headers: { "Content-Type": "application/json" },
              body: JSON.stringify({ cmd_id: b.dataset.pcCid, decision: b.dataset.pcDecide }),
            }).then(() => renderDevicesControlPane(host));
          };
        });

        host.querySelectorAll("[data-pc-unpair]").forEach((b) => {
          b.onclick = () => {
            fetch("/api/computer/unpair", {
              method: "POST", headers: { "Content-Type": "application/json" },
              body: JSON.stringify({ machine_id: b.dataset.pcUnpair }),
            }).then(() => renderDevicesControlPane(host));
          };
        });
      })
      .catch(() => {
        host.innerHTML = `<div class="lj-focus-shell"><div class="muted">No se pudo cargar el módulo de Dispositivos CEO.</div></div>`;
      });
  }

  function renderCompanyFocusPane(co) {
    const host = document.getElementById("ljCompanyFocusPane");
    if (!host) return;
    if (co === "personal") {
      renderPersonalLifePane(host);
      return;
    }
    if (co === "cameras") {
      renderCamerasFullPane(host);
      return;
    }
    if (co === "computer") {
      renderDevicesControlPane(host);
      return;
    }
    if (co === "connections") {
      renderConnectionsCenterPane(host);
      return;
    }
    if (co === "audit") {
      renderMasterAuditPane(host);
      return;
    }

    const expectedView = "co:" + co;
    host.innerHTML = `<div class="lj-focus-shell"><div class="muted">Cargando vista enfocada de ${esc(co)}…</div></div>`;

    Promise.all([
      fetchIntel(true),
      fetch("/api/live/state?company=" + encodeURIComponent(co)).then((r) => r.json()).catch(() => ({})),
      (co === "espacios" && !UI_STATE.camerasCache)
        ? fetch("/api/cameras/status").then((r) => r.json()).catch(() => ({}))
        : Promise.resolve(UI_STATE.camerasCache || {}),
    ]).then(([d, liveState, camData]) => {
      if (camData && camData.ok) UI_STATE.camerasCache = camData;
      if (UI_STATE.activeView !== expectedView) return;
      const L = (d && d.lenses) || {};
      const cfo = L.cfo || {}, crm = L.crm || {}, cmo = L.cmo || {}, cto = L.cto || {}, ceoLens = L.ceo || {};
      const ba = cfo.buildingapp || {}, uf = cmo.unitec_funnel || {}, br = cto.breaks || {};

      const coDecisionMatch = {
        saleinn: ["crm", "espacios_importados", "saleinn", "nexus"],
        unitec: ["cmo", "unitec_usa", "unitec"],
        building: ["cfo", "building_innovation", "buildingapp", "building"],
        espacios: ["cto", "espacios_importados", "planta_pickin", "espacios"],
      };
      const matchKeys = coDecisionMatch[co] || [co];
      const allDecisions = Array.isArray(ceoLens.decisions) ? ceoLens.decisions : [];
      const coDecisions = allDecisions.filter((dec) => {
        const lensLow = String(dec.lens || "").toLowerCase();
        const argCo = String((dec.mcp_args && dec.mcp_args.company) || "").toLowerCase();
        return matchKeys.includes(lensLow) || matchKeys.includes(argCo);
      });

      const rawDepts = Array.isArray(liveState && liveState.departments) ? liveState.departments : [];
      // Scope UNITEC USA tab strictly to UNITEC website/sales/staff/alerts (cameras belong in Cámaras, global tasks in Tasks & Cal)
      const depts = co === "unitec"
        ? rawDepts.filter((dep) => {
            const nm = String(dep.name || dep.name_es || "").toLowerCase();
            if (/c[aá]mara|cctv|seguridad|tareas.*agenda|facturaci[oó]n.*erp/.test(nm)) return false;
            return true;
          })
        : rawDepts;
      const errs = Array.isArray(liveState && liveState.errors_and_missing_connections) ? liveState.errors_and_missing_connections : [];

      const deptsHtml = `
        <div class="lj-subcard">
          <h4>🦾 Departamentos en Vivo (${esc((liveState && liveState.company_title) || co.toUpperCase())})</h4>
          ${depts.length ? `
            <div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(240px,1fr));gap:8px">
              ${depts.map((dep) => {
                const isEmpty = Boolean(dep.empty);
                const statusStr = String(dep.status || (isEmpty ? "VACÍO" : "LIVE"));
                const isAlert = /OFFLINE|ERROR|ALERTA/i.test(statusStr) && !isEmpty;
                const col = isEmpty ? "#9a3412" : (isAlert ? "#991b1b" : "#166534");
                const bgTint = isEmpty ? "#fff7ed" : (isAlert ? "#fef2f2" : "#ecfdf5");
                return `
                  <div style="background:var(--panel);border:1px solid var(--hair);border-top:3px solid ${col};border-radius:11px;padding:10px 12px">
                    <div style="display:flex;justify-content:space-between;align-items:center;gap:6px">
                      <b style="font-size:12.5px;color:var(--txt)">${esc((dep.icon ? dep.icon + " " : "") + (dep.name || dep.name_es || "Departamento"))}</b>
                      <span style="font-size:9px;font-weight:900;padding:2px 7px;border-radius:999px;background:${bgTint};color:${col};border:1px solid ${col}44">${esc(statusStr)}</span>
                    </div>
                    <div style="font-size:11.5px;color:var(--txt2);margin-top:5px">${esc(isEmpty ? (dep.empty_message || dep.summary || "Sin conexión ni registros en vivo.") : (dep.summary || dep.summary_es || ""))}</div>
                  </div>`;
              }).join("")}
            </div>` : `<div class="muted" style="font-size:12px">Sin departamentos registrados para ${esc(co)}.</div>`}
        </div>`;

      const staffByCompany = {
        unitec: [
          { name: "Equipo Asesores UNITEC USA", contact: "8897658040" },
          { name: "Jasmel Acosta (CTO)", contact: "jasmelacosta@gmail.com" },
          { name: "Juan David García (CEO)", contact: "+17866575441" },
        ],
        building: [
          { name: "Jasmel Acosta (CTO · Building AI)", contact: "jasmelacosta@gmail.com" },
          { name: "Juan David García (CEO)", contact: "+17866575441" },
        ],
        espacios: [
          { name: "Roberto (Operaciones / Colombia)", contact: "" },
          { name: "Bodega & Muelles Medellín", contact: "8897658040" },
          { name: "Jasmel Acosta (CTO)", contact: "jasmelacosta@gmail.com" },
        ],
        saleinn: [
          { name: "Equipo Ventas Nexus CRM", contact: "8897658040" },
          { name: "Jasmel Acosta (CTO)", contact: "jasmelacosta@gmail.com" },
        ],
        cameras: [
          { name: "Soporte Técnico Cámaras / NVR", contact: "jasmelacosta@gmail.com" },
          { name: "Seguridad Sede Medellín / Miami", contact: "8897658040" },
        ],
      };
      const staffOpts = staffByCompany[co] || staffByCompany.unitec;
      const defaultTaskPrompt = (coDecisions[0] && coDecisions[0].title)
        ? `Revisar y ejecutar: ${coDecisions[0].title}`
        : `Seguimiento prioritario en ${(liveState && liveState.company_title) || co.toUpperCase()}: confirmar estado y fecha de cierre hoy.`;

      const decisionsHtml = `
        <div class="lj-subcard" id="ljCompanyDelegationHub">
          <h4>⚡ Delegar Tarea &amp; Comunicar al Staff (${esc((liveState && liveState.company_title) || co.toUpperCase())})</h4>
          <div style="font-size:11.5px;color:var(--txt2);margin-bottom:8px">
            Elige a quién del equipo enviar la tarea y por qué canal (Llamada IA grabada, WhatsApp, Telegram o Correo). Todas las respuestas quedan grabadas y monitoreadas; si no responden, se reenvía hasta completar.
          </div>
          <div style="display:grid;grid-template-columns:1fr 1fr;gap:8px;margin-bottom:8px">
            <div>
              <label style="font-size:10.5px;font-weight:700;color:var(--txt2);display:block;margin-bottom:3px">👤 Responsable / Staff</label>
              <select id="ljDelStaffSel" class="inp" style="width:100%;padding:6px 8px;font-size:12px" onchange="const c=document.getElementById('ljDelContactIn');if(c)c.value=this.options[this.selectedIndex].dataset.contact||'';">
                ${staffOpts.map((s) => `<option value="${esc(s.name)}" data-contact="${esc(s.contact)}">${esc(s.name)}</option>`).join("")}
                <option value="Otro Contacto" data-contact="">+ Otro contacto (escribir teléfono o correo)</option>
              </select>
            </div>
            <div>
              <label style="font-size:10.5px;font-weight:700;color:var(--txt2);display:block;margin-bottom:3px">📱 Teléfono (+57/+1) o Correo</label>
              <input id="ljDelContactIn" class="inp" style="width:100%;padding:6px 8px;font-size:12px" value="${esc(staffOpts[0].contact)}" placeholder="+57... / +1... / correo@empresa.com">
            </div>
          </div>
          <textarea id="ljDelMsgIn" class="inp" rows="2" style="width:100%;padding:8px 10px;font-size:12px;margin-bottom:8px;resize:vertical" placeholder="Escribe la tarea o instrucción para el equipo...">${esc(defaultTaskPrompt)}</textarea>
          <label style="display:flex;align-items:center;gap:6px;font-size:11.5px;font-weight:700;color:var(--txt);margin-bottom:9px;cursor:pointer">
            <input type="checkbox" id="ljDelAutoChase" checked> 🔁 Grabar, monitorear respuesta y reenviar automáticamente si no contesta hasta completar
          </label>
          <div style="display:flex;gap:7px;flex-wrap:wrap;margin-bottom:8px">
            <button type="button" class="lj-mini-btn pri" onclick="window.ljCompanyDelegateDispatch('${esc(co)}','call',this)">📞 Llamar (IA Grabada)</button>
            <button type="button" class="lj-mini-btn" style="background:#dcfce7;color:#14532d;border-color:#15803d44" onclick="window.ljCompanyDelegateDispatch('${esc(co)}','whatsapp',this)">💬 WhatsApp</button>
            <button type="button" class="lj-mini-btn" onclick="window.ljCompanyDelegateDispatch('${esc(co)}','telegram',this)">✈️ Telegram</button>
            <button type="button" class="lj-mini-btn" onclick="window.ljCompanyDelegateDispatch('${esc(co)}','email',this)">✉️ Correo</button>
          </div>
          <div id="ljFocusActionStatus" style="display:none;padding:8px 10px;border-radius:9px;background:var(--panel);border:1px solid var(--ok);font-size:11.5px;font-weight:700;color:var(--txt);margin-bottom:8px"></div>
          ${errs.length ? `<h4 style="margin-top:6px">📡 Alertas &amp; Conexiones Faltantes (${errs.length})</h4>` + errs.map((it) => {
            const sev = String(it.severity || "medium").toLowerCase();
            const col = sev === "high" ? "#991b1b" : (sev === "medium" ? "#9a3412" : "#166534");
            const bgTint = sev === "high" ? "#fef2f2" : (sev === "medium" ? "#fff7ed" : "#ecfdf5");
            return `
              <div style="background:var(--panel);border:1px solid ${col}44;border-left:3px solid ${col};border-radius:9px;padding:8px 10px;margin-top:6px">
                <div style="display:flex;justify-content:space-between;align-items:center;gap:6px">
                  <strong style="font-size:11.5px;color:var(--txt)">${esc(it.company || co.toUpperCase())}</strong>
                  <span style="font-size:9px;font-weight:900;padding:1px 6px;border-radius:999px;background:${bgTint};color:${col}">${esc(it.type || "MONITOR")}</span>
                </div>
                <div style="font-size:11px;color:var(--txt2);margin-top:3px">${esc(it.detail || "")}</div>
              </div>`;
          }).join("") : ""}
        </div>`;

      let title = "", sub = "", kpis = [], leftHtml = "", rightHtml = "", quickTarget = "", quickDraft = "";

      if (co === "saleinn") {
        const fmtCopM = (n) => "$" + Math.round(Number(n || 0) / 1e6).toLocaleString("en-US") + "M COP";
        const nxSt = crm.sync_status || {};
        title = "💼 Nexus CRM (Nuevo) · UNITEC Colombia & Pipeline Internacional";
        sub = `Conectado en vivo a ${nxSt.new_repo || "Pablodd1/Task-Nexus-manager-upgraded"} (Firestore ${nxSt.firestore_project || "gen-lang-client-0329981830"} · Antiguo Nexus retirado).`;
        quickTarget = "NANCY MESA BLANDON";
        quickDraft = `Priorizar gestión de cartera vencida (${fmtCopM(crm.cartera_vencida_cop)}), ${crm.clientes_en_riesgo ?? 0} clientes en riesgo y ${crm.tareas_abiertas_nexus ?? 0} tareas comerciales abiertas en Nexus.`;
        kpis = [
          { l: "Cuentas & Leads Activos", v: Number(crm.leads_activos ?? 0).toLocaleString("en-US"), s: `${crm.clientes_activos_comprando ?? 0} comprando · ${crm.clientes_en_riesgo ?? 0} en riesgo · ${crm.clientes_inactivos ?? 0} inactivos` },
          { l: "Ventas Últimos 90 Días", v: fmtCopM(crm.ventas_90d_cop), s: `~${fmtMoney(crm.ventas_90d_usd_eq ?? 0)} USD · ${crm.asesores_registrados ?? 0} asesores reales` },
          { l: "Cartera Vencida Real", v: fmtCopM(crm.cartera_vencida_cop), s: `Saldo total ${fmtCopM(crm.saldo_cartera_cop)} (~${fmtMoney(crm.cartera_vencida_usd_eq ?? 0)} vencida)` },
          { l: "Tareas & Cotiz. Int'l", v: `${crm.tareas_abiertas_nexus ?? 0} tareas`, s: `${crm.cotizacion_count ?? 0} cotiz. abiertas · Int'l ${fmtMoney(crm.pipeline_internacional_usd ?? 0)} USD` },
        ];
        const reps = crm.top_vendedores || [];
        const paises = crm.pipeline_por_pais || [];
        const nxTasks = crm.nexus_tasks || [];
        leftHtml = `
          <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;margin-bottom:8px">
            <h4 style="margin:0">👥 Asesores en Vivo (${reps.length})</h4>
            <button type="button" class="lj-mini-btn pri" onclick="fetch('/api/nexus/sync',{method:'POST'}).then(()=>location.reload())">🔄 Sincronizar Firestore Ahora</button>
          </div>` + (reps.length ? reps.slice(0, 12).map((r) => `
          <div class="lj-task-row" style="justify-content:space-between;align-items:center">
            <div>
              <b style="font-size:13px">${esc(r.nombre)}</b> <span class="lj-hi">${r.leads_asignados ?? 0} cuentas</span>
              <div class="muted" style="font-size:11.5px">Ventas 90d: <b>${fmtCopM(r.venta_90d_cop)}</b> · Vencida: <b style="color:${Number(r.cartera_vencida_cop || 0) > 0 ? "var(--crit)" : "var(--ok)"}">${fmtCopM(r.cartera_vencida_cop)}</b> · ${r.cerrados} cerrados</div>
            </div>
            <button type="button" class="lj-mini-btn pri" onclick="ljQuickSendFromFocus('call','${esc(r.nombre)}','Revisar cartera vencida y cuentas en riesgo asignadas en el nuevo Nexus CRM.')">📞 Llamar IA</button>
          </div>`).join("") : `<div class="muted">Sin asesores cargados.</div>`);
        rightHtml = `<h4>✅ Tareas Abiertas en Nexus (${nxTasks.length})</h4>` + (nxTasks.length ? nxTasks.slice(0, 6).map((t) => `
          <div class="lj-task-row" style="justify-content:space-between;align-items:center">
            <div><b style="font-size:12.5px">${esc(t.title)}</b><div class="muted" style="font-size:11px">${esc(t.lead_empresa || "CRM")} · Resp: <b>${esc(t.assigned_to)}</b> · Vence: ${esc(t.due_date || "hoy")}</div></div>
            <span class="lj-sem ${t.priority === "high" ? "crit" : "warn"}">${esc(String(t.priority || "med").toUpperCase())}</span>
          </div>`).join("") : `<div class="muted">Sin tareas pendientes en Nexus.</div>`) +
          `<h4 style="margin-top:14px">🌎 Presencia por País</h4>` + (paises.length ? paises.map((p) => `
          <div class="lj-task-row" style="justify-content:space-between;align-items:center">
            <b>${esc(p.pais)} (${Number(p.leads || 0).toLocaleString("en-US")} cuentas)</b>
            <span style="font-weight:900;color:var(--acc)">${fmtMoney(p.valor_usd)} eq.</span>
          </div>`).join("") : `<div class="muted">Sin desglose geográfico.</div>`);
      } else if (co === "unitec") {
        title = "🏛️ UNITEC USA · Embudo, Leads & Demanda";
        sub = "Solo sesiones reales, teléfonos capturados y productos más pedidos en UNITEC.";
        quickTarget = "Equipo UNITEC USA";
        quickDraft = `Contactar hoy mismo los ${uf.contacts_phone_all_time ?? 0} teléfonos capturados en UNITEC y activar saludo corto anti-abandono.`;
        kpis = [
          { l: "Teléfonos Reales", v: String(uf.contacts_phone_all_time ?? 0), s: `${uf.contacts_phone_today ?? 0} capturados hoy` },
          { l: "Chats Reales", v: String(uf.real_interactions ?? 0), s: `${uf.human_assigned ?? 0} con asesor humano` },
          { l: "Abandono Saludo", v: `${uf.abandon_rate_pct ?? 0}%`, s: `${uf.total_raw ?? 0} sesiones totales` },
          { l: "Catálogo Activo", v: `${(cmo.demand && cmo.demand.total_products) ?? 0} SKUs`, s: "Demanda WPC / PVC" },
        ];
        const skus = (cmo.demand && cmo.demand.top_materials) || [];
        leftHtml = `<h4>🔥 Top Materiales Solicitados</h4>` + (skus.length ? skus.slice(0, 6).map((s) => `
          <div class="lj-task-row" style="justify-content:space-between;align-items:center">
            <span style="font-size:12.5px;font-weight:700">${esc(s.name)}</span>
            <span class="lj-time-chip">${s.count}</span>
          </div>`).join("") : `<div class="muted">Sin SKUs registrados.</div>`);
        rightHtml = `<h4>📞 Resumen Comercial UNITEC USA</h4>
          <div class="lj-task-row" style="justify-content:space-between;align-items:center">
            <span style="font-size:12.5px;font-weight:700">Teléfonos reales capturados</span>
            <span class="lj-time-chip">${uf.contacts_phone_all_time ?? 0}</span>
          </div>
          <div class="lj-task-row" style="justify-content:space-between;align-items:center">
            <span style="font-size:12.5px;font-weight:700">Conversaciones pasadas a asesor</span>
            <span class="lj-time-chip">${uf.human_assigned ?? 0}</span>
          </div>
          <div class="lj-task-row" style="justify-content:space-between;align-items:center">
            <span style="font-size:12.5px;font-weight:700">Alertas Telegram @Pegantebot</span>
            <span class="lj-time-chip">${uf.alert_delivery_pct ?? 99}%</span>
          </div>`;
      } else if (co === "building") {
        title = "🏗️ BuildingApp AI · Renders, Usuarios & Unit Economics";
        sub = "Solo métricas de producción IA, usuarios activos y ahorro OpenAI → Gemini.";
        quickTarget = "Equipo BuildingApp";
        quickDraft = `Convertir los usuarios con más renders IA (${ba.generations_total ?? 0} totales) a plan comercial esta semana.`;
        kpis = [
          { l: "Renders IA Totales", v: String(ba.generations_total ?? 0), s: `${ba.generations_today ?? 0} hoy` },
          { l: "Tasa de Éxito", v: `${ba.success_rate_pct ?? 100}%`, s: "Producción estable" },
          { l: "Miembros Activos", v: String(ba.members_total ?? 0), s: `${ba.customer_logins_today ?? 0} logins hoy` },
          { l: "Ahorro IA", v: `$${Number(ba.openai_to_gemini_savings_usd ?? 0).toFixed(2)}`, s: `Costo acum. $${Number(ba.cost_total_usd ?? 0).toFixed(2)}` },
        ];
        const provs = ba.provider_breakdown || [];
        leftHtml = `<h4>⚡ Costo por Proveedor IA</h4>` + (provs.length ? provs.map((p) => `
          <div class="lj-task-row" style="justify-content:space-between;align-items:center">
            <div><b>${esc(p.provider)}</b><div class="muted" style="font-size:11.5px">${p.calls} llamadas</div></div>
            <span class="lj-time-chip">$${Number(p.unit_cost_usd ?? 0).toFixed(3)} / req</span>
          </div>`).join("") : `<div class="muted">Operando con Gemini Flash.</div>`);
        rightHtml = `<h4>⚡ Acciones BuildingApp</h4>
          <div style="display:flex;gap:8px;flex-wrap:wrap">
            <button type="button" class="lj-mini-btn pri" onclick="ljQuickSendFromFocus('whatsapp','Equipo BuildingApp','${esc(quickDraft)}')">💬 Mensaje Equipo</button>
            <button type="button" class="lj-mini-btn" onclick="ljQuickSendFromFocus('email','Equipo BuildingApp','${esc(quickDraft)}')">✉️ Enviar Correo</button>
          </div>`;
      } else if (co === "espacios") {
        const camDevs = (camData && camData.hikconnect && Array.isArray(camData.hikconnect.devices)) ? camData.hikconnect.devices : [];
        const espDev = camDevs.find((dv) => dv.serial === "L12154607");
        const pickDev = camDevs.find((dv) => dv.serial === "AF5246237");
        const espLive = espDev ? (espDev.online ? (espDev.channels || []).filter((c) => c.signal_status === "OK").length : 0) : null;
        const espTot = espDev ? (espDev.active_channels_count ?? (espDev.channels || []).length) : null;
        const pickLive = pickDev ? (pickDev.online ? (pickDev.channels || []).filter((c) => c.signal_status === "OK").length : 0) : null;
        const pickTot = pickDev ? (pickDev.active_channels_count ?? (pickDev.channels || []).length) : null;
        const espStr = espTot != null ? `${espLive} / ${espTot}` : "Sin dato";
        const pickStr = pickTot != null ? `${pickLive} / ${pickTot}` : "Sin dato";

        title = "🏭 Espacios Importados & Planta Pick-In";
        sub = "Operación diaria de Espacios (Medellín), Planta Pick-In y despachos en tiempo real.";
        quickTarget = "Grupo Obras Espacios";
        quickDraft = "Confirmar despachos programados de hoy y reportar cualquier novedad antes de las 5:00 PM.";
        kpis = [
          { l: "Cámaras Espacios", v: espStr, s: espDev ? (espDev.online ? "Medellín online" : "Revisar NVR") : "Sin telemetría NVR" },
          { l: "Planta Pick-In", v: pickStr, s: `${br.all_break_minutes_total ?? 0}m pausas hoy` },
          { l: "Pipeline Comercial", v: fmtMoney(cfo.nexus_raw_pipeline_usd ?? 0), s: `${crm.cotizacion_count ?? 0} cotizaciones` },
          { l: "Visitas de Campo", v: String(crm.visitas_registradas ?? 0), s: "Seguimiento activo" },
        ];
        leftHtml = `<h4>📦 Operación en Curso</h4>
          <div class="lj-task-row"><b>Medellín · Espacios</b><span class="muted" style="margin-left:auto">${esc(espStr)} cámaras · ${espDev && espDev.online ? "Operación nominal" : "Verificar estado"}</span></div>
          <div class="lj-task-row"><b>Planta Pick-In</b><span class="muted" style="margin-left:auto">${esc(pickStr)} cámaras · ${br.individuals_tracked ?? 0} personas medidas</span></div>`;
        rightHtml = `<h4>💬 Comunicación Directa a Planta / Obras</h4>
          <div style="display:flex;gap:8px;flex-wrap:wrap">
            <button type="button" class="lj-mini-btn pri" onclick="ljQuickSendFromFocus('whatsapp','Grupo Obras Espacios','${esc(quickDraft)}')">💬 WhatsApp Grupo</button>
            <button type="button" class="lj-mini-btn" onclick="ljQuickSendFromFocus('call','Juan David García','Confirmar estatus de entregas Espacios hoy.')">📞 Llamar IA</button>
          </div>`;
      } else {
        title = `🌐 ${(liveState && liveState.company_title) || co.toUpperCase()}`;
        sub = "Resumen exclusivo del proyecto seleccionado (departamentos, alertas y decisiones en vivo).";
        quickTarget = `Equipo ${co}`;
        quickDraft = `Revisar pendientes y resultados de hoy para ${co}.`;
        const lsKpis = (liveState && liveState.kpis) || {};
        kpis = Object.keys(lsKpis).slice(0, 4).map((k) => ({ l: k.replace(/_/g, " "), v: String(lsKpis[k] ?? 0), s: "En vivo" }));
        if (!kpis.length) {
          kpis = [
            { l: "Departamentos", v: String(depts.length), s: "En vivo" },
            { l: "Alertas", v: String(errs.length), s: "Monitor" },
          ];
        }
        leftHtml = `<h4>📋 Estado del Proyecto</h4><div class="muted" style="font-size:12px">Mostrando únicamente datos aislados para <b>${esc(co)}</b>.</div>`;
        rightHtml = `<h4>⚡ Acciones Rápidas</h4>
          <button type="button" class="lj-mini-btn pri" onclick="ljQuickSendFromFocus('whatsapp','${esc(quickTarget)}','${esc(quickDraft)}')">💬 Enviar Mensaje</button>`;
      }

      host.innerHTML = `
        <div class="lj-focus-shell">
          <div class="lj-focus-head">
            <div>
              <h2 style="margin:0;font-size:19px;font-weight:900;color:var(--txt)">${esc(title)}</h2>
              <div class="muted" style="font-size:12.5px;margin-top:3px">${esc(sub)}</div>
            </div>
            <div style="display:flex;gap:7px;flex-wrap:wrap">
              <button type="button" class="lj-mini-btn pri" onclick="ljQuickSendFromFocus('whatsapp','${esc(quickTarget)}','${esc(quickDraft)}')">💬 Enviar Orden</button>
              <button type="button" class="lj-mini-btn" onclick="ljQuickSendFromFocus('call','${esc(quickTarget)}','${esc(quickDraft)}')">📞 Llamar</button>
              <button type="button" class="lj-mini-btn" onclick="ljSetWorkspaceView('home')">← Volver a Home</button>
            </div>
          </div>
          <div class="lj-kpi-strip">
            ${kpis.map((k) => `<div class="lj-kpi-box"><div class="k-lbl">${esc(k.l)}</div><div class="k-val">${esc(k.v)}</div><div class="k-sub">${esc(k.s)}</div></div>`).join("")}
          </div>
          <div class="lj-two-col">
            <div class="lj-subcard">${leftHtml}</div>
            <div class="lj-subcard">${rightHtml}</div>
          </div>
          <div class="lj-two-col">
            ${decisionsHtml}
            ${deptsHtml}
          </div>
        </div>
      `;

      host.querySelectorAll("[data-lj-dec-idx]").forEach((btn) => {
        btn.onclick = () => {
          const dec = coDecisions[Number(btn.dataset.ljDecIdx)];
          if (!dec) return;
          const statusEl = document.getElementById("ljFocusActionStatus");
          if (typeof window.triggerMcpAction === "function") {
            window.triggerMcpAction(dec.mcp_tool, dec.mcp_args, btn);
            if (statusEl) {
              statusEl.style.display = "block";
              statusEl.textContent = `⚡ Ejecutando decisión: ${dec.title || dec.mcp_tool}…`;
            }
          }
        };
      });
    });
  }

  window.ljFilterCamEntries = function () {
    const wrap = document.getElementById("ljCamEntriesTableWrap");
    if (!wrap) return;
    const q = String((document.getElementById("ljCamEntriesSearch") || {}).value || "").toLowerCase().trim();
    const siteF = String((document.getElementById("ljCamEntriesSiteFilter") || {}).value || "ALL").toLowerCase();
    const sortMode = String((document.getElementById("ljCamEntriesSortSel") || {}).value || "recent");
    const tbody = wrap.querySelector("tbody");
    if (!tbody) return;
    const rows = Array.from(tbody.querySelectorAll("tr"));
    if (rows.length > 1) {
      rows.forEach((tr, i) => { if (!tr.dataset.origIdx) tr.dataset.origIdx = String(i); });
      rows.sort((a, b) => sortMode === "recent"
        ? Number(b.dataset.origIdx) - Number(a.dataset.origIdx)
        : Number(a.dataset.origIdx) - Number(b.dataset.origIdx)
      );
      rows.forEach((tr) => tbody.appendChild(tr));
    }
    rows.forEach((tr) => {
      const txt = tr.textContent.toLowerCase();
      const matchQ = !q || txt.includes(q);
      const matchS = siteF === "all" || txt.includes(siteF);
      tr.style.display = (matchQ && matchS) ? "" : "none";
    });
  };

  window.ljQuickSendFromFocus = function (ch, target, draft) {
    if (window.LJCopilot) {
      window.LJCopilot.open();
      const prefix = ch === "call" ? `Llama a ${target} y dile: ` : (ch === "email" ? `Envía un correo a ${target}: ` : `Dile a ${target}: `);
      const inp = document.getElementById("ljcInput");
      if (inp) { inp.value = prefix + draft; inp.focus(); }
    }
  };

  window.ljCompanyDelegateDispatch = async function (co, channel, btnEl) {
    const staffSel = document.getElementById("ljDelStaffSel");
    const contactIn = document.getElementById("ljDelContactIn");
    const msgIn = document.getElementById("ljDelMsgIn");
    const chaseChk = document.getElementById("ljDelAutoChase");
    const statusEl = document.getElementById("ljFocusActionStatus");
    const who = (staffSel && staffSel.value) || "Equipo";
    const contact = (contactIn && contactIn.value || "").trim();
    const message = (msgIn && msgIn.value || "").trim();
    const autoChase = !chaseChk || chaseChk.checked;
    if (!message) {
      if (statusEl) { statusEl.style.display = "block"; statusEl.textContent = "⚠️ Escribe la tarea o instrucción antes de enviar."; }
      return;
    }
    if (btnEl) btnEl.disabled = true;
    if (statusEl) { statusEl.style.display = "block"; statusEl.textContent = `⏳ Delegando por ${channel.toUpperCase()} a ${who} y registrando seguimiento…`; }
    try {
      const r = await fetch("/api/assistant/company_delegate", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ company: co, who, contact, message, channel, auto_chase: autoChase }),
      });
      const data = await r.json();
      if (statusEl) {
        statusEl.style.display = "block";
        statusEl.style.borderColor = data.ok ? "var(--ok)" : "#dc2626";
        statusEl.textContent = data.summary || (data.ok ? "✅ Delegado y monitoreado." : ("⚠️ " + (data.error || "Error al delegar.")));
      }
    } catch (e) {
      if (statusEl) { statusEl.style.display = "block"; statusEl.textContent = "⚠️ Error de conexión al delegar."; }
    } finally {
      if (btnEl) btnEl.disabled = false;
    }
  };

  window.openLegacyCompanyView = function (co) {
    document.body.classList.remove("lj-company-focus");
    if (typeof window.selectCompany === "function") window.selectCompany(co);
  };

  // ───────────────────────────────────────────────────────────────────────────
  // 5. Clean EMAIL Hub (`#pane-comms`: Gmail + Hotmail + Hostinger + Realtime Sync)
  // ───────────────────────────────────────────────────────────────────────────
  function cleanEmailPreviewClient(raw) {
    let s = String(raw || "")
      .replace(/^\s*\[(?:VIP_HUMAN|NEWSLETTER_DIGEST|AUTOMATED_RECEIPT)\]\s*/i, "");
    for (let i = 0; i < 2; i++) {
      s = s
        .replace(/&amp;/gi, "&")
        .replace(/&lt;/gi, "<")
        .replace(/&gt;/gi, ">")
        .replace(/&quot;/gi, '"')
        .replace(/&#39;|&apos;/gi, "'");
    }
    return s
      .replace(/<!--[\s\S]*?(?:-->|$)/g, " ")
      .replace(/\[if[^\]]*\][\s\S]*?(?:\[endif\]|$)/gi, " ")
      .replace(/<(style|script|head|xml|title|meta|link)[^>]*>[\s\S]*?(?:<\/\1>|$)/gi, " ")
      .replace(/<[^>]+>/g, " ")
      .replace(/<[\/!?a-zA-Z][^>]*$/g, " ")
      .replace(/\[(?:cid|image):[^\]]*(?:\]|$)/gi, " ")
      .replace(/@(?:media|font-face|keyframes|supports)[^{]*\{[^{}]*(?:\{[^{}]*\}[^{}]*)*(?:\}|$)/gi, " ")
      .replace(/(?:(?:[.#@*a-z0-9_:\-\[\]=,"'>+~()]*(?:\.[a-z0-9_-]+|#[a-z0-9_-]+|:[a-z0-9_-]+|\b(?:html|body|ul|ol|li|p|a|div|span|table|tbody|thead|tr|td|th|img|h[1-6]|pre|code|button|input)\b)[a-z0-9_.*#:\-\[\]=,"'>+~()]*)\s*){1,4}\{[^{}]*(?:margin|padding|font-|color\s*:|background|display\s*:|border|width\s*:|height\s*:|text-align|text-decoration|text-transform|letter-spacing|vertical-align|white-space|border-collapse|line-height|!important|mso-|overflow|visibility|opacity)[^{}]*(?:\}|$)/gi, " ")
      .replace(/(?:^|\s)(?:(?:html|body|table|tbody|thead|tfoot|tr|td|th|div|span|font|img|p|a|ul|ol|li|h[1-6]|br|hr|style|script)\s*,\s*){2,}(?:html|body|table|tbody|thead|tfoot|tr|td|th|div|span|font|img|p|a|ul|ol|li|h[1-6]|br|hr|style|script)(?:\s*,?\s*\d{1,3})?\s*,?(?=\s|$|[.;:])/gi, " ")
      .replace(/&(?:zwnj|zwj|nbsp|shy|lrm|rlm|lt|gt|amp|quot|apos|mdash|ndash|hellip|copy|reg|trade|#\d+|#x[0-9a-f]+)\b;?/gi, " ")
      .replace(/[\u200b-\u200f\u2028-\u202f\u2060\ufeff\u034f\u00ad]+/g, " ")
      .replace(/\s+/g, " ")
      .trim();
  }

  function renderCleanEmailHub(forceRefresh = false) {
    const pane = document.getElementById("pane-comms");
    if (!pane) return;

    Promise.all([
      fetch("/api/emails" + (forceRefresh ? "?refresh=1" : "")).then((r) => (r.ok ? r.json() : null)).catch(() => null),
      fetch("/api/emails/providers").then((r) => (r.ok ? r.json() : null)).catch(() => null),
      fetch("/api/assistant/queue").then((r) => (r.ok ? r.json() : { sparks: [] })).catch(() => ({ sparks: [] })),
    ]).then(([eData, pData, qData]) => {
      if (pData) UI_STATE.emailProviders = pData;
      if (!eData || !Array.isArray(eData.emails)) {
        UI_STATE.emailSyncNote = "⚠️ Error temporal cargando /api/emails — mostrando últimos correos guardados.";
        paintEmailSplit(pane);
        return;
      }
      const liveEmails = eData.emails.map((em) => {
        const tri = em.triage || "vip_human";
        const isNoise = tri === "newsletter_digest" || tri === "automated_receipt";
        return {
          id: em.id,
          sender: em.sender || "Remitente",
          subject: em.subject || "(Sin asunto)",
          body: cleanEmailPreviewClient(em.snippet || em.summary || ""),
          company: em.company || "all",
          provider: (em.provider || "gmail").toLowerCase(),
          triage: tri,
          source: em.source || "gmail",
          ts: em.ts,
          status: "pending",
          draft: isNoise
            ? ""
            : `Gracias por escribir sobre «${em.subject || "tu mensaje"}». Lo revisé y confirmamos seguimiento puntual.\n\nCordialmente,\nJuan David García`,
        };
      });
      const sparkMap = new Map((qData.sparks || []).filter((s) => s.kind === "email_followup").map((s) => [s.fingerprint, s]));
      liveEmails.forEach((em) => {
        const sp = sparkMap.get("email:" + em.id);
        if (sp && sp.draft_text && em.triage === "vip_human") em.draft = sp.draft_text;
      });
      UI_STATE.emailsCache = liveEmails;
      const bEl = document.getElementById("wtBadgeEmail");
      if (bEl) {
        const vCnt = liveEmails.filter((x) => (x.triage || "vip_human") === "vip_human").length;
        bEl.textContent = vCnt ? `${vCnt} VIP` : String(liveEmails.length);
      }
      paintEmailSplit(pane);
    });
  }

  function paintEmailSplit(pane) {
    const allEm = UI_STATE.emailsCache;
    const cntProv = {
      all: allEm.length,
      gmail: allEm.filter((e) => e.provider === "gmail").length,
      hotmail: allEm.filter((e) => e.provider === "hotmail").length,
      hostinger: allEm.filter((e) => e.provider === "hostinger").length,
    };

    const cntTriage = {
      all: allEm.length,
      vip_human: allEm.filter((e) => (e.triage || "vip_human") === "vip_human").length,
      newsletter_digest: allEm.filter((e) => e.triage === "newsletter_digest").length,
      automated_receipt: allEm.filter((e) => e.triage === "automated_receipt").length,
    };

    const q = UI_STATE.emailSearch.toLowerCase();
    const filtered = allEm.filter((em) => {
      if (UI_STATE.emailProviderFilter !== "all" && em.provider !== UI_STATE.emailProviderFilter) return false;
      if (UI_STATE.emailTriageFilter !== "all" && (em.triage || "vip_human") !== UI_STATE.emailTriageFilter) return false;
      if (UI_STATE.emailFilter === "pending" && em.status === "sent") return false;
      if (UI_STATE.emailFilter === "sent" && em.status !== "sent") return false;
      if (q && !(em.sender + " " + em.subject + " " + em.body).toLowerCase().includes(q)) return false;
      return true;
    });
    const emailKey = (em) => em ? `${String(em.provider || "email").toLowerCase()}:${String(em.id || "")}` : "";
    let selIdx = UI_STATE.selectedEmailKey
      ? filtered.findIndex((em) => emailKey(em) === UI_STATE.selectedEmailKey)
      : UI_STATE.selectedEmailIdx;
    if (selIdx < 0 || selIdx >= filtered.length) selIdx = 0;
    UI_STATE.selectedEmailIdx = selIdx;
    const sel = filtered[selIdx] || null;
    if (sel) UI_STATE.selectedEmailKey = emailKey(sel);
    const selKey = sel ? emailKey(sel) : "";
    const selDraftVal = sel
      ? (Object.prototype.hasOwnProperty.call(UI_STATE.emailDraftEdits, selKey) ? UI_STATE.emailDraftEdits[selKey] : sel.draft)
      : "";

    const pInfo = (UI_STATE.emailProviders && UI_STATE.emailProviders.providers) || {};
    const gP = pInfo.gmail || {};
    const hP = pInfo.hotmail || {};
    const hoP = pInfo.hostinger || {};
    const calOk = !!(UI_STATE.emailProviders && UI_STATE.emailProviders.calendar_connected);
    const hmBlocked = !!(hP.auth_blocked || (String(hP.last_sync_status || "").toLowerCase().includes("disabled") && !hP.forwarding_to_gmail));
    const hmOk = !!(hP.connected && !hmBlocked);
    const hoOk = !!(hoP.connected && !hoP.auth_blocked);
    const gmSyncLbl = gP.last_sync_ts ? fmtDateTs(gP.last_sync_ts) : (gP.last_sync_human || "Nunca");
    const hoSyncLbl = hoP.last_sync_ts ? fmtDateTs(hoP.last_sync_ts) : (hoP.last_sync_human || "Nunca");

    const buildRowsHtml = (rows) => rows.length ? rows.map((em, i) => {
      const trTag = em.triage === "newsletter_digest" ? "NEWS" : (em.triage === "automated_receipt" ? "RECIBO" : "VIP");
      const trCls = em.triage === "vip_human" ? "ok" : "warn";
      const isRowSel = UI_STATE.selectedEmailKey ? (emailKey(em) === UI_STATE.selectedEmailKey) : (i === UI_STATE.selectedEmailIdx);
      return `
      <button type="button" class="lj-item-row ${isRowSel ? "selected" : ""}" data-eidx="${i}" data-ekey="${esc(emailKey(em))}">
        <div class="lj-item-top">
          <span class="lj-item-sender">${esc(em.sender.replace(/<[^>]+>/g, "").trim())}</span>
          <span style="display:inline-flex;gap:4px"><span class="lj-sem ${trCls}" style="font-size:8.5px;padding:1px 5px">${trTag}</span><span class="lj-sem ${em.status === "sent" ? "ok" : "warn"}" style="font-size:9px;padding:1px 6px">${esc(em.provider.toUpperCase())}</span></span>
        </div>
        <div class="lj-item-subj">${esc(em.subject)}</div>
        <div class="lj-item-prev">${esc(em.body.slice(0, 95))}</div>
      </button>`;
    }).join("") : `
      <div class="muted" style="padding:14px;font-size:12px;line-height:1.5">
        ${UI_STATE.emailProviderFilter === "hotmail" && hmBlocked
          ? `<b>🔴 Microsoft bloqueó IMAP básico en Hotmail.</b><br>Activa <b>Reenvío Automático</b> hacia <code>juangerenciagarcia@gmail.com</code> en <a href="https://outlook.live.com/mail/0/options/mail/forwarding" target="_blank" rel="noopener">Outlook Web → Reenvío</a> y confírmalo en <a href="/conectar" target="_blank" rel="noopener">/conectar</a>.`
          : `No hay correos en <b>${esc(UI_STATE.emailProviderFilter.toUpperCase())}</b>.${UI_STATE.emailProviderFilter !== "all" ? "<br>Si esa cuenta aún no está conectada, conéctala en el panel derecho." : ""}`}
      </div>`;

    pane.innerHTML = `
      <div style="max-width:1440px;margin:12px auto 72px;padding:0 16px">
        <div class="lj-sync-strip">
          <div class="lj-sync-pills">
            <span class="lj-sync-chip">
              <span class="lj-sem ${gP.connected ? "ok" : "warn"}" style="font-size:9px">GMAIL</span>
              <span>${esc(gP.email_address || "juangerenciagarcia@gmail.com")} · Sync: <b>${esc(gmSyncLbl)}</b></span>
            </span>
            <span class="lj-sync-chip">
              <span class="lj-sem ${calOk ? "ok" : "warn"}" style="font-size:9px">${calOk ? "GCAL OK" : "GCAL PENDIENTE iCal"}</span>
              ${calOk ? "<span>Calendario Google sincronizado</span>" : `<input id="ljInlineIcalIn" class="lj-search-in" style="width:230px;padding:3px 8px;font-size:11px" placeholder="Pegar URL secreta iCal de Google…"><button type="button" class="lj-mini-btn pri" id="ljInlineIcalBtn">Guardar iCal</button>`}
            </span>
            <span class="lj-sync-chip" title="${esc(hP.last_sync_status || "")}">
              <span class="lj-sem ${hmOk ? "ok" : "crit"}" style="font-size:9px">${hmOk ? (hP.forwarding_to_gmail ? "HOTMAIL→GMAIL" : "HOTMAIL") : (hmBlocked ? "HOTMAIL BLOQUEADO" : "HOTMAIL PENDIENTE")}</span>
              <span>${hmOk ? esc(hP.email_address) : (hmBlocked ? `<a href="https://outlook.live.com/mail/0/options/mail/forwarding" target="_blank" rel="noopener" style="color:inherit;text-decoration:underline">Activar reenvío → Gmail</a>` : "No conectado")}</span>
            </span>
            <span class="lj-sync-chip" title="${esc(hoP.last_sync_status || "")}">
              <span class="lj-sem ${hoOk ? "ok" : "warn"}" style="font-size:9px">HOSTINGER</span>
              <span>${hoOk ? `${esc(hoP.email_address)} · ${esc(hoSyncLbl)}` : "Revisar conexión"}</span>
            </span>
          </div>
          <button type="button" class="lj-mini-btn pri" id="ljSyncEmailsNowBtn">🔄 Sincronizar Correos &amp; Agenda Ahora</button>
        </div>
        ${UI_STATE.emailSyncNote ? `<div id="ljEmailSyncBanner" style="margin:-4px 0 10px;padding:7px 12px;border-radius:10px;background:var(--panel2);border:1px solid var(--hair);font-size:12px;color:var(--txt);display:flex;justify-content:space-between;align-items:center;gap:8px"><span>${esc(UI_STATE.emailSyncNote)}</span><button type="button" class="lj-del-x" id="ljDismissEmailSyncNote">✕</button></div>` : ""}

        <div class="lj-split-hub">
          <div class="lj-list-pane">
            <div class="lj-list-top">
              <div style="display:flex;justify-content:space-between;align-items:center">
                <strong id="ljEmailCountLbl" style="font-size:13.5px;color:var(--txt)">✉️ Correos (${filtered.length})</strong>
                <button type="button" class="lj-mini-btn" onclick="ljRefreshCleanEmail()">🔄</button>
              </div>
              <input type="search" name="lj-email-filter" autocomplete="off" class="lj-search-in" id="ljEmailSearchIn" placeholder="Buscar remitente o asunto…" value="${esc(UI_STATE.emailSearch)}">
              <div class="lj-filter-row" title="Filtrar por Proveedor de Correo">
                <button type="button" class="lj-fpill ${UI_STATE.emailProviderFilter === "all" ? "active" : ""}" data-eprov="all">Todos (${cntProv.all})</button>
                <button type="button" class="lj-fpill ${UI_STATE.emailProviderFilter === "gmail" ? "active" : ""}" data-eprov="gmail">Gmail (${cntProv.gmail})</button>
                <button type="button" class="lj-fpill ${UI_STATE.emailProviderFilter === "hotmail" ? "active" : ""}" data-eprov="hotmail">Hotmail (${cntProv.hotmail})${hmBlocked ? " ⚠️" : ""}</button>
                <button type="button" class="lj-fpill ${UI_STATE.emailProviderFilter === "hostinger" ? "active" : ""}" data-eprov="hostinger">Hostinger (${cntProv.hostinger})</button>
              </div>
              <div class="lj-filter-row" title="Spark / Cora Email Gatekeeper">
                <button type="button" class="lj-fpill ${UI_STATE.emailTriageFilter === "all" ? "active" : ""}" data-etriage="all">🛡️ Gatekeeper (${cntTriage.all})</button>
                <button type="button" class="lj-fpill ${UI_STATE.emailTriageFilter === "vip_human" ? "active" : ""}" data-etriage="vip_human">👤 VIP (${cntTriage.vip_human})</button>
                <button type="button" class="lj-fpill ${UI_STATE.emailTriageFilter === "newsletter_digest" ? "active" : ""}" data-etriage="newsletter_digest">📰 Newsletters (${cntTriage.newsletter_digest})</button>
                <button type="button" class="lj-fpill ${UI_STATE.emailTriageFilter === "automated_receipt" ? "active" : ""}" data-etriage="automated_receipt">🧾 Recibos (${cntTriage.automated_receipt})</button>
              </div>
              <div class="lj-filter-row">
                <button type="button" class="lj-fpill ${UI_STATE.emailFilter === "all" ? "active" : ""}" data-ef="all">Todos</button>
                <button type="button" class="lj-fpill ${UI_STATE.emailFilter === "pending" ? "active" : ""}" data-ef="pending">Pendientes</button>
                <button type="button" class="lj-fpill ${UI_STATE.emailFilter === "sent" ? "active" : ""}" data-ef="sent">Respondidos</button>
              </div>
            </div>
            <div class="lj-list-scroll" id="ljEmailRows">
              ${buildRowsHtml(filtered)}
            </div>
          </div>

          <div class="lj-detail-pane">
            ${sel ? `
              <div style="display:flex;justify-content:space-between;align-items:flex-start;gap:10px;border-bottom:1px solid var(--hair);padding-bottom:12px">
                <div style="min-width:0">
                  <div style="font-size:16.5px;font-weight:900;color:var(--txt);line-height:1.3">${esc(sel.subject)}</div>
                  <div class="muted" style="font-size:12px;margin-top:4px"><b>De:</b> ${esc(sel.sender)} · Proveedor: <b>${esc(sel.provider.toUpperCase())}</b> ${sel.ts ? "· " + fmtDateTs(sel.ts) : ""}</div>
                </div>
                <span class="lj-sem ${sel.status === "sent" ? "ok" : "warn"}">${sel.status === "sent" ? "✓ RESPONDIDO" : (sel.triage === "newsletter_digest" ? "NEWSLETTER" : (sel.triage === "automated_receipt" ? "RECIBO" : "PENDIENTE"))}</span>
              </div>

              <div>
                <div class="muted" style="font-size:10.5px;font-weight:800;text-transform:uppercase;margin-bottom:6px">Mensaje Recibido</div>
                <div class="lj-msg-bubble">${esc(sel.body || "Sin contenido adicional.")}</div>
              </div>

              <div>
                <div class="muted" style="font-size:10.5px;font-weight:800;text-transform:uppercase;margin-bottom:6px">✍️ Borrador de Respuesta en tu Voz (Editable)</div>
                <textarea id="ljCleanEmailReplyBox" class="lj-reply-box" placeholder="${sel.triage === "vip_human" ? "Escribe o edita tu respuesta…" : "Correo informativo / newsletter (no requiere respuesta). Escribe aquí solo si deseas responder."} ">${esc(selDraftVal)}</textarea>
              </div>

              <div style="display:flex;gap:8px;flex-wrap:wrap;align-items:center">
                <button type="button" class="lj-mini-btn pri" id="ljSendCleanEmailBtn">✓ Aprobar y Enviar Correo</button>
                <button type="button" class="lj-mini-btn" id="ljReadCleanEmailBtn">🔊 Escuchar</button>
                <button type="button" class="lj-mini-btn" id="ljFollowCleanEmailBtn">📌 Crear Seguimiento</button>
                <button type="button" class="lj-del-x" id="ljDelCleanEmailBtn" style="margin-left:auto">✕ Quitar</button>
              </div>
              <div id="ljEmailActionNote" style="display:none;padding:8px 12px;border-radius:10px;background:rgba(16,185,129,0.14);border:1px solid var(--ok);font-size:12px;color:var(--txt)"></div>
            ` : `<div class="muted" style="padding:20px">Selecciona un correo de la lista izquierda para leerlo y responder en 1 clic, o conecta otra cuenta abajo.</div>`}

            <div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(280px,1fr));gap:10px">
              <details class="lj-details-clean" ontoggle="const p=this.querySelector('#ljProvPass');if(p)p.type=this.open?'password':'text'">
                <summary>🔌 Conectar Cuenta (Gmail · Hotmail · Hostinger · Yahoo)</summary>
                <form autocomplete="off" onsubmit="return false" style="display:flex;flex-direction:column;gap:8px;margin-top:10px">
                  <select id="ljProvSelect" class="lj-search-in">
                    <option value="hotmail">Hotmail / Outlook (outlook.office365.com)</option>
                    <option value="hostinger">Hostinger Correo Corporativo (imap.hostinger.com)</option>
                    <option value="yahoo">Yahoo Mail (imap.mail.yahoo.com + App Password)</option>
                    <option value="gmail">Gmail (imap.gmail.com + App Password)</option>
                  </select>
                  <input id="ljProvEmail" autocomplete="off" class="lj-search-in" placeholder="Correo (ej. gerencia@tuempresa.com)…">
                  <input id="ljProvPass" type="text" autocomplete="new-password" class="lj-search-in" placeholder="Contraseña o App Password…">
                  <div><button type="button" class="lj-mini-btn pri" id="ljProvSaveBtn">💾 Guardar y Sincronizar Cuenta</button></div>
                  <div id="ljProvSaveMsg" class="muted" style="font-size:11.5px"></div>
                </form>
              </details>

              <details class="lj-details-clean">
                <summary>✍️ Redactar Nuevo Correo</summary>
                <div style="display:flex;flex-direction:column;gap:8px;margin-top:10px">
                  <input id="ljNewMailTo" class="lj-search-in" placeholder="Para (correo electrónico)…">
                  <input id="ljNewMailSubj" class="lj-search-in" placeholder="Asunto…">
                  <textarea id="ljNewMailBody" class="lj-reply-box" style="min-height:66px" placeholder="Escribe el correo ejecutivo…"></textarea>
                  <div><button type="button" class="lj-mini-btn pri" id="ljNewMailSendBtn">✉️ Enviar Nuevo Correo</button></div>
                </div>
              </details>
            </div>
          </div>
        </div>
      </div>
    `;

    // Bind sync strip & filters
    const dismissNote = document.getElementById("ljDismissEmailSyncNote");
    if (dismissNote) {
      dismissNote.onclick = () => { UI_STATE.emailSyncNote = ""; paintEmailSplit(pane); };
    }
    const syncNowBtn = document.getElementById("ljSyncEmailsNowBtn");
    if (syncNowBtn) {
      syncNowBtn.onclick = () => {
        syncNowBtn.disabled = true;
        syncNowBtn.textContent = "⏳ Sincronizando en vivo…";
        const ctrl = typeof AbortController !== "undefined" ? new AbortController() : null;
        const timer = ctrl ? setTimeout(() => ctrl.abort(), 22000) : null;
        fetch("/api/google/sync", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: "{}",
          signal: ctrl ? ctrl.signal : undefined,
        })
          .then((r) => {
            if (!r.ok) throw new Error(`HTTP ${r.status}`);
            return r.json();
          })
          .then((res) => {
            if (res && res.already_syncing) {
              UI_STATE.emailSyncNote = "⏳ Ya hay una sincronización en curso — recargando últimos correos…";
            } else {
              const gNew = Number((res && res.synced_emails) || 0);
              const ex = (res && res.extra_providers) || {};
              const hNew = Number((ex.hostinger && ex.hostinger.synced_emails) || 0);
              const hmBlockedNow = ex.hotmail && (ex.hotmail.auth_blocked || String(ex.hotmail.status || "").toLowerCase().includes("disabled"));
              UI_STATE.emailSyncNote = `✅ Sincronizado: Gmail (${gNew} nuevos) · Hostinger (${hNew} nuevos)` + (hmBlockedNow ? " · ⚠️ Hotmail bloqueado por Microsoft (activa Reenvío → Gmail)." : "");
            }
            if (res && res.providers) UI_STATE.emailProviders = res.providers;
            renderCleanEmailHub(false);
            refreshLivePaneBadges();
          })
          .catch((err) => {
            const isAbort = err && err.name === "AbortError";
            UI_STATE.emailSyncNote = isAbort
              ? "⚠️ La sincronización tardó demasiado (>22s) — intenta de nuevo en unos segundos."
              : `⚠️ Error sincronizando correos (${(err && err.message) || "red"}).`;
            paintEmailSplit(pane);
          })
          .finally(() => {
            if (timer) clearTimeout(timer);
            syncNowBtn.disabled = false;
            syncNowBtn.textContent = "🔄 Sincronizar Correos & Agenda Ahora";
          });
      };
    }
    const icalBtn = document.getElementById("ljInlineIcalBtn");
    if (icalBtn) {
      icalBtn.onclick = () => {
        const url = ((document.getElementById("ljInlineIcalIn") || {}).value || "").trim();
        if (!url) return;
        icalBtn.disabled = true;
        fetch("/api/emails/providers/save", {
          method: "POST", headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ provider: "gmail", calendar_ical_url: url }),
        }).then(() => { renderCleanEmailHub(); refreshLivePaneBadges(); });
      };
    }
    const provSaveBtn = document.getElementById("ljProvSaveBtn");
    if (provSaveBtn) {
      provSaveBtn.onclick = () => {
        const provider = (document.getElementById("ljProvSelect") || {}).value || "hotmail";
        const email_address = ((document.getElementById("ljProvEmail") || {}).value || "").trim();
        const password = ((document.getElementById("ljProvPass") || {}).value || "").trim();
        const msgEl = document.getElementById("ljProvSaveMsg");
        if (!email_address || !password) {
          if (msgEl) msgEl.textContent = "Ingresa correo y contraseña.";
          return;
        }
        provSaveBtn.disabled = true;
        if (msgEl) msgEl.textContent = "Probando conexión IMAP…";
        fetch("/api/emails/providers/save", {
          method: "POST", headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ provider, email_address, password }),
        }).then((r) => r.json()).then((res) => {
          if (msgEl) msgEl.textContent = res.ok ? `✅ ${provider.toUpperCase()} conectado (${res.sync && res.sync.synced_emails || 0} correos nuevos)` : `⚠️ ${(res.sync && res.sync.errors && res.sync.errors[0]) || "No se pudo autenticar"}`;
          renderCleanEmailHub();
          refreshLivePaneBadges();
        }).finally(() => { provSaveBtn.disabled = false; });
      };
    }

    const bindRowClicks = (rowList) => {
      pane.querySelectorAll("[data-eidx]").forEach((b) => {
        b.onclick = () => {
          UI_STATE.selectedEmailIdx = Number(b.dataset.eidx);
          const em = rowList[UI_STATE.selectedEmailIdx];
          if (em) {
            UI_STATE.selectedEmailKey = emailKey(em);
            fetch("/api/audit/log_read", {
              method: "POST", headers: { "Content-Type": "application/json" },
              body: JSON.stringify({ action: "read_email", title: `Leído email: ${em.subject || ""}`, detail: `De: ${em.sender || ""} (${em.provider || "email"})`, entity_type: "email", entity_id: String(em.id || ""), channel: "email" }),
            }).catch(() => {});
          }
          paintEmailSplit(pane);
        };
      });
    };

    const sIn = document.getElementById("ljEmailSearchIn");
    if (sIn) sIn.oninput = (e) => {
      UI_STATE.emailSearch = e.target.value;
      const qLow = UI_STATE.emailSearch.toLowerCase();
      const nextFiltered = allEm.filter((em) => {
        if (UI_STATE.emailProviderFilter !== "all" && em.provider !== UI_STATE.emailProviderFilter) return false;
        if (UI_STATE.emailTriageFilter !== "all" && (em.triage || "vip_human") !== UI_STATE.emailTriageFilter) return false;
        if (UI_STATE.emailFilter === "pending" && em.status === "sent") return false;
        if (UI_STATE.emailFilter === "sent" && em.status !== "sent") return false;
        if (qLow && !(em.sender + " " + em.subject + " " + em.body).toLowerCase().includes(qLow)) return false;
        return true;
      });
      const curSelStillVisible = nextFiltered.some((em) => emailKey(em) === UI_STATE.selectedEmailKey);
      const sendBtnNow = document.getElementById("ljSendCleanEmailBtn");
      const noteNow = document.getElementById("ljEmailActionNote");
      if (sendBtnNow) {
        sendBtnNow.disabled = !curSelStillVisible;
        sendBtnNow.dataset.searchMismatch = curSelStillVisible ? "0" : "1";
      }
      if (noteNow && !curSelStillVisible) {
        noteNow.style.display = "block";
        noteNow.style.background = "rgba(245,158,11,0.14)";
        noteNow.style.borderColor = "#f59e0b";
        noteNow.textContent = "⚠️ El correo abierto no coincide con la búsqueda actual. Haz clic en un resultado antes de enviar.";
      } else if (noteNow && noteNow.textContent.includes("no coincide con la búsqueda")) {
        noteNow.style.display = "none";
      }
      const rowsBox = document.getElementById("ljEmailRows");
      const cntLbl = document.getElementById("ljEmailCountLbl");
      if (cntLbl) cntLbl.textContent = `✉️ Correos (${nextFiltered.length})`;
      if (rowsBox) {
        rowsBox.innerHTML = buildRowsHtml(nextFiltered);
        bindRowClicks(nextFiltered);
      }
    };
    pane.querySelectorAll("[data-eprov]").forEach((b) => {
      b.onclick = () => { UI_STATE.emailProviderFilter = b.dataset.eprov; UI_STATE.selectedEmailIdx = 0; paintEmailSplit(pane); };
    });
    pane.querySelectorAll("[data-etriage]").forEach((b) => {
      b.onclick = () => { UI_STATE.emailTriageFilter = b.dataset.etriage; UI_STATE.selectedEmailIdx = 0; paintEmailSplit(pane); };
    });
    pane.querySelectorAll("[data-ef]").forEach((b) => {
      b.onclick = () => { UI_STATE.emailFilter = b.dataset.ef; UI_STATE.selectedEmailIdx = 0; paintEmailSplit(pane); };
    });
    bindRowClicks(filtered);
    requestAnimationFrame(fitEmailListToViewportDock);
    setTimeout(fitEmailListToViewportDock, 120);

    if (sel) {
      const replyBox = document.getElementById("ljCleanEmailReplyBox");
      if (replyBox) {
        replyBox.oninput = (e) => {
          UI_STATE.emailDraftEdits[selKey] = e.target.value;
        };
      }
      const sendBtn = document.getElementById("ljSendCleanEmailBtn");
      if (sendBtn) sendBtn.onclick = () => {
        const note = document.getElementById("ljEmailActionNote");
        const boxNow = document.getElementById("ljCleanEmailReplyBox");
        const rawTxt = boxNow ? boxNow.value : (Object.prototype.hasOwnProperty.call(UI_STATE.emailDraftEdits, selKey) ? UI_STATE.emailDraftEdits[selKey] : "");
        const trimmed = String(rawTxt || "").trim();
        if (!trimmed) {
          if (note) {
            note.style.display = "block";
            note.style.background = "rgba(239,68,68,0.12)";
            note.style.borderColor = "#ef4444";
            note.textContent = "⚠️ Escribe un mensaje antes de enviar (borrador vacío).";
          }
          return;
        }
        if (sendBtn.dataset.searchMismatch === "1" || (UI_STATE.selectedEmailKey && UI_STATE.selectedEmailKey !== selKey)) {
          if (note) {
            note.style.display = "block";
            note.style.background = "rgba(245,158,11,0.14)";
            note.style.borderColor = "#f59e0b";
            note.textContent = "⚠️ La búsqueda o selección cambió. Verifica el destinatario antes de enviar.";
          }
          return;
        }
        UI_STATE.emailDraftEdits[selKey] = rawTxt;
        const _fpSrc = `${selKey}|${sel.sender}|${sel.company}|${trimmed}`;
        let _h = 0x811c9dc5;
        for (let _i = 0; _i < _fpSrc.length; _i++) {
          _h ^= _fpSrc.charCodeAt(_i);
          _h = Math.imul(_h, 0x01000193) >>> 0;
        }
        const idemKey = `ui-email:${selKey}:${_h.toString(16).padStart(8, "0")}-${trimmed.length}`;
        sendBtn.disabled = true; sendBtn.textContent = "Enviando…";
        fetch("/api/assistant/item_action", {
          method: "POST", headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ action: "approve_send", kind: "email", id: sel.id, channel: "email", target: sel.sender, draft_text: trimmed, company: sel.company, idempotency_key: idemKey }),
        }).then(async (r) => {
          const res = await r.json().catch(() => ({}));
          const dOk = !!(r.ok && res && res.ok === true && (!res.dispatch || res.dispatch.ok !== false));
          const stLow = String((res && (res.status || (res.dispatch && res.dispatch.status))) || (dOk ? "sent" : "failed")).toLowerCase();
          if (!dOk || !["sent", "accepted", "delivered"].includes(stLow)) {
            if (note) {
              note.style.display = "block";
              note.style.background = "rgba(239,68,68,0.12)";
              note.style.borderColor = "#ef4444";
              note.textContent = "❌ Error al enviar correo a " + sel.sender + ": " + ((res && (res.error || (res.dispatch && res.dispatch.summary))) || `HTTP ${r.status}`);
            }
            return;
          }
          sel.status = stLow; sel.draft = trimmed;
          delete UI_STATE.emailDraftEdits[selKey];
          const fTag = (res && res.followup_id) ? ` (${res.followup_id} · Recordatorio ${res.reminder_id || "activo"})` : "";
          const lbl = stLow === "accepted" ? "🟡 Correo aceptado por proveedor (confirmación pendiente)" : "✅ Correo enviado";
          if (note) {
            note.style.display = "block";
            note.style.background = "rgba(16,185,129,0.14)";
            note.style.borderColor = "var(--ok)";
            note.textContent = `${lbl} · Registrado en Bitácora + Seguimiento${fTag}.`;
          }
          if (window.LJCopilot) window.LJCopilot.syncFromServer();
        }).catch(() => {
          if (note) {
            note.style.display = "block";
            note.style.background = "rgba(239,68,68,0.12)";
            note.style.borderColor = "#ef4444";
            note.textContent = "❌ Sin conexión al servidor. Tu borrador quedó guardado.";
          }
        }).finally(() => { sendBtn.disabled = false; sendBtn.textContent = "✓ Aprobar y Enviar Correo"; });
      };
      const rdBtn = document.getElementById("ljReadCleanEmailBtn");
      if (rdBtn) rdBtn.onclick = () => {
        if (window.LJ && window.LJ.speak) window.LJ.speak(`Correo de ${sel.sender}. Asunto: ${sel.subject}. ${sel.body.slice(0, 260)}`, false, "es");
      };
      const flBtn = document.getElementById("ljFollowCleanEmailBtn");
      if (flBtn) flBtn.onclick = () => {
        fetch("/api/assistant/item_action", {
          method: "POST", headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ action: "quick_add", kind: "task", title: `Seguimiento correo: ${sel.subject.slice(0, 80)} (${sel.sender.slice(0, 40)})` }),
        }).then(() => {
          const note = document.getElementById("ljEmailActionNote");
          if (note) { note.style.display = "block"; note.textContent = "📌 Agregado a Tareas & CEO Copilot."; }
          if (window.LJCopilot) window.LJCopilot.syncFromServer();
        });
      };
      const dlBtn = document.getElementById("ljDelCleanEmailBtn");
      if (dlBtn) dlBtn.onclick = () => {
        fetch("/api/assistant/item_action", {
          method: "POST", headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ action: "remove", kind: "email", id: sel.id }),
        }).then(() => renderCleanEmailHub());
      };
    }

    const newBtn = document.getElementById("ljNewMailSendBtn");
    if (newBtn) newBtn.onclick = () => {
      const to = String((document.getElementById("ljNewMailTo") || {}).value || "").trim();
      const subj = String((document.getElementById("ljNewMailSubj") || {}).value || "Mensaje Ejecutivo").trim() || "Mensaje Ejecutivo";
      const body = String((document.getElementById("ljNewMailBody") || {}).value || "").trim();
      if (!to || !body) {
        if (typeof window.showToast === "function") window.showToast("⚠️ Completa destinatario y mensaje.");
        return;
      }
      newBtn.disabled = true;
      fetch("/api/assistant/item_action", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ action: "approve_send", kind: "email", channel: "email", target: to, draft_text: `${subj}\n\n${body}` }),
      }).then(async (r) => {
        const res = await r.json().catch(() => ({}));
        const okMail = !!(r.ok && res && res.ok === true && (!res.dispatch || res.dispatch.ok !== false));
        if (!okMail) {
          if (typeof window.showToast === "function") window.showToast("❌ No se envió: " + ((res && res.error) || `HTTP ${r.status}`));
          return;
        }
        if (typeof window.showToast === "function") window.showToast("✉️ Correo enviado a " + to);
        renderCleanEmailHub();
      }).catch(() => {
        if (typeof window.showToast === "function") window.showToast("❌ Error de red al enviar correo.");
      }).finally(() => { newBtn.disabled = false; });
    };
  }
  window.ljRefreshCleanEmail = () => renderCleanEmailHub(true);

  // ───────────────────────────────────────────────────────────────────────────
  // 6. Clean TEXTS Hub (`#pane-texts` — WhatsApp · Telegram · SMS Filters)
  // ───────────────────────────────────────────────────────────────────────────
  function renderCleanTextsHub() {
    const pane = document.getElementById("pane-texts");
    if (!pane) return;

    Promise.all([
      fetch("/api/texts/inbox?company=all").then((r) => r.json()).catch(() => ({ messages: [] })),
      fetch("/api/whatsapp/bridge_status").then((r) => r.json()).catch(() => null),
    ]).then(([tData, wa]) => {
      UI_STATE.waStatus = wa;
      const list = [];
      (tData.messages || []).forEach((m) => {
        let ch = (m.channel || "telegram").toLowerCase();
        if (ch !== "whatsapp" && ch !== "sms") ch = "telegram";
        list.push({
          id: m.id,
          channel: ch,
          contact: m.contact_name || m.contact_phone || "Contacto",
          target: m.contact_phone || "",
          company: m.company || "all",
          incoming: m.message_text || "",
          draft: m.ai_draft_reply || m.message_text || "",
          status: (["sent", "replied", "accepted", "delivered"].includes(String(m.status || "").toLowerCase())) ? "sent" : "pending",
        });
      });
      UI_STATE.textsCache = list;
      const pCount = list.filter((x) => x.status !== "sent").length;
      const bEl = document.getElementById("wtBadgeText");
      if (bEl) bEl.textContent = String(pCount);
      paintTextsSplit(pane);
    });
  }

  function paintTextsSplit(pane) {
    const allTx = UI_STATE.textsCache;
    const cntCh = {
      all: allTx.length,
      whatsapp: allTx.filter((m) => m.channel === "whatsapp").length,
      telegram: allTx.filter((m) => m.channel === "telegram").length,
      sms: allTx.filter((m) => m.channel === "sms").length,
    };

    const q = UI_STATE.textSearch.toLowerCase();
    const filtered = allTx.filter((m) => {
      if (UI_STATE.textChannelFilter !== "all" && m.channel !== UI_STATE.textChannelFilter) return false;
      if (UI_STATE.textFilter === "pending" && m.status === "sent") return false;
      if (UI_STATE.textFilter === "sent" && m.status !== "sent") return false;
      if (q && !(m.contact + " " + m.incoming + " " + m.draft).toLowerCase().includes(q)) return false;
      return true;
    }).slice(0, 30);

    if (UI_STATE.selectedTextIdx >= filtered.length) UI_STATE.selectedTextIdx = 0;
    const sel = filtered[UI_STATE.selectedTextIdx] || null;
    const mdBridge = (UI_STATE.waStatus && UI_STATE.waStatus.multidevice_bridge) || {};

    pane.innerHTML = `
      <div style="max-width:1440px;margin:12px auto 72px;padding:0 16px">
        <div class="lj-sync-strip">
          <div class="lj-sync-pills">
            <span class="lj-sync-chip"><span class="lj-sem ok" style="font-size:9px">TELEGRAM</span> @Pegantebot &amp; @ceojefesitobot en vivo</span>
            <span class="lj-sync-chip"><span class="lj-sem ${mdBridge.connection === "connected" ? "ok" : "warn"}" style="font-size:9px">WHATSAPP</span> WhatsApp Multi-Device (Sin Meta) · Estado: ${esc(mdBridge.connection || "pendiente_vincular")}</span>
            <span class="lj-sync-chip"><span class="lj-sem warn" style="font-size:9px">SMS</span> Telnyx / Twilio (${cntCh.sms} hilos)</span>
          </div>
          <a href="/conectar" target="_blank" class="lj-mini-btn pri" style="text-decoration:none">🔗 Vincular QR / Canales</a>
        </div>

        <div class="lj-split-hub">
          <div class="lj-list-pane">
            <div class="lj-list-top">
              <div style="display:flex;justify-content:space-between;align-items:center">
                <strong style="font-size:13.5px;color:var(--txt)">💬 Mensajes (${filtered.length})</strong>
                <button type="button" class="lj-mini-btn" onclick="ljRefreshCleanTexts()">🔄</button>
              </div>
              <input class="lj-search-in" id="ljTextSearchIn" placeholder="Buscar contacto o mensaje…" value="${esc(UI_STATE.textSearch)}">
              <div class="lj-filter-row" title="Filtrar por Canal">
                <button type="button" class="lj-fpill ${UI_STATE.textChannelFilter === "all" ? "active" : ""}" data-tch="all">Todos (${cntCh.all})</button>
                <button type="button" class="lj-fpill ${UI_STATE.textChannelFilter === "whatsapp" ? "active" : ""}" data-tch="whatsapp">WhatsApp (${cntCh.whatsapp})</button>
                <button type="button" class="lj-fpill ${UI_STATE.textChannelFilter === "telegram" ? "active" : ""}" data-tch="telegram">Telegram (${cntCh.telegram})</button>
                <button type="button" class="lj-fpill ${UI_STATE.textChannelFilter === "sms" ? "active" : ""}" data-tch="sms">SMS (${cntCh.sms})</button>
              </div>
              <div class="lj-filter-row">
                <button type="button" class="lj-fpill ${UI_STATE.textFilter === "pending" ? "active" : ""}" data-tf="pending">Pendientes</button>
                <button type="button" class="lj-fpill ${UI_STATE.textFilter === "all" ? "active" : ""}" data-tf="all">Todos</button>
                <button type="button" class="lj-fpill ${UI_STATE.textFilter === "sent" ? "active" : ""}" data-tf="sent">Enviados</button>
              </div>
            </div>
            <div class="lj-list-scroll">
              ${filtered.length ? filtered.map((m, i) => `
                <button type="button" class="lj-item-row ${i === UI_STATE.selectedTextIdx ? "selected" : ""}" data-tidx="${i}">
                  <div class="lj-item-top">
                    <span class="lj-item-sender">${esc(m.contact)}</span>
                    <span class="lj-sem ${m.status === "sent" ? "ok" : "warn"}" style="font-size:9px;padding:1px 6px">${esc(m.channel.toUpperCase())}</span>
                  </div>
                  <div class="lj-item-prev">${esc(m.incoming.slice(0, 95))}</div>
                </button>`).join("") : `<div class="muted" style="padding:14px;font-size:12px">Sin mensajes en ${esc(UI_STATE.textChannelFilter.toUpperCase())} con este filtro.</div>`}
            </div>
          </div>

          <div class="lj-detail-pane">
            ${sel ? `
              <div style="display:flex;justify-content:space-between;align-items:center;border-bottom:1px solid var(--hair);padding-bottom:12px">
                <div>
                  <div style="font-size:16.5px;font-weight:900;color:var(--txt)">${esc(sel.contact)}</div>
                  <div class="muted" style="font-size:12px">Canal: <b>${esc(sel.channel.toUpperCase())}</b> · ${esc(sel.target || sel.company)}</div>
                </div>
                <span class="lj-sem ${sel.status === "sent" ? "ok" : "warn"}">${sel.status === "sent" ? "✓ ENVIADO" : "BORRADOR LISTO"}</span>
              </div>

              <div>
                <div class="muted" style="font-size:10.5px;font-weight:800;text-transform:uppercase;margin-bottom:6px">Mensaje / Contexto</div>
                <div class="lj-msg-bubble">${esc(sel.incoming)}</div>
              </div>

              <div>
                <div class="muted" style="font-size:10.5px;font-weight:800;text-transform:uppercase;margin-bottom:6px">✍️ Respuesta Preparada (Editable)</div>
                <textarea id="ljCleanTextReplyBox" class="lj-reply-box">${esc(sel.draft)}</textarea>
              </div>

              <div style="display:flex;gap:8px;flex-wrap:wrap">
                <button type="button" class="lj-mini-btn pri" id="ljApproveCleanTextBtn">✓ Aprobar y Enviar</button>
                <button type="button" class="lj-mini-btn" id="ljListenCleanTextBtn">🔊 Escuchar</button>
                <button type="button" class="lj-mini-btn" id="ljFollowCleanTextBtn">📌 Seguimiento</button>
              </div>
              <div id="ljTextActionNote" style="display:none;padding:8px 12px;border-radius:10px;background:rgba(16,185,129,0.14);border:1px solid var(--ok);font-size:12px;color:var(--txt)"></div>
            ` : `<div class="muted" style="padding:20px">Selecciona una conversación de la izquierda o cambia el filtro de canal.</div>`}

            <details class="lj-details-clean">
              <summary>💬 Enviar Mensaje Nuevo a WhatsApp / Telegram / SMS</summary>
              <div style="display:flex;gap:8px;flex-wrap:wrap;margin-top:10px">
                <select id="ljNewTxtChannel" class="lj-search-in" style="max-width:135px">
                  <option value="whatsapp">WhatsApp</option>
                  <option value="telegram">Telegram</option>
                  <option value="sms">SMS</option>
                </select>
                <input id="ljNewTxtTarget" class="lj-search-in" style="max-width:200px" placeholder="Destinatario o teléfono…">
                <input id="ljNewTxtMsg" class="lj-search-in" style="flex:1;min-width:180px" placeholder="Escribe el mensaje…">
                <button type="button" class="lj-mini-btn pri" id="ljNewTxtSendBtn">Enviar</button>
              </div>
            </details>
          </div>
        </div>
      </div>
    `;

    const sIn = document.getElementById("ljTextSearchIn");
    if (sIn) sIn.oninput = (e) => { UI_STATE.textSearch = e.target.value; paintTextsSplit(pane); };
    pane.querySelectorAll("[data-tch]").forEach((b) => {
      b.onclick = () => { UI_STATE.textChannelFilter = b.dataset.tch; UI_STATE.selectedTextIdx = 0; paintTextsSplit(pane); };
    });
    pane.querySelectorAll("[data-tf]").forEach((b) => {
      b.onclick = () => { UI_STATE.textFilter = b.dataset.tf; UI_STATE.selectedTextIdx = 0; paintTextsSplit(pane); };
    });
    pane.querySelectorAll("[data-tidx]").forEach((b) => {
      b.onclick = () => {
        UI_STATE.selectedTextIdx = Number(b.dataset.tidx);
        const m = filtered[UI_STATE.selectedTextIdx];
        if (m) {
          fetch("/api/audit/log_read", {
            method: "POST", headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ action: "read_text", title: `Leído mensaje de ${m.contact || ""}`, detail: `${m.channel || "text"}: ${(m.incoming || "").slice(0, 120)}`, entity_type: "text_message", entity_id: String(m.id || ""), channel: String(m.channel || "texts") }),
          }).catch(() => {});
        }
        paintTextsSplit(pane);
      };
    });
    requestAnimationFrame(fitEmailListToViewportDock);
    setTimeout(fitEmailListToViewportDock, 120);

    if (sel) {
      const appBtn = document.getElementById("ljApproveCleanTextBtn");
      if (appBtn) appBtn.onclick = () => {
        const note = document.getElementById("ljTextActionNote");
        const boxNow = document.getElementById("ljCleanTextReplyBox");
        const body = boxNow ? boxNow.value : "";
        const trimmed = String(body || "").trim();
        if (!trimmed) {
          if (note) {
            note.style.display = "block";
            note.style.background = "rgba(239,68,68,0.12)";
            note.style.borderColor = "#ef4444";
            note.textContent = "⚠️ Escribe un mensaje antes de enviar.";
          }
          return;
        }
        appBtn.disabled = true; appBtn.textContent = "Enviando…";
        const p = fetch("/api/texts/approve_send", {
          method: "POST", headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ id: sel.id, body: trimmed }),
        });
        p.then(async (r) => {
          const res = await r.json().catch(() => ({}));
          const okSend = !!(r.ok && res && res.ok === true && ["sent", "accepted", "delivered"].includes(String(res.status || "").toLowerCase()));
          if (!okSend) {
            if (note) {
              note.style.display = "block";
              note.style.background = "rgba(239,68,68,0.12)";
              note.style.borderColor = "#ef4444";
              note.textContent = "❌ Error al enviar mensaje: " + ((res && res.error) || `HTTP ${r.status}`);
            }
            return;
          }
          sel.status = String(res.status).toLowerCase(); sel.draft = trimmed;
          const fTag = (res && res.followup_id) ? ` (${res.followup_id} · Recordatorio ${res.reminder_id || "activo"})` : "";
          const lbl = sel.status === "accepted" ? "🟡 Mensaje aceptado (confirmación pendiente)" : "✅ Mensaje enviado";
          if (note) {
            note.style.display = "block";
            note.style.background = "rgba(16,185,129,0.14)";
            note.style.borderColor = "var(--ok)";
            note.textContent = `${lbl} · Registrado en Bitácora + Seguimiento${fTag}.`;
          }
          if (window.LJCopilot) window.LJCopilot.syncFromServer();
          refreshLivePaneBadges();
        }).catch(() => {
          if (note) {
            note.style.display = "block";
            note.style.background = "rgba(239,68,68,0.12)";
            note.style.borderColor = "#ef4444";
            note.textContent = "❌ Error de red. Tu borrador quedó guardado.";
          }
        }).finally(() => { appBtn.disabled = false; appBtn.textContent = "✓ Aprobar y Enviar"; });
      };
      const lBtn = document.getElementById("ljListenCleanTextBtn");
      if (lBtn) lBtn.onclick = () => {
        const bx = document.getElementById("ljCleanTextReplyBox");
        const toRead = bx ? bx.value : sel.draft;
        if (window.LJ && window.LJ.speak && String(toRead || "").trim()) window.LJ.speak(toRead, false, "es");
      };
      const fBtn = document.getElementById("ljFollowCleanTextBtn");
      if (fBtn) fBtn.onclick = () => {
        fetch("/api/assistant/item_action", {
          method: "POST", headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ action: "quick_add", kind: "task", title: `Seguimiento mensaje ${sel.contact}: ${sel.incoming.slice(0, 70)}` }),
        }).then(() => {
          const note = document.getElementById("ljTextActionNote");
          if (note) { note.style.display = "block"; note.textContent = "📌 Seguimiento agregado a Tareas."; }
          if (window.LJCopilot) window.LJCopilot.syncFromServer();
        });
      };
    }

    const ntBtn = document.getElementById("ljNewTxtSendBtn");
    if (ntBtn) ntBtn.onclick = () => {
      const ch = (document.getElementById("ljNewTxtChannel") || {}).value || "telegram";
      const tg = String((document.getElementById("ljNewTxtTarget") || {}).value || "Grupo Ejecutivo").trim();
      const mg = String((document.getElementById("ljNewTxtMsg") || {}).value || "").trim();
      if (!tg || !mg) {
        if (typeof window.showToast === "function") window.showToast("⚠️ Completa destinatario y mensaje.");
        return;
      }
      ntBtn.disabled = true;
      const req = ch === "whatsapp"
        ? fetch("/api/assistant/item_action", {
            method: "POST", headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ action: "approve_send", kind: "whatsapp_reply", channel: "whatsapp", target: tg, draft_text: mg }),
          })
        : fetch("/api/texts/send", {
            method: "POST", headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ to_phone: tg, message: mg, channel: ch, contact_name: tg }),
          });
      req.then(async (r) => {
        const res = await r.json().catch(() => ({}));
        const stLow = String((res && res.status) || "").toLowerCase();
        const okTxt = !!(r.ok && res && res.ok === true && ["sent", "accepted", "delivered"].includes(stLow));
        if (!okTxt) {
          if (typeof window.showToast === "function") window.showToast("❌ No se envió: " + ((res && res.error) || `HTTP ${r.status}`));
          return;
        }
        const lbl = stLow === "accepted" ? "aceptado (pendiente entrega)" : "enviado";
        if (typeof window.showToast === "function") window.showToast(`💬 ${ch.toUpperCase()} ${lbl} a ${tg}`);
        renderCleanTextsHub();
        refreshLivePaneBadges();
      }).catch(() => {
        if (typeof window.showToast === "function") window.showToast("❌ Error de red al enviar mensaje.");
      }).finally(() => { ntBtn.disabled = false; });
    };
  }
  window.ljRefreshCleanTexts = renderCleanTextsHub;

  // ───────────────────────────────────────────────────────────────────────────
  // 7. Clean Visual TASKS · CALENDAR · MEETINGS · REMINDERS Hub (`#pane-tasks_cal`)
  // ───────────────────────────────────────────────────────────────────────────
  function renderCleanPlannerHub() {
    const pane = document.getElementById("pane-tasks_cal");
    if (!pane) return;

    Promise.all([
      fetch("/api/assistant/queue").then((r) => r.json()).catch(() => ({})),
      fetch("/api/meetings").then((r) => r.json()).catch(() => ({ meetings: [] })),
      fetch("/api/os/meeting_prep?hours=48").then((r) => r.json()).catch(() => ({ dossiers: [] })),
      fetch("/api/calendar/settings").then((r) => r.json()).catch(() => ({ sms_reminder_30m: true, auto_confirm_attendees: true })),
      fetch("/api/google/status").then((r) => r.json()).catch(() => ({ calendar_connected: false })),
    ]).then(([q, mData, prepData, calCfg, gStat]) => {
      const tasks = q.tasks || [];
      const events = (q.calendar || []).slice().sort((a, b) => String(a.date + " " + a.time).localeCompare(String(b.date + " " + b.time)));
      const reminders = q.reminders || [];
      const meetings = mData.meetings || mData.items || [];
      const dossiers = prepData.dossiers || [];
      const calConnected = !!(gStat && gStat.calendar_connected);
      const sms30 = calCfg && calCfg.sms_reminder_30m !== false;
      const autoConf = !!(calCfg && calCfg.auto_confirm_attendees);

      const bEl = document.getElementById("wtBadgePlan");
      if (bEl) bEl.textContent = String(tasks.length + events.length + reminders.length);

      const grouped = {};
      events.forEach((ev) => {
        const d = ev.date || "Sin fecha";
        grouped[d] = grouped[d] || [];
        grouped[d].push(ev);
      });
      const calHtml = Object.keys(grouped).length ? Object.keys(grouped).map((dt) => `
        <div class="lj-date-lbl">${esc(dt)}</div>
        ${grouped[dt].map((ev) => `
          <div class="lj-cal-row" style="flex-wrap:wrap">
            <span class="lj-time-chip">${esc(ev.time || "Todo día")}</span>
            <div style="flex:1;min-width:180px">
              <div style="font-size:13px;font-weight:800;color:var(--txt)">${esc(ev.title)}</div>
              ${ev.attendees ? `<div class="muted" style="font-size:11px;margin-top:2px">👥 ${esc(ev.attendees)} ${ev.attendees_confirmed ? '<span class="lj-sem ok" style="font-size:9px">CONFIRMADO</span>' : ''}</div>` : ""}
              ${ev.notes ? `<div class="muted" style="font-size:11px;margin-top:2px">${esc(String(ev.notes).slice(0, 120))}</div>` : ""}
            </div>
            <div style="display:flex;gap:5px;align-items:center;flex-wrap:wrap">
              ${ev.attendees ? `<button type="button" class="lj-mini-btn" data-cal-confirm="${esc(ev.id)}" title="Confirmar asistentes por SMS/Email">✅ Confirmar</button>` : ""}
              <button type="button" class="lj-mini-btn" data-cal-rem30="${esc(ev.id)}" title="Enviar recordatorio SMS 30m">${ev.reminder_30m_sent ? "📲 Enviado" : "📲 SMS 30m"}</button>
              <button type="button" class="lj-del-x" data-pact="remove" data-pkind="event" data-pid="${esc(ev.id)}" title="Cancelar evento">✕</button>
            </div>
          </div>`).join("")}
      `).join("") : `<div class="muted" style="font-size:12px;line-height:1.5">Sin citas reales todavía (cero datos falsos). Conecta tu <b>Google Calendar</b> en <a href="/conectar" target="_blank" style="color:var(--acc);font-weight:700">/conectar ↗</a> o crea una cita interactiva arriba.</div>`;

      const tasksHtml = tasks.length ? tasks.map((t) => {
        const done = t.status === "done";
        return `
          <div class="lj-task-row">
            <button type="button" class="lj-check-btn ${done ? "done" : ""}" data-pact="done" data-pkind="task" data-pid="${esc(t.id)}" title="Completar">${done ? "✓" : ""}</button>
            <div style="flex:1;min-width:0">
              <div style="font-size:13px;font-weight:700;color:var(--txt);${done ? "text-decoration:line-through;opacity:.6" : ""}">${esc(t.title)}</div>
              <div class="muted" style="font-size:11px;margin-top:2px">${t.due ? "Vence: " + esc(t.due) + " · " : ""}${esc((t.company || "all").toUpperCase())}</div>
            </div>
            <button type="button" class="lj-mini-btn" style="background:#fef08a;color:#422006;border-color:#ca8a04;font-weight:800" onclick="window.LJYellowNote && window.LJYellowNote.openForTask('${esc(t.id)}')" title="Abrir / Fijar Checklist en Nota Amarilla en Pantalla">📒 Checklist</button>
            <button type="button" class="lj-del-x" data-pact="remove" data-pkind="task" data-pid="${esc(t.id)}" title="Eliminar tarea">✕</button>
          </div>`;
      }).join("") : `<div class="muted" style="font-size:12px">Todas las tareas al día.</div>`;

      const meetingsHtml = meetings.length ? meetings.map((m) => `
        <div class="lj-meet-card">
          <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;width:100%">
            <b style="font-size:13.5px;color:var(--txt)">${esc(m.title || "Reunión Ejecutiva")}</b>
            <span class="lj-sem ok" style="font-size:9.5px">${esc((m.company || "CEO").toUpperCase())}</span>
          </div>
          ${m.attendees ? `<div class="muted" style="font-size:11.5px">👥 ${esc(m.attendees)}</div>` : ""}
          <div style="font-size:12px;color:var(--txt2);line-height:1.45">${esc(String(m.summary || "").slice(0, 220))}</div>
          ${m.action_items ? `<div style="font-size:11.5px;padding:6px 9px;border-radius:8px;background:var(--panel);border-left:3px solid var(--acc);color:var(--txt)"><b>Compromisos:</b> ${esc(m.action_items)}</div>` : ""}
          <div style="display:flex;gap:6px;margin-top:2px">
            <button type="button" class="lj-mini-btn" onclick="ljMeetingToTask('${esc(String(m.action_items || m.title).replace(/'/g, ""))}')">+ Pasar a Tarea</button>
          </div>
        </div>`).join("") : `<div class="muted" style="font-size:12px">Sin actas de reuniones registradas aún.</div>`;

      const remHtml = reminders.length ? reminders.map((r) => `
        <div class="lj-task-row" style="align-items:center">
          <span class="lj-time-chip">⏰ ${esc(String(r.trigger_time || "").slice(-5) || "Hoy")}</span>
          <div style="flex:1;min-width:0">
            <div style="font-size:12.5px;font-weight:700;color:var(--txt)">${esc(r.title)}</div>
            <div class="muted" style="font-size:11px">${esc(r.trigger_time || "")}</div>
          </div>
          <button type="button" class="lj-mini-btn" data-pact="snooze" data-pkind="reminder" data-pid="${esc(r.id)}">+1h</button>
          <button type="button" class="lj-check-btn" data-pact="done" data-pkind="reminder" data-pid="${esc(r.id)}" title="Hecho">✓</button>
          <button type="button" class="lj-del-x" data-pact="remove" data-pkind="reminder" data-pid="${esc(r.id)}" title="Quitar">✕</button>
        </div>`).join("") : `<div class="muted" style="font-size:12px">Sin recordatorios activos.</div>`;

      const dossiersHtml = dossiers.length ? dossiers.map((ds) => `
        <div class="lj-meet-card">
          <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;width:100%">
            <b style="font-size:13.5px;color:var(--txt)">📋 ${esc(ds.title || "Reunión")} (${esc(ds.date || "")} ${esc(ds.time || "")})</b>
            <span class="lj-sem ok" style="font-size:9.5px">${esc((ds.company || "CEO").toUpperCase())}</span>
          </div>
          <div class="muted" style="font-size:11.5px">Tareas abiertas: <b>${(ds.related_tasks || []).length}</b> · Correos vinculados: <b>${(ds.related_emails || []).length}</b> · Memoria: <b>${(ds.related_memories || []).length}</b></div>
          ${(ds.related_tasks || []).map((t) => `<div style="font-size:11.5px;color:var(--txt2)">✅ ${esc(t.title)}</div>`).join("")}
          ${(ds.related_emails || []).map((e) => `<div style="font-size:11.5px;color:var(--txt2)">✉️ ${esc(e.sender)}: ${esc(e.subject)}</div>`).join("")}
          ${(ds.related_memories || []).map((m) => `<div style="font-size:11.5px;color:var(--acc)">🧠 ${esc(m.content)}</div>`).join("")}
        </div>`).join("") : `<div class="muted" style="font-size:12px">Sin dossiers próximos en las siguientes 48h.</div>`;

      const st = UI_STATE.plannerSubTab;
      const showCal = st === "all" || st === "calendar";
      const showTasks = st === "all" || st === "tasks";
      const showMeet = st === "all" || st === "meetings";
      const showRem = st === "all" || st === "reminders";
      const showPrep = st === "all" || st === "prep";

      pane.innerHTML = `
        <div style="max-width:1440px;margin:14px auto 32px;padding:0 16px;display:flex;flex-direction:column;gap:14px">
          <div style="background:var(--panel);border:1px solid var(--hair);border-radius:16px;padding:14px 16px;display:flex;flex-direction:column;gap:10px">
            <div style="display:flex;justify-content:space-between;align-items:center;gap:10px;flex-wrap:wrap">
              <div class="lj-filter-row">
                <button type="button" class="lj-fpill ${st === "all" ? "active" : ""}" data-pst="all">Vista Unificada</button>
                <button type="button" class="lj-fpill ${st === "calendar" ? "active" : ""}" data-pst="calendar">📅 Calendario (${events.length})</button>
                <button type="button" class="lj-fpill ${st === "tasks" ? "active" : ""}" data-pst="tasks">✅ Tareas (${tasks.length})</button>
                <button type="button" class="lj-fpill ${st === "prep" ? "active" : ""}" data-pst="prep">📋 Prep Dossiers (${dossiers.length})</button>
                <button type="button" class="lj-fpill ${st === "meetings" ? "active" : ""}" data-pst="meetings">🤝 Reuniones (${meetings.length})</button>
                <button type="button" class="lj-fpill ${st === "reminders" ? "active" : ""}" data-pst="reminders">⏰ Recordatorios (${reminders.length})</button>
              </div>
              <div style="display:flex;gap:7px;flex-wrap:wrap">
                <button type="button" class="lj-mini-btn" style="background:#fef08a;color:#422006;border-color:#ca8a04;font-weight:800" onclick="window.LJYellowNote && window.LJYellowNote.openForTask()">📒 Nota Amarilla Grande</button>
                <button type="button" class="lj-mini-btn" onclick="window.LJYellowNote && window.LJYellowNote.openWebResearch()">🌐 Internet &amp; Docs</button>
                <button type="button" class="lj-mini-btn" id="ljPlanPreviewTbBtn">🔍 Preview Timeblock</button>
                <button type="button" class="lj-mini-btn pri" id="ljPlanAutoFillBtn">⚡ Timeblock Sin Conflictos</button>
                <a class="lj-mini-btn" href="/api/calendar.ics?space=all" target="_blank" style="text-decoration:none">📲 .ics</a>
                <button type="button" class="lj-mini-btn" onclick="ljRefreshCleanPlanner()">🔄</button>
              </div>
            </div>
            <div id="ljPlanTbPreviewNote" style="display:none;padding:8px 12px;border-radius:10px;background:var(--inset);border:1px solid var(--hair);font-size:12px;color:var(--txt)"></div>
            <div style="display:flex;gap:10px;flex-wrap:wrap;align-items:center;padding:8px 12px;border-radius:10px;background:var(--inset);border:1px solid var(--hair);font-size:11.5px">
              <span class="lj-sem ${calConnected ? "ok" : "warn"}" style="font-size:9.5px">${calConnected ? "✅ GOOGLE CALENDAR EN VIVO" : "⏳ GOOGLE CALENDAR PENDIENTE"}</span>
              <a href="/conectar" target="_blank" style="color:var(--acc);font-weight:700;text-decoration:none">🔗 Conectar Google Calendar ↗</a>
              <button type="button" class="lj-mini-btn" id="ljCalSyncNowBtn">🔄 Sincronizar Calendar</button>
              <label style="display:inline-flex;align-items:center;gap:5px;cursor:pointer;font-weight:700"><input type="checkbox" id="ljCalSms30Chk" ${sms30 ? "checked" : ""}> 📲 Recordatorio SMS 30m antes</label>
              <label style="display:inline-flex;align-items:center;gap:5px;cursor:pointer;font-weight:700"><input type="checkbox" id="ljCalAutoConfChk" ${autoConf ? "checked" : ""}> ✅ Auto-confirmar asistentes</label>
            </div>
            <div style="display:flex;gap:7px;flex-wrap:wrap">
              <select id="ljPlanAddKind" class="lj-search-in" style="width:140px">
                <option value="event">📅 Cita Calendario</option>
                <option value="task">✅ Tarea</option>
                <option value="reminder">⏰ Recordatorio</option>
              </select>
              <input id="ljPlanAddTitle" class="lj-search-in" style="flex:1;min-width:190px" placeholder="Título (ej. Reunión revisión cámaras con Jasmel)…">
              <input id="ljPlanAddDate" type="date" class="lj-search-in" style="width:138px" value="${new Date().toISOString().slice(0, 10)}">
              <input id="ljPlanAddTime" type="time" class="lj-search-in" style="width:108px" value="10:00">
              <input id="ljPlanAddAtt" class="lj-search-in" style="width:200px" placeholder="Asistentes (correo o +1…)">
              <button type="button" class="lj-mini-btn pri" id="ljPlanAddBtn">+ Agregar</button>
            </div>
          </div>

          <div class="lj-planner-grid" style="${st !== "all" ? "grid-template-columns:1fr" : ""}">
            ${showCal ? `<div class="lj-planner-col"><div class="lj-planner-col-hdr"><h4>📅 Calendario (${events.length})</h4><span class="muted" style="font-size:11px">Agrupado por fecha</span></div>${calHtml}</div>` : ""}
            ${showTasks ? `<div class="lj-planner-col"><div class="lj-planner-col-hdr"><h4>✅ Tareas Abiertas (${tasks.length})</h4><span class="muted" style="font-size:11px">Clic en ✓ para completar</span></div>${tasksHtml}</div>` : ""}
            ${showPrep ? `<div class="lj-planner-col"><div class="lj-planner-col-hdr"><h4>📋 Pre-Meeting Dossiers (${dossiers.length})</h4><span class="muted" style="font-size:11px">Tareas + Correos + Memoria</span></div>${dossiersHtml}</div>` : ""}
            ${showMeet ? `<div class="lj-planner-col"><div class="lj-planner-col-hdr"><h4>🤝 Reuniones &amp; Actas (${meetings.length})</h4><span class="muted" style="font-size:11px">Resumen + compromisos</span></div>${meetingsHtml}</div>` : ""}
            ${showRem ? `<div class="lj-planner-col"><div class="lj-planner-col-hdr"><h4>⏰ Recordatorios (${reminders.length})</h4><span class="muted" style="font-size:11px">Posponer o completar</span></div>${remHtml}</div>` : ""}
          </div>
        </div>
      `;

      pane.querySelectorAll("[data-pst]").forEach((b) => {
        b.onclick = () => { UI_STATE.plannerSubTab = b.dataset.pst; renderCleanPlannerHub(); };
      });
      pane.querySelectorAll("[data-pact]").forEach((b) => {
        b.onclick = () => {
          fetch("/api/assistant/item_action", {
            method: "POST", headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ action: b.dataset.pact, kind: b.dataset.pkind, id: b.dataset.pid, minutes: 60 }),
          }).then(() => {
            renderCleanPlannerHub();
            if (window.LJCopilot) window.LJCopilot.syncFromServer();
          });
        };
      });

      const addBtn = document.getElementById("ljPlanAddBtn");
      const addIn = document.getElementById("ljPlanAddTitle");
      const doAdd = () => {
        const title = (addIn && addIn.value || "").trim();
        if (!title) return;
        const kind = (document.getElementById("ljPlanAddKind") || {}).value || "event";
        if (kind === "event") {
          const dtVal = (document.getElementById("ljPlanAddDate") || {}).value || new Date().toISOString().slice(0, 10);
          const tmVal = (document.getElementById("ljPlanAddTime") || {}).value || "10:00";
          const attVal = (document.getElementById("ljPlanAddAtt") || {}).value || "";
          fetch("/api/calendar/create", {
            method: "POST", headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ title, date: dtVal, time: tmVal, attendees: attVal }),
          }).then(() => {
            if (addIn) addIn.value = "";
            const attEl = document.getElementById("ljPlanAddAtt");
            if (attEl) attEl.value = "";
            renderCleanPlannerHub();
            if (window.LJCopilot) window.LJCopilot.syncFromServer();
          });
          return;
        }
        fetch("/api/assistant/item_action", {
          method: "POST", headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ action: "quick_add", kind, title }),
        }).then(() => {
          if (addIn) addIn.value = "";
          renderCleanPlannerHub();
          if (window.LJCopilot) window.LJCopilot.syncFromServer();
        });
      };
      if (addBtn) addBtn.onclick = doAdd;
      if (addIn) addIn.onkeydown = (e) => { if (e.key === "Enter") { e.preventDefault(); doAdd(); } };

      const syncCalBtn = document.getElementById("ljCalSyncNowBtn");
      if (syncCalBtn) syncCalBtn.onclick = () => {
        syncCalBtn.textContent = "⏳ Sincronizando…";
        fetch("/api/calendar/sync", { method: "POST", headers: { "Content-Type": "application/json" }, body: "{}" })
          .then(() => renderCleanPlannerHub());
      };
      const sms30Chk = document.getElementById("ljCalSms30Chk");
      const autoConfChk = document.getElementById("ljCalAutoConfChk");
      const saveCalCfg = () => {
        fetch("/api/calendar/settings", {
          method: "POST", headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            sms_reminder_30m: !!(sms30Chk && sms30Chk.checked),
            auto_confirm_attendees: !!(autoConfChk && autoConfChk.checked),
          }),
        });
      };
      if (sms30Chk) sms30Chk.onchange = saveCalCfg;
      if (autoConfChk) autoConfChk.onchange = saveCalCfg;

      pane.querySelectorAll("[data-cal-confirm]").forEach((btn) => {
        btn.onclick = () => {
          btn.disabled = true;
          btn.textContent = "⏳ Enviando…";
          fetch("/api/calendar/confirm_attendees", {
            method: "POST", headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ id: btn.dataset.calConfirm }),
          }).then((r) => r.json().catch(() => ({}))).then((res) => {
            if (typeof window.showToast === "function") {
              window.showToast(res.ok ? `✅ Asistentes confirmados (${res.sent_count || 1}).` : `⚠️ No se pudo confirmar: ${res.error || "verifica asistentes/SMTP"}`);
            }
            renderCleanPlannerHub();
          });
        };
      });
      pane.querySelectorAll("[data-cal-rem30]").forEach((btn) => {
        btn.onclick = () => {
          btn.disabled = true;
          btn.textContent = "⏳ Enviando…";
          fetch("/api/calendar/reminder_30m", {
            method: "POST", headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ id: btn.dataset.calRem30 }),
          }).then((r) => r.json().catch(() => ({}))).then((res) => {
            if (typeof window.showToast === "function") {
              window.showToast(res.ok ? "📲 Recordatorio 30m enviado (SMS + Telegram)." : `⚠️ Error enviando recordatorio: ${res.error || "revisar canal"}`);
            }
            renderCleanPlannerHub();
          });
        };
      });

      const prevTbBtn = document.getElementById("ljPlanPreviewTbBtn");
      if (prevTbBtn) prevTbBtn.onclick = () => {
        fetch("/api/os/timeblock", {
          method: "POST", headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ apply: false, space: "all", max_blocks: 4 }),
        }).then((r) => r.json()).then((res) => {
          const note = document.getElementById("ljPlanTbPreviewNote");
          if (note) {
            note.style.display = "block";
            const items = (res.scheduled || []).map((b) => `${b.time} ${b.title}`).join(" · ");
            note.textContent = items ? `🔍 Preview sin guardar (${res.scheduled_count} bloques libres): ${items}` : "🔍 Sin bloques pendientes nuevos para hoy.";
          }
        });
      };

      const afBtn = document.getElementById("ljPlanAutoFillBtn");
      if (afBtn) afBtn.onclick = () => {
        fetch("/api/os/timeblock", {
          method: "POST", headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ apply: true, space: "all", max_blocks: 4 }),
        }).then(() => {
          renderCleanPlannerHub();
          if (window.LJCopilot) window.LJCopilot.syncFromServer();
        });
      };
    });
  }
  window.ljRefreshCleanPlanner = renderCleanPlannerHub;
  window.ljMeetingToTask = function (txt) {
    fetch("/api/assistant/item_action", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ action: "quick_add", kind: "task", title: txt.slice(0, 140) }),
    }).then(() => {
      renderCleanPlannerHub();
      if (window.LJCopilot) window.LJCopilot.syncFromServer();
    });
  };

  // ───────────────────────────────────────────────────────────────────────────
  // 8. Mount Tab Bar, More Dropdown, Back-to-Home Control & Hook Existing Navigation
  // ───────────────────────────────────────────────────────────────────────────
  function mount() {
    const hdr = document.querySelector("header");
    if (!hdr) { requestAnimationFrame(mount); return; }

    // Ensure body has zero sidebar padding
    document.body.classList.add("sidebar-collapsed");

    const backBtn = document.createElement("button");
    backBtn.type = "button";
    backBtn.id = "ljSubBackBtn";
    backBtn.textContent = "← Home";
    backBtn.onclick = () => setWorkspaceView("home");

    const curTitle = document.createElement("span");
    curTitle.id = "ljSubCurrentTitle";

    const logo = hdr.querySelector(".logo");
    if (logo && logo.nextSibling) {
      hdr.insertBefore(curTitle, logo.nextSibling);
      hdr.insertBefore(backBtn, logo.nextSibling);
    } else {
      hdr.prepend(curTitle);
      hdr.prepend(backBtn);
    }

    const tabBar = document.createElement("nav");
    tabBar.id = "ljWorkspaceTabs";
    tabBar.setAttribute("aria-label", "Main Pane Navigation");
    const tabsHtml = TABS_SPEC.map((item) => {
      if (item.sep) return `<span class="lj-wtab-sep"></span>`;
      return `<button type="button" class="lj-wtab ${item.id === "home" ? "active" : ""}" data-vid="${item.id}">${item.label}${item.badgeId ? `<span class="lj-wtab-badge" id="${item.badgeId}"></span>` : ""}</button>`;
    }).join("");

    const moreHtml = `
      <div class="lj-more-wrap">
        <button type="button" class="lj-wtab" id="ljMoreMenuBtn">⚙️ Más ▾</button>
        <div class="lj-more-menu" id="ljMoreMenu">
          <button type="button" class="lj-more-item" onclick="ljSetWorkspaceView('co:computer')">💻 Controlar Mi Computadora (PC/Mac)</button>
          <button type="button" class="lj-more-item" onclick="switchTab('notes_vault')">📝 Notas &amp; Memoria CEO</button>
          <button type="button" class="lj-more-item" onclick="switchTab('outcomes')">📈 Resultados &amp; Monitoreo</button>
          <button type="button" class="lj-more-item" onclick="switchTab('behavior')">🧠 Cerebro Conductual</button>
          <button type="button" class="lj-more-item" onclick="window.open('/conectar','_blank')">🔌 Conectar Cuentas (/conectar)</button>
          <button type="button" class="lj-more-item" onclick="switchTab('blogs')">📰 Periódico PDF &amp; Guías</button>
          <button type="button" class="lj-more-item" onclick="switchTab('assistant')">🎙️ Super Asistente</button>
          <button type="button" class="lj-more-item" onclick="window.open('/website','_blank')">🌐 Sitio Web Público</button>
          <button type="button" class="lj-more-item" onclick="window.open('/instagram','_blank')">📸 Instagram Studio</button>
        </div>
      </div>`;

    tabBar.innerHTML = tabsHtml + moreHtml;
    hdr.insertAdjacentElement("afterend", tabBar);

    // Mount Top Real-Time Countries Left-Scrolling Auto-Loop Ticker right above <header>
    if (!document.getElementById("ljCountryClockTicker")) {
      const WORLD_COUNTRIES = [
        { label: "🇺🇸 Miami (USA)", tz: "America/New_York" },
        { label: "🇨🇴 Colombia", tz: "America/Bogota" },
        { label: "🇵🇪 Perú", tz: "America/Lima" },
        { label: "🇪🇨 Ecuador", tz: "America/Guayaquil" },
        { label: "🇻🇪 Venezuela", tz: "America/Caracas" },
        { label: "🇧🇴 Bolivia", tz: "America/La_Paz" },
        { label: "🇨🇱 Chile", tz: "America/Santiago" },
        { label: "🇦🇷 Argentina", tz: "America/Argentina/Buenos_Aires" },
        { label: "🇧🇷 Brasil", tz: "America/Sao_Paulo" },
        { label: "🇺🇾 Uruguay", tz: "America/Montevideo" },
        { label: "🇵🇾 Paraguay", tz: "America/Asuncion" },
        { label: "🇲🇽 México", tz: "America/Mexico_City" },
        { label: "🇪🇸 España", tz: "Europe/Madrid" },
      ];
      const fmtClock = (tz) => {
        try {
          return new Intl.DateTimeFormat("en-US", {
            timeZone: tz,
            hour: "2-digit",
            minute: "2-digit",
            second: "2-digit",
            hour12: true,
          }).format(new Date());
        } catch (_) {
          return "--:--:--";
        }
      };
      const trackHtml = `<span class="lj-ticker-track">${WORLD_COUNTRIES.map((c) => `
        <span class="lj-ticker-item"><span>${c.label}</span><span class="lj-ticker-time" data-lj-tz="${c.tz}">${fmtClock(c.tz)}</span></span><span class="lj-ticker-dot">•</span>
      `).join("")}</span>`;
      const tickerEl = document.createElement("div");
      tickerEl.id = "ljCountryClockTicker";
      tickerEl.setAttribute("aria-label", "Hora en tiempo real por país");
      tickerEl.innerHTML = `<div class="lj-ticker-track-wrap">${trackHtml}${trackHtml}</div>`;
      hdr.insertAdjacentElement("beforebegin", tickerEl);

      setInterval(() => {
        const now = new Date();
        tickerEl.querySelectorAll("[data-lj-tz]").forEach((el) => {
          try {
            el.textContent = new Intl.DateTimeFormat("en-US", {
              timeZone: el.dataset.ljTz,
              hour: "2-digit",
              minute: "2-digit",
              second: "2-digit",
              hour12: true,
            }).format(now);
          } catch (_) {}
        });
      }, 1000);
    }

    const moreBtn = document.getElementById("ljMoreMenuBtn");
    const moreMenu = document.getElementById("ljMoreMenu");
    if (moreBtn && moreMenu) {
      moreBtn.onclick = (e) => {
        e.stopPropagation();
        moreMenu.classList.toggle("open");
      };
      document.addEventListener("click", () => moreMenu.classList.remove("open"));
    }

    tabBar.addEventListener("click", (ev) => {
      const btn = ev.target.closest(".lj-wtab");
      if (btn && btn.dataset.vid) setWorkspaceView(btn.dataset.vid);
    });

    const ov = document.getElementById("pane-overview");
    if (ov && !document.getElementById("ljCompanyFocusPane")) {
      const fp = document.createElement("div");
      fp.id = "ljCompanyFocusPane";
      ov.prepend(fp);
    }

    // Guard legacy DOM writers against null elements once Clean Workspace owns #pane-comms / #pane-texts / #pane-tasks_cal
    if (typeof window.renderCommsTab === "function") {
      const _origComms = window.renderCommsTab;
      window.renderCommsTab = function () {
        if (document.getElementById("commsDraftList")) return _origComms.apply(this, arguments);
      };
    }
    if (typeof window.loadTextsTelegramHub === "function") {
      const _origTexts = window.loadTextsTelegramHub;
      window.loadTextsTelegramHub = function () {
        if (document.getElementById("textsInboxList")) return _origTexts.apply(this, arguments);
      };
    }
    if (typeof window.renderTasksCalHub === "function") {
      const _origTasksCal = window.renderTasksCalHub;
      window.renderTasksCalHub = function () {
        if (document.getElementById("tasksCalGridContainer")) return _origTasksCal.apply(this, arguments);
      };
    }

    if (typeof window.switchTab === "function" && !window._origSwitchTab) {
      window._origSwitchTab = window.switchTab;
      window.switchTab = function (tabId) {
        if (tabId === "overview") {
          setWorkspaceView("home");
          return;
        }
        const knownTab = ["comms", "texts", "calls", "tasks_cal", "notes_vault", "outcomes", "behavior", "blogs", "assistant", "setup"].includes(tabId);
        if (knownTab) {
          setWorkspaceView("tab:" + tabId);
        } else {
          window.cur = "all";
          if (typeof window.setCurCompany === "function") try { window.setCurCompany("all"); } catch (_) {}
          window._origSwitchTab(tabId);
          UI_STATE.activeView = "tab:" + tabId;
          window.__ljActiveWorkspaceView = UI_STATE.activeView;
          document.body.classList.add("lj-subview-active");
          document.body.classList.remove("lj-company-focus");
          if (document.activeElement && document.activeElement.classList && document.activeElement.classList.contains("lj-wtab") && document.activeElement.dataset.vid !== UI_STATE.activeView) {
            try { document.activeElement.blur(); } catch (_) {}
          }
          document.querySelectorAll("#ljWorkspaceTabs .lj-wtab").forEach((b) => {
            b.classList.toggle("active", b.id === "ljMoreMenuBtn");
          });
          const ttlEl = document.getElementById("ljSubCurrentTitle");
          if (ttlEl) ttlEl.textContent = VIEW_TITLES["tab:" + tabId] || String(tabId).toUpperCase();
        }
      };
    }

    if (typeof window.selectCompanyFromMenu === "function" && !window._origSelectCompanyFromMenu) {
      window._origSelectCompanyFromMenu = window.selectCompanyFromMenu;
      window.selectCompanyFromMenu = function (id) {
        if (!id || id === "all") {
          setWorkspaceView("home");
          return;
        }
        if (id === "nexus") id = "saleinn";
        setWorkspaceView("co:" + id);
      };
    }

    const briefBtn = document.getElementById("headerPlayBriefBtn");
    if (briefBtn) briefBtn.textContent = "🔊 Escuchar Resultados";

    window.ljSetWorkspaceView = setWorkspaceView;

    function refreshActiveWorkspaceView(uiHints) {
      refreshLivePaneBadges();
      const v = UI_STATE.activeView || "home";
      let targetEl = null;
      if (v === "home") {
        renderHomeExtremities();
        targetEl = document.getElementById("ljExtremitiesResultsGrid") || document.getElementById("ceoDailyResultsSection");
      } else if (v === "tab:tasks_cal") {
        renderCleanPlannerHub();
        targetEl = document.getElementById("tasksCalGridContainer");
      } else if (v === "tab:comms") {
        renderCleanEmailHub();
        targetEl = document.getElementById("pane-comms");
      } else if (v === "tab:texts") {
        renderCleanTextsHub();
        targetEl = document.getElementById("pane-texts");
      } else if (v === "co:personal") {
        const h = document.getElementById("ljCompanyFocusPane");
        if (h) renderPersonalLifePane(h);
        targetEl = h;
      } else if (v === "co:computer") {
        const h = document.getElementById("ljCompanyFocusPane");
        if (h) renderDevicesControlPane(h);
        targetEl = h;
      } else if (v === "co:cameras") {
        const h = document.getElementById("ljCompanyFocusPane");
        if (h) renderCamerasFullPane(h);
        targetEl = h;
      } else if (v === "co:connections") {
        const h = document.getElementById("ljCompanyFocusPane");
        if (h) renderConnectionsCenterPane(h);
        targetEl = h;
      } else if (v === "co:audit") {
        const h = document.getElementById("ljCompanyFocusPane");
        if (h) renderMasterAuditPane(h);
        targetEl = h;
      } else if (v.startsWith("co:")) {
        renderCompanyFocusPane(v.slice(3));
        targetEl = document.getElementById("ljCompanyFocusPane");
      }
      if (uiHints && uiHints.refresh_yellow_notes && window.LJYellowNote && typeof window.LJYellowNote.refresh === "function") {
        try { window.LJYellowNote.refresh(); } catch (_) {}
      }
      if (targetEl) {
        targetEl.classList.remove("lj-live-sync-flash");
        void targetEl.offsetWidth;
        targetEl.classList.add("lj-live-sync-flash");
      }
    }

    window.LJWorkspace = {
      setView: setWorkspaceView,
      refreshActiveView: refreshActiveWorkspaceView,
      refreshBadges: refreshLivePaneBadges,
      syncFromAssistant: function (res) {
        const ui = (res && res.ui) || {};
        if (ui.open_workspace_view && VIEW_TITLES[ui.open_workspace_view]) {
          setWorkspaceView(ui.open_workspace_view);
          refreshLivePaneBadges();
        } else {
          refreshActiveWorkspaceView(ui);
        }
      },
    };

    refreshLivePaneBadges();
    window.addEventListener("resize", fitEmailListToViewportDock, { passive: true });
    window.addEventListener("scroll", fitEmailListToViewportDock, { passive: true });
    setInterval(refreshLivePaneBadges, 30000);
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", mount);
  } else {
    mount();
  }
})();
