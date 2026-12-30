/** productView.js — decisions the product page makes, with no DOM in them. */
import { limitFor, MAX_QTY } from "./cartLogic.js";

/** Largest value the backend's integer id can take (PostgreSQL integer). */
const MAX_ID = 2147483647;

/** A positive whole number as digits only, otherwise null. "7abc", "-1", "1e3", " " are not ids. */
export function parseProductId(raw) {
  if (typeof raw !== "string" || !/^\d{1,10}$/.test(raw.trim())) return null;
  const n = Number(raw.trim());
  return n >= 1 && n <= MAX_ID ? n : null;
}

/** Low-stock threshold: at or below this the page says "Only N left". */
export const LOW_STOCK = 5;

/** Availability as shown on the page. kind: "in" | "low" | "out" | "unknown" (no stock figure from the server). canBuy. */
export function stockState(stock) {
  const n = Number(stock);
  if (stock == null || stock === "" || !Number.isFinite(n))
    return { kind: "unknown", label: "Availability unavailable", canBuy: false, max: 0 };
  const units = Math.max(0, Math.floor(n));
  if (units <= 0) return { kind: "out", label: "Out of stock", canBuy: false, max: 0 };
  const max = limitFor({ stock: units });
  if (units <= LOW_STOCK)
    return { kind: "low", label: `Only ${units} left in stock`, canBuy: true, max };
  return { kind: "in", label: "In stock", canBuy: true, max };
}

/** Why a product lookup failed. - "gone":        the server answered 404 (deleted, hidden, never existed) or 422. */
export function loadOutcome(err) {
  const status = Number(err?.status) || 0;
  if (status === 404 || status === 422) return "gone";
  return "unreachable";
}

export { MAX_QTY };
