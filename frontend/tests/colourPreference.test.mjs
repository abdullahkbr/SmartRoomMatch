import test from "node:test";
import assert from "node:assert/strict";
import { matchesColour } from "../assets/js/components/furniturePanel.js";

const brown = { id: 1, color: "Brown" };
const grey = { id: 2, color: "Grey" };
const unknown = { id: 3, color: null };

test("no preference keeps every product, including ones without a colour", () => {
  for (const p of [brown, grey, unknown]) assert.equal(matchesColour(p, ""), true);
  assert.equal(matchesColour(unknown, undefined), true);
});

test("a preference keeps only products of exactly that colour", () => {
  assert.equal(matchesColour(brown, "Brown"), true);
  assert.equal(matchesColour(grey, "Brown"), false);
});

test("a product with no recorded colour is not shown under a colour preference", () => {
  assert.equal(matchesColour(unknown, "Brown"), false);
});

test("matching is exact, as the backend filter is", () => {
  assert.equal(matchesColour(brown, "brown"), false);
});
