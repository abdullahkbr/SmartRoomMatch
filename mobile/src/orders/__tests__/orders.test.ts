import { describe, expect, it } from 'vitest';

import { ApiError } from '../../api/errors';
import { createOrderHistory, listKey, MAX_REMEMBERED, parseList, phoneKey, serializeList, type ListStorage } from '../history';
import { classifyLookupError, describePayment, fetchReceipt, formatOrderDate, orderStatusLabel, parseOrderNumber, parseReceipt, parseTracked, trackOrder, validateLookup, type OrdersApi } from '../tracking';

function memory(): ListStorage & { data: Map<string, string>; failWrites: boolean } {
  const data = new Map<string, string>();
  const s = {
    data,
    failWrites: false,
    async read(key: string) {
      return data.get(key) ?? null;
    },
    async write(key: string, value: string) {
      if (s.failWrites) return false;
      data.set(key, value);
      return true;
    },
    async remove(key: string) {
      data.delete(key);
    },
  };
  return s;
}

const phone = '03001234567';

describe('order history', () => {
  it('remembers an order, with its phone in the secure store and the list apart', async () => {
    const lists = memory();
    const phones = memory();
    const history = createOrderHistory(lists, phones, () => 1000);
    expect(await history.remember(7, { orderId: 41, phone, total: 410, paymentMethod: 'cod' })).toBe(true);
    expect(await history.list(7)).toEqual([{ orderId: 41, total: 410, paymentMethod: 'cod', savedAt: 1000 }]);
    expect(await history.phoneFor(7, 41)).toBe(phone);
    expect(phones.data.get(phoneKey(7, 41))).toBe(phone);
    expect(lists.data.get(listKey(7))).not.toContain(phone); // the list never holds a phone
  });
  it('never lists an order twice, and keeps what it already knew', async () => {
    const history = createOrderHistory(memory(), memory(), () => 1000);
    await history.remember(7, { orderId: 41, phone, total: 410, paymentMethod: 'safepay' });
    await history.remember(7, { orderId: 41, phone, total: 410 }); // a later lookup that does not know the method
    const list = await history.list(7);
    expect(list).toHaveLength(1);
    expect(list[0]).toMatchObject({ paymentMethod: 'safepay', savedAt: 1000 });
  });
  it('keeps each customer\'s orders and phones apart', async () => {
    const history = createOrderHistory(memory(), memory());
    await history.remember(7, { orderId: 41, phone, total: 1 });
    expect(await history.list(8)).toEqual([]);
    expect(await history.phoneFor(8, 41)).toBeNull();
    await history.remember(8, { orderId: 41, phone: '03111111111', total: 1 });
    expect(await history.phoneFor(7, 41)).toBe(phone);
    expect(await history.phoneFor(8, 41)).toBe('03111111111');
  });
  it('does not list an order whose phone could not be stored', async () => {
    const phones = memory();
    phones.failWrites = true;
    const history = createOrderHistory(memory(), phones);
    expect(await history.remember(7, { orderId: 41, phone, total: 1 })).toBe(false);
    expect(await history.list(7)).toEqual([]);
  });
  it('refuses a bad order number or phone', async () => {
    const history = createOrderHistory(memory(), memory());
    expect(await history.remember(7, { orderId: 0, phone, total: 1 })).toBe(false);
    expect(await history.remember(7, { orderId: 5, phone: '123', total: 1 })).toBe(false);
    expect(await history.remember(7, { orderId: 5, phone: '0300-1234567', total: 1 })).toBe(false); // digits only
  });
  it('lists newest first and forgets the oldest past the limit, with their phones', async () => {
    const phones = memory();
    let t = 0;
    const history = createOrderHistory(memory(), phones, () => ++t);
    for (let i = 1; i <= MAX_REMEMBERED + 2; i++) await history.remember(7, { orderId: i, phone, total: i });
    const list = await history.list(7);
    expect(list).toHaveLength(MAX_REMEMBERED);
    expect(list[0].orderId).toBe(MAX_REMEMBERED + 2);
    expect(phones.data.has(phoneKey(7, 1))).toBe(false);
    expect(phones.data.has(phoneKey(7, MAX_REMEMBERED + 2))).toBe(true);
  });
  it('forgets one order and its phone', async () => {
    const history = createOrderHistory(memory(), memory());
    await history.remember(7, { orderId: 1, phone, total: 1 });
    await history.remember(7, { orderId: 2, phone, total: 1 });
    await history.forget(7, 1);
    expect((await history.list(7)).map((o) => o.orderId)).toEqual([2]);
    expect(await history.phoneFor(7, 1)).toBeNull();
  });
  it('keeps two quick saves from overwriting each other', async () => {
    const history = createOrderHistory(memory(), memory());
    await Promise.all([1, 2, 3, 4].map((id) => history.remember(7, { orderId: id, phone, total: id })));
    expect((await history.list(7)).map((o) => o.orderId).sort()).toEqual([1, 2, 3, 4]);
  });
  it('treats corrupt, outdated or other-customer data as empty', () => {
    expect(parseList('{bad', 7)).toEqual([]);
    expect(parseList(null, 7)).toEqual([]);
    expect(parseList(JSON.stringify({ version: 2, ownerId: 7, orders: [] }), 7)).toEqual([]);
    expect(parseList(serializeList(8, [{ orderId: 1, total: 1, paymentMethod: 'cod', savedAt: 1 }]), 7)).toEqual([]);
    const mixed = JSON.stringify({ version: 1, ownerId: 7, orders: [{ orderId: 'x' }, { orderId: 2, total: 5 }, { orderId: 2, total: 9 }, null] });
    expect(parseList(mixed, 7)).toEqual([{ orderId: 2, total: 5, paymentMethod: '', savedAt: 0 }]);
  });
  it('survives a restart: a new history over the same storage sees the orders', async () => {
    const lists = memory();
    const phones = memory();
    await createOrderHistory(lists, phones).remember(7, { orderId: 41, phone, total: 410 });
    const after = createOrderHistory(lists, phones);
    expect(await after.list(7)).toHaveLength(1);
    expect(await after.phoneFor(7, 41)).toBe(phone);
  });
});

