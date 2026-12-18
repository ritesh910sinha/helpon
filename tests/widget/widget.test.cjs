// Browser-level tests for src/helpon/api/static/widget.js, run with: npm test
const { test } = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const { JSDOM } = require("jsdom");

const WIDGET = fs.readFileSync(path.join(__dirname, "../../src/helpon/api/static/widget.js"), "utf8");

function sse(events) {
  return events.map((e) => `data: ${JSON.stringify(e)}\n\n`).join("");
}

async function setup({ config = {}, theme, attrTheme, bodyStyle = "", rootStyle = "", events } = {}) {
  const dom = new JSDOM(`<!DOCTYPE html><html style="${rootStyle}"><body style="${bodyStyle}">
    <button id="ask" data-helpon-ask="Tell me about it">Ask</button></body></html>`,
    { url: "https://shop.example/product.html", runScripts: "outside-only" });
  const { window } = dom;
  window.TextDecoder = TextDecoder;
  const calls = [];
  window.fetch = async (url, opts) => {
    calls.push({ url, opts });
    if (String(url).includes("/widget/config")) {
      return new Response(JSON.stringify({ name: "Test store", language: "en", greeting: "Hi!",
        starter_prompts: { product: ["Tell me about {name}"], default: ["Help me"] }, currency: "USD", ...config }));
    }
    return new Response(sse(events || [{ token: "Hello" }, { done: true, session_id: "s1", sources: [] }]));
  };
  window.eval(WIDGET);
  const w = window.Helpon.init({ apiUrl: "https://chat.example", siteKey: "pk_test",
    page: { type: "product", sku: "WS07", name: "Juliana" }, theme, attrTheme });
  await w.ready;
  const host = window.document.getElementById("helpon-root");
  return { window, w, host, root: host.shadowRoot, calls };
}

const v = (host, name) => host.style.getPropertyValue(name);

test("renders with defaults and exposes ::part names", async () => {
  const { root, window } = await setup();
  assert.ok(root.querySelector('[part="launcher"]'));
  assert.equal(root.querySelector('[part="header-title"]').textContent, "Test store");
  assert.ok(root.querySelector('[part="chip"]').textContent.includes("Juliana"));
  assert.ok(window.Helpon.parts.includes("card-price"));
});

test("theme layers: tenant < data-theme < init; empty values never override", async () => {
  const { host } = await setup({
    config: { theme: { colors: { primary: "#111111", text: "#222222" }, radius: "4px" } },
    attrTheme: { colors: { primary: "#333333", text: "" } },
    theme: { radius: "0px" },
  });
  assert.equal(v(host, "--hp-primary"), "#333333");   // data-theme beats tenant
  assert.equal(v(host, "--hp-text"), "#222222");      // empty string ignored
  assert.equal(v(host, "--hp-radius"), "0px");        // init() beats everything
});

test("legacy theme_color still works", async () => {
  const { host } = await setup({ config: { theme_color: "#abcdef" } });
  assert.equal(v(host, "--hp-primary"), "#abcdef");
});

test("font_family inherit uses the page font", async () => {
  const { host } = await setup({ bodyStyle: "font-family: Georgia, serif", theme: { font_family: "inherit" } });
  assert.match(v(host, "--hp-font"), /Georgia/);
});

test("custom CSS goes inside the shadow root as CSS text only", async () => {
  const css = ".card{border:3px solid gold}</style><script>alert(1)</script>";
  const { root } = await setup({ theme: { custom_css: css } });
  const style = root.querySelector('style[data-helpon="custom"]');
  assert.equal(style.textContent, css);
  assert.equal(root.querySelector("script"), null);    // never parsed as HTML
});

test("values cannot break out of a CSS declaration", async () => {
  const { host } = await setup({ theme: { colors: { primary: "red;} body{display:none" } } });
  assert.ok(!v(host, "--hp-primary").includes(";"));
  assert.ok(!v(host, "--hp-primary").includes("}"));
});

test("launcher, header and panel options", async () => {
  const { root } = await setup({ theme: {
    launcher: { label: "Spør oss", position: "left", icon_url: "https://cdn.example/i.png" },
    header: { title: "Myntia", subtitle: "Svar på sekunder", logo_url: "javascript:alert(1)" },
  } });
  assert.equal(root.querySelector('[part="launcher-label"]').textContent, "Spør oss");
  assert.ok(root.querySelector(".wrap").classList.contains("left"));
  assert.equal(root.querySelector('[part="launcher-icon"]').src, "https://cdn.example/i.png");
  assert.equal(root.querySelector('[part="header-logo"]'), null);   // javascript: URL rejected
  assert.equal(root.querySelector('[part="header-subtitle"]').textContent, "Svar på sekunder");
});

test("hidden launcher: chat opens only through ask buttons", async () => {
  const { root, window } = await setup({ theme: { launcher: { show: false } } });
  assert.equal(root.querySelector('[part="launcher"]').style.display, "none");
  window.document.getElementById("ask").click();
  assert.ok(root.querySelector('[part="panel"]').classList.contains("open"));
});

test("Hyvä/Tailwind auto theme reads the page's CSS variable", async () => {
  const { host } = await setup({ rootStyle: "--color-primary: #0f766e", theme: { auto: { enabled: true } } });
  assert.equal(v(host, "--hp-primary"), "#0f766e");
});

const SOURCES = [1, 2, 3, 4, 5].map((i) => ({ index: i, type: "product", title: `Product ${i}`,
  url: `https://shop.example/p${i}.html`, image_url: `https://shop.example/p${i}.jpg`, price: 10 * i, in_stock: i !== 2 }));

