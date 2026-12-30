import { useCallback, useEffect, useState } from 'react';

import { useAuth } from '../auth';
import type { PendingPayment } from './pending';
import { pendingStore } from './store';

/** The signed-in customer's waiting payment (undefined while it loads), and a way to read it again. */
export function usePendingPayment(): { pending: PendingPayment | null | undefined; reload: () => Promise<void> } {
  const { customer } = useAuth();
  const ownerId = customer?.id ?? null;
  const [pending, setPending] = useState<PendingPayment | null | undefined>(undefined);

  const reload = useCallback(async () => {
    if (ownerId === null) return setPending(null);
    setPending(await pendingStore.load(ownerId));
  }, [ownerId]);

  useEffect(() => {
    setPending(undefined); // another customer: never show the previous one's
    void reload();
  }, [reload]);

  return { pending, reload };
}
