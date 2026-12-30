import * as SecureStore from 'expo-secure-store';

/**
 * Secrets (the future session token), kept in the device's secure store:
 * Keychain on iOS, Keystore-backed encrypted storage on Android. Not used yet.
 */
export const secure = {
  async get(key: string): Promise<string | null> {
    try {
      return await SecureStore.getItemAsync(key);
    } catch {
      return null;
    }
  },
  async set(key: string, value: string): Promise<boolean> {
    try {
      await SecureStore.setItemAsync(key, value);
      return true;
    } catch {
      return false;
    }
  },
  async remove(key: string): Promise<void> {
    try {
      await SecureStore.deleteItemAsync(key);
    } catch {
      /* nothing to remove */
    }
  },
};
