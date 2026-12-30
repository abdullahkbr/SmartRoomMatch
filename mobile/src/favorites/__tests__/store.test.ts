import { describe, expect, it } from 'vitest';

import { ApiError } from '../../api/errors';
import { createFavoritesStore, describeFavoritesError, parseIds, parseStored, serializeStored, type FavoritesApi, type FavoritesStorage } from '../store';

const keyFor = (id: number) => `fav.${id}`;

function deferred<T>() {
  let resolve!: (v: T) => void;
  let reject!: (e: unknown) => void;
  const promise = new Promise<T>((res, rej) => {
    resolve = res;
    reject = rej;
  });
  return { promise, resolve, reject };
}

function memoryStorage(initial: Record<string, unknown> = {}) {
  const data = new Map<string, unknown>(Object.entries(initial));
  const storage: FavoritesStorage & { data: Map<string, unknown> } = {
    data,
    async read(key) {
      return data.has(key) ? data.get(key) : null;
    },
    async write(key, value) {
      data.set(key, value);
      return true;
    },
  };
  return storage;
}

/** A fake server holding one list per customer; each call can be held back. */
function fakeServer(initial: number[] = []) {
  let ids = [...initial];
  const calls: string[] = [];
  const failNext: { error: unknown } = { error: null };
  const api: FavoritesApi = {
    async get<T>(path: string) {
      calls.push(`GET ${path}`);
      if (failNext.error) {
        const e = failNext.error;
        failNext.error = null;
        throw e;
      }
      return { ids } as T;
    },
    async put<T>(path: string) {
      calls.push(`PUT ${path}`);
      if (failNext.error) {
        const e = failNext.error;
        failNext.error = null;
        throw e;
      }
      const id = Number(path.split('/').pop());
      if (!ids.includes(id)) ids = [...ids, id];
      return { ids } as T;
    },
    async delete<T>(path: string) {
      calls.push(`DELETE ${path}`);
      const id = Number(path.split('/').pop());
      ids = ids.filter((i) => i !== id);
      return { ids } as T;
    },
  };
  return { api, calls, failNext, get ids() { return ids; } };
}

describe('parsing', () => {
  it('reads a list of ids and drops duplicates', () => {
    expect(parseIds({ ids: [3, 1, 3] })).toEqual([3, 1]);
    expect(parseIds({ ids: [] })).toEqual([]);
  });
  it('refuses anything that is not a list of positive whole numbers', () => {
    expect(parseIds(null)).toBeNull();
    expect(parseIds({ ids: [1, '2'] })).toBeNull();
    expect(parseIds({ ids: [0] })).toBeNull();
    expect(parseIds({ ids: [1.5] })).toBeNull();
    expect(parseIds({})).toBeNull();
  });
  it('uses a saved copy only for the customer it was saved for', () => {
    expect(parseStored(serializeStored(7, [1, 2]), 7)).toEqual([1, 2]);
    expect(parseStored(serializeStored(7, [1, 2]), 8)).toEqual([]);
    expect(parseStored({ version: 99, ownerId: 7, ids: [1] }, 7)).toEqual([]);
    expect(parseStored('garbage', 7)).toEqual([]);
    expect(parseStored(null, 7)).toEqual([]);
    expect(parseStored({ version: 1, ownerId: 7, ids: [1, 'x', 2, 1] }, 7)).toEqual([1, 2]);
  });
});

