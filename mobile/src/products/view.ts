/**
 * Decisions the product screens make, with no React in them (so they are tested
 * in plain Node). Mirrors the website where it already decides the same thing:
 * frontend/assets/js/utils/productView.js (stock) and offers.js (prices).
 */
import { joinUrl, normalizeBaseUrl } from '../config/urls';
import type { Offer, Product, ProductQuery } from './types';

/** At or below this many units the page says "Only N left" (the website's LOW_STOCK). */
export const LOW_STOCK = 5;

const isObject = (v: unknown): v is Record<string, unknown> => typeof v === 'object' && v !== null && !Array.isArray(v);
const text = (v: unknown): string | null => (typeof v === 'string' && v.trim() ? v : null);
const num = (v: unknown): number | null => (typeof v === 'number' && Number.isFinite(v) ? v : null);

/** One product from a reply, or null when it lacks what the app cannot do without (id, name, price). */
export function parseProduct(raw: unknown): Product | null {
  if (!isObject(raw)) return null;
  const id = num(raw.id);
  const name = text(raw.name);
  const price = num(raw.price);
  if (id === null || !Number.isInteger(id) || id < 1 || name === null || price === null || price < 0) return null;
  return {
    id,
    name,
    category: text(raw.category) ?? '',
    subcategory: text(raw.subcategory) ?? '',
    price,
    tags: Array.isArray(raw.tags) ? raw.tags.filter((t): t is string => typeof t === 'string') : [],
    image_url: typeof raw.image_url === 'string' ? raw.image_url : '',
    model_url: text(raw.model_url),
    width_cm: num(raw.width_cm),
    depth_cm: num(raw.depth_cm),
    height_cm: num(raw.height_cm),
    dims_source: text(raw.dims_source),
    color: text(raw.color),
    material: text(raw.material),
    style: text(raw.style),
    source: text(raw.source),
    license: text(raw.license),
    stock: num(raw.stock) ?? 0,
  };
}

/** A list reply: unreadable items are dropped, a non-list is an error (null). */
export function parseProducts(raw: unknown): Product[] | null {
  if (!Array.isArray(raw)) return null;
  return raw.map(parseProduct).filter((p): p is Product => p !== null);
}

export function parseOffer(raw: unknown): Offer | null {
  if (!isObject(raw)) return null;
  const productId = num(raw.product_id);
  const sale = num(raw.sale_price);
  const original = num(raw.original_price);
  if (productId === null || sale === null || original === null || sale <= 0 || sale >= original) return null;
  return {
    product_id: productId,
    sale_price: sale,
    original_price: original,
    saved: num(raw.saved) ?? original - sale,
    label: text(raw.label) ?? '',
    in_stock: raw.in_stock !== false,
    ends_at: text(raw.ends_at),
  };
}

export function parseOffers(raw: unknown): Offer[] | null {
  if (!Array.isArray(raw)) return null;
  return raw.map(parseOffer).filter((o): o is Offer => o !== null);
}

/** "Rs. 12,500" (whole rupees) or "Rs. 12,500.50" when there are paisa. */
export function formatPrice(value: number): string {
  const rounded = Math.round(value * 100) / 100;
  const [whole, frac] = rounded.toFixed(2).split('.');
  const grouped = whole.replace(/\B(?=(\d{3})+(?!\d))/g, ',');
  return `Rs. ${grouped}${frac === '00' ? '' : `.${frac}`}`;
}

export type StockKind = 'in' | 'low' | 'out' | 'unknown';
export interface StockState {
  kind: StockKind;
  label: string;
  inStock: boolean;
}

export function stockState(stock: unknown): StockState {
  const n = typeof stock === 'number' ? stock : Number.NaN;
  if (!Number.isFinite(n)) return { kind: 'unknown', label: 'Availability unavailable', inStock: false };
  const units = Math.max(0, Math.floor(n));
  if (units <= 0) return { kind: 'out', label: 'Out of stock', inStock: false };
  if (units <= LOW_STOCK) return { kind: 'low', label: `Only ${units} left in stock`, inStock: true };
  return { kind: 'in', label: 'In stock', inStock: true };
}

export interface PriceView {
  current: string;
  /** The price before the discount; null when there is no discount. */
  original: string | null;
  /** e.g. "20% OFF"; null when there is no discount. */
  badge: string | null;
  /** What the customer saves, e.g. "Save Rs. 2,500"; null when there is no discount. */
  saving: string | null;
}

/** A discount counts only when it really lowers the price. */
export function priceView(product: Product, offer?: Offer | null): PriceView {
  if (offer && offer.sale_price > 0 && offer.sale_price < product.price) {
    const saved = product.price - offer.sale_price;
    return {
      current: formatPrice(offer.sale_price),
      original: formatPrice(product.price),
      badge: offer.label || `${Math.round((saved / product.price) * 100)}% OFF`,
      saving: `Save ${formatPrice(saved)}`,
    };
  }
  return { current: formatPrice(product.price), original: null, badge: null, saving: null };
}

const LOOPBACK = /^(localhost|0\.0\.0\.0|127(\.\d{1,3}){3}|\[?::1\]?)$/i;

