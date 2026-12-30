/**
 * Safepay through the backend's existing routes (backend/app/api/payments.py):
 *
 *   POST /api/payment/safepay/{id}/start   body { phone }
 *     -> { order_id, checkout_url | null, payment_status, total_amount }
 *   POST /api/payment/safepay/{id}/status  body { phone }
 *     -> { order_id, payment_status, total_amount, status, order_status }
 *        status is one of paid | pending | failed | closed | refund
 *
 * The phone (the one the order was placed with) travels in the body, never in
 * a URL. Only the backend's `status` can say a payment succeeded. Nothing here
 * logs a URL, a phone number or a token.
 */
import { ApiError, isApiError } from '../api/errors';
import { routes } from '../api/routes';
import type { CheckoutApi } from '../checkout/quote';

const isObject = (v: unknown): v is Record<string, unknown> => typeof v === 'object' && v !== null && !Array.isArray(v);

// ── Start ────────────────────────────────────────────────────────────────────

export interface StartedPayment {
  orderId: number;
  checkoutUrl: string | null;
  paymentStatus: string;
  total: number;
}

export function parseStart(raw: unknown): StartedPayment | null {
  if (!isObject(raw)) return null;
  const { order_id: id, checkout_url: url, payment_status: status, total_amount: total } = raw;
  if (typeof id !== 'number' || !Number.isInteger(id) || id < 1 || typeof status !== 'string' || typeof total !== 'number' || !Number.isFinite(total)) return null;
  return { orderId: id, checkoutUrl: typeof url === 'string' && url ? url : null, paymentStatus: status, total };
}

export async function startPayment(api: CheckoutApi, orderId: number, phone: string): Promise<StartedPayment> {
  const raw = await api.post<unknown>(routes.safepayStart(orderId), { phone }, { auth: false });
  const started = parseStart(raw);
  if (!started || started.orderId !== orderId) throw new ApiError('invalid_response', 'The server sent a payment reply the app could not read.');
  return started;
}

/**
 * The hosted checkout address, if it is safe to open: https, on Safepay's own
 * domain, with no embedded credentials. Anything else is refused (the app never
 * opens an address just because the server sent it). Returns the URL unchanged.
 */
export function validateCheckoutUrl(url: string | null | undefined): string | null {
  if (!url || /\s/.test(url)) return null;
  const m = /^https:\/\/([^/?#]*)(?:[/?#].*)?$/i.exec(url);
  if (!m) return null;
  const authority = m[1];
  if (authority.includes('@')) return null; // user:password@host tricks
  const host = authority.replace(/:\d{1,5}$/, '').toLowerCase();
  const ok = host === 'getsafepay.com' || host.endsWith('.getsafepay.com');
  return ok ? url : null;
}

export type SessionResult =
  | { kind: 'ready'; url: string; total: number }
  /** The backend says it is already paid: still confirmed through the status check. */
  | { kind: 'paid'; total: number }
  | { kind: 'refused'; message: string; retryable: boolean };

export const BAD_URL_MESSAGE = 'Safepay did not return a payment page the app can safely open. Please try again in a moment.';

/** Step two of paying: ask for the order's hosted checkout page, and check it before it is opened. */
export async function openPaymentSession(api: CheckoutApi, orderId: number, phone: string): Promise<SessionResult> {
  let started: StartedPayment;
  try {
    started = await startPayment(api, orderId, phone);
  } catch (e) {
    if (!isApiError(e)) return { kind: 'refused', message: 'Something went wrong. Please try again.', retryable: true };
    const retryable = e.isConnectionProblem || e.code === 'invalid_response' || e.status === 502 || e.status === 503 || e.status === 429;
    return { kind: 'refused', message: e.message, retryable };
  }
  if (started.paymentStatus === 'paid') return { kind: 'paid', total: started.total };
  const url = validateCheckoutUrl(started.checkoutUrl);
  if (!url) return { kind: 'refused', message: BAD_URL_MESSAGE, retryable: true };
  return { kind: 'ready', url, total: started.total };
}

// ── Status ───────────────────────────────────────────────────────────────────

export type PaymentStatus = 'paid' | 'pending' | 'failed' | 'closed' | 'refund' | 'unknown';

export interface PaymentCheck {
  orderId: number;
  status: PaymentStatus;
  paymentStatus: string;
  orderStatus: string;
  total: number;
}

const KNOWN: readonly string[] = ['paid', 'pending', 'failed', 'closed', 'refund'];

export function parseCheck(raw: unknown): PaymentCheck | null {
  if (!isObject(raw)) return null;
  const { order_id: id, status, payment_status: paymentStatus, total_amount: total } = raw;
  if (typeof id !== 'number' || !Number.isInteger(id) || id < 1 || typeof status !== 'string' || typeof total !== 'number' || !Number.isFinite(total)) return null;
  return {
    orderId: id,
    // A status the app does not know is never treated as success.
    status: KNOWN.includes(status) ? (status as PaymentStatus) : 'unknown',
    paymentStatus: typeof paymentStatus === 'string' ? paymentStatus : '',
    orderStatus: typeof raw.order_status === 'string' ? raw.order_status : '',
    total,
  };
}

export async function checkPayment(api: CheckoutApi, orderId: number, phone: string): Promise<PaymentCheck> {
  const raw = await api.post<unknown>(routes.safepayStatus(orderId), { phone }, { auth: false });
  const check = parseCheck(raw);
  if (!check || check.orderId !== orderId) throw new ApiError('invalid_response', 'The server sent a payment status the app could not read.');
  return check;
}

export interface StatusView {
  title: string;
  text: string;
  tone: 'success' | 'waiting' | 'bad';
  /** The customer can open Safepay (again) for this order: supported by the backend for pending and failed payments. */
  canPay: boolean;
  /** Checking again can change the answer. */
  canCheck: boolean;
  /** Nothing more can happen to this order's payment, so the reminder may be dismissed. */
  dismissible: boolean;
}

/** What to tell the customer for each answer the backend can give. Wording follows the website's payment-result page. */
export function describeStatus(status: PaymentStatus): StatusView {
  switch (status) {
    case 'paid':
      return { title: 'Payment received', text: 'Safepay has confirmed your payment.', tone: 'success', canPay: false, canCheck: false, dismissible: true };
    case 'pending':
      return {
        title: 'Payment not confirmed yet',
        text: 'We have not received confirmation of this payment yet. If you have just paid, it will be confirmed shortly: do not pay again, and check again in a moment.',
        tone: 'waiting', canPay: true, canCheck: true, dismissible: false,
      };
    case 'failed':
      return { title: 'Payment not completed', text: 'The payment did not go through. Your order is still held, so you can try again.', tone: 'bad', canPay: true, canCheck: true, dismissible: false };
    case 'closed':
      return {
        title: 'Order closed',
        text: 'This order is no longer open for payment. It may have expired or been cancelled. If you were charged, please contact us with your order number.',
        tone: 'bad', canPay: false, canCheck: false, dismissible: true,
      };
    case 'refund':
      return {
        title: 'Payment received for a closed order',
        text: 'Safepay confirmed a payment, but this order had already been cancelled or had expired, so it will not be delivered. The payment needs to be refunded: please contact us with your order number. Do not pay again.',
        tone: 'bad', canPay: false, canCheck: false, dismissible: true,
      };
    default:
      return { title: 'Could not read the payment status', text: 'We could not tell where this payment stands. Please check again in a moment. Do not pay again if you have already paid.', tone: 'waiting', canPay: false, canCheck: true, dismissible: false };
  }
}