describe('loading', () => {
  it('shows the server list and keeps a copy under the customer\'s own key', async () => {
    const server = fakeServer([4, 5]);
    const storage = memoryStorage();
    const store = createFavoritesStore({ api: server.api, storage, keyFor });
    await store.setOwner(7);
    await store.flush();
    expect(store.getState()).toMatchObject({ ownerId: 7, status: 'ready', ids: [4, 5], stale: false, error: null });
    expect(storage.data.get('fav.7')).toEqual(serializeStored(7, [4, 5]));
    expect(storage.data.has('fav.8')).toBe(false);
  });
  it('shows the saved copy at once, marked stale, until the server answers', async () => {
    const gate = deferred<{ ids: number[] }>();
    const api: FavoritesApi = { get: () => gate.promise as never, put: async () => ({}) as never, delete: async () => ({}) as never };
    const store = createFavoritesStore({ api, storage: memoryStorage({ 'fav.7': serializeStored(7, [9]) }), keyFor });
    const loading = store.setOwner(7);
    await new Promise((r) => setTimeout(r, 0));
    expect(store.getState()).toMatchObject({ status: 'ready', ids: [9], stale: true });
    gate.resolve({ ids: [1, 2] });
    await loading;
    expect(store.getState()).toMatchObject({ ids: [1, 2], stale: false });
  });
  it('keeps the copy and says so when the refresh fails', async () => {
    const server = fakeServer([1]);
    server.failNext.error = new ApiError('network_error', 'down');
    const store = createFavoritesStore({ api: server.api, storage: memoryStorage({ 'fav.7': serializeStored(7, [9]) }), keyFor });
    await store.setOwner(7);
    expect(store.getState()).toMatchObject({ status: 'ready', ids: [9], stale: true });
    expect(store.getState().error).toContain('Could not reach RoomFit');
  });
  it('is an error, not an empty list, when nothing is known and the load fails', async () => {
    const server = fakeServer();
    server.failNext.error = new ApiError('timeout', 'slow');
    const store = createFavoritesStore({ api: server.api, storage: memoryStorage(), keyFor });
    await store.setOwner(7);
    expect(store.getState()).toMatchObject({ status: 'error', ids: [] });
    await store.refresh();
    expect(store.getState()).toMatchObject({ status: 'ready', ids: [] });
  });
  it('treats an unreadable reply as a failure', async () => {
    const api: FavoritesApi = { get: async () => ({ ids: 'nope' }) as never, put: async () => ({}) as never, delete: async () => ({}) as never };
    const store = createFavoritesStore({ api, storage: memoryStorage(), keyFor });
    await store.setOwner(7);
    expect(store.getState().status).toBe('error');
  });
});

describe('toggling', () => {
  it('adds then removes, each confirmed by the server\'s reply', async () => {
    const server = fakeServer();
    const store = createFavoritesStore({ api: server.api, storage: memoryStorage(), keyFor });
    await store.setOwner(7);
    expect(await store.toggle(3)).toEqual({ ok: true, favorite: true });
    expect(store.getState().ids).toEqual([3]);
    expect(await store.toggle(3)).toEqual({ ok: true, favorite: false });
    expect(store.getState().ids).toEqual([]);
    expect(server.calls.filter((c) => !c.startsWith('GET'))).toEqual(['PUT /api/account/favorites/3', 'DELETE /api/account/favorites/3']);
  });
  it('does not change the list when the server refuses, and says why', async () => {
    const server = fakeServer([1]);
    const store = createFavoritesStore({ api: server.api, storage: memoryStorage(), keyFor });
    await store.setOwner(7);
    server.failNext.error = new ApiError('request_failed', 'You can keep up to 100 favourites. Remove one first.', 409);
    const result = await store.toggle(2);
    expect(result).toEqual({ ok: false, reason: 'failed', message: 'You can keep up to 100 favourites. Remove one first.' });
    expect(store.getState().ids).toEqual([1]);
    expect(store.getState().pending).toEqual([]);
  });
  it('treats an unreadable success as a failure', async () => {
    const api: FavoritesApi = { get: async () => ({ ids: [] }) as never, put: async () => ({ ids: 'x' }) as never, delete: async () => ({}) as never };
    const store = createFavoritesStore({ api, storage: memoryStorage(), keyFor });
    await store.setOwner(7);
    expect(await store.toggle(1)).toMatchObject({ ok: false, reason: 'failed' });
    expect(store.getState().ids).toEqual([]);
  });
  it('ignores a second press on a product that is still saving', async () => {
    const gate = deferred<{ ids: number[] }>();
    const api: FavoritesApi = { get: async () => ({ ids: [] }) as never, put: () => gate.promise as never, delete: async () => ({}) as never };
    const store = createFavoritesStore({ api, storage: memoryStorage(), keyFor });
    await store.setOwner(7);
    const first = store.toggle(5);
    expect(store.getState().pending).toEqual([5]);
    expect(await store.toggle(5)).toMatchObject({ ok: false, reason: 'busy' });
    gate.resolve({ ids: [5] });
    expect(await first).toEqual({ ok: true, favorite: true });
    expect(store.getState().pending).toEqual([]);
  });
  it('runs changes to different products one after another, so the last reply is the newest', async () => {
    const order: string[] = [];
    const first = deferred<{ ids: number[] }>();
    const api: FavoritesApi = {
      get: async () => ({ ids: [] }) as never,
      put: ((path: string) => {
        order.push(`start ${path}`);
        return path.endsWith('/1') ? first.promise.then((v) => (order.push('end 1'), v)) : Promise.resolve({ ids: [1, 2] }).then((v) => (order.push('end 2'), v));
      }) as never,
      delete: async () => ({}) as never,
    };
    const store = createFavoritesStore({ api, storage: memoryStorage(), keyFor });
    await store.setOwner(7);
    const a = store.toggle(1);
    const b = store.toggle(2);
    await new Promise((r) => setTimeout(r, 0));
    expect(order).toEqual(['start /api/account/favorites/1']); // 2 has not started
    first.resolve({ ids: [1] });
    await Promise.all([a, b]);
    expect(order).toEqual(['start /api/account/favorites/1', 'end 1', 'start /api/account/favorites/2', 'end 2']);
    expect(store.getState().ids).toEqual([1, 2]);
  });
  it('cannot be used before the list is known, or when signed out', async () => {
    const store = createFavoritesStore({ api: fakeServer().api, storage: memoryStorage(), keyFor });
    expect(await store.toggle(1)).toMatchObject({ ok: false, reason: 'not_ready' });
    const server = fakeServer();
    server.failNext.error = new ApiError('network_error', 'down');
    const failing = createFavoritesStore({ api: server.api, storage: memoryStorage(), keyFor });
    await failing.setOwner(7);
    expect(await failing.toggle(1)).toMatchObject({ ok: false, reason: 'not_ready' });
  });
});

