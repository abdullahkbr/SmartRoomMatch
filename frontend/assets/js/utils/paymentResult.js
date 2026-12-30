/** paymentResult.js What the payment-result page may say, decided from the BACKEND's verified answer and nothing else. */

export const NEUTRAL = {
  key: "unverified",
  title: "Unable to verify payment status",
  tick: false,
  text: "Unable to verify payment status. Please check your order.",
  actions: ["track", "shop"],
};

const VIEWS = {
  success: {
    title: "Payment received",
    tick: true,
    text: "Safepay has confirmed your payment. We will email you when your order is confirmed.",
    actions: ["track", "shop"],
  },
  pending: {
    title: "Payment not confirmed yet",
    tick: false,
    text: "We have not received confirmation of this payment yet. If you have just paid, it will be confirmed shortly: do not pay again, and check your order status in a moment.",
    actions: ["track", "shop"],
  },
  unpaid: {
    title: "Payment not completed",
    tick: false,
    text: "This order has not been paid. It is still held for you, so you can pay now.",
    actions: ["pay", "track", "shop"],
  },
  failed: {
    title: "Payment not completed",
    tick: false,
    text: "The payment did not go through. Your order is still held — you can try again.",
    actions: ["pay", "track", "shop"],
  },
  expired: {
    title: "Order expired",
    tick: false,
    text: "This order was not paid in time and has expired, so it can no longer be paid. If you were charged, please contact us with your order number.",
    actions: ["track", "shop"],
  },
  cancelled: {
    title: "Order cancelled",
    tick: false,
    text: "This order has been cancelled and can no longer be paid. If you were charged, please contact us with your order number.",
    actions: ["track", "shop"],
  },
  closed: {
    title: "Order closed",
    tick: false,
    text: "This order is no longer open for payment.",
    actions: ["track", "shop"],
  },
  refund: {
    title: "Payment received for a closed order",
    tick: false,
    text: "Safepay confirmed a payment, but this order had already been cancelled or had expired, so it will not be delivered. The payment needs to be refunded: please contact us with your order number and we will arrange it. Do not pay again.",
    actions: ["track", "shop"],
  },
};

/** The order number from the URL, or null if it is not a plain positive whole number. */
export function orderRef(raw) {
  const text = String(raw ?? "").trim();
  return /^\d{1,10}$/.test(text) && Number(text) > 0 ? Number(text) : null;
}

/** The view for the backend's answer `data` (the JSON of POST .../status) about order `orderId`. */
export function viewFor(data, orderId, hint = "") {
  if (!data || typeof data !== "object" || Number(data.order_id) !== Number(orderId)) return NEUTRAL;
  const { status, payment_status: pay, order_status: order } = data;

  let key;
  if (status === "paid") key = pay === "paid" && order !== "cancelled" && order !== "expired" ? "success" : null;
  else if (status === "refund") key = pay === "refund_required" || pay === "paid" ? "refund" : null;
  else if (status === "failed") key = "failed";
  else if (status === "pending") key = order === "pending" ? (hint === "cancelled" ? "unpaid" : "pending") : null;
  else if (status === "closed") key = order === "expired" ? "expired" : order === "cancelled" ? "cancelled" : "closed";
  else key = null;

  return key ? { key, ...VIEWS[key] } : NEUTRAL;
}

/** Where the customer goes after a payment the BACKEND has confirmed: that order's tracking page. */
export function trackingUrl(view, orderId, base = "./track-order.html") {
  const id = orderRef(orderId);
  if (!view || view.key !== "success" || id === null) return null;
  return `${base}?order=${id}`;
}

/** Whether a pending answer is worth asking again shortly (the customer has just come back from Safepay). */
export function shouldRetry(view, hint, attempt, max = 3) {
  return view.key === "pending" && (hint === "success" || hint === "pending") && attempt < max;
}
