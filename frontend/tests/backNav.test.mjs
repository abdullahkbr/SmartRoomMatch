import { test } from "node:test";
import assert from "node:assert/strict";

import { BACK_PAGES, chooseBack, initBackNav, pageName } from "../assets/js/utils/backNav.js";

const SITE = "http://127.0.0.1:5500";
const at = (path) => `${SITE}${path}`;
const choose = (over = {}) =>
  chooseBack({
    referrer: at("/pages/products.html"),
    current: at("/pages/product-detail.html?id=3"),
    historyLength: 3,
    ...over,
  });

test("history is used when the previous page is another page of this site", () => {
  assert.equal(choose(), "history");
});

test("a direct visit has no referrer, so the fallback is used", () => {
  assert.equal(choose({ referrer: "" }), "fallback");
  assert.equal(choose({ referrer: undefined }), "fallback");
});

test("a page reached from another site never uses history", () => {
  assert.equal(choose({ referrer: "https://www.google.com/search?q=sofa" }), "fallback");
  // The backend is another origin (port 8000): the Safepay return lands here.
  assert.equal(choose({ referrer: "http://127.0.0.1:8000/api/payment/safepay/return" }), "fallback");
});

test("a link opened in a new tab has a referrer but one history entry", () => {
  assert.equal(choose({ historyLength: 1 }), "fallback");
  assert.equal(choose({ historyLength: 0 }), "fallback");
});

test("the same page again (a reload or self-link) is never a destination", () => {
  assert.equal(choose({ referrer: at("/pages/product-detail.html?id=9") }), "fallback");
});

test("history never returns to the payment-result page", () => {
  assert.equal(choose({ referrer: at("/pages/payment-result.html?order=5&status=success") }), "fallback");
});

test("pages can name further pages history must not return to", () => {
  const referrer = at("/pages/checkout.html");
  assert.equal(choose({ referrer, avoid: ["checkout.html"] }), "fallback");
  assert.equal(choose({ referrer }), "history");
});

test("unparseable addresses fall back instead of throwing", () => {
  assert.equal(choose({ referrer: "not a url" }), "fallback");
  assert.equal(choose({ current: "" }), "fallback");
});

test("pageName reads the file from a path", () => {
  assert.equal(pageName("/pages/Track-Order.html"), "track-order.html");
  assert.equal(pageName("/"), "index.html");
  assert.equal(pageName(""), "index.html");
  assert.equal(pageName("/index.html"), "index.html");
});

test("every page has a fallback inside the site, and none for home", () => {
  assert.equal(BACK_PAGES["index.html"], undefined);
  for (const [name, c] of Object.entries(BACK_PAGES)) {
    const target = c.fixed || c.fallback;
    assert.match(target, /^\.{1,2}\/[\w-]+\.html$/, name);
    assert.notEqual(pageName(target), name, `${name} must not fall back to itself`);
  }
});

test("the payment-result page always goes to a fixed page, never history", () => {
  assert.ok(BACK_PAGES["payment-result.html"].fixed);
  assert.equal(BACK_PAGES["payment-result.html"].fallback, undefined);
});

// ── The control itself, on a minimal document ──────────────────────────────

function fakeDoc({ referrer = "", withMount = true } = {}) {
  const added = [];
  const parent = {
    closest: () => null,
    insertBefore: (el, before) => added.push({ el, before }),
  };
  const crumb = { parentElement: parent };
  const listeners = {};
  const doc = {
    referrer,
    createElement: () => {
      const attrs = {};
      return {
        className: "",
        href: "",
        innerHTML: "",
        classList: { add() {} },
        setAttribute: (k, v) => (attrs[k] = v),
        attrs,
        addEventListener: (type, fn) => (listeners[type] = fn),
      };
    },
    querySelector: (sel) => {
      if (sel === "[data-site-back]") return null;
      if (sel === "[data-back-mount]") return null;
      return withMount ? crumb : null;
    },
  };
  return { doc, added, listeners, crumb };
}

const loc = (path) => ({ pathname: path, href: at(path) });

test("home gets no Back control", () => {
  const { doc, added } = fakeDoc();
  assert.equal(initBackNav({ doc, loc: loc("/index.html"), hist: { length: 3 } }), null);
  assert.equal(added.length, 0);
});

test("a page with nowhere to put it gets none", () => {
  const { doc } = fakeDoc({ withMount: false });
  assert.equal(initBackNav({ doc, loc: loc("/pages/about.html"), hist: { length: 3 } }), null);
});

test("the control is added once, above the breadcrumb, with an accessible name", () => {
  const { doc, added, crumb } = fakeDoc();
  const link = initBackNav({ doc, loc: loc("/pages/favorites.html"), hist: { length: 3 } });
  assert.equal(added.length, 1);
  assert.equal(added[0].before, crumb);
  assert.equal(link.href, "./products.html");
  assert.match(link.attrs["aria-label"], /previous page/i);
});

test("a plain click uses history when it is safe, and is left alone when it is not", () => {
  let backs = 0;
  const hist = { length: 4, back: () => backs++ };
  const safe = fakeDoc({ referrer: at("/pages/products.html") });
  const a = initBackNav({ doc: safe.doc, loc: loc("/pages/favorites.html"), hist });
  let prevented = false;
  safe.listeners.click({ button: 0, preventDefault: () => (prevented = true) });
  assert.equal(prevented, true);
  assert.equal(backs, 1);
  assert.ok(a);

  const direct = fakeDoc({ referrer: "" });
  initBackNav({ doc: direct.doc, loc: loc("/pages/favorites.html"), hist });
  prevented = false;
  direct.listeners.click({ button: 0, preventDefault: () => (prevented = true) });
  assert.equal(prevented, false, "the link then opens its fallback page");
  assert.equal(backs, 1);
});

test("a modified click is left to the browser", () => {
  let backs = 0;
  const { doc, listeners } = fakeDoc({ referrer: at("/pages/products.html") });
  initBackNav({ doc, loc: loc("/pages/favorites.html"), hist: { length: 4, back: () => backs++ } });
  for (const mod of [{ ctrlKey: true }, { metaKey: true }, { shiftKey: true }, { button: 1 }]) {
    listeners.click({ button: 0, preventDefault() { throw new Error("must not prevent"); }, ...mod });
  }
  assert.equal(backs, 0);
});

test("the payment-result control never listens for history", () => {
  const { doc, listeners } = fakeDoc({ referrer: at("/pages/checkout.html") });
  const link = initBackNav({ doc, loc: loc("/pages/payment-result.html"), hist: { length: 5, back() {} } });
  assert.equal(listeners.click, undefined);
  assert.equal(link.href, "./products.html");
  assert.equal(link.attrs["aria-label"], "Back to shop");
});
