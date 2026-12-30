import { describe, expect, it } from 'vitest';

import { apiError, fakeApi } from '../../checkout/__tests__/helpers';
import { availableMethods, fetchPaymentInfo, resolveMethod } from '../methods';

describe('payment method availability', () => {
  it('offers Safepay only when the backend says it is enabled', async () => {
    const on = await fetchPaymentInfo(fakeApi({ '/api/orders/payment-info': { nayapay: null, safepay: true } }).api);
    const off = await fetchPaymentInfo(fakeApi({ '/api/orders/payment-info': { nayapay: null, safepay: false } }).api);
    expect(availableMethods(on)).toEqual(['cod', 'safepay']);
    expect(availableMethods(off)).toEqual(['cod']);
  });
  it('offers only COD when the answer cannot be read or the call fails', async () => {
    for (const answer of [apiError(0, 'offline', 'network_error'), 'nope', null, { safepay: 'yes' }]) {
      const info = await fetchPaymentInfo(fakeApi({ '/api/orders/payment-info': answer }).api);
      expect(availableMethods(info)).toEqual(['cod']);
    }
  });
  it('asks without the session token', async () => {
    const { api, calls } = fakeApi({ '/api/orders/payment-info': { safepay: true } });
    await fetchPaymentInfo(api);
    expect(calls[0]).toMatchObject({ method: 'get', options: { auth: false } });
  });
  it('falls back to COD when the chosen method is not on offer', () => {
    expect(resolveMethod('safepay', ['cod'])).toBe('cod');
    expect(resolveMethod('safepay', ['cod', 'safepay'])).toBe('safepay');
    expect(resolveMethod('cod', ['cod', 'safepay'])).toBe('cod');
  });
});
