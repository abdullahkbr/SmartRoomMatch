import { describe, expect, it } from 'vitest';

import { parseStoredCart, type CartableProduct } from '../logic';
import { createCartStore, type CartStorage } from '../store';

const sofa: CartableProduct = { id: 1, name: 'Sofa', image_url: './a.png', price: 100, stock: 10 };
const bed: CartableProduct = { id: 2, name: 'Bed', image_url: './b.png', price: 250, stock: 3 };
const keyFor = (id: number) => `cart.${id}`;

interface Memory {
  data: Map<string, unknown>;
  failWrites: boolean;
  failReads: boolean;
  held: Set<string>;
  holdRead(key: string): void;
  release(key: string): void;
  storage: CartStorage;
}

/** An in-memory storage that can be slowed, failed, or inspected. */
function memoryStorage(initial: Record<string, unknown> = {}): Memory {
  const data = new Map<string, unknown>(Object.entries(initial).map(([k, v]) => [k, JSON.parse(JSON.stringify(v))]));
  const gates = new Map<string, () => void>();
  const api: Memory = {
    data,
    failWrites: false,
    failReads: false,
    /** Hold the next read of this key until release(key). */
    holdRead(key: string) {
      api.held.add(key);
    },
    held: new Set<string>(),
    release(key: string) {
      gates.get(key)?.();
    },
    storage: {
      async read(key: string): Promise<unknown> {
        if (api.failReads) throw new Error('read failed');
        if (api.held.has(key)) await new Promise<void>((resolve) => gates.set(key, resolve));
        return data.has(key) ? JSON.parse(JSON.stringify(data.get(key))) : null;
      },
      async write(key: string, value: unknown) {
        if (api.failWrites) return false;
        data.set(key, JSON.parse(JSON.stringify(value)));
        return true;
      },
    },
  };
  return api;
}

const fresh = (initial?: Record<string, unknown>) => {
  const mem = memoryStorage(initial);
  return { mem, store: createCartStore({ storage: mem.storage, keyFor }) };
};

const saved = (mem: Memory, id: number) => parseStoredCart(mem.data.get(keyFor(id)));

describe('empty and signed-out cart', () => {
  it('starts empty and refuses changes while nobody is signed in', () => {
    const { store } = fresh();
    expect(store.getState()).toMatchObject({ ownerId: null, lines: [] });
    expect(store.add(sofa).outcome).toBe('not_ready');
    store.remove(1);
    store.clear();
    expect(store.getState().lines).toEqual([]);
  });
  it('stores nothing when signed out', async () => {
    const { mem, store } = fresh();
    store.add(sofa);
    await store.flush();
    expect(mem.data.size).toBe(0);
  });
});

describe('persistence and restoration', () => {
  it('saves every change under the customer\'s key', async () => {
    const { mem, store } = fresh();
    await store.setOwner(7);
    store.add(sofa, 2);
    store.add(bed);
    store.setQuantity(1, 3);
    await store.flush();
    expect(saved(mem, 7).map((l) => [l.productId, l.quantity])).toEqual([[1, 3], [2, 1]]);
    store.remove(2);
    await store.flush();
    expect(saved(mem, 7).map((l) => l.productId)).toEqual([1]);
  });
  it('restores the cart after a restart (a new store on the same storage)', async () => {
    const first = fresh();
    await first.store.setOwner(7);
    first.store.add(sofa, 4);
    await first.store.flush();

    const second = createCartStore({ storage: first.mem.storage, keyFor });
    await second.setOwner(7);
    expect(second.getState()).toMatchObject({ status: 'ready' });
    expect(second.getState().lines.map((l) => [l.productId, l.quantity])).toEqual([[1, 4]]);
  });
  it('shows a loading state while the saved cart is read', async () => {
    const { mem, store } = fresh();
    mem.holdRead(keyFor(7));
    const loading = store.setOwner(7);
    expect(store.getState().status).toBe('loading');
    expect(store.add(sofa).outcome).toBe('not_ready');
    mem.release(keyFor(7));
    await loading;
    expect(store.getState().status).toBe('ready');
  });
  it('starts empty from damaged, outdated or unreadable storage', async () => {
    for (const bad of ['garbage', { version: 99, lines: [] }, { version: 1, lines: [{ nope: 1 }] }]) {
      const { store } = fresh({ [keyFor(7)]: bad });
      await store.setOwner(7);
      expect(store.getState()).toMatchObject({ status: 'ready', lines: [] });
    }
    const broken = fresh();
    broken.mem.failReads = true;
    await broken.store.setOwner(7);
    expect(broken.store.getState()).toMatchObject({ status: 'ready', lines: [] });
  });
  it('keeps working, and says so, when saving fails', async () => {
    const { mem, store } = fresh();
    await store.setOwner(7);
    mem.failWrites = true;
    store.add(sofa);
    await store.flush();
    expect(store.getState()).toMatchObject({ saveFailed: true });
    expect(store.getState().lines).toHaveLength(1);
    mem.failWrites = false;
    store.add(sofa);
    await store.flush();
    expect(store.getState().saveFailed).toBe(false);
  });
});

