import { test } from "node:test";
import assert from "node:assert/strict";

import { announceable, msToNextEnd, promoText, signature } from "../assets/js/utils/promo.js";

const NOW = Date.parse("2026-12-17T12:00:00Z");
const offer = (over = {}) => ({ product_id: 1, product_name: "Oak Sofa", label: "20% OFF", in_stock: true, ends_at: null, ...over });

test("the message names the offer and the product", () => {
  assert.equal(promoText(offer()), "Get 20% OFF on Oak Sofa.");
});

test("ended and out-of-stock offers are not announced", () => {
  const list = [
    offer(),
    offer({ product_id: 2, in_stock: false }),
    offer({ product_id: 3, ends_at: "2026-12-17T11:59:59Z" }),
    offer({ product_id: 4, ends_at: "2026-12-17T13:00:00+00:00" }),
  ];
  assert.deepEqual(announceable(list, NOW).map((o) => o.product_id), [1, 4]);
  assert.deepEqual(announceable(null, NOW), []);
});

test("the next expiry is the earliest one still ahead", () => {
  const list = [offer({ ends_at: "2026-12-17T14:00:00Z" }), offer({ ends_at: "2026-12-17T13:00:00Z" }), offer()];
  assert.equal(msToNextEnd(list, NOW), 3600_000);
  assert.equal(msToNextEnd([offer()], NOW), null);
});

test("a changed set of offers has a new signature, order does not matter", () => {
  const a = offer(), b = offer({ product_id: 2 });
  assert.equal(signature([a, b]), signature([b, a]));
  assert.notEqual(signature([a]), signature([a, b]));
  assert.notEqual(signature([a]), signature([offer({ label: "30% OFF" })]));
});
