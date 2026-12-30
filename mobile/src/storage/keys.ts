/** Every key the app stores under, in one place. Prefixed so nothing collides with other data on the device. */
export const storageKeys = {
  /** Guest cart and guest favourites live here once those features exist. */
  cart: 'roomfit.cart',
  guestFavorites: 'roomfit.guestFavorites',
  /** Per-customer copy of the server's favourites; the customer id is appended (see favorites/index.ts). */
  favorites: 'roomfit.favorites',
} as const;

/** Secure-store keys may only contain letters, digits, ".", "-" and "_". */
export const secureKeys = {
  /** The customer's session token (for the later sign-in task). */
  sessionToken: 'roomfit.sessionToken',
} as const;