async function answerWithCards(theme) {
  const ctx = await setup({ theme, events: [
    { token: "Try Product 1 [1], Product 2 [2], Product 3 [3] and Product 4 [4] <img src=x onerror=alert(1)>" },
    { done: true, session_id: "s1", sources: SOURCES }] });
  await ctx.w.send("what goes with it?");
  return ctx;
}

test("cards: grid layout, max, price/stock toggles, button label", async () => {
  const { root } = await answerWithCards({ cards: { layout: "grid", max: 2, show_price: false, button_label: "Se produktet" } });
  const cards = root.querySelectorAll('[part="card"]');
  assert.equal(cards.length, 2);
  assert.ok(root.querySelector('[part="cards"]').classList.contains("grid"));
  assert.equal(root.querySelector('[part="card-price"]'), null);
  assert.equal(root.querySelector('[part="card-button"]').textContent, "Se produktet");
  assert.equal(root.querySelectorAll('[part="card-stock"]')[1].textContent, "Out of stock");
});

test("answers are escaped (no HTML injection from the model)", async () => {
  const { root } = await answerWithCards({});
  const bot = [...root.querySelectorAll('[part~="message-bot"]')].pop();
  assert.equal(bot.querySelector("img"), null);
  assert.ok(bot.innerHTML.includes("&lt;img"));
});

test("unknown layout falls back to list; carousel works", async () => {
  let { root } = await answerWithCards({ cards: { layout: "bogus" } });
  assert.ok(root.querySelector('[part="cards"]').classList.contains("list"));
  ({ root } = await answerWithCards({ cards: { layout: "carousel" } }));
  assert.ok(root.querySelector('[part="cards"]').classList.contains("carousel"));
});

test("data-theme on the script tag (Magento module) is read", async () => {
  const dom = new JSDOM("<!DOCTYPE html><html><body></body></html>",
    { url: "https://shop.example/", runScripts: "outside-only" });
  const { window } = dom;
  if (window.document.readyState === "loading") {
    await new Promise((r) => window.document.addEventListener("DOMContentLoaded", r));
  }
  window.TextDecoder = TextDecoder;
  window.fetch = async () => new Response(JSON.stringify({ name: "S", starter_prompts: {} }));
  const s = window.document.createElement("script");
  s.setAttribute("data-site-key", "pk");
  s.setAttribute("data-api-url", "https://chat.example");
  s.setAttribute("data-theme", JSON.stringify({ colors: { primary: "#8a6d1d" } }));
  window.document.body.appendChild(s);
  Object.defineProperty(window.document, "currentScript", { value: s, configurable: true });
  window.eval(WIDGET);
  await window.Helpon._widget.ready;
  assert.equal(window.document.getElementById("helpon-root").style.getPropertyValue("--hp-primary"), "#8a6d1d");
});

// ---------------------------------------------------------------- conversation memory
const CARD_SOURCES = [{ index: 1, type: "product", title: "Juliana Tee", url: "https://shop.example/juliana.html",
  image_url: "https://shop.example/j.jpg", price: 42, snippet: "long text that is not saved" }];

async function reload(window) {
  window.document.getElementById("helpon-root").remove();
  const w = window.Helpon.init({ apiUrl: "https://chat.example", siteKey: "pk_test",
    page: { type: "product", sku: "WS07", name: "Juliana" } });
  await w.ready;
  return { w, root: window.document.getElementById("helpon-root").shadowRoot };
}

test("conversation, cards and open state survive a page reload", async () => {
  const { window, w, calls } = await setup({ events: [{ token: "See [1]" },
    { done: true, session_id: "s1", sources: CARD_SOURCES }] });
  w.open();
  await w.send("Tell me about it");
  const saved = JSON.parse(window.localStorage.getItem("helpon:pk_test"));
  assert.equal(saved.session_id, "s1");
  assert.equal(saved.messages.length, 2);
  assert.equal(saved.messages[1].sources[0].snippet, undefined);   // only card fields are kept

  const again = await reload(window);
  const msgs = [...again.root.querySelectorAll(".msg")].map((m) => m.textContent);
  assert.deepEqual(msgs, ["Hi!", "Tell me about it", "See 1"]);
  assert.equal(again.root.querySelectorAll('[part="card"]').length, 1);
  assert.ok(again.root.querySelector(".panel").classList.contains("open"));
  assert.equal(again.root.querySelector(".chips").style.display, "none");

  await again.w.send("And in white?");                            // same server session continues
  const body = JSON.parse(calls[calls.length - 1].opts.body);
  assert.equal(body.session_id, "s1");
});

test("closed panel stays closed after reload; New chat clears the conversation", async () => {
  const { window, w } = await setup();
  w.open();
  await w.send("Hi there");
  w.close();
  const again = await reload(window);
  assert.ok(!again.root.querySelector(".panel").classList.contains("open"));
  again.root.querySelector('[part="new-chat"]').click();
  const msgs = [...again.root.querySelectorAll(".msg")].map((m) => m.textContent);
  assert.deepEqual(msgs, ["Hi!"]);
  const saved = JSON.parse(window.localStorage.getItem("helpon:pk_test"));
  assert.equal(saved.session_id, null);
  assert.equal(saved.messages.length, 0);
});

test("a conversation older than 24 hours is not restored", async () => {
  const { window, w } = await setup();
  await w.send("Old question");
  const saved = JSON.parse(window.localStorage.getItem("helpon:pk_test"));
  saved.t = Date.now() - 25 * 60 * 60 * 1000;
  window.localStorage.setItem("helpon:pk_test", JSON.stringify(saved));
  const again = await reload(window);
  const msgs = [...again.root.querySelectorAll(".msg")].map((m) => m.textContent);
  assert.deepEqual(msgs, ["Hi!"]);
});
