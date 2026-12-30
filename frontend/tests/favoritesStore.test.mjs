// favorites.js (the browser store) and its coexistence with the cart, on a stand-in localStorage.
import test from "node:test";
import assert from "node:assert/strict";

const store = new Map();
let blocked = false;
globalThis.localStorage = {
  getItem: (k) => (store.has(k) ? store.get(k) : null),
  setItem: (k, v) => { if (blocked) throw new Error("blocked"); store.set(k, String(v)); },
};
const events = [];
globalThis.document = { dispatchEvent: (e) => events.push(e.type) };
globalThis.CustomEvent = class { constructor(t) { this.type = t; } };
globalThis.window = { addEventListener: () => {} };

const { favorites } = await import("../assets/js/components/favorites.js");
const { cart } = await import("../assets/js/components/cart.js");
const reset = () => { store.clear(); events.length = 0; blocked = false; };

test("add / remove / toggle persist and fire favorites:changed", () => {
  reset();
  assert.equal(favorites.toggle(7).favorite, true);
  assert.deepEqual(favorites.ids, [7]);
  assert.equal(favorites.has("7"), true);
  assert.equal(favorites.count, 1);
  assert.deepEqual(JSON.parse(store.get("srm_favorites")), [7]);
  assert.equal(favorites.toggle("7").favorite, false);
  assert.deepEqual(favorites.ids, []);
  assert.deepEqual(events, ["favorites:changed", "favorites:changed"]);
});

test("adding the same product twice never duplicates and fires no second event", () => {
  reset();
  favorites.add(5); favorites.add("5"); favorites.add(5);
  assert.deepEqual(favorites.ids, [5]);
  assert.equal(events.length, 1);
});

test("persistence: a new 'page load' reads what was saved", async () => {
  reset();
  favorites.add(3); favorites.add(9);
  const again = await import("../assets/js/components/favorites.js?reload=1"); // a fresh module instance, same storage
  assert.deepEqual(again.favorites.ids, [3, 9]);
});

test("damaged storage reads as empty; junk entries are dropped", () => {
  reset();
  store.set("srm_favorites", "{not json");
  assert.deepEqual(favorites.ids, []);
  store.set("srm_favorites", JSON.stringify([2, "x", 2, null, 4, -1]));
  assert.deepEqual(favorites.ids, [2, 4]);
});

test("blocked storage: the change is refused honestly, not pretended", () => {
  reset();
  blocked = true;
  const r = favorites.toggle(8);
  assert.deepEqual([r.saved, r.favorite], [false, false]);
  assert.equal(favorites.count, 0);
  assert.equal(events.length, 0);
});

test("favorites and cart are independent (UC-06 regression)", () => {
  reset();
  const sofa = { id: 7, name: "Sofa", price: 45000, stock: 3 };
  favorites.add(7);
  assert.equal(cart.add(sofa, 2).added, 2);
  assert.deepEqual(favorites.ids, [7]);            // adding to cart keeps the favourite
  assert.equal(cart.quantityOf(7), 2);
  cart.remove(7);
  assert.deepEqual(favorites.ids, [7]);            // removing from cart keeps it
  favorites.remove(7);
  cart.add(sofa, 1);
  assert.equal(cart.quantityOf(7), 1);             // removing the favourite leaves the cart alone
  cart.clear();
  favorites.add(7);
  assert.deepEqual(favorites.ids, [7]);            // clearing the cart (after an order) keeps favourites
  assert.ok(store.has("srm_cart") && store.has("srm_favorites"));
});
