import { describe, expect, it } from 'vitest';

import { addProduct, limitFor, MAX_QTY, parseStoredCart, refreshLines, removeProduct, serializeCart, setQuantity, unitCount, type CartableProduct, type CartLine } from '../logic';

const sofa: CartableProduct = { id: 1, name: 'Sofa', image_url: './a.png', price: 100, stock: 10 };
const bed: CartableProduct = { id: 2, name: 'Bed', image_url: './b.png', price: 250, stock: 3 };

describe('limitFor', () => {
  it.each([[0, 0], [-4, 0], [3, 3], [3.9, 3], [20, 20], [500, 20], [Number.NaN, 0], [undefined, 0], ['7', 0]])('stock %s -> %s', (stock, out) => {
    expect(limitFor(stock)).toBe(out);
  });
});

describe('adding', () => {
  it('adds a new product as one line', () => {
    const r = addProduct([], sofa);
    expect(r.outcome).toBe('added');
    expect(r.lines).toEqual([{ productId: 1, quantity: 1, name: 'Sofa', imagePath: './a.png', price: 100, stock: 10 }]);
  });
  it('increases an existing line instead of adding a duplicate', () => {
    const once = addProduct([], sofa).lines;
    const twice = addProduct(once, sofa);
    expect(twice.lines).toHaveLength(1);
    expect(twice.quantity).toBe(2);
    expect(twice.added).toBe(1);
  });
  it('keeps different products as separate lines', () => {
    expect(addProduct(addProduct([], sofa).lines, bed).lines.map((l) => l.productId)).toEqual([1, 2]);
  });
  it('refuses a product that is out of stock, and one with no stock figure', () => {
    expect(addProduct([], { ...sofa, stock: 0 })).toMatchObject({ outcome: 'out_of_stock', lines: [] });
    expect(addProduct([], { ...sofa, stock: Number.NaN }).outcome).toBe('out_of_stock');
  });
  it('stops at the stock on hand', () => {
    let lines: CartLine[] = [];
    for (let i = 0; i < 3; i++) lines = addProduct(lines, bed).lines;
    const over = addProduct(lines, bed);
    expect(over).toMatchObject({ outcome: 'at_limit', added: 0, quantity: 3, limit: 3, limitReason: 'stock' });
    expect(over.lines[0].quantity).toBe(3);
  });
  it('stops at 20 even with more stock', () => {
    const plenty = { ...sofa, stock: 500 };
    const full = addProduct([], plenty, 25);
    expect(full).toMatchObject({ outcome: 'capped', quantity: MAX_QTY, limitReason: 'max', added: 20 });
    expect(addProduct(full.lines, plenty)).toMatchObject({ outcome: 'at_limit', quantity: 20, limitReason: 'max' });
  });
  it('reports a partly added quantity as capped', () => {
    expect(addProduct([], bed, 5)).toMatchObject({ outcome: 'capped', added: 3, quantity: 3 });
  });
  it('refreshes the saved snapshot of a product it already holds', () => {
    const lines = addProduct([], sofa).lines;
    const again = addProduct(lines, { ...sofa, price: 90, stock: 8 });
    expect(again.lines[0]).toMatchObject({ price: 90, stock: 8, quantity: 2 });
  });
  it('does not change the lines it was given', () => {
    const lines = addProduct([], sofa).lines;
    const copy = JSON.stringify(lines);
    addProduct(lines, sofa);
    expect(JSON.stringify(lines)).toBe(copy);
  });
});

describe('quantity and removal', () => {
  const two = addProduct(addProduct([], sofa, 2).lines, bed).lines;
  it('sets a quantity within 1 and the limit', () => {
    expect(setQuantity(two, 1, 5)[0].quantity).toBe(5);
    expect(setQuantity(two, 1, 0)[0].quantity).toBe(1);
    expect(setQuantity(two, 1, 99)[0].quantity).toBe(10);
    expect(setQuantity(two, 2, 50)[1].quantity).toBe(3);
    expect(setQuantity(two, 1, Number.NaN)[0].quantity).toBe(1);
  });
  it('uses the live stock when it is given', () => {
    const r = setQuantity(two, 1, 9, 4);
    expect(r[0]).toMatchObject({ quantity: 4, stock: 4 });
  });
  it('leaves a product that cannot be bought at its quantity, so it can be removed', () => {
    expect(setQuantity(two, 1, 5, 0)[0].quantity).toBe(2);
  });
  it('removes a product, and an unknown id changes nothing', () => {
    expect(removeProduct(two, 1).map((l) => l.productId)).toEqual([2]);
    expect(removeProduct(two, 99)).toHaveLength(2);
    expect(removeProduct(removeProduct(two, 1), 2)).toEqual([]);
  });
  it('counts units, and an empty cart is 0', () => {
    expect(unitCount(two)).toBe(3);
    expect(unitCount([])).toBe(0);
  });
});

describe('refreshLines', () => {
  const lines = addProduct([], sofa, 8).lines;
  it('lowers a quantity above the stock now on hand and says which', () => {
    const r = refreshLines(lines, new Map([[1, { name: 'Sofa', image_url: './a.png', price: 100, stock: 5 }]]));
    expect(r).toMatchObject({ reduced: [1], changed: true });
    expect(r.lines[0].quantity).toBe(5);
  });
  it('reports no change when nothing differs', () => {
    expect(refreshLines(lines, new Map([[1, { name: 'Sofa', image_url: './a.png', price: 100, stock: 10 }]])).changed).toBe(false);
  });
  it('keeps the quantity of a product now out of stock (it is flagged on screen)', () => {
    const r = refreshLines(lines, new Map([[1, { name: 'Sofa', image_url: './a.png', price: 100, stock: 0 }]]));
    expect(r.lines[0]).toMatchObject({ quantity: 8, stock: 0 });
    expect(r.reduced).toEqual([]);
  });
  it('leaves a line the catalogue did not mention alone', () => {
    expect(refreshLines(lines, new Map()).lines).toEqual(lines);
  });
});

describe('stored data', () => {
  const good = serializeCart(addProduct([], sofa, 3).lines);
  it('round-trips', () => expect(parseStoredCart(JSON.parse(JSON.stringify(good)))).toEqual(good.lines));
  it.each([null, undefined, 'x', 5, [], {}, { version: 2, lines: [] }, { version: 1 }, { version: 1, lines: 'no' }])('treats %j as an empty cart', (bad) => {
    expect(parseStoredCart(bad)).toEqual([]);
  });
  it('drops bad lines and keeps good ones, and de-duplicates', () => {
    const line = good.lines[0];
    const raw = { version: 1, lines: [line, line, null, { ...line, productId: 'x' }, { ...line, productId: 2, quantity: 0 }, { ...line, productId: 3, name: '' }, { ...line, productId: 4, price: -1 }, { ...line, productId: 5, quantity: 999, stock: 'many', imagePath: 7 }] };
    const out = parseStoredCart(raw);
    expect(out.map((l) => l.productId)).toEqual([1, 5]);
    expect(out[1]).toMatchObject({ quantity: MAX_QTY, stock: 0, imagePath: '' });
  });
});
