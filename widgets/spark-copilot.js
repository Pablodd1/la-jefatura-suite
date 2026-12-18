/**
 * La Jefatura & El Jefesito — Dot / Muse / Spark Live Copilot Workspace (`widgets/spark-copilot.js`)
 * =================================================================================================
 * Docked right-side interactive Chat + Active Queue drawer (collapsible on desktop, slide-over on
 * mobile) synchronized in real time with:
 *   - 3D Splash Voice Assistant (`ceo-splash-3d.js`) via shared `assistant_turns` in `mc.db`
 *   - 60-second autonomous Spark Sweeper (`/api/assistant/queue`, `/api/assistant/pulse`)
 *   - Connected Environments (5 Companies, Telnyx Calls, Anti-Ban WhatsApp/Texts, Pending Emails)
 *   - Natural-language + 1-tap inline CRUD (Add · Remind · Schedule · Remove · Complete · Snooze · Undo)
 */
(function () {
  "use strict";

  if (window.__ljSparkCopilotMounted) return;
  window.__ljSparkCopilotMounted = true;

  const STATE = {
    open: window.innerWidth >= 1220,
    tab: "chat", // "chat" | "queue" | "log"
    voiceReply: (function () { try { const v = localStorage.getItem("ljCopilotVoiceReply"); return v === null ? true : v === "1"; } catch (_) { return true; } })(),
    queue: null,
    turns: [],
    lastServerTurns: [],
    commandLog: [],
    auditLog: [],
    memories: [],
    editingCardKey: "",
    listening: false,
    starting: false,
    mediaSession: null,
    recog: null,
    silenceTimer: null,
    bufferedTranscript: "",
    intentionalStop: false,
    pendingQueue: [],
    lastPulseSig: "",
    busy: false,
  };

  function getLang() {
    const l = (document.documentElement.lang || (typeof window.lang === "string" ? window.lang : "es") || "es").toLowerCase();
    return l.startsWith("en") ? "en" : "es";
  }

  function esc(s) {
    return String(s == null ? "" : s)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function kindBadge(kind) {
    const map = {
      event: { lbl: "📅 CALENDARIO", cls: "acc" },
      calendar: { lbl: "📅 CALENDARIO", cls: "acc" },
      reminder: { lbl: "⏰ RECORDATORIO", cls: "warn" },
      task: { lbl: "✅ TAREA", cls: "ok" },
      followup: { lbl: "📌 SEGUIMIENTO", cls: "acc" },
      spark: { lbl: "✨ SPARK AUTO", cls: "warn" },
      email: { lbl: "✉️ CORREO", cls: "crit" },
      email_followup: { lbl: "✉️ CORREO PENDIENTE", cls: "crit" },
      call_followup: { lbl: "📞 SEGUIMIENTO LLAMADA", cls: "ok" },
      whatsapp_reply: { lbl: "💬 WHATSAPP ANTI-BAN", cls: "ok" },
      company_alert: { lbl: "🏢 EMPRESA", cls: "warn" },
      personal_task: { lbl: "🏡 VIDA PRIVADA", cls: "ok" },
      memory: { lbl: "🧠 MEMORIA CEO", cls: "acc" },
      browser_task: { lbl: "🌐 PORTAL WEB (MODE C)", cls: "warn" },
      web_source: { lbl: "🌐 WEB / DOCS EN VIVO", cls: "ok" },
      computer_command: { lbl: "💻 MI COMPUTADORA", cls: "acc" },
      yellow_note: { lbl: "📒 NOTA AMARILLA", cls: "warn" },
    };
    return map[kind] || { lbl: "✨ ACCIÓN", cls: "acc" };
  }

  // ───────────────────────────────────────────────────────────────────────────
  // 1. Theme-Native Styles (inherits all 5 CSS themes automatically)
  // ───────────────────────────────────────────────────────────────────────────
  const style = document.createElement("style");
  style.id = "lj-spark-copilot-styles";
  style.textContent = `
    body.lj-copilot-open {
      transition: padding-right 0.22s ease;
    }
    @media (min-width: 1220px) {
      body.lj-copilot-open {
        box-sizing: border-box !important;
        padding-right: 392px !important;
      }
    }
    #ljCopilotDrawer {
      position: fixed;
      top: 0;
      right: 0;
      bottom: 0;
      width: 390px;
      max-width: 96vw;
      z-index: 9500;
      background: var(--panel, #fffefb);
      color: var(--txt, #1c1917);
      border-left: 1px solid var(--hair, rgba(41,37,36,0.16));
      box-shadow: -10px 0 34px rgba(0, 0, 0, 0.14);
      display: flex;
      flex-direction: column;
      transform: translateX(0);
      transition: transform 0.22s ease;
      font-family: 'Inter', -apple-system, BlinkMacSystemFont, "SF Pro Text", "Segoe UI", sans-serif;
      -webkit-font-smoothing: antialiased;
    }
    @media (max-width: 640px) {
      #ljCopilotDrawer { width: 100vw !important; max-width: 100vw !important; }
    }
    .ljc-b { font-weight: 700; color: var(--txt, #1c1917); }
    .ljc-hi {
      display: inline-block; padding: 0 5px; border-radius: 5px;
      background: rgba(180, 83, 9, 0.12); color: #78350f;
      border: 1px solid rgba(180, 83, 9, 0.24);
      font-weight: 700; font-variant-numeric: tabular-nums;
    }
    .ljc-hi-ok {
      display: inline-block; padding: 0 5px; border-radius: 5px;
      background: #dcfce7; color: #14532d; border: 1px solid #86efac; font-weight: 700;
    }
    .ljc-kbd {
      font-family: 'JetBrains Mono', ui-monospace, monospace;
      font-size: 0.9em; padding: 1px 5px; border-radius: 5px;
      background: var(--panel2, #faf7f0); border: 1px solid var(--hair, rgba(41,37,36,.16));
      font-weight: 600; word-break: break-all;
    }
    #ljCopilotDrawer.collapsed {
      transform: translateX(100%);
      pointer-events: none;
    }
    #ljCopilotReopenFab {
      position: fixed;
      right: 18px;
      bottom: 18px;
      z-index: 9490;
      display: none;
      align-items: center;
      gap: 8px;
      padding: 11px 16px;
      border-radius: 999px;
      background: var(--acc, #b45309);
      color: var(--onacc, #ffffff);
      border: 0;
      font-size: 12.5px;
      font-weight: 800;
      cursor: pointer;
      box-shadow: 0 10px 26px rgba(0, 0, 0, 0.22);
    }
    #ljCopilotReopenFab.show { display: inline-flex; }
    .ljc-head {
      padding: 12px 14px;
      border-bottom: 1px solid var(--hair, rgba(41,37,36,0.14));
      background: var(--panel2, #faf7f0);
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 8px;
    }
    .ljc-title-row {
      display: flex;
      align-items: center;
      gap: 8px;
      min-width: 0;
    }
    .ljc-live-dot {
      width: 8px;
      height: 8px;
      border-radius: 50%;
      background: var(--ok, #15803d);
      box-shadow: 0 0 0 4px rgba(21, 128, 61, 0.18);
      flex-shrink: 0;
    }
    .ljc-title {
      font-size: 13px;
      font-weight: 900;
      color: var(--txt, #1c1917);
      white-space: nowrap;
      overflow: hidden;
      text-overflow: ellipsis;
    }
    .ljc-sub {
      font-size: 10.5px;
      color: var(--dim, #57534e);
      font-weight: 600;
    }
    .ljc-icon-btn {
      background: var(--inset, #eae4d7);
      color: var(--txt, #1c1917);
      border: 1px solid var(--hair, rgba(41,37,36,0.14));
      border-radius: 8px;
      padding: 5px 8px;
      font-size: 11px;
      font-weight: 800;
      cursor: pointer;
    }
    .ljc-icon-btn.on {
      background: var(--acc, #b45309);
      color: var(--onacc, #ffffff);
      border-color: var(--acc, #b45309);
    }
    .ljc-tabs {
      display: flex;
      gap: 6px;
      padding: 8px 12px;
      border-bottom: 1px solid var(--hair, rgba(41,37,36,0.14));
      background: var(--panel, #fffefb);
    }
    .ljc-tab {
      flex: 1;
      padding: 7px 10px;
      border-radius: 10px;
      border: 1px solid var(--hair, rgba(41,37,36,0.14));
      background: var(--inset, #eae4d7);
      color: var(--txt2, #44403c);
      font-size: 11.5px;
      font-weight: 800;
      cursor: pointer;
      text-align: center;
    }
    .ljc-tab.active {
      background: var(--acc, #b45309);
      color: var(--onacc, #ffffff);
      border-color: var(--acc, #b45309);
    }
    .ljc-due-banner {
      display: none;
      margin: 8px 12px 0;
      padding: 9px 11px;
      border-radius: 11px;
      background: rgba(217, 119, 6, 0.14);
      border: 1px solid var(--warn, #c2410c);
      font-size: 11.5px;
      color: var(--txt, #1c1917);
    }
    .ljc-due-banner.show { display: block; }
    .ljc-body {
      flex: 1;
      overflow-y: auto;
      padding: 12px;
      display: flex;
      flex-direction: column;
      gap: 10px;
    }
    .ljc-msg {
      padding: 9px 12px;
      border-radius: 13px;
      font-size: 12.5px;
      line-height: 1.45;
      max-width: 96%;
      word-break: break-word;
    }
    .ljc-msg.user {
      align-self: flex-end;
      background: var(--acc, #b45309);
      color: var(--onacc, #ffffff);
      border-bottom-right-radius: 4px;
      font-weight: 600;
    }
    .ljc-msg.assistant {
      align-self: flex-start;
      background: var(--inset, #eae4d7);
      color: var(--txt, #1c1917);
      border: 1px solid var(--hair, rgba(41,37,36,0.14));
      border-bottom-left-radius: 4px;
    }
    .ljc-meta-tag {
      font-size: 9.5px;
      font-weight: 800;
      opacity: 0.72;
      margin-bottom: 3px;
      text-transform: uppercase;
      letter-spacing: 0.04em;
    }
    .ljc-card {
      margin-top: 7px;
      padding: 9px 10px;
      border-radius: 11px;
      background: var(--panel, #fffefb);
      border: 1px solid var(--hair, rgba(41,37,36,0.16));
      display: flex;
      flex-direction: column;
      gap: 6px;
    }
    .ljc-card-top {
      display: flex;
      justify-content: space-between;
      align-items: center;
      gap: 6px;
    }
    .ljc-pill {
      display: inline-flex;
      align-items: center;
      padding: 2px 7px;
      border-radius: 999px;
      font-size: 9.5px;
      font-weight: 800;
      letter-spacing: 0.03em;
    }
    .ljc-pill.ok { background: rgba(16,185,129,0.16); color: var(--ok, #15803d); }
    .ljc-pill.warn { background: rgba(217,119,6,0.16); color: var(--warn, #c2410c); }
    .ljc-pill.crit { background: rgba(220,38,38,0.16); color: var(--crit, #b91c1c); }
    .ljc-pill.acc { background: rgba(180,83,9,0.14); color: var(--acc, #b45309); }
    .ljc-card-title {
      font-size: 12px;
      font-weight: 800;
      color: var(--txt, #1c1917);
    }
    .ljc-card-sub {
      font-size: 11px;
      color: var(--dim, #57534e);
      line-height: 1.35;
    }
    .ljc-card-draft {
      width: 100%;
      box-sizing: border-box;
      padding: 6px 8px;
      border-radius: 8px;
      border: 1px solid var(--hair, rgba(41,37,36,0.16));
      background: var(--inset, #eae4d7);
      color: var(--txt, #1c1917);
      font-size: 11.5px;
    }
    .ljc-card-btns {
      display: flex;
      flex-wrap: wrap;
      gap: 5px;
    }
    .ljc-btn {
      padding: 4px 8px;
      border-radius: 7px;
      border: 1px solid var(--hair, rgba(41,37,36,0.16));
      background: var(--inset, #eae4d7);
      color: var(--txt, #1c1917);
      font-size: 10.5px;
      font-weight: 800;
      cursor: pointer;
    }
    .ljc-btn:hover { border-color: var(--acc, #b45309); }
    .ljc-btn.pri {
      background: var(--acc, #b45309);
      color: var(--onacc, #ffffff);
      border-color: var(--acc, #b45309);
    }
    .ljc-btn.del {
      color: var(--crit, #b91c1c);
    }
    .ljc-chips {
      display: flex;
      gap: 5px;
      flex-wrap: wrap;
      padding: 7px 12px;
      border-top: 1px solid var(--hair, rgba(41,37,36,0.14));
      background: var(--panel2, #faf7f0);
    }
    .ljc-chip {
      padding: 4px 8px;
      border-radius: 999px;
      border: 1px solid var(--hair, rgba(41,37,36,0.16));
      background: var(--panel, #fffefb);
      color: var(--txt2, #44403c);
      font-size: 10.5px;
      font-weight: 700;
      cursor: pointer;
      white-space: nowrap;
    }
    .ljc-chip:hover {
      border-color: var(--acc, #b45309);
      color: var(--acc, #b45309);
    }
    .ljc-input-bar {
      padding: 9px 10px;
      border-top: 1px solid var(--hair, rgba(41,37,36,0.14));
      background: var(--panel, #fffefb);
      display: flex;
      align-items: center;
      gap: 6px;
    }
    .ljc-input-bar input {
      flex: 1;
      min-width: 0;
      padding: 9px 11px;
      border-radius: 10px;
      border: 1px solid var(--hair, rgba(41,37,36,0.18));
      background: var(--inset, #eae4d7);
      color: var(--txt, #1c1917);
      font-size: 12.5px;
      outline: none;
    }
    .ljc-input-bar input::placeholder { color: var(--dim, #57534e); }
    .ljc-sec-hdr {
      font-size: 10.5px;
      font-weight: 900;
      letter-spacing: 0.05em;
      text-transform: uppercase;
      color: var(--dim, #57534e);
      margin-top: 6px;
      display: flex;
      justify-content: space-between;
      align-items: center;
    }
    .ljc-quick-add {
      display: flex;
      gap: 5px;
      flex-wrap: wrap;
      padding: 8px;
      border-radius: 11px;
      background: var(--inset, #eae4d7);
      border: 1px solid var(--hair, rgba(41,37,36,0.14));
    }
    .ljc-quick-add select, .ljc-quick-add input {
      padding: 6px 8px;
      border-radius: 8px;
      border: 1px solid var(--hair, rgba(41,37,36,0.16));
      background: var(--panel, #fffefb);
      color: var(--txt, #1c1917);
      font-size: 11.5px;
    }
    .ljc-quick-add input { flex: 1; min-width: 140px; }
    #ljcMicBtn.is-listening,
    #ljcMicBtn.on {
      background: var(--crit, #b91c1c);
      color: #ffffff;
      border-color: var(--crit, #b91c1c);
      box-shadow: 0 0 0 3px rgba(185, 28, 28, 0.18);
    }
    .ljc-msg.notice {
      align-self: stretch;
      background: rgba(194, 65, 12, 0.10);
      border: 1px solid var(--warn, #c2410c);
      color: var(--txt, #1c1917);
      font-size: 12px;
    }
  `;
  document.head.appendChild(style);

  // ───────────────────────────────────────────────────────────────────────────
  // 2. Build Docked Copilot DOM + Header Button
  // ───────────────────────────────────────────────────────────────────────────
  const drawer = document.createElement("aside");
  drawer.id = "ljCopilotDrawer";
  drawer.innerHTML = `
    <div class="ljc-head">
      <div class="ljc-title-row">
        <span class="ljc-live-dot"></span>
        <div style="min-width:0">
          <div class="ljc-title">✨ CEO Copilot</div>
          <div class="ljc-sub" id="ljcSubLine">Comandos · Registro · Seguimiento en vivo</div>
        </div>
      </div>
      <div style="display:flex;gap:5px;align-items:center">
        <button type="button" class="ljc-icon-btn ${STATE.voiceReply ? "on" : ""}" id="ljcVoiceToggle" title="Activar/silenciar lectura por voz">${STATE.voiceReply ? "🔊 Voz" : "🔇 Voz"}</button>
        <button type="button" class="ljc-icon-btn" id="ljcStopSpeakBtn" title="Detener voz inmediatamente">⏹️</button>
        <button type="button" class="ljc-icon-btn" id="ljcSweepBtn" title="Escanear empresas, llamadas y correos ahora">⚡</button>
        <button type="button" class="ljc-icon-btn" id="ljcCollapseBtn" title="Ocultar panel derecho">»</button>
      </div>
    </div>

    <div class="ljc-tabs">
      <button type="button" class="ljc-tab active" id="ljcTabChat">💬 Chat</button>
      <button type="button" class="ljc-tab" id="ljcTabQueue">📌 Pendientes (<span id="ljcQueueBadge">0</span>)</button>
      <button type="button" class="ljc-tab" id="ljcTabLog">📋 Memoria &amp; Logs (<span id="ljcLogBadge">0</span>)</button>
    </div>

    <div class="ljc-due-banner" id="ljcDueBanner"></div>

    <div class="ljc-body" id="ljcChatBody"></div>
    <div class="ljc-body" id="ljcQueueBody" style="display:none"></div>
    <div class="ljc-body" id="ljcLogBody" style="display:none"></div>

    <div class="ljc-chips" id="ljcQuickChips">
      <button type="button" class="ljc-chip" data-send="Tráeme todas mis tareas, citas, recordatorios y pendientes">📌 Todo Pendiente</button>
      <button type="button" class="ljc-chip" data-prefill="Llama a ">📞 Llamar</button>
      <button type="button" class="ljc-chip" data-prefill="Agenda cita mañana a las 10:00 ">📅 Agendar</button>
      <button type="button" class="ljc-chip" data-prefill="Mueve la cita ">✏️ Mover/Editar</button>
      <button type="button" class="ljc-chip" data-prefill="Busca en internet ">🌐 Web</button>
      <button type="button" class="ljc-chip" data-prefill="En mi computadora ">💻 Mi PC</button>
      <button type="button" class="ljc-chip" data-prefill="Recuerda que ">🧠 Memoria</button>
      <button type="button" class="ljc-chip" data-send="Muéstrame los logs y memoria guardada">📋 Logs</button>
    </div>

    <div class="ljc-input-bar">
      <button type="button" class="ljc-icon-btn" id="ljcMicBtn" title="Hablar por micrófono">🎙️</button>
      <input id="ljcInput" autocomplete="off" placeholder="Ordena, agenda, registra o consulta a CEO Copilot…">
      <button type="button" class="ljc-btn pri" id="ljcSendBtn" style="padding:8px 12px;font-size:12px">↑</button>
    </div>
  `;

  const reopenFab = document.createElement("button");
  reopenFab.type = "button";
  reopenFab.id = "ljCopilotReopenFab";
  reopenFab.innerHTML = `✨ CEO Copilot (<span id="ljcFabCount">0</span>)`;

  function applyOpenState() {
    drawer.classList.toggle("collapsed", !STATE.open);
    document.body.classList.toggle("lj-copilot-open", STATE.open);
    reopenFab.classList.toggle("show", !STATE.open);
  }

  function injectHeaderToggle() {
    // Erased per CEO feedback: keep header clean; Copilot is accessed via the right drawer / bottom-right FAB
    const existing = document.getElementById("ljHdrCopilotBtn");
    if (existing && existing.parentNode) existing.parentNode.removeChild(existing);
  }

  // ───────────────────────────────────────────────────────────────────────────
  // 3. Render Interactive Action Cards & Active Queue
  // ───────────────────────────────────────────────────────────────────────────
  function renderCardHtml(card, uid) {
    const b = kindBadge(card.kind);
    const isRemoved = card.status === "removed";
    const isDone = card.status === "completed" || card.status === "done";
    const titleStyle = isRemoved || isDone ? "text-decoration:line-through;opacity:.62" : "";
    const draftId = `ljcDraft_${uid}`;

    let btns = "";
    if (card.can_send) {
      btns += `<button type="button" class="ljc-btn pri" data-act="approve_send" data-kind="${esc(card.kind)}" data-id="${esc(card.id)}" data-channel="${esc(card.channel || "whatsapp")}" data-target="${esc(card.target || "")}" data-draft-input="${draftId}">✓ Aprobar &amp; Enviar</button>`;
    }
    if (card.can_complete && !isDone && !isRemoved) {
      btns += `<button type="button" class="ljc-btn" data-act="done" data-kind="${esc(card.kind)}" data-id="${esc(card.id)}">✓ Hecho</button>`;
    }
    if (card.can_snooze && !isDone && !isRemoved) {
      btns += `<button type="button" class="ljc-btn" data-act="snooze" data-kind="${esc(card.kind)}" data-id="${esc(card.id)}">⏰ +1h</button>`;
    }
    const isEditable = Boolean(card.can_edit || ["event", "calendar", "task", "reminder", "personal_task", "memory", "followup"].includes(card.kind));
    const cardKey = `${card.kind || ""}:${card.id || ""}`;
    const isEditingNow = Boolean(card.id && STATE.editingCardKey === cardKey);
    if (isEditable && card.id && !isDone && !isRemoved) {
      btns += `<button type="button" class="ljc-btn" data-edit-card="${esc(cardKey)}">✏️ Editar</button>`;
    }
    if (card.can_remove && !isRemoved) {
      btns += `<button type="button" class="ljc-btn del" data-act="remove" data-kind="${esc(card.kind)}" data-id="${esc(card.id)}" data-title="${esc(card.title || "")}" data-when="${esc(card.when || "")}">✕ Quitar</button>`;
    }
    if (card.undoable && isRemoved) {
      btns += `<button type="button" class="ljc-btn" data-act="undo" data-kind="${esc(card.kind)}" data-id="${esc(card.id)}" data-title="${esc(card.title || "")}" data-when="${esc(card.when || "")}">↩ Deshacer</button>`;
    }
    if (card.kind === "web_source" && card.url) {
      btns += `<a class="ljc-btn pri" href="${esc(card.url)}" target="_blank" rel="noopener" style="text-decoration:none">🔗 Abrir Fuente</a>`;
    }
    if (card.kind === "task" && card.id) {
      btns += `<button type="button" class="ljc-btn" style="background:#fef08a;color:#422006;border-color:#ca8a04;font-weight:800" onclick="window.LJYellowNote && window.LJYellowNote.openForTask('${esc(card.id)}')">📒 Nota Amarilla</button>`;
    }

    const editBoxHtml = isEditingNow ? `
      <div style="margin-top:6px;padding:8px;border-radius:9px;background:var(--inset);display:flex;flex-direction:column;gap:6px">
        <input id="ljcEditTitle_${uid}" class="ljc-card-draft" value="${esc(card.title || "")}" placeholder="Nuevo título o contenido…">
        ${card.kind !== "memory" ? `<input id="ljcEditWhen_${uid}" class="ljc-card-draft" value="${esc(card.when || "")}" placeholder="Fecha / Hora (ej. 2026-12-15 16:00 o mañana 4pm)">` : ""}
        <div style="display:flex;gap:6px">
          <button type="button" class="ljc-btn pri" data-save-edit="1" data-kind="${esc(card.kind)}" data-id="${esc(card.id)}" data-uid="${uid}">💾 Guardar</button>
          <button type="button" class="ljc-btn" data-cancel-edit="1">Cancelar</button>
        </div>
      </div>` : "";

    return `
      <div class="ljc-card" data-card-id="${esc(card.id || "")}">
        <div class="ljc-card-top">
          <span class="ljc-pill ${b.cls}">${b.lbl}</span>
          <span class="ljc-card-sub">${esc(card.when || card.due_at || card.status || "")}</span>
        </div>
        <div class="ljc-card-title" style="${titleStyle}">${esc(card.title || "")}</div>
        ${card.summary ? `<div class="ljc-card-sub">${esc(card.summary)}</div>` : ""}
        ${card.can_send ? `<textarea id="${draftId}" class="ljc-card-draft" rows="2" placeholder="Lee o modifica el borrador antes de enviar…">${esc(card.draft_text || "")}</textarea>` : ""}
        ${editBoxHtml}
        ${btns ? `<div class="ljc-card-btns">${btns}</div>` : ""}
      </div>
    `;
  }

  const STOP_VOICE_RE = /(?:^|\b)(?:stop|parar|para|pausa|c[aá]llate|silencio|basta|detente|espera|quiet|shut\s+up|mute|no\s+hables|c[aá]lla)(?:\b|$)/i;

  function isStopVoiceCmd(txt) {
    const clean = String(txt || "").trim();
    if (!clean) return false;
    const words = clean.split(/\s+/).filter(Boolean);
    if (words.length <= 5 && STOP_VOICE_RE.test(clean)) return true;
    return /^(?:por\s+favor\s+|oye\s+|hey\s+|ya\s+)?(?:stop|parar|para|c[aá]llate|silencio|basta|detente|quiet|shut\s+up)\b/i.test(clean);
  }

  function toConciseSpoken(text, maxChars = 420) {
    const raw = String(text || "").trim();
    if (!raw) return "";
    const cleaned = raw
      .split(/\n+/)
      .map((ln) => ln.replace(/^\s*[-•*✅📌📋📞📅⏰🌐💻🧠⚠️🔇🟢🔴🔵🤖📤]+\s*/, "").replace(/\*\*/g, "").trim())
      .filter(Boolean)
      .join(". ")
      .replace(/https?:\/\/\S+/g, "")
      .replace(/\s+/g, " ")
      .replace(/\.{2,}/g, ".")
      .trim();
    if (cleaned.length <= maxChars) return cleaned;
    const cut = cleaned.slice(0, maxChars);
    const dot = Math.max(cut.lastIndexOf(". "), cut.lastIndexOf("! "), cut.lastIndexOf("? "));
    if (dot > 110) return cut.slice(0, dot + 1).trim();
    return cut.replace(/\s+\S*$/, "").trim() + ".";
  }

  function formatRichInline(raw) {
    if (window.LJ_formatExecInline) return window.LJ_formatExecInline(raw);
    return esc(raw);
  }

  function formatExecutiveReplyHtml(rawText) {
    const txt = String(rawText || "").trim();
    if (!txt) return "";
    const lines = txt.split(/\n+/).map((l) => l.trim()).filter(Boolean);
    if (lines.length === 1 && lines[0].length <= 160) {
      return `<div style="line-height:1.48">${formatRichInline(lines[0])}</div>`;
    }
    const items = lines.length > 1
      ? lines
      : (lines[0].match(/[^.!?]+[.!?]*/g) || [lines[0]]).map((s) => s.trim()).filter(Boolean);
    const head = items[0] || "";
    const rest = items.slice(1, 6);
    if (!rest.length) {
      return `<div style="line-height:1.48">${formatRichInline(head)}</div>`;
    }
    return `
      <div style="font-weight:800;margin-bottom:5px;line-height:1.4;color:var(--txt)">${formatRichInline(head.replace(/^\s*[-•*]+\s*/, ""))}</div>
      <ul style="margin:0;padding:0 0 0 16px;display:flex;flex-direction:column;gap:4px;line-height:1.45">
        ${rest.map((r) => `<li>${formatRichInline(r.replace(/^\s*[-•*]+\s*/, ""))}</li>`).join("")}
      </ul>
    `;
  }

  function renderChat() {
    const body = document.getElementById("ljcChatBody");
    if (!body) return;
    if (!STATE.turns.length) {
      body.innerHTML = `
        <div class="ljc-msg assistant">
          <div class="ljc-meta-tag">✨ CEO COPILOT · REGISTRO EN VIVO</div>
          <div>Listo, Jefe. Desde aquí o desde la <b>Voz 3D</b> puedes dar órdenes: llenar tu calendario, crear recordatorios, <b>quitar o completar</b> tareas, revisar <b>correos pendientes</b> y enviar acciones reales sin adivinar datos.</div>
        </div>`;
      return;
    }
    let idx = 0;
    body.innerHTML = STATE.turns.map((t) => {
      if (t.role === "notice") {
        return `
          <div class="ljc-msg notice">
            <div class="ljc-meta-tag">${esc(t.tag || "🎙️ AVISO MICRÓFONO")}</div>
            <div>${esc(t.text)}</div>
          </div>`;
      }
      const chLbl =
        t.channel === "splash_voice" ? "◉ VOZ 3D SPLASH" :
        (t.role === "user" && t.channel === "voice") ? "🎙️ VOZ · TÚ" :
        (t.role === "user" ? "TÚ" : "✨ CEO COPILOT");
      const cardsHtml = (t.cards || []).map((c) => renderCardHtml(c, `c${idx++}`)).join("");
      const speakMini = t.role !== "user" ? `<button type="button" class="ljc-icon-btn" style="float:right;padding:2px 6px;font-size:10px" data-speak-text="${esc(t.text || "")}" title="Escuchar esta respuesta">🔊</button>` : "";
      const bodyHtml = t.role === "user" ? `<div>${esc(t.text)}</div>` : formatExecutiveReplyHtml(t.text);
      return `
        <div class="ljc-msg ${t.role === "user" ? "user" : "assistant"}">
          <div class="ljc-meta-tag">${speakMini}${chLbl}${t.time_label ? " · " + esc(t.time_label) : ""}</div>
          ${bodyHtml}
          ${cardsHtml}
        </div>`;
    }).join("");
    body.scrollTop = body.scrollHeight;
  }

  function renderQueue() {
    const body = document.getElementById("ljcQueueBody");
    if (!body || !STATE.queue) return;
    const q = STATE.queue;
    let uid = 0;

    let html = `
      <div class="ljc-quick-add">
        <select id="ljcAddKind">
          <option value="task">✅ Tarea</option>
          <option value="personal_task">🏡 Tarea Personal</option>
          <option value="event">📅 Calendario</option>
          <option value="reminder">⏰ Recordatorio</option>
        </select>
        <input id="ljcAddTitle" placeholder="Ej. Llamar a UNITEC mañana 10am…">
        <button type="button" class="ljc-btn pri" id="ljcAddSubmitBtn">+ Agregar</button>
      </div>
      <div style="display:flex;gap:6px">
        <button type="button" class="ljc-btn pri" style="flex:1" id="ljcAutoFillCalBtn">📅 Llenar Calendario Automático</button>
        <button type="button" class="ljc-btn" id="ljcManualSweepBtn">⚡ Escanear Ahora</button>
      </div>
    `;

    // 1. Spark Auto-Follow-Ups
    html += `<div class="ljc-sec-hdr"><span>✨ Seguimientos Spark (${(q.sparks || []).length})</span><span>1-Clic</span></div>`;
    if ((q.sparks || []).length) {
      html += q.sparks.map((s) => renderCardHtml({
        kind: s.kind || "spark",
        id: s.id,
        title: s.title,
        summary: s.summary,
        channel: s.channel,
        target: s.target,
        draft_text: s.draft_text,
        when: s.due_at,
        can_send: true,
        can_complete: true,
        can_remove: true,
      }, `q${uid++}`)).join("");
    } else {
      html += `<div class="ljc-card-sub">Sin alertas Spark pendientes.</div>`;
    }

    // 2. Active Reminders
    html += `<div class="ljc-sec-hdr"><span>⏰ Recordatorios (${(q.reminders || []).length})</span></div>`;
    html += (q.reminders || []).slice(0, 8).map((r) => renderCardHtml({
      kind: "reminder",
      id: r.id,
      title: r.title,
      when: r.trigger_time,
      can_snooze: true,
      can_complete: true,
      can_remove: true,
    }, `q${uid++}`)).join("") || `<div class="ljc-card-sub">Sin recordatorios activos.</div>`;

    // 3. Calendar Events
    html += `<div class="ljc-sec-hdr"><span>📅 Calendario (${(q.calendar || []).length})</span></div>`;
    html += (q.calendar || []).slice(-8).reverse().map((e) => renderCardHtml({
      kind: "event",
      id: e.id,
      title: e.title,
      when: `${e.date || ""} ${e.time || ""}`.trim(),
      summary: e.notes || "",
      can_remove: true,
    }, `q${uid++}`)).join("") || `<div class="ljc-card-sub">Sin eventos próximos.</div>`;

    // 4. Open Tasks
    html += `<div class="ljc-sec-hdr"><span>✅ Tareas Abiertas (${(q.tasks || []).length})</span></div>`;
    html += (q.tasks || []).slice(0, 10).map((t) => renderCardHtml({
      kind: "task",
      id: t.id,
      title: t.title,
      when: t.due || "",
      can_complete: true,
      can_remove: true,
    }, `q${uid++}`)).join("") || `<div class="ljc-card-sub">Sin tareas abiertas.</div>`;

    // 5. Pending Emails
    html += `<div class="ljc-sec-hdr"><span>✉️ Correos Registrados (${(q.emails || []).length})</span></div>`;
    html += (q.emails || []).slice(0, 5).map((em) => renderCardHtml({
      kind: "email",
      id: em.id,
      title: em.subject || "Correo",
      summary: `${em.sender || ""}: ${String(em.summary || "").slice(0, 110)}`,
      channel: "email",
      target: em.sender || "",
      draft_text: `Gracias por escribir sobre «${em.subject || "su solicitud"}». Revisado y en seguimiento.`,
      can_send: true,
      can_remove: true,
    }, `q${uid++}`)).join("") || `<div class="ljc-card-sub">Sin correos registrados.</div>`;

    body.innerHTML = html;

    const addBtn = document.getElementById("ljcAddSubmitBtn");
    const addIn = document.getElementById("ljcAddTitle");
    if (addBtn && addIn) {
      const doQuickAdd = () => {
        const title = addIn.value.trim();
        const kind = document.getElementById("ljcAddKind").value;
        if (!title) return;
        addBtn.disabled = true;
        const endpoint = kind === "personal_task" ? "/api/os/personal_task" : "/api/assistant/item_action";
        const reqBody = kind === "personal_task" ? { action: "add", title } : { action: "quick_add", kind, title };
        fetch(endpoint, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(reqBody),
        })
          .then((r) => r.json())
          .then(() => {
            addIn.value = "";
            refreshAllViews();
            syncFromServer();
          })
          .finally(() => { addBtn.disabled = false; });
      };
      addBtn.onclick = doQuickAdd;
      addIn.onkeydown = (e) => { if (e.key === "Enter") { e.preventDefault(); doQuickAdd(); } };
    }
    const afBtn = document.getElementById("ljcAutoFillCalBtn");
    if (afBtn) afBtn.onclick = () => sendLiveTurn("Llena mi calendario con los pendientes", "chat");
    const swBtn = document.getElementById("ljcManualSweepBtn");
    if (swBtn) swBtn.onclick = triggerManualSweep;
  }

  function renderCommandLog() {
    const body = document.getElementById("ljcLogBody");
    if (!body) return;
    const entries = STATE.auditLog && STATE.auditLog.length ? STATE.auditLog : (STATE.commandLog || []);
    const mems = STATE.memories || (STATE.queue && STATE.queue.memories) || [];
    let memUid = 0;

    const memSection = `
      <div class="ljc-sec-hdr"><span>🧠 Memoria Guardada (${mems.length})</span><span>Editable 1-Clic</span></div>
      ${mems.length ? mems.map((m) => renderCardHtml({
        kind: "memory",
        id: m.id,
        title: m.content,
        when: `${String(m.space || "business").toUpperCase()} · ${m.valid_from || ""}`,
        can_edit: true,
        can_remove: true,
      }, `m${memUid++}`)).join("") : `<div class="ljc-card-sub">Sin recuerdos aún. Di «Recuerda que…» en voz o chat.</div>`}
    `;

    const logSection = !entries.length
      ? `<div class="ljc-card-sub">Aún no hay comandos registrados en el historial de Auditoría (mc.db).</div>`
      : `
        <div class="ljc-sec-hdr" style="margin-top:8px"><span>📋 Auditoría Unificada CEO (${entries.length})</span><span>Voz · Chat · PC · Chase</span></div>
        ${entries.map((e, i) => `
          <div class="ljc-card">
            <div class="ljc-card-top">
              <span class="ljc-pill ${esc(e.status_cls || "ok")}">${esc(e.status_label || "EJECUTADO")}</span>
              <span class="ljc-card-sub">${esc(e.channel || "chat")} · ${esc(e.time_label || "")}</span>
            </div>
            <div class="ljc-card-title">${esc(e.command || "")}</div>
            ${e.outcome ? `<div class="ljc-card-sub">${esc(e.outcome)}</div>` : ""}
            <div class="ljc-card-btns">
              <button type="button" class="ljc-btn" data-log-repeat="${i}">↻ Seguir / Repetir</button>
            </div>
          </div>
        `).join("")}
      `;

    body.innerHTML = memSection + logSection;
    body.querySelectorAll("[data-log-repeat]").forEach((btn) => {
      btn.onclick = () => {
        const entry = entries[Number(btn.dataset.logRepeat)];
        const inp = document.getElementById("ljcInput");
        if (entry && inp) {
          STATE.tab = "chat";
          syncTabUI();
          inp.value = entry.command || "";
          inp.focus();
        }
      };
    });
  }

  function renderDueBanner(dueList) {
    const el = document.getElementById("ljcDueBanner");
    if (!el) return;
    if (!dueList || !dueList.length) {
      el.classList.remove("show");
      return;
    }
    const d0 = dueList[0];
    el.classList.add("show");
    el.innerHTML = `
      <div style="font-weight:900;margin-bottom:4px">⏰ Recordatorio vencido (${dueList.length})</div>
      <div style="margin-bottom:6px">${esc(d0.title)} <span style="opacity:.7">(${esc(d0.trigger_time || "")})</span></div>
      <div class="ljc-card-btns">
        <button type="button" class="ljc-btn pri" data-act="done" data-kind="reminder" data-id="${esc(d0.id)}">✓ Hecho</button>
        <button type="button" class="ljc-btn" data-act="snooze" data-kind="reminder" data-id="${esc(d0.id)}">⏰ +1h</button>
        <button type="button" class="ljc-btn del" data-act="remove" data-kind="reminder" data-id="${esc(d0.id)}">✕ Quitar</button>
      </div>
    `;
  }

  function updateCounts(counts) {
    const total = (counts && counts.total_actionable) || 0;
    ["ljcQueueBadge", "ljcFabCount", "ljHdrCopilotCount"].forEach((id) => {
      const el = document.getElementById(id);
      if (el) el.textContent = String(total);
    });
    const logEl = document.getElementById("ljcLogBadge");
    if (logEl && counts && counts.command_log_count != null) {
      logEl.textContent = String(counts.command_log_count);
    }
  }

  function refreshAllViews(res) {
    try {
      if (window.LJWorkspace && typeof window.LJWorkspace.syncFromAssistant === "function") {
        window.LJWorkspace.syncFromAssistant(res);
      }
    } catch (_) {}
    try { if (window.LJCal && typeof window.LJCal.load === "function") window.LJCal.load(); } catch (_) {}
    try { if (typeof window.loadKnowledgeVault === "function") window.loadKnowledgeVault(false); } catch (_) {}
    try { if (typeof window.loadCeoUnifiedComms === "function") window.loadCeoUnifiedComms(); } catch (_) {}
    try { if (typeof window.loadCsuiteCockpit === "function") window.loadCsuiteCockpit(false); } catch (_) {}
  }

  // ───────────────────────────────────────────────────────────────────────────
  // 4. Server Sync, Actions & Live Turn Execution
  // ───────────────────────────────────────────────────────────────────────────
  function _turnTextKey(t) {
    return `${t && t.role ? t.role : ""}::${String((t && t.text) || "").trim()}`;
  }

  function _snapshotServerTurnBaseline() {
    const seenIds = new Set();
    const seenTextCounts = {};
    (STATE.lastServerTurns || []).forEach((t) => {
      if (t && t.id != null) seenIds.add(String(t.id));
      const k = _turnTextKey(t);
      seenTextCounts[k] = (seenTextCounts[k] || 0) + 1;
    });
    return { seenIds, seenTextCounts };
  }

  function mergeTurnsWithServer(serverTurns) {
    const srv = Array.isArray(serverTurns) ? serverTurns.map((t) => Object.assign({}, t, { _fromServer: true })) : [];
    const srvTextCounts = {};
    srv.forEach((t) => {
      const k = _turnTextKey(t);
      srvTextCounts[k] = (srvTextCounts[k] || 0) + 1;
    });

    const unmatchedLocal = [];
    const claimedExcess = {};
    const claimedIds = new Set();

    (STATE.turns || []).forEach((t) => {
      if (!t) return;
      if (t.role === "notice") {
        unmatchedLocal.push(t);
        return;
      }
      if (!t._local) return;

      const seenIds = t._seenIds || new Set();
      const k = _turnTextKey(t);
      let matched = false;

      for (let i = 0; i < srv.length; i++) {
        const st = srv[i];
        if (st.id != null) {
          const sid = String(st.id);
          if (!seenIds.has(sid) && !claimedIds.has(sid) && _turnTextKey(st) === k) {
            claimedIds.add(sid);
            matched = true;
            break;
          }
        }
      }

      if (!matched) {
        const baseCount = (t._seenTextCounts && t._seenTextCounts[k]) || 0;
        const curCount = srvTextCounts[k] || 0;
        const used = claimedExcess[k] || 0;
        if (curCount - baseCount - used > 0) {
          claimedExcess[k] = used + 1;
          matched = true;
        }
      }

      if (!matched) {
        unmatchedLocal.push(t);
      }
    });

    STATE.lastServerTurns = srv;
    STATE.turns = srv.concat(unmatchedLocal);
  }

  function syncFromServer() {
    return fetch("/api/assistant/queue")
      .then((r) => (r.ok ? r.json() : null))
      .then((data) => {
        if (!data || !data.ok) return;
        STATE.queue = data;
        mergeTurnsWithServer(data.recent_turns || []);
        STATE.commandLog = data.command_log || [];
        STATE.auditLog = data.audit_log || data.command_log || [];
        STATE.memories = data.memories || [];
        updateCounts(data.counts);
        renderDueBanner(data.due_reminders);
        renderChat();
        renderQueue();
        renderCommandLog();
      })
      .catch(() => {});
  }

  function pollPulse() {
    fetch("/api/assistant/pulse")
      .then((r) => (r.ok ? r.json() : null))
      .then((p) => {
        if (!p || !p.ok) return;
        updateCounts(p.counts);
        renderDueBanner(p.due_reminders);
        const sig = JSON.stringify([p.counts, (p.recent_turns || []).map((x) => x.id)]);
        if (sig !== STATE.lastPulseSig) {
          STATE.lastPulseSig = sig;
          syncFromServer();
        }
      })
      .catch(() => {});
  }

  function triggerManualSweep() {
    const sub = document.getElementById("ljcSubLine");
    if (sub) sub.textContent = "Escaneando empresas, llamadas y correos…";
    fetch("/api/assistant/sweep", { method: "POST", headers: { "Content-Type": "application/json" }, body: "{}" })
      .then((r) => r.json())
      .then((r) => {
        if (sub) sub.textContent = `Spark activo · +${r.created || 0} nuevos (${r.swept_at || ""})`;
        syncFromServer();
      })
      .catch(() => {
        if (sub) sub.textContent = "Spark 60s · Splash + Chat en vivo";
      });
  }

  function handleCardButtonClick(ev) {
    const speakBtn = ev.target.closest("button[data-speak-text]");
    if (speakBtn) {
      if (window.LJ && typeof window.LJ.speak === "function") {
        window.LJ.speak(speakBtn.dataset.speakText || "", false, getLang());
      }
      return;
    }
    const editToggle = ev.target.closest("button[data-edit-card]");
    if (editToggle) {
      const k = editToggle.dataset.editCard || "";
      STATE.editingCardKey = (STATE.editingCardKey === k) ? "" : k;
      renderChat();
      renderQueue();
      renderCommandLog();
      return;
    }
    if (ev.target.closest("button[data-cancel-edit]")) {
      STATE.editingCardKey = "";
      renderChat();
      renderQueue();
      renderCommandLog();
      return;
    }
    const saveBtn = ev.target.closest("button[data-save-edit]");
    if (saveBtn) {
      const uid = saveBtn.dataset.uid || "";
      const tIn = document.getElementById(`ljcEditTitle_${uid}`);
      const wIn = document.getElementById(`ljcEditWhen_${uid}`);
      const payload = {
        action: "update",
        kind: saveBtn.dataset.kind || "",
        id: saveBtn.dataset.id || "",
        title: tIn ? tIn.value.trim() : "",
        when: wIn ? wIn.value.trim() : "",
      };
      saveBtn.disabled = true;
      fetch("/api/assistant/item_action", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      })
        .then((r) => r.json())
        .then((res) => {
          STATE.editingCardKey = "";
          if (typeof window.showToast === "function") {
            window.showToast(res && res.ok ? "✅ Cambios guardados en vivo" : "⚠️ No se pudo actualizar");
          }
          refreshAllViews({ ui: { refresh_workspace: true } });
          syncFromServer();
        })
        .catch(() => { saveBtn.disabled = false; });
      return;
    }
    const btn = ev.target.closest("button[data-act]");
    if (!btn) return;
    const action = btn.dataset.act;
    const kind = btn.dataset.kind || "";
    const id = btn.dataset.id || "";
    const payload = {
      action,
      kind,
      id,
      title: btn.dataset.title || "",
      when: btn.dataset.when || "",
      channel: btn.dataset.channel || "",
      target: btn.dataset.target || "",
      minutes: 60,
    };
    if (btn.dataset.draftInput) {
      const inp = document.getElementById(btn.dataset.draftInput);
      if (inp) payload.draft_text = inp.value;
    }
    const orig = btn.textContent;
    btn.disabled = true;
    btn.textContent = "…";
    fetch("/api/assistant/item_action", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    })
      .then((r) => r.json())
      .then((res) => {
        if (typeof window.showToast === "function") {
          window.showToast(res.ok ? `✅ ${action}: listo` : `⚠️ ${res.error || "Error"}`);
        }
        refreshAllViews();
        syncFromServer();
      })
      .catch(() => {
        btn.disabled = false;
        btn.textContent = orig;
      });
  }

  function showMicNotice(msg, isError) {
    if (!msg) return;
    STATE.tab = "chat";
    syncTabUI();
    STATE.turns.push({ role: "notice", tag: isError ? "⚠️ ERROR MICRÓFONO" : "🎙️ MICRÓFONO", text: msg, cards: [] });
    renderChat();
    if (typeof window.showToast === "function") window.showToast(msg);
  }

  function _drainLiveTurnQueue() {
    if (STATE.busy || !STATE.pendingQueue.length) return;
    const next = STATE.pendingQueue.shift();
    sendLiveTurn(next.cmd, next.channel, next.speakAfter)
      .then(next.resolve)
      .catch(() => next.resolve(null));
  }

  function stopCopilotBargeIn() {
    if (STATE.bargeRecog) {
      const br = STATE.bargeRecog;
      STATE.bargeRecog = null;
      try {
        br.onresult = null;
        br.onend = null;
        br.onerror = null;
        if (typeof br.abort === "function") br.abort();
        else br.stop();
      } catch (_) {}
    }
  }

  function hardStopCopilotVoice(showNotice = true) {
    STATE.voiceSessionActive = false;
    stopCopilotBargeIn();
    stopCopilotMic(true);
    try { if (window.LJ && typeof window.LJ.stopAudio === "function") window.LJ.stopAudio(); } catch (_) {}
    try { if (window.stopAllBotVoice) window.stopAllBotVoice(); } catch (_) {}
    try { if (window.CEOSplash3D && typeof window.CEOSplash3D.stopAll === "function") window.CEOSplash3D.stopAll(); } catch (_) {}
    const sub = document.getElementById("ljcSubLine");
    if (sub) sub.textContent = getLang() === "en" ? "🔇 Silenced · Tap 🎙️ when ready" : "🔇 En silencio · Toca 🎙️ cuando quieras";
    if (showNotice) {
      showMicNotice(getLang() === "en" ? "🔇 Stopped and silenced. Ready whenever you want to talk." : "🔇 Detenido y en silencio. Toca 🎙️ o escribe cuando quieras continuar.", false);
    }
  }

  function startCopilotBargeIn() {
    stopCopilotBargeIn();
    const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (!SR) return;
    try {
      const br = new SR();
      STATE.bargeRecog = br;
      br.lang = getLang() === "en" ? "en-US" : "es-CO";
      br.continuous = true;
      br.interimResults = true;
      br.maxAlternatives = 1;
      br.onresult = (ev) => {
        for (let i = ev.resultIndex; i < ev.results.length; i++) {
          const seg = ((ev.results[i] && ev.results[i][0] && ev.results[i][0].transcript) || "").trim();
          if (seg && isStopVoiceCmd(seg)) {
            hardStopCopilotVoice(true);
            return;
          }
        }
      };
      br.onerror = () => {};
      br.onend = () => {
        if (STATE.bargeRecog === br && window.LJ && typeof window.LJ.isSpeaking === "function" && window.LJ.isSpeaking()) {
          try { br.start(); } catch (_) {}
        }
      };
      br.start();
    } catch (_) {}
  }

  function sendLiveTurn(text, channel = "chat", speakAfter = false) {
    const cmd = (text || "").trim();
    if (!cmd) return Promise.resolve(null);
    if (isStopVoiceCmd(cmd)) {
      const inp0 = document.getElementById("ljcInput");
      if (inp0) inp0.value = "";
      hardStopCopilotVoice(true);
      return Promise.resolve({ ok: true, action: "stop_voice", silent: true });
    }
    if (channel === "voice") STATE.voiceSessionActive = true;
    else STATE.voiceSessionActive = false;
    if (STATE.busy) {
      const sub = document.getElementById("ljcSubLine");
      if (sub) sub.textContent = "Turno en cola…";
      return new Promise((resolve) => {
        STATE.pendingQueue.push({ cmd, channel, speakAfter, resolve });
      });
    }
    STATE.busy = true;
    STATE.tab = "chat";
    syncTabUI();

    const baseline = _snapshotServerTurnBaseline();
    const userTurn = {
      channel,
      role: "user",
      text: cmd,
      cards: [],
      time_label: "",
      _local: true,
      _seenIds: baseline.seenIds,
      _seenTextCounts: baseline.seenTextCounts,
    };
    STATE.turns.push(userTurn);
    renderChat();

    const inp = document.getElementById("ljcInput");
    if (inp && channel === "chat") inp.value = "";

    const defaultSub = "Comandos · Registro · Seguimiento en vivo";
    return fetch("/api/assistant/live_turn", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ command: cmd, channel, lang: getLang() }),
    })
      .then((r) => {
        if (!r.ok) throw new Error("HTTP " + r.status);
        return r.json();
      })
      .then((res) => {
        if (res && res.ok) {
          if (!STATE.turns.includes(userTurn)) STATE.turns.push(userTurn);
          const replyText = res.reply || (res.action ? `✓ ${res.action}` : (getLang() === "en" ? "Done." : "Listo."));
          STATE.turns.push({
            channel,
            role: "assistant",
            text: replyText,
            cards: Array.isArray(res.cards) ? res.cards : [],
            time_label: "",
            _local: true,
            _seenIds: baseline.seenIds,
            _seenTextCounts: baseline.seenTextCounts,
          });
          renderChat();
          if (res.ui && typeof window.LJ_applyUi === "function") {
            try { window.LJ_applyUi(res.ui); } catch (_) {}
          }
          if (res.ui && window.LJYellowNote && typeof window.LJYellowNote.applyUiHints === "function") {
            try { window.LJYellowNote.applyUiHints(res.ui); } catch (_) {}
          }
          if (res.ui && res.ui.open_copilot_tab && ["chat", "queue", "log"].includes(res.ui.open_copilot_tab)) {
            STATE.tab = res.ui.open_copilot_tab;
            syncTabUI();
          }
          refreshAllViews(res);
          syncFromServer();
          if (res.silent || (res.ui && res.ui.stop_audio)) {
            hardStopCopilotVoice(false);
          } else if ((speakAfter || STATE.voiceReply) && res.reply && window.LJ && typeof window.LJ.speak === "function") {
            const spokenTxt = res.spoken_summary || toConciseSpoken(res.reply, 310);
            const keepHumanVoiceLoop = Boolean(channel === "voice" && STATE.voiceSessionActive);
            startCopilotBargeIn();
            window.LJ.speak(spokenTxt, false, getLang(), null, () => {
              stopCopilotBargeIn();
              if (keepHumanVoiceLoop && STATE.voiceSessionActive && STATE.open && !STATE.listening && !STATE.starting) {
                setTimeout(() => {
                  if (STATE.voiceSessionActive && STATE.open && !STATE.listening && !STATE.starting) {
                    toggleMic();
                  }
                }, 320);
              }
            });
          }
          return res;
        }
        const errMsg = (res && (res.error || res.reply)) || (getLang() === "en" ? "Could not process request." : "No se pudo procesar la orden.");
        STATE.turns.push({
          channel: "chat",
          role: "assistant",
          text: "⚠️ " + errMsg,
          cards: [],
          time_label: "",
          _local: true,
          _seenIds: baseline.seenIds,
          _seenTextCounts: baseline.seenTextCounts,
        });
        renderChat();
        if (typeof window.showToast === "function") window.showToast("⚠️ " + errMsg);
        return res || null;
      })
      .catch((err) => {
        const msg = getLang() === "en"
          ? "Could not reach CEO Copilot server (" + (err && err.message ? err.message : "network") + ")."
          : "No pude conectar con el servidor de CEO Copilot (" + (err && err.message ? err.message : "red") + ").";
        STATE.turns.push({
          channel: "chat",
          role: "assistant",
          text: "⚠️ " + msg,
          cards: [],
          time_label: "",
          _local: true,
          _seenIds: baseline.seenIds,
          _seenTextCounts: baseline.seenTextCounts,
        });
        renderChat();
        if (typeof window.showToast === "function") window.showToast("⚠️ " + msg);
        return null;
      })
      .finally(() => {
        STATE.busy = false;
        const sub = document.getElementById("ljcSubLine");
        if (sub && !STATE.listening) sub.textContent = defaultSub;
        _drainLiveTurnQueue();
      });
  }

  function syncTabUI() {
    const tc = document.getElementById("ljcTabChat");
    const tq = document.getElementById("ljcTabQueue");
    const tl = document.getElementById("ljcTabLog");
    const bc = document.getElementById("ljcChatBody");
    const bq = document.getElementById("ljcQueueBody");
    const bl = document.getElementById("ljcLogBody");
    if (tc) tc.classList.toggle("active", STATE.tab === "chat");
    if (tq) tq.classList.toggle("active", STATE.tab === "queue");
    if (tl) tl.classList.toggle("active", STATE.tab === "log");
    if (bc) bc.style.display = STATE.tab === "chat" ? "flex" : "none";
    if (bq) bq.style.display = STATE.tab === "queue" ? "flex" : "none";
    if (bl) bl.style.display = STATE.tab === "log" ? "flex" : "none";
  }

  function resetCopilotMicUI() {
    STATE.listening = false;
    STATE.starting = false;
    if (STATE.silenceTimer) { clearTimeout(STATE.silenceTimer); STATE.silenceTimer = null; }
    const micBtn = document.getElementById("ljcMicBtn");
    if (micBtn) {
      micBtn.classList.remove("on", "is-listening");
      micBtn.textContent = "🎙️";
    }
    const sub = document.getElementById("ljcSubLine");
    if (sub) sub.textContent = "Comandos · Registro · Seguimiento en vivo";
  }

  function stopCopilotMic(silentAbort = false) {
    STATE.intentionalStop = Boolean(silentAbort);
    STATE.starting = false;
    if (STATE.silenceTimer) { clearTimeout(STATE.silenceTimer); STATE.silenceTimer = null; }
    if (STATE.mediaSession) {
      try {
        if (silentAbort) STATE.mediaSession.cancel();
        else STATE.mediaSession.stopAndSend();
      } catch (_) {}
      if (silentAbort) STATE.mediaSession = null;
    }
    if (STATE.recog) {
      const r = STATE.recog;
      STATE.recog = null;
      try {
        r.onstart = null;
        r.onresult = null;
        r.onend = null;
        r.onerror = null;
        r.stop();
      } catch (_) {
        try { if (typeof r.abort === "function") r.abort(); } catch (__) {}
      }
    }
    if (silentAbort) STATE.bufferedTranscript = "";
    resetCopilotMicUI();
    if (window.LJVoice && typeof window.LJVoice.release === "function") {
      window.LJVoice.release("copilot");
    }
  }

  if (window.LJVoice && typeof window.LJVoice.register === "function") {
    window.LJVoice.register("copilot", stopCopilotMic);
  }

  function formatLocalMicError(code, langCode) {
    if (window.LJVoice && typeof window.LJVoice.formatSpeechError === "function") {
      return window.LJVoice.formatSpeechError(code, langCode);
    }
    const es = langCode !== "en";
    if (code === "not-allowed" || code === "service-not-allowed") {
      return es ? "Permiso de micrófono denegado. Habilítalo en el navegador o escribe aquí." : "Microphone permission denied. Enable it in browser or type here.";
    }
    if (code === "audio-capture") {
      return es ? "No se detectó micrófono disponible. Escribe tu orden aquí." : "No microphone detected. Type your command here.";
    }
    if (code === "network") {
      return es ? "Servicio de reconocimiento de voz no disponible (error de red). Escribe aquí." : "Speech recognition unavailable (network error). Type here.";
    }
    if (code === "no-speech") {
      return es ? "No se detectó voz. Intenta de nuevo o escribe aquí." : "No speech detected. Try again or type here.";
    }
    if (code === "aborted") return "";
    return es ? `No se pudo iniciar el micrófono (${code}). Escribe aquí.` : `Could not start microphone (${code}). Type here.`;
  }

  function toggleMic() {
    const curLang = getLang();
    const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
    const micBtn = document.getElementById("ljcMicBtn");
    const inp = document.getElementById("ljcInput");

    if (STATE.mediaSession) {
      STATE.mediaSession.stopAndSend();
      return;
    }

    if (STATE.listening || STATE.starting || STATE.recog) {
      const toSend = (STATE.bufferedTranscript || "").trim();
      STATE.bufferedTranscript = "";
      stopCopilotMic(true);
      if (inp) inp.value = "";
      if (toSend) sendLiveTurn(toSend, "voice", true);
      return;
    }

    STATE.starting = true;
    stopCopilotBargeIn();
    if (window.LJVoice && typeof window.LJVoice.register === "function") {
      window.LJVoice.register("copilot", stopCopilotMic);
      window.LJVoice.acquire("copilot");
    } else {
      if (typeof window.stopAllBotVoice === "function") try { window.stopAllBotVoice(); } catch (_) {}
      if (window.CEOSplash3D && typeof window.CEOSplash3D.stopAll === "function") try { window.CEOSplash3D.stopAll(); } catch (_) {}
    }

    function startCopilotMediaRecorder() {
      if (!window.LJVoice || typeof window.LJVoice.startMediaRecorder !== "function") {
        STATE.starting = false;
        showMicNotice(
          curLang === "en"
            ? "Live microphone unavailable in this browser. Type your command below."
            : "Micrófono no disponible en este navegador. Escribe tu orden abajo.",
          false
        );
        if (inp) try { inp.focus(); } catch (_) {}
        if (window.LJVoice && typeof window.LJVoice.release === "function") window.LJVoice.release("copilot");
        return;
      }
      STATE.starting = false;
      STATE.listening = true;
      if (micBtn) { micBtn.classList.add("on", "is-listening"); micBtn.textContent = "⏹️"; }
      const sub = document.getElementById("ljcSubLine");
      if (sub) sub.textContent = curLang === "en" ? "🎙️ Recording… tap ⏹️ to send" : "🎙️ Grabando… toca ⏹️ para enviar";

      STATE.mediaSession = window.LJVoice.startMediaRecorder({
        lang: curLang,
        apiBase: "",
        onLevel(rms, elapsedMs) {
          const s = Math.max(0, Math.floor(elapsedMs / 1000));
          if (sub && STATE.listening) sub.textContent = curLang === "en" ? `🎙️ Recording ${s}s…` : `🎙️ Grabando ${s}s…`;
        },
        onTranscribing() {
          if (sub) sub.textContent = curLang === "en" ? "⏳ Transcribing…" : "⏳ Transcribiendo…";
        },
        onTranscript(txt) {
          STATE.mediaSession = null;
          resetCopilotMicUI();
          if (window.LJVoice && typeof window.LJVoice.release === "function") window.LJVoice.release("copilot");
          if (inp) inp.value = "";
          if (isStopVoiceCmd(txt)) { hardStopCopilotVoice(true); return; }
          sendLiveTurn(txt, "voice", true);
        },
        onEmpty() {
          STATE.mediaSession = null;
          resetCopilotMicUI();
          if (window.LJVoice && typeof window.LJVoice.release === "function") window.LJVoice.release("copilot");
          showMicNotice(
            curLang === "es" ? "No escuché voz clara. Pulsa 🎙️ de nuevo o escribe abajo." : "No clear speech detected. Try again or type below.",
            false
          );
        },
        onError(code) {
          STATE.mediaSession = null;
          resetCopilotMicUI();
          if (window.LJVoice && typeof window.LJVoice.release === "function") window.LJVoice.release("copilot");
          showMicNotice(formatLocalMicError(code, curLang), true);
          if (inp) try { inp.focus(); } catch (_) {}
        },
      });
    }

    const preferRec = window.LJVoice && typeof window.LJVoice.preferAudioRecorder === "function" && window.LJVoice.preferAudioRecorder();
    if (!SR || preferRec) {
      startCopilotMediaRecorder();
      return;
    }

    if (STATE.mediaSession) {
      try {
        if (silentAbort) STATE.mediaSession.cancel();
        else STATE.mediaSession.stopAndSend();
      } catch (_) {}
      if (silentAbort) STATE.mediaSession = null;
    }
    if (STATE.recog) {
      stopCopilotMic(true);
      STATE.starting = true;
      if (window.LJVoice && typeof window.LJVoice.acquire === "function") window.LJVoice.acquire("copilot");
    }

    const r = new SR();
    r.lang = curLang === "en" ? "en-US" : "es-CO";
    r.continuous = true;
    r.interimResults = true;
    r.maxAlternatives = 1;
    STATE.recog = r;
    STATE.bufferedTranscript = "";
    STATE.intentionalStop = false;

    function flushCopilotVoice() {
      if (STATE.silenceTimer) { clearTimeout(STATE.silenceTimer); STATE.silenceTimer = null; }
      const toSend = (STATE.bufferedTranscript || "").trim();
      STATE.bufferedTranscript = "";
      stopCopilotMic(true);
      if (inp) inp.value = "";
      if (toSend) sendLiveTurn(toSend, "voice", true);
    }

    r.onstart = () => {
      STATE.starting = false;
      STATE.listening = true;
      if (micBtn) {
        micBtn.classList.add("on", "is-listening");
        micBtn.textContent = "⏹️";
      }
      const sub = document.getElementById("ljcSubLine");
      if (sub) sub.textContent = curLang === "en" ? "🎙️ Listening…" : "🎙️ Escuchando…";
    };

    r.onresult = (e) => {
      let combined = "";
      for (let i = 0; i < e.results.length; i++) {
        const seg = (e.results[i][0] && e.results[i][0].transcript) || "";
        if (seg) combined += (combined ? " " : "") + seg.trim();
      }
      combined = combined.trim();
      if (combined) {
        if (isStopVoiceCmd(combined)) {
          STATE.bufferedTranscript = "";
          if (inp) inp.value = "";
          hardStopCopilotVoice(true);
          return;
        }
        STATE.bufferedTranscript = combined;
        if (inp) inp.value = combined;
        if (STATE.silenceTimer) clearTimeout(STATE.silenceTimer);
        STATE.silenceTimer = setTimeout(flushCopilotVoice, 1900);
      }
    };

    r.onerror = (ev) => {
      const code = (ev && ev.error) ? String(ev.error) : "unknown";
      if (code === "no-speech" && (STATE.bufferedTranscript || "").trim()) {
        flushCopilotVoice();
        return;
      }
      if (STATE.recog === r) {
        try { r.onend = null; r.stop(); } catch (_) {}
        STATE.recog = null;
      }
      if (code === "network" || code === "service-not-allowed" || code === "language-not-supported") {
        if (window.LJVoice && typeof window.LJVoice.markAudioRecorderPreferred === "function") {
          window.LJVoice.markAudioRecorderPreferred();
        }
        startCopilotMediaRecorder();
        return;
      }
      resetCopilotMicUI();
      if (window.LJVoice && typeof window.LJVoice.release === "function") window.LJVoice.release("copilot");
      if (code !== "aborted" && !STATE.intentionalStop) {
        const msg = formatLocalMicError(code, curLang);
        if (msg) {
          showMicNotice(msg, code !== "no-speech");
          if (inp) try { inp.focus(); } catch (_) {}
        }
      }
    };

    r.onend = () => {
      const toSend = (!STATE.intentionalStop && (STATE.bufferedTranscript || "").trim()) ? STATE.bufferedTranscript.trim() : "";
      STATE.bufferedTranscript = "";
      if (STATE.recog === r) STATE.recog = null;
      resetCopilotMicUI();
      if (window.LJVoice && typeof window.LJVoice.release === "function") window.LJVoice.release("copilot");
      if (toSend) {
        if (inp) inp.value = "";
        sendLiveTurn(toSend, "voice", true);
      }
    };

    try {
      r.start();
    } catch (err) {
      if (STATE.recog === r) STATE.recog = null;
      resetCopilotMicUI();
      if (window.LJVoice && typeof window.LJVoice.release === "function") window.LJVoice.release("copilot");
      const msg = curLang === "en"
        ? `Could not start microphone (${(err && err.message) || "unavailable"}). Type your command below.`
        : `No se pudo iniciar el micrófono (${(err && err.message) || "no disponible"}). Escribe tu orden abajo.`;
      showMicNotice(msg, true);
      if (inp) try { inp.focus(); } catch (_) {}
    }
  }

  // ───────────────────────────────────────────────────────────────────────────
  // 5. Mount & Bind Events
  // ───────────────────────────────────────────────────────────────────────────
  function mount() {
    if (!document.body) { requestAnimationFrame(mount); return; }
    document.body.appendChild(drawer);
    document.body.appendChild(reopenFab);
    injectHeaderToggle();
    applyOpenState();

    document.getElementById("ljcCollapseBtn").onclick = () => { STATE.open = false; applyOpenState(); };
    reopenFab.onclick = () => { STATE.open = true; applyOpenState(); };
    document.getElementById("ljcSweepBtn").onclick = triggerManualSweep;
    document.getElementById("ljcVoiceToggle").onclick = (ev) => {
      STATE.voiceReply = !STATE.voiceReply;
      try { localStorage.setItem("ljCopilotVoiceReply", STATE.voiceReply ? "1" : "0"); } catch (_) {}
      ev.currentTarget.textContent = STATE.voiceReply ? "🔊 Voz" : "🔇 Voz";
      ev.currentTarget.classList.toggle("on", STATE.voiceReply);
      if (!STATE.voiceReply && window.LJ && typeof window.LJ.stopAudio === "function") {
        window.LJ.stopAudio();
      }
    };
    const stopBtn = document.getElementById("ljcStopSpeakBtn");
    if (stopBtn) stopBtn.onclick = () => hardStopCopilotVoice(false);
    document.getElementById("ljcTabChat").onclick = () => { STATE.tab = "chat"; syncTabUI(); };
    document.getElementById("ljcTabQueue").onclick = () => { STATE.tab = "queue"; syncTabUI(); syncFromServer(); };
    document.getElementById("ljcTabLog").onclick = () => { STATE.tab = "log"; syncTabUI(); syncFromServer(); };

    const inp = document.getElementById("ljcInput");
    document.getElementById("ljcSendBtn").onclick = () => sendLiveTurn(inp.value, "chat", false);
    inp.onkeydown = (e) => { if (e.key === "Enter") { e.preventDefault(); sendLiveTurn(inp.value, "chat", false); } };
    document.getElementById("ljcMicBtn").onclick = toggleMic;

    document.getElementById("ljcQuickChips").addEventListener("click", (ev) => {
      const chip = ev.target.closest(".ljc-chip");
      if (!chip) return;
      if (chip.dataset.send) {
        sendLiveTurn(chip.dataset.send, "chat", false);
      } else if (chip.dataset.prefill) {
        inp.value = chip.dataset.prefill;
        inp.focus();
      }
    });

    drawer.addEventListener("click", handleCardButtonClick);

    // Expose public bridge so 3D Splash Voice (`ceo-splash-3d.js`) syncs immediately
    window.LJCopilot = {
      syncFromServer,
      sendLiveTurn,
      showMicNotice,
      stopMic: stopCopilotMic,
      open: () => { STATE.open = true; applyOpenState(); },
      close: () => { STATE.open = false; applyOpenState(); },
      openQueue: () => { STATE.open = true; STATE.tab = "queue"; applyOpenState(); syncTabUI(); syncFromServer(); },
    };

    syncFromServer();
    setInterval(pollPulse, 12000);
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", mount);
  } else {
    mount();
  }
})();
