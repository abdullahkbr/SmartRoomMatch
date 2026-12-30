/**
 * The whole Safepay journey, end to end, with fakes: no network, no browser, no
 * real order and no payment. Mirrors what CheckoutScreen and PaymentScreen do.
 */
import { describe, expect, it } from 'vitest';

import { createCartStore, type CartStorage } from '../../cart/store';
import { createSubmitGuard, submitCodOrder, submitSafepayOrder } from '../../checkout/submit';
import { initialOtp } from '../../checkout/verification';
import { apiError, fakeApi, goodQuote, goodValues, lines, orderReply } from '../../checkout/__tests__/helpers';
import { phoneDigits } from '../../checkout/validation';
import { createPendingStore, type PendingStorage } from '../pending';
import { pollPaymentStatus } from '../polling';
import { checkPayment, openPaymentSession } from '../safepay';

const URL_OK = 'https://sandbox.api.getsafepay.com/checkout?beacon=track_abc';
const START = '/api/payment/safepay/41/start';
const STATUS = '/api/payment/safepay/41/status';
const safepayOrder = () => orderReply({ payment_method: 'safepay', payment_status: 'awaiting' });
const startReply = { order_id: 41, checkout_url: URL_OK, payment_status: 'awaiting', total_amount: 410 };
const statusReply = (s: string) => ({ order_id: 41, payment_status: 'awaiting', total_amount: 410, status: s, order_status: 'pending' });

const secureMemory = (): PendingStorage & { data: Map<string, string> } => {
  const data = new Map<string, string>();
  return {
    data,
    read: async (k) => data.get(k) ?? null,
    write: async (k, v) => {
      data.set(k, v);
      return true;
    },
    remove: async (k) => void data.delete(k),
  };
};
const cartMemory = (): CartStorage & { data: Map<string, unknown> } => {
  const data = new Map<string, unknown>();
  return {
    data,
    read: async (k) => (data.has(k) ? JSON.parse(JSON.stringify(data.get(k))) : null),
    write: async (k, v) => {
      data.set(k, JSON.parse(JSON.stringify(v)));
      return true;
    },
  };
};
const sofa = { id: 1, name: 'Sofa', image_url: './a.png', price: 100, stock: 10 };

/** Step one as CheckoutScreen does it. */
async function place(answers: Record<string, unknown>, pending: ReturnType<typeof createPendingStore>) {
  const fake = fakeApi(answers);
  const result = await submitSafepayOrder({
    api: fake.api,
    values: goodValues,
    lines,
    quote: goodQuote,
    otp: initialOtp,
    ownerId: 7,
    onPlaced: async (order, id) => void (await pending.save(id, { orderId: order.id, phone: phoneDigits(goodValues.phone), total: order.total, createdAt: 1 })),
  });
  return { ...fake, result };
}

