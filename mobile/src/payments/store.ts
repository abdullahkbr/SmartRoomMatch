import { secure } from '../storage';
import { createPendingStore } from './pending';

/** Waiting Safepay payments, in SecureStore, per customer. */
export const pendingStore = createPendingStore({
  read: (key) => secure.get(key),
  write: (key, value) => secure.set(key, value),
  remove: (key) => secure.remove(key),
});
