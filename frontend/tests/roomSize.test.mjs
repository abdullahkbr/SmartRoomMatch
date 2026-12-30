// Room size parsing and unit conversion.  Run:  node --test frontend/tests/roomSize.test.mjs
import { test } from "node:test";
import assert from "node:assert/strict";

import {
  FT_M, toMetres, fromMetres, convertInput, parseRoomSize, formatFloor,
} from "../assets/js/utils/roomSize.js";

const close = (a, b, eps = 1e-6) => assert.ok(Math.abs(a - b) < eps, `${a} ≉ ${b}`);

test("feet to metres and back", () => {
  close(toMetres(12, "ft"), 3.6576);
  close(toMetres(3.5, "m"), 3.5);
  close(fromMetres(3.6576, "ft"), 12);
  close(fromMetres(toMetres(14, "ft"), "ft"), 14);
});

test("switching units converts what is typed", () => {
  assert.equal(convertInput("12", "ft", "m"), "3.7");
  assert.equal(convertInput("3.7", "m", "ft"), "12.1");
  assert.equal(convertInput("10", "ft", "ft"), "10");
  assert.equal(convertInput("", "ft", "m"), "");          // blank stays blank
  assert.equal(convertInput("abc", "ft", "m"), "abc");    // not a number: untouched
});

test("empty size is allowed and means no size", () => {
  assert.deepEqual(parseRoomSize({}, "ft"), { metres: null, error: "" });
  assert.deepEqual(parseRoomSize({ width: " ", length: "", height: "" }, "m"), { metres: null, error: "" });
});

test("a valid size comes back in metres", () => {
  const { metres, error } = parseRoomSize({ width: "12", length: "14", height: "10" }, "ft");
  assert.equal(error, "");
  close(metres[0], 12 * FT_M); close(metres[1], 14 * FT_M); close(metres[2], 10 * FT_M);
});

test("ceiling height is optional", () => {
  const { metres, error } = parseRoomSize({ width: "3", length: "4" }, "m");
  assert.equal(error, "");
  assert.deepEqual(metres, [3, 4, null]);
});

test("width and length go together", () => {
  const r = parseRoomSize({ width: "12" }, "ft");
  assert.equal(r.metres, null);
  assert.equal(r.field, "length");
  assert.match(r.error, /both width and length/);
});

for (const [label, raw, field, pattern] of [
  ["zero", { width: "0", length: "4" }, "width", /greater than zero/],
  ["negative", { width: "3", length: "-4" }, "length", /greater than zero/],
  ["too small", { width: "1", length: "4" }, "width", /between 1.5 m and 20 m/],
  ["too large", { width: "3", length: "40" }, "length", /between 1.5 m and 20 m/],
  ["ceiling too low", { width: "3", length: "4", height: "1.5" }, "height", /Ceiling height/],
  ["ceiling too high", { width: "3", length: "4", height: "9" }, "height", /between 2 m and 6 m/],
]) {
  test(`rejects ${label}`, () => {
    const r = parseRoomSize(raw, "m");
    assert.equal(r.metres, null);
    assert.equal(r.field, field);
    assert.match(r.error, pattern);
  });
}

test("limits are reported in the unit being typed", () => {
  const r = parseRoomSize({ width: "80", length: "14" }, "ft");
  assert.match(r.error, /between 4.9 ft and 65.6 ft/);
});

test("a value the browser could not read is called out", () => {
  const r = parseRoomSize({ width: "", length: "14" }, "ft", { width: true });
  assert.equal(r.field, "width");
  assert.match(r.error, /must be a number/);
});

test("floor label in the shopper's unit", () => {
  assert.equal(formatFloor([12 * FT_M, 14 * FT_M], "ft"), "12 × 14 ft");
  assert.equal(formatFloor([3.66, 4.27], "m"), "3.7 × 4.3 m");
});
