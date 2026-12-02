import * as THREE from "https://cdn.jsdelivr.net/npm/three@0.185.1/build/three.module.js";

export const DEFAULTS = {
  questions: [{ text: "Turnkey business?", link: "#ventures" }],
  answer: "Own it today.",
  answerLink: "#ventures",
  colors: { bg: "#0a1628", ink: "#00D4FF", paper: "#ffffff", tile: "#071222", bg2: "#1a4a7a" },
  cordColor: "#23d9b0",
  wipe: true,
  speed: 1,
  tileScale: 1,
  letters: "305",
  logo: "305business-logo-transparent.png",
  uppercase: true,
};

const norm = (qs) =>
  (qs || [])
    .map((q) => (typeof q === "string" ? { text: q, link: "" } : { text: q.text || "", link: q.link || "" }))
    .filter((q) => q.text.trim());

export function createPendulum(el, options = {}) {
  let opts = { ...DEFAULTS, ...options, colors: { ...DEFAULTS.colors, ...(options.colors || {}) } };
  const $ = (sel) => el.querySelector(sel);
  const reducedMotion = matchMedia("(prefers-reduced-motion: reduce)").matches;

  const qLine = $(".pd-q");
  const aLine = $(".pd-a");
  const qSpan = $("[data-q]");
  const aSpan = $("[data-a]");
  const srEl = $("[data-sr]");
  const cordSvg = $(".pd-cord");
  const cordLine = cordSvg.querySelector("line");
  const cordPin = cordSvg.querySelector("circle");
  const shadowEl = $(".pd-shadow");
  const wipeEl = $(".pd-wipe");
  const grabEl = $(".pd-grab");
  const hitEl = $(".pd-hit");
  const canvas = $("canvas.pd-gl");

  let qs = [];
  let renderer;
  try {
    renderer = new THREE.WebGLRenderer({ canvas, antialias: true, alpha: true });
  } catch {
    el.classList.add("pd-still");
    return { update() {}, destroy() {} };
  }
  renderer.setPixelRatio(Math.min(devicePixelRatio, 2));
  renderer.outputColorSpace = THREE.SRGBColorSpace;
  renderer.toneMapping = THREE.ACESFilmicToneMapping;

  const scene = new THREE.Scene();
  const camera = new THREE.OrthographicCamera(0, 1, 0, -1, -2000, 2000);

  const envScene = new THREE.Scene();
  const envDome = new THREE.Mesh(
    new THREE.SphereGeometry(50, 32, 16),
    new THREE.MeshBasicMaterial({ side: THREE.BackSide })
  );
  envScene.add(envDome);

  const addSoftbox = (w, h, pos, intensity) => {
    const m = new THREE.Mesh(
      new THREE.PlaneGeometry(w, h),
      new THREE.MeshBasicMaterial({
        color: new THREE.Color(0xffffff).multiplyScalar(intensity),
        side: THREE.DoubleSide,
      })
    );
    m.position.set(...pos);
    m.lookAt(0, 0, 0);
    envScene.add(m);
    return m;
  };
  addSoftbox(30, 10, [-10, 22, 16], 5);
  addSoftbox(6, 30, [24, 0, 10], 2.2);
  const bounceBox = addSoftbox(40, 14, [0, -20, 10], 1.1);

  const pmrem = new THREE.PMREMGenerator(renderer);
  let envRT = null;

  scene.add(new THREE.DirectionalLight(0xffffff, 1.2).translateX(-1).translateY(2).translateZ(3));

  const shape = new THREE.Shape();
  shape.moveTo(-0.26, -0.5);
  shape.lineTo(0.26, -0.5);
  shape.quadraticCurveTo(0.5, -0.5, 0.5, -0.26);
  shape.lineTo(0.5, 0.26);
  shape.quadraticCurveTo(0.5, 0.5, 0.26, 0.5);
  shape.lineTo(-0.26, 0.5);
  shape.quadraticCurveTo(-0.5, 0.5, -0.5, 0.26);
  shape.lineTo(-0.5, -0.26);
  shape.quadraticCurveTo(-0.5, -0.5, -0.26, -0.5);

  const tileGeo = new THREE.ExtrudeGeometry(shape, {
    depth: 0.16,
    bevelEnabled: true,
    bevelThickness: 0.07,
    bevelSize: 0.07,
    bevelSegments: 8,
    curveSegments: 24,
  });
  tileGeo.translate(0, 0, -0.08);

  const tileMat = new THREE.MeshPhysicalMaterial({
    roughness: 0.24,
    clearcoat: 1,
    clearcoatRoughness: 0.07,
    envMapIntensity: 1.4,
  });

  const faceCanvas = document.createElement("canvas");
  faceCanvas.width = faceCanvas.height = 512;
  const faceTex = new THREE.CanvasTexture(faceCanvas);
  faceTex.colorSpace = THREE.SRGBColorSpace;
  faceTex.anisotropy = 8;

  const faceMat = new THREE.MeshPhysicalMaterial({
    map: faceTex,
    transparent: true,
    roughness: 0.3,
    clearcoat: 1,
    clearcoatRoughness: 0.08,
    emissive: 0xffffff,
    emissiveMap: faceTex,
    emissiveIntensity: 0.3,
  });
  const faceMesh = new THREE.Mesh(new THREE.PlaneGeometry(0.86, 0.86), faceMat);
  faceMesh.position.z = 0.155;

  const bailMat = new THREE.MeshPhysicalMaterial({ roughness: 0.25, metalness: 0.7 });
  const bailMesh = new THREE.Mesh(new THREE.TorusGeometry(0.07, 0.022, 12, 32), bailMat);
  bailMesh.position.set(0, 0.6, 0);

  const tileGroup = new THREE.Group();
  tileGroup.add(new THREE.Mesh(tileGeo, tileMat), faceMesh, bailMesh);
  scene.add(tileGroup);

  const eyeletLocal = new THREE.Vector3(0, 0.67, 0);

  const shiftLightness = (hex, dl) => {
    const c = new THREE.Color(hex);
    c.offsetHSL(0, 0, dl);
    return `#${c.getHexString()}`;
  };
  const lum = (hex) => {
    const c = new THREE.Color(hex);
    return 0.2126 * c.r + 0.7152 * c.g + 0.0722 * c.b;
  };

  let logoImg = null;
  let loadedLogoSrc = "";

  function drawFace() {
    const ctx = faceCanvas.getContext("2d");
    const { bg2, paper } = opts.colors;
    const letters = (opts.letters || "").trim().slice(0, 3);
    ctx.clearRect(0, 0, 512, 512);

    if (logoImg) {
      const w = logoImg.naturalWidth || logoImg.width || 360;
      const h = logoImg.naturalHeight || logoImg.height || 360;
      const scale = Math.min(368 / w, 368 / h);
      ctx.drawImage(logoImg, 256 - (w * scale) / 2, 256 - (h * scale) / 2, w * scale, h * scale);
    } else if (letters) {
      ctx.fillStyle = opts.cordColor || paper;
      ctx.textAlign = "center";
      ctx.textBaseline = "middle";
      const fontFam = getComputedStyle(el).getPropertyValue("--pd-font").trim() || "sans-serif";
      const px = letters.length > 2 ? 170 : letters.length > 1 ? 220 : 290;
      ctx.font = `900 ${px}px ${fontFam}`;
      ctx.fillText(letters, 256, 270);
    } else {
      ctx.strokeStyle = opts.cordColor || bg2;
      ctx.lineWidth = 34;
      ctx.lineCap = "round";
      ctx.save();
      ctx.translate(256, 256);
      ctx.rotate(-0.5);
      ctx.beginPath();
      ctx.ellipse(0, 0, 150, 78, 0, 0.35, Math.PI * 2 - 0.35);
      ctx.stroke();
      ctx.restore();

      ctx.fillStyle = paper;
      ctx.beginPath();
      ctx.arc(256, 256, 54, 0, Math.PI * 2);
      ctx.fill();
    }
    faceTex.needsUpdate = true;
  }

  let qIdx = 0;
  let textBox = null;

  function applyOptions() {
    const { bg, bg2, ink, paper, tile } = opts.colors;
    const cordHex = opts.cordColor || shiftLightness(tile, -0.2);
    const st = el.style;
    st.setProperty("--pd-bg", bg);
    st.setProperty("--pd-bg2", bg2);
    st.setProperty("--pd-ink", ink);
    st.setProperty("--pd-paper", paper);
    st.setProperty("--pd-tile", tile);
    st.setProperty("--pd-cord", cordHex);
    st.setProperty("--pd-qink", lum(bg2) < 0.25 ? ink : paper);

    el.classList.toggle("pd-wipe-on", !!opts.wipe);
    el.classList.toggle("pd-upper", opts.uppercase !== false);

    qs = norm(opts.questions);
    if (!qs.length) qs = [{ text: "Turnkey business?", link: "#ventures" }];
    qIdx %= qs.length;

    qSpan.textContent = qs[qIdx].text;
    aSpan.textContent = opts.answer;
    if (srEl) srEl.textContent = `${qs.map((q) => q.text).join(" ")} ${opts.answer}`;

    tileMat.color.set(tile);
    bailMat.color.set(cordHex);
    envDome.material.color.set(bg2).multiplyScalar(0.42);
    bounceBox.material.color.set(cordHex).multiplyScalar(0.9);

    const nextEnv = pmrem.fromScene(envScene, 0.03);
    scene.environment = nextEnv.texture;
    envRT?.dispose();
    envRT = nextEnv;

    drawFace();

    if (opts.logo !== loadedLogoSrc) {
      loadedLogoSrc = opts.logo;
      if (!opts.logo) {
        logoImg = null;
        drawFace();
      } else {
        const img = new Image();
        img.crossOrigin = "anonymous";
        img.onload = () => {
          if (loadedLogoSrc === opts.logo) {
            logoImg = img;
            drawFace();
          }
        };
        img.onerror = () => {
          logoImg = null;
          drawFace();
        };
        img.src = opts.logo;
      }
    }
    textBox = null;
  }

  let W = 1;
  let H = 1;
  let isMobile = false;
  let pivot = { x: 0, y: 0 };
  let cordLen = 0;
  let maxAngle = 0;
  let tilePx = 80;
  let shrink = 1;

  const contentRect = (node) => {
    const range = document.createRange();
    range.selectNodeContents(node);
    return range.getBoundingClientRect();
  };

  const calcTilePx = () =>
    Math.min(
      isMobile ? Math.min(0.17 * W, 72) : Math.min(Math.max(0.072 * W, 84), 126),
      0.14 * H
    ) * opts.tileScale;

  const calcPivotY = () => -H * (isMobile ? 1.75 : 0.82);

  function measureTextBounds() {
    const hostRect = el.getBoundingClientRect();
    const curText = qSpan.textContent;
    let l = 1e9, r = -1e9, t = 1e9, b = -1e9;
    const expand = (rc) => {
      l = Math.min(l, rc.left - hostRect.left);
      r = Math.max(r, rc.right - hostRect.left);
      t = Math.min(t, rc.top - hostRect.top);
      b = Math.max(b, rc.bottom - hostRect.top);
    };
    for (const q of qs) {
      qSpan.textContent = q.text;
      expand(contentRect(qSpan));
    }
    qSpan.textContent = curText;
    expand(contentRect(aSpan));
    textBox = { l, r, t, b };
  }

  function resize() {
    W = el.clientWidth;
    H = el.clientHeight;
    isMobile = W < 700;
    textBox = null;
    renderer.setSize(W, H, false);
    camera.left = 0;
    camera.right = W;
    camera.top = 0;
    camera.bottom = -H;
    camera.updateProjectionMatrix();
    cordSvg.setAttribute("viewBox", `0 0 ${W} ${H}`);
    solveLayout(true);
  }

  function solveLayout(snap) {
    tilePx = calcTilePx();
    const box = (() => {
      if (textBox) return textBox;
      shrink = 1;
      el.style.setProperty("--pd-shrink", 1);
      for (let pass = 0; pass < 8; pass++) {
        measureTextBounds();
        const tp = calcTilePx();
        const py = calcPivotY();
        const len = Math.max(1, textBox.b + 1.05 * tp - py);
        const halfText = Math.max(W / 2 - textBox.l, textBox.r - W / 2);
        const clearAngleTop = Math.atan(
          (halfText + (isMobile ? 28 : 64) + 0.45 * tp) / Math.max(1, textBox.t - py)
        );
        const clearAngleBot = Math.asin(
          Math.min(0.95, (halfText + (isMobile ? 20 : 48) + 0.68 * tp) / len)
        );
        const desiredAngle = Math.max(clearAngleTop, clearAngleBot) * (isMobile ? 1.16 : 1.24);
        const maxHoriz = isMobile ? W / 2 + tp * 0.14 : W / 2 - tp * 0.42;
        const safeAngle = Math.asin(Math.min(0.96, Math.max(40, maxHoriz) / len));
        const foot = $(".pd-foot");
        const footTop = foot ? foot.getBoundingClientRect().top - el.getBoundingClientRect().top - 10 : H - 10;
        const bottomNeeded = textBox.b + 1.75 * tp;
        if (desiredAngle <= safeAngle && bottomNeeded <= footTop) break;
        const angleRatio = desiredAngle > safeAngle ? Math.tan(safeAngle) / Math.tan(desiredAngle) : 1;
        const heightRatio =
          bottomNeeded > footTop
            ? Math.max(0.45, (footTop - 1.75 * tp - textBox.t) / Math.max(1, textBox.b - textBox.t))
            : 1;
        shrink = Math.max(0.45, shrink * Math.max(0.58, Math.min(angleRatio, heightRatio)) * 0.97);
        el.style.setProperty("--pd-shrink", shrink);
        if (shrink <= 0.45) {
          measureTextBounds();
          break;
        }
      }
      return textBox;
    })();

    pivot = { x: W / 2, y: calcPivotY() };
    const targetLen = Math.max(1, box.b + 1.05 * tilePx - pivot.y);
    const halfText = Math.max(W / 2 - box.l, box.r - W / 2);
    const clearTop = Math.atan(
      (halfText + (isMobile ? 28 : 64) + 0.45 * tilePx) / Math.max(1, box.t - pivot.y)
    );
    const clearBot = Math.asin(
      Math.min(0.95, (halfText + (isMobile ? 20 : 48) + 0.68 * tilePx) / targetLen)
    );
    const desiredAngle = Math.max(clearTop, clearBot) * (isMobile ? 1.16 : 1.24);
    const maxHoriz = isMobile ? W / 2 + tilePx * 0.14 : W / 2 - tilePx * 0.42;
    const safeAngle = Math.asin(Math.min(0.96, Math.max(40, maxHoriz) / targetLen));
    const targetAngle = Math.min(safeAngle, Math.max(desiredAngle, safeAngle * 0.86));

    cordLen = snap || !cordLen ? targetLen : cordLen + (targetLen - cordLen) * 0.15;
    maxAngle = snap || !maxAngle ? targetAngle : maxAngle + (targetAngle - maxAngle) * 0.15;
  }

  const ro = new ResizeObserver(() => resize());
  ro.observe(el);

  const onFontsLoaded = () => {
    textBox = null;
    drawFace();
  };
  document.fonts?.addEventListener?.("loadingdone", onFontsLoaded);

  const SWING_K = 1.5;
  const TANH_K = Math.tanh(SWING_K);
  const swingWave = (p) => Math.tanh(SWING_K * Math.sin(p)) / TANH_K;
  const invSwingWave = (u) => {
    const clamped = Math.max(-0.985, Math.min(0.985, u));
    return Math.max(-1, Math.min(1, Math.atanh(clamped * TANH_K) / SWING_K));
  };

  let phase = -Math.PI * 0.72;
  let extraAngle = 0;
  let extraVel = 0;
  let theta = 0;
  let angVel = 0;
  let armedForNextQ = true;
  let drag = null;
  let dragSamples = [];
  let pointerSession = null;
  let suppressClickUntil = 0;

  grabEl.setAttribute("title", "Drag or tap pendulum to cycle questions");

  function clipHalfPlane(dirX, dirY, flip) {
    const corners = [
      [0, 0],
      [W, 0],
      [W, H],
      [0, H],
    ];
    const out = [];
    const px = pivot.x;
    const py = pivot.y;
    const side = (x, y) => (dirX * (y - py) - dirY * (x - px)) * (flip ? -1 : 1);
    for (let i = 0; i < 4; i++) {
      const a = corners[i];
      const b = corners[(i + 1) % 4];
      const sa = side(...a);
      const sb = side(...b);
      if (sa >= 0) out.push(a);
      if ((sa >= 0) !== (sb >= 0)) {
        const t = sa / (sa - sb);
        out.push([a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t]);
      }
    }
    return out.length
      ? `polygon(${out.map(([x, y]) => `${x.toFixed(1)}px ${y.toFixed(1)}px`).join(",")})`
      : "polygon(0 0,0 0,0 0)";
  }

  const calcPointerAngle = (clientX, clientY) => {
    const rc = el.getBoundingClientRect();
    const x = clientX - rc.left;
    const y = Math.max(pivot.y + 80, clientY - rc.top);
    const limit = Math.max(0.95, maxAngle * 1.25);
    return Math.max(-limit, Math.min(limit, Math.atan2(x - pivot.x, y - pivot.y)));
  };

  const onPointerDown = (e) => {
    if (e.pointerType === "mouse" && e.button !== 0) return;
    if (e.target.closest?.(".pd-foot")) return;
    const fromBob = e.target === grabEl;
    pointerSession = {
      id: e.pointerId,
      startX: e.clientX,
      startY: e.clientY,
      fromBob,
      dragging: false,
    };
    if (fromBob) {
      try {
        el.setPointerCapture(e.pointerId);
      } catch {}
    }
  };

  const onPointerMove = (e) => {
    if (!pointerSession || e.pointerId !== pointerSession.id) return;
    const dx = e.clientX - pointerSession.startX;
    const dy = e.clientY - pointerSession.startY;
    if (!pointerSession.dragging) {
      if (Math.abs(dx) < 7 || (!pointerSession.fromBob && Math.abs(dy) > Math.abs(dx))) return;
      pointerSession.dragging = true;
      drag = { theta: calcPointerAngle(e.clientX, e.clientY) };
      dragSamples = [{ t: performance.now(), a: drag.theta }];
      el.classList.add("pd-dragging");
      try {
        el.setPointerCapture(e.pointerId);
      } catch {}
      return;
    }
    drag.theta = calcPointerAngle(e.clientX, e.clientY);
    dragSamples.push({ t: performance.now(), a: drag.theta });
    if (dragSamples.length > 6) dragSamples.shift();
  };

  const onPointerEnd = (e) => {
    if (!pointerSession || e.pointerId !== pointerSession.id) return;
    const session = pointerSession;
    pointerSession = null;
    el.classList.remove("pd-dragging");
    try {
      if (el.hasPointerCapture(e.pointerId)) el.releasePointerCapture(e.pointerId);
    } catch {}

    if (session.dragging && drag) {
      const vel =
        dragSamples.length > 1
          ? (dragSamples[dragSamples.length - 1].a - dragSamples[0].a) /
            Math.max(0.016, (dragSamples[dragSamples.length - 1].t - dragSamples[0].t) / 1000)
          : 0;
      const relTheta = drag.theta;
      drag = null;
      const amp = Math.max(0.08, maxAngle);
      const sinP = invSwingWave(relTheta / amp);
      const goRight = Math.abs(vel) > 0.08 ? vel > 0 : relTheta < 0;
      phase = goRight ? Math.asin(sinP) : Math.PI - Math.asin(sinP);
      const newBase = maxAngle * swingWave(phase);
      extraAngle = relTheta - newBase;
      extraVel = Math.max(-4.5, Math.min(4.5, vel * 0.55));
      suppressClickUntil = performance.now() + 260;
      return;
    }

    if (session.fromBob) {
      // Tap/click on the 3D pendulum bob flips smoothly to the opposite side & cycles words
      const oldTheta = theta;
      phase += Math.PI;
      const newBase = maxAngle * swingWave(phase);
      extraAngle = oldTheta - newBase;
      extraVel = (oldTheta <= 0 ? 1 : -1) * Math.max(1.2, 2.2 * maxAngle);
      suppressClickUntil = performance.now() + 260;
    }
  };

  const onHitClick = (e) => {
    if (performance.now() < suppressClickUntil) {
      e.preventDefault();
      e.stopImmediatePropagation();
      return;
    }
    const href = hitEl.getAttribute("href") || "";
    if (href.startsWith("#") && href.length > 1) {
      const target = document.querySelector(href);
      if (target) {
        e.preventDefault();
        target.scrollIntoView({ behavior: "smooth" });
      }
    }
  };

  el.addEventListener("pointerdown", onPointerDown);
  el.addEventListener("pointermove", onPointerMove);
  el.addEventListener("pointerup", onPointerEnd);
  el.addEventListener("pointercancel", onPointerEnd);
  hitEl.addEventListener("click", onHitClick);

  let currentHref = "";
  let visible = true;
  let rafId = 0;
  let lastTime = performance.now();
  let alive = true;

  const io = new IntersectionObserver(([entry]) => {
    visible = entry.isIntersecting;
    if (visible && !rafId && alive) {
      lastTime = performance.now();
      rafId = requestAnimationFrame(frame);
    }
  });

  function frame(now) {
    rafId = 0;
    if (!visible || !alive) return;

    const dt = Math.min(0.033, (now - lastTime) / 1000);
    lastTime = now;

    solveLayout(false);

    const period = (reducedMotion ? 5.2 : 3.8) / Math.max(0.25, opts.speed || 1);
    if (!drag) {
      phase += (Math.PI * 2 * dt) / period;
    }
    const baseAngle = maxAngle * swingWave(phase);

    if (drag) {
      extraAngle = drag.theta - baseAngle;
      extraVel = 0;
    } else {
      extraVel += (-11 * extraAngle - 3.4 * extraVel) * dt;
      extraAngle += extraVel * dt;
    }

    const prevTheta = theta;
    theta = Math.max(-1.25, Math.min(1.25, baseAngle + extraAngle));
    angVel = (theta - prevTheta) / Math.max(1e-4, dt);

    const tileX = pivot.x + Math.sin(theta) * cordLen;
    const tileY = pivot.y + Math.cos(theta) * cordLen;

    tileGroup.position.set(tileX, -tileY, 0);
    tileGroup.scale.setScalar(tilePx);
    tileGroup.rotation.set(0.1 + 0.03 * angVel, -0.45 * theta + 0.08 * angVel, theta);
    tileGroup.updateMatrixWorld();

    const pinWorld = eyeletLocal.clone().applyMatrix4(tileGroup.matrixWorld);
    const pinX = pinWorld.x;
    const pinY = -pinWorld.y;

    cordLine.setAttribute("x1", pivot.x);
    cordLine.setAttribute("y1", pivot.y);
    cordLine.setAttribute("x2", pinX);
    cordLine.setAttribute("y2", pinY);
    cordPin.setAttribute("cx", pinX);
    cordPin.setAttribute("cy", pinY);

    const len = Math.hypot(pinX - pivot.x, pinY - pivot.y) || 1;
    const dx = (pinX - pivot.x) / len;
    const dy = (pinY - pivot.y) / len;

    const qClip = clipHalfPlane(dx, dy, true);
    qLine.style.clipPath = qClip;
    aLine.style.clipPath = clipHalfPlane(dx, dy, false);
    wipeEl.style.clipPath = opts.wipe ? qClip : "";

    const swapThreshold = Math.max(0.06, 0.18 * maxAngle);
    if (theta < -swapThreshold) {
      armedForNextQ = true;
    } else if (theta > swapThreshold && armedForNextQ && qs.length > 1) {
      qIdx = (qIdx + 1) % qs.length;
      qSpan.textContent = qs[qIdx].text;
      armedForNextQ = false;
    }

    // When theta < 0 (pendulum on left), qLine (question) is uncovered; when theta >= 0, aLine (answer) is uncovered
    const showingQuestion = theta < 0;
    const nextHref = (showingQuestion && qs[qIdx].link) || opts.answerLink || "#";
    if (nextHref !== currentHref) {
      hitEl.setAttribute("href", nextHref);
      currentHref = nextHref;
    }
    hitEl.setAttribute("aria-label", showingQuestion ? qs[qIdx].text : opts.answer);

    shadowEl.style.width = shadowEl.style.height = `${1.1 * tilePx}px`;
    shadowEl.style.transform = `translate(${tileX - 0.27 * tilePx}px, ${tileY - 0.13 * tilePx}px) rotate(${theta}rad)`;

    grabEl.style.width = grabEl.style.height = `${1.35 * tilePx}px`;
    grabEl.style.transform = `translate(${tileX - 0.675 * tilePx}px, ${tileY - 0.675 * tilePx}px)`;

    renderer.render(scene, camera);
    rafId = requestAnimationFrame(frame);
  }

  io.observe(el);
  applyOptions();
  resize();
  el.classList.add("pd-on");
  document.fonts?.ready.then(() => {
    if (alive) {
      onFontsLoaded();
      resize();
    }
  });
  rafId = requestAnimationFrame(frame);

  return {
    update(patch = {}) {
      const resetQuestion = patch.questions !== undefined;
      opts = { ...opts, ...patch, colors: { ...opts.colors, ...(patch.colors || {}) } };
      if (resetQuestion) qIdx = 0;
      applyOptions();
      resize();
    },
    destroy() {
      alive = false;
      el.classList.remove("pd-on");
      cancelAnimationFrame(rafId);
      io.disconnect();
      ro.disconnect();
      document.fonts?.removeEventListener?.("loadingdone", onFontsLoaded);
      el.removeEventListener("pointerdown", onPointerDown);
      el.removeEventListener("pointermove", onPointerMove);
      el.removeEventListener("pointerup", onPointerEnd);
      el.removeEventListener("pointercancel", onPointerEnd);
      hitEl.removeEventListener("click", onHitClick);
      tileGeo.dispose();
      tileMat.dispose();
      faceMat.dispose();
      faceTex.dispose();
      bailMat.dispose();
      envRT?.dispose();
      pmrem.dispose();
      renderer.dispose();
    },
  };
}
