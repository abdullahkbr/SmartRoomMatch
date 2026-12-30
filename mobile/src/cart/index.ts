import { kv, storageKeys } from '../storage';
import { createCartStore } from './store';

/** One customer's cart lives under their own key: another account on the phone never reads it. */
export const cartKey = (ownerId: number): string => `${storageKeys.cart}.customer.${ownerId}`;

/** The app's one cart. Saved in AsyncStorage (not secret), per signed-in customer. */
export const cartStore = createCartStore({
  storage: {
    read: (key) => kv.getJson<unknown>(key, null),
    write: (key, value) => kv.setJson(key, value),
  },
  keyFor: cartKey,
});

export { CartProvider, useCart } from './CartContext';
export { addProduct, limitFor, MAX_QTY, unitCount } from './logic';
export type { AddOutcome, CartLine } from './logic';
export { cartSubtotal, resolveLines } from './pricing';
export type { ResolvedLine } from './pricing';
