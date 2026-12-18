/*!
 * Helpon chat widget: one script, any website.
 *
 *   <script src="https://chat.example.com/widget/widget.js" defer></script>
 *   <script>
 *     window.addEventListener("load", function () {
 *       Helpon.init({
 *         apiUrl: "https://chat.example.com",
 *         siteKey: "pk_...",
 *         page: { type: "product", sku: "WS07", name: "Juliana Short-Sleeve Tee" },  // optional
 *         theme: { colors: { primary: "#8a6d1d" }, font_family: "inherit" }        // optional
 *       });
 *     });
 *   </script>
 *
 * Any element with data-helpon-ask opens the chat; its value (if any) is sent as the question:
 *   <button data-helpon-ask="Tell me about this coin">Ask about this coin</button>
 *
 * THEMING (later layers override earlier ones; empty values are ignored):
 *   1. built-in defaults  2. tenant theme from the API (config/tenants.yaml)
 *   3. data-theme='{...}' on the script tag (e.g. from Magento admin)  4. Helpon.init({theme})
 * Everything renders in a Shadow DOM. Store CSS can still style it on purpose through parts:
 *   #helpon-root::part(card) { border-radius: 0 }   (see PARTS below)
 * or with theme.custom_css, which is injected inside the widget.
 *
 * Answers are HTML-escaped before the little formatting we allow (bold, citations, line breaks).
 */
