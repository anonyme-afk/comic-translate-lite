/* AI Provider panel for Comic Translate.
 *
 * Injected by ct_injector.py into the application UI. It talks only to the
 * local relay, never to a third party directly:
 *
 *   GET  __CT_PROXY_BASE__/ct-proxy/config   current settings (key masked)
 *   POST __CT_PROXY_BASE__/ct-proxy/config   save provider, model, URL, key
 *   POST __CT_PROXY_BASE__/ct-proxy/test     really test the connection
 *
 * Plain ES5-compatible JavaScript, no dependencies, dark theme matching the
 * host application. __CT_PROXY_BASE__ is replaced with the real relay URL
 * when the file is installed.
 *
 * Closing behaviour (deliberate):
 * - Escape and clicks outside only close when nothing was typed; otherwise
 *   a confirmation is shown, so a stray key press never loses the input.
 * - Ctrl+Enter saves, even from a text field.
 */
(function () {
  "use strict";

  var BASE = "__CT_PROXY_BASE__";
  var state = { config: null, providers: [], dirty: false };
  var escapeHandler = null;

  function el(tag, attrs, children) {
    var node = document.createElement(tag);
    if (attrs) {
      Object.keys(attrs).forEach(function (key) {
        if (key === "text") node.textContent = attrs[key];
        else if (key === "style") node.setAttribute("style", attrs[key]);
        else if (key.slice(0, 2) === "on") node.addEventListener(key.slice(2), attrs[key]);
        else node.setAttribute(key, attrs[key]);
      });
    }
    (children || []).forEach(function (child) {
      node.appendChild(typeof child === "string" ? document.createTextNode(child) : child);
    });
    return node;
  }

  function api(path, options) {
    return fetch(BASE + path, options).then(function (response) {
      return response.text().then(function (text) {
        var data = {};
        try { data = text ? JSON.parse(text) : {}; } catch (e) { data = { message: text }; }
        if (!response.ok) {
          var detail = (data && data.error && (data.error.detail || data.error.message)) || data.message || response.status;
          throw new Error(String(detail));
        }
        return data;
      });
    });
  }

  function setStatus(text, tone) {
    var node = document.getElementById("ctp-status");
    if (!node) return;
    node.textContent = text;
    node.style.color = tone === "ok" ? "#4caf50" : tone === "err" ? "#e05a5a" : "#9a9a9a";
  }

  function markDirty() {
    state.dirty = true;
  }

  function fillProviders() {
    var select = document.getElementById("ctp-provider");
    if (!select) return;
    select.innerHTML = "";
    state.providers.forEach(function (item) {
      var option = document.createElement("option");
      option.value = item.id;
      option.textContent = item.label;
      select.appendChild(option);
    });
    if (state.config) select.value = state.config.provider_id;
  }

  function applyConfigToForm() {
    var cfg = state.config;
    if (!cfg) return;
    fillProviders();
    document.getElementById("ctp-model").value = cfg.model || "";
    document.getElementById("ctp-url").value = cfg.base_url || "";
    document.getElementById("ctp-url").placeholder = defaultUrl(cfg.provider_id) || "https://api.example.com/v1";
    var key = document.getElementById("ctp-key");
    key.value = "";
    key.placeholder = cfg.has_key
      ? "Stored key: " + cfg.key_hint + " (leave empty to keep it)"
      : "Paste your API key";
    document.getElementById("ctp-local").checked = !!cfg.allow_local;
    document.getElementById("ctp-storage").textContent = "Key storage: " + cfg.storage;
    state.dirty = false;
  }

  function findProvider(id) {
    for (var i = 0; i < state.providers.length; i++) {
      if (state.providers[i].id === id) return state.providers[i];
    }
    return null;
  }

  function defaultUrl(id) {
    var item = findProvider(id);
    return item ? item.default_base_url : "";
  }

  function onProviderChange() {
    var id = document.getElementById("ctp-provider").value;
    var urlInput = document.getElementById("ctp-url");
    var modelInput = document.getElementById("ctp-model");
    var previous = state.config ? state.config.provider_id : "";
    var item = findProvider(id);
    if (item) {
      // Picking another provider is explicit: show its default URL right
      // away instead of keeping a URL typed for the previous one.
      urlInput.value = item.default_base_url || "";
      urlInput.placeholder = item.default_base_url || "https://api.example.com/v1";
      if (item.default_model) modelInput.value = item.default_model;
    }
    markDirty();
  }

  function formPayload(includeKey) {
    var payload = {
      provider_id: document.getElementById("ctp-provider").value,
      model: document.getElementById("ctp-model").value.trim(),
      base_url: document.getElementById("ctp-url").value.trim(),
      allow_local: document.getElementById("ctp-local").checked
    };
    if (includeKey) {
      var key = document.getElementById("ctp-key").value.trim();
      if (key) payload.api_key = key;
    }
    return payload;
  }

  function testConnection() {
    setStatus("Testing…", "info");
    var button = document.getElementById("ctp-test");
    if (button) button.disabled = true;
    // The test uses what is on screen but does not save it: a test must never
    // overwrite the stored configuration behind the user's back.
    api("/ct-proxy/test", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(formPayload(true))
    }).then(function (result) {
      if (result.ok) {
        setStatus("✓ " + result.message + (result.details ? " " + result.details : ""), "ok");
      } else {
        var labels = {
          invalid_key: "Invalid API key.",
          model_not_found: "Model not found or unavailable.",
          bad_url: "Incorrect URL.",
          connection: "Connection error.",
          rate_limit: "Rate limit reached.",
          missing_config: "Configuration incomplete.",
          provider: "The provider returned an error.",
          protocol: "Protocol mismatch: check the provider type and URL."
        };
        var head = labels[result.kind] || "Unexpected error.";
        var detail = result.message && result.message.indexOf(head) === -1 ? " " + result.message : "";
        setStatus("✗ " + head + detail, "err");
      }
    }).catch(function (error) {
      setStatus("✗ " + error.message, "err");
    }).then(function () {
      if (button) button.disabled = false;
    });
  }

  function save() {
    setStatus("Saving…", "info");
    api("/ct-proxy/config", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(formPayload(true))
    }).then(function (config) {
      state.config = config;
      applyConfigToForm();
      setStatus("Saved. The next translation uses these settings.", "ok");
    }).catch(function (error) {
      setStatus("✗ " + error.message, "err");
    });
  }

  function closePanel(force) {
    if (!force && state.dirty) {
      var ok = window.confirm("Discard the changes you typed?");
      if (!ok) return;
    }
    var overlay = document.getElementById("ctp-overlay");
    if (overlay && overlay.parentNode) overlay.parentNode.removeChild(overlay);
    if (escapeHandler) {
      document.removeEventListener("keydown", escapeHandler);
      escapeHandler = null;
    }
    state.dirty = false;
  }

  function openPanel() {
    if (document.getElementById("ctp-overlay")) return;
    var style = "background:#1f1f1f;color:#dedede;border:1px solid #3a3a3a;border-radius:8px;padding:6px 10px;font:13px 'Segoe UI',Arial,sans-serif;";
    var label = "display:block;margin:10px 0 4px;font-size:12px;color:#b0b0b0;";
    var input = "width:100%;box-sizing:border-box;background:#151515;color:#dedede;border:1px solid #3a3a3a;border-radius:5px;padding:7px;font:13px 'Segoe UI',Arial,sans-serif;";

    var overlay = el("div", {
      id: "ctp-overlay",
      style: "position:fixed;inset:0;background:rgba(0,0,0,.55);z-index:2147483000;display:flex;align-items:center;justify-content:center;"
    }, [
      el("div", {
        id: "ctp-dialog",
        style: "width:520px;max-width:92vw;max-height:86vh;overflow:auto;background:#1d1d1d;border:1px solid #3a3a3a;border-radius:10px;padding:18px 20px;box-shadow:0 12px 40px rgba(0,0,0,.5);"
      }, [
        el("div", { style: "display:flex;justify-content:space-between;align-items:center;" }, [
          el("div", { text: "AI Provider", style: "font-size:16px;font-weight:600;" }),
          el("button", {
            text: "✕",
            title: "Close (Escape)",
            style: style + "cursor:pointer;",
            onclick: function () { closePanel(false); }
          })
        ]),
        el("div", {
          text: "Choose the provider used for translation, then your key, model and API URL.",
          style: "margin-top:6px;font-size:12px;color:#9a9a9a;"
        }),

        el("label", { text: "AI Provider", style: label }),
        el("select", { id: "ctp-provider", style: input, onchange: onProviderChange }),

        el("label", { text: "Model identifier", style: label }),
        el("input", {
          id: "ctp-model", style: input,
          placeholder: "e.g. gpt-4.1-mini or claude-sonnet-4-6",
          oninput: markDirty
        }),

        el("label", { text: "API base URL", style: label }),
        el("input", {
          id: "ctp-url", style: input,
          placeholder: "https://api.openai.com/v1",
          oninput: markDirty
        }),

        el("label", { text: "API key", style: label }),
        el("input", {
          id: "ctp-key", type: "password", style: input,
          placeholder: "Paste your API key",
          oninput: markDirty
        }),

        el("label", { style: "display:flex;align-items:center;gap:6px;margin-top:10px;font-size:12px;color:#b0b0b0;" }, [
          el("input", { id: "ctp-local", type: "checkbox", onchange: markDirty }),
          el("span", { text: "Allow local endpoints (localhost / private network)" })
        ]),

        el("div", { id: "ctp-storage", style: "margin-top:8px;font-size:11px;color:#777;" }),
        el("div", { id: "ctp-status", style: "margin-top:10px;min-height:18px;font-size:12px;" }),

        el("div", { style: "display:flex;gap:8px;margin-top:14px;align-items:center;" }, [
          el("button", { id: "ctp-test", text: "Test connection", style: style + "cursor:pointer;", onclick: testConnection }),
          el("button", { text: "Save", style: style + "cursor:pointer;border-color:#3d6b47;", onclick: save }),
          el("span", { text: "Ctrl+Enter to save · Esc to close", style: "margin-left:auto;font-size:11px;color:#777;" })
        ])
      ])
    ]);

    document.body.appendChild(overlay);

    // A click on the dark backdrop closes only when nothing was typed.
    overlay.addEventListener("click", function (event) {
      if (event.target === overlay) closePanel(false);
    });

    // Escape no longer discards typed text, and the listener is removed on
    // close so it never piles up across openings.
    escapeHandler = function (event) {
      if (event.key === "Escape") {
        event.stopPropagation();
        closePanel(false);
      } else if (event.key === "Enter" && (event.ctrlKey || event.metaKey)) {
        event.preventDefault();
        save();
      }
    };
    document.addEventListener("keydown", escapeHandler);

    if (state.config) applyConfigToForm();
    else setStatus("Loading…", "info");
    api("/ct-proxy/config").then(function (config) {
      state.config = config;
      state.providers = config.providers || [];
      applyConfigToForm();
      setStatus("", "info");
    }).catch(function (error) {
      setStatus("✗ Cannot reach the local relay (" + error.message + "). Is the launcher running?", "err");
    });
  }

  function install() {
    if (document.getElementById("ctp-button")) return;
    var button = el("button", {
      id: "ctp-button",
      text: "AI",
      title: "AI Provider settings",
      style: "position:fixed;left:12px;bottom:12px;z-index:2147482000;width:34px;height:34px;border-radius:17px;border:1px solid #3a3a3a;background:#242424;color:#dedede;font:600 12px 'Segoe UI',Arial,sans-serif;cursor:pointer;opacity:.85;",
      onclick: openPanel
    });
    document.body.appendChild(button);
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", install);
  } else {
    install();
  }
})();
