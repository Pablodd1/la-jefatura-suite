/**
 * La Jefatura & El Jefecito — Big Yellow Paper Sticky-Note Task Checklist + Cloud Web/Docs Skill UI
 * (`widgets/yellow-note-and-web-skill.js`)
 *
 * Features:
 *   1. Big Yellow Lined-Paper Sticky Note (`#ljYellowPaperNote`) that stays pinned on screen across
 *      views/refreshes, backed by SQLite `mc.db` (`/api/tasks/yellow_notes`, `/api/tasks/checklist/*`).
 *   2. Lets CEO Juan decide which task has a checklist (or create a new task + checklist), tag incoming
 *      items (`📞 Llamada`, `💬 WhatsApp`, `✈️ Texto`, `❓ Pregunta`, `🚨 Urgente`, `🌐 Internet`),
 *      check/uncheck items with immediate cloud save (`✓ Guardado`), and write freeform paper notes.
 *   3. Cloud Open-Source Internet, Google Search & Documentation Reader drawer (`#ljWebSkillModal`)
 *      hitting `/api/web_skill/research` with 1-click export into a pinned Yellow Paper Checklist.
 */
(function () {
  "use strict";

  if (window.__ljYellowNoteMounted) return;
  window.__ljYellowNoteMounted = true;

  const STATE = {
    allTasks: [],
    pinnedNotes: [],
    activeTaskId: "",
    activeBundle: null,
    filterTag: "all",
    onlyUrgent: false,
    onlyPending: false,
    expandedItemId: "",
    saveStatus: "✓ Guardado en nube",
    noteDebounce: null,
    dragging: false,
    dragOffsetX: 0,
    dragOffsetY: 0,
    webBusy: false,
    lastWebResult: null,
  };

  function esc(s) {
    return String(s == null ? "" : s)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  const TAGS = [
    { id: "urgent", lbl: "🚨 Urgente" },
    { id: "call", lbl: "📞 Llamada" },
    { id: "whatsapp", lbl: "💬 WhatsApp" },
    { id: "text", lbl: "✈️ Texto/TG" },
    { id: "question", lbl: "❓ Pregunta" },
    { id: "web", lbl: "🌐 Web/Docs" },
    { id: "todo", lbl: "📝 Por Hacer" },
  ];

  const css = document.createElement("style");
  css.id = "lj-yellow-note-styles";
  css.textContent = `
    #ljYellowDockBar {
      position: fixed;
      left: 16px;
      bottom: 16px;
      z-index: 9450;
      display: flex;
      gap: 8px;
      align-items: center;
      flex-wrap: wrap;
    }
    .lj-ydock-btn {
      display: inline-flex;
      align-items: center;
      gap: 7px;
      padding: 9px 14px;
      border-radius: 999px;
      font-size: 12.5px;
      font-weight: 800;
      cursor: pointer;
      border: 1.5px solid #ca8a04;
      background: linear-gradient(180deg, #fef08a 0%, #fde047 100%);
      color: #422006;
      box-shadow: 0 8px 22px rgba(161, 98, 7, 0.25);
      transition: transform 0.14s ease, box-shadow 0.14s ease;
    }
    .lj-ydock-btn:hover {
      transform: translateY(-1px);
      box-shadow: 0 10px 26px rgba(161, 98, 7, 0.34);
    }
    .lj-ydock-btn.web {
      background: var(--panel, #fffefb);
      color: var(--txt, #1c1917);
      border-color: var(--hair, rgba(41,37,36,0.22));
      box-shadow: 0 8px 20px rgba(0, 0, 0, 0.12);
    }
    #ljYellowPaperNote {
      position: fixed;
      left: 22px;
      top: 76px;
      width: 470px;
      max-width: calc(100vw - 32px);
      max-height: calc(100vh - 104px);
      z-index: 9480;
      display: none;
      flex-direction: column;
      border-radius: 6px 6px 18px 6px;
      border: 1.5px solid #eab308;
      background:
        linear-gradient(90deg, transparent 36px, rgba(220, 38, 38, 0.28) 36px, rgba(220, 38, 38, 0.28) 38px, transparent 38px),
        repeating-linear-gradient(180deg, #fef9c3 0px, #fef9c3 29px, rgba(202, 138, 4, 0.24) 30px);
      background-color: #fef9c3;
      color: #1c1917;
      box-shadow: 0 22px 48px rgba(66, 32, 6, 0.28), 0 4px 12px rgba(0, 0, 0, 0.12);
      font-family: 'Inter', -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
      overflow: hidden;
    }
    #ljYellowPaperNote.open { display: flex; }
    #ljYellowPaperNote.compact { width: 360px; }
    .lj-yn-tape {
      background: linear-gradient(180deg, #fde047 0%, #facc15 100%);
      border-bottom: 2px solid #eab308;
      padding: 10px 14px;
      cursor: grab;
      display: flex;
      justify-content: space-between;
      align-items: center;
      gap: 8px;
      user-select: none;
    }
    .lj-yn-tape:active { cursor: grabbing; }
    .lj-yn-title-wrap {
      display: flex;
      align-items: center;
      gap: 8px;
      font-weight: 900;
      font-size: 13.5px;
      color: #422006;
    }
    .lj-yn-save-pill {
      font-size: 10.5px;
      font-weight: 800;
      padding: 2px 8px;
      border-radius: 999px;
      background: rgba(255, 255, 255, 0.72);
      color: #166534;
      border: 1px solid rgba(22, 101, 52, 0.25);
    }
    .lj-yn-hdr-btns { display: flex; gap: 5px; align-items: center; }
    .lj-yn-ibtn {
      border: 1px solid rgba(113, 63, 18, 0.28);
      background: rgba(255, 255, 255, 0.65);
      color: #422006;
      border-radius: 7px;
      padding: 3px 8px;
      font-size: 11.5px;
      font-weight: 800;
      cursor: pointer;
    }
    .lj-yn-ibtn:hover { background: #ffffff; }
    .lj-yn-body {
      padding: 12px 14px 14px 46px;
      overflow-y: auto;
      display: flex;
      flex-direction: column;
      gap: 10px;
    }
    .lj-yn-select, .lj-yn-in {
      width: 100%;
      box-sizing: border-box;
      border: 1px solid rgba(161, 98, 7, 0.42);
      background: rgba(255, 255, 255, 0.82);
      color: #1c1917;
      border-radius: 8px;
      padding: 7px 9px;
      font-size: 12.5px;
      font-weight: 600;
    }
    .lj-yn-tag-bar {
      display: flex;
      gap: 4px;
      flex-wrap: wrap;
    }
    .lj-yn-tag {
      font-size: 10.5px;
      font-weight: 800;
      padding: 3px 7px;
      border-radius: 999px;
      border: 1px solid rgba(161, 98, 7, 0.35);
      background: rgba(255, 255, 255, 0.65);
      color: #422006;
      cursor: pointer;
    }
    .lj-yn-tag.active {
      background: #422006;
      color: #fef08a;
      border-color: #422006;
    }
    .lj-yn-item {
      display: flex;
      flex-direction: column;
      gap: 5px;
      padding: 7px 9px;
      border-radius: 9px;
      background: rgba(255, 255, 255, 0.62);
      border: 1px solid rgba(202, 138, 4, 0.28);
    }
    .lj-yn-item-top {
      display: flex;
      align-items: flex-start;
      gap: 7px;
      width: 100%;
    }
    .lj-yn-item-actions {
      display: flex;
      align-items: center;
      gap: 6px;
      flex-wrap: wrap;
      padding-left: 26px;
    }
    .lj-yn-light-btn {
      display: inline-flex;
      align-items: center;
      gap: 5px;
      padding: 2px 8px;
      border-radius: 999px;
      font-size: 10.5px;
      font-weight: 800;
      cursor: pointer;
      border: 1px solid rgba(0, 0, 0, 0.16);
      background: #ffffff;
      color: #1c1917;
    }
    .lj-yn-light-btn.sent {
      background: #dcfce7;
      border-color: #16a34a;
      color: #14532d;
    }
    .lj-yn-light-btn.replied {
      background: #e0f2fe;
      border-color: #0284c7;
      color: #0c4a6e;
    }
    .lj-yn-light-btn.not_sent {
      background: #fee2e2;
      border-color: #dc2626;
      color: #7f1d1d;
    }
    .lj-yn-led {
      width: 8px;
      height: 8px;
      border-radius: 999px;
      display: inline-block;
      flex-shrink: 0;
    }
    .lj-yn-led.sent {
      background: #16a34a;
      box-shadow: 0 0 6px #16a34a;
    }
    .lj-yn-led.replied {
      background: #0284c7;
      box-shadow: 0 0 6px #0284c7;
    }
    .lj-yn-led.not_sent {
      background: #dc2626;
      box-shadow: 0 0 6px #dc2626;
    }
    .lj-yn-replies-sub {
      margin-left: 26px;
      padding-left: 8px;
      border-left: 2.5px solid #0284c7;
      display: flex;
      flex-direction: column;
      gap: 4px;
    }
    .lj-yn-reply-card {
      background: rgba(255, 255, 255, 0.88);
      border: 1px solid rgba(14, 116, 144, 0.24);
      border-radius: 7px;
      padding: 5px 8px;
      font-size: 11.5px;
      line-height: 1.38;
      color: #1c1917;
    }
    .lj-yn-reply-card.sent {
      border-color: rgba(22, 163, 74, 0.35);
      background: rgba(240, 253, 244, 0.9);
    }
    .lj-yn-reply-log-box {
      background: rgba(255, 255, 255, 0.66);
      border: 1px solid rgba(161, 98, 7, 0.34);
      border-radius: 10px;
      padding: 8px 10px;
      display: flex;
      flex-direction: column;
      gap: 7px;
    }
    .lj-yn-quick-checks {
      display: flex;
      gap: 10px;
      align-items: center;
      flex-wrap: wrap;
      padding: 5px 8px;
      border-radius: 8px;
      background: rgba(255, 255, 255, 0.68);
      border: 1px solid rgba(161, 98, 7, 0.3);
      font-size: 11.5px;
      font-weight: 800;
      color: #422006;
    }
    .lj-yn-quick-checks label {
      display: inline-flex;
      align-items: center;
      gap: 5px;
      cursor: pointer;
      user-select: none;
    }
    .lj-yn-item-txt.clickable {
      cursor: pointer;
    }
    .lj-yn-item-txt.clickable:hover {
      text-decoration: underline;
    }
    .lj-yn-ea-panel {
      margin-left: 24px;
      padding: 8px 9px;
      border-radius: 9px;
      background: #fffbeb;
      border: 1px solid #d97706;
      display: flex;
      flex-direction: column;
      gap: 6px;
    }
    .lj-yn-res-box {
      margin-left: 26px;
      padding: 5px 8px;
      border-radius: 7px;
      background: #ecfdf5;
      border: 1px solid #16a34a66;
      font-size: 11.5px;
      color: #14532d;
      line-height: 1.38;
    }
    .lj-yn-item.done {
      opacity: 0.68;
      background: rgba(254, 249, 195, 0.45);
    }
    .lj-yn-chk {
      width: 19px;
      height: 19px;
      margin-top: 1px;
      accent-color: #15803d;
      cursor: pointer;
      flex-shrink: 0;
    }
    .lj-yn-item-txt {
      flex: 1;
      font-size: 13px;
      font-weight: 700;
      line-height: 1.38;
      color: #1c1917;
      word-break: break-word;
    }
    .lj-yn-item.done .lj-yn-item-txt {
      text-decoration: line-through;
      color: #57534e;
    }
    .lj-yn-ch-badge {
      font-size: 10px;
      font-weight: 800;
      padding: 2px 6px;
      border-radius: 6px;
      background: #fef08a;
      border: 1px solid rgba(161, 98, 7, 0.35);
      color: #713f12;
      white-space: nowrap;
    }
    .lj-yn-notes {
      width: 100%;
      min-height: 78px;
      box-sizing: border-box;
      border: 1px dashed rgba(161, 98, 7, 0.5);
      border-radius: 8px;
      background: rgba(255, 255, 255, 0.55);
      color: #1c1917;
      padding: 8px 10px;
      font-size: 12.5px;
      line-height: 1.5;
      resize: vertical;
      font-family: inherit;
    }
    /* Cloud Internet & Docs Research Modal */
    #ljWebSkillModal {
      position: fixed;
      inset: 0;
      z-index: 9600;
      background: rgba(15, 23, 42, 0.45);
      display: none;
      align-items: center;
      justify-content: center;
      padding: 16px;
    }
    #ljWebSkillModal.open { display: flex; }
    .lj-ws-card {
      width: 680px;
      max-width: 96vw;
      max-height: 86vh;
      background: var(--panel, #fffefb);
      color: var(--txt, #1c1917);
      border: 1px solid var(--hair, rgba(41,37,36,0.18));
      border-radius: 18px;
      box-shadow: 0 24px 60px rgba(0, 0, 0, 0.25);
      display: flex;
      flex-direction: column;
      overflow: hidden;
    }
    @media (max-width: 640px) {
      #ljYellowDockBar {
        left: max(10px, env(safe-area-inset-left, 10px));
        bottom: max(12px, env(safe-area-inset-bottom, 12px));
      }
      .lj-ydock-btn { padding: 8px 11px; font-size: 12px; }
      #ljYellowPaperNote {
        left: 10px !important;
        top: 56px !important;
        width: calc(100vw - 20px) !important;
        max-height: calc(100dvh - 80px) !important;
      }
      .lj-yn-body { padding: 10px 10px 12px 26px; }
    }
  `;
  document.head.appendChild(css);

  function mountDom() {
    if (document.getElementById("ljYellowPaperNote")) return;

    const dock = document.createElement("div");
    dock.id = "ljYellowDockBar";
    dock.innerHTML = `
      <button type="button" class="lj-ydock-btn" id="ljDockYellowBtn" title="Abrir Nota Amarilla con Checklist Fijada en Pantalla">
        <span>📒 Nota Amarilla</span>
        <span id="ljDockYellowCnt" style="background:#422006;color:#fef08a;padding:1px 7px;border-radius:999px;font-size:11px">Checklist</span>
      </button>
      <button type="button" class="lj-ydock-btn web" id="ljDockWebSkillBtn" title="Buscar en Google, Internet y Documentación en Vivo (Open-Source Cloud)">
        <span>🌐 Internet &amp; Docs</span>
      </button>
      <a class="lj-ydock-btn web" href="/room" id="ljDockWarRoomLink" style="text-decoration:none;border-color:#0f766e;color:#115e59;background:#ccfbf1" title="Abrir Executive War Room (Nota Amarilla + Pizarra Miro + Llamadas con Staff)">
        <span>🤝 War Room</span>
      </a>
    `;
    document.body.appendChild(dock);

    const pad = document.createElement("div");
    pad.id = "ljYellowPaperNote";
    pad.innerHTML = `
      <div class="lj-yn-tape" id="ljYnDragHandle">
        <div class="lj-yn-title-wrap">
          <span>📌 NOTA AMARILLA · CHECKLIST</span>
          <span class="lj-yn-save-pill" id="ljYnSaveBadge">✓ Guardado</span>
        </div>
        <div class="lj-yn-hdr-btns">
          <button type="button" class="lj-yn-ibtn" id="ljYnOpenWarRoomBtn" style="background:#ccfbf1;color:#115e59;border-color:#0f766e" title="Abrir esta Nota Amarilla en el War Room colaborativo (Miro + Video/Voz + Staff)">🤝 War Room</button>
          <button type="button" class="lj-yn-ibtn" id="ljYnOpenAuditBtn" title="Ver Auditoría Total de transacciones, enviados, lecturas y aprobados">📋 Auditoría</button>
          <button type="button" class="lj-yn-ibtn" id="ljYnSizeBtn" title="Alternar tamaño Grande / Compacto">🔍 Grande</button>
          <button type="button" class="lj-yn-ibtn" id="ljYnMinBtn" title="Minimizar en esquina">_ Minimizar</button>
          <button type="button" class="lj-yn-ibtn" id="ljYnUnpinBtn" title="Desfijar de la pantalla">✕</button>
        </div>
      </div>
      <div class="lj-yn-body">
        <div style="display:flex;gap:6px;align-items:center;flex-wrap:wrap">
          <select id="ljYnTaskSelect" class="lj-yn-select" style="flex:1;min-width:160px"></select>
          <button type="button" class="lj-yn-ibtn" id="ljYnApproveTaskBtn" style="padding:7px 10px;background:#dcfce7;color:#14532d;border-color:#16a34a" title="Aprobar y cerrar esta tarea (se quita de la lista y queda registrada en Auditoría Total)">✅ Cerrar Tarea</button>
          <button type="button" class="lj-yn-ibtn" id="ljYnNewTaskBtn" style="padding:7px 10px;background:#fef08a">+ Nueva Tarea</button>
        </div>
        <div id="ljYnNewTaskBox" style="display:none;gap:6px;flex-direction:column;background:rgba(255,255,255,0.75);padding:8px;border-radius:8px;border:1px solid #ca8a04">
          <input id="ljYnNewTaskInput" class="lj-yn-in" placeholder="Título de la tarea para fijar en Nota Amarilla…">
          <div style="display:flex;gap:6px;justify-content:flex-end">
            <button type="button" class="lj-yn-ibtn" id="ljYnCancelNewBtn">Cancelar</button>
            <button type="button" class="lj-yn-ibtn" id="ljYnCreateNewBtn" style="background:#422006;color:#fef08a">Crear y Fijar</button>
          </div>
        </div>
        <div class="lj-yn-quick-checks">
          <label title="Filtrar solo tareas marcadas como Urgentes">
            <input type="checkbox" id="ljYnChkUrgent"> 🚨 Solo Urgentes
          </label>
          <label title="Filtrar solo tareas Pendientes (sin completar)">
            <input type="checkbox" id="ljYnChkPending"> ⏳ Solo Pendientes
          </label>
          <span style="margin-left:auto;font-size:10.5px;opacity:.8">Clic en cualquier tarea para asignar por Texto, Correo o Llamada</span>
        </div>
        <div style="display:flex;justify-content:space-between;align-items:center;gap:6px;flex-wrap:wrap">
          <div style="font-size:11.5px;font-weight:800;color:#713f12" id="ljYnProgressLbl">0 de 0 completados</div>
          <div class="lj-yn-tag-bar" id="ljYnFilterBar"></div>
        </div>
        <div style="display:flex;gap:5px;flex-wrap:wrap">
          <select id="ljYnAddTag" class="lj-yn-select" style="width:138px">
            ${TAGS.map((t) => `<option value="${t.id}">${t.lbl}</option>`).join("")}
          </select>
          <input id="ljYnAddInput" class="lj-yn-in" style="flex:1;min-width:160px" placeholder="Agregar llamada, WhatsApp, pregunta o pendiente…">
          <button type="button" class="lj-yn-ibtn" id="ljYnAddBtn" style="background:#422006;color:#fef08a;padding:7px 12px">+ Anotar</button>
        </div>
        <div id="ljYnChecklistBox" style="display:flex;flex-direction:column;gap:6px"></div>
        <div class="lj-yn-reply-log-box" id="ljYnRepliesPanel">
          <div style="display:flex;justify-content:space-between;align-items:center;gap:6px;flex-wrap:wrap">
            <div style="font-size:11.5px;font-weight:900;color:#422006">💬 Respuestas &amp; Estado de Envío de esta Tarea</div>
            <div id="ljYnDispatchSummary" style="display:flex;gap:5px;flex-wrap:wrap;align-items:center"></div>
          </div>
          <div style="display:flex;gap:5px;flex-wrap:wrap">
            <select id="ljYnReplyCh" class="lj-yn-select" style="width:112px;padding:5px 7px;font-size:11.5px">
              <option value="whatsapp">💬 WhatsApp</option>
              <option value="call">📞 Llamada</option>
              <option value="telegram">✈️ Telegram</option>
              <option value="email">✉️ Correo</option>
              <option value="sms">📱 SMS</option>
            </select>
            <input id="ljYnReplySender" class="lj-yn-in" style="width:125px;padding:5px 7px;font-size:11.5px" placeholder="Quién respondió…">
            <input id="ljYnReplyInput" class="lj-yn-in" style="flex:1;min-width:150px;padding:5px 7px;font-size:11.5px" placeholder="Registrar respuesta bajo esta tarea…">
            <button type="button" class="lj-yn-ibtn" id="ljYnReplyAddBtn" style="background:#0369a1;color:#fff;border-color:#0369a1;padding:5px 10px">+ Respuesta</button>
          </div>
          <div id="ljYnTaskRepliesList" style="display:flex;flex-direction:column;gap:5px;max-height:170px;overflow-y:auto"></div>
        </div>
        <div>
          <div style="font-size:11px;font-weight:800;color:#713f12;margin-bottom:4px">✍️ Apuntes Rápidos en Papel (llamadas, preguntas, acuerdos — auto-guardado):</div>
          <textarea id="ljYnPaperText" class="lj-yn-notes" placeholder="Escribe notas libres de la llamada, WhatsApp o pendientes urgentes aquí…"></textarea>
        </div>
      </div>
    `;
    document.body.appendChild(pad);

    const modal = document.createElement("div");
    modal.id = "ljWebSkillModal";
    modal.innerHTML = `
      <div class="lj-ws-card">
        <div style="padding:14px 18px;border-bottom:1px solid var(--hair,rgba(0,0,0,.12));display:flex;justify-content:space-between;align-items:center;background:var(--panel2,#faf7f0)">
          <div>
            <div style="font-size:14.5px;font-weight:900">🌐 Búsqueda en Vivo Google, Internet &amp; Lector de Documentación (Cloud Open-Source)</div>
            <div style="font-size:11.5px;opacity:.75" id="ljWsEnginesBadge">Motores activos: DDGS Open-Source + Google Search Grounding + Lector Docs/PDF/Formularios</div>
          </div>
          <button type="button" class="lj-yn-ibtn" id="ljWsCloseBtn">✕ Cerrar</button>
        </div>
        <div style="padding:16px 18px;overflow-y:auto;display:flex;flex-direction:column;gap:12px">
          <div style="display:flex;gap:8px;flex-wrap:wrap">
            <input id="ljWsQueryIn" class="lj-yn-in" style="flex:1;min-width:240px;background:var(--panel,#fff);color:var(--txt,#1c1917)" placeholder="Busca en Google o pega una URL/documentación/PDF (ej. requisitos permisos WPC Miami o https://…)">
            <button type="button" class="lj-ydock-btn" id="ljWsRunBtn" style="border-radius:10px;padding:8px 16px">🔎 Investigar en Vivo</button>
          </div>
          <div id="ljWsResultBox" style="font-size:13px;line-height:1.55;display:flex;flex-direction:column;gap:10px">
            <div style="opacity:.72;font-size:12.5px">También puedes pedírselo directo por voz o chat a <b>El Jefecito</b> (ej. <i>«Busca en Google precios mayoristas de paneles WPC en Miami»</i> o <i>«Lee la documentación en https://…»</i>).</div>
          </div>
        </div>
      </div>
    `;
    document.body.appendChild(modal);

    bindEvents();
    refreshAllNotes(true);
  }

  function setSaveStatus(txt) {
    STATE.saveStatus = txt;
    const el = document.getElementById("ljYnSaveBadge");
    if (el) el.textContent = txt;
  }

  function refreshAllNotes(autoOpenPinned = false) {
    return fetch("/api/tasks/yellow_notes")
      .then((r) => (r.ok ? r.json() : null))
      .then((data) => {
        if (!data || !data.ok) return null;
        STATE.allTasks = data.tasks_with_notes || [];
        STATE.pinnedNotes = data.pinned_notes || [];

        const totalPending = STATE.pinnedNotes.reduce((acc, n) => acc + ((n.counts && n.counts.pending) || 0), 0);
        const cntEl = document.getElementById("ljDockYellowCnt");
        if (cntEl) {
          cntEl.textContent = STATE.pinnedNotes.length
            ? `${totalPending} pend.`
            : "Abrir";
        }

        if (!STATE.activeTaskId) {
          if (STATE.pinnedNotes.length) STATE.activeTaskId = STATE.pinnedNotes[0].task_id;
          else if (STATE.allTasks.length) STATE.activeTaskId = STATE.allTasks[0].task_id;
          else STATE.activeTaskId = "PINNED-MASTER";
        }

        const match = STATE.allTasks.find((t) => t.task_id === STATE.activeTaskId) || STATE.pinnedNotes[0] || null;
        if (match) STATE.activeBundle = match;

        renderYellowPad();

        if (autoOpenPinned && STATE.pinnedNotes.length) {
          const firstPinned = STATE.pinnedNotes[0];
          if (firstPinned && !firstPinned.sticky.minimized) {
            const pad = document.getElementById("ljYellowPaperNote");
            if (pad) pad.classList.add("open");
          }
        }
        return data;
      })
      .catch(() => null);
  }

  function renderYellowPad() {
    const sel = document.getElementById("ljYnTaskSelect");
    const box = document.getElementById("ljYnChecklistBox");
    const prog = document.getElementById("ljYnProgressLbl");
    const fbar = document.getElementById("ljYnFilterBar");
    const notesArea = document.getElementById("ljYnPaperText");
    const pad = document.getElementById("ljYellowPaperNote");
    if (!sel || !box || !pad) return;

    const options = STATE.allTasks.length
      ? STATE.allTasks
      : [{ task_id: "PINNED-MASTER", task: { title: "📒 Nota Amarilla — Pendientes Rápidos del CEO" }, counts: { done: 0, total: 0 } }];

    sel.innerHTML = options.map((b) => {
      const c = b.counts || { done: 0, total: 0 };
      const ds = b.dispatch_summary || {};
      const lightIcon = ds.task_status === "replied" ? "🔵 " : (ds.task_status === "sent" ? "🟢 " : "🔴 ");
      const badge = c.total ? ` [${c.done}/${c.total}]` : "";
      const repBadge = ds.replies_count ? ` · 💬${ds.replies_count}` : "";
      const pinMark = b.sticky && b.sticky.pinned_on_screen ? "📌 " : "";
      return `<option value="${esc(b.task_id)}" ${b.task_id === STATE.activeTaskId ? "selected" : ""}>${lightIcon}${pinMark}${esc((b.task && b.task.title) || b.task_id)}${badge}${repBadge}</option>`;
    }).join("");

    const bundle = STATE.activeBundle || options[0];
    const items = (bundle && bundle.items) || [];
    const taskReplies = (bundle && bundle.replies) || [];
    const dispSum = (bundle && bundle.dispatch_summary) || { sent_count: 0, not_sent_count: items.length, replies_count: taskReplies.length, task_status: "not_sent" };
    const counts = (bundle && bundle.counts) || { done: 0, total: 0, pending: 0 };
    if (prog) {
      prog.textContent = `${counts.done} de ${counts.total} completados · ${counts.pending} pendientes`;
    }

    const dispSumEl = document.getElementById("ljYnDispatchSummary");
    if (dispSumEl) {
      const tStatus = dispSum.task_status || "not_sent";
      const tLbl = tStatus === "replied" ? "RESPONDIDO" : (tStatus === "sent" ? "ENVIADO" : "NO ENVIADO");
      dispSumEl.innerHTML = `
        <span class="lj-yn-light-btn ${esc(tStatus)}" style="cursor:default"><span class="lj-yn-led ${esc(tStatus)}"></span>${tLbl}</span>
        <span style="font-size:10.5px;font-weight:800;color:#14532d">🟢 ${dispSum.sent_count || 0}</span>
        <span style="font-size:10.5px;font-weight:800;color:#7f1d1d">🔴 ${dispSum.not_sent_count || 0}</span>
        <span style="font-size:10.5px;font-weight:800;color:#0c4a6e">💬 ${dispSum.replies_count || 0}</span>
      `;
    }

    const taskRepliesListEl = document.getElementById("ljYnTaskRepliesList");
    if (taskRepliesListEl) {
      if (!taskReplies.length) {
        taskRepliesListEl.innerHTML = `<div style="font-size:11.5px;color:#713f12;opacity:.82">Sin respuestas registradas todavía bajo esta tarea. Usa el cuadro arriba para guardar cada respuesta recibida.</div>`;
      } else {
        taskRepliesListEl.innerHTML = taskReplies.map((r) => {
          const isSent = r.direction === "sent";
          const stCls = isSent ? "sent" : "replied";
          const dirLbl = isSent ? "🟢 ENVIADO" : "💬 RESPUESTA";
          return `
            <div class="lj-yn-reply-card ${esc(stCls)}">
              <div style="display:flex;justify-content:space-between;align-items:center;gap:6px;flex-wrap:wrap;margin-bottom:2px">
                <span style="font-weight:900;font-size:10.5px">${dirLbl} · ${esc(r.sender || "Contacto")} ${r.channel ? `(${esc(r.channel.toUpperCase())})` : ""}</span>
                <span style="font-size:10px;opacity:.75">${esc(r.time_str || "")}</span>
              </div>
              <div style="white-space:pre-wrap">${esc(r.message)}</div>
            </div>`;
        }).join("");
      }
    }

    if (fbar) {
      fbar.innerHTML = [
        `<button type="button" class="lj-yn-tag ${STATE.filterTag === "all" ? "active" : ""}" data-ftag="all">Todos (${items.length})</button>`,
        ...TAGS.filter((t) => items.some((i) => i.channel_tag === t.id)).map(
          (t) => `<button type="button" class="lj-yn-tag ${STATE.filterTag === t.id ? "active" : ""}" data-ftag="${t.id}">${t.lbl}</button>`
        ),
      ].join("");
      fbar.querySelectorAll("[data-ftag]").forEach((btn) => {
        btn.onclick = () => {
          STATE.filterTag = btn.dataset.ftag;
          renderYellowPad();
        };
      });
    }

    const chkUrg = document.getElementById("ljYnChkUrgent");
    const chkPend = document.getElementById("ljYnChkPending");
    if (chkUrg) chkUrg.checked = STATE.onlyUrgent;
    if (chkPend) chkPend.checked = STATE.onlyPending;

    const visibleItems = items.filter((i) => {
      if (STATE.filterTag !== "all" && i.channel_tag !== STATE.filterTag) return false;
      if (STATE.onlyUrgent && !(i.is_urgent || i.channel_tag === "urgent")) return false;
      if (STATE.onlyPending && i.checked) return false;
      return true;
    });

    const EA_STAFF = [
      { name: "Juan David García (CEO)", contact: "+17866575441" },
      { name: "Jasmel Acosta (CTO)", contact: "jasmelacosta@gmail.com" },
      { name: "Equipo UNITEC USA", contact: "8897658040" },
      { name: "Bodega & Muelles Medellín", contact: "8897658040" },
      { name: "Otro Contacto", contact: "" },
    ];

    if (!visibleItems.length) {
      box.innerHTML = `<div style="font-size:12.5px;color:#713f12;padding:8px 4px">Sin puntos con este filtro. Desmarca Urgentes/Pendientes o agrega una nueva tarea arriba.</div>`;
    } else {
      box.innerHTML = visibleItems.map((it) => {
        const ds = it.dispatch_status || "not_sent";
        const lightLbl = ds === "replied" ? "Respondido" : (ds === "sent" ? "Enviado" : "No enviado");
        const isUrg = Boolean(it.is_urgent || it.channel_tag === "urgent");
        const isOpenEa = STATE.expandedItemId === it.item_id;
        const itemReplies = Array.isArray(it.replies) ? it.replies : [];
        const resBoxHtml = it.resolution_text ? `
          <div class="lj-yn-res-box">
            <b>${it.resolution_status === "resolved" ? "✅ Resolución" : "🔄 Avance"}</b>${it.resolved_at_human ? ` (${esc(it.resolved_at_human)})` : ""}: ${esc(it.resolution_text)}
          </div>` : "";
        const repliesHtml = itemReplies.length ? `
          <div class="lj-yn-replies-sub">
            ${itemReplies.map((rp) => `
              <div class="lj-yn-reply-card ${rp.direction === "sent" ? "sent" : ""}">
                <div style="display:flex;justify-content:space-between;gap:6px;font-size:10px;font-weight:800;opacity:.85">
                  <span>${rp.direction === "sent" ? "🟢 Enviado" : "💬 Respuesta"} · ${esc(rp.sender || "Contacto")} ${rp.channel ? `(${esc(rp.channel.toUpperCase())})` : ""}</span>
                  <span>${esc(rp.time_str || "")}</span>
                </div>
                <div>${esc(rp.message)}</div>
              </div>`).join("")}
          </div>` : "";
        const eaPanelHtml = isOpenEa ? `
          <div class="lj-yn-ea-panel" data-ea-panel="${esc(it.item_id)}">
            <div style="font-size:11px;font-weight:900;color:#78350f">⚡ Asignar &amp; Ejecutar esta Tarea (EA Accionable)</div>
            <div style="display:flex;gap:5px;flex-wrap:wrap">
              <select class="lj-yn-select" data-ea-staff="${esc(it.item_id)}" style="flex:1;min-width:135px;padding:4px 6px;font-size:11px">
                ${EA_STAFF.map((s) => `<option value="${esc(s.name)}" data-contact="${esc(s.contact)}" ${(it.assigned_to && it.assigned_to === s.name) ? "selected" : ""}>${esc(s.name)}</option>`).join("")}
              </select>
              <input class="lj-yn-in" data-ea-contact="${esc(it.item_id)}" style="flex:1;min-width:140px;padding:4px 7px;font-size:11px" value="${esc(it.contact || EA_STAFF[0].contact)}" placeholder="Teléfono (+1/+57) o Correo (@)…">
            </div>
            <input class="lj-yn-in" data-ea-msg="${esc(it.item_id)}" style="padding:5px 7px;font-size:11.5px" value="${esc(it.text)}" placeholder="Instrucción o tarea a enviar…">
            <div style="display:flex;gap:5px;flex-wrap:wrap">
              <button type="button" class="lj-yn-ibtn" data-ea-send="text" data-ea-id="${esc(it.item_id)}" style="background:#dcfce7;color:#14532d;border-color:#16a34a;font-size:11px">💬 Enviar Texto</button>
              <button type="button" class="lj-yn-ibtn" data-ea-send="email" data-ea-id="${esc(it.item_id)}" style="background:#e0f2fe;color:#0c4a6e;border-color:#0284c7;font-size:11px">✉️ Enviar Correo</button>
              <button type="button" class="lj-yn-ibtn" data-ea-send="call" data-ea-id="${esc(it.item_id)}" style="background:#422006;color:#fef08a;border-color:#422006;font-size:11px">📞 Llamar IA</button>
            </div>
            <div data-ea-status="${esc(it.item_id)}" style="display:none;font-size:11px;font-weight:800;color:#14532d;padding:4px 7px;border-radius:6px;background:#dcfce7"></div>
            <div style="border-top:1px dashed rgba(161,98,7,0.35);padding-top:6px;display:flex;flex-direction:column;gap:5px">
              <div style="font-size:10.5px;font-weight:900;color:#14532d">✅ Actualizar Resolución / Respuesta de esta Tarea:</div>
              <div style="display:flex;gap:4px;flex-wrap:wrap">
                <select class="lj-yn-select" data-ea-res-st="${esc(it.item_id)}" style="width:118px;padding:4px 6px;font-size:11px">
                  <option value="resolved" ${it.resolution_status === "resolved" ? "selected" : ""}>✅ Resuelto</option>
                  <option value="in_progress" ${it.resolution_status === "in_progress" ? "selected" : ""}>🔄 En Proceso</option>
                  <option value="pending" ${it.resolution_status === "pending" ? "selected" : ""}>⏳ Pendiente</option>
                </select>
                <input class="lj-yn-in" data-ea-res-txt="${esc(it.item_id)}" style="flex:1;min-width:140px;padding:4px 7px;font-size:11px" value="${esc(it.resolution_text || "")}" placeholder="Escribe la resolución o respuesta recibida…">
                <button type="button" class="lj-yn-ibtn" data-ea-save-res="${esc(it.item_id)}" style="background:#15803d;color:#fff;border-color:#15803d;font-size:11px">💾 Guardar</button>
              </div>
            </div>
          </div>` : "";
        return `
        <div class="lj-yn-item ${it.checked ? "done" : ""}" style="${isUrg ? "border-left:4px solid #dc2626;" : ""}">
          <div class="lj-yn-item-top">
            <input type="checkbox" class="lj-yn-chk" data-chk-id="${esc(it.item_id)}" ${it.checked ? "checked" : ""}>
            <div class="lj-yn-item-txt clickable" data-toggle-ea="${esc(it.item_id)}" title="Clic para asignar por Texto, Correo o Llamada y actualizar resolución">${esc(it.text)}${it.assigned_to ? ` <span style="font-size:10.5px;font-weight:700;color:#78350f">→ ${esc(it.assigned_to)}</span>` : ""}</div>
            <button type="button" class="lj-yn-ibtn" data-urg-id="${esc(it.item_id)}" title="Marcar / Quitar Urgente" style="padding:1px 6px;${isUrg ? "background:#fee2e2;color:#b91c1c;border-color:#dc2626;" : "opacity:.55;"}">🚨</button>
            <span class="lj-yn-ch-badge">${esc(it.tag_label_es || it.channel_tag)}</span>
            <button type="button" class="lj-yn-ibtn" data-del-chk="${esc(it.item_id)}" title="Quitar punto" style="padding:1px 6px">✕</button>
          </div>
          <div class="lj-yn-item-actions">
            <button type="button" class="lj-yn-light-btn ${esc(ds)}" data-light-id="${esc(it.item_id)}" data-light-cur="${esc(ds)}" title="Clic para cambiar luz: Enviado / No enviado">
              <span class="lj-yn-led ${esc(ds)}"></span>
              <span>${lightLbl}${it.sent_at_human && ds !== "not_sent" ? " · " + esc(it.sent_at_human.slice(-5)) : ""}</span>
            </button>
            <button type="button" class="lj-yn-ibtn" data-toggle-ea="${esc(it.item_id)}" style="font-size:10.5px;padding:2px 7px;background:${isOpenEa ? "#422006" : "#fef08a"};color:${isOpenEa ? "#fef08a" : "#422006"}">⚡ ${isOpenEa ? "Cerrar" : "Asignar / Resolver"}</button>
            <button type="button" class="lj-yn-ibtn" data-open-ireply="${esc(it.item_id)}" style="font-size:10.5px;padding:2px 7px">💬 +Respuesta${itemReplies.length ? ` (${itemReplies.length})` : ""}</button>
            <button type="button" class="lj-yn-ibtn" data-approve-close-item="${esc(it.item_id)}" style="font-size:10.5px;padding:2px 7px;background:#dcfce7;color:#14532d;border-color:#16a34a" title="Aprobar y cerrar (se quita de la lista y se registra en Auditoría Total)">✅ Aprobar / Cerrar</button>
          </div>
          ${eaPanelHtml}
          <div class="lj-yn-ireply-form" id="ljYnIReply_${esc(it.item_id)}" style="display:none;padding-left:26px;gap:4px;flex-wrap:wrap">
            <input class="lj-yn-in" data-ireply-sender="${esc(it.item_id)}" style="width:110px;padding:4px 7px;font-size:11px" placeholder="Quién…">
            <input class="lj-yn-in" data-ireply-msg="${esc(it.item_id)}" style="flex:1;min-width:130px;padding:4px 7px;font-size:11px" placeholder="Escribe la respuesta recibida…">
            <button type="button" class="lj-yn-ibtn" data-save-ireply="${esc(it.item_id)}" style="background:#0369a1;color:#fff;border-color:#0369a1;font-size:11px">Guardar</button>
          </div>
          ${resBoxHtml}
          ${repliesHtml}
        </div>`;
      }).join("");

      box.querySelectorAll("[data-toggle-ea]").forEach((el) => {
        el.onclick = () => {
          const iid = el.dataset.toggleEa;
          STATE.expandedItemId = (STATE.expandedItemId === iid) ? "" : iid;
          renderYellowPad();
        };
      });

      box.querySelectorAll("[data-approve-close-item]").forEach((btn) => {
        btn.onclick = () => {
          const iid = btn.dataset.approveCloseItem;
          btn.disabled = true;
          setSaveStatus("Cerrando y auditando…");
          fetch("/api/tasks/checklist/approve_close", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ item_id: iid, actor: "CEO" }),
          })
            .then((r) => r.json())
            .then((b) => {
              if (b && b.ok) {
                STATE.activeBundle = b;
                if (STATE.expandedItemId === iid) STATE.expandedItemId = "";
                setSaveStatus("✅ Aprobado y guardado en Auditoría");
                refreshAllNotes(false);
                if (window.LJWorkspace && typeof window.LJWorkspace.refreshBadges === "function") {
                  window.LJWorkspace.refreshBadges();
                }
              }
            })
            .catch(() => { btn.disabled = false; });
        };
      });

      box.querySelectorAll("[data-urg-id]").forEach((btn) => {
        btn.onclick = () => {
          setSaveStatus("Actualizando prioridad…");
          fetch("/api/tasks/checklist/urgent", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ item_id: btn.dataset.urgId }),
          })
            .then((r) => r.json())
            .then((b) => {
              if (b && b.ok) {
                STATE.activeBundle = b;
                setSaveStatus(b.is_urgent ? "🚨 Marcado Urgente" : "✓ Prioridad normal");
                refreshAllNotes(false);
              }
            });
        };
      });

      box.querySelectorAll("[data-ea-staff]").forEach((selEl) => {
        selEl.onchange = () => {
          const iid = selEl.dataset.eaStaff;
          const opt = selEl.options[selEl.selectedIndex];
          const cIn = box.querySelector(`[data-ea-contact="${iid}"]`);
          if (cIn && opt && opt.dataset.contact !== undefined) {
            cIn.value = opt.dataset.contact;
          }
        };
      });

      box.querySelectorAll("[data-ea-send]").forEach((btn) => {
        btn.onclick = () => {
          const iid = btn.dataset.eaId;
          const ch = btn.dataset.eaSend;
          const staffSel = box.querySelector(`[data-ea-staff="${iid}"]`);
          const cIn = box.querySelector(`[data-ea-contact="${iid}"]`);
          const mIn = box.querySelector(`[data-ea-msg="${iid}"]`);
          const stEl = box.querySelector(`[data-ea-status="${iid}"]`);
          const to_name = (staffSel && staffSel.value) || "Equipo";
          const to_contact = (cIn && cIn.value || "").trim();
          const message = (mIn && mIn.value || "").trim();
          if (!message) return;
          btn.disabled = true;
          setSaveStatus(`Enviando por ${ch.toUpperCase()}…`);
          fetch("/api/tasks/checklist/assign_dispatch", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ item_id: iid, channel: ch, to_name, to_contact, message }),
          })
            .then((r) => r.json())
            .then((b) => {
              if (b && b.ok) {
                STATE.activeBundle = b;
                setSaveStatus(b.dispatched ? "🟢 Enviado y registrado" : "🔴 No enviado (revisar contacto)");
                refreshAllNotes(false).then(() => {
                  const st2 = document.querySelector(`[data-ea-status="${iid}"]`);
                  if (st2) {
                    st2.style.display = "block";
                    st2.style.background = b.dispatched ? "#dcfce7" : "#fee2e2";
                    st2.style.color = b.dispatched ? "#14532d" : "#7f1d1d";
                    st2.textContent = b.dispatch_detail || (b.dispatched ? "🟢 Enviado" : "🔴 No enviado");
                  }
                });
              }
            })
            .finally(() => { btn.disabled = false; });
        };
      });

      box.querySelectorAll("[data-ea-save-res]").forEach((btn) => {
        btn.onclick = () => {
          const iid = btn.dataset.eaSaveRes;
          const stSel = box.querySelector(`[data-ea-res-st="${iid}"]`);
          const txtIn = box.querySelector(`[data-ea-res-txt="${iid}"]`);
          const resolution_text = (txtIn && txtIn.value || "").trim();
          if (!resolution_text) return;
          const resolution_status = (stSel && stSel.value) || "resolved";
          setSaveStatus("Guardando resolución…");
          fetch("/api/tasks/checklist/resolution", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ item_id: iid, resolution_text, resolution_status }),
          })
            .then((r) => r.json())
            .then((b) => {
              if (b && b.ok) {
                STATE.activeBundle = b;
                setSaveStatus("✅ Resolución actualizada");
                refreshAllNotes(false);
              }
            });
        };
      });

      box.querySelectorAll("[data-light-id]").forEach((btn) => {
        btn.onclick = () => {
          const cur = btn.dataset.lightCur || "not_sent";
          const next = (cur === "sent" || cur === "replied") ? "not_sent" : "sent";
          setSaveStatus("Guardando luz…");
          fetch("/api/tasks/checklist/dispatch_status", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ item_id: btn.dataset.lightId, status: next }),
          })
            .then((r) => r.json())
            .then((b) => {
              if (b && b.ok) {
                STATE.activeBundle = b;
                setSaveStatus(next === "sent" ? "🟢 Marcado Enviado" : "🔴 Marcado No enviado");
                refreshAllNotes(false);
              }
            });
        };
      });

      box.querySelectorAll("[data-open-ireply]").forEach((btn) => {
        btn.onclick = () => {
          const f = document.getElementById("ljYnIReply_" + btn.dataset.openIreply);
          if (f) {
            f.style.display = f.style.display === "none" ? "flex" : "none";
            if (f.style.display === "flex") {
              const inp = f.querySelector("[data-ireply-msg]");
              if (inp) inp.focus();
            }
          }
        };
      });

      box.querySelectorAll("[data-save-ireply]").forEach((btn) => {
        btn.onclick = () => {
          const iid = btn.dataset.saveIreply;
          const msgIn = box.querySelector(`[data-ireply-msg="${iid}"]`);
          const sndIn = box.querySelector(`[data-ireply-sender="${iid}"]`);
          const msg = (msgIn && msgIn.value || "").trim();
          if (!msg) return;
          setSaveStatus("Guardando respuesta…");
          fetch("/api/tasks/checklist/reply", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
              task_id: STATE.activeTaskId || "PINNED-MASTER",
              item_id: iid,
              sender: (sndIn && sndIn.value || "").trim() || "Contacto",
              message: msg,
              direction: "reply",
            }),
          })
            .then((r) => r.json())
            .then((b) => {
              if (b && b.ok) {
                STATE.activeBundle = b;
                setSaveStatus("💬 Respuesta guardada");
                refreshAllNotes(false);
              }
            });
        };
      });

      box.querySelectorAll("[data-chk-id]").forEach((chk) => {
        chk.onchange = () => {
          setSaveStatus("Guardando…");
          fetch("/api/tasks/checklist/toggle", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ item_id: chk.dataset.chkId, checked: chk.checked }),
          })
            .then((r) => r.json())
            .then((b) => {
              if (b && b.ok) {
                STATE.activeBundle = b;
                setSaveStatus("✓ Guardado");
                refreshAllNotes(false);
              }
            });
        };
      });

      box.querySelectorAll("[data-del-chk]").forEach((btn) => {
        btn.onclick = () => {
          setSaveStatus("Guardando…");
          fetch("/api/tasks/checklist/delete_item", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ item_id: btn.dataset.delChk }),
          })
            .then((r) => r.json())
            .then((b) => {
              if (b && b.ok) {
                STATE.activeBundle = b;
                setSaveStatus("✓ Guardado");
                refreshAllNotes(false);
              }
            });
        };
      });
    }

    if (notesArea && document.activeElement !== notesArea) {
      notesArea.value = (bundle && bundle.sticky && bundle.sticky.paper_note_text) || "";
    }
    if (bundle && bundle.sticky) {
      pad.classList.toggle("compact", !bundle.sticky.expanded_big);
      const szBtn = document.getElementById("ljYnSizeBtn");
      if (szBtn) szBtn.textContent = bundle.sticky.expanded_big ? "🔍 Compacta" : "🔍 Grande";
      if (bundle.sticky.pos_x >= 0 && bundle.sticky.pos_y >= 0) {
        pad.style.left = Math.min(window.innerWidth - 120, Math.max(8, bundle.sticky.pos_x)) + "px";
        pad.style.top = Math.min(window.innerHeight - 80, Math.max(8, bundle.sticky.pos_y)) + "px";
      }
    }
  }

  function openForTask(taskId) {
    const tid = taskId || STATE.activeTaskId || "PINNED-MASTER";
    STATE.activeTaskId = tid;
    const pad = document.getElementById("ljYellowPaperNote");
    if (pad) pad.classList.add("open");
    setSaveStatus("Fijando…");
    fetch("/api/tasks/checklist/pin", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ task_id: tid, pinned_on_screen: true, minimized: false }),
    })
      .then((r) => r.json())
      .then((b) => {
        if (b && b.ok) STATE.activeBundle = b;
        setSaveStatus("✓ Fijada y guardada");
        refreshAllNotes(false);
      });
  }

  function runLiveWebResearch(queryText) {
    const qIn = document.getElementById("ljWsQueryIn");
    const box = document.getElementById("ljWsResultBox");
    const q = (queryText != null ? queryText : (qIn && qIn.value) || "").trim();
    if (!q || !box || STATE.webBusy) return;
    if (qIn) qIn.value = q;
    STATE.webBusy = true;
    box.innerHTML = `<div style="padding:12px;border-radius:10px;background:var(--inset,#f5f2eb);font-weight:700">⏳ Consultando Google, buscadores open-source y documentación web en vivo…</div>`;

    fetch("/api/web_skill/research", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ query: q, lang: "es" }),
    })
      .then((r) => r.json())
      .then((res) => {
        STATE.webBusy = false;
        STATE.lastWebResult = res;
        if (!res || !res.ok) {
          box.innerHTML = `<div style="color:#b91c1c;font-weight:700">⚠️ ${esc((res && res.error) || "No se pudo completar la investigación.")}</div>`;
          return;
        }
        const sourcesHtml = (res.sources || []).map((s) => `
          <a href="${esc(s.url)}" target="_blank" rel="noopener" style="display:block;padding:8px 10px;border-radius:10px;border:1px solid var(--hair,rgba(0,0,0,.14));background:var(--inset,#faf7f0);text-decoration:none;color:inherit">
            <div style="font-weight:800;font-size:12.5px;color:var(--acc,#b45309)">🔗 ${esc(s.title || s.url)}</div>
            <div style="font-size:11.5px;opacity:.82;margin-top:2px">${esc(s.snippet || s.url)}</div>
          </a>
        `).join("");

        box.innerHTML = `
          <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap">
            <span style="font-size:11px;font-weight:800;padding:3px 9px;border-radius:999px;background:#dcfce7;color:#14532d">
              ✓ Motores usados: ${esc((res.engines_used || ["cloud_web"]).join(" + "))}
            </span>
            <button type="button" class="lj-ydock-btn" id="ljWsSaveToYellowBtn" style="padding:5px 12px;font-size:11.5px">
              📒 Guardar como Checklist en Nota Amarilla
            </button>
          </div>
          <div style="white-space:pre-wrap;padding:12px 14px;border-radius:12px;background:var(--panel2,#faf7f0);border:1px solid var(--hair,rgba(0,0,0,.12));font-size:13px;line-height:1.58">${esc(res.answer || "")}</div>
          ${sourcesHtml ? `<div style="font-size:12px;font-weight:800;margin-top:4px">Fuentes verificadas (${res.sources.length}):</div><div style="display:flex;flex-direction:column;gap:6px">${sourcesHtml}</div>` : ""}
        `;

        const saveBtn = document.getElementById("ljWsSaveToYellowBtn");
        if (saveBtn) {
          saveBtn.onclick = () => {
            const steps = (res.actionable_steps && res.actionable_steps.length)
              ? res.actionable_steps
              : (res.sources || []).slice(0, 4).map((s) => `${s.title} (${s.url})`);
            fetch("/api/tasks/create_with_checklist", {
              method: "POST",
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify({
                title: `🌐 ${q.slice(0, 80)}`,
                items: steps.map((st) => ({ text: st, channel_tag: "web" })),
                paper_note_text: (res.answer || "").slice(0, 2500),
                pin_on_screen: true,
              }),
            })
              .then((r) => r.json())
              .then((yn) => {
                document.getElementById("ljWebSkillModal").classList.remove("open");
                if (yn && yn.task_id) openForTask(yn.task_id);
              });
          };
        }
      })
      .catch(() => {
        STATE.webBusy = false;
        box.innerHTML = `<div style="color:#b91c1c;font-weight:700">⚠️ Error de red consultando el motor web en la nube.</div>`;
      });
  }

  function bindEvents() {
    const pad = document.getElementById("ljYellowPaperNote");
    document.getElementById("ljDockYellowBtn").onclick = () => {
      if (pad.classList.contains("open")) {
        pad.classList.remove("open");
      } else {
        openForTask(STATE.activeTaskId || "PINNED-MASTER");
      }
    };

    document.getElementById("ljDockWebSkillBtn").onclick = () => {
      document.getElementById("ljWebSkillModal").classList.add("open");
      setTimeout(() => {
        const inp = document.getElementById("ljWsQueryIn");
        if (inp) inp.focus();
      }, 60);
    };

    document.getElementById("ljWsCloseBtn").onclick = () => {
      document.getElementById("ljWebSkillModal").classList.remove("open");
    };
    document.getElementById("ljWebSkillModal").onclick = (ev) => {
      if (ev.target.id === "ljWebSkillModal") ev.currentTarget.classList.remove("open");
    };
    document.getElementById("ljWsRunBtn").onclick = () => runLiveWebResearch();
    document.getElementById("ljWsQueryIn").onkeydown = (ev) => {
      if (ev.key === "Enter") {
        ev.preventDefault();
        runLiveWebResearch();
      }
    };

    document.getElementById("ljYnMinBtn").onclick = () => {
      pad.classList.remove("open");
      if (STATE.activeTaskId) {
        fetch("/api/tasks/checklist/pin", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ task_id: STATE.activeTaskId, minimized: true }),
        }).then(() => refreshAllNotes(false));
      }
    };

    document.getElementById("ljYnUnpinBtn").onclick = () => {
      pad.classList.remove("open");
      if (STATE.activeTaskId) {
        fetch("/api/tasks/checklist/pin", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ task_id: STATE.activeTaskId, pinned_on_screen: false }),
        }).then(() => refreshAllNotes(false));
      }
    };

    document.getElementById("ljYnSizeBtn").onclick = () => {
      const nextBig = pad.classList.contains("compact");
      pad.classList.toggle("compact", !nextBig);
      fetch("/api/tasks/checklist/pin", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ task_id: STATE.activeTaskId || "PINNED-MASTER", expanded_big: nextBig }),
      }).then((r) => r.json()).then((b) => {
        if (b && b.ok) STATE.activeBundle = b;
        renderYellowPad();
      });
    };

    document.getElementById("ljYnTaskSelect").onchange = (ev) => {
      STATE.expandedItemId = "";
      openForTask(ev.target.value);
    };

    const wrBtn = document.getElementById("ljYnOpenWarRoomBtn");
    if (wrBtn) {
      wrBtn.onclick = () => {
        const tid = STATE.activeTaskId ? `?task_id=${encodeURIComponent(STATE.activeTaskId)}` : "";
        window.open(`/room${tid}`, "_blank", "noopener");
      };
    }

    const auditBtn = document.getElementById("ljYnOpenAuditBtn");
    if (auditBtn) {
      auditBtn.onclick = () => {
        if (typeof window.ljSetWorkspaceView === "function") window.ljSetWorkspaceView("co:audit");
      };
    }

    const appTaskBtn = document.getElementById("ljYnApproveTaskBtn");
    if (appTaskBtn) {
      appTaskBtn.onclick = () => {
        const tid = STATE.activeTaskId || "PINNED-MASTER";
        appTaskBtn.disabled = true;
        setSaveStatus("Cerrando tarea y auditando…");
        fetch("/api/tasks/checklist/approve_close", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ task_id: tid, actor: "CEO" }),
        })
          .then((r) => r.json())
          .then((res) => {
            if (res && res.ok) {
              STATE.activeTaskId = "";
              STATE.activeBundle = null;
              STATE.expandedItemId = "";
              setSaveStatus("✅ Tarea cerrada y registrada en Auditoría");
              refreshAllNotes(false);
              if (window.LJWorkspace && typeof window.LJWorkspace.refreshBadges === "function") {
                window.LJWorkspace.refreshBadges();
              }
              if (typeof window.ljRefreshCleanPlanner === "function") window.ljRefreshCleanPlanner();
            }
          })
          .finally(() => { appTaskBtn.disabled = false; });
      };
    }

    const chkUrgEl = document.getElementById("ljYnChkUrgent");
    if (chkUrgEl) chkUrgEl.onchange = (ev) => { STATE.onlyUrgent = Boolean(ev.target.checked); renderYellowPad(); };
    const chkPendEl = document.getElementById("ljYnChkPending");
    if (chkPendEl) chkPendEl.onchange = (ev) => { STATE.onlyPending = Boolean(ev.target.checked); renderYellowPad(); };

    document.getElementById("ljYnNewTaskBtn").onclick = () => {
      const bx = document.getElementById("ljYnNewTaskBox");
      bx.style.display = bx.style.display === "none" ? "flex" : "none";
    };
    document.getElementById("ljYnCancelNewBtn").onclick = () => {
      document.getElementById("ljYnNewTaskBox").style.display = "none";
    };
    document.getElementById("ljYnCreateNewBtn").onclick = () => {
      const inp = document.getElementById("ljYnNewTaskInput");
      const title = (inp && inp.value || "").trim();
      if (!title) return;
      setSaveStatus("Creando…");
      fetch("/api/tasks/create_with_checklist", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ title, items: [], pin_on_screen: true }),
      })
        .then((r) => r.json())
        .then((b) => {
          if (inp) inp.value = "";
          document.getElementById("ljYnNewTaskBox").style.display = "none";
          if (b && b.task_id) {
            STATE.activeTaskId = b.task_id;
            STATE.activeBundle = b;
            setSaveStatus("✓ Guardado");
            refreshAllNotes(false);
            if (typeof window.ljRefreshCleanPlanner === "function") window.ljRefreshCleanPlanner();
          }
        });
    };

    const doAddItem = () => {
      const inp = document.getElementById("ljYnAddInput");
      const tagSel = document.getElementById("ljYnAddTag");
      const txt = (inp && inp.value || "").trim();
      if (!txt) return;
      setSaveStatus("Guardando…");
      fetch("/api/tasks/checklist/item", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          task_id: STATE.activeTaskId || "PINNED-MASTER",
          text: txt,
          channel_tag: (tagSel && tagSel.value) || "",
          pin_on_screen: true,
        }),
      })
        .then((r) => r.json())
        .then((b) => {
          if (inp) inp.value = "";
          if (b && b.ok) {
            STATE.activeTaskId = b.task_id;
            STATE.activeBundle = b;
            setSaveStatus("✓ Guardado");
            refreshAllNotes(false);
            if (typeof window.ljRefreshCleanPlanner === "function") window.ljRefreshCleanPlanner();
          }
        });
    };
    document.getElementById("ljYnAddBtn").onclick = doAddItem;
    document.getElementById("ljYnAddInput").onkeydown = (ev) => {
      if (ev.key === "Enter") {
        ev.preventDefault();
        doAddItem();
      }
    };

    const doAddTaskReply = () => {
      const inp = document.getElementById("ljYnReplyInput");
      const snd = document.getElementById("ljYnReplySender");
      const ch = document.getElementById("ljYnReplyCh");
      const msg = (inp && inp.value || "").trim();
      if (!msg) return;
      setSaveStatus("Guardando respuesta…");
      fetch("/api/tasks/checklist/reply", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          task_id: STATE.activeTaskId || "PINNED-MASTER",
          message: msg,
          sender: (snd && snd.value || "").trim() || "Contacto / Equipo",
          channel: (ch && ch.value) || "whatsapp",
          direction: "reply",
        }),
      })
        .then((r) => r.json())
        .then((b) => {
          if (inp) inp.value = "";
          if (b && b.ok) {
            STATE.activeTaskId = b.task_id;
            STATE.activeBundle = b;
            setSaveStatus("💬 Respuesta guardada");
            refreshAllNotes(false);
          }
        });
    };
    const replyAddBtn = document.getElementById("ljYnReplyAddBtn");
    if (replyAddBtn) replyAddBtn.onclick = doAddTaskReply;
    const replyIn = document.getElementById("ljYnReplyInput");
    if (replyIn) replyIn.onkeydown = (ev) => {
      if (ev.key === "Enter") {
        ev.preventDefault();
        doAddTaskReply();
      }
    };

    document.getElementById("ljYnPaperText").oninput = (ev) => {
      setSaveStatus("Escribiendo…");
      clearTimeout(STATE.noteDebounce);
      const val = ev.target.value;
      STATE.noteDebounce = setTimeout(() => {
        fetch("/api/tasks/checklist/pin", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ task_id: STATE.activeTaskId || "PINNED-MASTER", paper_note_text: val }),
        }).then(() => setSaveStatus("✓ Guardado"));
      }, 600);
    };

    // Drag support for keeping the Yellow Paper Note positioned wherever the CEO wants
    const handle = document.getElementById("ljYnDragHandle");
    handle.addEventListener("mousedown", (ev) => {
      if (ev.target.closest("button")) return;
      STATE.dragging = true;
      const rect = pad.getBoundingClientRect();
      STATE.dragOffsetX = ev.clientX - rect.left;
      STATE.dragOffsetY = ev.clientY - rect.top;
    });
    window.addEventListener("mousemove", (ev) => {
      if (!STATE.dragging) return;
      const nx = Math.max(6, Math.min(window.innerWidth - 120, ev.clientX - STATE.dragOffsetX));
      const ny = Math.max(6, Math.min(window.innerHeight - 70, ev.clientY - STATE.dragOffsetY));
      pad.style.left = nx + "px";
      pad.style.top = ny + "px";
    });
    window.addEventListener("mouseup", () => {
      if (!STATE.dragging) return;
      STATE.dragging = false;
      const rect = pad.getBoundingClientRect();
      fetch("/api/tasks/checklist/pin", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          task_id: STATE.activeTaskId || "PINNED-MASTER",
          pos_x: Math.round(rect.left),
          pos_y: Math.round(rect.top),
        }),
      }).catch(() => {});
    });
  }

  window.LJYellowNote = {
    openForTask,
    refresh: refreshAllNotes,
    openWebResearch: (q) => {
      document.getElementById("ljWebSkillModal").classList.add("open");
      if (q) runLiveWebResearch(q);
    },
    applyUiHints: (ui) => {
      if (!ui) return;
      if (ui.open_yellow_note_task_id) openForTask(ui.open_yellow_note_task_id);
      else if (ui.refresh_yellow_notes) refreshAllNotes(true);
    },
  };

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", mountDom);
  } else {
    mountDom();
  }
})();
