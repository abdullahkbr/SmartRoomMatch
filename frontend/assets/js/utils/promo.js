/** promo.js — what the announcement bar says, with no DOM in it. */

/** How long one offer stays up before the next, in milliseconds. */
export const ROTATE_MS = 5000;

/** Offers worth announcing now: buyable and not yet ended. */
export function announceable(offers, now = Date.now()) {
  return (offers || []).filter(
    (o) => o && o.in_stock !== false && (!o.ends_at || Date.parse(o.ends_at) > now),
  );
}

export const promoText = (o) => `Get ${o.label} on ${o.product_name}.`;

/** Milliseconds until the first of these offers ends, or null when none does. */
export function msToNextEnd(offers, now = Date.now()) {
  const ends = (offers || []).map((o) => Date.parse(o.ends_at)).filter((t) => t > now);
  return ends.length ? Math.min(...ends) - now : null;
}

/** Changes when the set of offers does, so a new offer is shown again after a dismiss. */
export const signature = (offers) =>
  (offers || []).map((o) => `${o.product_id}:${o.label}`).sort().join("|");
