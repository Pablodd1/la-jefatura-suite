/* Minimalist Executive Auth Gate for El Jefesito / La Jefatura.
 * Intercepts 401 API responses and renders a clean passphrase sign-in modal
 * that exchanges the workspace token for an HttpOnly session cookie via /api/auth/login.
 */
(function () {
  if (window.__ljAuthGateInstalled) return;
  window.__ljAuthGateInstalled = true;

  let modalShown = false;

  function createModal(errText) {
    if (modalShown) {
      const errEl = document.getElementById("ljAuthGateErr");
      if (errEl && errText) errEl.textContent = errText;
      return;
    }
    modalShown = true;
    const backdrop = document.createElement("div");
    backdrop.id = "ljAuthGateModal";
    backdrop.setAttribute("role", "dialog");
    backdrop.setAttribute("aria-modal", "true");
    backdrop.setAttribute("aria-label", "Acceso Privado");
    backdrop.style.cssText =
      "position:fixed;inset:0;z-index:999999;background:rgba(9,13,20,0.88);backdrop-filter:blur(10px);" +
      "display:flex;align-items:center;justify-content:center;padding:20px;font-family:system-ui,-apple-system,sans-serif;";

    const card = document.createElement("form");
    card.style.cssText =
      "width:100%;max-width:380px;background:#111827;color:#f3f4f6;border:1px solid rgba(255,255,255,0.14);" +
      "border-radius:16px;padding:28px;box-shadow:0 24px 60px rgba(0,0,0,0.55);";

    const title = document.createElement("h2");
    title.textContent = "Acceso Privado";
    title.style.cssText = "margin:0 0 6px;font-size:20px;font-weight:700;letter-spacing:-0.01em;";

    const desc = document.createElement("p");
    desc.textContent = "Ingresa tu clave de acceso ejecutiva para continuar.";
    desc.style.cssText = "margin:0 0 18px;font-size:13px;color:#9ca3af;line-height:1.45;";

    const label = document.createElement("label");
    label.htmlFor = "ljAuthGateInput";
    label.textContent = "Clave de acceso";
    label.style.cssText = "display:block;font-size:12px;font-weight:600;color:#d1d5db;margin-bottom:6px;";

    const input = document.createElement("input");
    input.id = "ljAuthGateInput";
    input.type = "password";
    input.autocomplete = "current-password";
    input.placeholder = "Token / clave";
    input.required = true;
    input.style.cssText =
      "width:100%;box-sizing:border-box;padding:11px 13px;border-radius:10px;border:1px solid rgba(255,255,255,0.18);" +
      "background:#0b1120;color:#f9fafb;font-size:14px;outline:none;margin-bottom:10px;";

    const err = document.createElement("div");
    err.id = "ljAuthGateErr";
    err.textContent = errText || "";
    err.style.cssText = "min-height:18px;font-size:12px;color:#f87171;margin-bottom:10px;";

    const btn = document.createElement("button");
    btn.type = "submit";
    btn.textContent = "Entrar";
    btn.style.cssText =
      "width:100%;padding:11px 16px;border:none;border-radius:10px;background:#23d9b0;color:#052e2b;" +
      "font-size:14px;font-weight:700;cursor:pointer;";

    card.appendChild(title);
    card.appendChild(desc);
    card.appendChild(label);
    card.appendChild(input);
    card.appendChild(err);
    card.appendChild(btn);
    backdrop.appendChild(card);
    document.body.appendChild(backdrop);
    setTimeout(function () { input.focus(); }, 60);

    card.addEventListener("submit", function (ev) {
      ev.preventDefault();
      err.textContent = "";
      btn.disabled = true;
      btn.textContent = "Verificando…";
      window.__ljOrigFetch("/api/auth/login", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        credentials: "same-origin",
        body: JSON.stringify({ token: input.value.trim() }),
      })
        .then(function (r) {
          return r.json().then(function (d) { return { status: r.status, data: d }; });
        })
        .then(function (res) {
          if (res.status === 200 && res.data && res.data.ok) {
            backdrop.remove();
            modalShown = false;
            window.location.reload();
          } else {
            err.textContent =
              res.status === 429
                ? "Demasiados intentos. Espera unos minutos."
                : "Clave inválida. Intenta de nuevo.";
            btn.disabled = false;
            btn.textContent = "Entrar";
          }
        })
        .catch(function () {
          err.textContent = "Error de conexión.";
          btn.disabled = false;
          btn.textContent = "Entrar";
        });
    });
  }

  const origFetch = window.fetch.bind(window);
  window.__ljOrigFetch = origFetch;
  window.fetch = function (input, init) {
    const urlStr = typeof input === "string" ? input : (input && input.url) || "";
    const isApi = urlStr.indexOf("/api/") === 0 || urlStr.indexOf(window.location.origin + "/api/") === 0;
    const isLogin = urlStr.indexOf("/api/auth/login") !== -1;
    const opts = Object.assign({}, init || {});
    if (isApi && !opts.credentials) opts.credentials = "same-origin";
    return origFetch(input, opts).then(function (resp) {
      if (resp && resp.status === 401 && isApi && !isLogin) {
        createModal("Sesión requerida.");
      }
      return resp;
    });
  };
})();
