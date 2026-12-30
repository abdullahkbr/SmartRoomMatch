import { kv, secure } from '../storage';
import { createOrderHistory } from './history';

/** The order list in AsyncStorage (no secrets), the phones in SecureStore. */
export const orderHistory = createOrderHistory(
  {
    read: async (key) => {
      const v = await kv.getJson<string | null>(key, null);
      return typeof v === 'string' ? v : null;
    },
    write: (key, value) => kv.setJson(key, value),
    remove: (key) => kv.remove(key),
  },
  { read: (key) => secure.get(key), write: (key, value) => secure.set(key, value), remove: (key) => secure.remove(key) },
);
