/* Executive War Room UI Controller (`widgets/war-room-ui.js`).
 * Pairs Left Yellow Sticky Note + Muse Auto-Close Engine with Right Miro-style
 * Brainstorm Canvas, Live Chat, Audio/Video Calls (WebRTC P2P + LiveKit adapter),
 * Mandatory Recording Consent, and Mode C Post-Call AI Dispatch.
 * Strictly escapes all dynamic strings (XSS-safe).
 */
(function () {
  "use strict";

  const STATE = {
    roomId: "",
    role: "ceo",
    viewerName: "CEO",
    seq: 0,
    stickies: new Map(),
    messages: [],
    invites: [],
    sessions: [],
    checklist: [],
    muse: null,
    activeSessionId: "",
    lastProcessed: null,
    pendingCallMode: "video",
    localStream: null,
    mediaRecorder: null,
    recordedChunks: [],
    recStartedAt: 0,
    peerId: "p-" + Math.random().toString(36).slice(2, 9),
    pc: null,
    lastSignalId: 0,
    signalTimer: null,
    syncTimer: null,
  };

  function esc(v) {
    return String(v == null ? "" : v)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function $(id) { return document.getElementById(id); }

  const KIND_LABELS = {
    idea: "💡 IDEA",
    decision: "✅ DECISIÓN",
    blocker: "🚧 BLOQUEO",
    question: "❓ PREGUNTA",
    action: "🎯 ACCIÓN",
  };

  async function api(url, opts) {
    const res = await fetch(url, Object.assign({ credentials: "same-origin" }, opts || {}));
    if (res.status === 401 && STATE.role === "ceo") {
      $("wrAuthModal").classList.add("open");
    }
    const data = await res.json().catch(() => ({ ok: false, error: "invalid_json" }));
    return { status: res.status, data };
  }

  function getRoomIdFromUrl() {
    const parts = window.location.pathname.split("/").filter(Boolean);
    if (parts[0] === "room" && parts[1]) return parts[1];
    return "";
  }

  async function redeemInviteIfPresent(roomId) {
    const qs = new URLSearchParams(window.location.search);
    const inv = qs.get("invite");
    if (!inv || !roomId) return false;
    const { data } = await api("/api/rooms/invite/redeem", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ room_id: roomId, invite: inv }),
    });
    // Strip invite token from address bar immediately so it never leaks in screenshots/Referer
    qs.delete("invite");
    const cleanUrl = window.location.pathname + (qs.toString() ? "?" + qs.toString() : "");
    window.history.replaceState({}, "", cleanUrl);
    if (data && data.ok) {
      STATE.role = data.role || "staff";
      STATE.viewerName = data.staff_name || "Staff";
      return true;
    }
    alert("Invitación inválida o expirada. Solicita un enlace nuevo al CEO.");
    return false;
  }

  function applyRoleVisibility() {
    const isCeo = STATE.role === "ceo";
    const badge = $("wrRoleBadge");
    badge.textContent = isCeo ? "CEO · CONTROL TOTAL" : `STAFF · ${STATE.viewerName}`;
    badge.className = isCeo ? "wr-badge" : "wr-badge staff";
    document.querySelectorAll(".ceo-only").forEach((el) => {
      el.style.display = isCeo ? "" : "none";
    });
    if (!isCeo && $("wrBackLink")) {
      $("wrBackLink").style.display = "none";
    }
  }

  async function loadRoomsAndInit() {
    let rid = getRoomIdFromUrl();
    if (rid) await redeemInviteIfPresent(rid);

    if (STATE.role === "ceo" && !rid) {
      const { status, data } = await api("/api/rooms");
      if (status === 401) return;
      const rooms = (data && data.rooms) || [];
      const sel = $("wrRoomSelect");
      sel.innerHTML = rooms.map((r) => `<option value="${esc(r.room_id)}">${esc(r.title)}</option>`).join("");
      if (!rooms.length) {
        const qs = new URLSearchParams(window.location.search);
        const created = await api("/api/rooms", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            title: "Sala Ejecutiva Principal",
            linked_task_id: qs.get("task_id") || "",
          }),
        });
        if (created.data && created.data.room_id) {
          rid = created.data.room_id;
          window.history.replaceState({}, "", `/room/${encodeURIComponent(rid)}`);
        }
      } else {
        rid = rooms[0].room_id;
        window.history.replaceState({}, "", `/room/${encodeURIComponent(rid)}`);
      }
    } else if (STATE.role === "ceo") {
      const { data } = await api("/api/rooms");
      const rooms = (data && data.rooms) || [];
      $("wrRoomSelect").innerHTML = rooms
        .map((r) => `<option value="${esc(r.room_id)}" ${r.room_id === rid ? "selected" : ""}>${esc(r.title)}</option>`)
        .join("");
    }

    if (!rid) return;
    STATE.roomId = rid;
    STATE.seq = 0;
    STATE.stickies.clear();
    applyRoleVisibility();
    await fetchState(false);
    if (STATE.syncTimer) clearInterval(STATE.syncTimer);
    STATE.syncTimer = setInterval(() => fetchState(true), 2200);
  }

  async function fetchState(delta) {
    if (!STATE.roomId) return;
    const since = delta ? STATE.seq : 0;
    const { status, data } = await api(`/api/rooms/${encodeURIComponent(STATE.roomId)}/state?since_seq=${since}`);
    if (status === 401 || status === 403 || !data || !data.ok) return;

    if (data.viewer) {
      STATE.role = data.viewer.role || STATE.role;
      STATE.viewerName = data.viewer.name || STATE.viewerName;
      applyRoleVisibility();
    }
    if (data.room) {
      $("wrTitle").textContent = data.room.title || "Executive War Room";
      $("wrAutoCheckToggle").checked = !!data.room.auto_checkmark;
    }
    if (typeof data.seq === "number" && data.seq > STATE.seq) STATE.seq = data.seq;

    if (!delta) STATE.stickies.clear();
    (data.stickies || []).forEach((s) => STATE.stickies.set(s.sticky_id, s));

    if (!delta) {
      STATE.messages = data.messages || [];
    } else if ((data.messages || []).length) {
      const seen = new Set(STATE.messages.map((m) => m.msg_id));
      data.messages.forEach((m) => { if (!seen.has(m.msg_id)) STATE.messages.push(m); });
    }

    STATE.invites = data.invites || [];
    STATE.sessions = data.sessions || [];
    if (STATE.sessions.length && !STATE.activeSessionId) {
      STATE.activeSessionId = STATE.sessions[0].session_id;
    }
    STATE.checklist = (data.checklist && data.checklist.items) || [];
    STATE.muse = data.muse_pulse || null;

    renderMuse();
    renderTasks();
    if (!delta || (data.stickies || []).length) renderBoard();
    if (!delta || (data.messages || []).length) renderChat();
    if (STATE.role === "ceo") renderInvites();
    if (STATE.role === "ceo" && $("wrReviewCallBtn")) {
      $("wrReviewCallBtn").style.display = STATE.sessions.length ? "" : "none";
    }
  }

  function renderMuse() {
    if (!STATE.muse) return;
    $("wrMuseDirective").textContent = STATE.muse.next_action_es || "Listo.";
    const c = STATE.muse.counts || {};
    $("wrMuseStats").innerHTML =
      `<span class="wr-stat">📝 ${esc(c.open_tasks || 0)} abiertas</span>` +
      `<span class="wr-stat">⏳ ${esc(c.awaiting_reply || 0)} esperando</span>` +
      `<span class="wr-stat ${c.ready_to_close ? "ready" : ""}">✅ ${esc(c.ready_to_close || 0)} listas ✓</span>` +
      (c.blocked ? `<span class="wr-stat blk">🚧 ${esc(c.blocked)} bloqueo</span>` : "") +
      `<span class="wr-stat">🧠 ${esc(c.memorized_count || 0)} memoria</span>`;
  }

  function renderTasks() {
    const list = $("wrTaskList");
    const items = STATE.checklist || [];
    const openCnt = items.filter((i) => !i.checked).length;
    $("wrTaskCountLbl").textContent = `${openCnt} abiertas`;
    if (!items.length) {
      list.innerHTML = `<div style="padding:14px;background:rgba(255,255,255,0.65);border-radius:10px;font-size:12.5px;color:#44403c">No hay tareas asignadas aún. Agrega una arriba o promueve un post-it de la pizarra Miro.</div>`;
      return;
    }
    list.innerHTML = items.map((it) => {
      const rStatus = String(it.resolution_status || "pending");
      const dStatus = String(it.dispatch_status || "not_sent");
      const cardCls = rStatus === "ready_to_close" ? "ready" : (rStatus === "blocked" ? "blocked" : "");
      const lightCls = rStatus === "ready_to_close" ? "ready_to_close" : (rStatus === "blocked" ? "blocked" : dStatus);
      const lightLbl = rStatus === "ready_to_close" ? "LISTA ✓" : (rStatus === "blocked" ? "BLOQUEADA" : (dStatus === "replied" ? "RESPONDIÓ" : (dStatus === "sent" ? "ENVIADA" : "NO ENVIADA")));
      const isCeo = STATE.role === "ceo";
      return `
        <div class="wr-task-card ${cardCls}" data-item-id="${esc(it.item_id)}">
          <div class="wr-task-top">
            <div class="wr-task-title">${it.is_urgent ? "🚨 " : ""}${esc(it.text)}</div>
            <span class="wr-light ${esc(lightCls)}">${esc(lightLbl)}</span>
          </div>
          <div class="wr-task-meta">
            <span>👤 ${esc(it.assigned_to || it.contact || "Sin asignar")}</span>
            <span>· ID: ${esc(it.item_id)}</span>
          </div>
          ${it.last_reply_text || it.resolution_text ? `<div class="wr-last-reply">💬 ${esc(it.last_reply_text || it.resolution_text)}</div>` : ""}
          <div class="wr-reply-box">
            <input class="wr-paper-in" style="flex:1" placeholder="Responder / reportar avance (ej. 'Listo, ya envié')…" data-reply-in="${esc(it.item_id)}" />
            <button class="wr-btn sm primary" data-reply-btn="${esc(it.item_id)}">Responder</button>
            ${isCeo ? `<button class="wr-btn sm ok" data-close-btn="${esc(it.item_id)}" title="Aprobar, cerrar y guardar en memoria ejecutiva">✓</button>` : ""}
          </div>
        </div>
      `;
    }).join("");

    list.querySelectorAll("[data-reply-btn]").forEach((btn) => {
      btn.onclick = async () => {
        const iid = btn.getAttribute("data-reply-btn");
        const inp = list.querySelector(`[data-reply-in="${CSS.escape(iid)}"]`);
        const msg = (inp && inp.value || "").trim();
        if (!msg) return;
        const { data } = await api(`/api/rooms/${encodeURIComponent(STATE.roomId)}/task_reply`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ item_id: iid, message: msg }),
        });
        if (data && data.ok) {
          inp.value = "";
          await fetchState(false);
        }
      };
    });
    list.querySelectorAll("[data-close-btn]").forEach((btn) => {
      btn.onclick = async () => {
        const iid = btn.getAttribute("data-close-btn");
        const { data } = await api(`/api/rooms/${encodeURIComponent(STATE.roomId)}/tasks/approve_close`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ item_id: iid }),
        });
        if (data && data.ok) await fetchState(false);
      };
    });
  }

  function renderBoard() {
    const canvas = $("wrCanvas");
    canvas.innerHTML = "";
    STATE.stickies.forEach((s) => {
      const el = document.createElement("div");
      el.className = "wr-sticky";
      el.style.left = (Number(s.pos_x) || 40) + "px";
      el.style.top = (Number(s.pos_y) || 40) + "px";
      el.style.background = s.color || "#fef08a";
      const votes = Array.isArray(s.votes) ? s.votes : [];
      const isCeo = STATE.role === "ceo";
      el.innerHTML =
        `<div>` +
          `<div class="wr-sticky-kind">${esc(KIND_LABELS[s.kind] || s.kind)} · ${esc(s.author_name || "Equipo")}</div>` +
          `<div class="wr-sticky-txt">${esc(s.text)}</div>` +
        `</div>` +
        `<div class="wr-sticky-foot">` +
          `<button class="wr-sticky-btn" data-vote="1">👍 ${votes.length}</button>` +
          (s.promoted_item_id
            ? `<span>✅ En Nota</span>`
            : (isCeo ? `<button class="wr-sticky-btn" data-promote="1">→ Tarea</button>` : "")) +
        `</div>`;

      // Drag with pointer events (works on mouse, trackpad, touch)
      let startX = 0, startY = 0, origX = 0, origY = 0, moved = false;
      el.addEventListener("pointerdown", (ev) => {
        if (ev.target.closest("button")) return;
        el.setPointerCapture(ev.pointerId);
        startX = ev.clientX;
        startY = ev.clientY;
        origX = parseInt(el.style.left, 10) || 0;
        origY = parseInt(el.style.top, 10) || 0;
        moved = false;
      });
      el.addEventListener("pointermove", (ev) => {
        if (!el.hasPointerCapture(ev.pointerId)) return;
        const dx = ev.clientX - startX;
        const dy = ev.clientY - startY;
        if (Math.abs(dx) > 3 || Math.abs(dy) > 3) moved = true;
        el.style.left = Math.max(0, origX + dx) + "px";
        el.style.top = Math.max(0, origY + dy) + "px";
      });
      el.addEventListener("pointerup", async (ev) => {
        if (!el.hasPointerCapture(ev.pointerId)) return;
        el.releasePointerCapture(ev.pointerId);
        if (!moved) return;
        const nx = Math.max(0, parseInt(el.style.left, 10) || 0);
        const ny = Math.max(0, parseInt(el.style.top, 10) || 0);
        await api(`/api/rooms/${encodeURIComponent(STATE.roomId)}/stickies/move`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ sticky_id: s.sticky_id, pos_x: nx, pos_y: ny }),
        });
      });

      const vBtn = el.querySelector("[data-vote]");
      if (vBtn) {
        vBtn.onclick = async () => {
          await api(`/api/rooms/${encodeURIComponent(STATE.roomId)}/stickies/vote`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ sticky_id: s.sticky_id }),
          });
          await fetchState(true);
        };
      }
      const pBtn = el.querySelector("[data-promote]");
      if (pBtn) {
        pBtn.onclick = async () => {
          const who = window.prompt("¿Asignar a qué persona?", s.author_name || "Equipo");
          if (who === null) return;
          await api(`/api/rooms/${encodeURIComponent(STATE.roomId)}/stickies/promote`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ sticky_id: s.sticky_id, assigned_to: who.trim(), channel: "war_room" }),
          });
          await fetchState(false);
        };
      }
      canvas.appendChild(el);
    });
  }

  function renderChat() {
    const log = $("wrChatLog");
    log.innerHTML = STATE.messages.map((m) => `
      <div class="wr-msg ${m.sender_role === "ceo" ? "ceo" : ""}">
        <div class="wr-msg-meta">${esc(m.sender_name || "Equipo")} (${esc(m.sender_role || "staff")})</div>
        <div>${esc(m.text)}</div>
      </div>
    `).join("");
    log.scrollTop = log.scrollHeight;
  }

  function renderInvites() {
    const box = $("wrInvList");
    if (!box) return;
    box.innerHTML = (STATE.invites || []).map((inv) => `
      <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;padding:6px 9px;background:#1e293b;border-radius:8px;font-size:12px">
        <span>${esc(inv.staff_name)} · ${inv.revoked ? "REVOCADO" : "ACTIVO"}</span>
        ${inv.revoked ? "" : `<button class="wr-btn sm danger" data-rev-inv="${esc(inv.invite_id)}">Revocar</button>`}
      </div>
    `).join("");
    box.querySelectorAll("[data-rev-inv]").forEach((btn) => {
      btn.onclick = async () => {
        await api(`/api/rooms/${encodeURIComponent(STATE.roomId)}/invites/revoke`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ invite_id: btn.getAttribute("data-rev-inv") }),
        });
        await fetchState(false);
      };
    });
  }

  // ── CALLS (AUDIO/VIDEO + MANDATORY CONSENT + RECORDING) ──
  async function startLocalMedia(mode) {
    const constraints = { audio: true, video: mode === "video" };
    const stream = await navigator.mediaDevices.getUserMedia(constraints);
    STATE.localStream = stream;
    $("wrLocalVideo").srcObject = stream;
    $("wrCallStage").classList.add("open");
    $("wrRecordBtn").style.display = STATE.role === "ceo" ? "" : "none";
    $("wrCallStatus").textContent = mode === "video" ? "📹 En llamada (Video + Audio)" : "🎙️ En llamada (Solo Audio)";
    setupWebRtcSignaling(stream);
  }

  async function setupWebRtcSignaling(stream) {
    const { data: cfg } = await api(`/api/rooms/${encodeURIComponent(STATE.roomId)}/call_config`);
    if (!cfg || !cfg.ok) return;
    if (cfg.provider === "livekit") {
      $("wrCallStatus").textContent = "🟢 LiveKit Cloud conectado (config listo)";
      return;
    }
    const pc = new RTCPeerConnection({ iceServers: cfg.ice_servers || [] });
    STATE.pc = pc;
    stream.getTracks().forEach((tr) => pc.addTrack(tr, stream));
    pc.ontrack = (ev) => {
      let rem = $("wrRemoteVideo");
      if (!rem) {
        rem = document.createElement("video");
        rem.id = "wrRemoteVideo";
        rem.autoplay = true;
        rem.playsInline = true;
        $("wrVideosGrid").appendChild(rem);
      }
      rem.srcObject = ev.streams[0];
    };
    pc.onicecandidate = (ev) => {
      if (ev.candidate) {
        api(`/api/rooms/${encodeURIComponent(STATE.roomId)}/signal`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ from_peer: STATE.peerId, sig_type: "ice", payload: { candidate: ev.candidate } }),
        });
      }
    };
    if (STATE.signalTimer) clearInterval(STATE.signalTimer);
    STATE.signalTimer = setInterval(async () => {
      const { data } = await api(`/api/rooms/${encodeURIComponent(STATE.roomId)}/signals?peer_id=${encodeURIComponent(STATE.peerId)}&after_id=${STATE.lastSignalId}`);
      if (!data || !data.ok) return;
      STATE.lastSignalId = data.last_id || STATE.lastSignalId;
      for (const sig of (data.signals || [])) {
        if (!STATE.pc) continue;
        try {
          if (sig.sig_type === "offer") {
            await STATE.pc.setRemoteDescription(sig.payload.sdp);
            const ans = await STATE.pc.createAnswer();
            await STATE.pc.setLocalDescription(ans);
            api(`/api/rooms/${encodeURIComponent(STATE.roomId)}/signal`, {
              method: "POST",
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify({ from_peer: STATE.peerId, to_peer: sig.from_peer, sig_type: "answer", payload: { sdp: ans } }),
            });
          } else if (sig.sig_type === "answer") {
            await STATE.pc.setRemoteDescription(sig.payload.sdp);
          } else if (sig.sig_type === "ice" && sig.payload.candidate) {
            await STATE.pc.addIceCandidate(sig.payload.candidate);
          }
        } catch (_) {}
      }
    }, 1500);
    if (STATE.role === "ceo") {
      const offer = await pc.createOffer();
      await pc.setLocalDescription(offer);
      await api(`/api/rooms/${encodeURIComponent(STATE.roomId)}/signal`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ from_peer: STATE.peerId, sig_type: "offer", payload: { sdp: offer } }),
      });
    }
  }

  function hangupCall() {
    if (STATE.mediaRecorder && STATE.mediaRecorder.state !== "inactive") STATE.mediaRecorder.stop();
    if (STATE.localStream) STATE.localStream.getTracks().forEach((t) => t.stop());
    if (STATE.pc) STATE.pc.close();
    if (STATE.signalTimer) clearInterval(STATE.signalTimer);
    STATE.localStream = null;
    STATE.pc = null;
    $("wrCallStage").classList.remove("open");
    $("wrRecordBtn").style.display = "none";
  }

  function toggleRecording() {
    const btn = $("wrRecordBtn");
    if (STATE.mediaRecorder && STATE.mediaRecorder.state === "recording") {
      STATE.mediaRecorder.stop();
      btn.textContent = "⏺️ Grabar";
      return;
    }
    if (!STATE.localStream) return;
    STATE.recordedChunks = [];
    STATE.recStartedAt = Date.now();
    const mr = new MediaRecorder(STATE.localStream, { mimeType: MediaRecorder.isTypeSupported("video/webm") ? "video/webm" : "audio/webm" });
    mr.ondataavailable = (ev) => { if (ev.data && ev.data.size > 0) STATE.recordedChunks.push(ev.data); };
    mr.onstop = async () => {
      const blob = new Blob(STATE.recordedChunks, { type: mr.mimeType || "audio/webm" });
      const dur = Math.round((Date.now() - STATE.recStartedAt) / 1000);
      if (!STATE.activeSessionId) return;
      await fetch(`/api/rooms/${encodeURIComponent(STATE.roomId)}/sessions/${encodeURIComponent(STATE.activeSessionId)}/upload_recording?duration_sec=${dur}`, {
        method: "POST",
        credentials: "same-origin",
        headers: { "Content-Type": blob.type || "audio/webm" },
        body: blob,
      });
      $("wrReviewCallBtn").style.display = "";
      $("wrReviewModal").classList.add("open");
    };
    STATE.mediaRecorder = mr;
    mr.start(1000);
    btn.textContent = "⏹️ Detener";
  }

  function wireEvents() {
    $("wrRoomSelect").onchange = () => {
      const next = $("wrRoomSelect").value;
      if (next) {
        window.history.replaceState({}, "", `/room/${encodeURIComponent(next)}`);
        STATE.roomId = next;
        STATE.seq = 0;
        fetchState(false);
      }
    };
    $("wrNewRoomBtn").onclick = async () => {
      const title = window.prompt("Título de la nueva sala War Room:");
      if (!title) return;
      const { data } = await api("/api/rooms", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ title: title.trim() }),
      });
      if (data && data.ok) {
        window.location.href = `/room/${encodeURIComponent(data.room_id)}`;
      }
    };
    $("wrAutoCheckToggle").onchange = async () => {
      await api(`/api/rooms/${encodeURIComponent(STATE.roomId)}/settings`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ auto_checkmark: $("wrAutoCheckToggle").checked }),
      });
      await fetchState(true);
    };
    $("wrAddTaskBtn").onclick = async () => {
      const txt = $("wrNewTaskText").value.trim();
      if (!txt) return;
      const { data } = await api(`/api/rooms/${encodeURIComponent(STATE.roomId)}/tasks/add`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          text: txt,
          assigned_to: $("wrNewTaskWho").value.trim(),
          channel: $("wrNewTaskCh").value,
        }),
      });
      if (data && data.ok) {
        $("wrNewTaskText").value = "";
        await fetchState(false);
      }
    };
    $("wrAddStickyBtn").onclick = async () => {
      const txt = $("wrStickyText").value.trim();
      if (!txt) return;
      const offset = (STATE.stickies.size % 6) * 32;
      await api(`/api/rooms/${encodeURIComponent(STATE.roomId)}/stickies`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          text: txt,
          kind: $("wrStickyKind").value,
          pos_x: 40 + offset,
          pos_y: 40 + offset,
        }),
      });
      $("wrStickyText").value = "";
      await fetchState(true);
    };
    $("wrTabBoard").onclick = () => {
      $("wrTabBoard").classList.add("active");
      $("wrTabChat").classList.remove("active");
      $("wrBoardPanel").style.display = "";
      $("wrChatPanel").classList.remove("open");
    };
    $("wrTabChat").onclick = () => {
      $("wrTabChat").classList.add("active");
      $("wrTabBoard").classList.remove("active");
      $("wrBoardPanel").style.display = "none";
      $("wrChatPanel").classList.add("open");
    };
    $("wrChatForm").onsubmit = async (ev) => {
      ev.preventDefault();
      const txt = $("wrChatInput").value.trim();
      if (!txt) return;
      await api(`/api/rooms/${encodeURIComponent(STATE.roomId)}/chat`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ text: txt }),
      });
      $("wrChatInput").value = "";
      await fetchState(true);
    };
    $("wrInviteBtn").onclick = () => $("wrInviteModal").classList.add("open");
    $("wrInvCloseBtn").onclick = () => $("wrInviteModal").classList.remove("open");
    $("wrInvCreateBtn").onclick = async () => {
      const name = $("wrInvName").value.trim();
      if (!name) return;
      const { data } = await api(`/api/rooms/${encodeURIComponent(STATE.roomId)}/invites`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          staff_name: name,
          staff_email: $("wrInvEmail").value.trim(),
          staff_phone: $("wrInvPhone").value.trim(),
        }),
      });
      if (data && data.ok) {
        $("wrInvResult").textContent = "Enlace generado: " + (data.invite_url || data.invite_path);
        $("wrInvName").value = "";
        await fetchState(false);
      }
    };
    $("wrAudioCallBtn").onclick = () => { STATE.pendingCallMode = "audio"; $("wrConsentModal").classList.add("open"); };
    $("wrVideoCallBtn").onclick = () => { STATE.pendingCallMode = "video"; $("wrConsentModal").classList.add("open"); };
    $("wrConsentCancelBtn").onclick = () => $("wrConsentModal").classList.remove("open");
    $("wrConsentAcceptBtn").onclick = async () => {
      $("wrConsentModal").classList.remove("open");
      if (STATE.role === "ceo") {
        const { data } = await api(`/api/rooms/${encodeURIComponent(STATE.roomId)}/sessions/start`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ mode: STATE.pendingCallMode, consent_accepted: true }),
        });
        if (data && data.ok) STATE.activeSessionId = data.session_id;
      } else if (STATE.activeSessionId) {
        await api(`/api/rooms/${encodeURIComponent(STATE.roomId)}/sessions/${encodeURIComponent(STATE.activeSessionId)}/consent`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ accepted: true }),
        });
      }
      try {
        await startLocalMedia(STATE.pendingCallMode);
      } catch (err) {
        alert("No se pudo acceder a micrófono/cámara: " + (err && err.message || err));
      }
    };
    $("wrRecordBtn").onclick = toggleRecording;
    $("wrHangupBtn").onclick = hangupCall;
    $("wrMuteBtn").onclick = () => {
      if (!STATE.localStream) return;
      STATE.localStream.getAudioTracks().forEach((t) => { t.enabled = !t.enabled; });
    };
    $("wrCamToggleBtn").onclick = () => {
      if (!STATE.localStream) return;
      STATE.localStream.getVideoTracks().forEach((t) => { t.enabled = !t.enabled; });
    };
    $("wrReviewCallBtn").onclick = () => $("wrReviewModal").classList.add("open");
    $("wrReviewCloseBtn").onclick = () => $("wrReviewModal").classList.remove("open");
    $("wrProcessTranscriptBtn").onclick = async () => {
      if (!STATE.activeSessionId) {
        const s = await api(`/api/rooms/${encodeURIComponent(STATE.roomId)}/sessions/start`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ mode: "audio", consent_accepted: true }),
        });
        if (s.data && s.data.ok) STATE.activeSessionId = s.data.session_id;
      }
      const { data } = await api(`/api/rooms/${encodeURIComponent(STATE.roomId)}/sessions/${encodeURIComponent(STATE.activeSessionId)}/process`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ transcript: $("wrManualTranscript").value.trim() }),
      });
      if (data && data.ok) {
        STATE.lastProcessed = data;
        $("wrReviewBody").innerHTML =
          `<div style="padding:8px;background:#1e293b;border-radius:8px;white-space:pre-line"><b>Resumen:</b>\n${esc(data.summary_es)}</div>` +
          `<div style="padding:8px;background:#1e293b;border-radius:8px"><b>Tareas detectadas (${(data.tasks || []).length}):</b>` +
          (data.tasks || []).map((t) => `<div>• <b>${esc(t.assigned_to)}</b>: ${esc(t.title)}</div>`).join("") +
          `</div>`;
      }
    };
    $("wrDispatchAllBtn").onclick = async () => {
      if (!STATE.activeSessionId) return;
      const emails = $("wrDispatchEmails").value.split(",").map((e) => e.trim()).filter(Boolean);
      const { data } = await api(`/api/rooms/${encodeURIComponent(STATE.roomId)}/sessions/${encodeURIComponent(STATE.activeSessionId)}/dispatch`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          recipient_emails: emails,
          send_email: emails.length > 0,
          send_texts: true,
        }),
      });
      if (data && data.ok) {
        $("wrReviewModal").classList.remove("open");
        await fetchState(false);
        alert(`Listo: ${(data.created_tasks || []).length} tareas delegadas y guardadas en Memoria Ejecutiva.`);
      }
    };
    $("wrAuthForm").onsubmit = async (ev) => {
      ev.preventDefault();
      $("wrAuthErr").textContent = "";
      const { status, data } = await api("/api/auth/login", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ token: $("wrAuthPass").value.trim() }),
      });
      if (status === 200 && data && data.ok) {
        $("wrAuthModal").classList.remove("open");
        loadRoomsAndInit();
      } else {
        $("wrAuthErr").textContent = status === 429 ? "Demasiados intentos." : "Clave inválida.";
      }
    };
  }

  document.addEventListener("DOMContentLoaded", () => {
    wireEvents();
    loadRoomsAndInit();
  });
})();
