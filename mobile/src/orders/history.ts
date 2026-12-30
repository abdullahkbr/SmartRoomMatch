/**
 * Orders this phone has placed or looked up, remembered per signed-in customer.
 *
 * Two places, because they hold different kinds of data:
 *  - the list (order number, total, method, date) is not secret: AsyncStorage,
 *    one entry per customer;
 *  - the phone the order was placed with is what proves ownership to the backend,
 *    so it goes in SecureStore, one entry per customer AND order.
 *
 * Everything is keyed by the customer's id and also checked inside the stored
 * value, so one customer's orders are never returned for another. Unreadable or
 * odd entries are skipped, never thrown. Nothing here logs, and no phone is ever
 * returned in a list: it is read only by `phoneFor`, when a request is about to be made.
 */
export interface RememberedOrder {
  orderId: number;
  total: number;
  /** 'cod' | 'safepay' as the order was created; '' when not known (an order looked up by number). */
  paymentMethod: string;
  /** When the app first remembered it (ms). */
  savedAt: number;
}

export interface ListStorage {
  read(key: string): Promise<string | null>;
  write(key: string, value: string): Promise<boolean>;
  remove(key: string): Promise<void>;
}
export type PhoneStorage = ListStorage;

/** Newest first; the oldest are forgotten past this many. */
export const MAX_REMEMBERED = 50;
const VERSION = 1;

export const listKey = (ownerId: number): string => `roomfit.orders.customer.${ownerId}`;
/** SecureStore keys allow letters, digits, ".", "-" and "_". */
export const phoneKey = (ownerId: number, orderId: number): string => `roomfit.orderPhone.customer.${ownerId}.order.${orderId}`;

const isObject = (v: unknown): v is Record<string, unknown> => typeof v === 'object' && v !== null && !Array.isArray(v);

function parseEntry(raw: unknown): RememberedOrder | null {
  if (!isObject(raw)) return null;
  const { orderId, total, paymentMethod, savedAt } = raw;
  if (typeof orderId !== 'number' || !Number.isInteger(orderId) || orderId < 1) return null;
  if (typeof total !== 'number' || !Number.isFinite(total) || total < 0) return null;
  return {
    orderId,
    total,
    paymentMethod: typeof paymentMethod === 'string' ? paymentMethod : '',
    savedAt: typeof savedAt === 'number' && Number.isFinite(savedAt) ? savedAt : 0,
  };
}

/** The saved list, or [] for anything unreadable, outdated or saved for a different customer. Duplicates dropped. */
export function parseList(text: string | null, ownerId: number): RememberedOrder[] {
  if (!text) return [];
  let raw: unknown;
  try {
    raw = JSON.parse(text);
  } catch {
    return [];
  }
  if (!isObject(raw) || raw.version !== VERSION || raw.ownerId !== ownerId || !Array.isArray(raw.orders)) return [];
  const seen = new Set<number>();
  const out: RememberedOrder[] = [];
  for (const entry of raw.orders) {
    const order = parseEntry(entry);
    if (order && !seen.has(order.orderId)) {
      seen.add(order.orderId);
      out.push(order);
    }
  }
  return out.sort((a, b) => b.savedAt - a.savedAt || b.orderId - a.orderId);
}

export const serializeList = (ownerId: number, orders: readonly RememberedOrder[]): string =>
  JSON.stringify({ version: VERSION, ownerId, orders });

export function createOrderHistory(lists: ListStorage, phones: PhoneStorage, now: () => number = Date.now) {
  // Serialises writes, so two quick "remember" calls cannot overwrite each other.
  let queue: Promise<unknown> = Promise.resolve();
  const exclusive = <T>(job: () => Promise<T>): Promise<T> => {
    const run = queue.then(job, job);
    queue = run.catch(() => undefined);
    return run;
  };

  async function readList(ownerId: number): Promise<RememberedOrder[]> {
    try {
      return parseList(await lists.read(listKey(ownerId)), ownerId);
    } catch {
      return [];
    }
  }

  return {
    /** This customer's remembered orders, newest first. Another customer's are never included. */
    list: (ownerId: number): Promise<RememberedOrder[]> => readList(ownerId),

    /**
     * Remember an order (and the phone it needs). The same order is never listed twice:
     * it is updated in place. A method already known is not blanked by a lookup that does not know it.
     * Returns false when the phone could not be stored (the order is then not listed: it could not be reopened).
     */
    remember(ownerId: number, order: { orderId: number; phone: string; total: number; paymentMethod?: string }): Promise<boolean> {
      return exclusive(async () => {
        if (!Number.isInteger(order.orderId) || order.orderId < 1 || !/^\d{10,15}$/.test(order.phone)) return false;
        let phoneSaved = false;
        try {
          phoneSaved = await phones.write(phoneKey(ownerId, order.orderId), order.phone);
        } catch {
          phoneSaved = false;
        }
        if (!phoneSaved) return false;

        const current = await readList(ownerId);
        const existing = current.find((o) => o.orderId === order.orderId);
        const entry: RememberedOrder = {
          orderId: order.orderId,
          total: Number.isFinite(order.total) && order.total >= 0 ? order.total : (existing?.total ?? 0),
          paymentMethod: order.paymentMethod || existing?.paymentMethod || '',
          savedAt: existing?.savedAt ?? now(),
        };
        const merged = [entry, ...current.filter((o) => o.orderId !== order.orderId)].sort((a, b) => b.savedAt - a.savedAt || b.orderId - a.orderId);
        const kept = merged.slice(0, MAX_REMEMBERED);
        for (const dropped of merged.slice(MAX_REMEMBERED)) {
          try {
            await phones.remove(phoneKey(ownerId, dropped.orderId));
          } catch {
            /* nothing to remove */
          }
        }
        try {
          return await lists.write(listKey(ownerId), serializeList(ownerId, kept));
        } catch {
          return false;
        }
      });
    },

    /** The phone for one of this customer's orders, or null (not remembered, or unreadable). */
    async phoneFor(ownerId: number, orderId: number): Promise<string | null> {
      try {
        const phone = await phones.read(phoneKey(ownerId, orderId));
        return phone && /^\d{10,15}$/.test(phone) ? phone : null;
      } catch {
        return null;
      }
    },

    /** Forget one order and its phone. */
    forget(ownerId: number, orderId: number): Promise<void> {
      return exclusive(async () => {
        try {
          await phones.remove(phoneKey(ownerId, orderId));
        } catch {
          /* nothing to remove */
        }
        const rest = (await readList(ownerId)).filter((o) => o.orderId !== orderId);
        try {
          await lists.write(listKey(ownerId), serializeList(ownerId, rest));
        } catch {
          /* kept as it was */
        }
      });
    },
  };
}

export type OrderHistory = ReturnType<typeof createOrderHistory>;
