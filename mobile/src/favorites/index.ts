import { api } from '../api';
import { kv, storageKeys } from '../storage';
import { createFavoritesStore } from './store';

/** One customer's saved copy lives under their own key: another account on the phone never reads it. */
export const favoritesKey = (ownerId: number): string => `${storageKeys.favorites}.customer.${ownerId}`;

/** The app's one favourites store: the server's list, with a per-customer copy in AsyncStorage. */
export const favoritesStore = createFavoritesStore({
  api: {
    get: <T>(path: string) => api.get<T>(path),
    put: <T>(path: string, body?: unknown) => api.put<T>(path, body),
    delete: <T>(path: string) => api.delete<T>(path),
  },
  storage: {
    read: (key) => kv.getJson<unknown>(key, null),
    write: (key, value) => kv.setJson(key, value),
  },
  keyFor: favoritesKey,
});

export { FavoritesProvider, useFavorites } from './FavoritesContext';
export type { FavoritesContextValue } from './FavoritesContext';
export { describeFavoritesError, parseIds, parseStored } from './store';
export type { FavoritesState, FavoritesStore, ToggleResult } from './store';
