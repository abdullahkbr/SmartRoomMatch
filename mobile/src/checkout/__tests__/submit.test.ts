import { describe, expect, it, vi } from 'vitest';

import { createSubmitGuard, submitCodOrder, type SubmitInput } from '../submit';
import { initialOtp } from '../verification';
import { apiError, fakeApi, goodQuote, goodValues, lines, orderReply } from './helpers';

const base = (answers: Record<string, unknown>, extra: Partial<SubmitInput> = {}) => {
  const fake = fakeApi(answers);
  const onPlaced = vi.fn();
  const input: SubmitInput = { api: fake.api, values: goodValues, lines, quote: goodQuote, otp: initialOtp, ownerId: 7, onPlaced, ...extra };
  return { ...fake, onPlaced, input };
};

describe('cart clearing', () => {
  it('clears the ordering customer\'s cart once, and only after the server confirmed', async () => {
    const t = base({ '/api/orders': orderReply() });
    const r = await submitCodOrder(t.input);
    expect(r.kind).toBe('placed');
    expect(t.onPlaced).toHaveBeenCalledTimes(1);
    expect(t.onPlaced.mock.calls[0][1]).toBe(7);
    expect(t.onPlaced.mock.calls[0][0]).toMatchObject({ id: 41 });
  });
  it.each([
    ['a stock conflict', apiError(409, 'Only 1 left')],
    ['a price conflict', apiError(409, 'Prices have changed since you opened your cart.')],
    ['validation errors', apiError(422, 'bad', 'validation_error', { fields: { customer_email: 'bad' } })],
    ['a verification refusal', apiError(403, 'verify')],
    ['a timeout', apiError(0, 'slow', 'timeout')],
    ['a dropped connection', apiError(0, 'offline', 'network_error')],
    ['a server error', apiError(500, 'oops')],
    ['an unreadable success reply', { weird: true }],
  ])('keeps the cart after %s', async (_name, answer) => {
    const t = base({ '/api/orders': answer });
    const r = await submitCodOrder(t.input);
    expect(r.kind).not.toBe('placed');
    expect(t.onPlaced).not.toHaveBeenCalled();
  });
  it('a failure while tidying up does not turn a placed order into an error', async () => {
    const t = base({ '/api/orders': orderReply() }, { onPlaced: () => { throw new Error('storage'); } });
    expect((await submitCodOrder(t.input)).kind).toBe('placed');
  });
});

describe('what is blocked before anything is sent', () => {
  it('invalid details', async () => {
    const t = base({}, { values: { ...goodValues, phone: '1' } });
    expect((await submitCodOrder(t.input)).kind).toBe('blocked');
    expect(t.calls).toHaveLength(0);
  });
  it('no quote, an incomplete quote, or a quote for a different cart', async () => {
    for (const quote of [null, { ...goodQuote, complete: false }, { ...goodQuote, lines: goodQuote.lines.slice(0, 1) }]) {
      const t = base({}, { quote });
      expect(await submitCodOrder(t.input)).toMatchObject({ kind: 'blocked', message: expect.stringContaining('price') });
      expect(t.calls).toHaveLength(0);
    }
  });
  it('an empty cart', async () => {
    const t = base({}, { lines: [] });
    expect((await submitCodOrder(t.input)).kind).toBe('blocked');
    expect(t.calls).toHaveLength(0);
  });
});

describe('optional phone verification', () => {
  it('is not asked for, and no token is sent, when the server does not require it', async () => {
    const t = base({ '/api/orders': orderReply() });
    await submitCodOrder(t.input);
    expect(t.orderCalls()[0].body).not.toHaveProperty('verification_token');
  });
  it('blocks the order until the phone is verified, when the server requires it', async () => {
    const t = base({}, { otp: { required: true, available: true, token: '', verifiedPhone: '' } });
    expect(await submitCodOrder(t.input)).toMatchObject({ kind: 'blocked', message: expect.stringContaining('verify') });
    expect(t.calls).toHaveLength(0);
  });
  it('sends the token when it was earned for this phone', async () => {
    const t = base({ '/api/orders': orderReply({ phone_verified: true }) }, { otp: { required: true, available: true, token: 'tok_9', verifiedPhone: '03001234567' } });
    expect((await submitCodOrder(t.input)).kind).toBe('placed');
    expect(t.orderCalls()[0].body).toMatchObject({ verification_token: 'tok_9' });
  });
  it('a token earned for another number does not count (the number was changed afterwards)', async () => {
    const t = base({}, { otp: { required: true, available: true, token: 'tok_9', verifiedPhone: '03009999999' } });
    expect((await submitCodOrder(t.input)).kind).toBe('blocked');
    expect(t.calls).toHaveLength(0);
  });
  it('a token that is not required is still sent if one was earned for this phone', async () => {
    const t = base({ '/api/orders': orderReply() }, { otp: { required: false, available: true, token: 'tok_9', verifiedPhone: '03001234567' } });
    await submitCodOrder(t.input);
    expect(t.orderCalls()[0].body).toMatchObject({ verification_token: 'tok_9' });
  });
});

describe('duplicate submission', () => {
  it('ignores a second press while the first is running, so one request is sent', async () => {
    let release!: () => void;
    const slow = new Promise<void>((r) => (release = r));
    const fake = fakeApi({});
    const api = { ...fake.api, post: async (path: string, body?: unknown, options?: Record<string, unknown>) => { fake.calls.push({ method: 'post', path, body, options }); await slow; return orderReply(); } } as typeof fake.api;
    const onPlaced = vi.fn();
    const guard = createSubmitGuard();
    const press = () => guard.run(() => submitCodOrder({ api, values: goodValues, lines, quote: goodQuote, otp: initialOtp, ownerId: 7, onPlaced }));

    const first = press();
    expect(guard.busy).toBe(true);
    const second = await press();
    const third = await press();
    expect(second).toEqual({ ran: false });
    expect(third).toEqual({ ran: false });
    release();
    const done = await first;
    expect(done.ran && done.value.kind).toBe('placed');
    expect(fake.calls.filter((c) => c.path === '/api/orders')).toHaveLength(1);
    expect(onPlaced).toHaveBeenCalledTimes(1);
    expect(guard.busy).toBe(false);
  });
  it('allows another attempt after a run ends, even a failed one', async () => {
    const guard = createSubmitGuard();
    await expect(guard.run(async () => { throw new Error('x'); })).rejects.toThrow();
    expect(guard.busy).toBe(false);
    expect(await guard.run(async () => 1)).toEqual({ ran: true, value: 1 });
  });
});
