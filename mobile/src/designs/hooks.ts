import { useCallback, useEffect, useRef, useState } from 'react';

import { api } from '../api';
import { describeLoadError } from '../products';
import { useAuth } from '../auth';
import { deleteDesign, listDesigns, updateDesign, type DesignSummary } from './api';

export interface DesignsState {
  status: 'loading' | 'ready' | 'error';
  designs: DesignSummary[];
  error: string | null;
  refreshing: boolean;
}

export type ActionResult = { ok: true } | { ok: false; message: string };

/**
 * The signed-in customer's saved designs, read from the server each time (nothing is stored on the
 * phone). Another customer, or signing out, empties the list at once, and an answer that arrives for
 * a previous customer or an older request is ignored. One change per design at a time.
 */
export function useDesigns() {
  const { customer } = useAuth();
  const ownerId = customer?.id ?? null;
  const [state, setState] = useState<DesignsState>({ status: 'loading', designs: [], error: null, refreshing: false });
  const [busy, setBusy] = useState<ReadonlySet<number>>(new Set());
  const latest = useRef(0);
  const working = useRef(new Set<number>());
  const ownerRef = useRef<number | null>(ownerId);
  ownerRef.current = ownerId;

  const load = useCallback(
    async (pull = false) => {
      const mine = ++latest.current;
      if (ownerId === null) return setState({ status: 'ready', designs: [], error: null, refreshing: false });
      setState((s) => ({ ...s, status: s.designs.length ? 'ready' : 'loading', error: null, refreshing: pull }));
      try {
        const designs = await listDesigns(api);
        if (mine !== latest.current) return;
        setState({ status: 'ready', designs, error: null, refreshing: false });
      } catch (e) {
        if (mine !== latest.current) return;
        const message = describeLoadError(e);
        // A failed refresh keeps what is on screen; only an empty list becomes an error.
        setState((s) => (s.designs.length ? { ...s, status: 'ready', error: message, refreshing: false } : { status: 'error', designs: [], error: message, refreshing: false }));
      }
    },
    [ownerId],
  );

  useEffect(() => {
    setState({ status: 'loading', designs: [], error: null, refreshing: false }); // another customer: never show the previous one's
    working.current = new Set();
    setBusy(new Set());
    void load();
    return () => {
      latest.current++;
    };
  }, [load]);

  const run = useCallback(
    async (id: number, job: (stillCurrent: () => boolean) => Promise<void>): Promise<ActionResult> => {
      if (working.current.has(id)) return { ok: false, message: 'Still working on this design.' };
      const owner = ownerRef.current;
      working.current.add(id);
      setBusy(new Set(working.current));
      try {
        await job(() => owner === ownerRef.current);
        return { ok: true };
      } catch (e) {
        return { ok: false, message: describeLoadError(e) };
      } finally {
        working.current.delete(id);
        setBusy(new Set(working.current));
      }
    },
    [],
  );

  const rename = useCallback(
    (id: number, name: string) =>
      run(id, async (stillCurrent) => {
        const updated = await updateDesign(api, id, { name });
        if (stillCurrent()) setState((s) => ({ ...s, designs: s.designs.map((d) => (d.id === id ? { ...d, name: updated.name, updatedAt: updated.updatedAt } : d)) }));
      }),
    [run],
  );

  const remove = useCallback(
    (id: number) =>
      run(id, async (stillCurrent) => {
        await deleteDesign(api, id);
        if (stillCurrent()) setState((s) => ({ ...s, designs: s.designs.filter((d) => d.id !== id) }));
      }),
    [run],
  );

  return { ...state, busy, refresh: () => load(true), retry: () => load(false), rename, remove };
}
