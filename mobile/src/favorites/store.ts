/**
 * The signed-in customer's favourites. Framework-free: the API and storage are passed in.
 *
 * The backend (backend/app/api/account.py) is the truth, and every reply to
 * GET / PUT / DELETE /api/account/favorites[/{product_id}] is { ids: number[] }.
 *
 *  - Nothing is claimed before the server answers: a heart changes only when the
 *    server's reply says so, and a reply replaces the whole list.
 *  - Every request (load, add, remove) runs one at a time, in order, so a slow
 *    older reply can never overwrite a newer one.
 *  - One change per product at a time: pressing again while it is saving is ignored.
 *  - A copy of the list is kept per customer on the phone so the hearts show at
 *    once; it is replaced by the server's list as soon as that arrives, and an
 *    unreadable or other-customer copy is ignored.
 *  - Another account, sign-out or an expired session swaps what is shown at once;
 *    an answer that arrives for a previous owner is dropped.
 */
import { isApiError } from '../api/errors';
import { routes } from '../api/routes';

export interface FavoritesApi {
  get<T>(path: string): Promise<T>;
  put<T>(path: string, body?: unknown): Promise<T>;
  delete<T>(path: string): Promise<T>;
}

export interface FavoritesStorage {
  read(key: string): Promise<unknown>;
  write(key: string, value: unknown): Promise<boolean>;
}

export interface FavoritesState {
  ownerId: number | null;
  /** loading: nothing known yet. ready: the list is known (maybe only from the saved copy: see `stale`). error: nothing known and the load failed. */
  status: 'loading' | 'ready' | 'error';
  /** Oldest saved first, as the server sends them. */
  ids: readonly number[];
  /** The list is the phone's saved copy: the server has not confirmed it (yet, or the last refresh failed). */
  stale: boolean;
  error: string | null;
  /** Products with a change in progress. */
  pending: readonly number[];
}

export type ToggleResult =
  | { ok: true; favorite: boolean }
  | { ok: false; reason: 'not_ready' | 'busy' | 'failed'; message: string };

const VERSION = 1;
const isObject = (v: unknown): v is Record<string, unknown> => typeof v === 'object' && v !== null && !Array.isArray(v);
const isId = (v: unknown): v is number => typeof v === 'number' && Number.isInteger(v) && v >= 1;

/** The ids of a server reply, or null when it is not a list of ids. Duplicates removed. */
export function parseIds(raw: unknown): number[] | null {
  if (!isObject(raw) || !Array.isArray(raw.ids) || !raw.ids.every(isId)) return null;
  return [...new Set(raw.ids as number[])];
}

/** The phone's saved copy for this customer, or [] when it is missing, corrupt or another customer's. */
export function parseStored(raw: unknown, ownerId: number): number[] {
  if (!isObject(raw) || raw.version !== VERSION || raw.ownerId !== ownerId || !Array.isArray(raw.ids)) return [];
  return [...new Set(raw.ids.filter(isId))];
}

export const serializeStored = (ownerId: number, ids: readonly number[]) => ({ version: VERSION, ownerId, ids });

export const OFFLINE_MESSAGE = 'Could not reach RoomFit. Check your connection and try again.';
const UNREADABLE = 'The server sent a reply the app could not read. Please try again.';

export function describeFavoritesError(error: unknown): string {
  if (!isApiError(error)) return 'Something went wrong. Please try again.';
  if (error.isConnectionProblem) return OFFLINE_MESSAGE;
  if (error.code === 'invalid_response') return UNREADABLE;
  if (error.status === 401) return 'Your session has ended. Please sign in again.';
  if (error.status === 404) return 'This product is no longer available.';
  return error.message || 'Something went wrong. Please try again.';
}

export interface FavoritesStoreOptions {
  api: FavoritesApi;
  storage: FavoritesStorage;
  keyFor: (ownerId: number) => string;
}

