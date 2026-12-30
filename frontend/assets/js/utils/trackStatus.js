/** trackStatus.js Keeps the order tracking page's payment status up to date while a Safepay payment is still unconfirmed. */

export const POLL_INTERVAL_MS = 5000;
export const POLL_MAX_MS = 5 * 60 * 1000;
/** Consecutive failed requests after which polling gives up. */
export const MAX_FAILURES = 5;

export const METHOD_LABEL = {
  cod: "Cash on Delivery",
  nayapay: "NayaPay",
  jazzcash: "JazzCash",
  safepay: "Safepay",
  easypaisa: "EasyPaisa",
};

/** Only an unpaid, still-open Safepay order is worth asking about. COD never is. */
export function shouldPoll(order) {
  return Boolean(
    order &&
      order.payment_method === "safepay" &&
      order.payment_status === "awaiting" &&
      order.status === "pending",
  );
}

/** A payment state that will not change by waiting: stop asking. */
export function isFinal(order) {
  if (!order) return true;
  if (order.payment_method !== "safepay") return true;
  if (["paid", "rejected", "refund_required"].includes(order.payment_status)) return true;
  return order.status !== "pending";                       // expired, cancelled, ...
}

/** The order after the backend's status answer, or null if it is not about this order. */
export function applyStatus(order, data) {
  if (!order || !data || typeof data !== "object") return null;
  if (Number(data.order_id) !== Number(order.id)) return null;
  const pay = typeof data.payment_status === "string" ? data.payment_status : order.payment_status;
  const status = typeof data.order_status === "string" && data.order_status ? data.order_status : order.status;
  return { ...order, payment_status: pay, status };
}

/** The "Payment: …" line of the order card (shared by the first render and every refresh). */
export function paymentText(o) {
  const label = METHOD_LABEL[o.payment_method] || String(o.payment_method ?? "");
  if (o.payment_method === "nayapay") {
    const t = {
      awaiting: "waiting for us to check your transfer",
      paid: "payment received",
      rejected: "we could not match your transaction ID, please contact us",
    }[o.payment_status];
    return t ? `${label} — ${t}` : label;
  }
  if (o.payment_method === "safepay") {
    const t =
      o.status === "expired" && o.payment_status !== "refund_required"
        ? "expired: not paid within 30 minutes"
        : {
            awaiting: "not paid yet",
            paid: "payment received",
            rejected: "payment failed",
            refund_required:
              "payment received for a cancelled or expired order — please contact us to arrange the refund",
          }[o.payment_status];
    return t ? `${label} — ${t}` : label;
  }
  return label;
}

/** The notice under the payment line: what is happening, in plain words. Empty for COD. */
export function paymentNotice(o, { watching = false } = {}) {
  if (!o || o.payment_method !== "safepay") return null;
  if (o.payment_status === "paid" && o.status !== "cancelled" && o.status !== "expired")
    return { tone: "ok", text: "Payment verified. Safepay has confirmed your payment." };
  if (o.payment_status === "refund_required")
    return {
      tone: "error",
      text: "Safepay took a payment for an order that was already cancelled or expired, so it will not be delivered. Please contact us with your order number to arrange the refund. Do not pay again.",
    };
  if (o.payment_status === "rejected")
    return { tone: "error", text: "The payment did not go through. You can try again with Pay now." };
  if (o.status === "expired") return { tone: "error", text: "This order was not paid in time and has expired." };
  if (o.status === "cancelled") return { tone: "error", text: "This order has been cancelled." };
  if (shouldPoll(o))
    return {
      tone: "pending",
      text: watching
        ? "Waiting for Safepay to confirm your payment. This page checks automatically. If you have just paid, do not pay again."
        : "This payment has not been confirmed yet. Reload this page to check again. If you have just paid, do not pay again.",
    };
  return null;
}

/** Asks for the status every `intervalMs` until it is final, `maxMs` has passed, or `stop()` is called. */
export function createStatusPoller({
  order,
  fetchStatus,
  onUpdate = () => {},
  onStop = () => {},
  intervalMs = POLL_INTERVAL_MS,
  maxMs = POLL_MAX_MS,
  now = () => Date.now(),
  setTimer = (fn, ms) => setTimeout(fn, ms),
  clearTimer = (id) => clearTimeout(id),
}) {
  let current = order;
  let timer = null;
  let inFlight = false;
  let running = false;
  let failures = 0;
  let startedAt = 0;

  function finish(reason) {
    if (!running) return;
    running = false;
    if (timer !== null) clearTimer(timer);
    timer = null;
    onStop(reason);
  }

  function schedule() {
    if (!running) return;
    if (now() - startedAt + intervalMs > maxMs) {
      // The next check would fall outside the 5 minutes: stop now.
      finish("timeout");
      return;
    }
    timer = setTimer(tick, intervalMs);
  }

  async function tick() {
    timer = null;
    if (!running || inFlight) return;
    inFlight = true;
    try {
      const data = await fetchStatus();
      if (!running) return;
      failures = 0;
      const next = applyStatus(current, data);
      if (next) {
        current = next;
        onUpdate(current, data);
      }
      if (isFinal(current)) {
        finish("final");
        return;
      }
    } catch (err) {
      if (!running) return;
      // The phone no longer matches or the client is rate limited: asking
      // again will not help.
      if ([400, 404, 429].includes(err?.status)) {
        finish("denied");
        return;
      }
      failures += 1;
      if (failures >= MAX_FAILURES) {
        finish("error");
        return;
      }
    } finally {
      inFlight = false;
    }
    schedule();
  }

  return {
    start() {
      if (running || !shouldPoll(current)) return false;
      running = true;
      startedAt = now();
      schedule();
      return true;
    },
    stop() {
      finish("stopped");
    },
    get running() {
      return running;
    },
    get order() {
      return current;
    },
  };
}
