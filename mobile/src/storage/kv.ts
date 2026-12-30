import AsyncStorage from '@react-native-async-storage/async-storage';

/** Plain (not secret) values: carts, preferences. Never put tokens here; use secure.ts. */
export const kv = {
  async getJson<T>(key: string, fallback: T): Promise<T> {
    try {
      const raw = await AsyncStorage.getItem(key);
      return raw === null ? fallback : (JSON.parse(raw) as T);
    } catch {
      return fallback; // missing, unreadable or corrupt: behave as if never stored
    }
  },
  async setJson(key: string, value: unknown): Promise<boolean> {
    try {
      await AsyncStorage.setItem(key, JSON.stringify(value));
      return true;
    } catch {
      return false; // storage full or blocked: the caller decides what to tell the shopper
    }
  },
  async remove(key: string): Promise<void> {
    try {
      await AsyncStorage.removeItem(key);
    } catch {
      /* nothing to remove */
    }
  },
};
