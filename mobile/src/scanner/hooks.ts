import { useEffect, useSyncExternalStore } from 'react';

import { useAuth } from '../auth';
import { scanSession } from './store';
import type { ScanSessionState } from './session';

/** The scan being worked on, for the signed-in customer only. */
export function useScanSession(): ScanSessionState {
  const { customer } = useAuth();
  const ownerId = customer?.id ?? null;
  const state = useSyncExternalStore(scanSession.subscribe, scanSession.getState, scanSession.getState);
  useEffect(() => {
    scanSession.setOwner(ownerId);
  }, [ownerId]);
  // Until the effect has run for a new customer, show nothing of the previous one's.
  return state.ownerId === ownerId ? state : { ownerId, picked: null, result: null, resultImageUri: null, choices: null };
}
