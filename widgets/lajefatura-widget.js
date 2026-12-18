/*
 * La Jefatura — Grok 3.0 Voice, Chat & Close-Word Function Router Widget
 * Made & Powered by Building Innovation
 *
 * CAPABILITIES:
 *   1. Direct Voice & Chat Control over Master Control (menus, projects, links, PDFs, notes,
 *      Google Calendar real-time appointments, and email reminders).
 *   2. Close-Word & Partial-Word Recognition via /api/voice/command + DOM fallback.
 *   3. Live Speech-to-Text (interim + final transcript preview) & Colombian Neural TTS (es-CO-SalomeNeural).
 *   4. Instant Click-to-Stop or Click-Mic-to-Interrupt while speaking.
 */
(function () {
  function boot() {
    const CFG = Object.assign({
      api: "",
      lang: (document.documentElement.lang || "es").toLowerCase().startsWith("en") ? "en" : "es",
      tenant: "default",
      accent: "#cdb68c",
      position: "bottom-right",
    }, window.LJ_WIDGET || {});

    const COPY = {
      es: {
        title: "LA JEFATURA · CHATBOT Y VOZ MAESTRA",
        sub: "Voz Colombiana (es-CO) · Control Total de Menús, Notas, Google Calendar y Email",
        placeholder: "Habla o escribe (ej: «cam», «uni», «nota:...», «cita mañana 3pm», «recordatorio por correo...»)…",
        listening: "🎙️ Escuchando tu voz en vivo… habla ahora",
        help: "Puedes pedir con palabras completas o cercanas: «cámaras / cam», «unitec / uni», «building / renders», «espacios / contenedores», «nexus / crm», «bandeja / correos», «resultados / gráficas», «periódico pdf», «anota...», «agenda cita mañana a las 3pm» o «recordatorio por correo...».",
        unknown: "No encontré ese dato exacto y jamás adivino. Prueba decir una palabra cercana como «cam», «uni», «building», «agenda cita...», «nota:...» o «catálogo de funciones».",
        offline: "Modo local activo.",
        open: "Listo, Jefe. Habla con el botón de micrófono o escribe aquí abajo. Reconozco palabras cortas o cercanas para abrir cualquier menú, empresa o enlace, guardar notas, agendar en Google Calendar en tiempo real y enviar recordatorios por correo.",
        sendBtn: "ENVIAR",
        micBtn: "🎙️ VOZ",
        stopBtn: "⏹️ LISTO",
        fabBtn: "💬 CHATBOT · CONTROL",
        micFabBtn: "🎙️ HABLAR",
        chips: [
          ["☀️ Resumen del Día", "resumen del día"],
          ["🌆 Resumen 2da Parte (Al Minuto)", "resumen del día segunda parte"],
          ["📖 Todas las Funciones", "catálogo de funciones"],
          ["📹 55 Cámaras", "abrir cámaras"],
          ["🏢 UNITEC USA", "cambiar a unitec"],
          ["🏗️ BuildingApp", "cambiar a building"],
          ["📅 + Cita Google Cal", "agendar cita Revisión ejecutiva UNITEC y Building mañana a las 10:00"],
          ["📰 Periódico PDF", "abrir periódico pdf"]
        ]
      },
      en: {
        title: "LA JEFATURA · MASTER VOICE & CHATBOT",
        sub: "Neural Voice · Full Menu, Link, Notes, Google Calendar & Email Control",
        placeholder: "Speak or type (e.g. 'summary of the day', 'summary second part', 'cam', 'uni', 'note:...')…",
        listening: "🎙️ Listening live… speak now",
        help: "Use full or close words: 'summary of the day', 'summary of the day second part', 'cameras / cam', 'unitec / uni', 'building / renders', 'espacios', 'nexus / crm', 'inbox', 'outcomes', 'newspaper pdf', 'note:...', 'schedule appointment tomorrow 3pm', or 'email reminder...'.",
        unknown: "I couldn't match that exact item and I never guess. Try a close word like 'summary of the day', 'second part of the day', 'cam', 'uni', 'building', or 'functions catalog'.",
        offline: "Local brain mode active.",
        open: "Ready, CEO. Click the microphone to talk or type below. Ask for 'Summary of the day' or 'Summary of the day second part' (live up-to-the-minute data), or control any menu, company, note, or calendar appointment.",
        sendBtn: "SEND",
        micBtn: "🎙️ VOICE",
        stopBtn: "⏹️ DONE",
        fabBtn: "💬 CHATBOT · CONTROL",
        micFabBtn: "🎙️ SPEAK",
        chips: [
          ["☀️ Summary of the Day", "summary of the day"],
          ["🌆 Summary 2nd Part (Live Now)", "summary of the day second part"],
          ["📖 All Functions", "functions catalog"],
          ["📹 55 Cameras", "open cameras"],
          ["🏢 UNITEC USA", "switch to unitec"],
          ["🏗️ BuildingApp", "switch to building"],
          ["📅 + Google Cal Event", "schedule appointment Executive review tomorrow at 10:00"],
          ["📰 Newspaper PDF", "open newspaper pdf"]
        ]
      }
    };

    const state = { open: false, listening: false, speaking: false, log: [], channel: "text" };
    const actions = {};
    window.LJ = window.LJ || {};
    window.LJ.register = (name, fn) => { actions[name] = fn; };
    window.LJ.execute = execute;
    window.LJ.inspectDOM = inspectDOM;

    function getLang() {
      const dLang = (document.documentElement.lang || "").toLowerCase();
      if (dLang.startsWith("en")) { CFG.lang = "en"; return "en"; }
      if (dLang.startsWith("es")) { CFG.lang = "es"; return "es"; }
      return CFG.lang === "en" ? "en" : "es";
    }

    function getT() {
      return COPY[getLang()] || COPY.es;
    }

    window.LJ.setLang = (l) => {
      const nextLang = (l && String(l).toLowerCase().startsWith("en")) ? "en" : "es";
      CFG.lang = nextLang;
      if (window.LJ_WIDGET) window.LJ_WIDGET.lang = nextLang;
      document.documentElement.lang = nextLang;
      stopAudio();
      renderPanelLocale();
      renderLog();
    };
    window.LJ.speak = (t, logIt = false, langOverride = null) => speak(t, logIt, langOverride);

    function highlightElement(el) {
      if (!el) return;
      el.classList.remove("lj-voice-touch");
      void el.offsetWidth;
      el.classList.add("lj-voice-touch");
      try { el.scrollIntoView({ behavior: "smooth", block: "center" }); } catch (_) {}
      setTimeout(() => el.classList.remove("lj-voice-touch"), 2200);
    }

    function inspectDOM() {
      const activeTabEl = document.querySelector(".nav-tab.active");
      const activeCompanyEl = document.querySelector("#companySeg button.on");
      const kpiCards = Array.from(document.querySelectorAll(".kpi-card")).map(c => c.innerText.replace(/\s+/g, " ").trim());
      const buttons = Array.from(document.querySelectorAll("button, a, [data-voice-target]")).map(b => ({
        text: (b.innerText || b.getAttribute("aria-label") || b.id || "").trim(),
        id: b.id,
        el: b
      })).filter(b => b.text.length > 0);
      return {
        activeTab: activeTabEl ? activeTabEl.innerText.trim() : "Overview",
        activeCompany: activeCompanyEl ? activeCompanyEl.innerText.trim() : "All",
        kpis: kpiCards.slice(0, 4),
        interactiveCount: buttons.length,
        buttons
      };
    }

    let currentAudio = null;
    let speakSeq = 0;
    let manuallyStopped = false;

    function _setSpeakingUI(isSpeaking) {
      state.speaking = isSpeaking;
      const curLang = getLang();
      if (root) root.classList.toggle("speaking", isSpeaking);
      const bar = document.getElementById("ljGlobalStopBar");
      if (bar) bar.style.display = isSpeaking ? "flex" : "none";
      const stopBtns = document.querySelectorAll(".lj-stop-voice-btn");
      stopBtns.forEach(b => {
        b.style.opacity = isSpeaking ? "1" : "0.9";
        b.classList.toggle("is-speaking", isSpeaking);
      });
      const stopFab = document.getElementById("ljw-stop-fab");
      if (stopFab) stopFab.style.display = isSpeaking ? "inline-flex" : "none";
      const playBriefBtn = document.getElementById("headerPlayBriefBtn");
      if (playBriefBtn) {
        if (isSpeaking) {
          playBriefBtn.textContent = curLang === "en" ? "🛑 SPEAKING · CLICK TO STOP" : "🛑 HABLANDO · CLIC PARA CALLAR";
          playBriefBtn.style.background = "#EB5757";
          playBriefBtn.style.color = "#FFFFFF";
          playBriefBtn.style.borderColor = "#EB5757";
        } else {
          playBriefBtn.textContent = curLang === "en" ? "🔊 Listen Summary" : "🔊 Escuchar Resumen";
          playBriefBtn.style.background = "rgba(16,185,129,.14)";
          playBriefBtn.style.color = "#10B981";
          playBriefBtn.style.borderColor = "rgba(16,185,129,.4)";
        }
      }
      if (typeof fab !== "undefined" && fab) {
        if (isSpeaking) {
          fab.textContent = curLang === "en" ? "🛑 STOP / OPEN CHAT" : "🛑 CALLAR / ABRIR CHAT";
          fab.style.background = "#EB5757";
          fab.style.color = "#FFFFFF";
          fab.style.borderColor = "#EB5757";
        } else {
          fab.textContent = getT().fabBtn;
          fab.style.background = "#ffffff";
          fab.style.color = "#12100d";
          fab.style.borderColor = "#cdb68c";
        }
      }
    }

    function stopAudio() {
      speakSeq++;
      manuallyStopped = true;
      window._ljUserStoppedSpeech = true;
      try { window.jfPendingSpeech = null; } catch (_) {}
      try {
        if (currentAudio) {
          currentAudio.onplay = null;
          currentAudio.onended = null;
          currentAudio.onerror = null;
          currentAudio.pause();
          currentAudio.currentTime = 0;
          currentAudio = null;
        }
      } catch (_) {}
      try {
        if (window._commsTtsAudio) {
          window._commsTtsAudio.pause();
          window._commsTtsAudio = null;
        }
      } catch (_) {}
      try {
        document.querySelectorAll("audio").forEach((el) => {
          try { el.pause(); } catch (_) {}
        });
      } catch (_) {}
      try {
        if ("speechSynthesis" in window) window.speechSynthesis.cancel();
      } catch (_) {}
      _setSpeakingUI(false);
      try { window.dispatchEvent(new CustomEvent("lj-tts-state", { detail: { speaking: false, manuallyStopped: true } })); } catch (_) {}
    }
    window.LJ.stopAudio = stopAudio;
    window.LJ.isSpeaking = () => Boolean(state.speaking);
    window.stopAllBotVoice = stopAudio;

    function _browserFallbackSpeak(text, langCode, mySeq, onDone) {
      if (manuallyStopped || mySeq !== speakSeq) return;
      if (!("speechSynthesis" in window)) { _setSpeakingUI(false); return; }
      try {
        const curLang = (langCode || getLang()) === "en" ? "en" : "es";
        const u = new SpeechSynthesisUtterance(text);
        u.lang = curLang === "en" ? "en-US" : "es-CO";
        u.rate = 1.24;
        const voices = window.speechSynthesis.getVoices() || [];
        if (curLang === "en") {
          const enVoice = voices.find(v => /^en[-_]US/i.test(v.lang)) || voices.find(v => /^en/i.test(v.lang));
          if (enVoice) u.voice = enVoice;
        } else {
          const coVoice = voices.find(v => /es[-_]CO/i.test(v.lang)) ||
                          voices.find(v => /Salome|Gonzalo|Colomb/i.test(v.name)) ||
                          voices.find(v => /^es/i.test(v.lang));
          if (coVoice) u.voice = coVoice;
        }
        u.onstart = () => {
          if (!manuallyStopped && mySeq === speakSeq) {
            _setSpeakingUI(true);
            try { window.dispatchEvent(new CustomEvent("lj-tts-state", { detail: { speaking: true, manuallyStopped: false } })); } catch (_) {}
          } else {
            window.speechSynthesis.cancel();
          }
        };
        u.onend = () => {
          if (mySeq === speakSeq) {
            _setSpeakingUI(false);
            try { window.dispatchEvent(new CustomEvent("lj-tts-state", { detail: { speaking: false, manuallyStopped } })); } catch (_) {}
            if (!manuallyStopped && typeof onDone === "function") { try { onDone(); } catch (_) {} }
          }
        };
        u.onerror = () => {
          if (mySeq === speakSeq) {
            _setSpeakingUI(false);
            try { window.dispatchEvent(new CustomEvent("lj-tts-state", { detail: { speaking: false, manuallyStopped } })); } catch (_) {}
          }
        };
        window.speechSynthesis.cancel();
        window.speechSynthesis.speak(u);
      } catch (_) {
        _setSpeakingUI(false);
      }
    }

    function speak(text, logIt = true, langOverride = null, extraMeta = null, onDone = null) {
      if (!text) return;
      const curLang = (langOverride || getLang()) === "en" ? "en" : "es";
      if (logIt) {
        state.log.push({ who: "lj", text, meta: extraMeta || null });
        renderLog();
      }
      // Single-Voice Rule: never auto-speak or collide while the 3D Splash is open
      if (window._ljSplashSuppressesBgGreet || (window.CEOSplash3D && typeof window.CEOSplash3D.isOpen === "function" && window.CEOSplash3D.isOpen())) {
        return;
      }
      if (window.CEOSplash3D && typeof window.CEOSplash3D.stopAll === "function") {
        try { window.CEOSplash3D.stopAll(); } catch (_) {}
      }
      try {
        if (currentAudio) {
          currentAudio.onplay = null;
          currentAudio.onended = null;
          currentAudio.onerror = null;
          currentAudio.pause();
          currentAudio = null;
        }
        if ("speechSynthesis" in window) window.speechSynthesis.cancel();
      } catch (_) {}

      const mySeq = ++speakSeq;
      manuallyStopped = false;
      _setSpeakingUI(true);

      const cleanSpeak = String(text || "")
        .split(/\n+/)
        .map((ln) => ln.replace(/^\s*[-•*✅📌📋📞📅⏰🌐💻🧠⚠️🔇🟢🔴🔵🤖📤]+\s*/, "").replace(/\*\*/g, "").trim())
        .filter(Boolean)
        .join(". ")
        .replace(/https?:\/\/\S+/g, "")
        .replace(/\s+/g, " ")
        .trim()
        .slice(0, 440);

      const url = (CFG.api || "") + "/api/tts?lang=" + encodeURIComponent(curLang) +
                  "&rate=" + encodeURIComponent("+30%") +
                  "&text=" + encodeURIComponent(cleanSpeak || (text || "").slice(0, 440));
      try {
        const a = new Audio(url);
        a.playbackRate = 1.05;
        currentAudio = a;
        a.onplay = () => {
          if (manuallyStopped || mySeq !== speakSeq) { a.pause(); return; }
          _setSpeakingUI(true);
          try { window.dispatchEvent(new CustomEvent("lj-tts-state", { detail: { speaking: true, manuallyStopped: false } })); } catch (_) {}
        };
        a.onended = () => {
          if (mySeq === speakSeq) {
            _setSpeakingUI(false);
            currentAudio = null;
            try { window.dispatchEvent(new CustomEvent("lj-tts-state", { detail: { speaking: false, manuallyStopped } })); } catch (_) {}
            if (!manuallyStopped && typeof onDone === "function") { try { onDone(); } catch (_) {} }
          }
        };
        a.onerror = () => {
          if (manuallyStopped || mySeq !== speakSeq) return;
          currentAudio = null;
          _browserFallbackSpeak(text, curLang, mySeq, onDone);
        };
        const p = a.play();
        if (p && typeof p.catch === "function") {
          p.catch(() => {
            if (manuallyStopped || mySeq !== speakSeq) return;
            currentAudio = null;
            _browserFallbackSpeak(text, curLang, mySeq, onDone);
          });
        }
      } catch (_) {
        if (!manuallyStopped && mySeq === speakSeq) {
          _browserFallbackSpeak(text, curLang, mySeq, onDone);
        }
      }
    }

    function execute(rawText, channelOverride = null) {
      const text = (rawText || "").trim();
      if (!text) return;
      const curLang = getLang();
      const T = getT();
      const ch = channelOverride || state.channel || "text";
      const liveCh = ch === "voice" ? "voice" : "chat";

      state.log.push({ who: "user", text });
      renderLog();

      if (window.LJ_BEHAVIOR && typeof window.LJ_BEHAVIOR.track === "function") {
        window.LJ_BEHAVIOR.track("voice_query", "master_command", { text, channel: ch });
      }

      if (window.LJCopilot && typeof window.LJCopilot.sendLiveTurn === "function") {
        Promise.resolve(window.LJCopilot.sendLiveTurn(text, liveCh, true))
          .then((res) => {
            if (res && typeof window.updateMasterControlChatFeedback === "function") {
              window.updateMasterControlChatFeedback(text, res);
            }
          })
          .catch(() => {});
        return { ok: true, delegated: true };
      }

      const headers = Object.assign({ "Content-Type": "application/json" }, CFG.token ? { "X-MC-Token": CFG.token } : {});
      fetch((CFG.api || "") + "/api/assistant/live_turn", {
        method: "POST",
        headers,
        body: JSON.stringify({ command: text, channel: liveCh, lang: curLang }),
      })
        .then((r) => {
          if (r.status === 404) {
            return fetch((CFG.api || "") + "/api/voice/command", {
              method: "POST",
              headers,
              body: JSON.stringify({ command: text, tenant: CFG.tenant, lang: curLang, channel: ch }),
            }).then((r2) => (r2.ok ? r2.json() : Promise.reject(r2.status)));
          }
          return r.ok ? r.json() : Promise.reject(r.status);
        })
        .then((d) => {
          const replyLang = (d.ui && d.ui.set_lang) ? d.ui.set_lang : getLang();
          if (d.ui && typeof window.LJ_applyUi === "function") {
            window.LJ_applyUi(d.ui);
          }
          if (typeof window.loadKnowledgeVault === "function") window.loadKnowledgeVault(false);
          if (typeof window.loadProjectMemoryBox === "function") window.loadProjectMemoryBox();
          if (window.LJCal && typeof window.LJCal.load === "function") window.LJCal.load();
          if (typeof window.updateMasterControlChatFeedback === "function") {
            window.updateMasterControlChatFeedback(text, d);
          }
          const spokenReply = d.reply || T.unknown;
          speak(spokenReply, true, replyLang, {
            matched_function: d.matched_function || null,
            ui: d.ui || null,
            gcal_sync: d.gcal_sync || null,
            record: d.record || null,
            sources: d.sources || []
          });
        })
        .catch(() => {
          speak(
            curLang === "es"
              ? "No pude consultar el servidor en este momento; jamás invento una respuesta."
              : "I couldn't reach the server right now; I never make up an answer.",
            true,
            curLang
          );
        });

      return { ok: true, delegated: true };
    }

    function escHtmlSafe(s) {
      return String(s == null ? "" : s)
        .replace(/&/g, "&amp;")
        .replace(/</g, "&lt;")
        .replace(/>/g, "&gt;")
        .replace(/"/g, "&quot;");
    }

    window.LJ_formatExecInline = function formatExecInline(raw) {
      let s = escHtmlSafe(raw);
      s = s.replace(/`([^`]+)`/g, '<code class="lj-kbd">$1</code>');
      s = s.replace(/\*\*([^*]+)\*\*/g, '<strong class="lj-b">$1</strong>');
      return s.split(/(<[^>]+>)/g).map(function (seg) {
        if (!seg || seg.charAt(0) === "<") return seg;
        return seg
          .replace(/(^|[\s(«:])(\$\d[\d,]*(?:\.\d+)?|\b\d+(?:\.\d+)?%|\b\d+\/\d+\b)/g, '$1<span class="lj-hi">$2</span>')
          .replace(/\b(ONLINE|CONECTADO|ENVIADO|APROBADO|LISTO|PASS)\b/g, '<span class="lj-hi-ok">$1</span>');
      }).join("");
    };

    /* ── Widget Styles & DOM ── */
    const css = `
.lj-b{font-weight:700;color:var(--txt,#18181b)}
.lj-hi{display:inline-block;padding:0 5px;border-radius:5px;background:rgba(180,83,9,.11);color:#78350f;border:1px solid rgba(180,83,9,.24);font-weight:700;font-variant-numeric:tabular-nums}
.lj-hi-ok{display:inline-block;padding:0 5px;border-radius:5px;background:#dcfce7;color:#14532d;border:1px solid #86efac;font-weight:700}
.lj-kbd{font-family:'JetBrains Mono',ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;font-size:.88em;font-weight:600;padding:1px 6px;border-radius:5px;background:var(--inset,#f4f4f5);color:var(--txt,#18181b);border:1px solid var(--hair,rgba(24,24,27,.16));word-break:break-all}
.lj-voice-touch{outline:2px solid #18181b !important;box-shadow:0 0 0 6px rgba(24,24,27,.22) !important;transition:box-shadow .25s ease !important}
#ljw{position:fixed;${CFG.position.includes("left") ? "left:20px" : "right:20px"};bottom:18px;z-index:9999;font-family:'Inter',-apple-system,'SF Pro Display',Segoe UI,sans-serif;-webkit-font-smoothing:antialiased}
#ljw .fab-row{display:flex;align-items:center;gap:8px;justify-content:flex-end}
#ljw .fab,#ljw .mic-fab,#ljw .stop-fab{padding:0 16px;height:44px;border-radius:999px;border:1px solid #d4d4d8;cursor:pointer;font-size:11.5px;font-weight:800;letter-spacing:.06em;box-shadow:0 10px 28px rgba(0,0,0,.22);transition:.2s;display:inline-flex;align-items:center;justify-content:center;gap:7px}
#ljw .fab{background:#ffffff !important;color:#111111 !important;border-color:#d4d4d8 !important}
#ljw .fab *{color:#111111 !important}
#ljw .mic-fab{background:#18181b !important;color:#ffffff !important;border-color:#18181b !important}
#ljw .mic-fab *{color:#ffffff !important}
#ljw .mic-fab.on{background:#27272a !important;border-color:#18181b !important;animation:ljpulse 1.1s infinite}
#ljw .stop-fab{background:#18181b !important;color:#ffffff !important;border-color:#18181b !important;display:none}
#ljw .stop-fab *{color:#ffffff !important}
#ljw .fab:hover,#ljw .mic-fab:hover{transform:translateY(-1px)}
#ljw .fab.on,#ljw.speaking .fab{animation:ljpulse 1.4s infinite}
@keyframes ljpulse{50%{box-shadow:0 0 0 12px rgba(24,24,27,.24)}}
#ljw .panel{position:absolute;bottom:56px;${CFG.position.includes("left") ? "left:0" : "right:0"};width:410px;max-width:94vw;max-height:580px;background:#ffffff;color:#18181b;border:1px solid #d4d4d8;border-radius:18px;box-shadow:0 22px 60px rgba(0,0,0,.35);display:none;flex-direction:column;overflow:hidden}
#ljw .panel.open{display:flex}
#ljw .head{padding:12px 15px;background:#f4f4f5;border-bottom:1px solid #e4e4e7;display:flex;justify-content:space-between;align-items:center;gap:8px}
#ljw .head-title{color:#111111;font-size:11.5px;font-weight:900;letter-spacing:.6px}
#ljw .head-sub{color:#52525b;font-size:10px;margin-top:2px;display:flex;align-items:center;gap:5px;font-weight:600}
#ljw .wave{display:flex;gap:3px;align-items:center;height:16px}
#ljw .wave span{width:3px;height:6px;background:#18181b;border-radius:2px;transition:.2s}
#ljw.speaking .wave span{animation:ljwave .7s infinite ease-in-out}
@keyframes ljwave{0%,100%{height:5px}50%{height:16px}}
#ljw .chips{display:flex;flex-wrap:wrap;gap:5px;padding:8px 12px;border-bottom:1px solid #e4e4e7;background:#fafafa}
#ljw .chip{background:#ffffff;border:1px solid #d4d4d8;color:#18181b;font-size:10.5px;font-weight:700;padding:4px 9px;border-radius:14px;cursor:pointer;transition:.15s}
#ljw .chip:hover{background:#18181b;border-color:#18181b;color:#ffffff}
#ljw .log{flex:1;overflow-y:auto;padding:12px 14px;font-size:12.5px;min-height:190px;max-height:290px;background:#ffffff;color:#18181b}
#ljw .msg{margin-bottom:9px;line-height:1.45;padding:8px 11px;border-radius:10px}
#ljw .msg.user{background:#f4f4f5;color:#111111;border:1px solid #d4d4d8;margin-left:28px;text-align:right;font-weight:600}
#ljw .msg.lj{background:#fafafa;color:#18181b;margin-right:12px;border-left:3px solid #18181b}
#ljw .fn-meta{margin-top:6px;padding:6px 8px;border-radius:8px;background:#ffffff;border:1px solid #d4d4d8;font-size:11px;line-height:1.4}
#ljw .fn-links{display:flex;gap:6px;flex-wrap:wrap;margin-top:5px}
#ljw .fn-links a{display:inline-block;padding:3px 8px;border-radius:999px;background:#18181b;color:#ffffff !important;font-size:10px;font-weight:800;text-decoration:none}
#ljw .input{display:flex;border-top:1px solid #e4e4e7;background:#ffffff;align-items:center}
#ljw .input input{flex:1;background:none;border:0;color:#18181b;padding:12px 12px;font-size:12.5px;outline:none}
#ljw .input button{background:none;border:0;color:#18181b;font-size:12px;cursor:pointer;padding:0 10px;font-weight:800}
@media(max-width:640px){#ljw .panel{width:calc(100vw - 24px);max-height:74vh;right:0;left:auto}}`;

    const style = document.createElement("style");
    style.textContent = css;
    document.head.appendChild(style);

    const root = document.createElement("div");
    root.id = "ljw";
    if (document.getElementById("mcVoiceChatBarSection") || window.__ljSparkCopilotMounted) {
      root.style.display = "none";
    }
    root.innerHTML = `
      <div class="panel" id="ljw-panel">
        <div class="head">
          <div>
            <div class="head-title" id="ljw-title"></div>
            <div class="head-sub"><span style="width:6px;height:6px;border-radius:50%;background:#10b981;display:inline-block"></span><span id="ljw-sub"></span></div>
          </div>
          <div style="display:flex;align-items:center;gap:6px">
            <button type="button" id="ljw-stop-voice" class="lj-stop-voice-btn" title="Callar voz inmediatamente (Esc)" style="background:#EB5757;color:#fff;border:0;border-radius:999px;padding:4px 10px;font-size:10.5px;font-weight:900;cursor:pointer">🛑 CALLAR</button>
            <button type="button" id="ljw-close-panel" title="Cerrar panel" style="background:transparent;border:0;color:#18181b;font-size:16px;font-weight:900;cursor:pointer;padding:0 4px">✕</button>
          </div>
        </div>
        <div class="chips" id="ljw-chips"></div>
        <div class="log" id="ljw-log"></div>
        <div class="input">
          <input id="ljw-in" autocomplete="off">
          <button type="button" id="ljw-send" title="Enviar orden">ENVIAR</button>
          <button type="button" id="ljw-mic" title="Hablar por micrófono" style="color:#10b981">🎙️ VOZ</button>
          <button type="button" id="ljw-quiet" title="Detener voz" style="color:#EB5757;font-weight:900">🛑</button>
        </div>
      </div>
      <div class="fab-row">
        <button type="button" class="stop-fab" id="ljw-stop-fab" title="Detener voz ahora">🛑 CALLAR VOZ</button>
        <button type="button" class="mic-fab" id="ljw-mic-fab" title="Hablar por voz con La Jefatura">🎙️ HABLAR</button>
        <button type="button" class="fab" id="ljw-fab" title="Abrir Chatbot y Control Maestro">💬 CHATBOT · CONTROL</button>
      </div>`;
    document.body.appendChild(root);

    const $ = (s) => root.querySelector(s);
    const panel = $("#ljw-panel"), fab = $("#ljw-fab"), micFab = $("#ljw-mic-fab"), stopFab = $("#ljw-stop-fab"), input = $("#ljw-in"), log = $("#ljw-log"), chips = $("#ljw-chips");

    function renderPanelLocale() {
      const T = getT();
      $("#ljw-title").textContent = T.title;
      $("#ljw-sub").textContent = T.sub;
      input.placeholder = T.placeholder;
      $("#ljw-send").textContent = T.sendBtn;
      $("#ljw-mic").textContent = state.listening ? T.stopBtn : T.micBtn;
      if (micFab) micFab.textContent = state.listening ? "⏹️ ESCUCHANDO…" : T.micFabBtn;
      fab.textContent = T.fabBtn;
      chips.innerHTML = T.chips.map(([label, cmd]) =>
        `<button type="button" class="chip" data-cmd="${cmd.replace(/"/g, '&quot;')}">${label}</button>`
      ).join("");
      chips.querySelectorAll(".chip").forEach(btn => {
        btn.onclick = () => execute(btn.getAttribute("data-cmd"), "text");
      });
    }

    function renderLog() {
      log.innerHTML = state.log.slice(-30).map(m => {
        let extra = "";
        if (m.meta) {
          const mf = m.meta.matched_function;
          const ui = m.meta.ui || {};
          if (mf) {
            extra += `<div class="fn-meta">
              <b>⚡ ${mf.title_es}</b><br>
              <span><b>Qué hace:</b> ${mf.what_it_does_es}</span><br>
              <span style="color:#52525b"><b>Cómo funciona:</b> ${mf.how_it_works_es}</span>
            </div>`;
          }
          const links = [];
          if (ui.gcal_template_url) {
            links.push(`<a href="${ui.gcal_template_url}" target="_blank" rel="noopener">📅 Confirmar en Google Calendar</a>`);
          }
          if (ui.gmail_compose_url) {
            links.push(`<a href="${ui.gmail_compose_url}" target="_blank" rel="noopener" style="background:#2563eb">✉️ Abrir Recordatorio en Gmail</a>`);
          }
          if (ui.open_url) {
            links.push(`<a href="${ui.open_url}" target="_blank" rel="noopener" style="background:#8e734b">🔗 Abrir Enlace / PDF</a>`);
          }
          if (links.length) {
            extra += `<div class="fn-links">${links.join("")}</div>`;
          }
        }
        return `<div class="msg ${m.who}"><div>${window.LJ_formatExecInline(m.text)}</div>${extra}</div>`;
      }).join("");
      log.scrollTop = log.scrollHeight;
    }

    function openPanelAndFocus(stopCurrentSpeech = true) {
      if (state.speaking) {
        if (stopCurrentSpeech) stopAudio();
      }
      state.open = true;
      panel.classList.add("open");
      if (!state.log.length) {
        state.log.push({ who: "lj", text: getT().open });
        renderLog();
      }
      setTimeout(() => input.focus(), 60);
    }
    window.LJ.openChat = openPanelAndFocus;

    fab.onclick = () => {
      if (state.speaking) {
        stopAudio();
      }
      state.open = !state.open;
      panel.classList.toggle("open", state.open);
      if (state.open) {
        if (!state.log.length) {
          state.log.push({ who: "lj", text: getT().open });
          renderLog();
        }
        setTimeout(() => input.focus(), 60);
      }
    };

    if ($("#ljw-close-panel")) {
      $("#ljw-close-panel").onclick = () => {
        state.open = false;
        panel.classList.remove("open");
      };
    }

    input.addEventListener("keydown", (e) => {
      if (e.key === "Enter" && input.value.trim()) {
        const val = input.value.trim();
        input.value = "";
        execute(val, "text");
      }
    });
    $("#ljw-send").onclick = () => {
      if (input.value.trim()) {
        const val = input.value.trim();
        input.value = "";
        execute(val, "text");
      }
    };

    const micRegistry = {};
    window.LJVoice = window.LJVoice || {
      activeOwner: null,
      register(owner, stopFn) {
        if (owner && typeof stopFn === "function") micRegistry[owner] = stopFn;
      },
      stopAllMics(exceptOwner) {
        Object.keys(micRegistry).forEach((k) => {
          if (k !== exceptOwner && typeof micRegistry[k] === "function") {
            try { micRegistry[k](true); } catch (_) {}
          }
        });
        if (exceptOwner !== "splash" && window.CEOSplash3D && typeof window.CEOSplash3D.stopAll === "function") {
          try { window.CEOSplash3D.stopAll(); } catch (_) {}
        }
      },
      acquire(owner) {
        stopAudio();
        this.stopAllMics(owner);
        this.activeOwner = owner;
      },
      release(owner) {
        if (this.activeOwner === owner) this.activeOwner = null;
      },
      formatSpeechError(code, langCode) {
        const es = (langCode || "es") !== "en";
        if (code === "not-allowed" || code === "service-not-allowed" || code === "NotAllowedError" || code === "PermissionDeniedError") {
          return es
            ? "Permiso de micrófono bloqueado en esta ventana. Actívalo en el candado arriba (o abre la app en Chrome/Safari externo si estás en el panel del editor), o escribe tu orden abajo."
            : "Microphone permission blocked in this window. Enable it in the address-bar lock (or open in external Chrome/Safari if inside the editor pane), or type below.";
        }
        if (code === "audio-capture" || code === "NotFoundError" || code === "DevicesNotFoundError") {
          return es
            ? "No se detectó micrófono disponible o está en uso por otra aplicación. Conecta un micrófono o escribe tu orden abajo."
            : "No microphone detected or it is busy. Connect a mic or type your command below.";
        }
        if (code === "network") {
          return es
            ? "El dictado nativo del navegador falló por red; usando grabadora de micrófono IA directa…"
            : "Browser native speech hit a network error; switching to AI audio recorder…";
        }
        if (code === "no-speech") {
          return es
            ? "No se detectó voz. Intenta hablar más cerca o escribe tu orden aquí."
            : "No speech detected. Try again or type your command here.";
        }
        if (code === "aborted") return "";
        return es
          ? `No se pudo iniciar el micrófono (${code}). Escribe tu orden aquí.`
          : `Could not start microphone (${code}). Type your command here.`;
      },
      preferAudioRecorder() {
        try {
          const ov = sessionStorage.getItem("ljPreferAudioRecorder");
          if (ov === "0") return false;
          if (ov === "1") return true;
        } catch (_) {}
        return Boolean(
          typeof navigator !== "undefined" &&
          navigator.mediaDevices &&
          typeof navigator.mediaDevices.getUserMedia === "function" &&
          typeof window.MediaRecorder !== "undefined"
        );
      },
      markAudioRecorderPreferred() {
        try { sessionStorage.setItem("ljPreferAudioRecorder", "1"); } catch (_) {}
      },
      async checkMicPermissionState() {
        try {
          if (navigator.permissions && navigator.permissions.query) {
            const p = await navigator.permissions.query({ name: "microphone" });
            return p && p.state ? p.state : "prompt";
          }
        } catch (_) {}
        return "unknown";
      },
      startMediaRecorder(opts) {
        const cfg = Object.assign({
          lang: "es",
          apiBase: "",
          maxDurationMs: 20000,
          silenceMs: 1650,
          minSpeechDurationMs: 900,
          speechThresholdRms: 0.008,
        }, opts || {});

        let stopped = false;
        let canceled = false;
        let stream = null;
        let mediaRec = null;
        let audioCtx = null;
        let micSource = null;
        let analyser = null;
        let rafPoll = null;
        let maxTimer = null;
        const chunks = [];
        let chosenMime = "";
        let startedAt = 0;
        let speechFrames = 0;
        let lastSpeechAt = 0;
        let peakRms = 0;

        function cleanupMedia() {
          if (rafPoll) { clearInterval(rafPoll); rafPoll = null; }
          if (maxTimer) { clearTimeout(maxTimer); maxTimer = null; }
          try { if (micSource) micSource.disconnect(); } catch (_) {}
          micSource = null;
          if (stream) {
            try { stream.getTracks().forEach((tr) => { try { tr.stop(); } catch (_) {} }); } catch (_) {}
            stream = null;
          }
          if (audioCtx && audioCtx.state !== "closed") {
            try { audioCtx.close(); } catch (_) {}
          }
          audioCtx = null;
          analyser = null;
        }

        function stopAndSend() {
          if (stopped) return;
          stopped = true;
          if (rafPoll) { clearInterval(rafPoll); rafPoll = null; }
          if (maxTimer) { clearTimeout(maxTimer); maxTimer = null; }
          if (mediaRec && mediaRec.state !== "inactive") {
            try {
              if (typeof mediaRec.requestData === "function" && mediaRec.state === "recording") {
                mediaRec.requestData();
              }
            } catch (_) {}
            try { mediaRec.stop(); } catch (_) { cleanupMedia(); }
          } else {
            cleanupMedia();
          }
        }

        function cancel() {
          canceled = true;
          stopped = true;
          mediaRec = null;
          cleanupMedia();
        }

        (async () => {
          try {
            if (!navigator.mediaDevices || typeof navigator.mediaDevices.getUserMedia !== "function" || typeof window.MediaRecorder === "undefined") {
              if (typeof cfg.onError === "function") cfg.onError("media_recorder_unsupported");
              return;
            }
            stream = await navigator.mediaDevices.getUserMedia({
              audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true },
            });
            if (canceled) { cleanupMedia(); return; }

            const mimeCandidates = ["audio/webm;codecs=opus", "audio/webm", "audio/mp4", "audio/ogg;codecs=opus"];
            for (let i = 0; i < mimeCandidates.length; i++) {
              try {
                if (window.MediaRecorder.isTypeSupported && window.MediaRecorder.isTypeSupported(mimeCandidates[i])) {
                  chosenMime = mimeCandidates[i];
                  break;
                }
              } catch (_) {}
            }

            mediaRec = chosenMime ? new window.MediaRecorder(stream, { mimeType: chosenMime }) : new window.MediaRecorder(stream);
            const cleanMime = (chosenMime || mediaRec.mimeType || "audio/webm").split(";")[0].trim() || "audio/webm";
            mediaRec.ondataavailable = (ev) => {
              if (ev && ev.data && ev.data.size > 0) chunks.push(ev.data);
            };
            mediaRec.onstop = () => {
              const durationMs = startedAt ? (Date.now() - startedAt) : 0;
              cleanupMedia();
              if (canceled) return;
              const blob = new Blob(chunks, { type: cleanMime });
              if (!blob || blob.size < 450 || durationMs < 250) {
                if (typeof cfg.onEmpty === "function") cfg.onEmpty();
                return;
              }
              if (typeof cfg.onTranscribing === "function") cfg.onTranscribing(durationMs);
              const reader = new FileReader();
              reader.onloadend = () => {
                if (canceled) return;
                const b64Url = String(reader.result || "");
                fetch((cfg.apiBase || "") + "/api/voice/transcribe", {
                  method: "POST",
                  headers: { "Content-Type": "application/json" },
                  body: JSON.stringify({ audio_base64: b64Url, mime_type: cleanMime, lang: cfg.lang }),
                })
                  .then((r) => r.json())
                  .then((d) => {
                    if (canceled) return;
                    const txt = (d && d.transcript ? String(d.transcript) : "").trim();
                    if (d && d.ok && txt) {
                      if (typeof cfg.onTranscript === "function") cfg.onTranscript(txt, d);
                    } else if (d && (d.empty_audio || d.error === "audio_too_short" || !txt)) {
                      if (typeof cfg.onEmpty === "function") cfg.onEmpty(d);
                    } else {
                      if (typeof cfg.onError === "function") cfg.onError((d && d.error) || "transcribe_failed");
                    }
                  })
                  .catch((err) => {
                    if (!canceled && typeof cfg.onError === "function") cfg.onError((err && err.message) || "network");
                  });
              };
              reader.readAsDataURL(blob);
            };

            // WebAudio live analyser for 3D sculpture reactivity + silence VAD
            try {
              const AC = window.AudioContext || window.webkitAudioContext;
              if (AC) {
                audioCtx = new AC();
                analyser = audioCtx.createAnalyser();
                analyser.fftSize = 256;
                micSource = audioCtx.createMediaStreamSource(stream);
                micSource.connect(analyser);
              }
            } catch (_) {}

            startedAt = Date.now();
            lastSpeechAt = startedAt;
            mediaRec.start(250);
            if (typeof cfg.onStart === "function") cfg.onStart({ analyser, stream, audioCtx });

            const tdBuf = analyser ? new Uint8Array(analyser.fftSize) : null;
            rafPoll = setInterval(() => {
              if (stopped || canceled) return;
              const now = Date.now();
              const elapsed = now - startedAt;
              let rms = 0;
              if (analyser && tdBuf) {
                analyser.getByteTimeDomainData(tdBuf);
                let sum = 0;
                for (let i = 0; i < tdBuf.length; i++) {
                  const v = (tdBuf[i] - 128) / 128;
                  sum += v * v;
                }
                rms = Math.sqrt(sum / tdBuf.length);
                if (rms > peakRms) peakRms = rms;
                if (rms >= cfg.speechThresholdRms) {
                  speechFrames += 1;
                  lastSpeechAt = now;
                }
              }
              if (typeof cfg.onLevel === "function") {
                cfg.onLevel(rms, elapsed, speechFrames > 0, elapsed >= 2800 && peakRms < 0.0012);
              }
              if (elapsed >= cfg.minSpeechDurationMs && speechFrames >= 2 && (now - lastSpeechAt) >= cfg.silenceMs) {
                stopAndSend();
              } else if (!speechFrames && elapsed >= 10000) {
                // Avoid hanging open indefinitely when user clicks Hablar then stays completely silent
                stopAndSend();
              }
            }, 100);

            maxTimer = setTimeout(() => { stopAndSend(); }, cfg.maxDurationMs);
          } catch (err) {
            cleanupMedia();
            const code = (err && (err.name || err.message)) ? String(err.name || err.message) : "not-allowed";
            if (!canceled && typeof cfg.onError === "function") cfg.onError(code, err);
          }
        })();

        return { stopAndSend, cancel };
      }
    };

    let rec = null;
    let mediaSession = null;
    let lastTranscript = "";
    let silenceTimer = null;
    let intentionalStop = false;

    function surfaceMicNotice(msg, isError, focusEl) {
      if (!msg) return;
      state.log.push({ who: "lj", text: msg });
      renderLog();
      if (typeof window.updateMasterControlChatFeedback === "function") {
        window.updateMasterControlChatFeedback("Micrófono", { action: isError ? "mic_error" : "mic_notice", reply: msg });
      }
      if (typeof window.showToast === "function") {
        window.showToast(msg);
      }
      if (window.LJCopilot && typeof window.LJCopilot.showMicNotice === "function") {
        window.LJCopilot.showMicNotice(msg, isError);
      }
      const target = focusEl || document.getElementById("masterControlChatInput") || input;
      if (target && typeof target.focus === "function") {
        try { target.focus(); } catch (_) {}
      }
    }

    function resetMicUI() {
      const curLang = getLang();
      state.listening = false;
      state.starting = false;
      if (silenceTimer) { clearTimeout(silenceTimer); silenceTimer = null; }
      fab.classList.remove("on");
      if (micFab) { micFab.classList.remove("on"); micFab.textContent = getT().micFabBtn; }
      $("#ljw-mic").textContent = getT().micBtn;
      input.placeholder = getT().placeholder;
      const mcBtn = document.getElementById("mcVoiceMicBtn");
      if (mcBtn) {
        mcBtn.classList.remove("is-listening");
        mcBtn.textContent = curLang === "en" ? "🎙️ SPEAK" : "🎙️ HABLAR POR VOZ";
      }
    }

    function stopMasterMic(silentAbort = false) {
      intentionalStop = Boolean(silentAbort);
      state.starting = false;
      if (silenceTimer) { clearTimeout(silenceTimer); silenceTimer = null; }
      if (mediaSession) {
        try {
          if (silentAbort) mediaSession.cancel();
          else mediaSession.stopAndSend();
        } catch (_) {}
        if (silentAbort) mediaSession = null;
      }
      if (rec) {
        const r = rec;
        rec = null;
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
      if (silentAbort) lastTranscript = "";
      resetMicUI();
      window.LJVoice.release("master");
    }
    window.LJVoice.register("master", stopMasterMic);

    function startMasterMediaRecorder(targetInputEl = null) {
      const curLang = getLang();
      const T = getT();
      state.starting = false;
      state.listening = true;
      fab.classList.add("on");
      if (micFab) { micFab.classList.add("on"); micFab.textContent = "⏹️ ENVIAR"; }
      $("#ljw-mic").textContent = T.stopBtn;
      input.placeholder = T.listening;
      const mcBtn = document.getElementById("mcVoiceMicBtn");
      if (mcBtn) {
        mcBtn.classList.add("is-listening");
        mcBtn.textContent = curLang === "en" ? "⏹️ SEND VOICE" : "⏹️ GRABANDO… ENVIAR";
      }
      mediaSession = window.LJVoice.startMediaRecorder({
        lang: curLang,
        apiBase: CFG.api || "",
        onLevel(rms, elapsedMs, heard) {
          const sec = Math.max(0, Math.floor(elapsedMs / 1000));
          if (mcBtn && state.listening) {
            mcBtn.textContent = curLang === "en"
              ? `⏹️ REC ${sec}s${heard ? " 🎙️" : ""} · SEND`
              : `⏹️ GRABANDO ${sec}s${heard ? " 🎙️" : ""} · ENVIAR`;
          }
        },
        onTranscribing() {
          if (mcBtn) mcBtn.textContent = curLang === "en" ? "⏳ TRANSCRIBING…" : "⏳ TRANSCRIBIENDO…";
        },
        onTranscript(txt) {
          mediaSession = null;
          resetMicUI();
          window.LJVoice.release("master");
          input.value = "";
          if (targetInputEl) targetInputEl.value = "";
          const mcInp = document.getElementById("masterControlChatInput");
          if (mcInp) mcInp.value = "";
          state.channel = "voice";
          execute(txt, "voice");
          state.channel = "text";
        },
        onEmpty() {
          mediaSession = null;
          resetMicUI();
          window.LJVoice.release("master");
          const msg = curLang === "es"
            ? "No escuché voz clara en el micrófono. Pulsa 🎙️ y habla cerca del micrófono."
            : "No clear speech detected on microphone. Press 🎙️ and speak clearly.";
          surfaceMicNotice(msg, false, targetInputEl);
        },
        onError(code) {
          mediaSession = null;
          resetMicUI();
          window.LJVoice.release("master");
          surfaceMicNotice(window.LJVoice.formatSpeechError(code, curLang), true, targetInputEl);
        },
      });
    }

    function startMic(targetInputEl = null) {
      const curLang = getLang();
      const T = getT();
      const SR = window.SpeechRecognition || window.webkitSpeechRecognition;

      if (mediaSession) {
        mediaSession.stopAndSend();
        return;
      }

      if (state.listening || state.starting || rec) {
        const toSend = lastTranscript.trim();
        lastTranscript = "";
        stopMasterMic(true);
        if (toSend) {
          input.value = "";
          if (targetInputEl) targetInputEl.value = "";
          const mcInp = document.getElementById("masterControlChatInput");
          if (mcInp) mcInp.value = "";
          state.channel = "voice";
          execute(toSend, "voice");
          state.channel = "text";
        }
        return;
      }

      state.starting = true;
      window.LJVoice.acquire("master");
      const hasUnifiedBar = !!document.getElementById("mcVoiceChatBarSection");
      if (!hasUnifiedBar && !targetInputEl) {
        openPanelAndFocus(true);
      } else if (targetInputEl) {
        try { targetInputEl.focus(); } catch (_) {}
      } else {
        const mcInp = document.getElementById("masterControlChatInput");
        if (mcInp) try { mcInp.focus(); } catch (_) {}
      }

      if (!SR || window.LJVoice.preferAudioRecorder()) {
        startMasterMediaRecorder(targetInputEl);
        return;
      }

      if (mediaSession) {
        try {
          if (silentAbort) mediaSession.cancel();
          else mediaSession.stopAndSend();
        } catch (_) {}
        if (silentAbort) mediaSession = null;
      }
      if (rec) {
        stopMasterMic(true);
        state.starting = true;
        window.LJVoice.acquire("master");
      }

      lastTranscript = "";
      intentionalStop = false;
      const activeRec = new SR();
      rec = activeRec;
      activeRec.lang = curLang === "en" ? "en-US" : "es-CO";
      activeRec.interimResults = true;
      activeRec.continuous = true;
      activeRec.maxAlternatives = 1;

      function flushAndStop() {
        if (silenceTimer) { clearTimeout(silenceTimer); silenceTimer = null; }
        const toRun = lastTranscript.trim();
        lastTranscript = "";
        stopMasterMic(true);
        if (toRun) {
          input.value = "";
          if (targetInputEl) targetInputEl.value = "";
          const mcInp = document.getElementById("masterControlChatInput");
          if (mcInp) mcInp.value = "";
          state.channel = "voice";
          execute(toRun, "voice");
          state.channel = "text";
        }
      }

      activeRec.onstart = () => {
        state.starting = false;
        state.listening = true;
        fab.classList.add("on");
        if (micFab) { micFab.classList.add("on"); micFab.textContent = "⏹️ ESCUCHANDO…"; }
        $("#ljw-mic").textContent = T.stopBtn;
        input.placeholder = T.listening;
        const mcBtn = document.getElementById("mcVoiceMicBtn");
        if (mcBtn) {
          mcBtn.classList.add("is-listening");
          mcBtn.textContent = curLang === "en" ? "⏹️ LISTENING…" : "⏹️ ESCUCHANDO…";
        }
      };
      activeRec.onresult = (e) => {
        let combined = "";
        for (let i = 0; i < e.results.length; i++) {
          const tr = (e.results[i][0] && e.results[i][0].transcript) || "";
          if (tr) combined += (combined ? " " : "") + tr.trim();
        }
        combined = combined.trim();
        if (combined) {
          lastTranscript = combined;
          input.value = combined;
          if (targetInputEl) targetInputEl.value = combined;
          const mcInp = document.getElementById("masterControlChatInput");
          if (mcInp) mcInp.value = combined;
          if (silenceTimer) clearTimeout(silenceTimer);
          silenceTimer = setTimeout(() => { flushAndStop(); }, 2400);
        }
      };
      activeRec.onend = () => {
        const toRun = (!intentionalStop && lastTranscript.trim()) ? lastTranscript.trim() : "";
        lastTranscript = "";
        if (rec === activeRec) rec = null;
        resetMicUI();
        window.LJVoice.release("master");
        if (toRun) {
          input.value = "";
          if (targetInputEl) targetInputEl.value = "";
          const mcInp = document.getElementById("masterControlChatInput");
          if (mcInp) mcInp.value = "";
          state.channel = "voice";
          execute(toRun, "voice");
          state.channel = "text";
        }
      };
      activeRec.onerror = (ev) => {
        const code = (ev && ev.error) ? String(ev.error) : "unknown";
        if (code === "no-speech" && lastTranscript.trim()) {
          flushAndStop();
          return;
        }
        if (rec === activeRec) {
          try { activeRec.onend = null; activeRec.stop(); } catch (_) {}
          rec = null;
        }
        if (code === "network" || code === "service-not-allowed" || code === "language-not-supported") {
          window.LJVoice.markAudioRecorderPreferred();
          startMasterMediaRecorder(targetInputEl);
          return;
        }
        resetMicUI();
        window.LJVoice.release("master");
        if (code !== "aborted" && !intentionalStop) {
          surfaceMicNotice(window.LJVoice.formatSpeechError(code, curLang), code !== "no-speech", targetInputEl);
        }
      };
      try {
        activeRec.start();
      } catch (err) {
        if (rec === activeRec) rec = null;
        resetMicUI();
        window.LJVoice.release("master");
        const errMsg = curLang === "es"
          ? `No se pudo iniciar el micrófono (${(err && err.message) || "no disponible"}). Escribe tu orden aquí.`
          : `Could not start microphone (${(err && err.message) || "unavailable"}). Type your command here.`;
        surfaceMicNotice(errMsg, true, targetInputEl);
      }
    }

    window.LJ.startMic = startMic;

    $("#ljw-mic").onclick = () => startMic();
    if (micFab) micFab.onclick = () => startMic();
    if (stopFab) stopFab.onclick = (e) => { e.stopPropagation(); stopAudio(); };
    if ($("#ljw-stop-voice")) $("#ljw-stop-voice").onclick = (e) => { e.stopPropagation(); stopAudio(); };
    if ($("#ljw-quiet")) $("#ljw-quiet").onclick = (e) => { e.stopPropagation(); stopAudio(); };
    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape") stopAudio();
    });
    fab.addEventListener("contextmenu", (e) => { e.preventDefault(); startMic(); });

    renderPanelLocale();
  }

  if (document.body) boot();
  else document.addEventListener("DOMContentLoaded", boot);
})();