describe('looking up an order', () => {
  it('reads the order number', () => {
    expect(parseOrderNumber('41')).toBe(41);
    expect(parseOrderNumber(' #41 ')).toBe(41);
    expect(parseOrderNumber('0')).toBeNull();
    expect(parseOrderNumber('4a')).toBeNull();
    expect(parseOrderNumber('')).toBeNull();
    expect(parseOrderNumber('2147483648')).toBeNull();
    expect(parseOrderNumber('2147483647')).toBe(2147483647);
  });
  it('checks both fields before any request', () => {
    expect(validateLookup('41', '0300 1234567')).toEqual({});
    expect(validateLookup('', '0300 1234567').orderNumber).toBeDefined();
    expect(validateLookup('x', '0300 1234567').orderNumber).toBeDefined();
    expect(validateLookup('41', '12').phone).toBeDefined();
  });
});

const trackedRaw = { id: 41, status: 'pending', payment_method: 'safepay', payment_status: 'awaiting', items: [{ name: 'Sofa', price: 100, quantity: 2 }, 'junk'], total_amount: 200, created_at: '2026-12-20T09:30:00' };

function fakeApi(reply: unknown): OrdersApi & { calls: { method: string; path: string; body?: unknown; options?: unknown }[] } {
  const calls: { method: string; path: string; body?: unknown; options?: unknown }[] = [];
  const run = (method: string) => async (path: string, a?: unknown, b?: unknown) => {
    calls.push({ method, path, body: method === 'POST' ? a : undefined, options: method === 'POST' ? b : a });
    if (reply instanceof Error) throw reply;
    return reply as never;
  };
  return { calls, get: run('GET'), post: run('POST') } as unknown as OrdersApi & { calls: { method: string; path: string; body?: unknown; options?: unknown }[] };
}

describe('tracking', () => {
  it('reads what the backend sent', () => {
    expect(parseTracked(trackedRaw)).toMatchObject({ id: 41, status: 'pending', paymentMethod: 'safepay', paymentStatus: 'awaiting', total: 200, items: [{ name: 'Sofa', price: 100, quantity: 2 }] });
    expect(parseTracked({ ...trackedRaw, total_amount: -1 })).toBeNull();
    expect(parseTracked({ ...trackedRaw, payment_status: 3 })).toBeNull();
    expect(parseTracked(null)).toBeNull();
  });
  it('asks with the order number and phone, not tied to the session', async () => {
    const api = fakeApi(trackedRaw);
    const result = await trackOrder(api, 41, phone);
    expect(result.kind).toBe('found');
    expect(api.calls[0]).toMatchObject({ method: 'GET', path: '/api/orders/track', options: { auth: false, query: { order_id: 41, phone } } });
  });
  it('refuses a reply for a different order', async () => {
    expect((await trackOrder(fakeApi({ ...trackedRaw, id: 42 }), 41, phone)).kind).toBe('error');
  });
  it('tells the failures apart', async () => {
    expect(classifyLookupError(new ApiError('request_failed', 'No order matches that order number and phone number.', 404)).kind).toBe('not_found');
    expect(classifyLookupError(new ApiError('request_failed', 'Too many attempts.', 429)).kind).toBe('rate_limited');
    expect(classifyLookupError(new ApiError('request_failed', 'Enter a valid phone number.', 400)).kind).toBe('invalid');
    expect(classifyLookupError(new ApiError('network_error', 'x')).kind).toBe('offline');
    expect(classifyLookupError(new ApiError('invalid_response', 'x')).kind).toBe('error');
    expect(classifyLookupError(new ApiError('request_failed', 'boom', 500)).kind).toBe('error');
    expect((await trackOrder(fakeApi(new ApiError('network_error', 'down')), 41, phone)).kind).toBe('offline');
  });
});