(function () {
  "use strict";
  if (window.Helpon && window.Helpon._loaded) return;

  var TEXT = {
    en: { launcher: "Ask us", placeholder: "Ask a question…", send: "Send", close: "Close chat",
          error: "Sorry, something went wrong. Please try again.", busy: "Please wait a moment and try again.",
          inStock: "In stock", outOfStock: "Out of stock", title: "Shopping assistant", newChat: "New chat" },
    no: { launcher: "Spør oss", placeholder: "Still et spørsmål…", send: "Send", close: "Lukk chat",
          error: "Beklager, noe gikk galt. Prøv igjen.", busy: "Vent litt og prøv igjen.",
          inStock: "På lager", outOfStock: "Utsolgt", title: "Kundeassistent", newChat: "Ny samtale" }
  };

  // Names stores can target with ::part(...). Keep stable: they are a public styling API.
  var PARTS = ["launcher", "launcher-icon", "launcher-label", "panel", "header", "header-logo",
    "header-title", "header-subtitle", "new-chat", "close", "log", "message", "message-bot", "message-user",
    "chips", "chip", "form", "input", "send", "cards", "card", "card-image", "card-body",
    "card-title", "card-price", "card-stock", "card-button"];

  var DEFAULT_THEME = {
    colors: {
      primary: "#1f6feb", on_primary: "#ffffff", text: "#1d1d1f", background: "#ffffff",
      surface: "#f6f7f9", bot_bubble: "#ffffff", bot_text: "", user_bubble: "", user_text: "",
      border: "#e4e6ea", muted: "#6b7280"
    },
    font_family: "-apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Helvetica, Arial, sans-serif",
    font_size: "14px",
    radius: "12px",
    shadow: true,
    panel: { width: "380px", height: "560px" },
    launcher: { show: true, label: "", position: "right", offset_x: "20px", offset_y: "20px", icon_url: "" },
    header: { title: "", subtitle: "", logo_url: "" },
    cards: { layout: "list", image_ratio: "1 / 1", show_price: true, show_stock: true, button_label: "", max: 3 },
    custom_css: "",
    auto: { enabled: false, primary_var: "--color-primary", use_page_font: true }
  };

  // The conversation survives page loads and new tabs of the same shop (localStorage), for as long as
  // the server keeps its history (24 h). "New chat" clears it. Kept small: last MAX_SAVED messages,
  // and for cards only the fields a card shows.
  var HISTORY_MS = 24 * 60 * 60 * 1000, MAX_SAVED = 30;
  var storage = {
    get: function (k) { try { return window.localStorage.getItem(k); } catch (e) { return null; } },
    set: function (k, v) { try { window.localStorage.setItem(k, v); } catch (e) { /* private mode, full */ } },
    remove: function (k) { try { window.localStorage.removeItem(k); } catch (e) { /* ignore */ } }
  };
  var CARD_FIELDS = ["index", "type", "url", "title", "image_url", "price", "in_stock"];

  function esc(s) {
    return String(s).replace(/[&<>"']/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
    });
  }

  function format(text) {
    return esc(text)
      .replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>")
      .replace(/\[(\d{1,2})\]/g, '<sup class="cite">$1</sup>')
      .replace(/\n/g, "<br>");
  }

  function safeUrl(u) {
    if (!u) return null;
    try {
      var x = new URL(u, window.location.href);
      return x.protocol === "https:" || x.protocol === "http:" ? x.href : null;
    } catch (e) { return null; }
  }

  function isObject(v) { return v && typeof v === "object" && !Array.isArray(v); }

  // Deep merge where null/undefined/"" never override (an empty admin field means "use the default").
  function mergeTheme(base, extra) {
    var out = {};
    Object.keys(base).forEach(function (k) { out[k] = isObject(base[k]) ? mergeTheme(base[k], {}) : base[k]; });
    if (!isObject(extra)) return out;
    Object.keys(extra).forEach(function (k) {
      var v = extra[k];
      if (v === null || v === undefined || v === "") return;
      out[k] = isObject(v) && isObject(out[k]) ? mergeTheme(out[k], v) : v;
    });
    return out;
  }

  function cssValue(v) {
    // custom properties accept almost anything; block characters that could end a declaration
    return String(v).replace(/[;{}<>]/g, "");
  }

  var CSS = [
    ":host{all:initial;font-family:var(--hp-font);font-size:var(--hp-font-size);color:var(--hp-text)}",
    "*{box-sizing:border-box;font-family:inherit}",
    ".launcher{position:fixed;bottom:var(--hp-offset-y);right:var(--hp-offset-x);z-index:2147483000;border:0;",
    "border-radius:999px;padding:12px 18px;display:flex;align-items:center;gap:8px;background:var(--hp-primary);",
    "color:var(--hp-on-primary);font-size:15px;font-weight:600;cursor:pointer;box-shadow:var(--hp-shadow)}",
    ".launcher img{width:22px;height:22px;object-fit:contain}",
    ".panel{position:fixed;bottom:var(--hp-offset-y);right:var(--hp-offset-x);z-index:2147483001;",
    "width:var(--hp-panel-w);height:var(--hp-panel-h);max-height:calc(100vh - 40px);max-width:calc(100vw - 20px);",
    "display:none;flex-direction:column;background:var(--hp-bg);color:var(--hp-text);",
    "border-radius:var(--hp-radius);overflow:hidden;box-shadow:var(--hp-shadow)}",
    ".left .launcher,.left .panel{right:auto;left:var(--hp-offset-x)}",
    ".panel.open{display:flex}",
    ".head{display:flex;align-items:center;gap:10px;padding:12px 14px;background:var(--hp-primary);color:var(--hp-on-primary)}",
    ".head img{height:28px;max-width:90px;object-fit:contain}",
    ".titles{flex:1;min-width:0}.title{font-weight:700;font-size:15px;display:block}",
    ".subtitle{display:block;font-size:12px;opacity:.85}",
    ".x{background:transparent;border:0;color:inherit;font-size:22px;line-height:1;cursor:pointer}",
    ".renew{font-size:18px;opacity:.85}.renew:hover{opacity:1}",
    ".log{flex:1;overflow-y:auto;padding:14px;display:flex;flex-direction:column;gap:10px;background:var(--hp-surface)}",
    ".msg{max-width:88%;padding:9px 12px;border-radius:calc(var(--hp-radius) * .8);line-height:1.45;word-wrap:break-word}",
    ".bot{align-self:flex-start;background:var(--hp-bot-bg);color:var(--hp-bot-text);border:1px solid var(--hp-border)}",
    ".me{align-self:flex-end;background:var(--hp-user-bg);color:var(--hp-user-text)}",
    ".cite{color:var(--hp-muted);font-size:10px;margin-left:1px}",
    ".dots::after{content:'…';animation:blink 1s infinite}@keyframes blink{50%{opacity:.2}}",
    ".chips{display:flex;flex-wrap:wrap;gap:6px;padding:8px 14px;background:var(--hp-surface)}",
    ".chip{border:1px solid var(--hp-primary);color:var(--hp-primary);background:var(--hp-bg);border-radius:999px;",
    "padding:6px 11px;font-size:13px;cursor:pointer}.chip:hover{background:var(--hp-primary);color:var(--hp-on-primary)}",
    /* cards: list (default) */
    ".cards{display:flex;flex-direction:column;gap:8px;align-self:stretch}",
    ".card{display:flex;gap:10px;align-items:center;padding:8px;background:var(--hp-bg);border:1px solid var(--hp-border);",
    "border-radius:calc(var(--hp-radius) * .8);text-decoration:none;color:inherit}.card:hover{border-color:var(--hp-primary)}",
    ".card img{width:56px;aspect-ratio:var(--hp-card-ratio);object-fit:cover;border-radius:6px;background:#eee;flex:none}",
    ".card-body{display:flex;flex-direction:column;gap:2px;min-width:0}",
    ".card .t{font-size:13px;font-weight:600}.card .p{font-size:13px}",
    ".badge{font-size:11px}.ok{color:#15803d}.no{color:#b91c1c}",
    ".btn{align-self:flex-start;margin-top:4px;font-size:12px;font-weight:600;padding:4px 10px;",
    "border-radius:calc(var(--hp-radius) * .6);background:var(--hp-primary);color:var(--hp-on-primary)}",
    /* cards: grid and carousel use vertical cards */
    ".cards.grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr))}",
    ".cards.carousel{flex-direction:row;overflow-x:auto;scroll-snap-type:x mandatory;padding-bottom:4px}",
    ".cards.grid .card,.cards.carousel .card{flex-direction:column;align-items:stretch}",
    ".cards.carousel .card{flex:0 0 150px;scroll-snap-align:start}",
    ".cards.grid .card img,.cards.carousel .card img{width:100%}",
    "form{display:flex;gap:8px;padding:10px;border-top:1px solid var(--hp-border);background:var(--hp-bg)}",
    "input{flex:1;border:1px solid var(--hp-border);border-radius:calc(var(--hp-radius) * .6);padding:9px 10px;",
    "font-size:14px;color:var(--hp-text);background:var(--hp-bg);outline-color:var(--hp-primary)}",
    "button.send{border:0;border-radius:calc(var(--hp-radius) * .6);padding:0 14px;background:var(--hp-primary);",
    "color:var(--hp-on-primary);font-weight:600;cursor:pointer}",
    "button[disabled]{opacity:.6;cursor:default}",
    "@media (max-width:480px){.panel{right:0!important;left:0!important;bottom:0;width:100vw;max-width:100vw;",
    "height:85vh;max-height:85vh;border-radius:var(--hp-radius) var(--hp-radius) 0 0}}"
  ].join("");

  function Widget(opts) {
    this.apiUrl = String(opts.apiUrl || "").replace(/\/+$/, "");
    this.siteKey = opts.siteKey;
    this.page = opts.page || {};
    this.themeOverrides = [opts.attrTheme || {}, opts.theme || {}];
    this.config = { language: "en", greeting: "", starter_prompts: {}, currency: "" };
    this.busy = false;
    this.sessionKey = "helpon:" + this.siteKey;
    this.state = this.loadState();
  }

  Widget.prototype.loadState = function () {
    var empty = { session_id: null, messages: [], open: false, t: Date.now() };
    try {
      var st = JSON.parse(storage.get(this.sessionKey) || "null");
      if (!st || typeof st !== "object" || !Array.isArray(st.messages)) return empty;
      if (Date.now() - (st.t || 0) > HISTORY_MS) { storage.remove(this.sessionKey); return empty; }
      return st;
    } catch (e) { return empty; }
  };

  Widget.prototype.saveState = function () {
    this.state.t = Date.now();
    this.state.messages = this.state.messages.slice(-MAX_SAVED);
    storage.set(this.sessionKey, JSON.stringify(this.state));
  };

  Widget.prototype.remember = function (msg) {
    this.state.messages.push(msg);
    this.saveState();
  };

  Widget.prototype.t = function (key) {
    var lang = (this.config.language || "en").slice(0, 2);
    return (TEXT[lang] || TEXT.en)[key];
  };

  Widget.prototype.init = function () {
    var self = this;
    if (!self.apiUrl || !self.siteKey) { console.warn("Helpon: apiUrl and siteKey are required"); return; }
    return fetch(self.apiUrl + "/api/v1/widget/config?site_key=" + encodeURIComponent(self.siteKey))
      .then(function (r) { if (!r.ok) throw new Error("config " + r.status); return r.json(); })
      .then(function (cfg) { self.config = cfg; })
      .catch(function (e) { console.warn("Helpon: widget disabled (" + e.message + ")"); self.disabled = true; })
      .then(function () { if (!self.disabled) { self.theme = self.resolveTheme(); self.build(); self.bindAskButtons(); } });
  };

  Widget.prototype.resolveTheme = function () {
    var tenant = this.config.theme || {};
    if (this.config.theme_color) tenant = mergeTheme({ colors: { primary: this.config.theme_color } }, tenant);
    var theme = mergeTheme(DEFAULT_THEME, tenant);
    this.themeOverrides.forEach(function (o) { theme = mergeTheme(theme, o); });
    if (theme.auto && theme.auto.enabled) {
      // e.g. Hyvä / Tailwind themes that expose their colours as CSS variables
      var root = window.getComputedStyle(document.documentElement);
      var primary = theme.auto.primary_var ? root.getPropertyValue(theme.auto.primary_var).trim() : "";
      if (primary) theme.colors.primary = primary;
      if (theme.auto.use_page_font) theme.font_family = "inherit";
    }
    return theme;
  };

  Widget.prototype.applyTheme = function (host) {
    var th = this.theme, c = th.colors;
    var font = th.font_family === "inherit"
      ? (window.getComputedStyle(document.body).fontFamily || DEFAULT_THEME.font_family)
      : th.font_family;
    var vars = {
      "--hp-primary": c.primary, "--hp-on-primary": c.on_primary, "--hp-text": c.text,
      "--hp-bg": c.background, "--hp-surface": c.surface, "--hp-bot-bg": c.bot_bubble,
      "--hp-bot-text": c.bot_text || c.text, "--hp-user-bg": c.user_bubble || c.primary,
      "--hp-user-text": c.user_text || c.on_primary, "--hp-border": c.border, "--hp-muted": c.muted,
      "--hp-font": font, "--hp-font-size": th.font_size, "--hp-radius": th.radius,
      "--hp-panel-w": th.panel.width, "--hp-panel-h": th.panel.height,
      "--hp-offset-x": th.launcher.offset_x, "--hp-offset-y": th.launcher.offset_y,
      "--hp-shadow": th.shadow ? "0 10px 40px rgba(0,0,0,.22)" : "none",
      "--hp-card-ratio": th.cards.image_ratio
    };
    Object.keys(vars).forEach(function (k) { host.style.setProperty(k, cssValue(vars[k])); });
  };

  Widget.prototype.el = function (tag, cls, part, text) {
    var e = document.createElement(tag);
    if (cls) e.className = cls;
    if (part) e.setAttribute("part", part);
    if (text !== undefined) e.textContent = text;
    return e;
  };

  Widget.prototype.build = function () {
    var self = this, th = this.theme;
    var host = document.createElement("div");
    host.id = "helpon-root";
    document.body.appendChild(host);
    this.applyTheme(host);
    var root = host.attachShadow({ mode: "open" });
    var style = document.createElement("style");
    style.textContent = CSS;
    root.appendChild(style);
    if (th.custom_css) {
      var custom = document.createElement("style");
      custom.setAttribute("data-helpon", "custom");
      custom.textContent = String(th.custom_css);   // textContent: CSS only, never HTML
      root.appendChild(custom);
    }
    var wrap = this.el("div", th.launcher.position === "left" ? "wrap left" : "wrap");
    root.appendChild(wrap);

    // launcher
    var launcher = this.el("button", "launcher", "launcher");
    launcher.type = "button";
    var iconUrl = safeUrl(th.launcher.icon_url);
    if (iconUrl) {
      var icon = this.el("img", "", "launcher-icon");
      icon.src = iconUrl;
      icon.alt = "";
      launcher.appendChild(icon);
    }
    var label = th.launcher.label || this.t("launcher");
    launcher.appendChild(this.el("span", "", "launcher-label", label));
    launcher.setAttribute("aria-label", label);
    if (th.launcher.show === false) launcher.style.display = "none";
    wrap.appendChild(launcher);

    // panel
    var panel = this.el("div", "panel", "panel");
    panel.setAttribute("role", "dialog");
    panel.setAttribute("aria-modal", "false");
    var title = th.header.title || this.config.name || this.t("title");
    panel.setAttribute("aria-label", title);
    var head = this.el("div", "head", "header");
    var logoUrl = safeUrl(th.header.logo_url);
    if (logoUrl) {
      var logo = this.el("img", "", "header-logo");
      logo.src = logoUrl;
      logo.alt = "";
      head.appendChild(logo);
    }
    var titles = this.el("div", "titles");
    titles.appendChild(this.el("span", "title", "header-title", title));
    if (th.header.subtitle) titles.appendChild(this.el("span", "subtitle", "header-subtitle", th.header.subtitle));
    head.appendChild(titles);
    var newBtn = this.el("button", "x renew", "new-chat", "\u21bb");
    newBtn.type = "button";
    newBtn.title = this.t("newChat");
    newBtn.setAttribute("aria-label", this.t("newChat"));
    head.appendChild(newBtn);
    var closeBtn = this.el("button", "x", "close", "\u00d7");
    closeBtn.type = "button";
    closeBtn.setAttribute("aria-label", this.t("close"));
    head.appendChild(closeBtn);
    panel.appendChild(head);

    this.log = this.el("div", "log", "log");
    this.log.setAttribute("role", "log");
    this.log.setAttribute("aria-live", "polite");
    panel.appendChild(this.log);
    this.chips = this.el("div", "chips", "chips");
    panel.appendChild(this.chips);
    var form = this.el("form", "", "form");
    this.input = this.el("input", "", "input");
    this.input.type = "text";
    this.input.maxLength = 2000;
    this.input.autocomplete = "off";
    this.input.placeholder = this.t("placeholder");
    this.input.setAttribute("aria-label", this.t("placeholder"));
    this.sendBtn = this.el("button", "send", "send", this.t("send"));
    this.sendBtn.type = "submit";
    form.appendChild(this.input);
    form.appendChild(this.sendBtn);
    panel.appendChild(form);
    wrap.appendChild(panel);

    this.root = root;
    this.host = host;
    this.panel = panel;
    this.launcher = launcher;

    launcher.addEventListener("click", function () { self.open(); });
    closeBtn.addEventListener("click", function () { self.close(); });
    newBtn.addEventListener("click", function () { self.reset(); });
    form.addEventListener("submit", function (e) {
      e.preventDefault();
      var q = self.input.value.trim();
      if (q) { self.input.value = ""; self.send(q); }
    });
    root.addEventListener("keydown", function (e) { if (e.key === "Escape") self.close(); });

    this.restore();
  };

  // greeting + saved conversation (or starter chips when there is none)
  Widget.prototype.restore = function () {
    var self = this;
    this.log.innerHTML = "";
    if (this.config.greeting) this.addMessage("bot", format(this.config.greeting));
    this.state.messages.forEach(function (m) {
      if (m.who === "me") { self.addMessage("me", esc(m.text)); return; }
      self.addMessage("bot", format(m.text));
      if (m.sources && m.sources.length) self.renderCards(m.sources, m.text);
    });
    if (this.state.messages.length) this.chips.style.display = "none";
    else this.renderChips();
    if (this.state.open) this.open(null, { focus: false });
  };

  Widget.prototype.reset = function () {
    storage.remove(this.sessionKey);
    this.state = { session_id: null, messages: [], open: true, t: Date.now() };
    this.saveState();
    this.restore();
    this.input.focus();
  };

  Widget.prototype.renderChips = function () {
    var self = this;
    var sp = this.config.starter_prompts || {};
    var list = (this.page.type === "product" && this.page.name && sp.product) ? sp.product : (sp["default"] || []);
    this.chips.innerHTML = "";
    list.slice(0, 3).forEach(function (tpl) {
      var text = tpl.replace(/\{name\}/g, self.page.name || "");
      var b = self.el("button", "chip", "chip", text);
      b.type = "button";
      b.addEventListener("click", function () { self.send(text); });
      self.chips.appendChild(b);
    });
    this.chips.style.display = list.length ? "flex" : "none";
  };

  Widget.prototype.bindAskButtons = function () {
    var self = this;
    document.addEventListener("click", function (e) {
      var el = e.target && e.target.closest ? e.target.closest("[data-helpon-ask]") : null;
      if (!el) return;
      e.preventDefault();
      self.open(el.getAttribute("data-helpon-ask") || "");
    });
  };

  Widget.prototype.open = function (prompt, opts) {
    if (!this.panel) return;
    this.panel.classList.add("open");
    this.launcher.style.display = "none";
    this.log.scrollTop = this.log.scrollHeight;
    // reopening after a page load must not pop up the phone keyboard
    if (!opts || opts.focus !== false) this.input.focus();
    if (!this.state.open) { this.state.open = true; this.saveState(); }
    if (prompt) this.send(prompt);
  };

  Widget.prototype.close = function () {
    if (!this.panel) return;
    this.panel.classList.remove("open");
    if (this.theme.launcher.show !== false) this.launcher.style.display = "";
    this.launcher.focus();
    this.state.open = false;
    this.saveState();
  };

  Widget.prototype.addMessage = function (who, html) {
    var div = this.el("div", "msg " + who, "message " + (who === "me" ? "message-user" : "message-bot"));
    div.innerHTML = html;
    this.log.appendChild(div);
    this.log.scrollTop = this.log.scrollHeight;
    return div;
  };

  Widget.prototype.setBusy = function (busy) {
    this.busy = busy;
    this.sendBtn.disabled = busy;
  };

  Widget.prototype.send = function (text) {
    var self = this;
    if (this.busy) return;
    this.setBusy(true);
    this.chips.style.display = "none";
    this.addMessage("me", esc(text));
    this.remember({ who: "me", text: text });
    var bubble = this.addMessage("bot", '<span class="dots"></span>');
    var answer = "";
    var body = { message: text, session_id: this.state.session_id || undefined };
    if (this.page && (this.page.type || this.page.sku)) body.context = this.page;

    return fetch(this.apiUrl + "/api/v1/widget/chat/stream", {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-Site-Key": this.siteKey },
      body: JSON.stringify(body)
    }).then(function (res) {
      if (res.status === 429) throw new Error("busy");
      if (!res.ok || !res.body) throw new Error("http " + res.status);
      return self.readEvents(res.body, function (ev) {
        if (ev.token) {
          answer += ev.token;
          bubble.innerHTML = format(answer);
          self.log.scrollTop = self.log.scrollHeight;
        } else if (ev.error) {
          bubble.innerHTML = esc(ev.error);
        } else if (ev.done) {
          if (ev.session_id) self.state.session_id = ev.session_id;
          self.renderCards(ev.sources || [], answer);
          self.remember({ who: "bot", text: answer, sources: (ev.sources || []).filter(function (x) {
            return x && x.type === "product";
          }).map(function (x) {
            var o = {};
            CARD_FIELDS.forEach(function (k) { if (x[k] !== undefined && x[k] !== null) o[k] = x[k]; });
            return o;
          }) });
        }
      });
    }).catch(function (e) {
      bubble.innerHTML = esc(e.message === "busy" ? self.t("busy") : self.t("error"));
    }).then(function () { self.setBusy(false); });
  };

  Widget.prototype.readEvents = function (stream, onEvent) {
    var reader = stream.getReader();
    var decoder = new TextDecoder();
    var buffer = "";
    function pump() {
      return reader.read().then(function (r) {
        if (r.done) return;
        buffer += decoder.decode(r.value, { stream: true });
        var parts = buffer.split("\n\n");
        buffer = parts.pop();
        parts.forEach(function (part) {
          part.split("\n").forEach(function (line) {
            if (line.indexOf("data: ") === 0) {
              try { onEvent(JSON.parse(line.slice(6))); } catch (e) { /* ignore broken event */ }
            }
          });
        });
        return pump();
      });
    }
    return pump();
  };

  Widget.prototype.price = function (value) {
    if (typeof value !== "number") return "";
    try {
      if (this.config.currency) {
        return new Intl.NumberFormat(this.config.language || "en",
          { style: "currency", currency: this.config.currency }).format(value);
      }
    } catch (e) { /* unknown currency code */ }
    return value.toFixed(2);
  };

  Widget.prototype.renderCards = function (sources, answer) {
    var self = this, opt = this.theme.cards;
    var seen = {};
    // only products the answer cites ([1], [2] ...) or names: an answer about delivery
    // shouldn't show a random product just because it was retrieved
    var cited = {};
    (answer || "").replace(/\[(\d{1,2})\]/g, function (m, n) { cited[n] = true; return m; });
    var text = (answer || "").toLowerCase();
    var mentioned = function (s) { return !!s.title && text.indexOf(String(s.title).toLowerCase()) !== -1; };
    var max = Math.max(1, Math.min(parseInt(opt.max, 10) || 3, 6));
    var products = sources.filter(function (s) {
      var url = safeUrl(s.url);
      if (!cited[String(s.index)] && !mentioned(s)) return false;
      if (s.type !== "product" || !url || !s.title || seen[url]) return false;
      seen[url] = true;
      return true;
    }).slice(0, max);
    if (!products.length) return;
    var layout = ["list", "grid", "carousel"].indexOf(opt.layout) !== -1 ? opt.layout : "list";
    var wrap = this.el("div", "cards " + layout, "cards");
    products.forEach(function (p) {
      var a = self.el("a", "card", "card");
      a.href = safeUrl(p.url);
      a.target = "_top";
      var img = safeUrl(p.image_url);
      if (img) {
        var image = self.el("img", "", "card-image");
        image.src = img;
        image.alt = "";
        image.loading = "lazy";
        a.appendChild(image);
      }
      var body = self.el("div", "card-body", "card-body");
      body.appendChild(self.el("span", "t", "card-title", p.title));
      if (opt.show_price !== false && typeof p.price === "number") {
        body.appendChild(self.el("span", "p", "card-price", self.price(p.price)));
      }
      if (opt.show_stock !== false && typeof p.in_stock === "boolean") {
        body.appendChild(self.el("span", "badge " + (p.in_stock ? "ok" : "no"), "card-stock",
          self.t(p.in_stock ? "inStock" : "outOfStock")));
      }
      if (opt.button_label) body.appendChild(self.el("span", "btn", "card-button", opt.button_label));
      a.appendChild(body);
      wrap.appendChild(a);
    });
    this.log.appendChild(wrap);
    this.log.scrollTop = this.log.scrollHeight;
  };

  function parseJsonAttr(el, name) {
    try { return JSON.parse(el.getAttribute(name) || "null") || {}; } catch (e) { return {}; }
  }

  window.Helpon = {
    _loaded: true,
    parts: PARTS.slice(),
    init: function (opts) {
      var w = new Widget(opts || {});
      window.Helpon._widget = w;
      w.ready = w.init();
      return w;
    },
    open: function (prompt) { if (window.Helpon._widget) window.Helpon._widget.open(prompt); }
  };

  // Zero-code setup (no inline script needed, which keeps strict CSP setups like Hyvä happy):
  //   <script src=".../widget.js" data-site-key="pk_..." data-api-url="https://..."
  //           data-page='{"type":"product","sku":"WS07","name":"Juliana"}'
  //           data-theme='{"colors":{"primary":"#8a6d1d"},"cards":{"layout":"grid"}}' defer></script>
  var current = document.currentScript;
  if (current && current.getAttribute("data-site-key")) {
    var page = parseJsonAttr(current, "data-page");
    if (!Object.keys(page).length) page = window.helponPage || {};
    var attrTheme = parseJsonAttr(current, "data-theme");
    var start = function () {
      window.Helpon.init({
        apiUrl: current.getAttribute("data-api-url") || new URL(current.src).origin,
        siteKey: current.getAttribute("data-site-key"),
        page: page,
        attrTheme: attrTheme
      });
    };
    if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start);
    else start();
  }
})();
