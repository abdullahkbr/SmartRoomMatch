import { describe, expect, it } from 'vitest';

import { apiError, fakeApi } from '../../checkout/__tests__/helpers';
import { BAD_URL_MESSAGE, checkPayment, describeStatus, openPaymentSession, parseCheck, startPayment, validateCheckoutUrl } from '../safepay';

const URL_OK = 'https://sandbox.api.getsafepay.com/checkout?beacon=track_abc&env=sandbox';
const start = (extra: Record<string, unknown> = {}) => ({ order_id: 41, checkout_url: URL_OK, payment_status: 'awaiting', total_amount: 410, ...extra });
const status = (s: string, extra: Record<string, unknown> = {}) => ({ order_id: 41, payment_status: 'awaiting', total_amount: 410, status: s, order_status: 'pending', ...extra });
const START = '/api/payment/safepay/41/start';
const STATUS = '/api/payment/safepay/41/status';

describe('checkout URL validation', () => {
  it.each([URL_OK, 'https://www.getsafepay.com/checkout', 'https://getsafepay.com/x', 'https://SANDBOX.api.getsafepay.com:443/checkout'])('accepts %s', (u) => {
    expect(validateCheckoutUrl(u)).toBe(u);
  });
  it.each([
    [null], [undefined], [''], ['  '], ['http://sandbox.api.getsafepay.com/checkout'], ['javascript:alert(1)'], ['intent://x#Intent;end'], ['roomfit://pay'],
    ['https://evilgetsafepay.com/checkout'], ['https://getsafepay.com.evil.com/checkout'], ['https://evil.com/?u=getsafepay.com'],
    ['https://user:pw@sandbox.api.getsafepay.com/checkout'], ['https://getsafepay.com@evil.com/checkout'], ['https://sandbox.api.getsafepay.com/check out'], ['/checkout'],
  ])('refuses %s', (u) => {
    expect(validateCheckoutUrl(u as string | null)).toBeNull();
  });
});

describe('starting a payment', () => {
  it('posts the phone in the body, to the order\'s own start route, without the session token', async () => {
    const { api, calls } = fakeApi({ [START]: start() });
    expect(await startPayment(api, 41, '03001234567')).toEqual({ orderId: 41, checkoutUrl: URL_OK, paymentStatus: 'awaiting', total: 410 });
    expect(calls).toHaveLength(1);
    expect(calls[0]).toMatchObject({ method: 'post', path: START, body: { phone: '03001234567' }, options: { auth: false } });
    expect(calls[0].path).not.toContain('0300');
  });
  it.each([null, 'x', {}, start({ order_id: 99 }), start({ total_amount: 'x' }), start({ payment_status: 5 })])('rejects an unreadable or mismatched reply %j', async (bad) => {
    await expect(startPayment(fakeApi({ [START]: bad }).api, 41, '03001234567')).rejects.toMatchObject({ code: 'invalid_response' });
  });
});

describe('opening a payment session', () => {
  it('is ready with the exact URL the backend returned', async () => {
    expect(await openPaymentSession(fakeApi({ [START]: start() }).api, 41, '03001234567')).toEqual({ kind: 'ready', url: URL_OK, total: 410 });
  });
  it('refuses a missing, empty or unsafe checkout URL, and never echoes it', async () => {
    for (const checkout_url of [null, '', 'http://evil.example/pay', 'https://evil.example/pay', undefined]) {
      const r = await openPaymentSession(fakeApi({ [START]: start({ checkout_url }) }).api, 41, '03001234567');
      expect(r).toEqual({ kind: 'refused', message: BAD_URL_MESSAGE, retryable: true });
    }
  });
  it('reports an already paid order (still to be confirmed by the status check)', async () => {
    expect(await openPaymentSession(fakeApi({ [START]: start({ payment_status: 'paid', checkout_url: null }) }).api, 41, '03001234567')).toEqual({ kind: 'paid', total: 410 });
  });
  it('passes the backend\'s refusals through, and marks only temporary ones as retryable', async () => {
    const cases: [number, string, boolean][] = [[502, 'Could not reach Safepay. Please try again.', true], [503, 'Safepay is not available right now.', true], [409, 'Order #41 was not paid within 30 minutes and has expired.', false], [404, 'No order matches that order number and phone number.', false], [429, 'Too many attempts.', true]];
    for (const [s, message, retryable] of cases) {
      expect(await openPaymentSession(fakeApi({ [START]: apiError(s, message) }).api, 41, '03001234567')).toEqual({ kind: 'refused', message, retryable });
    }
    const offline = await openPaymentSession(fakeApi({ [START]: apiError(0, 'Cannot reach the RoomFit server.', 'network_error') }).api, 41, '03001234567');
    expect(offline).toMatchObject({ kind: 'refused', retryable: true });
  });
});

