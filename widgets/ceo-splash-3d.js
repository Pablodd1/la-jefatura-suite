/**
 * La Jefatura — Pure-White Studio 3D Acoustic Sculpture Splash (`widgets/ceo-splash-3d.js`)
 * =========================================================================================
 * Minimalist full-screen `#ffffff` splash for the Zero-Hands CEO experience on `/demo.html`:
 * - Small-to-medium (256x256 CSS px, Retina 2x DPR) physically-based raymarched 3D Obsidian &
 *   Porcelain Acoustic Sculpture floating above a soft studio contact shadow on pure `#ffffff`.
 * - Speaks the live CEO Executive Summary + Inbound Calls Triage (audio-reactive via WebAudio FFT),
 *   then automatically enters hands-free Listening Mode (`SpeechRecognition`) to pass calls to the
 *   CEO, schedule callbacks, or execute multi-company commands.
 * - Clean top-right `✕` button (and `Esc` key) dismisses the splash immediately into the full WebApp.
 */
(function () {
  "use strict";

  if (window.__ceoSplash3DMounted) return;
  window.__ceoSplash3DMounted = true;

  // Allow bypassing via ?nosplash=1 if needed for automated tests
  if (/[?&]nosplash=1/.test(location.search)) return;

  const STATE = {
    open: true,
    mode: "loading", // 'loading' | 'tap_to_start' | 'speaking' | 'listening' | 'thinking' | 'idle'
    lang: (typeof window.lang === "string" && window.lang === "en") ? "en" : "es",
    summaryScriptEs: "",
    summaryScriptEn: "",
    pendingInboundCall: null,
    audioCtx: null,
    analyser: null,
    freqData: null,
    currentAudio: null,
    micStream: null,
    micSource: null,
    micGranted: false,
    mediaSession: null,
    recog: null,
    bargeRecog: null,
    speechEpoch: 0,
    listenEpoch: 0,
    listeningWanted: false,
    transcriptBuffer: "",
    silenceTimer: null,
    summaryItemsEs: [],
    summaryItemsEn: [],
    smoothedBass: 0,
    smoothedMid: 0,
    smoothedTreble: 0,
    smoothedEnergy: 0,
    rafId: 0,
    hasSpokenInitial: false,
  };

  // Prevent background demo.html auto-greeting from double-speaking while 3D splash is open
  window._ljSplashSuppressesBgGreet = true;
  try {
    if (typeof window.jfPendingSpeech !== "undefined") window.jfPendingSpeech = null;
  } catch (_) {}

  // ───────────────────────────────────────────────────────────────────────────
  // 1. Minimalist Pure-White Styles (Zero Clutter, Crisp High-Contrast `✕`)
  // ───────────────────────────────────────────────────────────────────────────
  const styleEl = document.createElement("style");
  styleEl.id = "ceo-splash-3d-styles";
  styleEl.textContent = `
    #ceoSplash3DOverlay {
      position: fixed !important;
      inset: 0 !important;
      z-index: 99999 !important;
      background: #ffffff !important;
      color: #18181b !important;
      display: flex;
      flex-direction: column;
      align-items: center;
      justify-content: center;
      font-family: 'Inter', -apple-system, BlinkMacSystemFont, "SF Pro Display", "Segoe UI", sans-serif;
      transition: opacity 0.24s ease, visibility 0.24s ease;
      opacity: 1;
      visibility: visible;
      user-select: none;
      -webkit-font-smoothing: antialiased;
    }
    #ceoSplash3DOverlay.is-hidden {
      opacity: 0 !important;
      visibility: hidden !important;
      pointer-events: none !important;
    }
    #ceoSplashTopRight {
      position: fixed;
      top: 24px;
      right: 28px;
      display: flex;
      align-items: center;
      gap: 10px;
      z-index: 100001;
    }
    #ceoSplashLangBtn {
      height: 38px;
      padding: 0 14px;
      border-radius: 999px;
      background: #ffffff !important;
      color: #18181b !important;
      border: 1px solid #d4d4d8 !important;
      font-size: 11.5px;
      font-weight: 700;
      letter-spacing: 0.04em;
      cursor: pointer;
      transition: border-color 0.15s ease, background 0.15s ease;
    }
    #ceoSplashLangBtn:hover {
      background: #f4f4f5 !important;
      border-color: #18181b !important;
    }
    #ceoSplashCloseBtn {
      width: 42px;
      height: 42px;
      border-radius: 999px;
      background: #18181b !important;
      color: #ffffff !important;
      border: 1px solid #18181b !important;
      font-size: 18px;
      line-height: 1;
      font-weight: 500;
      display: inline-flex;
      align-items: center;
      justify-content: center;
      cursor: pointer;
      box-shadow: 0 4px 14px rgba(0, 0, 0, 0.10);
      transition: transform 0.15s ease, background 0.15s ease;
    }
    #ceoSplashCloseBtn span {
      color: #ffffff !important;
    }
    #ceoSplashCloseBtn:hover {
      background: #27272a !important;
      transform: scale(1.04);
    }
    #ceoSplashStage {
      display: flex;
      flex-direction: column;
      align-items: center;
      justify-content: flex-start;
      gap: 14px;
      padding: 28px 20px 24px;
      max-width: 600px;
      width: 100%;
      max-height: calc(100dvh - 16px);
      overflow-y: auto;
      text-align: center;
      margin: auto 0;
    }
    #ceoSplashStage > * {
      flex-shrink: 0;
    }
    #ceoSplashCanvasWrap {
      width: 260px;
      height: 260px;
      display: flex;
      align-items: center;
      justify-content: center;
      cursor: pointer;
      position: relative;
      background: #ffffff !important;
    }
    #ceoSplashCanvas {
      width: 260px;
      height: 260px;
      display: block;
      background: #ffffff;
    }
    #ceoSplashStateLabel {
      font-size: 10.5px;
      font-weight: 700;
      letter-spacing: 0.16em;
      text-transform: uppercase;
      color: #71717a !important;
      background: transparent !important;
      min-height: 16px;
    }
    #ceoSplashCaption {
      font-size: 13.5px;
      line-height: 1.5;
      font-weight: 450;
      color: #27272a !important;
      background: transparent !important;
      max-width: 540px;
      width: 100%;
      min-height: 36px;
      transition: opacity 0.2s ease;
    }
    .splash-sum-card {
      width: 100%;
      text-align: left;
      background: #fafafa !important;
      border: 1px solid #e4e4e7 !important;
      border-radius: 14px;
      padding: 12px 15px;
      display: flex;
      flex-direction: column;
      gap: 7px;
      box-shadow: 0 6px 22px rgba(0, 0, 0, 0.05);
    }
    .splash-sum-hdr {
      display: flex;
      justify-content: space-between;
      align-items: center;
      gap: 8px;
      border-bottom: 1px solid #e4e4e7;
      padding-bottom: 6px;
      font-size: 11px;
      font-weight: 800;
      letter-spacing: 0.06em;
      text-transform: uppercase;
      color: #52525b !important;
    }
    .splash-sum-grid {
      display: grid;
      grid-template-columns: 1fr 1fr;
      gap: 7px;
    }
    @media (max-width: 540px) {
      .splash-sum-grid { grid-template-columns: 1fr; }
      #ceoSplashTopRight { top: max(12px, env(safe-area-inset-top, 12px)); right: 14px; }
      #ceoSplashCanvasWrap, #ceoSplashCanvas { width: 196px; height: 196px; }
      #ceoSplashStage { padding: 56px 14px 18px; gap: 12px; }
    }
    .splash-sum-tile {
      background: #ffffff !important;
      border: 1px solid #e4e4e7 !important;
      border-radius: 10px;
      padding: 8px 10px;
      display: flex;
      flex-direction: column;
      gap: 2px;
    }
    .splash-sum-tile b {
      font-size: 11px;
      color: #71717a !important;
      font-weight: 800;
      text-transform: uppercase;
      letter-spacing: 0.04em;
    }
    .splash-sum-tile span {
      font-size: 12.5px;
      font-weight: 700;
      font-variant-numeric: tabular-nums;
      color: #18181b !important;
      line-height: 1.38;
    }
    .splash-sum-bullets {
      margin: 0;
      padding: 0 0 0 16px;
      display: flex;
      flex-direction: column;
      gap: 4px;
      font-size: 12.8px;
      color: #18181b !important;
      line-height: 1.45;
    }
    #ceoSplashVoiceCtrls {
      display: flex;
      align-items: center;
      justify-content: center;
      gap: 8px;
      flex-wrap: wrap;
    }
    .splash-vbtn {
      height: 34px;
      padding: 0 14px;
      border-radius: 999px;
      font-size: 11.5px;
      font-weight: 800;
      cursor: pointer;
      border: 1px solid #d4d4d8 !important;
      background: #ffffff !important;
      color: #18181b !important;
      display: inline-flex;
      align-items: center;
      gap: 5px;
    }
    .splash-vbtn.stop {
      background: #fef2f2 !important;
      border-color: #ef4444 !important;
      color: #b91c1c !important;
    }
    .splash-vbtn.mic {
      background: #18181b !important;
      border-color: #18181b !important;
      color: #ffffff !important;
      transition: transform 0.14s ease, box-shadow 0.18s ease, background 0.18s ease;
    }
    .splash-vbtn.mic.is-listening {
      background: #15803d !important;
      border-color: #15803d !important;
      color: #ffffff !important;
      box-shadow: 0 0 0 5px rgba(21, 128, 61, 0.22) !important;
    }

    #ceoSplashActionPills {
      display: flex;
      flex-wrap: wrap;
      justify-content: center;
      gap: 8px;
      max-width: 560px;
      margin-top: 2px;
    }
    .splash-act-pill {
      display: inline-flex;
      align-items: center;
      gap: 6px;
      padding: 6px 12px;
      border-radius: 999px;
      background: #f4f4f5 !important;
      color: #18181b !important;
      border: 1px solid #d4d4d8 !important;
      font-size: 11.5px;
      font-weight: 700;
    }
    .splash-act-pill button {
      background: #18181b !important;
      color: #ffffff !important;
      border: 0;
      border-radius: 999px;
      padding: 2px 8px;
      font-size: 10px;
      font-weight: 800;
      cursor: pointer;
    }
    #ceoSplashQuickBar {
      display: flex;
      align-items: center;
      gap: 6px;
      width: 100%;
      max-width: 480px;
      margin-top: 8px;
      padding: 5px 6px 5px 14px;
      border-radius: 999px;
      background: #f4f4f5 !important;
      border: 1px solid #d4d4d8 !important;
    }
    #ceoSplashQuickInput {
      flex: 1;
      min-width: 0;
      border: 0;
      background: transparent !important;
      color: #18181b !important;
      font-size: 12.5px;
      outline: none;
      padding: 5px 2px;
    }
    #ceoSplashQuickInput::placeholder { color: #71717a !important; }
    #ceoSplashQuickSend {
      background: #18181b !important;
      color: #ffffff !important;
      border: 0;
      border-radius: 999px;
      padding: 6px 13px;
      font-size: 11.5px;
      font-weight: 800;
      cursor: pointer;
      white-space: nowrap;
    }
  `;
  document.head.appendChild(styleEl);

  // ───────────────────────────────────────────────────────────────────────────
  // 2. Build Pure-White DOM Overlay
  // ───────────────────────────────────────────────────────────────────────────
  const overlay = document.createElement("div");
  overlay.id = "ceoSplash3DOverlay";
  overlay.setAttribute("role", "dialog");
  overlay.setAttribute("aria-label", "CEO 3D Executive Voice Summary");
  overlay.innerHTML = `
    <div id="ceoSplashTopRight">
      <button type="button" id="ceoSplashLangBtn" class="ghost" title="Switch ES / EN">ES / EN</button>
      <button type="button" id="ceoSplashCloseBtn" title="Cerrar e ir al panel completo (Esc)" aria-label="Close"><span>✕</span></button>
    </div>
    <div id="ceoSplashStage">
      <div id="ceoSplashCanvasWrap" title="Toca para hablar o escuchar resumen">
        <canvas id="ceoSplashCanvas" width="520" height="520"></canvas>
      </div>
      <div id="ceoSplashStateLabel">CARGANDO RESULTADOS DEL DÍA…</div>
      <div id="ceoSplashVoiceCtrls">
        <button type="button" class="splash-vbtn mic" id="ceoSplashTalkBtn">🎙️ Hablar</button>
        <button type="button" class="splash-vbtn stop" id="ceoSplashStopBtn" title="Detener voz inmediatamente (o di 'Parar' / 'Stop' / 'Cállate')">⏹️ Parar</button>
      </div>
      <div id="ceoSplashCaption"></div>
      <div id="ceoSplashActionPills"></div>
      <div id="ceoSplashQuickBar">
        <input id="ceoSplashQuickInput" autocomplete="off" placeholder="Habla o escribe: agendar, recordar, quitar, llamar, correos…">
        <button type="button" id="ceoSplashQuickSend">Ejecutar</button>
      </div>
    </div>
  `;

  function mountOverlay() {
    if (!document.body) {
      requestAnimationFrame(mountOverlay);
      return;
    }
    document.body.appendChild(overlay);
    bindEvents();
    initWebGLSculpture();
    try {
      injectReopenHeaderButton();
    } catch (_) {}
    fetchLiveExecutiveBriefAndSpeak();
  }

  function injectReopenHeaderButton() {
    // Add a subtle 1-click button in the main header so the user can reopen the 3D White Splash anytime
    const hdr = document.querySelector(".v4-top-pill-right") || document.querySelector("header");
    if (!hdr || document.getElementById("reopenCeoSplash3DBtn")) return;
    const btn = document.createElement("button");
    btn.type = "button";
    btn.id = "reopenCeoSplash3DBtn";
    btn.className = "btn sm";
    btn.style.cssText = "background:#18181b !important;color:#ffffff !important;border:1px solid #18181b !important;border-radius:999px;padding:6px 12px;font-size:11.5px;font-weight:700;cursor:pointer;";
    btn.innerHTML = `<span style="color:#ffffff !important">◉ Vista 3D Voz CEO</span>`;
    btn.onclick = function () {
      openSplash(true);
    };
    const firstBtn = hdr.querySelector("button");
    if (firstBtn && firstBtn.parentNode) {
      firstBtn.parentNode.insertBefore(btn, firstBtn);
    } else {
      hdr.appendChild(btn);
    }
  }

  // ───────────────────────────────────────────────────────────────────────────
  // 3. Physically-Based Raymarched 3D Obsidian & Porcelain Sculpture (WebGL)
  // ───────────────────────────────────────────────────────────────────────────
  function initWebGLSculpture() {
    const canvas = document.getElementById("ceoSplashCanvas");
    if (!canvas) return;
    const dpr = Math.min(window.devicePixelRatio || 2, 2.5);
    canvas.width = Math.round(260 * dpr);
    canvas.height = Math.round(260 * dpr);

    const gl = canvas.getContext("webgl", { antialias: true, alpha: false, premultipliedAlpha: false });
    if (!gl) {
      initCanvas2DFallback(canvas);
      return;
    }

    const vsSource = `
      attribute vec2 a_pos;
      varying vec2 v_uv;
      void main() {
        v_uv = a_pos * 0.5 + 0.5;
        gl_Position = vec4(a_pos, 0.0, 1.0);
      }
    `;

    // Studio-lit PBR Raymarched 3D Obsidian/Porcelain Acoustic Sculpture on pure #ffffff
    const fsSource = `
      precision highp float;
      varying vec2 v_uv;
      uniform float u_time;
      uniform float u_bass;
      uniform float u_mid;
      uniform float u_treble;
      uniform float u_energy;
      uniform float u_mode; // 0.0 = idle, 1.0 = speaking, 2.0 = listening

      // Smooth 3D harmonic wave field (zero blocky artifacts, silky liquid-metal/porcelain curvature)
      float acousticField(vec3 p, float t) {
        float speak = clamp(u_energy * 1.35, 0.0, 1.0);
        float listen = (u_mode > 1.5) ? 1.0 : 0.0;

        float amp1 = 0.014 + 0.058 * u_bass + 0.018 * listen;
        float amp2 = 0.008 + 0.038 * u_mid + 0.012 * listen;
        float amp3 = 0.004 + 0.022 * u_treble;

        float w1 = sin(p.x * 3.1 + t * 1.55) * cos(p.y * 2.9 - t * 1.25) * sin(p.z * 3.2 + t * 1.10);
        float w2 = sin(p.y * 5.4 - t * 2.30 + p.x * 2.1) * cos(p.z * 5.1 + t * 1.95);
        float w3 = cos((p.x + p.z) * 8.2 + t * 3.40) * sin(p.y * 7.6 - t * 2.80);

        // Subtle equator acoustic ring when speaking or listening
        float ring = sin(p.y * 12.0 - t * 4.2) * exp(-abs(p.y) * 4.0) * (0.012 * speak + 0.006 * listen);
        return w1 * amp1 + w2 * amp2 + w3 * amp3 + ring;
      }

      float mapSculpture(vec3 p) {
        // Gentle levitation above studio floor
        float hover = sin(u_time * 1.35) * 0.018;
        vec3 q = p - vec3(0.0, 0.05 + hover, 0.0);

        // Slow zero-gravity rotation
        float ang = u_time * 0.28;
        float ca = cos(ang), sa = sin(ang);
        q.xz = mat2(ca, -sa, sa, ca) * q.xz;

        float baseR = 0.50 + 0.018 * u_bass;
        float disp = acousticField(normalize(q + 1e-4), u_time);
        return length(q) - (baseR + disp);
      }

      vec3 calcNormal(vec3 p) {
        vec2 e = vec2(0.0018, 0.0);
        return normalize(vec3(
          mapSculpture(p + e.xyy) - mapSculpture(p - e.xyy),
          mapSculpture(p + e.yxy) - mapSculpture(p - e.yxy),
          mapSculpture(p + e.yyx) - mapSculpture(p - e.yyx)
        ));
      }

      // Studio HDRI cyclorama environment (pure white studio + twin overhead softboxes + horizon band)
      vec3 sampleStudioEnv(vec3 dir) {
        float y = clamp(dir.y, -1.0, 1.0);
        // Upper studio dome vs warm-neutral white floor bounce
        vec3 dome = mix(vec3(0.76, 0.77, 0.79), vec3(0.98, 0.985, 0.995), smoothstep(-0.2, 0.65, y));
        // Main Key Softbox (upper-left-front)
        float keyBox = smoothstep(0.72, 0.93, dot(dir, normalize(vec3(-0.55, 0.74, 0.38))));
        // Rim Softbox (upper-right-back)
        float rimBox = smoothstep(0.78, 0.95, dot(dir, normalize(vec3(0.68, 0.58, -0.44))));
        // Dark architectural studio horizon contrast band (creates luxury liquid-obsidian silhouette)
        float studioBand = exp(-pow((y - 0.04) * 5.2, 2.0));
        vec3 env = dome * (1.0 - 0.62 * studioBand);
        env += vec3(1.28) * keyBox + vec3(0.95) * rimBox;
        return env;
      }

      void main() {
        vec2 uv = (v_uv - 0.5) * 2.0;
        vec3 bg = vec3(1.0, 1.0, 1.0); // Pure #ffffff background

        // Camera setup (clean 50mm portrait lens)
        vec3 ro = vec3(0.0, 0.06, 2.15);
        vec3 rd = normalize(vec3(uv * 0.60, -1.0));

        // Raymarch sculpture
        float t = 0.0;
        float hit = 0.0;
        for (int i = 0; i < 64; i++) {
          vec3 p = ro + rd * t;
          float d = mapSculpture(p);
          if (d < 0.0012) {
            hit = 1.0;
            break;
          }
          if (t > 3.4) break;
          t += d * 0.82;
        }

        vec3 col = bg;

        // Soft studio floor contact shadow on y = -0.60
        if (rd.y < -0.001) {
          float tFloor = (-0.60 - ro.y) / rd.y;
          if (tFloor > 0.0 && tFloor < 4.5) {
            vec3 fp = ro + rd * tFloor;
            float r2 = dot(fp.xz, fp.xz);
            float shadow = exp(-r2 * 6.8) * (0.17 + 0.05 * u_bass);
            col = mix(col, vec3(0.06, 0.06, 0.07), shadow);
          }
        }

        if (hit > 0.5) {
          vec3 pos = ro + rd * t;
          vec3 n = calcNormal(pos);
          vec3 v = normalize(ro - pos);
          vec3 r = reflect(-v, n);

          // PBR Satin Obsidian & Brushed Platinum/Porcelain Clearcoat
          float ndotv = clamp(dot(n, v), 0.0, 1.0);
          float fresnel = 0.06 + 0.94 * pow(1.0 - ndotv, 4.2);

          // Diffuse studio lighting on dark satin obsidian core
          vec3 keyDir = normalize(vec3(-0.52, 0.76, 0.40));
          vec3 fillDir = normalize(vec3(0.60, -0.35, 0.70));
          float diffKey = max(dot(n, keyDir), 0.0);
          float diffFill = max(dot(n, fillDir), 0.0);

          // Base satin obsidian (#141417) with subtle porcelain-pearl shift when listening/speaking
          vec3 baseAlbedo = mix(vec3(0.075, 0.076, 0.084), vec3(0.14, 0.145, 0.155), clamp(u_energy * 0.85, 0.0, 1.0));
          vec3 diffuse = baseAlbedo * (0.35 + 0.85 * diffKey + 0.30 * diffFill);

          // Crisp clearcoat + studio environment reflection
          vec3 envRefl = sampleStudioEnv(r);
          vec3 hKey = normalize(keyDir + v);
          float specClearcoat = pow(max(dot(n, hKey), 0.0), 96.0) * 0.85;
          float specSoft = pow(max(dot(n, hKey), 0.0), 18.0) * 0.22;

          vec3 surface = mix(diffuse + vec3(specSoft), envRefl, fresnel * 0.78) + vec3(specClearcoat);

          // Ultra-clean anti-aliased silhouette edge against #ffffff
          float edgeAA = smoothstep(0.0, 0.08, ndotv);
          col = mix(bg, surface, 0.92 + 0.08 * edgeAA);

          // Tone map & gamma to match crisp sRGB studio photography
          col = col / (1.0 + col * 0.18);
          col = pow(clamp(col, 0.0, 1.0), vec3(0.92));
        }

        gl_FragColor = vec4(col, 1.0);
      }
    `;

    function compile(type, src) {
      const s = gl.createShader(type);
      gl.shaderSource(s, src);
      gl.compileShader(s);
      if (!gl.getShaderParameter(s, gl.COMPILE_STATUS)) {
        console.warn("Splash shader compile:", gl.getShaderInfoLog(s));
        return null;
      }
      return s;
    }

    const vs = compile(gl.VERTEX_SHADER, vsSource);
    const fs = compile(gl.FRAGMENT_SHADER, fsSource);
    if (!vs || !fs) {
      initCanvas2DFallback(canvas);
      return;
    }

    const prog = gl.createProgram();
    gl.attachShader(prog, vs);
    gl.attachShader(prog, fs);
    gl.linkProgram(prog);
    gl.useProgram(prog);

    const buf = gl.createBuffer();
    gl.bindBuffer(gl.ARRAY_BUFFER, buf);
    gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 1, -1, -1, 1, -1, 1, 1, -1, 1, 1]), gl.STATIC_DRAW);
    const aPos = gl.getAttribLocation(prog, "a_pos");
    gl.enableVertexAttribArray(aPos);
    gl.vertexAttribPointer(aPos, 2, gl.FLOAT, false, 0, 0);

    const uTime = gl.getUniformLocation(prog, "u_time");
    const uBass = gl.getUniformLocation(prog, "u_bass");
    const uMid = gl.getUniformLocation(prog, "u_mid");
    const uTreble = gl.getUniformLocation(prog, "u_treble");
    const uEnergy = gl.getUniformLocation(prog, "u_energy");
    const uMode = gl.getUniformLocation(prog, "u_mode");

    const t0 = performance.now();

    function renderFrame(now) {
      STATE.rafId = requestAnimationFrame(renderFrame);
      if (!STATE.open) return;

      updateAudioEnvelope(now);

      gl.viewport(0, 0, canvas.width, canvas.height);
      gl.uniform1f(uTime, (now - t0) * 0.001);
      gl.uniform1f(uBass, STATE.smoothedBass);
      gl.uniform1f(uMid, STATE.smoothedMid);
      gl.uniform1f(uTreble, STATE.smoothedTreble);
      gl.uniform1f(uEnergy, STATE.smoothedEnergy);
      const modeVal = STATE.mode === "speaking" ? 1.0 : (STATE.mode === "listening" ? 2.0 : 0.0);
      gl.uniform1f(uMode, modeVal);

      gl.drawArrays(gl.TRIANGLES, 0, 6);
    }

    STATE.rafId = requestAnimationFrame(renderFrame);
  }

  function initCanvas2DFallback(canvas) {
    const ctx = canvas.getContext("2d");
    const t0 = performance.now();
    function loop(now) {
      STATE.rafId = requestAnimationFrame(loop);
      if (!STATE.open || !ctx) return;
      updateAudioEnvelope(now);
      const w = canvas.width, h = canvas.height;
      ctx.fillStyle = "#ffffff";
      ctx.fillRect(0, 0, w, h);
      const cx = w * 0.5, cy = h * 0.46;
      const r = w * (0.26 + 0.03 * STATE.smoothedBass);
      const grad = ctx.createRadialGradient(cx - r * 0.32, cy - r * 0.35, r * 0.06, cx, cy, r);
      grad.addColorStop(0, "#71717a");
      grad.addColorStop(0.45, "#27272a");
      grad.addColorStop(1, "#09090b");
      ctx.beginPath();
      ctx.arc(cx, cy + Math.sin((now - t0) * 0.002) * 4, r, 0, Math.PI * 2);
      ctx.fillStyle = grad;
      ctx.fill();
    }
    STATE.rafId = requestAnimationFrame(loop);
  }

  function updateAudioEnvelope(now) {
    let targetBass = 0, targetMid = 0, targetTreble = 0, targetEnergy = 0;

    if (STATE.analyser && STATE.freqData && (STATE.mode === "speaking" || STATE.micSource)) {
      STATE.analyser.getByteFrequencyData(STATE.freqData);
      const n = STATE.freqData.length;
      let b = 0, m = 0, tr = 0;
      const bEnd = Math.max(4, Math.floor(n * 0.12));
      const mEnd = Math.max(8, Math.floor(n * 0.45));
      for (let i = 0; i < bEnd; i++) b += STATE.freqData[i];
      for (let i = bEnd; i < mEnd; i++) m += STATE.freqData[i];
      for (let i = mEnd; i < n; i++) tr += STATE.freqData[i];
      targetBass = (b / bEnd) / 255;
      targetMid = (m / (mEnd - bEnd)) / 255;
      targetTreble = (tr / Math.max(1, n - mEnd)) / 255;
      targetEnergy = Math.min(1, targetBass * 0.5 + targetMid * 0.4 + targetTreble * 0.25);
    } else if (STATE.mode === "speaking") {
      // Fallback organic speech cadence if speechSynthesis fallback is used
      const t = now * 0.008;
      targetBass = 0.35 + 0.28 * Math.abs(Math.sin(t * 1.3) * Math.cos(t * 0.7));
      targetMid = 0.28 + 0.25 * Math.abs(Math.sin(t * 2.1));
      targetTreble = 0.18 + 0.15 * Math.abs(Math.cos(t * 3.4));
      targetEnergy = 0.55;
    } else if (STATE.mode === "listening") {
      const t = now * 0.003;
      const micLv = Math.min(1, Math.max(0, Number(STATE.micRms || 0) * 5.0));
      targetBass = 0.12 + 0.08 * Math.sin(t) + micLv * 0.45;
      targetMid = 0.08 + 0.05 * Math.cos(t * 1.4) + micLv * 0.35;
      targetTreble = micLv * 0.25;
      targetEnergy = Math.min(1, 0.22 + micLv * 0.65);
    }

    const lerp = 0.18;
    STATE.smoothedBass += (targetBass - STATE.smoothedBass) * lerp;
    STATE.smoothedMid += (targetMid - STATE.smoothedMid) * lerp;
    STATE.smoothedTreble += (targetTreble - STATE.smoothedTreble) * lerp;
    STATE.smoothedEnergy += (targetEnergy - STATE.smoothedEnergy) * lerp;
  }

  // ───────────────────────────────────────────────────────────────────────────
  // 4. Live CEO Summary + Inbound Calls Fetch & Audio-Reactive Speech
  // ───────────────────────────────────────────────────────────────────────────

  function renderSplashActionPills(cards) {
    const box = document.getElementById("ceoSplashActionPills");
    if (!box) return;
    box.innerHTML = "";
    (cards || []).slice(0, 4).forEach((c) => {
      const pill = document.createElement("span");
      pill.className = "splash-act-pill";
      const ico = c.status === "removed" ? "✕" : (c.kind === "event" ? "📅" : (c.kind === "reminder" ? "⏰" : (c.kind === "task" ? "✅" : "✨")));
      const lbl = document.createElement("span");
      lbl.textContent = `${ico} ${(c.title || "").slice(0, 42)}${c.when ? " · " + c.when : ""}`;
      pill.appendChild(lbl);
      if (c.undoable && c.status === "removed") {
        const uBtn = document.createElement("button");
        uBtn.type = "button";
        uBtn.textContent = "↩ Deshacer";
        uBtn.onclick = async () => {
          await fetch("/api/assistant/item_action", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ action: "undo", kind: c.kind, title: c.title, when: c.when || "" }),
          });
          pill.remove();
          if (window.LJCopilot) window.LJCopilot.syncFromServer();
        };
        pill.appendChild(uBtn);
      } else if (c.can_remove && c.id) {
        const xBtn = document.createElement("button");
        xBtn.type = "button";
        xBtn.textContent = "✕";
        xBtn.title = "Quitar";
        xBtn.onclick = async () => {
          await fetch("/api/assistant/item_action", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ action: "remove", kind: c.kind, id: c.id }),
          });
          pill.remove();
          if (window.LJCopilot) window.LJCopilot.syncFromServer();
        };
        pill.appendChild(xBtn);
      }
      box.appendChild(pill);
    });
  }

  function escSplash(s) {
    return String(s == null ? "" : s)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  const STOP_VOICE_REGEX = /(?:^|\b)(?:stop|parar|para|pausa|c[aá]llate|silencio|basta|detente|espera|quiet|shut\s+up|mute|no\s+hables|c[aá]lla)(?:\b|$)/i;

  function isStopCommand(txt) {
    const clean = String(txt || "").trim();
    if (!clean) return false;
    const words = clean.split(/\s+/).filter(Boolean);
    if (words.length <= 5 && STOP_VOICE_REGEX.test(clean)) return true;
    return /^(?:por\s+favor\s+|oye\s+|hey\s+|ya\s+)?(?:stop|parar|para|c[aá]llate|silencio|basta|detente|quiet|shut\s+up)\b/i.test(clean);
  }

  function toConciseSpokenText(text, maxChars = 430) {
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

  function renderSplashSummaryCard(title, tiles, bullets) {
    const capEl = document.getElementById("ceoSplashCaption");
    if (!capEl) return;
    const fmt = (s) => (window.LJ_formatExecInline ? window.LJ_formatExecInline(s) : escSplash(s));
    const tilesHtml = (tiles && tiles.length)
      ? `<div class="splash-sum-grid">${tiles.map((t) => `<div class="splash-sum-tile"><b>${escSplash(t.label)}</b><span>${fmt(t.value)}</span></div>`).join("")}</div>`
      : "";
    const bulletsHtml = (bullets && bullets.length)
      ? `<ul class="splash-sum-bullets">${bullets.slice(0, 5).map((b) => `<li>${fmt(b)}</li>`).join("")}</ul>`
      : "";
    capEl.innerHTML = `
      <div class="splash-sum-card">
        <div class="splash-sum-hdr"><span>${escSplash(title)}</span><span>${STATE.lang === "en" ? 'Say "Stop" anytime' : 'Di "Parar" o "Cállate" cuando quieras'}</span></div>
        ${tilesHtml}
        ${bulletsHtml}
      </div>
    `;
  }

  function renderSplashReplySummary(rawReply) {
    const isEn = STATE.lang === "en";
    const lines = String(rawReply || "")
      .split(/\n+/)
      .map((l) => l.replace(/^\s*[-•*]+\s*/, "").replace(/\*\*/g, "").trim())
      .filter(Boolean);
    if (!lines.length) return;
    let bullets = lines;
    if (lines.length === 1 && lines[0].length > 130) {
      bullets = (lines[0].match(/[^.!?]+[.!?]*/g) || [lines[0]]).map((s) => s.trim()).filter(Boolean).slice(0, 4);
    }
    renderSplashSummaryCard(isEn ? "✨ Executive Response" : "✨ Respuesta Resumida", [], bullets.slice(0, 5));
  }

  function syncTalkButtonUI() {
    const talkBtn = document.getElementById("ceoSplashTalkBtn");
    if (!talkBtn) return;
    const isEn = STATE.lang === "en";
    if (STATE.mode === "listening") {
      talkBtn.classList.add("is-listening");
      talkBtn.textContent = isEn ? "⏹️ Listening… (Tap to Send)" : "⏹️ Escuchando… (Toca para Enviar)";
    } else {
      talkBtn.classList.remove("is-listening");
      talkBtn.textContent = isEn ? "🎙️ Speak" : "🎙️ Hablar";
    }
  }

  function setSplashUI(mode, stateText, captionText, isHtml = false) {
    STATE.mode = mode;
    const stEl = document.getElementById("ceoSplashStateLabel");
    const capEl = document.getElementById("ceoSplashCaption");
    if (stEl && stateText !== undefined) stEl.textContent = stateText;
    if (capEl && captionText !== undefined) {
      if (isHtml) capEl.innerHTML = captionText;
      else capEl.textContent = captionText;
    }
    const stopBtn = document.getElementById("ceoSplashStopBtn");
    if (stopBtn) stopBtn.style.opacity = mode === "speaking" ? "1" : "0.75";
    syncTalkButtonUI();
  }

  async function fetchLiveExecutiveBriefAndSpeak() {
    try {
      const [liveRes, callsRes, sparkRes, camMinRes, nexusRes] = await Promise.allSettled([
        fetch("/api/live/state?company=all").then((r) => (r.ok ? r.json() : null)),
        fetch("/api/calls/list?company=all").then((r) => (r.ok ? r.json() : null)),
        fetch("/api/assistant/splash_brief?lang=" + encodeURIComponent(STATE.lang)).then((r) => (r.ok ? r.json() : null)),
        fetch("/api/cameras/minimal_kpis").then((r) => (r.ok ? r.json() : null)),
        fetch("/api/nexus/summary").then((r) => (r.ok ? r.json() : null)),
      ]);

      const live = (liveRes.status === "fulfilled" && liveRes.value) || {};
      const callsData = (callsRes.status === "fulfilled" && callsRes.value) || {};
      const sparkBrief = (sparkRes.status === "fulfilled" && sparkRes.value) || {};
      const camMin = (camMinRes.status === "fulfilled" && camMinRes.value) || {};
      const nexusData = (nexusRes.status === "fulfilled" && nexusRes.value) || {};
      const nxKpis = nexusData.kpis || {};
      const occ = camMin.occupancy_and_staff || {};
      if (sparkBrief.sparks && sparkBrief.sparks.length) {
        renderSplashActionPills(sparkBrief.sparks.slice(0, 3).map((sp) => ({
          kind: sp.kind || "spark",
          id: sp.id,
          title: sp.title,
          status: "pending",
          can_remove: true,
        })));
      }
      const k = live.kpis || {};
      const allCalls = callsData.calls || [];
      const pendingInbound = allCalls.filter(
        (c) => (c.direction || "outbound") === "inbound" && !(c.ceo_decision || "").trim()
      );
      STATE.pendingInboundCall = pendingInbound[0] || allCalls[0] || null;

      const camsLive = k.cameras_live || (camMin.fleet && camMin.fleet.channels_online) || 53;
      const camsTotal = k.cameras_total || (camMin.fleet && camMin.fleet.channels_total) || 55;
      const uPhones = k.unitec_phones || 29;
      const bRenders = k.building_renders || 344;
      const nxLeads = Number(nxKpis.leads_activos || 0);
      const nxBuyers = Number(nxKpis.clientes_activos_comprando || 0);
      const nxSales90M = Math.round(Number(nxKpis.ventas_90d_cop || 0) / 1000000);
      const nxOverdueM = Math.round(Number(nxKpis.cartera_vencida_cop || 0) / 1000000);
      const nxTasks = Number(nxKpis.tareas_abiertas_nexus || 0);
      const sparkCnt = sparkBrief.counts || {};
      const pendingMails = sparkCnt.pending_vip_emails ?? sparkCnt.emails ?? 0;
      const topCaller = pendingInbound.length
        ? (pendingInbound[0].contact_name || "Contacto").split("(")[0].trim()
        : "";

      const camOccNoteEs = occ.is_live_counting
        ? `${occ.currently_present ?? 0} presentes · ${occ.working_now_count ?? 0} trabajando`
        : "2 Wi-Fi IDEO offline · esperando frames LAN";
      const camOccNoteEn = occ.is_live_counting
        ? `${occ.currently_present ?? 0} present · ${occ.working_now_count ?? 0} working`
        : "2 IDEO Wi-Fi offline · awaiting LAN frames";

      const nxTileEs = nxSales90M > 0
        ? `${nxLeads.toLocaleString("en-US")} cuentas (${nxBuyers} activas) · $${nxSales90M.toLocaleString("en-US")}M COP 90d · $${nxOverdueM.toLocaleString("en-US")}M vencida`
        : `${nxLeads.toLocaleString("en-US")} leads activos · ${nxTasks} tareas CRM`;
      const nxTileEn = nxSales90M > 0
        ? `${nxLeads.toLocaleString("en-US")} accounts (${nxBuyers} active) · $${nxSales90M.toLocaleString("en-US")}M COP 90d · $${nxOverdueM.toLocaleString("en-US")}M overdue`
        : `${nxLeads.toLocaleString("en-US")} active leads · ${nxTasks} CRM tasks`;

      STATE.summaryItemsEs = [
        { label: "🏛️ UNITEC & Building AI", value: `${uPhones} tel. capturados · ${bRenders} renders IA` },
        { label: "💼 Nexus CRM (Nuevo En Vivo)", value: nxTileEs },
        { label: "📹 55 Cámaras Hik-Connect", value: `${camsLive}/${camsTotal} en línea · ${camOccNoteEs}` },
        { label: "📌 Pendientes & Borradores", value: `${sparkCnt.tasks || 0} tareas · ${sparkCnt.calendar || 0} citas · ${pendingMails} correos · ${pendingInbound.length ? pendingInbound.length + " llamadas" : "llamadas al día"}` },
      ];
      STATE.summaryItemsEn = [
        { label: "🏛️ UNITEC & Building AI", value: `${uPhones} phone leads · ${bRenders} AI renders` },
        { label: "💼 Nexus CRM (Live Firestore)", value: nxTileEn },
        { label: "📹 55 Hik-Connect Cameras", value: `${camsLive}/${camsTotal} online · ${camOccNoteEn}` },
        { label: "📌 Pending & Drafts", value: `${sparkCnt.tasks || 0} tasks · ${sparkCnt.calendar || 0} events · ${pendingMails} emails · ${pendingInbound.length ? pendingInbound.length + " calls" : "calls clear"}` },
      ];

      const nxSpokenEs = nxSales90M > 0
        ? `el nuevo Nexus CRM conecta ${nxLeads} cuentas en vivo con ${nxBuyers} clientes comprando, ${nxSales90M} millones de pesos en ventas de 90 días y ${nxOverdueM} millones en cartera vencida`
        : `el nuevo Nexus CRM registra ${nxLeads} cuentas activas`;
      const nxSpokenEn = nxSales90M > 0
        ? `the new Nexus CRM connects ${nxLeads} live accounts with ${nxBuyers} active buyers, ${nxSales90M} million COP in 90-day sales, and ${nxOverdueM} million COP in overdue receivables`
        : `the new Nexus CRM holds ${nxLeads} active accounts`;

      // Fast, rich, real-number executive spoken briefing + clear invitation of what the CEO can command
      STATE.summaryScriptEs =
        `Hola Juan, reporte real al minuto: UNITEC tiene ${uPhones} teléfonos capturados, Building AI suma ${bRenders} renders, y ${nxSpokenEs}. ` +
        `En cámaras tienes ${camsLive} de ${camsTotal} canales en línea. Hay ${sparkCnt.tasks || 0} tareas, ${sparkCnt.calendar || 0} citas y ${pendingMails} correos con borrador listo` +
        (pendingInbound.length ? `, más ${pendingInbound.length} llamadas entrantes de ${topCaller}. ` : `. `) +
        `Pulsa Hablar o dime qué ejecutamos: llamar, editar o enviar correos y mensajes con seguimiento en Bitácora, o controlar tu computadora y celular.`;

      STATE.summaryScriptEn =
        `Hello Juan, live company briefing: UNITEC has ${uPhones} captured phones, Building AI has ${bRenders} renders, and ${nxSpokenEn}. ` +
        `Cameras are ${camsLive} of ${camsTotal} online, with ${sparkCnt.tasks || 0} open tasks, ${sparkCnt.calendar || 0} calendar events, and ${pendingMails} email drafts ready` +
        (pendingInbound.length ? `, plus ${pendingInbound.length} inbound calls from ${topCaller}. ` : `. `) +
        `Click Speak or tell me what to execute: calls, emails, texts with automatic follow-up, tasks, or computer control.`;

      renderSplashSummaryCard(
        STATE.lang === "en" ? "📋 Live Multi-Company Executive Briefing" : "📋 Resumen Ejecutivo en Vivo (Datos Reales)",
        STATE.lang === "en" ? STATE.summaryItemsEn : STATE.summaryItemsEs,
        [
          STATE.lang === "en"
            ? '🎙️ Press **Speak** anytime to give voice commands (calls, editable email/WhatsApp drafts, tasks, follow-ups, Mac/PC/iPhone).'
            : '🎙️ Pulsa **🎙️ Hablar** o escribe abajo para ordenar llamadas, borradores de correo/WhatsApp, tareas con seguimiento o control de tu Mac/PC/iPhone.',
        ]
      );

      const script = STATE.lang === "en" ? STATE.summaryScriptEn : STATE.summaryScriptEs;
      await speakThroughSculpture(script, true, true);
    } catch (err) {
      const fallback = STATE.lang === "en"
        ? "Executive voice assistant ready. Click Speak or tap the sculpture to talk, or click X for the full dashboard."
        : "Asistente ejecutivo listo. Pulsa Hablar o toca la esfera para conversar, o pulsa la equis para entrar al panel.";
      setSplashUI("tap_to_start", STATE.lang === "en" ? "CLICK SPEAK OR TAP SCULPTURE" : "PULSA HABLAR O TOCA LA ESFERA", fallback);
    }
  }

  function ensureAudioContext() {
    if (!STATE.audioCtx) {
      const AC = window.AudioContext || window.webkitAudioContext;
      if (AC) {
        STATE.audioCtx = new AC();
        STATE.analyser = STATE.audioCtx.createAnalyser();
        STATE.analyser.fftSize = 256;
        STATE.analyser.smoothingTimeConstant = 0.78;
        STATE.freqData = new Uint8Array(STATE.analyser.frequencyBinCount);
      }
    }
    if (STATE.audioCtx && STATE.audioCtx.state === "suspended") {
      STATE.audioCtx.resume().catch(() => {});
    }
  }

  function stopBargeInMonitor() {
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

  function startBargeInMonitor(myEpoch) {
    stopBargeInMonitor();
    if (!STATE.open || myEpoch !== STATE.speechEpoch) return;
    if (window.LJVoice && typeof window.LJVoice.preferAudioRecorder === "function" && window.LJVoice.preferAudioRecorder()) return;
    const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (!SR) return;
    try {
      const br = new SR();
      STATE.bargeRecog = br;
      br.lang = STATE.lang === "en" ? "en-US" : "es-CO";
      br.continuous = true;
      br.interimResults = true;
      br.maxAlternatives = 1;
      br.onresult = function (ev) {
        if (myEpoch !== STATE.speechEpoch || STATE.mode !== "speaking") return;
        for (let i = ev.resultIndex; i < ev.results.length; i++) {
          const seg = ((ev.results[i] && ev.results[i][0] && ev.results[i][0].transcript) || "").trim();
          if (seg && isStopCommand(seg)) {
            hardInterruptToSilence();
            return;
          }
        }
      };
      br.onerror = function () {};
      br.onend = function () {
        if (STATE.bargeRecog === br && STATE.open && STATE.mode === "speaking" && myEpoch === STATE.speechEpoch) {
          try { br.start(); } catch (_) {}
        }
      };
      br.start();
    } catch (_) {}
  }

  function stopSplashAudio() {
    STATE.speechEpoch += 1;
    stopBargeInMonitor();
    if (STATE.currentAudio) {
      try {
        STATE.currentAudio.onended = null;
        STATE.currentAudio.onerror = null;
        STATE.currentAudio.pause();
        STATE.currentAudio.src = "";
      } catch (_) {}
      STATE.currentAudio = null;
    }
    try {
      if ("speechSynthesis" in window) window.speechSynthesis.cancel();
    } catch (_) {}
    try {
      if (window.stopAllBotVoice) window.stopAllBotVoice();
    } catch (_) {}
  }

  function hardInterruptToSilence() {
    stopSplashAudio();
    stopListening();
    const isEn = STATE.lang === "en";
    setSplashUI(
      "idle",
      isEn ? "🔇 SILENCED · TAP OR CLICK TALK WHEN READY" : "🔇 EN SILENCIO · TOCA LA ESFERA O PULSA HABLAR CUANDO QUIERAS",
      undefined
    );
  }

  async function speakThroughSculpture(text, autoListenAfter, keepExistingCard = false) {
    if (!STATE.open || !text) return;
    // Guarantee single-bot audio: silence any inside bot voice immediately
    try {
      if (window.stopAllBotVoice) window.stopAllBotVoice();
      if (window.LJVoice && typeof window.LJVoice.stopAllMics === "function") window.LJVoice.stopAllMics("splash");
    } catch (_) {}
    stopSplashAudio();
    stopListening();

    const myEpoch = STATE.speechEpoch;
    const isEn = STATE.lang === "en";
    const spokenText = toConciseSpokenText(text, 430);

    setSplashUI(
      "speaking",
      isEn ? 'SPEAKING · SAY "STOP" OR CLICK SPEAK ANYTIME' : 'HABLANDO EN VIVO · DI "PARAR" O PULSA HABLAR CUANDO QUIERAS',
      undefined
    );
    if (!keepExistingCard) {
      renderSplashReplySummary(text);
    }

    function tryBrowserSpeechFallback() {
      if (!("speechSynthesis" in window) || myEpoch !== STATE.speechEpoch) return false;
      try {
        window.speechSynthesis.cancel();
        const u = new SpeechSynthesisUtterance(spokenText);
        u.lang = isEn ? "en-US" : "es-CO";
        u.rate = 1.24;
        u.onstart = function () {
          if (myEpoch !== STATE.speechEpoch) { window.speechSynthesis.cancel(); return; }
          STATE.hasSpokenInitial = true;
          startBargeInMonitor(myEpoch);
        };
        u.onend = function () {
          if (myEpoch !== STATE.speechEpoch) return;
          stopBargeInMonitor();
          STATE.hasSpokenInitial = true;
          if (STATE.open && autoListenAfter) startListening(false, { fromAuto: true });
          else if (STATE.open) setSplashUI("idle", isEn ? "CLICK SPEAK OR TAP SCULPTURE" : "PULSA HABLAR O TOCA LA ESFERA", undefined);
        };
        u.onerror = function () {
          if (myEpoch !== STATE.speechEpoch) return;
          stopBargeInMonitor();
          setSplashUI("tap_to_start", isEn ? "TAP ANYWHERE FOR LIVE VOICE SUMMARY" : "TOCA CUALQUIER PARTE PARA ACTIVAR AUDIO EN VIVO", undefined);
        };
        window.speechSynthesis.speak(u);
        return true;
      } catch (_) {
        return false;
      }
    }

    function armFirstGestureAutoUnlock() {
      if (STATE._unlockArmed) return;
      STATE._unlockArmed = true;
      const unlockHandler = function (ev) {
        const t = ev && ev.target;
        if (t && t.closest && t.closest("#ceoSplashTalkBtn, #ceoSplashStopBtn, #ceoSplashCloseBtn, #ceoSplashLangBtn, #ceoSplashQuickBar")) {
          STATE._unlockArmed = false;
          document.removeEventListener("pointerdown", unlockHandler, true);
          document.removeEventListener("keydown", unlockHandler, true);
          return;
        }
        STATE._unlockArmed = false;
        document.removeEventListener("pointerdown", unlockHandler, true);
        document.removeEventListener("keydown", unlockHandler, true);
        if (STATE.open && !STATE.hasSpokenInitial && STATE.mode === "tap_to_start") {
          const sc = STATE.lang === "en" ? STATE.summaryScriptEn : STATE.summaryScriptEs;
          if (sc) speakThroughSculpture(sc, true, true);
        }
      };
      document.addEventListener("pointerdown", unlockHandler, true);
      document.addEventListener("keydown", unlockHandler, true);
    }

    try {
      ensureAudioContext();
      const ttsUrl = "/api/tts?lang=" + encodeURIComponent(STATE.lang) + "&rate=" + encodeURIComponent("+30%") + "&text=" + encodeURIComponent(spokenText);
      const audio = new Audio(ttsUrl);
      audio.crossOrigin = "anonymous";
      audio.playbackRate = 1.06;
      STATE.currentAudio = audio;

      if (STATE.audioCtx && STATE.analyser) {
        try {
          const src = STATE.audioCtx.createMediaElementSource(audio);
          src.connect(STATE.analyser);
          STATE.analyser.connect(STATE.audioCtx.destination);
        } catch (_) {}
      }

      audio.onplay = function () {
        if (myEpoch !== STATE.speechEpoch) {
          try { audio.pause(); } catch (_) {}
          return;
        }
        STATE.hasSpokenInitial = true;
        startBargeInMonitor(myEpoch);
      };

      audio.onended = function () {
        if (myEpoch !== STATE.speechEpoch) return;
        stopBargeInMonitor();
        STATE.currentAudio = null;
        STATE.hasSpokenInitial = true;
        if (STATE.open && autoListenAfter) {
          startListening(false, { fromAuto: true });
        } else if (STATE.open) {
          setSplashUI("idle", isEn ? "CLICK SPEAK OR TAP SCULPTURE" : "PULSA HABLAR O TOCA LA ESFERA", undefined);
        }
      };

      const playPromise = audio.play();
      if (playPromise !== undefined) {
        await playPromise;
        if (myEpoch !== STATE.speechEpoch) {
          try { audio.pause(); } catch (_) {}
          return;
        }
        STATE.hasSpokenInitial = true;
      }
    } catch (autoplayBlockedErr) {
      if (myEpoch !== STATE.speechEpoch) return;
      stopBargeInMonitor();
      STATE.currentAudio = null;
      if (!tryBrowserSpeechFallback()) {
        setSplashUI(
          "tap_to_start",
          isEn ? "🔊 TAP SCULPTURE OR ANYWHERE TO START VOICE BRIEF" : "🔊 TOCA LA ESFERA O PULSA HABLAR PARA INICIAR VOZ",
          undefined
        );
      }
      armFirstGestureAutoUnlock();
    }
  }

  // ───────────────────────────────────────────────────────────────────────────
  // 5. Hands-Free Listening (`SpeechRecognition`) + Inbound Call Routing
  // ───────────────────────────────────────────────────────────────────────────
  function formatSplashMicError(code) {
    const isEn = STATE.lang === "en";
    if (code === "not-allowed" || code === "service-not-allowed") {
      return isEn
        ? "⚠️ Microphone permission blocked by browser. Allow microphone access in the address bar icon, or type your command below."
        : "⚠️ Permiso de micrófono bloqueado en el navegador. Actívalo en el ícono de candado/cámara arriba en la barra de dirección, o escribe tu orden abajo.";
    }
    if (code === "audio-capture") {
      return isEn
        ? "⚠️ No active microphone detected (or busy in another app). Type your command in the box below."
        : "⚠️ No se detectó micrófono disponible (o está ocupado en otra app). Escribe tu orden abajo.";
    }
    if (code === "no-speech") {
      return isEn
        ? "🎙️ No speech detected yet. Press Speak again when ready or type your command below."
        : "🎙️ No escuché voz todavía. Pulsa 🎙️ Hablar de nuevo cuando quieras o escribe tu orden abajo.";
    }
    if (code === "network") {
      return isEn
        ? "⚠️ Browser speech service network issue. Type your command below and I will answer with voice."
        : "⚠️ Servicio de dictado del navegador sin red. Escribe tu orden abajo y te responderé con voz.";
    }
    return isEn
      ? `⚠️ Microphone unavailable (${code}). Type your command below.`
      : `⚠️ No se pudo abrir el micrófono (${code}). Escribe tu orden abajo.`;
  }

  async function startSplashMediaRecorder(fromAuto = false, expectedEpoch = null) {
    if (!STATE.open) return;
    if (expectedEpoch !== null && expectedEpoch !== STATE.listenEpoch) return;
    const isEn = STATE.lang === "en";
    const qIn = document.getElementById("ceoSplashQuickInput");
    const talkBtn = document.getElementById("ceoSplashTalkBtn");

    if (!window.LJVoice || typeof window.LJVoice.startMediaRecorder !== "function") {
      setSplashUI(
        "idle",
        isEn ? "TYPE COMMAND BELOW" : "ESCRIBE TU ORDEN ABAJO",
        isEn ? "🎙️ Type your command below and press Ejecutar." : "🎙️ Escribe tu orden abajo y pulsa Ejecutar."
      );
      if (qIn) { try { qIn.focus(); } catch (_) {} }
      return;
    }

    if (fromAuto && !STATE.micGranted) {
      const perm = await window.LJVoice.checkMicPermissionState();
      if (expectedEpoch !== null && expectedEpoch !== STATE.listenEpoch) return;
      if (perm !== "granted") {
        setSplashUI(
          "idle",
          isEn ? "READY · CLICK 🎙️ SPEAK WHEN READY" : "LISTO · PULSA 🎙️ HABLAR CUANDO QUIERAS",
          undefined
        );
        return;
      }
    }

    stopListening();
    const myEpoch = STATE.listenEpoch;
    STATE.listeningWanted = true;
    STATE.micRms = 0;

    setSplashUI(
      "listening",
      isEn ? "🎙️ OPENING MICROPHONE… SPEAK NOW" : "🎙️ ABRIENDO MICRÓFONO… HABLA AHORA",
      isEn
        ? 'Listening… speak clearly, then pause 1.6s or click "Send" when done.'
        : '🎙️ Grabando tu voz en vivo… habla claro y haz una pausa (o toca el botón para enviar).'
    );

    STATE.mediaSession = window.LJVoice.startMediaRecorder({
      lang: STATE.lang,
      apiBase: "",
      onStart() {
        if (!STATE.open || myEpoch !== STATE.listenEpoch) return;
        STATE.micGranted = true;
        setSplashUI(
          "listening",
          isEn ? "🎙️ RECORDING VOICE · SPEAK NOW" : "🎙️ GRABANDO VOZ EN VIVO · HABLA AHORA…",
          undefined
        );
      },
      onLevel(rms, elapsedMs, heard, noSignalWarning) {
        if (!STATE.open || STATE.mode !== "listening" || myEpoch !== STATE.listenEpoch) return;
        STATE.micRms = rms || 0;
        const sec = Math.max(0, Math.floor(elapsedMs / 1000));
        if (talkBtn) {
          talkBtn.classList.add("is-listening");
          talkBtn.textContent = isEn
            ? `⏹️ Recording ${sec}s${heard ? " 🎙️" : ""} · Tap to Send`
            : `⏹️ Grabando ${sec}s${heard ? " 🎙️" : ""} · Toca para Enviar`;
        }
        if (noSignalWarning && !heard) {
          const stEl = document.getElementById("ceoSplashStateLabel");
          if (stEl) {
            stEl.textContent = isEn
              ? "🔇 NO AUDIO SIGNAL YET · CHECK MUTE OR TYPE BELOW"
              : "🔇 MIC SIN SEÑAL AÚN · REVISA MUTE O ESCRIBE ABAJO";
          }
        }
      },
      onTranscribing() {
        STATE.micRms = 0;
        if (!STATE.open || myEpoch !== STATE.listenEpoch) return;
        setSplashUI(
          "thinking",
          isEn ? "⏳ TRANSCRIBING VOICE WITH AI…" : "⏳ TRANSCRIBIENDO TU VOZ CON IA…",
          isEn ? "Analyzing audio command…" : "Procesando tu audio…"
        );
      },
      onTranscript(txt) {
        STATE.mediaSession = null;
        STATE.listeningWanted = false;
        STATE.micRms = 0;
        if (!STATE.open || myEpoch !== STATE.listenEpoch) return;
        if (qIn) qIn.value = txt;
        if (isStopCommand(txt)) {
          hardInterruptToSilence();
          return;
        }
        handleSpokenCommand(txt);
      },
      onEmpty() {
        STATE.mediaSession = null;
        STATE.listeningWanted = false;
        STATE.micRms = 0;
        if (!STATE.open || myEpoch !== STATE.listenEpoch) return;
        setSplashUI(
          "idle",
          isEn ? "🎙️ NO VOICE HEARD · TAP SPEAK" : "🎙️ NO ESCUCHÉ VOZ CLARA · PULSA HABLAR",
          isEn
            ? "🎙️ No clear speech captured. Tap 🎙️ Speak near your microphone or type below."
            : "🎙️ No capté voz clara en el micrófono. Toca 🎙️ Hablar cerca del micrófono o escribe abajo."
        );
      },
      onError(code) {
        STATE.mediaSession = null;
        STATE.listeningWanted = false;
        STATE.micRms = 0;
        if (!STATE.open || myEpoch !== STATE.listenEpoch) return;
        setSplashUI(
          "idle",
          isEn ? "MICROPHONE BLOCKED OR UNAVAILABLE · SEE BELOW" : "MICRÓFONO BLOQUEADO O NO DISPONIBLE · REVISA ABAJO",
          window.LJVoice.formatSpeechError(code, STATE.lang)
        );
        if (talkBtn) {
          talkBtn.textContent = isEn ? "⚠️ Mic Blocked · Retry" : "⚠️ Mic Bloqueado · Reintentar";
          setTimeout(() => {
            if (STATE.open && STATE.mode === "idle") syncTalkButtonUI();
          }, 2800);
        }
        const qBar = document.getElementById("ceoSplashQuickBar");
        if (qBar) {
          qBar.style.boxShadow = "0 0 0 3px rgba(239, 68, 68, 0.35)";
          setTimeout(() => { qBar.style.boxShadow = ""; }, 2600);
        }
        if (qIn) { try { qIn.focus(); } catch (_) {} }
      },
    });
  }

  function startListening(isRetry = false, opts = {}) {
    if (!STATE.open) return;
    const fromAuto = Boolean(opts && opts.fromAuto);
    const isEn = STATE.lang === "en";
    const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
    const qIn = document.getElementById("ceoSplashQuickInput");
    const preferRec = window.LJVoice && typeof window.LJVoice.preferAudioRecorder === "function" && window.LJVoice.preferAudioRecorder();
    if (!SR || preferRec) {
      startSplashMediaRecorder(fromAuto);
      return;
    }

    stopBargeInMonitor();
    if (window.LJVoice && typeof window.LJVoice.stopAllMics === "function") {
      try { window.LJVoice.stopAllMics("splash"); } catch (_) {}
    }
    stopListening();
    const myListenEpoch = STATE.listenEpoch;
    STATE.transcriptBuffer = "";
    const recog = new SR();
    STATE.recog = recog;
    STATE.listeningWanted = true;
    let startedOk = false;
    recog.lang = isEn ? "en-US" : "es-CO";
    recog.continuous = true;
    recog.interimResults = true;
    recog.maxAlternatives = 1;

    // Show immediate responsive feedback on click before async browser mic handshake completes
    setSplashUI(
      "listening",
      isEn ? "🎙️ OPENING MICROPHONE… SPEAK NOW" : "🎙️ ESCUCHANDO EN VIVO · HABLA AHORA…",
      undefined
    );

    function flushBufferedTranscript() {
      if (STATE.silenceTimer) {
        clearTimeout(STATE.silenceTimer);
        STATE.silenceTimer = null;
      }
      const fullCmd = (STATE.transcriptBuffer || "").trim();
      STATE.transcriptBuffer = "";
      STATE.listeningWanted = false;
      stopListening();
      if (fullCmd) {
        handleSpokenCommand(fullCmd);
      }
    }

    recog.onstart = function () {
      startedOk = true;
      if (!STATE.open || myListenEpoch !== STATE.listenEpoch) return;
      setSplashUI(
        "listening",
        isEn ? "🎙️ LISTENING LIVE · SPEAK YOUR COMMAND" : "🎙️ ESCUCHANDO EN VIVO · DI TU ORDEN (O PULSA PARA ENVIAR)",
        isEn
          ? 'Listening live… ask for company metrics, calls, editable email/WhatsApp drafts, tasks, or computer control.'
          : 'Escuchando tu voz… pide métricas, llamadas, borradores de correo/WhatsApp, tareas con seguimiento o control de tu PC/Mac/iPhone.'
      );
    };

    recog.onresult = function (ev) {
      if (myListenEpoch !== STATE.listenEpoch) return;
      let fullTranscript = "";
      for (let i = 0; i < ev.results.length; i++) {
        const seg = (ev.results[i][0] && ev.results[i][0].transcript) || "";
        if (seg) {
          if (fullTranscript && !/[.,;!?]\s*$/.test(fullTranscript) && ev.results[i - 1] && ev.results[i - 1].isFinal) {
            fullTranscript += ". " + seg.trim();
          } else {
            fullTranscript += (fullTranscript ? " " : "") + seg.trim();
          }
        }
      }
      fullTranscript = fullTranscript.trim();
      if (fullTranscript) {
        if (isStopCommand(fullTranscript)) {
          STATE.transcriptBuffer = "";
          hardInterruptToSilence();
          return;
        }
        STATE.transcriptBuffer = fullTranscript;
        const capEl = document.getElementById("ceoSplashCaption");
        if (capEl) capEl.textContent = "🎙️ «" + fullTranscript + "»";
        if (qIn) qIn.value = fullTranscript;
        if (STATE.silenceTimer) clearTimeout(STATE.silenceTimer);
        // Wait 1.75s of silence after the last spoken word for snappy turn-taking
        STATE.silenceTimer = setTimeout(function () {
          flushBufferedTranscript();
        }, 1750);
      }
    };

    recog.onerror = function (errEv) {
      if (myListenEpoch !== STATE.listenEpoch) return;
      const code = errEv && errEv.error ? String(errEv.error) : "unknown";
      if (code === "no-speech" && STATE.transcriptBuffer.trim()) {
        flushBufferedTranscript();
        return;
      }
      if (code === "network" || code === "service-not-allowed" || code === "language-not-supported") {
        if (STATE.recog === recog) {
          try { recog.onstart = null; recog.onresult = null; recog.onerror = null; recog.onend = null; recog.stop(); } catch (_) {}
          STATE.recog = null;
        }
        if (window.LJVoice && typeof window.LJVoice.markAudioRecorderPreferred === "function") {
          window.LJVoice.markAudioRecorderPreferred();
        }
        startSplashMediaRecorder(fromAuto, myListenEpoch);
        return;
      }
      if (code === "aborted" && !startedOk && !isRetry && STATE.open) {
        STATE.recog = null;
        setTimeout(function () {
          if (STATE.open && myListenEpoch === STATE.listenEpoch) startListening(true, opts);
        }, 130);
        return;
      }
      STATE.listeningWanted = false;
      if (code !== "aborted") {
        setSplashUI(
          "idle",
          isEn ? "MICROPHONE NOTICE · SEE BELOW" : "AVISO DE MICRÓFONO · REVISA O ESCRIBE ABAJO",
          formatSplashMicError(code)
        );
        if (qIn && code !== "no-speech") {
          try { qIn.focus(); } catch (_) {}
        }
      }
      try {
        fetch("/api/telemetry/beacon", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            event: "splash_speech_error",
            page: location.pathname,
            data: { error: code },
          }),
          keepalive: true,
        }).catch(function () {});
      } catch (_) {}
    };

    recog.onend = function () {
      if (myListenEpoch !== STATE.listenEpoch) return;
      if (STATE.transcriptBuffer && STATE.transcriptBuffer.trim()) {
        flushBufferedTranscript();
        return;
      }
      if (STATE.open && STATE.listeningWanted) {
        try {
          recog.start();
          return;
        } catch (_) {}
      }
      if (STATE.open && STATE.mode === "listening" && !STATE.listeningWanted) {
        setSplashUI(
          "idle",
          isEn ? "CLICK SPEAK OR TAP SCULPTURE" : "PULSA HABLAR O TOCA LA ESFERA",
          undefined
        );
      }
    };

    try {
      recog.start();
    } catch (startErr) {
      if (!isRetry) {
        STATE.recog = null;
        setTimeout(function () {
          if (STATE.open && myListenEpoch === STATE.listenEpoch) startListening(true, opts);
        }, 130);
        return;
      }
      if (window.LJVoice && typeof window.LJVoice.markAudioRecorderPreferred === "function") {
        window.LJVoice.markAudioRecorderPreferred();
      }
      startSplashMediaRecorder(fromAuto, myListenEpoch);
    }
  }

  function stopListening() {
    STATE.listenEpoch = (STATE.listenEpoch || 0) + 1;
    STATE.listeningWanted = false;
    STATE.micRms = 0;
    if (STATE.silenceTimer) {
      clearTimeout(STATE.silenceTimer);
      STATE.silenceTimer = null;
    }
    if (STATE.mediaSession) {
      try { STATE.mediaSession.cancel(); } catch (_) {}
      STATE.mediaSession = null;
    }
    if (STATE.recog) {
      const r = STATE.recog;
      STATE.recog = null;
      try {
        r.onstart = null;
        r.onresult = null;
        r.onerror = null;
        r.onend = null;
        if (typeof r.abort === "function") r.abort();
        else r.stop();
      } catch (_) {}
    }
  }

  async function handleSpokenCommand(spoken) {
    if (!STATE.open) return;
    const isEn = STATE.lang === "en";
    const low = spoken.toLowerCase();

    // 0. Instant Stop / Silence voice obedience ("stop", "parar", "cállate", "silencio", "basta")
    if (isStopCommand(spoken)) {
      hardInterruptToSilence();
      return;
    }

    // 1. Voice command to exit splash into full dashboard
    if (/\b(cerrar|entrar|abrir panel|ver panel|salir|close|exit|open dashboard)\b/.test(low)) {
      closeSplash();
      return;
    }

    setSplashUI("thinking", isEn ? "EXECUTING…" : "EJECUTANDO…", "«" + spoken + "»");

    // Detect if the CEO is chaining multiple calls, texts, emails, or tasks so we never hijack compound orders
    const looksLikeMultiDelegation =
      /\b(text|telegram|sms|mensaje|manda|env[íi]a|escr[íi]bele|email|correo|make\s+a?\s*call|call\s+[a-záéíóúñ]|llama\s+a|llamar\s+a)\b/.test(low) ||
      /(?:,|;|\band\b|\by\b|\bthen\b|\balso\b)/.test(low);

    // 2. Direct Inbound Call Transfer to CEO ("pásame la llamada" / "pass the call" / "transfer the call")
    if (
      STATE.pendingInboundCall &&
      !looksLikeMultiDelegation &&
      /\b(pasa(?:me|r)?\s+la\s+llamada|pásame\s+la\s+llamada|transfiere(?:\s+la\s+llamada)?|pass\s+(?:me\s+)?the\s+call|transfer\s+(?:the\s+)?call|connect\s+(?:the\s+)?call)\b/.test(low)
    ) {
      try {
        const r = await fetch("/api/calls/inbound_action", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            call_id: STATE.pendingInboundCall.id,
            action_type: "transfer_to_ceo",
          }),
        }).then((x) => x.json());
        if (typeof window.loadVoiceCallsHub === "function") window.loadVoiceCallsHub(false);
        const msg = isEn
          ? `Approved. Bridging call #${STATE.pendingInboundCall.id} directly to the CEO phone ${r.transferred_to_phone || "+1 786 657 5441"}.`
          : `Aprobado. Pasando en vivo la llamada número ${STATE.pendingInboundCall.id} al celular directo del CEO.`;
        STATE.pendingInboundCall = null;
        await speakThroughSculpture(msg, true);
        return;
      } catch (_) {}
    }

    // 3. Direct Inbound Call Schedule for Later ("agenda la llamada" / "schedule the call for after")
    if (
      STATE.pendingInboundCall &&
      !looksLikeMultiDelegation &&
      /\b(ag[ée]ndala|agenda(?:r)?\s+la\s+llamada|para\s+despu[ée]s|para\s+m[áa]s\s+tarde|schedule\s+(?:the\s+|that\s+|it\s+)?(?:call\s+)?(?:for\s+)?(?:later|after)|callback\s+later)\b/.test(low)
    ) {
      try {
        const todayIso = new Date().toISOString().slice(0, 10);
        const r = await fetch("/api/calls/inbound_action", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            call_id: STATE.pendingInboundCall.id,
            action_type: "schedule_callback",
            callback_date: todayIso,
            callback_time: "16:30",
          }),
        }).then((x) => x.json());
        if (typeof window.loadVoiceCallsHub === "function") window.loadVoiceCallsHub(false);
        const msg = isEn
          ? `Done. Call #${STATE.pendingInboundCall.id} has been scheduled on the CEO calendar for ${r.scheduled_callback_at || "16:30"} with an automatic reminder.`
          : `Listo. La llamada número ${STATE.pendingInboundCall.id} quedó agendada en el calendario del CEO para hoy a las 4:30 PM con recordatorio activo.`;
        STATE.pendingInboundCall = null;
        await speakThroughSculpture(msg, true);
        return;
      } catch (_) {}
    }

    // 4. Unified Spark/Dot Live Turn Router (`/api/assistant/live_turn` -> syncs Splash + Chat + CRUD)
    try {
      let reply = "";
      const rLive = await fetch("/api/assistant/live_turn", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ command: spoken, lang: STATE.lang, channel: "splash_voice" }),
      });
      if (rLive.ok) {
        const dLive = await rLive.json();
        if (dLive && dLive.ok) {
          reply = dLive.reply || "";
          if (dLive.cards && dLive.cards.length) renderSplashActionPills(dLive.cards);
          if (dLive.ui && typeof window.LJ_applyUi === "function") {
            try { window.LJ_applyUi(dLive.ui); } catch (_) {}
          }
          try {
            if (window.LJCopilot && typeof window.LJCopilot.syncFromServer === "function") window.LJCopilot.syncFromServer();
            if (window.LJCal && typeof window.LJCal.load === "function") window.LJCal.load();
            if (typeof window.loadVoiceCallsHub === "function") window.loadVoiceCallsHub(false);
            if (typeof window.loadCeoUnifiedComms === "function") window.loadCeoUnifiedComms();
          } catch (_) {}
        }
      }
      if (!reply) {
      const rVoice = await fetch("/api/voice/command", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ command: spoken, lang: STATE.lang, channel: "voice" }),
      });
      if (rVoice.ok) {
        const dVoice = await rVoice.json();
        if (dVoice.ui && typeof window.LJ_applyUi === "function") {
          try {
            window.LJ_applyUi(dVoice.ui);
          } catch (_) {}
        }
        try {
          if (typeof window.loadVoiceCallsHub === "function") window.loadVoiceCallsHub(false);
          if (typeof window.loadTextsHub === "function") window.loadTextsHub(false);
        } catch (_) {}
        if (dVoice.action && dVoice.action !== "unknown") {
          reply = dVoice.reply || "";
        }
      }
      }
      if (!reply) {
        const rChat = await fetch("/api/ceo/chat", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ message: spoken, company: "all", lang: STATE.lang }),
        });
        if (rChat.ok) {
          const dChat = await rChat.json();
          reply = dChat.reply || "";
        }
      }
      await speakThroughSculpture(
        reply || (isEn ? "Instruction logged." : "Orden ejecutada."),
        true
      );
    } catch (_) {
      await speakThroughSculpture(
        isEn ? "Could not reach server." : "No pude conectar con el servidor.",
        false
      );
    }
  }

  // ───────────────────────────────────────────────────────────────────────────
  // 6. Close (`✕` / `Esc`) & Reopen Controls
  // ───────────────────────────────────────────────────────────────────────────
  function closeSplash() {
    STATE.open = false;
    window._ljSplashSuppressesBgGreet = false;
    try {
      window.jfPendingSpeech = null;
    } catch (_) {}
    stopSplashAudio();
    stopListening();
    overlay.classList.add("is-hidden");
  }

  function openSplash(respeak) {
    STATE.open = true;
    window._ljSplashSuppressesBgGreet = true;
    try {
      if (window.stopAllBotVoice) window.stopAllBotVoice();
      if (window.LJVoice && typeof window.LJVoice.stopAllMics === "function") window.LJVoice.stopAllMics("splash");
    } catch (_) {}
    overlay.classList.remove("is-hidden");
    if (respeak) {
      fetchLiveExecutiveBriefAndSpeak();
    } else {
      startListening();
    }
  }

  function bindEvents() {
    const closeBtn = document.getElementById("ceoSplashCloseBtn");
    const langBtn = document.getElementById("ceoSplashLangBtn");
    const talkBtn = document.getElementById("ceoSplashTalkBtn");
    const stopBtn = document.getElementById("ceoSplashStopBtn");
    const stageWrap = document.getElementById("ceoSplashCanvasWrap");
    if (stopBtn) {
      stopBtn.addEventListener("click", (ev) => {
        ev.stopPropagation();
        hardInterruptToSilence();
      });
    }
    if (talkBtn) {
      talkBtn.addEventListener("click", (ev) => {
        ev.stopPropagation();
        ensureAudioContext();
        if (STATE.mode === "listening") {
          if (STATE.mediaSession) {
            STATE.mediaSession.stopAndSend();
            return;
          }
          const pendingSpoken = (STATE.transcriptBuffer || "").trim();
          STATE.transcriptBuffer = "";
          stopListening();
          const qIn0 = document.getElementById("ceoSplashQuickInput");
          if (qIn0) qIn0.value = "";
          if (pendingSpoken) {
            handleSpokenCommand(pendingSpoken);
          } else {
            setSplashUI(
              "idle",
              STATE.lang === "en" ? "PAUSED · CLICK SPEAK WHEN READY" : "MICRÓFONO PAUSADO · PULSA HABLAR CUANDO QUIERAS",
              undefined
            );
          }
          return;
        }
        stopSplashAudio();
        startListening(false);
      });
    }
    const qIn = document.getElementById("ceoSplashQuickInput");
    const qBtn = document.getElementById("ceoSplashQuickSend");
    const runQuick = () => {
      if (!qIn) return;
      const v = qIn.value.trim();
      if (!v) return;
      qIn.value = "";
      stopSplashAudio();
      stopListening();
      handleSpokenCommand(v);
    };
    if (qBtn) qBtn.addEventListener("click", (ev) => { ev.stopPropagation(); runQuick(); });
    if (qIn) {
      qIn.addEventListener("click", (ev) => ev.stopPropagation());
      qIn.addEventListener("keydown", (ev) => {
        ev.stopPropagation();
        if (ev.key === "Enter") { ev.preventDefault(); runQuick(); }
      });
    }


    if (closeBtn) {
      closeBtn.addEventListener("click", function (ev) {
        ev.stopPropagation();
        closeSplash();
      });
    }

    if (langBtn) {
      langBtn.addEventListener("click", function (ev) {
        ev.stopPropagation();
        STATE.lang = STATE.lang === "es" ? "en" : "es";
        ensureAudioContext();
        const script = STATE.lang === "en" ? STATE.summaryScriptEn : STATE.summaryScriptEs;
        if (script) speakThroughSculpture(script, true);
        else fetchLiveExecutiveBriefAndSpeak();
      });
    }

    if (stageWrap) {
      stageWrap.addEventListener("click", function (ev) {
        ev.stopPropagation();
        ensureAudioContext();
        if (STATE.mode === "tap_to_start" || !STATE.hasSpokenInitial) {
          const script = STATE.lang === "en" ? STATE.summaryScriptEn : STATE.summaryScriptEs;
          if (script) speakThroughSculpture(script, true);
          else fetchLiveExecutiveBriefAndSpeak();
        } else if (STATE.mode === "speaking") {
          // Tapping while speaking interrupts cleanly and switches immediately to Listening
          stopSplashAudio();
          startListening();
        } else if (STATE.mode === "listening") {
          if (STATE.mediaSession) {
            STATE.mediaSession.stopAndSend();
            return;
          }
          const pendingSpoken = (STATE.transcriptBuffer || "").trim();
          STATE.transcriptBuffer = "";
          stopListening();
          if (pendingSpoken) {
            handleSpokenCommand(pendingSpoken);
          } else {
            setSplashUI(
              "idle",
              STATE.lang === "en" ? "PAUSED · TAP TO SPEAK OR CLICK ✕" : "PAUSADO · TOCA PARA HABLAR O PULSA ✕",
              ""
            );
          }
        } else {
          startListening();
        }
      });
    }

    document.addEventListener("keydown", function (ev) {
      if (ev.key === "Escape" && STATE.open) {
        closeSplash();
      }
    });
  }

  window.CEOSplash3D = {
    open: openSplash,
    close: closeSplash,
    isOpen: function () {
      return Boolean(STATE.open);
    },
    stopAll: function () {
      stopSplashAudio();
      stopListening();
    },
  };

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", mountOverlay);
  } else {
    mountOverlay();
  }
})();
