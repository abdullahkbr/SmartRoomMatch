/**
 * The rules of the cart, with no React Native in them (tested in plain Node).
 * Mirrors the website's frontend/assets/js/utils/cartLogic.js: at most 20 of one
 * product, never more than the stock on hand, one line per product.
 *
 * A line keeps a small SNAPSHOT of the product (name, picture, last price and
 * stock seen) only so the cart can be drawn before the server has answered.
 * The snapshot is never trusted as a price: the Cart screen re-reads the
 * catalogue, and checkout (a later task) is priced by the server.
 */

/** The website's limit for one product in one cart. */
export const MAX_QTY = 20;
export const STORAGE_VERSION = 1;

export interface CartLine {
  productId: number;
  quantity: number;
  name: string;
  /** The product's image_url as the backend gave it. */
  imagePath: string;
  /** The unit price when the line was last seen. */
  price: number;
  /** The stock when the line was last seen. */
  stock: number;
}

/** What the cart needs to know about a product to add it. */
export interface CartableProduct {
  id: number;
  name: string;
  image_url: string;
  price: number;
  stock: number;
}

/** The most that can be bought of a product with this stock (0 when it cannot be bought). */
export function limitFor(stock: unknown): number {
  const n = typeof stock === 'number' ? stock : Number.NaN;
  if (!Number.isFinite(n)) return 0;
  return Math.max(0, Math.min(MAX_QTY, Math.floor(n)));
}

export type AddOutcome =
  | 'added' // all of it was added
  | 'capped' // some was added, then the limit was reached
  | 'at_limit' // already at the limit: nothing added
  | 'out_of_stock'; // cannot be bought at all

export interface AddResult {
  lines: CartLine[];
  outcome: AddOutcome;
  added: number;
  /** The quantity of this product in the cart afterwards. */
  quantity: number;
  limit: number;
  /** Why the limit is what it is: the website's 20, or the stock on hand. */
  limitReason: 'max' | 'stock';
}

const reasonFor = (stock: number): 'max' | 'stock' => (Math.floor(stock) >= MAX_QTY ? 'max' : 'stock');

/** Add `qty` of a product: a new line, or more of an existing one, within the limit. */
export function addProduct(lines: readonly CartLine[], product: CartableProduct, qty = 1): AddResult {
  const limit = limitFor(product.stock);
  const at = lines.findIndex((l) => l.productId === product.id);
  const have = at === -1 ? 0 : lines[at].quantity;
  const limitReason = reasonFor(product.stock);
  const want = Math.max(1, Math.floor(Number.isFinite(qty) ? qty : 1));

  if (limit <= 0) return { lines: [...lines], outcome: 'out_of_stock', added: 0, quantity: have, limit: 0, limitReason: 'stock' };

  const quantity = Math.min(have + want, limit);
  const added = Math.max(0, quantity - have);
  const snapshot: CartLine = {
    productId: product.id,
    quantity: Math.max(quantity, have),
    name: product.name,
    imagePath: product.image_url,
    price: product.price,
    stock: product.stock,
  };
  const next = [...lines];
  if (at === -1) next.push(snapshot);
  else next[at] = snapshot;

  const outcome: AddOutcome = added === 0 ? 'at_limit' : added < want ? 'capped' : 'added';
  return { lines: next, outcome, added, quantity: snapshot.quantity, limit, limitReason };
}

/**
 * Set a line's quantity, kept between 1 and what may be bought. `stock` is the
 * current stock when known (else the line's last seen stock).
 */
export function setQuantity(lines: readonly CartLine[], productId: number, quantity: number, stock?: number): CartLine[] {
  return lines.map((l) => {
    if (l.productId !== productId) return l;
    const limit = limitFor(stock ?? l.stock);
    const wanted = Math.floor(Number.isFinite(quantity) ? quantity : 1);
    // A product that cannot be bought keeps its line (so it can be removed) at its old quantity.
    const q = limit <= 0 ? l.quantity : Math.max(1, Math.min(wanted, limit));
    return { ...l, quantity: q, stock: stock ?? l.stock };
  });
}

export function removeProduct(lines: readonly CartLine[], productId: number): CartLine[] {
  return lines.filter((l) => l.productId !== productId);
}

/** Units in the cart (for the badge), as on the website. */
export function unitCount(lines: readonly CartLine[]): number {
  return lines.reduce((sum, l) => sum + l.quantity, 0);
}

export interface FreshProduct {
  name: string;
  image_url: string;
  price: number;
  stock: number;
}

/**
 * Bring the stored snapshots up to date with what the catalogue says now, and
 * lower any quantity that is above the stock now on hand. Returns the new lines
 * and the products whose quantity was lowered.
 */
export function refreshLines(lines: readonly CartLine[], fresh: ReadonlyMap<number, FreshProduct>): { lines: CartLine[]; reduced: number[]; changed: boolean } {
  const reduced: number[] = [];
  let changed = false;
  const next = lines.map((l) => {
    const f = fresh.get(l.productId);
    if (!f) return l;
    const limit = limitFor(f.stock);
    const quantity = limit > 0 && l.quantity > limit ? limit : l.quantity;
    if (quantity !== l.quantity) reduced.push(l.productId);
    const updated: CartLine = { ...l, quantity, name: f.name, imagePath: f.image_url, price: f.price, stock: f.stock };
    if (JSON.stringify(updated) !== JSON.stringify(l)) changed = true;
    return updated;
  });
  return { lines: next, reduced, changed };
}

const isObject = (v: unknown): v is Record<string, unknown> => typeof v === 'object' && v !== null && !Array.isArray(v);

/**
 * Lines read back from storage. Anything unreadable (another version, damaged
 * text, a missing field, a repeated product) is dropped, never trusted.
 */
export function parseStoredCart(raw: unknown): CartLine[] {
  if (!isObject(raw) || raw.version !== STORAGE_VERSION || !Array.isArray(raw.lines)) return [];
  const seen = new Set<number>();
  const lines: CartLine[] = [];
  for (const item of raw.lines) {
    if (!isObject(item)) continue;
    const { productId, quantity, name, imagePath, price, stock } = item;
    if (typeof productId !== 'number' || !Number.isInteger(productId) || productId < 1 || seen.has(productId)) continue;
    if (typeof quantity !== 'number' || !Number.isFinite(quantity) || quantity < 1) continue;
    if (typeof name !== 'string' || !name.trim()) continue;
    if (typeof price !== 'number' || !Number.isFinite(price) || price < 0) continue;
    seen.add(productId);
    lines.push({
      productId,
      quantity: Math.min(MAX_QTY, Math.floor(quantity)),
      name,
      imagePath: typeof imagePath === 'string' ? imagePath : '',
      price,
      stock: typeof stock === 'number' && Number.isFinite(stock) ? stock : 0,
    });
  }
  return lines;
}

export function serializeCart(lines: readonly CartLine[]): { version: number; lines: CartLine[] } {
  return { version: STORAGE_VERSION, lines: [...lines] };
}
