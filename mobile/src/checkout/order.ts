/**
 * Placing a Cash on Delivery order: POST /api/orders. Pure of React Native.
 *
 * The one rule that matters: success is reported ONLY when the server answers
 * with a readable, successful order. Anything unclear (a timeout, a dropped
 * connection, a 5xx, a success reply that cannot be read) is "ambiguous": the
 * order may exist, so the app never retries by itself and tells the customer to
 * check before ordering again.
 */
import { isApiError } from '../api/errors';
import { routes } from '../api/routes';
import type { CheckoutApi, Quote } from './quote';
import type { CheckoutField, CheckoutValues } from './validation';

export interface OrderLineInput {
  productId: number;
  quantity: number;
}

export interface OrderPayload {
  customer_name: string;
  customer_email: string;
  customer_phone: string;
  shipping_address: string;
  payment_method: 'cod' | 'safepay';
  items: { product_id: number; quantity: number }[];
  expected_total: number;
  verification_token?: string;
}

/**
 * The request body. `expected_total` is the server's own quote (it refuses the
 * order if the price moved), never a figure worked out in the app. No coupon
 * code is ever sent: coupons are closed.
 */
export function buildOrderPayload(values: CheckoutValues, lines: readonly OrderLineInput[], quote: Quote, verificationToken?: string | null, method: 'cod' | 'safepay' = 'cod'): OrderPayload {
  return {
    customer_name: values.name.split(/\s+/).filter(Boolean).join(' '),
    customer_email: values.email.trim(),
    customer_phone: values.phone.trim(),
    shipping_address: values.address.trim(),
    payment_method: method,
    items: lines.map((l) => ({ product_id: l.productId, quantity: l.quantity })),
    expected_total: quote.total,
    ...(verificationToken ? { verification_token: verificationToken } : {}),
  };
}

export interface PlacedOrder {
  id: number;
  total: number;
  paymentMethod: string;
  paymentStatus: string;
  status: string;
  items: { name: string; quantity: number; price: number }[];
  /** Whether the confirmation e-mail went out. */
  emailSent: boolean;
}

const isObject = (v: unknown): v is Record<string, unknown> => typeof v === 'object' && v !== null && !Array.isArray(v);

/** An order from the server's reply, or null when it is not clearly a placed order of the expected method. */
export function parseOrder(raw: unknown, expectedMethod: 'cod' | 'safepay' = 'cod'): PlacedOrder | null {
  if (!isObject(raw)) return null;
  const { id, total_amount: total, payment_method: method, status, payment_status: payStatus } = raw;
  if (typeof id !== 'number' || !Number.isInteger(id) || id < 1) return null;
  if (typeof total !== 'number' || !Number.isFinite(total) || total < 0) return null;
  if (method !== expectedMethod || typeof status !== 'string') return null;
  const items = Array.isArray(raw.items)
    ? raw.items.filter(isObject).map((i) => ({ name: String(i.name ?? ''), quantity: Number(i.quantity) || 1, price: Number(i.price) || 0 }))
    : [];
  return { id, total, paymentMethod: expectedMethod, paymentStatus: typeof payStatus === 'string' ? payStatus : '', status, items, emailSent: raw.email_sent === true };
}

export type PlaceResult =
  | { kind: 'placed'; order: PlacedOrder }
  /** Stock or price changed (HTTP 409). Nothing was placed. */
  | { kind: 'conflict'; message: string; priceChanged: boolean }
  /** The phone verification was refused or is missing. Nothing was placed. */
  | { kind: 'verification'; message: string }
  /** The server rejected the details. Nothing was placed. */
  | { kind: 'invalid'; message: string; fields: Partial<Record<CheckoutField, string>> }
  /** Some other clear refusal (for example too many requests). Nothing was placed. */
  | { kind: 'error'; message: string }
  /** The outcome is unknown: the order may have been placed. */
  | { kind: 'ambiguous'; message: string };

export const AMBIGUOUS_MESSAGE =
  'We could not confirm whether your order was placed. Please check your e-mail for an order confirmation, or contact us, before ordering again, so you are not charged twice.';

const FIELD_HINTS: [RegExp, CheckoutField][] = [[/name/i, 'name'], [/e-?mail/i, 'email'], [/phone/i, 'phone'], [/address/i, 'address']];

function mapFields(fields: Record<string, string> | undefined): Partial<Record<CheckoutField, string>> {
  const out: Partial<Record<CheckoutField, string>> = {};
  for (const [key, message] of Object.entries(fields ?? {})) {
    const hit = FIELD_HINTS.find(([re]) => re.test(key));
    if (hit) out[hit[1]] = message;
  }
  return out;
}

/** What a failed POST means. `hadToken`: a verification token was sent with it. */
export function classifyFailure(error: unknown, hadToken: boolean): PlaceResult {
  if (!isApiError(error)) return { kind: 'ambiguous', message: AMBIGUOUS_MESSAGE };
  const { status, message } = error;

  // No answer, or an answer that cannot be trusted either way: the order may exist.
  if (error.isConnectionProblem || error.code === 'aborted' || error.code === 'invalid_response' || status >= 500) {
    return { kind: 'ambiguous', message: AMBIGUOUS_MESSAGE };
  }
  if (status === 409) return { kind: 'conflict', message, priceChanged: /prices have changed/i.test(message) };
  if (status === 404) return { kind: 'conflict', message, priceChanged: false }; // a product no longer exists
  if (status === 403 || (status === 400 && hadToken && /verif/i.test(message))) return { kind: 'verification', message };
  if (status === 422 || status === 400) return { kind: 'invalid', message, fields: mapFields(error.details.fields) };
  return { kind: 'error', message };
}

/** Order creation can include sending an e-mail, so it is given longer than an ordinary request. */
export const ORDER_TIMEOUT_MS = 45_000;

/** One attempt, never repeated here. */
export async function placeOrder(api: CheckoutApi, payload: OrderPayload): Promise<PlaceResult> {
  let raw: unknown;
  try {
    // Not tied to the customer's session: orders are placed by phone number, as on the website.
    raw = await api.post<unknown>(routes.orders, payload, { auth: false, timeoutMs: ORDER_TIMEOUT_MS });
  } catch (error) {
    return classifyFailure(error, payload.verification_token !== undefined);
  }
  const order = parseOrder(raw, payload.payment_method);
  // A success reply that is not a clear order of the method asked for is not proof of anything.
  if (!order) return { kind: 'ambiguous', message: AMBIGUOUS_MESSAGE };
  return { kind: 'placed', order };
}

/** Cash on Delivery: the same single attempt. */
export const placeCodOrder = placeOrder;
