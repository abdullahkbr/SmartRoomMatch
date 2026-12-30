/**
 * The cart, kept per signed-in customer. Framework-free: storage is passed in,
 * so it is tested in plain Node (see ./index.ts for the live one).
 *
 *  - Each customer's lines live under their own storage key, so accounts on one
 *    phone never see each other's cart.
 *  - Changing the owner (sign-in, sign-out, another account) swaps what is shown
 *    at once and loads the new owner's saved cart; an answer that arrives after
 *    the owner has changed again is ignored.
 *  - Writes are queued in order and go to the key of the customer who made the
 *    change, even if someone else is signed in by the time they land.
 *  - Signed out, there is no cart: nothing is shown and nothing is stored.
 */
import {
  addProduct, parseStoredCart, refreshLines, removeProduct, serializeCart, setQuantity,
  type AddResult, type CartLine, type CartableProduct, type FreshProduct,
} from './logic';

export interface CartStorage {
  read(key: string): Promise<unknown>;
  write(key: string, value: unknown): Promise<boolean>;
}

export interface CartState {
  /** The signed-in customer's id; null when signed out. */
  ownerId: number | null;
  /** loading: the owner's saved cart is being read. ready: the cart can be used. */
  status: 'loading' | 'ready';
  lines: readonly CartLine[];
  /** The last save failed (storage full or blocked). The cart still works until the app closes. */
  saveFailed: boolean;
}

export type CartAddResult = AddResult | { outcome: 'not_ready'; added: 0; quantity: 0; limit: 0; limitReason: 'stock'; lines: CartLine[] };

export interface CartStoreOptions {
  storage: CartStorage;
  /** The storage key for one customer's cart. */
  keyFor: (ownerId: number) => string;
}

export function createCartStore({ storage, keyFor }: CartStoreOptions) {
  let state: CartState = { ownerId: null, status: 'ready', lines: [], saveFailed: false };
  const listeners = new Set<() => void>();
  let epoch = 0;
  let writes: Promise<unknown> = Promise.resolve();

  const set = (next: Partial<CartState>) => {
    state = { ...state, ...next };
    listeners.forEach((l) => l());
  };

  const usable = () => state.ownerId !== null && state.status === 'ready';

  function persist(ownerId: number, lines: readonly CartLine[]) {
    const key = keyFor(ownerId);
    const payload = serializeCart(lines);
    writes = writes
      .then(() => storage.write(key, payload))
      .then((ok) => {
        if (state.ownerId === ownerId) set({ saveFailed: !ok });
      })
      .catch(() => {
        if (state.ownerId === ownerId) set({ saveFailed: true });
      });
  }

  function commit(lines: CartLine[]) {
    set({ lines });
    if (state.ownerId !== null) persist(state.ownerId, lines);
  }

  return {
    getState: (): CartState => state,
    subscribe(listener: () => void): () => void {
      listeners.add(listener);
      return () => listeners.delete(listener);
    },

    /** Show this customer's cart (or none, for null). Safe to call again with the same id. */
    async setOwner(ownerId: number | null): Promise<void> {
      if (ownerId === state.ownerId) return;
      const mine = ++epoch;
      if (ownerId === null) {
        set({ ownerId: null, status: 'ready', lines: [], saveFailed: false });
        return;
      }
      set({ ownerId, status: 'loading', lines: [], saveFailed: false });
      let raw: unknown = null;
      try {
        raw = await storage.read(keyFor(ownerId));
      } catch {
        raw = null; // unreadable storage: start with an empty cart
      }
      if (mine !== epoch) return; // someone else is signed in by now
      set({ status: 'ready', lines: parseStoredCart(raw) });
    },

    add(product: CartableProduct, qty = 1): CartAddResult {
      if (!usable()) return { outcome: 'not_ready', added: 0, quantity: 0, limit: 0, limitReason: 'stock', lines: [...state.lines] };
      const result = addProduct(state.lines, product, qty);
      if (result.outcome !== 'out_of_stock') commit(result.lines);
      return result;
    },

    setQuantity(productId: number, quantity: number, stock?: number) {
      if (!usable()) return;
      commit(setQuantity(state.lines, productId, quantity, stock));
    },

    remove(productId: number) {
      if (!usable()) return;
      commit(removeProduct(state.lines, productId));
    },

    /** Update snapshots from the live catalogue and lower quantities above stock. Returns the products lowered. */
    refresh(fresh: ReadonlyMap<number, FreshProduct>): number[] {
      if (!usable()) return [];
      const { lines, reduced, changed } = refreshLines(state.lines, fresh);
      if (changed) commit(lines);
      return reduced;
    },

    /** Empty the signed-in customer's cart (for after an order, in a later task). */
    clear() {
      if (!usable()) return;
      commit([]);
    },

    /**
     * Empty one customer's cart by id: for after an order, when the customer who
     * ordered must be the one cleared even if the signed-in account has changed
     * since. Another customer's cart is saved empty without touching what is shown.
     */
    clearFor(ownerId: number) {
      if (state.ownerId === ownerId) {
        if (usable()) commit([]);
        return;
      }
      persist(ownerId, []);
    },

    /** Resolves when every save so far has been written (tests). */
    async flush(): Promise<void> {
      await writes;
    },
  };
}

export type CartStore = ReturnType<typeof createCartStore>;
