import { describe as suite, expect, it } from 'vitest';

import type { Offer, Product } from '../types';
import {
  describe as describeProduct, discountedProducts, firstName, formatPrice, humanize, imageUrl, latestProducts, modelCredit,
  normalizeQuery, parseOffer, parseOffers, parseProduct, parseProducts, priceView, queryKey, specRows, stockState,
} from '../view';

const raw = {
  id: 7, name: 'Oslo Sofa', category: 'Living Room', subcategory: 'sofas', price: 45000, tags: ['sofas', 'sofa', '3d'],
  image_url: './assets/thumbnails/sofas/oslo.png', model_url: './assets/models/oslo.glb', width_cm: 200, depth_cm: 90.4, height_cm: 85,
  dims_source: 'estimated', color: 'Grey', color_hex: '#888888', material: 'Fabric', style: 'Modern', source: 'ABO', license: 'CC-BY', stock: 12,
};
const product = (extra: Partial<Product> = {}): Product => ({ ...(parseProduct(raw) as Product), ...extra });
const offer = (extra: Partial<Offer> = {}): Offer => ({ product_id: 7, sale_price: 36000, original_price: 45000, saved: 9000, label: '20% OFF', in_stock: true, ends_at: null, ...extra });

const WEB = 'http://192.168.1.20:5500';
const API = 'http://192.168.1.20:8000';

suite('parseProduct', () => {
  it('reads a backend product', () => {
    const p = parseProduct(raw)!;
    expect(p).toMatchObject({ id: 7, name: 'Oslo Sofa', price: 45000, stock: 12, material: 'Fabric', width_cm: 200 });
  });
  it('keeps missing optional fields empty instead of inventing them', () => {
    const p = parseProduct({ id: 1, name: 'Plain', price: 10 })!;
    expect(p).toMatchObject({ category: '', model_url: null, width_cm: null, material: null, style: null, color: null, stock: 0, tags: [] });
  });
  it.each([null, 'x', [], {}, { id: 'a', name: 'n', price: 1 }, { id: 0, name: 'n', price: 1 }, { id: 1, name: '', price: 1 }, { id: 1, name: 'n', price: -1 }, { id: 1, name: 'n' }])('rejects %j', (bad) => {
    expect(parseProduct(bad)).toBeNull();
  });
  it('drops unreadable list items and rejects a non-list', () => {
    expect(parseProducts([raw, { nope: true }, raw])).toHaveLength(2);
    expect(parseProducts({ detail: 'x' })).toBeNull();
    expect(parseProducts([])).toEqual([]);
  });
});

suite('offers', () => {
  it('reads an active discount', () => {
    expect(parseOffer({ product_id: 7, sale_price: 36000, original_price: 45000, saved: 9000, label: '20% OFF', in_stock: true, ends_at: null })).toMatchObject({ product_id: 7, label: '20% OFF' });
  });
  it('ignores one that does not lower the price', () => {
    expect(parseOffer({ product_id: 7, sale_price: 45000, original_price: 45000 })).toBeNull();
    expect(parseOffer({ product_id: 7, sale_price: 0, original_price: 45000 })).toBeNull();
    expect(parseOffers('nope')).toBeNull();
  });
});

suite('formatPrice', () => {
  it.each([[0, 'Rs. 0'], [999, 'Rs. 999'], [12500, 'Rs. 12,500'], [1234567, 'Rs. 1,234,567'], [12500.5, 'Rs. 12,500.50'], [99.999, 'Rs. 100']])('%s -> %s', (n, out) => {
    expect(formatPrice(n)).toBe(out);
  });
});

suite('stockState', () => {
  it('matches the website', () => {
    expect(stockState(0)).toMatchObject({ kind: 'out', label: 'Out of stock', inStock: false });
    expect(stockState(-3).kind).toBe('out');
    expect(stockState(1)).toMatchObject({ kind: 'low', label: 'Only 1 left in stock', inStock: true });
    expect(stockState(5).kind).toBe('low');
    expect(stockState(6)).toMatchObject({ kind: 'in', label: 'In stock' });
    expect(stockState(undefined)).toMatchObject({ kind: 'unknown', inStock: false });
    expect(stockState('12').kind).toBe('unknown');
  });
});

suite('priceView', () => {
  it('shows the plain price without a discount', () => {
    expect(priceView(product())).toEqual({ current: 'Rs. 45,000', original: null, badge: null, saving: null });
  });
  it('shows the sale price, the original and the discount', () => {
    expect(priceView(product(), offer())).toEqual({ current: 'Rs. 36,000', original: 'Rs. 45,000', badge: '20% OFF', saving: 'Save Rs. 9,000' });
  });
  it('works out a badge when the label is empty, and ignores a discount that does not lower the price', () => {
    expect(priceView(product(), offer({ label: '' })).badge).toBe('20% OFF');
    expect(priceView(product(), offer({ sale_price: 45000 })).original).toBeNull();
  });
});

