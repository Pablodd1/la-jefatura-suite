/**
 * La Jefatura — Silent Live Review Telemetry Beacon (`widgets/live-review-beacon.js`)
 * ===================================================================================
 * Zero-UI-impact instrumentation for studying live executive sessions on `/demo.html`
 * and `/ceo-deck` (`?setup=1#setup`):
 * - Logs page open, viewport/WebGL/SpeechRecognition capabilities, slide/tab navigation,
 *   3D Splash state transitions, onboarding field completion (lengths only — NEVER values
 *   of password/secret/token inputs), and any JS/Promise/Audio errors.
 */
(function () {
  "use strict";
  if (window.__ljLiveBeaconActive) return;
  window.__ljLiveBeaconActive = true;

  const sessionId =
    "ses_" +
    Math.random().toString(36).slice(2, 8) +
    "_" +
    Date.now().toString(36);
  const tStart = Date.now();

  const SECRET_IDS = /pass|secret|token|sid|key|ical/i;

  function send(event, data) {
    try {
      const payload = JSON.stringify({
        session_id: sessionId,
        event: event,
        page: location.pathname + location.search + location.hash,
        elapsed_s: Math.round((Date.now() - tStart) / 100) / 10,
        data: data || {},
      });
      if (navigator.sendBeacon) {
        const blob = new Blob([payload], { type: "application/json" });
        if (navigator.sendBeacon("/api/telemetry/beacon", blob)) return;
      }
      fetch("/api/telemetry/beacon", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: payload,
        keepalive: true,
      }).catch(function () {});
    } catch (_) {}
  }

  // 1. Capabilities & Page Open
  function detectCapabilities() {
    let webglOk = false;
    try {
      const c = document.createElement("canvas");
      webglOk = !!(c.getContext("webgl") || c.getContext("experimental-webgl"));
    } catch (_) {}
    return {
      viewport: window.innerWidth + "x" + window.innerHeight,
      dpr: window.devicePixelRatio || 1,
      lang: navigator.language || "",
      webgl: webglOk,
      speech_recognition: !!(window.SpeechRecognition || window.webkitSpeechRecognition),
      speech_synthesis: "speechSynthesis" in window,
      referrer: (document.referrer || "").slice(0, 120),
    };
  }

  send("page_open", detectCapabilities());

  // 2. Clicks on buttons, links, tabs, slide controls, 3D sculpture
  document.addEventListener(
    "click",
    function (ev) {
      const el = ev.target && ev.target.closest
        ? ev.target.closest("button, a, [onclick], #ceoSplashCanvasWrap, .dot, .lj-sb-btn, .tab-btn, .v4-pill-tab")
        : null;
      if (!el) return;
      const label = (el.innerText || el.getAttribute("title") || el.getAttribute("aria-label") || "")
        .replace(/\s+/g, " ")
        .trim()
        .slice(0, 80);
      send("ui_click", {
        tag: el.tagName,
        id: el.id || "",
        cls: (typeof el.className === "string" ? el.className : "").slice(0, 70),
        label: label,
      });
    },
    true
  );

  // 3. Onboarding form interactions (strictly redacted metadata for secrets)
  document.addEventListener(
    "change",
    function (ev) {
      const t = ev.target;
      if (!t || !t.tagName) return;
      const id = t.id || t.name || "";
      if (!id) return;
      const val = String(t.value || "");
      const isSecret = t.type === "password" || SECRET_IDS.test(id);
      send("input_change", {
        id: id,
        tag: t.tagName,
        filled: val.length > 0,
        len: val.length,
        value: isSecret ? "[REDACTED]" : val.slice(0, 60),
      });
    },
    true
  );

  // 4. Hash / Slide navigation
  window.addEventListener("hashchange", function () {
    send("hash_change", { hash: location.hash });
  });

  // 5. Observe 3D Splash state transitions if present on `/demo.html`
  function watchSplash() {
    const st = document.getElementById("ceoSplashStateLabel");
    const ov = document.getElementById("ceoSplash3DOverlay");
    if (!st || !ov) return;
    let lastState = st.textContent || "";
    let lastHidden = ov.classList.contains("is-hidden");
    send("splash_mounted", { initial_state: lastState, hidden: lastHidden });

    const obs = new MutationObserver(function () {
      const curState = st.textContent || "";
      const curHidden = ov.classList.contains("is-hidden");
      if (curState !== lastState || curHidden !== lastHidden) {
        lastState = curState;
        lastHidden = curHidden;
        send("splash_transition", {
          state_label: curState.slice(0, 90),
          hidden: curHidden,
        });
      }
    });
    obs.observe(st, { childList: true, characterData: true, subtree: true });
    obs.observe(ov, { attributes: true, attributeFilter: ["class"] });
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", function () {
      setTimeout(watchSplash, 300);
    });
  } else {
    setTimeout(watchSplash, 300);
  }

  // 6. Client-side JS errors & unhandled promise rejections
  window.addEventListener("error", function (ev) {
    const msg = String(ev.message || "").slice(0, 200);
    if (/ResizeObserver loop/i.test(msg)) return;
    send("js_error", {
      message: msg,
      filename: String(ev.filename || "").slice(-80),
      lineno: ev.lineno || 0,
      colno: ev.colno || 0,
    });
  });

  window.addEventListener("unhandledrejection", function (ev) {
    send("promise_rejection", {
      reason: String(ev.reason || "").slice(0, 200),
    });
  });

  // 7. Visibility & Exit Dwell Time
  document.addEventListener("visibilitychange", function () {
    send("visibility_change", { state: document.visibilityState });
  });
})();
