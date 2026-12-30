/**
 * Looking an order up and getting its receipt, through the backend's existing routes
 * (backend/app/api/orders.py):
 *
 *   GET  /api/orders/track?order_id=&phone=
 *     -> { id, status, payment_method, payment_status, items: [{ name, price, quantity }], total_amount, created_at }
 *   POST /api/orders/{id}/receipt   body { phone }
 *     -> the receipt (backend/app/services/receipt.py build_receipt)
 *
 * What is shown is only what these replies say. Nothing is assumed paid: the
 * receipt's own `payment.is_paid` and the order's `payment_status` decide the wording.
 */
import { isApiError } from '../api/errors';
import { routes } from '../api/routes';
import { validatePhone } from '../checkout/validation';

export interface OrdersApi {
  get<T>(path: string, options?: { auth?: boolean; query?: Record<string, string | number | boolean | null | undefined> }): Promise<T>;
  post<T>(path: string, body?: unknown, options?: { auth?: boolean }): Promise<T>;
}

const isObject = (v: unknown): v is Record<string, unknown> => typeof v === 'object' && v !== null && !Array.isArray(v);
const num = (v: unknown): number | null => (typeof v === 'number' && Number.isFinite(v) ? v : null);
const str = (v: unknown): string => (typeof v === 'string' ? v : '');

export const ORDER_ID_MAX = 2_147_483_647;

