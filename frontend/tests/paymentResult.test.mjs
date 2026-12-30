// node --test frontend/tests/paymentResult.test.mjs
// The payment-result page shows success only when the BACKEND says so; the URL is never evidence.
import { test } from "node:test";
import assert from "node:assert/strict";
import { NEUTRAL, orderRef, shouldRetry, viewFor } from "../assets/js/utils/paymentResult.js";

const answer = (over = {}) => ({
  order_id: 7, payment_status: "awaiting", total_amount: 19000, status: "pending", order_status: "pending", ...over,
});

test("a crafted ?status=success cannot produce success for an unpaid order", () => {
  for (const hint of ["success", "SUCCESS", "paid", "refund", ""]) {
    const v = viewFor(answer(), 7, hint);
    assert.notEqual(v.key, "success");
    assert.equal(v.tick, false);
  }
});

test("a crafted ?status=success cannot produce success for a failed order", () => {
  const v = viewFor(answer({ payment_status: "rejected", status: "failed" }), 7, "success");
  assert.equal(v.key, "failed");
  assert.equal(v.tick, false);
  assert.ok(v.actions.includes("pay"));
});

test("a payment the backend confirms is shown as success, whatever the URL hint says", () => {
  const paid = answer({ payment_status: "paid", status: "paid" });
  for (const hint of ["", "failed", "cancelled", "success"]) {
    const v = viewFor(paid, 7, hint);
    assert.equal(v.key, "success");
    assert.equal(v.tick, true);
  }
});

test("success needs the backend's status AND payment state to agree, and the order to be open", () => {
  assert.equal(viewFor(answer({ status: "paid" }), 7).key, "unverified");                          // payment_status says awaiting
  assert.equal(viewFor(answer({ payment_status: "paid", status: "paid", order_status: "cancelled" }), 7).key, "unverified");
  assert.equal(viewFor(answer({ payment_status: "paid", status: "paid", order_status: "expired" }), 7).key, "unverified");
  assert.equal(viewFor(answer({ payment_status: "paid", status: "paid", order_status: "confirmed" }), 7).key, "success");
});

test("pending: not confirmed yet, with no success tick and no pay-again prompt", () => {
  const v = viewFor(answer(), 7, "success");
  assert.equal(v.key, "pending");
  assert.ok(!v.actions.includes("pay"));
  assert.match(v.text, /do not pay again/i);
});

test("after the shopper cancelled at Safepay, a still-unpaid order is offered 'pay now'", () => {
  const v = viewFor(answer(), 7, "cancelled");
  assert.equal(v.key, "unpaid");
  assert.ok(v.actions.includes("pay"));
});

test("expired and cancelled orders are reported as such and cannot be paid", () => {
  const expired = viewFor(answer({ status: "closed", order_status: "expired" }), 7, "success");
  assert.equal(expired.key, "expired");
  assert.ok(!expired.actions.includes("pay"));
  const cancelled = viewFor(answer({ status: "closed", order_status: "cancelled" }), 7, "success");
  assert.equal(cancelled.key, "cancelled");
  assert.ok(!cancelled.actions.includes("pay"));
  assert.equal(viewFor(answer({ status: "closed", order_status: "shipped" }), 7).key, "closed");
});

test("refund-required: told the order is closed and the payment needs refunding, never a success", () => {
  for (const over of [
    { payment_status: "refund_required", status: "refund", order_status: "cancelled" },
    { payment_status: "refund_required", status: "refund", order_status: "expired" },
    { payment_status: "paid", status: "refund", order_status: "cancelled" },
  ]) {
    const v = viewFor(answer(over), 7, "success");
    assert.equal(v.key, "refund");
    assert.equal(v.tick, false);
    assert.match(v.text, /needs to be refunded/);
    assert.doesNotMatch(v.text, /has been refunded|have refunded|is refunded/i);
  }
});

test("an answer that is missing, malformed, for another order or unrecognised is the neutral message", () => {
  const bad = [null, undefined, "paid", 42, {}, answer({ order_id: 8 }), answer({ status: "weird" }),
    answer({ status: "pending", order_status: "weird" }), { status: "paid", payment_status: "paid" }];
  for (const data of bad) {
    const v = viewFor(data, 7, "success");
    assert.equal(v, NEUTRAL);
    assert.equal(v.tick, false);
  }
  assert.equal(NEUTRAL.text, "Unable to verify payment status. Please check your order.");
});

test("the order reference must be a plain positive whole number", () => {
  assert.equal(orderRef("7"), 7);
  assert.equal(orderRef(" 12 "), 12);
  for (const raw of [null, undefined, "", "0", "-3", "7.5", "abc", "7abc", "<script>", "99999999999", "1e3"]) {
    assert.equal(orderRef(raw), null, String(raw));
  }
});

test("only a pending answer for a shopper just back from Safepay is asked again, a few times", () => {
  const pending = viewFor(answer(), 7);
  assert.equal(shouldRetry(pending, "success", 0), true);
  assert.equal(shouldRetry(pending, "pending", 2), true);
  assert.equal(shouldRetry(pending, "success", 3), false);       // gives up
  assert.equal(shouldRetry(pending, "", 0), false);              // typed URL: no polling
  assert.equal(shouldRetry(viewFor(answer({ payment_status: "paid", status: "paid" }), 7), "success", 0), false);
});

test("no view carries a tracker, phone or any URL data", () => {
  const keys = ["success", "pending", "unpaid", "failed", "expired", "cancelled", "closed", "refund"];
  const samples = [
    answer({ payment_status: "paid", status: "paid" }), answer(), answer(),
    answer({ payment_status: "rejected", status: "failed" }),
    answer({ status: "closed", order_status: "expired" }), answer({ status: "closed", order_status: "cancelled" }),
    answer({ status: "closed", order_status: "shipped" }),
    answer({ payment_status: "refund_required", status: "refund", order_status: "cancelled" }),
  ];
  samples.forEach((data, i) => {
    const v = viewFor(data, 7, keys[i] === "unpaid" ? "cancelled" : "");
    assert.equal(v.key, keys[i]);
    assert.doesNotMatch(JSON.stringify(v), /track_|0300|phone=|tracker/i);
  });
});

test("only a verified success forwards to the order's tracking page", async () => {
  const { trackingUrl } = await import("../assets/js/utils/paymentResult.js");
  const ok = viewFor(answer({ payment_status: "paid", status: "paid" }), 7, "");
  assert.equal(trackingUrl(ok, 7), "./track-order.html?order=7");
  for (const data of [
    answer(),                                                     // pending
    answer({ payment_status: "rejected", status: "failed" }),     // failed
    answer({ payment_status: "paid", status: "paid", order_status: "cancelled" }),
    answer({ payment_status: "refund_required", status: "refund" }),
  ]) assert.equal(trackingUrl(viewFor(data, 7, "success"), 7), null);
  assert.equal(trackingUrl(viewFor(answer({ status: "closed", order_status: "cancelled" }), 7, "cancelled"), 7), null);
  assert.equal(trackingUrl(NEUTRAL, 7), null);
  assert.equal(trackingUrl(ok, "7; drop"), null);
  assert.equal(trackingUrl(ok, null), null);
  assert.ok(!trackingUrl(ok, 7).includes("phone"));
});
