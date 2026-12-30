/**
 * A Safepay order that has been created but not yet confirmed paid, kept on the
 * phone so it survives closing the app. It holds the order number and the phone
 * the order was placed with (needed to ask the backend about it), so it goes in
 * SecureStore, one entry per signed-in customer. It is never put in a URL, a
 * navigation parameter or a log.
 *
 * It is removed only when the order is paid, when the backend says the order is
 * closed (and the customer has seen that), or when the customer dismisses it:
 * never because the app restarted, and not on a local timer: the backend's own
 * expiry decides.
 */
import { phoneDigits } from '../checkout/validation';

export interface PendingPayment {
  orderId: number;
  /** Digits only. */
  phone: string;
  total: number;
  createdAt: number;
}

export interface PendingStorage {
  read(key: string): Promise<string | null>;
  write(key: string, value: string): Promise<boolean>;
  remove(key: string): Promise<void>;
}

/** SecureStore keys allow letters, digits, ".", "-" and "_". One per customer. */
export const pendingKey = (ownerId: number): string => `roomfit.pendingPayment.customer.${ownerId}`;

const VERSION = 1;

export function serializePending(ownerId: number, p: PendingPayment): string {
  return JSON.stringify({ version: VERSION, ownerId, orderId: p.orderId, phone: p.phone, total: p.total, createdAt: p.createdAt });
}

/** The saved payment, or null for anything unreadable, outdated, or saved for a different customer. */
export function parsePending(text: string | null, ownerId: number): PendingPayment | null {
  if (!text) return null;
  let raw: unknown;
  try {
    raw = JSON.parse(text);
  } catch {
    return null;
  }
  if (typeof raw !== 'object' || raw === null) return null;
  const r = raw as Record<string, unknown>;
  if (r.version !== VERSION || r.ownerId !== ownerId) return null;
  const { orderId, phone, total, createdAt } = r;
  if (typeof orderId !== 'number' || !Number.isInteger(orderId) || orderId < 1) return null;
  if (typeof phone !== 'string' || phone !== phoneDigits(phone) || phone.length < 10 || phone.length > 15) return null;
  if (typeof total !== 'number' || !Number.isFinite(total) || total < 0) return null;
  return { orderId, phone, total, createdAt: typeof createdAt === 'number' && Number.isFinite(createdAt) ? createdAt : 0 };
}

export function createPendingStore(storage: PendingStorage) {
  /** Kept for this run too, so a failed save does not lose the order while the app is open. */
  const memory = new Map<number, PendingPayment>();

  return {
    /** Returns whether it reached secure storage. Either way it is remembered for this run. */
    async save(ownerId: number, pending: PendingPayment): Promise<boolean> {
      memory.set(ownerId, pending);
      try {
        return await storage.write(pendingKey(ownerId), serializePending(ownerId, pending));
      } catch {
        return false;
      }
    },

    /** This customer's waiting payment, or null. Another customer's is never returned. */
    async load(ownerId: number): Promise<PendingPayment | null> {
      let text: string | null = null;
      try {
        text = await storage.read(pendingKey(ownerId));
      } catch {
        text = null;
      }
      return parsePending(text, ownerId) ?? memory.get(ownerId) ?? null;
    },

    async clear(ownerId: number): Promise<void> {
      memory.delete(ownerId);
      try {
        await storage.remove(pendingKey(ownerId));
      } catch {
        /* nothing to remove */
      }
    },
  };
}

export type PendingStore = ReturnType<typeof createPendingStore>;
