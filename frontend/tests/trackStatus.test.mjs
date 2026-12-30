import { test } from "node:test";
import assert from "node:assert/strict";
import {
  MAX_FAILURES, POLL_INTERVAL_MS, POLL_MAX_MS,
  applyStatus, createStatusPoller, isFinal, paymentNotice, paymentText, shouldPoll,
} from "../assets/js/utils/trackStatus.js";

const safepay = (over = {}) => ({ id: 7, payment_method: "safepay", payment_status: "awaiting", status: "pending", ...over });
const cod = (over = {}) => ({ id: 8, payment_method: "cod", payment_status: "unpaid", status: "pending", ...over });
const answer = (over = {}) => ({ order_id: 7, payment_status: "awaiting", status: "pending", order_status: "pending", total_amount: 1, ...over });

/** A fake clock and timer: advance() runs what is due, and lets pending promises settle. */
function harness(order, responses, extra = {}) {
  let t = 0, seq = 0, inFlight = 0, maxInFlight = 0, calls = 0;
  const timers = new Map();
  const updates = [], stops = [];
  const poller = createStatusPoller({
    order,
    now: () => t,
    setTimer: (fn, ms) => { const id = ++seq; timers.set(id, { fn, at: t + ms }); return id; },
    clearTimer: (id) => timers.delete(id),
    fetchStatus: async () => {
      calls += 1; inFlight += 1; maxInFlight = Math.max(maxInFlight, inFlight);
      await Promise.resolve();
      inFlight -= 1;
      const r = responses.shift();
      if (r instanceof Error) throw r;
      return r;
    },
    onUpdate: (o, d) => updates.push(o),
    onStop: (reason) => stops.push(reason),
    ...extra,
  });
  async function advance(ms) {
    const end = t + ms;
    for (;;) {
      const due = [...timers.entries()].filter(([, v]) => v.at <= end).sort((a, b) => a[1].at - b[1].at)[0];
      if (!due) break;
      timers.delete(due[0]); t = Math.max(t, due[1].at);
      due[1].fn();
      for (let i = 0; i < 8; i++) await Promise.resolve();
    }
    t = end;
  }
  return { poller, advance, updates, stops, timers, stat: () => ({ calls, maxInFlight }) };
}

test("only an unpaid, open Safepay order is watched; COD and settled orders never", () => {
  assert.equal(shouldPoll(safepay()), true);
  assert.equal(shouldPoll(cod()), false);
  assert.equal(shouldPoll(cod({ payment_status: "awaiting" })), false);
  for (const o of [safepay({ payment_status: "paid" }), safepay({ payment_status: "rejected" }),
    safepay({ payment_status: "refund_required" }), safepay({ status: "expired" }), safepay({ status: "cancelled" })])
    assert.equal(shouldPoll(o), false);
  assert.equal(shouldPoll(null), false);
});

test("a COD order is never polled: start() does nothing and asks nothing", async () => {
  const h = harness(cod(), []);
  assert.equal(h.poller.start(), false);
  await h.advance(POLL_MAX_MS);
  assert.deepEqual(h.stat(), { calls: 0, maxInFlight: 0 });
  assert.equal(h.timers.size, 0);
});

test("it asks every 5 seconds while the payment is pending, and shows the backend's answer", async () => {
  const h = harness(safepay(), [answer(), answer(), answer()]);
  assert.equal(h.poller.start(), true);
  await h.advance(POLL_INTERVAL_MS - 1);
  assert.equal(h.stat().calls, 0);
  await h.advance(1);
  assert.equal(h.stat().calls, 1);
  await h.advance(POLL_INTERVAL_MS * 2);
  assert.equal(h.stat().calls, 3);
  assert.equal(h.updates.length, 3);
  assert.equal(h.poller.running, true);
});

test("a payment the backend confirms stops the polling and is shown as verified", async () => {
  const h = harness(safepay(), [answer(), answer({ payment_status: "paid", status: "paid", order_status: "pending" })]);
  h.poller.start();
  await h.advance(POLL_INTERVAL_MS * 4);
  assert.equal(h.stat().calls, 2);
  assert.deepEqual(h.stops, ["final"]);
  assert.equal(h.poller.order.payment_status, "paid");
  assert.equal(paymentNotice(h.poller.order).tone, "ok");
  assert.match(paymentNotice(h.poller.order).text, /verified/i);
});

test("rejected, refund_required and expired are final and stop the polling", async () => {
  const cases = [
    answer({ payment_status: "rejected", status: "failed" }),
    answer({ payment_status: "refund_required", status: "refund", order_status: "cancelled" }),
    answer({ payment_status: "awaiting", status: "closed", order_status: "expired" }),
  ];
  for (const c of cases) {
    const h = harness(safepay(), [c]);
    h.poller.start();
    await h.advance(POLL_INTERVAL_MS * 3);
    assert.deepEqual(h.stops, ["final"], JSON.stringify(c));
    assert.equal(h.stat().calls, 1);
  }
});

test("it gives up after 5 minutes", async () => {
  const h = harness(safepay(), Array.from({ length: 200 }, () => answer()));
  h.poller.start();
  await h.advance(POLL_MAX_MS + 60_000);
  assert.deepEqual(h.stops, ["timeout"]);
  assert.equal(h.stat().calls, POLL_MAX_MS / POLL_INTERVAL_MS);
  assert.equal(h.timers.size, 0);
});