/** The order number as a positive whole number, or null. A leading "#" is allowed. */
export function parseOrderNumber(value: string): number | null {
  const t = value.trim().replace(/^#/, '');
  if (!/^\d{1,10}$/.test(t)) return null;
  const n = Number(t);
  return n >= 1 && n <= ORDER_ID_MAX ? n : null;
}

export interface LookupErrors {
  orderNumber?: string;
  phone?: string;
}

export function validateLookup(orderNumber: string, phone: string): LookupErrors {
  const errors: LookupErrors = {};
  if (!orderNumber.trim()) errors.orderNumber = 'Enter your order number.';
  else if (parseOrderNumber(orderNumber) === null) errors.orderNumber = 'The order number is a whole number, for example 41.';
  const phoneProblem = validatePhone(phone);
  if (phoneProblem) errors.phone = phoneProblem;
  return errors;
}

// ── Tracking ─────────────────────────────────────────────────────────────────

export interface TrackedItem {
  name: string;
  price: number;
  quantity: number;
}

export interface TrackedOrder {
  id: number;
  status: string;
  paymentMethod: string;
  paymentStatus: string;
  items: TrackedItem[];
  total: number;
  createdAt: string | null;
}

export function parseTracked(raw: unknown): TrackedOrder | null {
  if (!isObject(raw)) return null;
  const id = num(raw.id);
  const total = num(raw.total_amount);
  if (id === null || !Number.isInteger(id) || id < 1 || total === null || total < 0) return null;
  if (typeof raw.status !== 'string' || typeof raw.payment_status !== 'string') return null;
  const items = Array.isArray(raw.items)
    ? raw.items.filter(isObject).map((i) => ({ name: str(i.name), price: num(i.price) ?? 0, quantity: num(i.quantity) ?? 1 }))
    : [];
  return {
    id,
    status: raw.status,
    paymentMethod: str(raw.payment_method),
    paymentStatus: raw.payment_status,
    items,
    total,
    createdAt: typeof raw.created_at === 'string' && raw.created_at ? raw.created_at : null,
  };
}

export type LookupResult<T> =
  | { kind: 'found'; value: T }
  /** 404: no order matches (wrong number or phone; the backend does not say which). */
  | { kind: 'not_found'; message: string }
  /** 400 / 422: the details were refused. */
  | { kind: 'invalid'; message: string }
  /** 429. */
  | { kind: 'rate_limited'; message: string }
  /** No answer from the server. */
  | { kind: 'offline'; message: string }
  /** Anything else, including a reply the app cannot read. */
  | { kind: 'error'; message: string };

const OFFLINE = 'Could not reach RoomFit. Check your connection and try again.';
const UNREADABLE = 'The server sent a reply the app could not read. Please try again.';

export function classifyLookupError(error: unknown): Exclude<LookupResult<never>, { kind: 'found' }> {
  if (!isApiError(error)) return { kind: 'error', message: 'Something went wrong. Please try again.' };
  if (error.isConnectionProblem) return { kind: 'offline', message: OFFLINE };
  if (error.status === 404) return { kind: 'not_found', message: error.message || 'No order matches that order number and phone number.' };
  if (error.status === 429) return { kind: 'rate_limited', message: error.message || 'Too many attempts. Please wait a few minutes and try again.' };
  if (error.status === 400 || error.status === 422) return { kind: 'invalid', message: error.message };
  if (error.code === 'invalid_response') return { kind: 'error', message: UNREADABLE };
  return { kind: 'error', message: error.message || 'Something went wrong. Please try again.' };
}

/** GET /api/orders/track. Public: not tied to the customer's session. */
export async function trackOrder(api: OrdersApi, orderId: number, phone: string): Promise<LookupResult<TrackedOrder>> {
  let raw: unknown;
  try {
    raw = await api.get<unknown>(routes.ordersTrack, { auth: false, query: { order_id: orderId, phone } });
  } catch (e) {
    return classifyLookupError(e);
  }
  const value = parseTracked(raw);
  if (!value || value.id !== orderId) return { kind: 'error', message: UNREADABLE };
  return { kind: 'found', value };
}

// ── Receipt ──────────────────────────────────────────────────────────────────

export interface ReceiptItem {
  name: string;
  unitPrice: number;
  quantity: number;
  lineTotal: number;
}

export interface Receipt {
  receiptNumber: string;
  orderId: number;
  title: string;
  orderDate: string | null;
  orderStatusLabel: string;
  items: ReceiptItem[];
  subtotal: number;
  discount: { code: string | null; amount: number } | null;
  adjustments: number;
  total: number;
  refundDue: number | null;
  currency: string;
  customer: { name: string; email: string; phone: string; address: string };
  payment: { methodLabel: string; status: string; label: string; isPaid: boolean; notice: string };
}

export function parseReceipt(raw: unknown): Receipt | null {
  if (!isObject(raw)) return null;
  const orderId = num(raw.order_id);
  const total = num(raw.total);
  const subtotal = num(raw.subtotal);
  if (orderId === null || !Number.isInteger(orderId) || orderId < 1 || total === null || subtotal === null) return null;
  const pay = raw.payment;
  if (!isObject(pay) || typeof pay.is_paid !== 'boolean' || typeof pay.label !== 'string') return null; // no payment truth, no receipt
  const cust = isObject(raw.customer) ? raw.customer : {};
  const discount = isObject(raw.discount) ? { code: typeof raw.discount.code === 'string' && raw.discount.code ? raw.discount.code : null, amount: num(raw.discount.amount) ?? 0 } : null;
  const items = Array.isArray(raw.items)
    ? raw.items.filter(isObject).map((i) => ({ name: str(i.name), unitPrice: num(i.unit_price) ?? 0, quantity: num(i.quantity) ?? 1, lineTotal: num(i.line_total) ?? 0 }))
    : [];
  return {
    receiptNumber: str(raw.receipt_number),
    orderId,
    title: str(raw.title) || 'Order summary',
    orderDate: typeof raw.order_date === 'string' && raw.order_date ? raw.order_date : null,
    orderStatusLabel: str(raw.order_status_label) || str(raw.order_status),
    items,
    subtotal,
    discount,
    adjustments: num(raw.adjustments) ?? 0,
    total,
    refundDue: num(raw.refund_due),
    currency: str(raw.currency) || 'PKR',
    customer: { name: str(cust.name), email: str(cust.email), phone: str(cust.phone), address: str(cust.address) },
    payment: { methodLabel: str(pay.method_label), status: str(pay.status), label: pay.label, isPaid: pay.is_paid, notice: str(pay.notice) },
  };
}

/** POST /api/orders/{id}/receipt. The phone is in the body, not the address. */
export async function fetchReceipt(api: OrdersApi, orderId: number, phone: string): Promise<LookupResult<Receipt>> {
  let raw: unknown;
  try {
    raw = await api.post<unknown>(routes.ordersReceipt(orderId), { phone }, { auth: false });
  } catch (e) {
    return classifyLookupError(e);
  }
  const value = parseReceipt(raw);
  if (!value || value.orderId !== orderId) return { kind: 'error', message: UNREADABLE };
  return { kind: 'found', value };
}

// ── Wording ──────────────────────────────────────────────────────────────────

const ORDER_STATUS: Record<string, string> = {
  pending: 'Order placed',
  confirmed: 'Confirmed',
  shipped: 'Shipped',
  delivered: 'Delivered',
  cancelled: 'Cancelled',
  expired: 'Expired (not paid in time)',
};

export const orderStatusLabel = (status: string): string => ORDER_STATUS[status] ?? (status ? status.charAt(0).toUpperCase() + status.slice(1).replace(/_/g, ' ') : 'Unknown');

export interface PaymentView {
  label: string;
  tone: 'good' | 'wait' | 'bad' | 'neutral';
}

/**
 * The payment line for the tracking screen, from the backend's own fields only.
 * "Paid" appears only for payment_status "paid" on an order that is still open;
 * a paid order that was closed, or anything not "paid", is never shown as paid.
 */
export function describePayment(method: string, paymentStatus: string, status: string): PaymentView {
  const closed = status === 'cancelled' || status === 'expired';
  if (paymentStatus === 'refund_required' || (paymentStatus === 'paid' && closed)) return { label: 'Payment received but the order was closed. Please contact us about a refund.', tone: 'bad' };
  if (method === 'cod' || paymentStatus === 'cod') return closed ? { label: `Order ${status}. No payment is due.`, tone: 'neutral' } : { label: 'Cash on Delivery. To be paid on delivery, not collected yet.', tone: 'neutral' };
  if (paymentStatus === 'paid') return { label: 'Paid', tone: 'good' };
  if (closed) return { label: `Not paid. Order ${status}.`, tone: 'bad' };
  if (paymentStatus === 'awaiting') return { label: 'Awaiting payment. Not paid yet.', tone: 'wait' };
  if (paymentStatus === 'rejected') return { label: 'Payment failed. Not paid.', tone: 'bad' };
  return { label: 'Payment not confirmed.', tone: 'wait' };
}

/** A date from the backend, for display; the raw text when it cannot be read. */
export function formatOrderDate(value: string | null): string {
  if (!value) return '';
  const hasZone = /(Z|[+-]\d{2}:?\d{2})$/.test(value);
  const d = new Date(hasZone ? value : `${value}Z`);
  if (Number.isNaN(d.getTime())) return value;
  return d.toLocaleDateString('en-GB', { day: 'numeric', month: 'short', year: 'numeric' });
}