describe('payment wording never claims more than the backend said', () => {
  it('shows Paid only for a paid, still-open order', () => {
    expect(describePayment('safepay', 'paid', 'confirmed')).toEqual({ label: 'Paid', tone: 'good' });
    expect(describePayment('safepay', 'paid', 'cancelled').label).toContain('refund');
    expect(describePayment('safepay', 'paid', 'cancelled').tone).toBe('bad');
    expect(describePayment('safepay', 'refund_required', 'pending').tone).toBe('bad');
  });
  it('treats a Safepay order awaiting payment as not paid', () => {
    const view = describePayment('safepay', 'awaiting', 'pending');
    expect(view.label).toContain('Not paid');
    expect(view.tone).toBe('wait');
    expect(describePayment('safepay', 'rejected', 'pending').label).toContain('Not paid');
    expect(describePayment('safepay', 'awaiting', 'expired').label).toContain('Not paid');
    expect(describePayment('safepay', 'something_new', 'pending').label).toBe('Payment not confirmed.');
  });
  it('says Cash on Delivery is not collected yet', () => {
    expect(describePayment('cod', 'cod', 'pending').label).toContain('not collected');
    expect(describePayment('cod', 'cod', 'cancelled').label).toContain('No payment is due');
  });
  it('words order status and dates', () => {
    expect(orderStatusLabel('shipped')).toBe('Shipped');
    expect(orderStatusLabel('on_hold')).toBe('On hold');
    expect(orderStatusLabel('')).toBe('Unknown');
    expect(formatOrderDate(null)).toBe('');
    expect(formatOrderDate('2026-12-20T09:30:00')).toContain('2026');
    expect(formatOrderDate('not a date')).toBe('not a date');
  });
});

const receiptRaw = {
  receipt_number: 'RF-000041',
  order_id: 41,
  title: 'Order summary',
  order_date: '2026-12-20T09:30:00+00:00',
  order_status_label: 'Order placed',
  items: [{ name: 'Sofa', unit_price: 100, quantity: 2, line_total: 200 }],
  subtotal: 200,
  discount: { code: 'SAVE', amount: 20 },
  adjustments: 0,
  total: 180,
  refund_due: null,
  currency: 'PKR',
  customer: { name: 'Ali', email: 'a@b.com', phone, address: 'Street 1' },
  payment: { method: 'safepay', method_label: 'Safepay', status: 'awaiting', key: 'awaiting', is_paid: false, label: 'Awaiting payment — not paid yet.', notice: 'This is not proof of payment.' },
};

describe('receipts', () => {
  it('reads the receipt and its payment truth', () => {
    const r = parseReceipt(receiptRaw)!;
    expect(r).toMatchObject({ receiptNumber: 'RF-000041', orderId: 41, total: 180, subtotal: 200, discount: { code: 'SAVE', amount: 20 }, refundDue: null });
    expect(r.payment).toMatchObject({ isPaid: false, label: 'Awaiting payment — not paid yet.', notice: 'This is not proof of payment.' });
    expect(r.items).toEqual([{ name: 'Sofa', unitPrice: 100, quantity: 2, lineTotal: 200 }]);
  });
  it('is not a receipt without the backend\'s payment statement', () => {
    expect(parseReceipt({ ...receiptRaw, payment: { method: 'safepay' } })).toBeNull();
    expect(parseReceipt({ ...receiptRaw, payment: undefined })).toBeNull();
    expect(parseReceipt({ ...receiptRaw, total: 'x' })).toBeNull();
  });
  it('asks with the phone in the body, never the address', async () => {
    const api = fakeApi(receiptRaw);
    expect((await fetchReceipt(api, 41, phone)).kind).toBe('found');
    expect(api.calls[0]).toMatchObject({ method: 'POST', path: '/api/orders/41/receipt', body: { phone } });
    expect(api.calls[0].path).not.toContain(phone);
    expect((await fetchReceipt(fakeApi({ ...receiptRaw, order_id: 5 }), 41, phone)).kind).toBe('error');
    expect((await fetchReceipt(fakeApi(new ApiError('request_failed', 'none', 404)), 41, phone)).kind).toBe('not_found');
  });
});
