import { createContext, useContext, useEffect, useMemo, useSyncExternalStore, type ReactNode } from 'react';

import { useAuth } from '../auth';
import type { CartLine } from './logic';
import { unitCount } from './logic';
import type { CartAddResult, CartStore } from './store';

export interface CartContextValue {
  lines: readonly CartLine[];
  /** Units in the cart, for the badge. */
  units: number;
  /** False while a customer's saved cart is being read, and when nobody is signed in. */
  ready: boolean;
  saveFailed: boolean;
  add: (product: Parameters<CartStore['add']>[0], qty?: number) => CartAddResult;
  setQuantity: CartStore['setQuantity'];
  remove: CartStore['remove'];
  refresh: CartStore['refresh'];
  clear: CartStore['clear'];
  clearFor: CartStore['clearFor'];
}

const CartContext = createContext<CartContextValue | null>(null);

/**
 * Shows the signed-in customer's cart. Follows the sign-in: another account,
 * sign-out or an expired session swaps the cart shown at once.
 */
export function CartProvider({ store, children }: { store: CartStore; children: ReactNode }) {
  const { customer } = useAuth();
  const state = useSyncExternalStore(store.subscribe, store.getState, store.getState);
  const ownerId = customer?.id ?? null;

  useEffect(() => {
    void store.setOwner(ownerId);
  }, [store, ownerId]);

  const value = useMemo<CartContextValue>(
    () => ({
      lines: state.lines,
      units: unitCount(state.lines),
      ready: state.ownerId !== null && state.status === 'ready',
      saveFailed: state.saveFailed,
      add: store.add,
      setQuantity: store.setQuantity,
      remove: store.remove,
      refresh: store.refresh,
      clear: store.clear,
      clearFor: store.clearFor,
    }),
    [state, store],
  );
  return <CartContext.Provider value={value}>{children}</CartContext.Provider>;
}

export function useCart(): CartContextValue {
  const value = useContext(CartContext);
  if (!value) throw new Error('useCart must be used inside <CartProvider>.');
  return value;
}