suite('imageUrl', () => {
  it('joins a website path to the website address', () => {
    expect(imageUrl('./assets/thumbnails/sofas/oslo.png', WEB, API)).toBe(`${WEB}/assets/thumbnails/sofas/oslo.png`);
    expect(imageUrl('assets/x.png', `${WEB}/`, API)).toBe(`${WEB}/assets/x.png`);
  });
  it('leaves other absolute addresses alone', () => {
    expect(imageUrl('https://cdn.example.com/a.jpg', WEB, API)).toBe('https://cdn.example.com/a.jpg');
  });
  it('moves an admin upload stored with the PC\'s own address onto the backend address', () => {
    expect(imageUrl('http://127.0.0.1:8000/product-images/abc.jpg', WEB, API)).toBe(`${API}/product-images/abc.jpg`);
    expect(imageUrl('http://localhost:8000/product-images/abc.jpg', WEB, `${API}/`)).toBe(`${API}/product-images/abc.jpg`);
  });
  it('escapes spaces and reports no image as null', () => {
    expect(imageUrl('./assets/a b.png', WEB, API)).toBe(`${WEB}/assets/a%20b.png`);
    expect(imageUrl('', WEB, API)).toBeNull();
    expect(imageUrl('   ', WEB, API)).toBeNull();
  });
});

suite('text from recorded fields', () => {
  it('humanizes furniture types', () => expect(humanize('coffee_tables')).toBe('Coffee tables'));
  it('describes only what is recorded', () => {
    expect(describeProduct(product())).toBe('A modern sofa in fabric for the living room. It measures 200 × 90 × 85 cm (W × D × H).');
    const bare = parseProduct({ id: 2, name: 'Bare', price: 5, category: 'Bedroom' })!;
    expect(describeProduct(bare)).toBe('A piece for the bedroom.');
  });
  it('lists specifications without gaps or guesses', () => {
    const rows = specRows(product());
    expect(rows.map((r) => r.label)).toEqual(['Room', 'Type', 'Style', 'Material', 'Colour', 'Size (W × D × H)', 'Size source', 'Availability']);
    expect(rows.find((r) => r.label === 'Size (W × D × H)')!.value).toBe('200 × 90 × 85 cm');
    const bare = specRows(parseProduct({ id: 2, name: 'Bare', price: 5 })!);
    expect(bare).toEqual([{ label: 'Availability', value: 'Out of stock' }]);
  });
  it('credits the 3D model only when recorded', () => {
    expect(modelCredit(product())).toBe('3D model: ABO (CC-BY)');
    expect(modelCredit(product({ source: null }))).toBeNull();
  });
  it('takes the first name', () => {
    expect(firstName('  Ayesha  Khan')).toBe('Ayesha');
    expect(firstName(null)).toBe('');
  });
});

suite('search and filter keys', () => {
  it('normalizes the search text the way the backend reads it', () => {
    expect(normalizeQuery('  Wooden   BED ')).toBe('wooden bed');
    expect(normalizeQuery('a')).toBe('');
    expect(normalizeQuery('   ')).toBe('');
    expect(normalizeQuery(null)).toBe('');
    expect(normalizeQuery('x'.repeat(200))).toHaveLength(80);
  });
  it('gives the same key for the same request', () => {
    expect(queryKey({ category: 'Bedroom', q: ' Bed ' })).toBe(queryKey({ category: 'Bedroom', q: 'bed' }));
    expect(queryKey({})).toBe(queryKey({ category: null, q: 'a' }));
    expect(queryKey({ category: 'Bedroom' })).not.toBe(queryKey({ category: 'Kitchen' }));
  });
});

suite('home rows', () => {
  const items = [product({ id: 1 }), product({ id: 2, stock: 0 }), product({ id: 3 }), product({ id: 4 })];
  it('picks the newest products in stock', () => {
    expect(latestProducts(items, 2).map((p) => p.id)).toEqual([4, 3]);
  });
  it('picks discounted products, biggest saving first, in stock only', () => {
    const offers = new Map([[1, offer({ product_id: 1, saved: 100 })], [2, offer({ product_id: 2, saved: 999 })], [3, offer({ product_id: 3, saved: 500 })]]);
    expect(discountedProducts(items, offers, 5).map((p) => p.id)).toEqual([3, 1]);
  });
});
