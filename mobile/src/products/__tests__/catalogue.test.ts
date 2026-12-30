import { describe, expect, it } from 'vitest';

import { ApiError } from '../../api/errors';
import { createCatalogue, describeLoadError } from '../catalogue';

const sofa = { id: 1, name: 'Sofa', category: 'Living Room', subcategory: 'sofas', price: 100, stock: 3 };
const bed = { id: 2, name: 'Bed', category: 'Bedroom', subcategory: 'beds', price: 200, stock: 0 };

/** A fake API: answers by path and records every call. */
function fakeApi(answers: Record<string, unknown | (() => unknown)>) {
  const calls: { path: string; query?: Record<string, unknown> }[] = [];
  return {
    calls,
    api: {
      async get<T>(path: string, options?: { query?: Record<string, string | number | boolean | null | undefined> }): Promise<T> {
        calls.push({ path, query: options?.query });
        const answer = answers[path];
        const value = typeof answer === 'function' ? (answer as () => unknown)() : answer;
        if (value instanceof Error) throw value;
        return value as T;
      },
    },
  };
}

describe('catalogue products', () => {
  it('asks the backend with the category and search, and nothing for an empty filter', async () => {
    const { api, calls } = fakeApi({ '/api/products': [sofa, bed] });
    const c = createCatalogue({ api });
    await c.products({});
    await c.products({ category: 'Bedroom', q: ' Wooden  Bed ' });
    expect(calls[0].query).toEqual({ category: undefined, q: undefined });
    expect(calls[1].query).toEqual({ category: 'Bedroom', q: 'wooden bed' });
  });

  it('does not ask again within the cache time, and asks again after it or when forced', async () => {
    let t = 0;
    const { api, calls } = fakeApi({ '/api/products': [sofa] });
    const c = createCatalogue({ api, now: () => t, ttlMs: 1000 });
    await c.products({});
    await c.products({});
    t = 999;
    await c.products({});
    expect(calls).toHaveLength(1);
    t = 1000;
    await c.products({});
    expect(calls).toHaveLength(2);
    await c.products({}, { force: true });
    expect(calls).toHaveLength(3);
  });

  it('shares one request between callers asking at the same time', async () => {
    const { api, calls } = fakeApi({ '/api/products': [sofa] });
    const c = createCatalogue({ api });
    const [a, b] = await Promise.all([c.products({}), c.products({})]);
    expect(calls).toHaveLength(1);
    expect(a).toBe(b);
  });

  it('treats a search of one letter as no search (same answer, same request)', async () => {
    const { api, calls } = fakeApi({ '/api/products': [sofa] });
    const c = createCatalogue({ api });
    await c.products({});
    await c.products({ q: 'a' });
    expect(calls).toHaveLength(1);
  });

  it('skips unreadable products and rejects a reply that is not a list', async () => {
    const { api } = fakeApi({ '/api/products': [sofa, { broken: true }] });
    expect(await createCatalogue({ api }).products({})).toHaveLength(1);
    const bad = fakeApi({ '/api/products': { detail: 'x' } });
    await expect(createCatalogue({ api: bad.api }).products({})).rejects.toMatchObject({ code: 'invalid_response' });
  });

  it('passes server errors through and does not cache a failure', async () => {
    let fail = true;
    const { api, calls } = fakeApi({ '/api/products': () => (fail ? new ApiError('network_error', 'Cannot reach the RoomFit server.') : [sofa]) });
    const c = createCatalogue({ api });
    await expect(c.products({})).rejects.toMatchObject({ code: 'network_error' });
    fail = false;
    expect(await c.products({})).toHaveLength(1);
    expect(calls).toHaveLength(2);
    expect(c.cachedProducts({})).toHaveLength(1);
  });

  it('remembers products it has seen, for an instant detail page', async () => {
    const { api } = fakeApi({ '/api/products': [sofa, bed] });
    const c = createCatalogue({ api });
    expect(c.peek(1)).toBeNull();
    await c.products({});
    expect(c.peek(2)?.name).toBe('Bed');
  });
});

describe('catalogue categories and offers', () => {
  it('loads the room names and ignores junk', async () => {
    const { api } = fakeApi({ '/api/products/categories': ['Bedroom', '', 5, 'Kitchen'] });
    expect(await createCatalogue({ api }).categories()).toEqual(['Bedroom', 'Kitchen']);
  });

  it('indexes discounts by product', async () => {
    const { api } = fakeApi({ '/api/discounts/active': [{ product_id: 1, sale_price: 80, original_price: 100, saved: 20, label: '20% OFF', in_stock: true, ends_at: null }] });
    const offers = await createCatalogue({ api }).offers();
    expect(offers.get(1)?.sale_price).toBe(80);
  });

  it('shows full prices (no error) when discounts cannot be loaded, and retries next time', async () => {
    let fail = true;
    const { api, calls } = fakeApi({
      '/api/discounts/active': () => (fail ? new ApiError('request_failed', 'boom', 500) : [{ product_id: 1, sale_price: 80, original_price: 100 }]),
    });
    const c = createCatalogue({ api });
    expect((await c.offers()).size).toBe(0);
    fail = false;
    expect((await c.offers()).size).toBe(1);
    expect(calls).toHaveLength(2);
  });
});

describe('catalogue single product', () => {
  it('fetches the product by id, every time', async () => {
    const { api, calls } = fakeApi({ '/api/products/1': sofa });
    const c = createCatalogue({ api });
    expect((await c.product(1)).name).toBe('Sofa');
    await c.product(1);
    expect(calls).toHaveLength(2);
    expect(c.peek(1)?.name).toBe('Sofa');
  });

  it('reports a missing product as a 404 and an unreadable one as invalid', async () => {
    const { api } = fakeApi({ '/api/products/9': new ApiError('request_failed', "Product '9' not found.", 404), '/api/products/8': { id: 'x' } });
    const c = createCatalogue({ api });
    await expect(c.product(9)).rejects.toMatchObject({ status: 404 });
    await expect(c.product(8)).rejects.toMatchObject({ code: 'invalid_response' });
  });
});

describe('describeLoadError', () => {
  it('uses the API message, with a plain fallback', () => {
    expect(describeLoadError(new ApiError('network_error', 'Cannot reach the RoomFit server.'))).toBe('Cannot reach the RoomFit server.');
    expect(describeLoadError(new Error('secret internals'))).toBe('Something went wrong. Please try again.');
  });
});
