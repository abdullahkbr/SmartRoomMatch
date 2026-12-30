import { describe, expect, it } from 'vitest';

import { fetchQuote, parseQuote, quoteCovers } from '../quote';
import { apiError, fakeApi, goodQuote, lines } from './helpers';

const serverQuote = {
  lines: [{ product_id: 1, quantity: 2, original_price: 100, price: 80, label: '20% OFF' }, { product_id: 2, quantity: 1, original_price: 250, price: 250, label: null }],
  subtotal: 450, discount: 40, total: 410, complete: true,
};

describe('server price quote', () => {
  it('asks the server to price the cart, without the session token', async () => {
    const { api, calls } = fakeApi({ '/api/discounts/quote': serverQuote });
    const quote = await fetchQuote(api, lines);
    expect(calls).toHaveLength(1);
    expect(calls[0]).toMatchObject({ method: 'post', path: '/api/discounts/quote', body: { items: [{ product_id: 1, quantity: 2 }, { product_id: 2, quantity: 1 }] }, options: { auth: false } });
    expect(quote).toEqual(goodQuote);
  });
  it('uses the server\'s figures as they come', () => {
    expect(parseQuote(serverQuote)).toMatchObject({ subtotal: 450, discount: 40, total: 410 });
  });
  it.each([null, 'x', [], {}, { ...serverQuote, total: 'a' }, { ...serverQuote, complete: undefined }, { ...serverQuote, lines: [{ product_id: 1 }] }, { ...serverQuote, total: -1 }])('rejects an unreadable quote %j', (bad) => {
    expect(parseQuote(bad)).toBeNull();
  });
  it('turns an unreadable reply into an error, and passes network errors through', async () => {
    await expect(fetchQuote(fakeApi({ '/api/discounts/quote': { nope: 1 } }).api, lines)).rejects.toMatchObject({ code: 'invalid_response' });
    await expect(fetchQuote(fakeApi({ '/api/discounts/quote': apiError(0, 'Cannot reach', 'network_error') }).api, lines)).rejects.toMatchObject({ code: 'network_error' });
  });
  it('covers the cart only when complete and exactly the same lines and quantities', () => {
    expect(quoteCovers(goodQuote, lines)).toBe(true);
    expect(quoteCovers({ ...goodQuote, complete: false }, lines)).toBe(false);
    expect(quoteCovers(goodQuote, [{ productId: 1, quantity: 3 }, { productId: 2, quantity: 1 }])).toBe(false);
    expect(quoteCovers(goodQuote, [...lines, { productId: 9, quantity: 1 }])).toBe(false);
    expect(quoteCovers({ ...goodQuote, lines: goodQuote.lines.slice(0, 1) }, lines)).toBe(false);
    expect(quoteCovers(goodQuote, [])).toBe(false);
  });
});
