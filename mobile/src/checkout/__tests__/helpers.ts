import { ApiError } from '../../api/errors';
import type { CheckoutApi, Quote } from '../quote';
import type { CheckoutValues } from '../validation';

export const goodValues: CheckoutValues = { name: 'Ayesha Khan', email: 'ayesha@example.com', phone: '0300 1234567', address: 'House 12, Street 4, Lahore' };
export const lines = [{ productId: 1, quantity: 2 }, { productId: 2, quantity: 1 }];

export const goodQuote: Quote = {
  lines: [
    { productId: 1, quantity: 2, original: 100, price: 80, label: '20% OFF' },
    { productId: 2, quantity: 1, original: 250, price: 250, label: null },
  ],
  subtotal: 450,
  discount: 40,
  total: 410,
  complete: true,
};

export const orderReply = (extra: Record<string, unknown> = {}) => ({
  id: 41, customer_name: 'Ayesha Khan', customer_email: 'ayesha@example.com', customer_phone: '03001234567', shipping_address: 'House 12',
  payment_method: 'cod', payment_status: 'cod', items: [{ product_id: 1, name: 'Sofa', price: 80, quantity: 2, original_price: 100 }, { product_id: 2, name: 'Bed', price: 250, quantity: 1 }],
  total_amount: 410, status: 'pending', phone_verified: false, email_sent: true, ...extra,
});

/** A fake API: answers by path (a value, or a function that may throw), recording every call. */
export function fakeApi(answers: Record<string, unknown>) {
  const calls: { method: 'get' | 'post'; path: string; body?: unknown; options?: Record<string, unknown> }[] = [];
  const answer = (path: string) => {
    const a = answers[path];
    const v = typeof a === 'function' ? (a as () => unknown)() : a;
    if (v instanceof Error) throw v;
    return v;
  };
  const api: CheckoutApi = {
    async get<T>(path: string, options?: Record<string, unknown>) {
      calls.push({ method: 'get', path, options });
      return answer(path) as T;
    },
    async post<T>(path: string, body?: unknown, options?: Record<string, unknown>) {
      calls.push({ method: 'post', path, body, options });
      return answer(path) as T;
    },
  };
  return { api, calls, orderCalls: () => calls.filter((c) => c.path === '/api/orders') };
}

export const apiError = (status: number, message: string, code = 'request_failed', details = {}) => new ApiError(code, message, status, details);
