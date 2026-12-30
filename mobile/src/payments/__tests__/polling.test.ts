import { describe, expect, it } from 'vitest';

import { apiError } from '../../checkout/__tests__/helpers';
import { POLL_DELAYS_MS, pollPaymentStatus } from '../polling';
import type { PaymentCheck, PaymentStatus } from '../safepay';

const check = (status: PaymentStatus): PaymentCheck => ({ orderId: 41, status, paymentStatus: '', orderStatus: 'pending', total: 410 });

function run(answers: (PaymentCheck | Error)[], extra: { isCancelled?: () => boolean; delays?: readonly number[] } = {}) {
  let calls = 0;
  const slept: number[] = [];
  const promise = pollPaymentStatus({
    check: async () => {
      const a = answers[Math.min(calls, answers.length - 1)];
      calls++;
      if (a instanceof Error) throw a;
      return a;
    },
    sleep: async (ms) => void slept.push(ms),
    ...extra,
  });
  return { promise, calls: () => calls, slept };
}

describe('bounded status polling', () => {
  it('stops at once on a final answer', async () => {
    for (const s of ['paid', 'failed', 'closed', 'refund'] as const) {
      const r = run([check(s)]);
      expect(await r.promise).toEqual({ outcome: 'final', check: check(s) });
      expect(r.calls()).toBe(1);
      expect(r.slept).toEqual([]);
    }
  });
  it('keeps checking while pending, and stops when it turns paid', async () => {
    const r = run([check('pending'), check('pending'), check('paid')]);
    expect(await r.promise).toMatchObject({ outcome: 'final', check: { status: 'paid' } });
    expect(r.calls()).toBe(3);
    expect(r.slept).toEqual(POLL_DELAYS_MS.slice(0, 2));
  });
  it('gives up after a fixed number of checks and says it timed out', async () => {
    const r = run([check('pending')]);
    const out = await r.promise;
    expect(out).toMatchObject({ outcome: 'timeout', last: { status: 'pending' } });
    expect(r.calls()).toBe(POLL_DELAYS_MS.length + 1);
    expect(r.slept).toEqual([...POLL_DELAYS_MS]);
  });
  it('the whole wait is bounded to about a minute', () => {
    const total = POLL_DELAYS_MS.reduce((a, b) => a + b, 0);
    expect(total).toBeLessThanOrEqual(70_000);
    expect(Math.min(...POLL_DELAYS_MS)).toBeGreaterThanOrEqual(2000);
  });
  it('an unknown status is not success: it keeps waiting, then times out', async () => {
    const r = run([check('unknown')]);
    expect(await r.promise).toMatchObject({ outcome: 'timeout' });
    expect(r.calls()).toBe(POLL_DELAYS_MS.length + 1);
  });
  it('rides out a dropped connection or a server hiccup', async () => {
    const r = run([apiError(0, 'offline', 'network_error'), apiError(502, 'bad gateway'), check('paid')]);
    expect(await r.promise).toMatchObject({ outcome: 'final', check: { status: 'paid' } });
  });
  it('reports an error when every check failed', async () => {
    const r = run([apiError(0, 'offline', 'network_error')]);
    expect(await r.promise).toMatchObject({ outcome: 'error' });
    expect(r.calls()).toBe(POLL_DELAYS_MS.length + 1);
  });
  it('stops immediately on an answer that waiting will not change (unknown order, rate limit)', async () => {
    for (const s of [404, 429, 400]) {
      const r = run([apiError(s, 'no')]);
      expect(await r.promise).toMatchObject({ outcome: 'error' });
      expect(r.calls()).toBe(1);
    }
  });
  it('after pending answers, then errors, it reports the timeout with the last known status', async () => {
    const r = run([check('pending'), apiError(0, 'offline', 'network_error')]);
    expect(await r.promise).toMatchObject({ outcome: 'timeout', last: { status: 'pending' } });
  });
  it('stops when the screen is gone', async () => {
    const r = run([check('pending')], { isCancelled: () => true });
    expect(await r.promise).toEqual({ outcome: 'cancelled' });
    expect(r.calls()).toBe(0);
  });
  it('a cancelled screen never acts on a late answer', async () => {
    let gone = false;
    const out = await pollPaymentStatus({ check: async () => { gone = true; return check('paid'); }, sleep: async () => {}, isCancelled: () => gone });
    expect(out).toEqual({ outcome: 'cancelled' });
  });
});
