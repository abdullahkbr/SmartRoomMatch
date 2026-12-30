/**
 * The server's price for the cart: POST /api/discounts/quote. Its prices,
 * discount and total are the ones shown at checkout and sent as `expected_total`;
 * the app never works the final amount out itself.
 */
import { ApiError } from '../api/errors';
import { routes } from '../api/routes';

export interface QuoteLine {
  productId: number;
  quantity: number;
  /** One unit before any discount. */
  original: number;
  /** One unit now (after a discount, if any). */
  price: number;
  label: string | null;
}

export interface Quote {
  lines: QuoteLine[];
  subtotal: number;
  discount: number;
  total: number;
  /** False when something in the cart can no longer be bought. */
  complete: boolean;
}

export interface CartItem {
  productId: number;
  quantity: number;
}

/** The slice of the API client checkout needs. */
export interface CheckoutApi {
  get<T>(path: string, options?: { auth?: boolean; timeoutMs?: number }): Promise<T>;
  post<T>(path: string, body?: unknown, options?: { auth?: boolean; timeoutMs?: number }): Promise<T>;
}

const isObject = (v: unknown): v is Record<string, unknown> => typeof v === 'object' && v !== null && !Array.isArray(v);
const money = (v: unknown): number | null => (typeof v === 'number' && Number.isFinite(v) && v >= 0 ? v : null);

export function parseQuote(raw: unknown): Quote | null {
  if (!isObject(raw) || !Array.isArray(raw.lines) || typeof raw.complete !== 'boolean') return null;
  const subtotal = money(raw.subtotal);
  const discount = money(raw.discount);
  const total = money(raw.total);
  if (subtotal === null || discount === null || total === null) return null;
  const lines: QuoteLine[] = [];
  for (const l of raw.lines) {
    if (!isObject(l)) return null;
    const original = money(l.original_price);
    const price = money(l.price);
    if (typeof l.product_id !== 'number' || !Number.isInteger(l.product_id) || typeof l.quantity !== 'number' || !Number.isInteger(l.quantity) || l.quantity < 1 || original === null || price === null) return null;
    lines.push({ productId: l.product_id, quantity: l.quantity, original, price, label: typeof l.label === 'string' && l.label ? l.label : null });
  }
  return { lines, subtotal, discount, total, complete: raw.complete };
}

export async function fetchQuote(api: CheckoutApi, items: readonly CartItem[]): Promise<Quote> {
  // Public and read-only, so the session token is left off.
  const raw = await api.post<unknown>(routes.discountQuote, { items: items.map((i) => ({ product_id: i.productId, quantity: i.quantity })) }, { auth: false });
  const quote = parseQuote(raw);
  if (!quote) throw new ApiError('invalid_response', 'The server sent a price the app could not read.');
  return quote;
}

/** Whether the quote prices exactly this cart: every line, same quantities, nothing missing. */
export function quoteCovers(quote: Quote, items: readonly CartItem[]): boolean {
  if (!quote.complete || items.length === 0 || quote.lines.length !== items.length) return false;
  const priced = new Map(quote.lines.map((l) => [l.productId, l.quantity] as const));
  return items.every((i) => priced.get(i.productId) === i.quantity);
}
