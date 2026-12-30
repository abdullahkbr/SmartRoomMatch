import { describe, expect, it } from 'vitest';

import { addProduct } from '../logic';
import { cartMessage } from '../messages';

const p = (stock: number) => ({ id: 1, name: 'Sofa', image_url: '', price: 10, stock });

describe('cartMessage', () => {
  it('confirms an add, and the new total when there is more than one', () => {
    expect(cartMessage(addProduct([], p(5)))).toEqual({ text: 'Added to your cart.', tone: 'info' });
    expect(cartMessage(addProduct(addProduct([], p(5)).lines, p(5))).text).toBe('Added to your cart. You now have 2.');
  });
  it('explains a stock limit and the 20 limit differently', () => {
    const full = addProduct([], p(2), 2).lines;
    expect(cartMessage(addProduct(full, p(2))).text).toBe('Only 2 in stock. You already have 2 in your cart.');
    const twenty = addProduct([], p(99), 20).lines;
    expect(cartMessage(addProduct(twenty, p(99))).text).toBe('You can buy up to 20 of one item. You already have 20 in your cart.');
    expect(cartMessage(addProduct([], p(2), 5)).text).toContain('Only 2 in stock.');
  });
  it('says so when it is out of stock', () => {
    expect(cartMessage(addProduct([], p(0)))).toEqual({ text: 'This product is out of stock.', tone: 'error' });
  });
  it('handles a cart that is not ready', () => {
    expect(cartMessage({ outcome: 'not_ready', added: 0, quantity: 0, limit: 0, limitReason: 'stock', lines: [] }).tone).toBe('error');
  });
});
