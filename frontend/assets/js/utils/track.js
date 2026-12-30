/** Interaction logging for the admin dashboard's charts. */

import { API_BASE } from "../../../config.js";

const ENDPOINT = `${API_BASE}/api/events`;

function send(payload) {
  const body = JSON.stringify(payload);
  try {
    if (navigator.sendBeacon) {
      // Queued by the browser and sent even if the page goes away.
      navigator.sendBeacon(ENDPOINT, new Blob([body], { type: "application/json" }));
      return;
    }
    fetch(ENDPOINT, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body,
      keepalive: true,
    }).catch(() => {});
  } catch { /* analytics must never throw into the page */ }
}

/** A product card or detail link was opened. */
export const trackClick = (productId) =>
  send({ kind: "click", product_id: Number(productId) || null });

/** A product detail page was viewed. */
export const trackView = (productId) =>
  send({ kind: "view", product_id: Number(productId) || null });

/** Someone searched. Logged on submit, not per keystroke. */
export function trackSearch(query) {
  const q = String(query || "").trim();
  if (q.length < 2) return;
  send({ kind: "search", query: q });
}

/** One visit per page load, with where it came from. */
export function trackVisit() {
  send({ kind: "visit", referrer: document.referrer || "", path: location.pathname });
}
