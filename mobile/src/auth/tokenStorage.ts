import { secure, secureKeys } from '../storage';
import type { TokenStorage } from './session';

/**
 * The session token in the device's secure store (Android Keystore-backed
 * encrypted storage, iOS Keychain) under one key. It is the only place the
 * token is ever written; AsyncStorage is not used for it.
 */
export const secureTokenStorage: TokenStorage = {
  get: () => secure.get(secureKeys.sessionToken),
  set: (token) => secure.set(secureKeys.sessionToken, token),
  remove: () => secure.remove(secureKeys.sessionToken),
};
