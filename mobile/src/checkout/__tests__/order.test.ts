import { describe, expect, it } from 'vitest';

import { AMBIGUOUS_MESSAGE, buildOrderPayload, classifyFailure, parseOrder, placeCodOrder } from '../order';
import { apiError, fakeApi, goodQuote, goodValues, lines, orderReply } from './helpers';

describe('COD request payload', () => {
  it('matches the backend order schema, with the server\'s own total as expected_total', () => {
    expect(buildOrderPayload(goodValues, lines, goodQuote)).toEqual({
      customer_name: 'Ayesha Khan',
      customer_email: 'ayesha@example.com',
      customer_phone: '0300 1234567',
      shipping_address: 'House 12, Street 4, Lahore',
      payment_method: 'cod',
      items: [{ product_id: 1, quantity: 2 }, { product_id: 2, quantity: 1 }],
      expected_total: 410,
    });
  });
  it('never sends a coupon code, and adds a verification token only when there is one', () => {
    const plain = buildOrderPayload(goodValues, lines, goodQuote);
    expect(plain).not.toHaveProperty('discount_code');
    expect(plain).not.toHaveProperty('verification_token');
    expect(buildOrderPayload(goodValues, lines, goodQuote, 'tok_123')).toMatchObject({ verification_token: 'tok_123' });
    expect(buildOrderPayload(goodValues, lines, goodQuote, null)).not.toHaveProperty('verification_token');
  });
  it('trims and tidies what was typed', () => {
    const p = buildOrderPayload({ name: '  Ayesha   Khan ', email: ' a@b.co ', phone: ' 03001234567 ', address: '  House 12, Lahore  ' }, lines, goodQuote);
    expect(p).toMatchObject({ customer_name: 'Ayesha Khan', customer_email: 'a@b.co', customer_phone: '03001234567', shipping_address: 'House 12, Lahore' });
  });
});

describe('parseOrder', () => {
  it('reads a placed COD order', () => {
    expect(parseOrder(orderReply())).toMatchObject({ id: 41, total: 410, paymentMethod: 'cod', status: 'pending', emailSent: true });
    expect(parseOrder(orderReply())!.items).toEqual([{ name: 'Sofa', quantity: 2, price: 80 }, { name: 'Bed', quantity: 1, price: 250 }]);
  });
  it.each([null, 'ok', [], {}, orderReply({ id: 0 }), orderReply({ id: '41' }), orderReply({ total_amount: 'x' }), orderReply({ payment_method: 'safepay' }), orderReply({ status: undefined })])('refuses to call %j an order', (bad) => {
    expect(parseOrder(bad)).toBeNull();
  });
});

describe('placing the order', () => {
  const payload = buildOrderPayload(goodValues, lines, goodQuote);

  it('reports success only for a clear order from the server, sent once without the session token', async () => {
    const { api, orderCalls } = fakeApi({ '/api/orders': orderReply() });
    const r = await placeCodOrder(api, payload);
    expect(r).toMatchObject({ kind: 'placed', order: { id: 41, total: 410 } });
    expect(orderCalls()).toHaveLength(1);
    expect(orderCalls()[0].options).toMatchObject({ auth: false });
    expect(orderCalls()[0].body).toEqual(payload);
  });

  it('a success reply that is not a clear order is NOT success', async () => {
    for (const reply of [{}, null, 'OK', orderReply({ id: null })]) {
      const r = await placeCodOrder(fakeApi({ '/api/orders': reply }).api, payload);
      expect(r.kind).toBe('ambiguous');
    }
  });

  it('409 is a conflict; a price change is told apart from a stock change', async () => {
    const price = await placeCodOrder(fakeApi({ '/api/orders': apiError(409, 'Prices have changed since you opened your cart. Please check the new total.') }).api, payload);
    expect(price).toMatchObject({ kind: 'conflict', priceChanged: true });
    const stock = await placeCodOrder(fakeApi({ '/api/orders': apiError(409, 'Only 1 left of “Sofa” — you asked for 2.') }).api, payload);
    expect(stock).toMatchObject({ kind: 'conflict', priceChanged: false, message: expect.stringContaining('Only 1 left') });
    const hidden = await placeCodOrder(fakeApi({ '/api/orders': apiError(409, '“Sofa” is no longer available.') }).api, payload);
    expect(hidden.kind).toBe('conflict');
    const gone = await placeCodOrder(fakeApi({ '/api/orders': apiError(404, 'Product 9 not found.') }).api, payload);
    expect(gone.kind).toBe('conflict');
  });

  it('validation errors map back to form fields', async () => {
    const r = await placeCodOrder(fakeApi({ '/api/orders': apiError(422, 'Customer email: not valid', 'validation_error', { fields: { customer_email: 'not valid', shipping_address: 'Please enter a full delivery address.' } }) }).api, payload);
    expect(r).toEqual({ kind: 'invalid', message: 'Customer email: not valid', fields: { email: 'not valid', address: 'Please enter a full delivery address.' } });
  });

  it('a refused or missing phone verification is its own result', async () => {
    const missing = await placeCodOrder(fakeApi({ '/api/orders': apiError(403, 'Please verify your phone number with the code we text you before placing the order.') }).api, payload);
    expect(missing.kind).toBe('verification');
    const withToken = buildOrderPayload(goodValues, lines, goodQuote, 'tok');
    const bad = await placeCodOrder(fakeApi({ '/api/orders': apiError(400, 'Phone verification is missing, expired or does not match this phone number. Please verify your phone again.') }).api, withToken);
    expect(bad.kind).toBe('verification');
    const plain400 = await placeCodOrder(fakeApi({ '/api/orders': apiError(400, 'Order must contain at least one item.') }).api, payload);
    expect(plain400.kind).toBe('invalid');
  });

  it('other clear refusals are errors with the server\'s words', async () => {
    expect(await placeCodOrder(fakeApi({ '/api/orders': apiError(429, 'Too many requests.') }).api, payload)).toEqual({ kind: 'error', message: 'Too many requests.' });
  });

  it('a timeout, a dropped connection, a 5xx or an unreadable reply are ambiguous, and the POST is never repeated', async () => {
    const cases = [apiError(0, 'slow', 'timeout'), apiError(0, 'offline', 'network_error'), apiError(502, 'Bad gateway'), apiError(500, 'oops'), apiError(200, 'unreadable', 'invalid_response'), apiError(0, 'cancelled', 'aborted'), new Error('boom')];
    for (const err of cases) {
      const { api, orderCalls } = fakeApi({ '/api/orders': err });
      const r = await placeCodOrder(api, payload);
      expect(r).toEqual({ kind: 'ambiguous', message: AMBIGUOUS_MESSAGE });
      expect(orderCalls()).toHaveLength(1);
    }
    expect(AMBIGUOUS_MESSAGE).toMatch(/before ordering again/);
  });

  it('classifyFailure does not call a conflict ambiguous or an ambiguity a conflict', () => {
    expect(classifyFailure(apiError(409, 'x'), false).kind).toBe('conflict');
    expect(classifyFailure(apiError(0, 'x', 'timeout'), false).kind).toBe('ambiguous');
  });
});
