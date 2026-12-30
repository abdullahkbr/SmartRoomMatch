// cart.js with a stand-in localStorage and document: persistence, migration, events.
import test from "node:test";
import assert from "node:assert/strict";

const store = new Map();
globalThis.localStorage = {
  getItem: (k) => (store.has(k) ? store.get(k) : null),
  setItem: (k, v) => store.set(k, String(v)),
};
let events = 0;
globalThis.document = { dispatchEvent: () => { events += 1; } };
globalThis.CustomEvent = class { constructor(t) { this.type = t; } };

const { cart } = await import("../assets/js/components/cart.js");
const reset = () => { store.clear(); events = 0; };
const sofa = { id: 7, name: "Sofa", price: 45000, stock: 3 };

test("add, quantity and persistence", () => {
  reset();
  assert.equal(cart.add(sofa, 2).added, 2);
  assert.equal(cart.quantityOf(7), 2);
  assert.equal(cart.count, 2);
  assert.equal(cart.total, 90000);
  assert.equal(JSON.parse(store.get("srm_cart"))[0].quantity, 2);
});

test("adding again raises the same row, up to stock", () => {
  reset();
  cart.add(sofa, 2);
  const r = cart.add(sofa, 5);
  assert.deepEqual([r.added, r.capped], [1, true]);
  assert.equal(cart.items.length, 1);
  assert.equal(cart.quantityOf("7"), 3);
});

test("a blocked add stores nothing and fires no event", () => {
  reset();
  const r = cart.add({ id: 1, price: 5, stock: 0 });
  assert.equal(r.blocked, true);
  assert.equal(cart.items.length, 0);
  assert.equal(events, 0);
});

test("setQuantity / remove / clear fire cart:changed", () => {
  reset();
  cart.add(sofa, 1);
  const e0 = events;
  cart.setQuantity(7, 3);
  assert.equal(cart.quantityOf(7), 3);
  cart.setQuantity(7, 50);
  assert.equal(cart.quantityOf(7), 3);
  cart.remove("7");
  assert.equal(cart.has(7), false);
  cart.clear();
  assert.ok(events >= e0 + 4);
});

test("a cart saved by the old version (no quantity) loads as quantity 1", () => {
  reset();
  store.set("srm_cart", JSON.stringify([{ id: 5, name: "Chair", price: 8000 }]));
  assert.equal(cart.items[0].quantity, 1);
  assert.equal(cart.total, 8000);
  cart.add({ id: 5, name: "Chair", price: 8000 }, 1);
  assert.equal(cart.quantityOf(5), 2);
});

test("corrupt storage gives an empty cart, not a crash", () => {
  reset();
  store.set("srm_cart", "{not json");
  assert.deepEqual(cart.items, []);
  assert.equal(cart.count, 0);
});
