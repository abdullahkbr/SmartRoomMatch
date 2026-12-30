import test from "node:test";
import assert from "node:assert/strict";
import {
  INVALID_MESSAGE, LIMITED_MESSAGE, UNAVAILABLE_MESSAGE,
  normalizeCode, couponItems, formatRs, couponErrorMessage, toCoupon,
} from "../assets/js/utils/couponLogic.js";
import { receiptHTML, money } from "../assets/js/utils/receiptView.js";

test("the approved message is exactly 'Invalid coupon code'", () => assert.equal(INVALID_MESSAGE, "Invalid coupon code"));

test("codes: 3-32 letters/digits/hyphens, trimmed, upper-cased (case-insensitive)", () => {
  assert.equal(normalizeCode("save10"), "SAVE10");
  assert.equal(normalizeCode("  Save-10 "), "SAVE-10");
  assert.equal(normalizeCode("abc"), "ABC");
  assert.equal(normalizeCode("a".repeat(32)), "A".repeat(32));
  for (const bad of ["", "  ", "ab", "a".repeat(33), "SAVE 10", "SAVE_10", "SAVE10!", "'; DROP", "<b>", "sàve", null, undefined, 5, ["SAVE10"]])
    assert.equal(normalizeCode(bad), null, String(bad));
});

test("only ids and quantities go to the server: never a price, discount or total", () => {
  const out = couponItems([{ id: "7", quantity: 2, price: 1, name: "x", discount: 99 }, { id: 8 }]);
  assert.deepEqual(out, [{ product_id: 7, quantity: 2 }, { product_id: 8, quantity: 1 }]);
  assert.deepEqual(couponItems(null), []);
});

test("rupee formatting keeps paisa when present and hides .00", () => {
  assert.equal(formatRs(81000), "Rs. 81,000");
  assert.equal(formatRs(40500.55), "Rs. 40,500.55");
  assert.equal(formatRs(1900.5), "Rs. 1,900.50");
  assert.equal(formatRs(1), "Rs. 1");
  assert.equal(money(17100), "Rs. 17,100");
  assert.equal(money(99.5), "Rs. 99.50");
});

test("errors: invalid only when the server said so; limits and outages are not called invalid", () => {
  assert.equal(couponErrorMessage({ status: 400, message: INVALID_MESSAGE }), INVALID_MESSAGE);
  assert.equal(couponErrorMessage({ status: 429, message: "x" }), LIMITED_MESSAGE);
  assert.equal(couponErrorMessage({ status: 0, code: "network_error" }), UNAVAILABLE_MESSAGE);
  assert.equal(couponErrorMessage({ status: 500, message: "boom" }), UNAVAILABLE_MESSAGE);
  assert.equal(couponErrorMessage({ status: 400, message: "Order must contain at least one item." }), UNAVAILABLE_MESSAGE);
  assert.equal(couponErrorMessage(null), UNAVAILABLE_MESSAGE);
});

test("the preview answer is accepted only when complete", () => {
  assert.deepEqual(toCoupon({ code: "SAVE10", discount_type: "percent", subtotal: 90000, discount_amount: 9000, total: 81000 }),
    { code: "SAVE10", subtotal: 90000, discount: 9000, total: 81000 });
  for (const bad of [null, {}, { code: "X" }, { code: "X", discount_amount: "a", total: 1 }, "str"]) assert.equal(toCoupon(bad), null);
});

const receipt = (over = {}) => ({
  receipt_number: "RF-000007", order_id: 7, title: "Order receipt", order_date: "2026-12-01T10:30:00+00:00",
  order_status_label: "Order placed",
  items: [{ name: "Sofa", unit_price: 45000, quantity: 2, line_total: 90000 }],
  subtotal: 90000, adjustments: 0, total: 81000, discount: { code: "SAVE10", amount: 9000 }, refund_due: null,
  customer: { name: "A", email: "a@x.com", phone: "03001234567", address: "House 1" },
  payment: { method_label: "Cash on Delivery", key: "cod_due", is_paid: false, label: "COD", notice: "n" }, ...over,
});

test("receipt shows original subtotal, the coupon discount and the final total", () => {
  const html = receiptHTML(receipt());
  assert.ok(html.includes("Subtotal") && html.includes("Rs. 90,000"));
  assert.ok(html.includes("Discount (SAVE10)") && html.includes("−Rs. 9,000"));
  assert.ok(html.includes("Rs. 81,000"));
});

test("receipt without a coupon has no discount row", () => {
  const html = receiptHTML(receipt({ discount: null, total: 90000 }));
  assert.ok(!html.includes("Discount"));
});

test("a refund-pending receipt states the amount actually paid and never says it was refunded", () => {
  const html = receiptHTML(receipt({ refund_due: 81000, payment: { method_label: "Safepay", key: "refund_pending", is_paid: false, label: "refund is being arranged", notice: "n" } }));
  assert.ok(html.includes("Amount to be refunded") && html.includes("Rs. 81,000") && html.includes("It has not been refunded yet."));
  assert.ok(!html.includes("has been refunded"));
  assert.ok(!receiptHTML(receipt()).includes("Amount to be refunded"));
});

test("coupon code in a receipt is escaped", () => {
  const html = receiptHTML(receipt({ discount: { code: "<img onerror=x>", amount: 5 } }));
  assert.ok(!html.includes("<img onerror"));
});
