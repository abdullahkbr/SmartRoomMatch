/** cartLogic.js — the rules of the cart, with no browser in them. */

export const MAX_QTY = 20;

/** Largest quantity allowed for a product (0 when it cannot be bought). */
export function limitFor(product) {
  const stock = Number(product?.stock);
  // A product with no stock figure at all (an old stored entry) is not
  // blocked here: the server is the authority and answers 409 if it is short.
  if (!Number.isFinite(stock)) return MAX_QTY;
  return Math.max(0, Math.min(MAX_QTY, Math.floor(stock)));
}

/** A quantity clamped to 1..limit; anything not a number becomes 1. */
export function clampQty(value, product) {
  const n = Math.floor(Number(value));
  const q = Number.isFinite(n) ? n : 1;
  const limit = limitFor(product);
  return Math.max(1, Math.min(q, Math.max(1, limit)));
}

/** Items as stored by older versions (no quantity) become quantity 1. */
export function normalize(items) {
  if (!Array.isArray(items)) return [];
  return items
    .filter((i) => i && i.id != null)
    .map((i) => ({ ...i, quantity: clampQty(i.quantity ?? 1, i) }));
}

const same = (a, b) => String(a ?? "") === String(b ?? "");

/** Add `qty` of a product. */
export function addItem(items, product, qty = 1) {
  const list = normalize(items);
  const limit = limitFor(product);
  if (limit <= 0) return { items: list, added: 0, capped: false, blocked: true };

  const want = clampQty(qty, { stock: MAX_QTY });
  const at = list.findIndex((i) => same(i.id, product.id));
  if (at === -1) {
    const quantity = Math.min(want, limit);
    return {
      items: [...list, { ...product, quantity }],
      added: quantity,
      capped: quantity < want,
      blocked: false,
    };
  }
  const have = list[at].quantity;
  // Keep the freshest stock figure on the stored item.
  const merged = { ...list[at], stock: product.stock ?? list[at].stock };
  const quantity = Math.min(have + want, limit);
  const next = list.slice();
  next[at] = { ...merged, quantity };
  return {
    items: next,
    added: Math.max(0, quantity - have),
    capped: quantity < have + want,
    blocked: false,
  };
}

/** Set an item's quantity (clamped). Returns the new list. */
export function setQuantity(items, id, qty) {
  return normalize(items).map((i) =>
    same(i.id, id) ? { ...i, quantity: clampQty(qty, i) } : i,
  );
}

export function removeItem(items, id) {
  return normalize(items).filter((i) => !same(i.id, id));
}

export const lineTotal = (i) => Number(i.price) * (i.quantity || 1);

export const cartTotal = (items) =>
  normalize(items).reduce((s, i) => s + lineTotal(i), 0);

/** Units in the cart (for the badge). */
export const unitCount = (items) =>
  normalize(items).reduce((s, i) => s + i.quantity, 0);