describe('customers', () => {
  it('never shows one customer\'s favourites to the next', async () => {
    const server = fakeServer([1, 2]);
    const storage = memoryStorage();
    const store = createFavoritesStore({ api: server.api, storage, keyFor });
    await store.setOwner(7);
    expect(store.getState().ids).toEqual([1, 2]);
    await store.setOwner(null);
    expect(store.getState()).toMatchObject({ ownerId: null, ids: [] });
    const gate = deferred<{ ids: number[] }>();
    const api: FavoritesApi = { get: () => gate.promise as never, put: async () => ({}) as never, delete: async () => ({}) as never };
    const other = createFavoritesStore({ api, storage, keyFor });
    const loading = other.setOwner(8); // customer 7's saved copy is on this phone
    await new Promise((r) => setTimeout(r, 0));
    expect(other.getState().ids).toEqual([]); // not 7's
    gate.resolve({ ids: [3] });
    await loading;
    expect(other.getState().ids).toEqual([3]);
  });
  it('drops a late reply that arrives after the customer changed', async () => {
    const gate = deferred<{ ids: number[] }>();
    let calls = 0;
    const api: FavoritesApi = {
      get: ((() => (calls++ === 0 ? gate.promise : Promise.resolve({ ids: [8] }))) as never),
      put: async () => ({}) as never,
      delete: async () => ({}) as never,
    };
    const store = createFavoritesStore({ api, storage: memoryStorage(), keyFor });
    const slow = store.setOwner(7);
    await new Promise((r) => setTimeout(r, 0));
    await store.setOwner(8);
    gate.resolve({ ids: [7, 7, 7] });
    await slow;
    await store.flush();
    expect(store.getState()).toMatchObject({ ownerId: 8, ids: [8] });
  });
  it('drops a change that finishes after sign-out', async () => {
    const gate = deferred<{ ids: number[] }>();
    const api: FavoritesApi = { get: async () => ({ ids: [] }) as never, put: () => gate.promise as never, delete: async () => ({}) as never };
    const store = createFavoritesStore({ api, storage: memoryStorage(), keyFor });
    await store.setOwner(7);
    const pending = store.toggle(1);
    await store.setOwner(null);
    gate.resolve({ ids: [1] });
    expect(await pending).toMatchObject({ ok: false });
    expect(store.getState()).toMatchObject({ ownerId: null, ids: [], pending: [] });
  });
});

describe('messages', () => {
  it('words the common failures', () => {
    expect(describeFavoritesError(new ApiError('network_error', 'x'))).toContain('Could not reach RoomFit');
    expect(describeFavoritesError(new ApiError('request_failed', 'x', 401))).toContain('session has ended');
    expect(describeFavoritesError(new ApiError('request_failed', 'x', 404))).toContain('no longer available');
    expect(describeFavoritesError(new ApiError('request_failed', 'Too many.', 429))).toBe('Too many.');
    expect(describeFavoritesError(new Error('x'))).toContain('Something went wrong');
  });
});
