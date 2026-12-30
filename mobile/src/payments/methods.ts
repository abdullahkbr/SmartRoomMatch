/**
 * Which payment methods checkout offers. Cash on Delivery is always there;
 * Safepay only when the backend says it is set up (GET /api/orders/payment-info
 * -> { safepay: boolean }). A method that cannot work is never shown.
 */
import { routes } from '../api/routes';
import type { CheckoutApi } from '../checkout/quote';

export type PaymentMethod = 'cod' | 'safepay';

export interface PaymentInfo {
  safepay: boolean;
}

/** What the server offers, or null when it could not be read (then only COD is offered). */
export async function fetchPaymentInfo(api: CheckoutApi): Promise<PaymentInfo | null> {
  try {
    const raw = await api.get<unknown>(routes.paymentInfo, { auth: false });
    if (typeof raw !== 'object' || raw === null) return null;
    return { safepay: (raw as { safepay?: unknown }).safepay === true };
  } catch {
    return null;
  }
}

export function availableMethods(info: PaymentInfo | null): PaymentMethod[] {
  return info?.safepay ? ['cod', 'safepay'] : ['cod'];
}

/** The chosen method if it is still on offer, otherwise Cash on Delivery. */
export function resolveMethod(selected: PaymentMethod, available: readonly PaymentMethod[]): PaymentMethod {
  return available.includes(selected) ? selected : 'cod';
}

export const METHOD_LABEL: Record<PaymentMethod, string> = { cod: 'Cash on Delivery', safepay: 'Safepay (online payment)' };
