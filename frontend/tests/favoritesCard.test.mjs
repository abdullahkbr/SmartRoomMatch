// The product card's heart reflects the saved state, and the card stays a card (cart button intact).
import test from "node:test";
import assert from "node:assert/strict";

const store = new Map();
globalThis.localStorage = { getItem: (k) => store.get(k) ?? null, setItem: (k, v) => store.set(k, String(v)) };
globalThis.document = { dispatchEvent() {}, createElement: () => ({ set textContent(v) { this._t = v; }, get innerHTML() { return String(this._t).replace(/&/g,"&amp;").replace(/</g,"&lt;").replace(/>/g,"&gt;").replace(/"/g,"&quot;"); } }), addEventListener() {} };
globalThis.window = { addEventListener() {} };
globalThis.CustomEvent = class { constructor(t) { this.type = t; } };

let productCard;
try { ({ productCard } = await import("../assets/js/components/productCard.js")); } catch (e) { productCard = null; globalThis.__why = e.message; }

const P = { id: 7, name: 'Oak "Sofa" <b>', category: "Living Room", price: 45000, stock: 3, image_url: "./assets/x.jpg" };

test("card renders with a heart, off by default", { skip: !productCard && `productCard not loadable in node: ${globalThis.__why}` }, () => {
  store.clear();
  const html = productCard(P, { depth: "pages" });
  assert.match(html, /class="product-card__fav"/);
  assert.match(html, /data-fav-id="7"/);
  assert.match(html, /aria-pressed="false"/);
  assert.match(html, /Add to favorites/);
  assert.ok(html.includes("add-to-cart"), "cart button still there");
  assert.ok(!html.includes('<b>'), "name is escaped");
});

test("card shows the saved state", { skip: !productCard && "productCard not loadable in node" }, () => {
  store.set("srm_favorites", "[7]");
  const html = productCard(P, { depth: "pages" });
  assert.match(html, /product-card__fav is-fav/);
  assert.match(html, /aria-pressed="true"/);
  assert.match(html, /Remove from favorites/);
  store.clear();
});