export function createFavoritesStore({ api, storage, keyFor }: FavoritesStoreOptions) {
  let state: FavoritesState = { ownerId: null, status: 'ready', ids: [], stale: false, error: null, pending: [] };
  const listeners = new Set<() => void>();
  let epoch = 0;
  let queue: Promise<unknown> = Promise.resolve();
  let refreshing: Promise<void> | null = null;

  const set = (next: Partial<FavoritesState>) => {
    state = { ...state, ...next };
    listeners.forEach((l) => l());
  };

  /** Runs one request after every earlier one has finished (whether it worked or not). */
  const enqueue = <T>(job: () => Promise<T>): Promise<T> => {
    const run = queue.then(job, job);
    queue = run.catch(() => undefined);
    return run;
  };

  async function persist(ownerId: number, ids: readonly number[]) {
    try {
      await storage.write(keyFor(ownerId), serializeStored(ownerId, ids));
    } catch {
      /* the copy is only a convenience */
    }
  }

  function applyServer(ownerId: number, ids: number[]) {
    set({ status: 'ready', ids, stale: false, error: null });
    void persist(ownerId, ids);
  }

  async function load(ownerId: number, mine: number): Promise<void> {
    await enqueue(async () => {
      if (mine !== epoch) return;
      try {
        const ids = parseIds(await api.get<unknown>(routes.account.favorites));
        if (mine !== epoch) return;
        if (!ids) throw Object.assign(new Error(UNREADABLE), { unreadable: true });
        applyServer(ownerId, ids);
      } catch (e) {
        if (mine !== epoch) return;
        const message = (e as { unreadable?: boolean }).unreadable ? UNREADABLE : describeFavoritesError(e);
        // A failed refresh keeps the copy that is shown; only an empty, unknown list becomes an error.
        set(state.status === 'ready' ? { stale: true, error: message } : { status: 'error', error: message });
      }
    });
  }

  return {
    getState: (): FavoritesState => state,
    subscribe(listener: () => void): () => void {
      listeners.add(listener);
      return () => listeners.delete(listener);
    },

    /** Show this customer's favourites (none for null). Safe to call again with the same id. */
    async setOwner(ownerId: number | null): Promise<void> {
      if (ownerId === state.ownerId) return;
      const mine = ++epoch;
      refreshing = null;
      // A request still running for the previous customer must not hold up this one's: it finishes on its own and its answer is dropped.
      queue = Promise.resolve();
      if (ownerId === null) {
        set({ ownerId: null, status: 'ready', ids: [], stale: false, error: null, pending: [] });
        return;
      }
      set({ ownerId, status: 'loading', ids: [], stale: false, error: null, pending: [] });
      let raw: unknown = null;
      try {
        raw = await storage.read(keyFor(ownerId));
      } catch {
        raw = null;
      }
      if (mine !== epoch) return;
      const saved = parseStored(raw, ownerId);
      // The saved copy lets the hearts show at once; the server's list replaces it below.
      if (saved.length) set({ status: 'ready', ids: saved, stale: true });
      refreshing = load(ownerId, mine).finally(() => {
        if (mine === epoch) refreshing = null;
      });
      await refreshing;
    },

    /** Ask the server again (pull to refresh, Try again, coming back to the tab). One at a time. */
    refresh(): Promise<void> {
      const ownerId = state.ownerId;
      if (ownerId === null) return Promise.resolve();
      if (refreshing) return refreshing;
      const mine = epoch;
      const run = load(ownerId, mine).finally(() => {
        if (refreshing === run) refreshing = null;
      });
      refreshing = run;
      return run;
    },

    /** Add the product if it is not a favourite, remove it if it is. Resolves with what the server confirmed. */
    toggle(productId: number): Promise<ToggleResult> {
      const ownerId = state.ownerId;
      if (ownerId === null || state.status !== 'ready') {
        return Promise.resolve({ ok: false, reason: 'not_ready', message: 'Your favourites are not ready yet. Please try again in a moment.' });
      }
      if (state.pending.includes(productId)) return Promise.resolve({ ok: false, reason: 'busy', message: 'Still saving your last change.' });
      const mine = epoch;
      const wanted = !state.ids.includes(productId);
      set({ pending: [...state.pending, productId] });
      const done = () => {
        if (mine === epoch) set({ pending: state.pending.filter((p) => p !== productId) });
      };
      return enqueue<ToggleResult>(async () => {
        if (mine !== epoch) return { ok: false, reason: 'failed', message: 'You signed out or switched account.' };
        try {
          const raw = wanted ? await api.put<unknown>(routes.account.favorite(productId)) : await api.delete<unknown>(routes.account.favorite(productId));
          if (mine !== epoch) return { ok: false, reason: 'failed', message: 'You signed out or switched account.' };
          const ids = parseIds(raw);
          if (!ids) return { ok: false, reason: 'failed', message: UNREADABLE };
          applyServer(ownerId, ids);
          return { ok: true, favorite: ids.includes(productId) };
        } catch (e) {
          return { ok: false, reason: 'failed', message: describeFavoritesError(e) };
        } finally {
          done();
        }
      });
    },

    /** Resolves when every request so far has finished (tests). */
    async flush(): Promise<void> {
      await queue;
    },
  };
}

export type FavoritesStore = ReturnType<typeof createFavoritesStore>;
