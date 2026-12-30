import { createContext, useContext, useEffect, useMemo, useSyncExternalStore, type ReactNode } from 'react';

import { useAuth } from '../auth';
import type { FavoritesState, FavoritesStore, ToggleResult } from './store';

export interface FavoritesContextValue extends Pick<FavoritesState, 'status' | 'stale' | 'error' | 'ids'> {
  /** The list is known, so a heart can be pressed. */
  ready: boolean;
  isFavorite: (productId: number) => boolean;
  isPending: (productId: number) => boolean;
  toggle: (productId: number) => Promise<ToggleResult>;
  refresh: () => Promise<void>;
}

const FavoritesContext = createContext<FavoritesContextValue | null>(null);

/** Shows the signed-in customer's favourites. Follows the sign-in: another account, sign-out or an expired session swaps them at once. */
export function FavoritesProvider({ store, children }: { store: FavoritesStore; children: ReactNode }) {
  const { customer } = useAuth();
  const state = useSyncExternalStore(store.subscribe, store.getState, store.getState);
  const ownerId = customer?.id ?? null;

  useEffect(() => {
    void store.setOwner(ownerId);
  }, [store, ownerId]);

  const value = useMemo<FavoritesContextValue>(() => {
    const ids = new Set(state.ids);
    const pending = new Set(state.pending);
    return {
      status: state.status,
      stale: state.stale,
      error: state.error,
      ids: state.ids,
      ready: state.ownerId !== null && state.status === 'ready',
      isFavorite: (id) => ids.has(id),
      isPending: (id) => pending.has(id),
      toggle: store.toggle,
      refresh: store.refresh,
    };
  }, [state, store]);
  return <FavoritesContext.Provider value={value}>{children}</FavoritesContext.Provider>;
}

export function useFavorites(): FavoritesContextValue {
  const value = useContext(FavoritesContext);
  if (!value) throw new Error('useFavorites must be used inside <FavoritesProvider>.');
  return value;
}
