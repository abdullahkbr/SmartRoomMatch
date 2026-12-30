/** offers.js — product discounts as the shop displays them, with no DOM in it. */

export const formatPrice = (n) => {
  const v = Number(n);
  const whole = Math.round(v * 100) % 100 === 0;
  return `Rs. ${v.toLocaleString("en-PK", {
    minimumFractionDigits: whole ? 0 : 2,
    maximumFractionDigits: whole ? 0 : 2,
  })}`;
};

/** The active-discount list by product id (ids compared as strings). */
export function offersById(list) {
  const map = new Map();
  for (const o of Array.isArray(list) ? list : []) {
    if (Number.isFinite(Number(o?.sale_price))) map.set(String(o.product_id), o);
  }
  return map;
}

/** Cart items as they cost now: discounted ones also carry `original_price`. */
export function applyOffers(items, offers) {
  return (items || []).map((item) => {
    const offer = offers.get(String(item.id));
    return offer
      ? { ...item, price: offer.sale_price, original_price: offer.original_price }
      : item;
  });
}

/** Cart items priced by the server's quote for this very cart. */
export function applyQuote(items, quote) {
  const lines = new Map((quote?.lines || []).map((l) => [String(l.product_id), l]));
  return (items || []).map((item) => {
    const line = lines.get(String(item.id));
    if (!line) return item;
    return line.price < line.original_price
      ? { ...item, price: line.price, original_price: line.original_price }
      : { ...item, price: line.price };
  });
}

const paisa = (n) => Math.round(Number(n) * 100);

/** {subtotal (before discounts), total, discount} of priced cart items. */
export function totals(items) {
  let before = 0;
  let after = 0;
  for (const i of items || []) {
    const qty = i.quantity || 1;
    before += paisa(i.original_price ?? i.price) * qty;
    after += paisa(i.price) * qty;
  }
  return { subtotal: before / 100, total: after / 100, discount: (before - after) / 100 };
}

/** A price, with the old one struck through when there is a discount. */
export function priceHtml(price, original) {
  if (original == null || !(Number(original) > Number(price))) return formatPrice(price);
  return `<s class="price-was">${formatPrice(original)}</s> <strong class="price-now">${formatPrice(price)}</strong>`;
}
