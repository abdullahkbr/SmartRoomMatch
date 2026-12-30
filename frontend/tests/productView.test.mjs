import test from "node:test";
import assert from "node:assert/strict";
import { parseProductId, stockState, loadOutcome, LOW_STOCK } from "../assets/js/utils/productView.js";
import { limitFor, addItem } from "../assets/js/utils/cartLogic.js";

test("only whole positive ids are accepted", () => {
  assert.equal(parseProductId("7"), 7);
  assert.equal(parseProductId(" 42 "), 42);
  assert.equal(parseProductId("2147483647"), 2147483647);
  for (const bad of [null, undefined, "", " ", "0", "-1", "1.5", "1e3", "7abc", "abc", "2147483648", "99999999999", "０７", "7;drop"])
    assert.equal(parseProductId(bad), null, String(bad));
  assert.equal(parseProductId(7), null); // URL values are strings
});

test("stock messages", () => {
  assert.deepEqual(stockState(0), { kind: "out", label: "Out of stock", canBuy: false, max: 0 });
  assert.equal(stockState(-3).kind, "out");
  assert.equal(stockState(1).label, "Only 1 left in stock");
  assert.equal(stockState(LOW_STOCK).label, `Only ${LOW_STOCK} left in stock`);
  assert.equal(stockState(LOW_STOCK + 1).label, "In stock");
  assert.equal(stockState(500).kind, "in");
  assert.equal(stockState("4").label, "Only 4 left in stock"); // numeric strings from JSON edge cases
});

test("buying is only offered on a real stock figure", () => {
  for (const s of [0, -1, null, undefined, "", "n/a", NaN]) {
    const st = stockState(s);
    assert.equal(st.canBuy, false, String(s));
    assert.equal(st.max, 0);
  }
  assert.equal(stockState(null).kind, "unknown");
  assert.equal(stockState(3).canBuy, true);
});

test("stepper maximum is the stock, capped at the cart ceiling (UC-06 agreement)", () => {
  assert.equal(stockState(3).max, 3);
  assert.equal(stockState(500).max, 20);
  for (const n of [0, 1, 3, 5, 6, 20, 21, 500])
    assert.equal(stockState(n).max, limitFor({ stock: n }), `stock ${n}`);
  // what the page allows is what the cart accepts
  const r = addItem([], { id: 1, price: 1, stock: 3 }, stockState(3).max);
  assert.equal(r.items[0].quantity, 3);
  assert.equal(r.capped, false);
});

test("lookup outcomes: gone vs unreachable", () => {
  assert.equal(loadOutcome({ status: 404 }), "gone");
  assert.equal(loadOutcome({ status: 422 }), "gone");
  assert.equal(loadOutcome({ status: 500 }), "unreachable");
  assert.equal(loadOutcome({ status: 503 }), "unreachable");
  assert.equal(loadOutcome({ code: "network_error", status: 0 }), "unreachable");
  assert.equal(loadOutcome(new Error("x")), "unreachable");
  assert.equal(loadOutcome(null), "unreachable");
});

test("fetchProductById: null only when the product is gone; other failures throw", async () => {
  const { fetchProductById } = await import("../assets/js/api/productsApi.js");
  const reply = (status, body) => async () => ({ ok: status < 400, status, json: async () => body });
  globalThis.fetch = reply(200, { id: 7, name: "Sofa", stock: 3 });
  assert.equal((await fetchProductById(7)).stock, 3);
  globalThis.fetch = reply(404, { detail: "Product '7' not found." });
  assert.equal(await fetchProductById(7), null);
  globalThis.fetch = reply(422, { detail: [{ loc: ["path", "product_id"], msg: "bad", type: "x" }] });
  assert.equal(await fetchProductById("abc"), null);
  globalThis.fetch = reply(500, { detail: "boom" });
  await assert.rejects(() => fetchProductById(7));
  globalThis.fetch = async () => { throw new TypeError("Failed to fetch"); };
  await assert.rejects(() => fetchProductById(7), (e) => e.code === "network_error");
});
