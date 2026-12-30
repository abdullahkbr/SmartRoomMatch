import test from "node:test";
import assert from "node:assert/strict";
import { MAX_FAVORITES, toId, normalize, add, remove, toggle, has, partition } from "../assets/js/utils/favoritesLogic.js";

test("ids: only positive whole numbers, strings and numbers are the same product", () => {
  assert.equal(toId(7), 7);
  assert.equal(toId("7"), 7);
  assert.equal(toId(" 12 "), 12);
  for (const bad of [0, -1, 1.5, "1.5", "abc", "7abc", "", null, undefined, NaN, {}, [], "2147483648", 2147483648, "1e3"])
    assert.equal(toId(bad), null, String(bad));
});

test("normalize: cleans junk, removes duplicates, keeps order, caps the size", () => {
  assert.deepEqual(normalize([3, "3", 5, "x", null, 5, 9, -2]), [3, 5, 9]);
  assert.deepEqual(normalize("garbage"), []);
  assert.deepEqual(normalize(null), []);
  assert.equal(normalize(Array.from({ length: 500 }, (_, i) => i + 1)).length, MAX_FAVORITES);
});

test("add: new ids are appended, a second add changes nothing (no duplicates)", () => {
  let r = add([], 7);
  assert.deepEqual([r.list, r.changed], [[7], true]);
  r = add(r.list, "7");
  assert.deepEqual([r.list, r.changed], [[7], false]);
  r = add(r.list, "nope");
  assert.deepEqual([r.list, r.changed], [[7], false]);
});

test("add stops at the cap and says so", () => {
  const full = Array.from({ length: MAX_FAVORITES }, (_, i) => i + 1);
  const r = add(full, 9999);
  assert.equal(r.changed, false);
  assert.equal(r.full, true);
  assert.equal(r.list.length, MAX_FAVORITES);
  assert.equal(add(full, 5).full, false); // already there: not "full"
});

test("remove and toggle", () => {
  assert.deepEqual(remove([1, 2, 3], "2"), { list: [1, 3], changed: true });
  assert.deepEqual(remove([1, 3], 2), { list: [1, 3], changed: false });
  let t = toggle([], 4);
  assert.deepEqual([t.list, t.favorite], [[4], true]);
  t = toggle(t.list, "4");
  assert.deepEqual([t.list, t.favorite], [[], false]);
  assert.equal(has([4], "4"), true);
});

test("partition: available / gone (server said so) / unknown (could not ask)", () => {
  const p = { id: 1, name: "Sofa" };
  const r = partition([1, 2, 3], [p, null, undefined]);
  assert.deepEqual(r.available, [p]);
  assert.deepEqual(r.gone, [2]);
  assert.deepEqual(r.unknown, [3]);
  assert.deepEqual(partition([], []), { available: [], gone: [], unknown: [] });
});
