import { useCallback, useEffect, useRef, useState } from 'react';

import { api, isApiError, routes } from '../api';
import { config } from '../config';
import type { HealthResponse } from '../types/api';

export type BackendStatus =
  | { state: 'unconfigured'; problems: readonly string[] }
  | { state: 'checking' }
  | { state: 'online' }
  | { state: 'offline'; message: string };

/**
 * Whether the app can reach the backend at the configured address (GET /health).
 * A connectivity check only: it reads nothing and changes nothing.
 */
export function useBackendStatus(): { status: BackendStatus; recheck: () => void } {
  const [status, setStatus] = useState<BackendStatus>(
    config.isConfigured ? { state: 'checking' } : { state: 'unconfigured', problems: config.problems },
  );
  const run = useRef(0);

  const check = useCallback(async () => {
    if (!config.isConfigured) return;
    const mine = ++run.current;
    setStatus({ state: 'checking' });
    try {
      const res = await api.get<HealthResponse>(routes.health, { auth: false, timeoutMs: 6000 });
      if (mine !== run.current) return;
      setStatus(res?.status === 'healthy' ? { state: 'online' } : { state: 'offline', message: 'The server answered, but not as expected.' });
    } catch (err) {
      if (mine !== run.current) return;
      setStatus({ state: 'offline', message: isApiError(err) ? err.message : 'Could not reach the server.' });
    }
  }, []);

  useEffect(() => {
    void check();
    return () => {
      run.current++; // ignore a late answer after the screen is gone
    };
  }, [check]);

  return { status, recheck: () => void check() };
}
