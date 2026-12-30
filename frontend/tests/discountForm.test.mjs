import { test } from "node:test";
import assert from "node:assert/strict";

import {
  STATUS,
  discountPayload,
  pickableProducts,
  toIso,
  toLocalInput,
} from "../assets/js/utils/discountForm.js";

const filled = { product_id: "7", discount_type: "percent", value: "20", is_active: true, starts_at: "", ends_at: "" };

test("a new discount sends the product, type, value and switch", () => {
  assert.deepEqual(discountPayload(filled).body, {
    product_id: 7, discount_type: "percent", value: "20", is_active: true, starts_at: null, ends_at: null,
  });
});

test("an edit never sends a product id, and an empty date clears it", () => {
  const { body } = discountPayload({ ...filled, discount_type: "fixed", is_active: false }, { editing: true });
  assert.equal("product_id" in body, false);
  assert.deepEqual([body.discount_type, body.is_active, body.ends_at], ["fixed", false, null]);
});

test("missing product or value is refused before any request", () => {
  assert.equal(discountPayload({ ...filled, product_id: "" }).error, "Choose a product.");
  for (const value of ["", "0", "-3", "abc", undefined]) {
    assert.ok(discountPayload({ ...filled, value }).error, String(value));
  }
});

test("local dates are sent with a time zone and come back unchanged", () => {
  const local = "2027-01-05T09:30";
  const iso = toIso(local);
  assert.match(iso, /Z$/);
  assert.equal(toLocalInput(iso), local);
  assert.equal(toIso(""), null);
  assert.equal(toLocalInput(null), "");
});

test("only products without a discount can be picked", () => {
  const products = [{ id: 1, name: "Oak Sofa" }, { id: 2, name: "Bed" }, { id: 3, name: "Sofa bed" }];
  assert.deepEqual(pickableProducts(products, [{ product_id: 1 }]).map((p) => p.id), [2, 3]);
  assert.deepEqual(pickableProducts(products, [], " SOFA ").map((p) => p.id), [1, 3]);
});

test("every server status has a label", () => {
  for (const s of ["active", "inactive", "scheduled", "expired", "not_applicable"]) assert.ok(STATUS[s].label);
});