describe('payment status', () => {
  it('posts the phone in the body and reads each status the backend can give', async () => {
    for (const s of ['paid', 'pending', 'failed', 'closed', 'refund']) {
      const { api, calls } = fakeApi({ [STATUS]: status(s, { payment_status: 'x' }) });
      const check = await checkPayment(api, 41, '03001234567');
      expect(check).toMatchObject({ orderId: 41, status: s, total: 410, orderStatus: 'pending' });
      expect(calls[0]).toMatchObject({ method: 'post', path: STATUS, body: { phone: '03001234567' }, options: { auth: false } });
    }
  });
  it('never treats a status it does not know as success', () => {
    expect(parseCheck(status('success'))?.status).toBe('unknown');
    expect(parseCheck(status('PAID'))?.status).toBe('unknown');
    expect(parseCheck(status(''))?.status).toBe('unknown');
  });
  it.each([null, 'x', {}, status('paid', { order_id: 0 }), status('paid', { total_amount: null })])('rejects an unreadable status %j', async (bad) => {
    await expect(checkPayment(fakeApi({ [STATUS]: bad }).api, 41, '03001234567')).rejects.toMatchObject({ code: 'invalid_response' });
  });
  it('rejects a status for a different order', async () => {
    await expect(checkPayment(fakeApi({ [STATUS]: status('paid', { order_id: 7 }) }).api, 41, '03001234567')).rejects.toMatchObject({ code: 'invalid_response' });
  });
});

describe('what each status tells the customer', () => {
  it('paid is the only success', () => {
    expect(describeStatus('paid')).toMatchObject({ tone: 'success', canPay: false });
    for (const s of ['pending', 'failed', 'closed', 'refund', 'unknown'] as const) expect(describeStatus(s).tone).not.toBe('success');
  });
  it('pending: keep the order, allow checking again and opening Safepay again, no new order', () => {
    expect(describeStatus('pending')).toMatchObject({ canCheck: true, canPay: true, dismissible: false });
    expect(describeStatus('pending').text).toMatch(/do not pay again/i);
  });
  it('failed: the backend holds the order, so retrying the payment is offered', () => {
    expect(describeStatus('failed')).toMatchObject({ tone: 'bad', canPay: true, dismissible: false });
    expect(describeStatus('failed').text).toMatch(/still held/);
  });
  it('closed and refund: no retry, nothing claimed as a purchase, no refund timeline invented', () => {
    for (const s of ['closed', 'refund'] as const) {
      const v = describeStatus(s);
      expect(v).toMatchObject({ tone: 'bad', canPay: false, canCheck: false, dismissible: true });
      expect(v.text).not.toMatch(/\b(days?|hours?|weeks?)\b/i);
    }
    expect(describeStatus('refund').text).toMatch(/will not be delivered/);
    expect(describeStatus('refund').text).toMatch(/contact us/);
  });
  it('unknown: ask again, never pay again', () => {
    expect(describeStatus('unknown')).toMatchObject({ canCheck: true, canPay: false });
  });
});