/**
 * The address to load a product image from.
 *  - "./assets/thumbnails/x.png" is a file of the website: joined to the website's address.
 *  - An absolute address is used as is, except one that points at the PC's own loopback
 *    (the admin dashboard stores "http://127.0.0.1:8000/product-images/x.jpg"): on a phone
 *    that is the phone, so the same path is loaded from the backend's address instead.
 * Returns null when the product has no image.
 */
export function imageUrl(imagePath: string, webBase: string, apiBase: string): string | null {
  const path = imagePath.trim().replace(/ /g, '%20');
  if (!path) return null;
  const absolute = /^(https?):\/\/(\[[^\]]+\]|[^/:?#]+)(?::\d+)?(\/.*)?$/i.exec(path);
  if (absolute) {
    if (!LOOPBACK.test(absolute[2])) return path;
    return joinUrl(normalizeBaseUrl(apiBase), absolute[3] ?? '/');
  }
  return joinUrl(webBase, path.replace(/^\.\//, ''));
}

/** "coffee_tables" -> "Coffee tables". */
export function humanize(value: string): string {
  const words = value.replace(/_/g, ' ').trim();
  return words.charAt(0).toUpperCase() + words.slice(1);
}

const DIMENSION_SOURCES: Record<string, string> = {
  verified: 'Verified size',
  model_measured: 'Measured from the 3D model',
  estimated: 'Estimated size',
  manual: 'Size entered by the store',
};

export interface SpecRow {
  label: string;
  value: string;
}

/** Only what is recorded: a missing value is left out, never replaced by a guess. */
export function specRows(product: Product): SpecRow[] {
  const rows: SpecRow[] = [];
  if (product.category) rows.push({ label: 'Room', value: product.category });
  if (product.subcategory) rows.push({ label: 'Type', value: humanize(product.subcategory) });
  if (product.style) rows.push({ label: 'Style', value: product.style });
  if (product.material) rows.push({ label: 'Material', value: product.material });
  if (product.color) rows.push({ label: 'Colour', value: product.color });
  const { width_cm: w, depth_cm: d, height_cm: h } = product;
  if (w && d && h) {
    rows.push({ label: 'Size (W × D × H)', value: `${Math.round(w)} × ${Math.round(d)} × ${Math.round(h)} cm` });
    const how = product.dims_source ? DIMENSION_SOURCES[product.dims_source] : undefined;
    if (how) rows.push({ label: 'Size source', value: how });
  }
  rows.push({ label: 'Availability', value: stockState(product.stock).label });
  return rows;
}

/**
 * The product page's sentence, built from recorded fields exactly as the website
 * builds it (the backend has no description field). Says nothing the data does not.
 */
export function describe(product: Product): string {
  const type = product.tags[1] || 'piece';
  const lead = [product.style, type].filter(Boolean).join(' ').toLowerCase();
  const material = product.material ? ` in ${product.material.toLowerCase()}` : '';
  const room = product.category ? ` for the ${product.category.toLowerCase()}` : '';
  let out = `A ${lead}${material}${room}.`;
  const { width_cm: w, depth_cm: d, height_cm: h } = product;
  if (w && d && h) {
    out += ` It measures ${Math.round(w)} × ${Math.round(d)} × ${Math.round(h)} cm (W × D × H).`;
  }
  return out.charAt(0).toUpperCase() + out.slice(1);
}

/** The licence line for the 3D model, when the catalogue records one. */
export function modelCredit(product: Product): string | null {
  if (!product.source) return null;
  return product.license ? `3D model: ${product.source} (${product.license})` : `3D model: ${product.source}`;
}

/**
 * A search with no word of two or more letters matches everything on the backend
 * (it ignores one-letter words), so it is sent as no search at all.
 */
export function normalizeQuery(raw: string | null | undefined): string {
  const words = (raw ?? '').trim().toLowerCase().replace(/\s+/g, ' ').slice(0, 80).split(' ');
  return words.some((w) => w.length > 1) ? words.join(' ') : '';
}

/** A stable cache key for one list request. */
export function queryKey(query: ProductQuery): string {
  return JSON.stringify([query.category?.trim() || '', normalizeQuery(query.q)]);
}

/** The most recently added in-stock products (the backend lists by id, oldest first). */
export function latestProducts(products: Product[], limit: number): Product[] {
  return products
    .filter((p) => stockState(p.stock).inStock)
    .sort((a, b) => b.id - a.id)
    .slice(0, limit);
}

/** Products that have a discount right now, biggest saving first. */
export function discountedProducts(products: Product[], offers: ReadonlyMap<number, Offer>, limit: number): Product[] {
  return products
    .filter((p) => offers.has(p.id) && stockState(p.stock).inStock)
    .sort((a, b) => (offers.get(b.id)?.saved ?? 0) - (offers.get(a.id)?.saved ?? 0))
    .slice(0, limit);
}

/** "Ayesha Khan" -> "Ayesha". */
export function firstName(name: string | null | undefined): string {
  return (name ?? '').trim().split(/\s+/)[0] ?? '';
}
