import { describe, expect, it } from 'vitest';

import type { Offer, Product } from '../../products/types';
import { parseProduct } from '../../products/view';
import { addProduct } from '../logic';
import { cartSubtotal, resolveLines, unitPrice } from '../pricing';

const product = (id: number, price: number, stock: number): Product => parseProduct({ id, name: `P${id}`, price, stock, image_url: `./p${id}.png` }) as Product;
const offer = (id: number, sale: number, original: number): Offer => ({ product_id: id, sale_price: sale, original_price: original, saved: original - sale, label: '20% OFF', in_stock: true, ends_at: null });
const cartOf = (...items: [Product, number][]) => items.reduce((lines, [p, q]) => addProduct(lines, p, q).lines, [] as ReturnType<typeof addProduct>['lines']);

describe('unitPrice', () => {
  it('uses a real discount, ignores one that does not lower the price', () => {
    expect(unitPrice(product(1, 100, 5), offer(1, 80, 100))).toBe(80);
    expect(unitPrice(product(1, 100, 5), offer(1, 100, 100))).toBe(100);
    expect(unitPrice(product(1, 100, 5), null)).toBe(100);
  });
});

describe('resolveLines and subtotal', () => {
  const a = product(1, 100, 10);
  const b = product(2, 250.5, 3);
  const lines = cartOf([a, 2], [b, 3]);

  it('prices each line and the cart from the live catalogue', () => {
    const rows = resolveLines(lines, new Map([[1, a], [2, b]]), new Map());
    expect(rows.map((r) => r.subtotal)).toEqual([200, 751.5]);
    expect(cartSubtotal(rows)).toBe(951.5);
  });
  it('applies an active discount to the unit price and the line', () => {
    const rows = resolveLines(lines, new Map([[1, a], [2, b]]), new Map([[1, offer(1, 80, 100)]]));
    expect(rows[0]).toMatchObject({ unit: 80, subtotal: 160 });
    expect(rows[0].display).toMatchObject({ original: 'Rs. 100', badge: '20% OFF' });
    expect(cartSubtotal(rows)).toBe(911.5);
  });
  it('uses today\'s price, not the saved one', () => {
    const cheaper = { ...a, price: 90 };
    expect(resolveLines(lines, new Map([[1, cheaper], [2, b]]), new Map())[0].unit).toBe(90);
  });
  it('leaves a product that is gone or out of stock out of the subtotal', () => {
    const rows = resolveLines(lines, new Map([[2, { ...b, stock: 0 }]]), new Map());
    expect(rows[0]).toMatchObject({ available: false, problem: 'gone', subtotal: 0, stockLabel: 'No longer available' });
    expect(rows[1]).toMatchObject({ available: false, problem: 'out_of_stock', subtotal: 0 });
    expect(cartSubtotal(rows)).toBe(0);
  });
  it('limits a line by the live stock', () => {
    expect(resolveLines(lines, new Map([[1, { ...a, stock: 4 }], [2, b]]), new Map())[0].limit).toBe(4);
  });
  it('falls back to the saved figures, marked as unconfirmed by product being null, when the catalogue is not loaded', () => {
    const rows = resolveLines(lines, null, new Map());
    expect(rows.every((r) => r.available && r.product === null)).toBe(true);
    expect(cartSubtotal(rows)).toBe(951.5);
  });
  it('an empty cart is 0', () => {
    expect(resolveLines([], new Map(), new Map())).toEqual([]);
    expect(cartSubtotal([])).toBe(0);
  });
  it('does not drift on cents', () => {
    const c = product(3, 0.1, 50);
    expect(cartSubtotal(resolveLines(cartOf([c, 3]), new Map([[3, c]]), new Map()))).toBe(0.3);
  });
});