describe('Safepay order creation (step one)', () => {
  it('sends a Safepay payload, not the COD one, with the server\'s quote as expected_total', async () => {
    const { orderCalls, result } = await place({ '/api/orders': safepayOrder() }, createPendingStore(secureMemory()));
    expect(result.kind).toBe('placed');
    expect(orderCalls()).toHaveLength(1);
    expect(orderCalls()[0].body).toMatchObject({ payment_method: 'safepay', expected_total: 410, customer_phone: '0300 1234567' });
    expect(orderCalls()[0].body).not.toHaveProperty('discount_code');
  });
  it('does not accept a COD order as the answer to a Safepay request', async () => {
    const { result } = await place({ '/api/orders': orderReply() }, createPendingStore(secureMemory()));
    expect(result.kind).toBe('ambiguous');
  });
  it('saves the waiting payment as soon as the order exists, before any payment page', async () => {
    const pending = createPendingStore(secureMemory());
    const { calls } = await place({ '/api/orders': safepayOrder() }, pending);
    expect(await pending.load(7)).toEqual({ orderId: 41, phone: '03001234567', total: 410, createdAt: 1 });
    expect(calls.some((c) => c.path === START)).toBe(false);
  });
  it('a network failure or timeout is ambiguous: nothing saved, no retry, no payment started', async () => {
    for (const err of [apiError(0, 'slow', 'timeout'), apiError(0, 'offline', 'network_error'), apiError(502, 'gateway')]) {
      const pending = createPendingStore(secureMemory());
      const { result, calls, orderCalls } = await place({ '/api/orders': err }, pending);
      expect(result.kind).toBe('ambiguous');
      expect(orderCalls()).toHaveLength(1);
      expect(await pending.load(7)).toBeNull();
      expect(calls.some((c) => c.path === START)).toBe(false);
    }
  });
  it('a stock or price conflict creates nothing and saves nothing', async () => {
    const pending = createPendingStore(secureMemory());
    const { result } = await place({ '/api/orders': apiError(409, 'Only 1 left of “Sofa” — you asked for 2.') }, pending);
    expect(result.kind).toBe('conflict');
    expect(await pending.load(7)).toBeNull();
  });
  it('is blocked, with nothing sent, when the quote does not cover the cart', async () => {
    const fake = fakeApi({});
    const r = await submitSafepayOrder({ api: fake.api, values: goodValues, lines, quote: { ...goodQuote, complete: false }, otp: initialOtp, ownerId: 7, onPlaced: () => {} });
    expect(r.kind).toBe('blocked');
    expect(fake.calls).toHaveLength(0);
  });
  it('presses while an order is being created send one request', async () => {
    let release!: () => void;
    const gate = new Promise<void>((r) => (release = r));
    const fake = fakeApi({});
    const api = {
      ...fake.api,
      post: async (path: string, body?: unknown) => {
        fake.calls.push({ method: 'post', path, body });
        await gate;
        return safepayOrder();
      },
    } as typeof fake.api;
    const guard = createSubmitGuard();
    const press = () => guard.run(() => submitSafepayOrder({ api, values: goodValues, lines, quote: goodQuote, otp: initialOtp, ownerId: 7, onPlaced: () => {} }));
    const first = press();
    expect(await press()).toEqual({ ran: false });
    expect(await press()).toEqual({ ran: false });
    release();
    await first;
    expect(fake.calls.filter((c) => c.path === '/api/orders')).toHaveLength(1);
  });
});

