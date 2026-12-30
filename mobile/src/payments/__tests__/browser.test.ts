import { describe, expect, it } from 'vitest';

import { cameBackToApp, openCheckout } from '../browser';

describe('hosted browser', () => {
  it('opens exactly the address it is given and reports what the browser said', async () => {
    const seen: string[] = [];
    const r = await openCheckout(async (u) => { seen.push(u); return { type: 'opened' }; }, 'https://sandbox.api.getsafepay.com/checkout?x=1');
    expect(seen).toEqual(['https://sandbox.api.getsafepay.com/checkout?x=1']);
    expect(r).toEqual({ opened: true, type: 'opened' });
  });
  it.each(['cancel', 'dismiss', 'locked', 'opened'])('a %s result is not a payment result, only "the browser was used"', async (type) => {
    expect(await openCheckout(async () => ({ type }), 'https://getsafepay.com/x')).toEqual({ opened: true, type });
  });
  it('a browser that cannot open is reported, not treated as paid or failed', async () => {
    expect(await openCheckout(async () => { throw new Error('no browser'); }, 'https://getsafepay.com/x')).toEqual({ opened: false });
  });
  it('knows when the customer is back in the app', () => {
    expect(cameBackToApp('background', 'active')).toBe(true);
    expect(cameBackToApp('inactive', 'active')).toBe(true);
    expect(cameBackToApp('active', 'active')).toBe(false);
    expect(cameBackToApp('active', 'background')).toBe(false);
  });
});
