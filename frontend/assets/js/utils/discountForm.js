/** discountForm.js — the admin discount form's rules, with no DOM in it. */

export const STATUS = {
  active: { label: "Live", badge: "delivered" },
  scheduled: { label: "Scheduled", badge: "pending" },
  inactive: { label: "Off", badge: "cancelled" },
  expired: { label: "Expired", badge: "cancelled" },
  not_applicable: { label: "Doesn't fit price", badge: "cancelled" },
};

/** What the date inputs hold (local time) as an ISO instant, or null when empty. */
export function toIso(local) {
  if (!local) return null;
  const d = new Date(local);
  return Number.isNaN(d.getTime()) ? null : d.toISOString();
}

/** A stored instant as a datetime-local value in this browser's time zone. */
export function toLocalInput(iso) {
  if (!iso) return "";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "";
  const two = (n) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${two(d.getMonth() + 1)}-${two(d.getDate())}T${two(d.getHours())}:${two(d.getMinutes())}`;
}

/** The request body for a new discount, or for an edit (no product id: a discount cannot be moved to another product). */
export function discountPayload(fields, { editing = false } = {}) {
  const productId = Number(fields.product_id);
  if (!editing && !(Number.isInteger(productId) && productId > 0)) {
    return { error: "Choose a product." };
  }
  const value = String(fields.value ?? "").trim();
  if (!(Number(value) > 0)) return { error: "Enter a discount value above zero." };
  const body = {
    ...(editing ? {} : { product_id: productId }),
    discount_type: fields.discount_type === "fixed" ? "fixed" : "percent",
    // Sent as typed, so the server's two-decimal rule sees exactly this.
    value,
    is_active: Boolean(fields.is_active),
    starts_at: toIso(fields.starts_at),
    ends_at: toIso(fields.ends_at),
  };
  return { body };
}

/** Products that can still be given a discount, narrowed by what was typed. */
export function pickableProducts(products, discounts, query = "") {
  const taken = new Set((discounts || []).map((d) => d.product_id));
  const words = query.trim().toLowerCase();
  return (products || []).filter(
    (p) => !taken.has(p.id) && (!words || String(p.name).toLowerCase().includes(words)),
  );
}