describe('after the order: payment session and confirmation (step two and three)', () => {
  it('starts a session for the saved order and phone, with no second order', async () => {
    const fake = fakeApi({ [START]: startReply });
    const session = await openPaymentSession(fake.api, 41, '03001234567');
    expect(session).toEqual({ kind: 'ready', url: URL_OK, total: 410 });
    expect(fake.orderCalls()).toHaveLength(0);
  });
  it('closing the browser changes nothing: asking again opens the same order, never a new one', async () => {
    const fake = fakeApi({ [START]: startReply });
    await openPaymentSession(fake.api, 41, '03001234567');
    await openPaymentSession(fake.api, 41, '03001234567');
    expect(fake.calls.filter((c) => c.path === START)).toHaveLength(2);
    expect(fake.orderCalls()).toHaveLength(0);
  });

  it('keeps the cart through pending, failed and unclear results, and clears it (and the reminder) only after "paid"', async () => {
    const pending = createPendingStore(secureMemory());
    const cart = createCartStore({ storage: cartMemory(), keyFor: (id) => `cart.${id}` });
    await cart.setOwner(7);
    cart.add(sofa, 2);
    await place({ '/api/orders': safepayOrder() }, pending);

    // The order exists and is held; the cart is untouched.
    expect(cart.getState().lines).toHaveLength(1);

    const answers = ['pending', 'failed', 'pending', 'paid'];
    let n = 0;
    const fake = fakeApi({ [STATUS]: () => statusReply(answers[n++]) });
    const ask = () => pollPaymentStatus({ check: () => checkPayment(fake.api, 41, '03001234567'), sleep: async () => {}, delays: [0] });

    // Browser closed, still pending after the bounded checks (two checks here: pending, failed...).
    const first = await ask();
    expect(first).toMatchObject({ outcome: 'final', check: { status: 'failed' } });
    expect(cart.getState().lines).toHaveLength(1);
    expect(await pending.load(7)).not.toBeNull();

    // Pending again, then paid, confirmed by the backend: now the cart and the reminder go.
    const second = await ask();
    expect(second).toMatchObject({ outcome: 'final', check: { status: 'paid', total: 410 } });
    if (second.outcome === 'final' && second.check.status === 'paid') {
      cart.clearFor(7);
      await pending.clear(7);
    }
    await cart.flush();
    expect(cart.getState().lines).toEqual([]);
    expect(await pending.load(7)).toBeNull();
  });

  it('a payment still pending after every bounded check keeps the cart and the reminder', async () => {
    const pending = createPendingStore(secureMemory());
    const cart = createCartStore({ storage: cartMemory(), keyFor: (id) => `cart.${id}` });
    await cart.setOwner(7);
    cart.add(sofa);
    await place({ '/api/orders': safepayOrder() }, pending);
    const fake = fakeApi({ [STATUS]: statusReply('pending') });
    const out = await pollPaymentStatus({ check: () => checkPayment(fake.api, 41, '03001234567'), sleep: async () => {} });
    expect(out.outcome).toBe('timeout');
    expect(cart.getState().lines).toHaveLength(1);
    expect(await pending.load(7)).not.toBeNull();
  });

  it('closed and refund never count as paid', async () => {
    for (const s of ['closed', 'refund']) {
      const fake = fakeApi({ [STATUS]: statusReply(s) });
      const out = await pollPaymentStatus({ check: () => checkPayment(fake.api, 41, '03001234567'), sleep: async () => {} });
      expect(out).toMatchObject({ outcome: 'final', check: { status: s } });
      expect(out.outcome === 'final' && out.check.status === 'paid').toBe(false);
    }
  });

  it('survives an app restart while payment is pending, and confirms later', async () => {
    const pendingStorage = secureMemory();
    const cartStorage = cartMemory();
    // session one: order created, app killed during payment
    const cart1 = createCartStore({ storage: cartStorage, keyFor: (id) => `cart.${id}` });
    await cart1.setOwner(7);
    cart1.add(sofa, 2);
    await cart1.flush();
    await place({ '/api/orders': safepayOrder() }, createPendingStore(pendingStorage));

    // session two: everything is new objects over the same device storage
    const pending2 = createPendingStore(pendingStorage);
    const cart2 = createCartStore({ storage: cartStorage, keyFor: (id) => `cart.${id}` });
    await cart2.setOwner(7);
    const restored = await pending2.load(7);
    expect(restored).toEqual({ orderId: 41, phone: '03001234567', total: 410, createdAt: 1 });
    expect(cart2.getState().lines).toHaveLength(1); // the cart is still there too

    const fake = fakeApi({ [STATUS]: statusReply('paid') });
    const out = await pollPaymentStatus({ check: () => checkPayment(fake.api, restored!.orderId, restored!.phone), sleep: async () => {} });
    expect(out).toMatchObject({ outcome: 'final', check: { status: 'paid' } });
    expect(fake.calls[0].path).toBe(STATUS);
    expect(fake.calls[0].body).toEqual({ phone: '03001234567' });
  });

  it('another customer on the same phone never sees or pays this customer\'s order', async () => {
    const pendingStorage = secureMemory();
    await place({ '/api/orders': safepayOrder() }, createPendingStore(pendingStorage));
    const store = createPendingStore(pendingStorage);
    expect(await store.load(8)).toBeNull();
    expect(await store.load(7)).not.toBeNull();
  });
});

describe('COD is unchanged', () => {
  it('still places a COD order with the COD payload and clears the cart on success only', async () => {
    const cart = createCartStore({ storage: cartMemory(), keyFor: (id) => `cart.${id}` });
    await cart.setOwner(7);
    cart.add(sofa, 2);
    const fake = fakeApi({ '/api/orders': orderReply() });
    const r = await submitCodOrder({ api: fake.api, values: goodValues, lines, quote: goodQuote, otp: initialOtp, ownerId: 7, onPlaced: (_o, id) => cart.clearFor(id) });
    expect(r.kind).toBe('placed');
    expect(fake.orderCalls()[0].body).toMatchObject({ payment_method: 'cod' });
    expect(cart.getState().lines).toEqual([]);

    cart.add(sofa);
    const bad = fakeApi({ '/api/orders': apiError(0, 'slow', 'timeout') });
    await submitCodOrder({ api: bad.api, values: goodValues, lines, quote: goodQuote, otp: initialOtp, ownerId: 7, onPlaced: (_o, id) => cart.clearFor(id) });
    expect(cart.getState().lines).toHaveLength(1);
  });
  it('a COD order never touches the Safepay endpoints or the waiting-payment storage', async () => {
    const fake = fakeApi({ '/api/orders': orderReply() });
    await submitCodOrder({ api: fake.api, values: goodValues, lines, quote: goodQuote, otp: initialOtp, ownerId: 7, onPlaced: () => {} });
    expect(fake.calls.every((c) => !c.path.includes('/payment/safepay'))).toBe(true);
  });
});
