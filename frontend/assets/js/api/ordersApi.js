import { ROUTES } from "../../../config.js?v=3";
import { apiFetch } from "./apiClient.js?v=2";

export async function fetchPaymentInfo() {
  return apiFetch(ROUTES.paymentInfo);
}

export async function placeOrder({
  name,
  email,
  phone,
  address,
  paymentMethod,
  items,
  expectedTotal = null,
  verificationToken = null,
}) {
  return apiFetch(ROUTES.orders, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      customer_name: name,
      customer_email: email,
      customer_phone: phone,
      shipping_address: address,
      payment_method: paymentMethod,
      // Not a price: the server works the total out itself and refuses the
      // order if it is not the one that was shown.
      ...(expectedTotal != null ? { expected_total: expectedTotal } : {}),
      // Proof the phone was verified by a text code; only sent when there is one.
      ...(verificationToken ? { verification_token: verificationToken } : {}),
      items: items.map((i) => ({
        product_id: i.id,
        quantity: i.quantity || 1,
      })),
    }),
  });
}

/** A Safepay checkout link for an order already placed. */
export async function startSafepay(orderId, phone) {
  return apiFetch(ROUTES.safepayStart(orderId), {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    // The phone the order was placed with proves it is theirs. In the body,
    // never in the URL.
    body: JSON.stringify({ phone }),
  });
}

/** Where an order's Safepay payment stands: {status: "paid"|"pending"|"failed"|"closed", ...}. */
export async function fetchSafepayStatus(orderId, phone) {
  return apiFetch(ROUTES.safepayStatus(orderId), {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ phone }),
  });
}

/** Remember, for this browser tab only, the phone an order was placed or looked up with. */
const PHONE_KEY = (orderId) => `srm_order_phone_${orderId}`;
export function rememberOrderPhone(orderId, phone) {
  try {
    sessionStorage.setItem(PHONE_KEY(orderId), String(phone));
  } catch {
    /* storage unavailable: the page will ask for the phone instead */
  }
}
export function recallOrderPhone(orderId) {
  try {
    return sessionStorage.getItem(PHONE_KEY(orderId)) || "";
  } catch {
    return "";
  }
}

/** One order's progress, looked up by its number AND the phone it was placed with. */
export async function trackOrder(orderId, phone) {
  return apiFetch(ROUTES.ordersTrack(orderId, phone));
}

/** The receipt of one order. POST so the phone travels in the body, not the URL. */
export async function fetchReceipt(orderId, phone) {
  return apiFetch(ROUTES.ordersReceipt(orderId), {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ phone }),
  });
}

/** What this cart costs right now, discounts included, priced by the server. */
export async function quoteCart(items) {
  return apiFetch(ROUTES.discountQuote, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      items: items.map((i) => ({ product_id: Number(i.id), quantity: Number(i.quantity) || 1 })),
    }),
  });
}