test("requests never overlap, even when the answer is slower than the interval", async () => {
  let release;
  let calls = 0, active = 0, peak = 0;
  const timers = [];
  let t = 0;
  const poller = createStatusPoller({
    order: safepay(), now: () => t,
    setTimer: (fn, ms) => { timers.push(fn); return timers.length; }, clearTimer: () => {},
    fetchStatus: () => { calls++; active++; peak = Math.max(peak, active);
      return new Promise((res) => { release = () => { active--; res(answer()); }; }); },
  });
  poller.start();
  timers.shift()();                    // first tick: request in flight
  timers.splice(0).forEach((f) => f());   // nothing else is scheduled while it is in flight
  assert.equal(calls, 1);
  assert.equal(timers.length, 0);
  release();
  await Promise.resolve(); await Promise.resolve(); await Promise.resolve();
  assert.equal(timers.length, 1);      // the next one is scheduled only now
  assert.equal(peak, 1);
});

test("calling start() twice does not start a second loop", async () => {
  const h = harness(safepay(), [answer(), answer()]);
  assert.equal(h.poller.start(), true);
  assert.equal(h.poller.start(), false);
  assert.equal(h.timers.size, 1);
});

test("a failed request is tolerated and the next one is tried; success resets the count", async () => {
  const h = harness(safepay(), [new Error("network"), new Error("network"), answer(), new Error("x"), answer({ payment_status: "paid", status: "paid" })]);
  h.poller.start();
  await h.advance(POLL_INTERVAL_MS * 10);
  assert.deepEqual(h.stops, ["final"]);
  assert.equal(h.stat().calls, 5);
  assert.equal(h.poller.order.payment_status, "paid");
});

test("it stops after repeated failures", async () => {
  const h = harness(safepay(), Array.from({ length: 20 }, () => new Error("down")));
  h.poller.start();
  await h.advance(POLL_MAX_MS);
  assert.deepEqual(h.stops, ["error"]);
  assert.equal(h.stat().calls, MAX_FAILURES);
});

test("a refused phone (404/400) or a rate limit (429) stops it at once", async () => {
  for (const status of [404, 400, 429]) {
    const e = Object.assign(new Error("no"), { status });
    const h = harness(safepay(), [e]);
    h.poller.start();
    await h.advance(POLL_INTERVAL_MS * 3);
    assert.deepEqual(h.stops, ["denied"]);
    assert.equal(h.stat().calls, 1);
  }
});

test("stop() cancels the timer, and a late answer after stop changes nothing", async () => {
  const h = harness(safepay(), [answer({ payment_status: "paid", status: "paid" })]);
  h.poller.start();
  h.poller.stop();
  await h.advance(POLL_MAX_MS);
  assert.deepEqual(h.stops, ["stopped"]);
  assert.equal(h.stat().calls, 0);
  assert.equal(h.poller.order.payment_status, "awaiting");
});

test("an answer about another order, or a malformed one, is ignored and never marks anything paid", () => {
  const o = safepay();
  assert.equal(applyStatus(o, answer({ order_id: 99, payment_status: "paid" })), null);
  assert.equal(applyStatus(o, null), null);
  assert.equal(applyStatus(o, "paid"), null);
  // a missing order_id never matches
  assert.equal(applyStatus(o, {}), null);
  // an answer that is silent about the payment leaves the order as it was: never upgraded
  assert.equal(applyStatus(o, { order_id: 7 }).payment_status, "awaiting");
});

test("nothing the page is given can make an order paid except the backend's own answer", () => {
  const o = safepay();
  assert.equal(isFinal(o), false);
  const crafted = applyStatus(o, { order_id: 7, status: "paid" });   // a 'status' alone is not payment_status
  assert.equal(crafted.payment_status, "awaiting");
});

test("the messages: pending, verified, failed, refund; none for COD", () => {
  assert.equal(paymentNotice(safepay(), { watching: true }).tone, "pending");
  assert.match(paymentNotice(safepay(), { watching: true }).text, /checks automatically/);
  assert.doesNotMatch(paymentNotice(safepay(), { watching: false }).text, /checks automatically/);
  assert.equal(paymentNotice(safepay({ payment_status: "paid" })).tone, "ok");
  assert.equal(paymentNotice(safepay({ payment_status: "rejected" })).tone, "error");
  assert.match(paymentNotice(safepay({ payment_status: "refund_required", status: "cancelled" })).text, /refund/);
  assert.match(paymentNotice(safepay({ status: "expired" })).text, /expired/);
  assert.equal(paymentNotice(cod()), null);
});

test("the payment line is the same as before for COD and Safepay", () => {
  assert.equal(paymentText(cod()), "Cash on Delivery");
  assert.equal(paymentText(safepay()), "Safepay — not paid yet");
  assert.equal(paymentText(safepay({ payment_status: "paid" })), "Safepay — payment received");
  assert.equal(paymentText(safepay({ payment_status: "rejected" })), "Safepay — payment failed");
  assert.equal(paymentText(safepay({ status: "expired" })), "Safepay — expired: not paid within 30 minutes");
});

test("no notice, status text or URL carries a phone number or a tracker", () => {
  for (const o of [safepay(), safepay({ payment_status: "paid" }), safepay({ payment_status: "refund_required" })]) {
    const text = JSON.stringify([paymentNotice(o), paymentText(o)]);
    assert.doesNotMatch(text, /track_|03\d{9}|phone/i);
  }
});
