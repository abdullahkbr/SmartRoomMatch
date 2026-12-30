/**
 * Checking a payment's status a limited number of times. Never runs by itself
 * forever: after the last delay it stops and says so, and the customer can ask
 * again. Pure: waiting is injected, so tests run instantly.
 */
import { isApiError } from '../api/errors';
import type { PaymentCheck } from './safepay';

/** Waits between checks: 11 checks over about a minute, then it stops. */
export const POLL_DELAYS_MS: readonly number[] = [2000, 3000, 4000, 5000, 5000, 8000, 8000, 10000, 10000, 10000];

export type PollOutcome =
  /** The backend gave an answer that will not change by waiting (paid, failed, closed, refund). */
  | { outcome: 'final'; check: PaymentCheck }
  /** Still pending after every check. */
  | { outcome: 'timeout'; last: PaymentCheck | null }
  /** The checks themselves failed. */
  | { outcome: 'error'; error: unknown; last: PaymentCheck | null }
  | { outcome: 'cancelled' };

export interface PollOptions {
  check: () => Promise<PaymentCheck>;
  sleep: (ms: number) => Promise<void>;
  /** True once the screen is gone: stops at the next step. */
  isCancelled?: () => boolean;
  delays?: readonly number[];
}

/** Errors that waiting will not cure (wrong phone / unknown order, rate limit, bad request). */
const stopsPolling = (e: unknown) => isApiError(e) && !e.isConnectionProblem && e.status >= 400 && e.status < 500;

export async function pollPaymentStatus({ check, sleep, isCancelled = () => false, delays = POLL_DELAYS_MS }: PollOptions): Promise<PollOutcome> {
  let last: PaymentCheck | null = null;
  let lastError: unknown = null;
  for (let i = 0; i <= delays.length; i++) {
    if (isCancelled()) return { outcome: 'cancelled' };
    try {
      const result = await check();
      if (isCancelled()) return { outcome: 'cancelled' };
      last = result;
      lastError = null;
      if (result.status !== 'pending' && result.status !== 'unknown') return { outcome: 'final', check: result };
    } catch (e) {
      if (isCancelled()) return { outcome: 'cancelled' };
      if (stopsPolling(e)) return { outcome: 'error', error: e, last };
      lastError = e; // a dropped connection or a server hiccup: try again at the next step
    }
    if (i < delays.length) await sleep(delays[i]);
  }
  return lastError !== null && last === null ? { outcome: 'error', error: lastError, last } : { outcome: 'timeout', last };
}