describe('isolation between customers', () => {
  it('shows each customer only their own cart', async () => {
    const { mem, store } = fresh();
    await store.setOwner(1);
    store.add(sofa);
    await store.setOwner(2);
    expect(store.getState().lines).toEqual([]);
    store.add(bed, 2);
    await store.flush();
    expect(saved(mem, 1).map((l) => l.productId)).toEqual([1]);
    expect(saved(mem, 2).map((l) => [l.productId, l.quantity])).toEqual([[2, 2]]);
    await store.setOwner(1);
    expect(store.getState().lines.map((l) => l.productId)).toEqual([1]);
  });
  it('clears the displayed cart at sign-out but keeps it saved for the next sign-in', async () => {
    const { mem, store } = fresh();
    await store.setOwner(1);
    store.add(sofa, 2);
    await store.flush();
    await store.setOwner(null);
    expect(store.getState()).toMatchObject({ ownerId: null, lines: [] });
    expect(saved(mem, 1)).toHaveLength(1);
    await store.setOwner(1);
    expect(store.getState().lines[0].quantity).toBe(2);
  });
  it('ignores a slow read for a customer who is no longer signed in', async () => {
    const { mem, store } = fresh({ [keyFor(1)]: { version: 1, lines: [{ productId: 1, quantity: 5, name: 'Sofa', imagePath: '', price: 100, stock: 10 }] } });
    mem.holdRead(keyFor(1));
    const slow = store.setOwner(1);
    await store.setOwner(2);
    mem.release(keyFor(1));
    await slow;
    expect(store.getState()).toMatchObject({ ownerId: 2, lines: [] });
  });
  it('writes a late save to the key of the customer who made the change', async () => {
    const { mem, store } = fresh();
    await store.setOwner(1);
    store.add(sofa);
    await store.setOwner(2); // signed in as someone else before the write landed
    await store.flush();
    expect(saved(mem, 1).map((l) => l.productId)).toEqual([1]);
    expect(saved(mem, 2)).toEqual([]);
  });
  it('setting the same owner again changes nothing', async () => {
    const { store } = fresh();
    await store.setOwner(1);
    store.add(sofa);
    await store.setOwner(1);
    expect(store.getState().lines).toHaveLength(1);
  });
});

describe('clearing after an order', () => {
  it('empties the ordering customer\'s cart, saved and shown', async () => {
    const { mem, store } = fresh();
    await store.setOwner(1);
    store.add(sofa, 2);
    store.clearFor(1);
    await store.flush();
    expect(store.getState().lines).toEqual([]);
    expect(saved(mem, 1)).toEqual([]);
  });
  it('clears the right customer even if another account is shown by then, and leaves the shown cart alone', async () => {
    const { mem, store } = fresh();
    await store.setOwner(1);
    store.add(sofa, 2);
    await store.setOwner(2);
    store.add(bed);
    store.clearFor(1);
    await store.flush();
    expect(saved(mem, 1)).toEqual([]);
    expect(store.getState().lines.map((l) => l.productId)).toEqual([2]);
    expect(saved(mem, 2).map((l) => l.productId)).toEqual([2]);
  });
});

describe('operations through the store', () => {
  it('reports add outcomes and respects stock and the limit', async () => {
    const { store } = fresh();
    await store.setOwner(1);
    expect(store.add(sofa).outcome).toBe('added');
    expect(store.add({ ...sofa, stock: 0 }).outcome).toBe('out_of_stock');
    for (let i = 0; i < 3; i++) store.add(bed);
    expect(store.add(bed)).toMatchObject({ outcome: 'at_limit', limit: 3 });
    expect(store.getState().lines.find((l) => l.productId === 2)?.quantity).toBe(3);
  });
  it('refresh lowers a quantity to the new stock and saves it', async () => {
    const { mem, store } = fresh();
    await store.setOwner(1);
    store.add(sofa, 8);
    const reduced = store.refresh(new Map([[1, { name: 'Sofa', image_url: './a.png', price: 100, stock: 5 }]]));
    await store.flush();
    expect(reduced).toEqual([1]);
    expect(saved(mem, 1)[0]).toMatchObject({ quantity: 5, stock: 5 });
  });
  it('clear empties the cart and the saved copy', async () => {
    const { mem, store } = fresh();
    await store.setOwner(1);
    store.add(sofa);
    store.clear();
    await store.flush();
    expect(store.getState().lines).toEqual([]);
    expect(saved(mem, 1)).toEqual([]);
  });
  it('notifies subscribers of changes, and stops after unsubscribe', async () => {
    const { store } = fresh();
    let calls = 0;
    const off = store.subscribe(() => calls++);
    await store.setOwner(1);
    const before = calls;
    store.add(sofa);
    expect(calls).toBeGreaterThan(before);
    off();
    const after = calls;
    store.add(sofa);
    expect(calls).toBe(after);
  });
});
