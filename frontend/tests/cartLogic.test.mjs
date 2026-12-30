import test from "node:test";
import assert from "node:assert/strict";
import {
  MAX_QTY, limitFor, clampQty, normalize, addItem, setQuantity, removeItem,
  lineTotal, cartTotal, unitCount,
} from "../assets/js/utils/cartLogic.js";

const sofa = { id: 7, name: "Sofa", price: 45000, stock: 3 };
const lamp = { id: 8, name: "Lamp", price: 2500, stock: 50 };

test("limit is stock, never above MAX_QTY, 0 when sold out", () => {
  assert.equal(limitFor(sofa), 3);
  assert.equal(limitFor(lamp), MAX_QTY);
  assert.equal(limitFor({ stock: 0 }), 0);
  assert.equal(limitFor({ stock: -4 }), 0);
  assert.equal(limitFor({ stock: 2.9 }), 2);
  assert.equal(limitFor({ name: "no stock figure" }), MAX_QTY);
});

test("clampQty keeps 1..limit and repairs junk", () => {
  assert.equal(clampQty(0, sofa), 1);
  assert.equal(clampQty(-5, sofa), 1);
  assert.equal(clampQty(99, sofa), 3);
  assert.equal(clampQty("2", sofa), 2);
  assert.equal(clampQty("abc", sofa), 1);
  assert.equal(clampQty(NaN, sofa), 1);
  assert.equal(clampQty(2.7, sofa), 2);
});

test("old stored items without quantity become 1; junk rows are dropped", () => {
  const out = normalize([{ id: 1, price: 10 }, null, { price: 5 }, { id: 2, price: 1, quantity: 4 }]);
  assert.deepEqual(out.map((i) => [i.id, i.quantity]), [[1, 1], [2, 4]]);
  assert.deepEqual(normalize("garbage"), []);
});

test("adding a new product", () => {
  const r = addItem([], sofa, 2);
  assert.equal(r.items.length, 1);
  assert.equal(r.items[0].quantity, 2);
  assert.deepEqual([r.added, r.capped, r.blocked], [2, false, false]);
});

test("adding the same product raises quantity, no duplicate row", () => {
  let r = addItem([], lamp, 1);
  r = addItem(r.items, lamp, 2);
  assert.equal(r.items.length, 1);
  assert.equal(r.items[0].quantity, 3);
  // ids compare across string/number (DOM attributes are strings)
  r = addItem(r.items, { ...lamp, id: "8" }, 1);
  assert.equal(r.items.length, 1);
  assert.equal(r.items[0].quantity, 4);
});

test("stock caps the quantity and says so", () => {
  let r = addItem([], sofa, 5);
  assert.equal(r.items[0].quantity, 3);
  assert.equal(r.capped, true);
  assert.equal(r.added, 3);
  r = addItem(r.items, sofa, 1);          // already at the limit
  assert.equal(r.items[0].quantity, 3);
  assert.equal(r.added, 0);
  assert.equal(r.capped, true);
});

test("an out-of-stock product cannot be added", () => {
  const r = addItem([], { id: 9, price: 1, stock: 0 }, 1);
  assert.equal(r.blocked, true);
  assert.equal(r.items.length, 0);
  assert.equal(r.added, 0);
});

test("setQuantity clamps and only touches the named line", () => {
  const items = addItem(addItem([], sofa, 1).items, lamp, 1).items;
  let out = setQuantity(items, 7, 10);
  assert.equal(out.find((i) => i.id === 7).quantity, 3);
  assert.equal(out.find((i) => i.id === 8).quantity, 1);
  out = setQuantity(items, "8", 0);
  assert.equal(out.find((i) => i.id === 8).quantity, 1);
  assert.equal(setQuantity(items, 999, 3).length, 2);
});

test("remove works with string or number ids", () => {
  const items = addItem(addItem([], sofa, 1).items, lamp, 1).items;
  assert.equal(removeItem(items, "7").length, 1);
  assert.equal(removeItem(items, 8)[0].id, 7);
});

test("totals use quantity", () => {
  const items = addItem(addItem([], sofa, 2).items, lamp, 4).items;
  assert.equal(lineTotal(items[0]), 90000);
  assert.equal(cartTotal(items), 90000 + 10000);
  assert.equal(unitCount(items), 6);
  assert.equal(cartTotal([]), 0);
});

test("inputs are not mutated", () => {
  const items = Object.freeze([Object.freeze({ ...sofa, quantity: 1 })]);
  assert.doesNotThrow(() => addItem(items, sofa, 1));
  assert.doesNotThrow(() => setQuantity(items, 7, 2));
  assert.equal(items[0].quantity, 1);
});
