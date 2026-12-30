import { useCallback, useEffect, useRef, useState } from 'react';

import { api } from '../api';
import { useAuth } from '../auth';
import type { RememberedOrder } from './history';
import { orderHistory } from './store';
import type { LookupResult, OrdersApi } from './tracking';

/** The signed-in customer's remembered orders (undefined while they load), and a way to read them again. */
export function useOrderHistory(): { orders: RememberedOrder[] | undefined; reload: () => Promise<void> } {
  const { customer } = useAuth();
  const ownerId = customer?.id ?? null;
  const [orders, setOrders] = useState<RememberedOrder[] | undefined>(undefined);

  const reload = useCallback(async () => {
    if (ownerId === null) return setOrders([]);
    setOrders(await orderHistory.list(ownerId));
  }, [ownerId]);

  useEffect(() => {
    setOrders(undefined); // another customer: never show the previous one's
    void reload();
  }, [reload]);

  return { orders, reload };
}

export type OrderResource<T> =
  | { status: 'loading' }
  /** This phone has no saved number for the order (not one of this customer's remembered orders). */
  | { status: 'unknown' }
  | { status: 'done'; result: LookupResult<T> };

/**
 * Loads one remembered order through `fetcher`. The phone is read from secure storage
 * here, at the moment of the request: it never travels through navigation.
 */
export function useOrderResource<T>(orderId: number, fetcher: (api: OrdersApi, orderId: number, phone: string) => Promise<LookupResult<T>>): { state: OrderResource<T>; reload: () => void } {
  const { customer } = useAuth();
  const ownerId = customer?.id ?? null;
  const [state, setState] = useState<OrderResource<T>>({ status: 'loading' });
  const [attempt, setAttempt] = useState(0);
  const latest = useRef(fetcher);
  latest.current = fetcher;

  useEffect(() => {
    let live = true;
    setState({ status: 'loading' });
    void (async () => {
      const phone = ownerId === null ? null : await orderHistory.phoneFor(ownerId, orderId);
      if (!live) return;
      if (!phone) return setState({ status: 'unknown' });
      const result = await latest.current(api, orderId, phone);
      if (live) setState({ status: 'done', result });
    })();
    return () => {
      live = false;
    };
  }, [ownerId, orderId, attempt]);

  return { state, reload: () => setAttempt((n) => n + 1) };
}
