/**
 * The scan being worked on, kept in memory only (never written to storage, never
 * put in navigation parameters), for one signed-in customer at a time:
 *  - `picked`: the photo chosen or taken, waiting to be analysed;
 *  - `result`: the analysis that came back for it.
 * A new photo or a new scan replaces the old one, so an old result cannot show
 * beside a new photo; another customer or a sign-out clears everything.
 */
import type { PickedImage } from './image';
import type { ScanResult } from './analysis';

/** What the customer chose for this scan, kept so the 3D room starts from the same choices. */
export interface ScanChoices {
  category: string | null;
  color: string | null;
  /** The size as typed (text), and its unit, when the customer gave one. */
  roomSize: { unit: 'ft' | 'm'; width: string; length: string; height: string } | null;
}

export interface ScanSessionState {
  ownerId: number | null;
  picked: PickedImage | null;
  result: ScanResult | null;
  /** The photo that `result` was made from (the phone's own copy, for showing it beside the analysis). */
  resultImageUri: string | null;
  choices: ScanChoices | null;
}

const EMPTY: ScanSessionState = { ownerId: null, picked: null, result: null, resultImageUri: null, choices: null };

export function createScanSession() {
  let state: ScanSessionState = EMPTY;
  const listeners = new Set<() => void>();
  const set = (next: ScanSessionState) => {
    state = next;
    listeners.forEach((l) => l());
  };

  return {
    getState: (): ScanSessionState => state,
    subscribe(listener: () => void): () => void {
      listeners.add(listener);
      return () => listeners.delete(listener);
    },
    /** Follow the sign-in: anything kept for a different customer (or nobody) is dropped. */
    setOwner(ownerId: number | null): void {
      if (state.ownerId !== ownerId) set({ ...EMPTY, ownerId });
    },
    /** A new photo: the previous photo and result are gone. */
    pick(ownerId: number, picked: PickedImage): void {
      set({ ownerId, picked, result: null, resultImageUri: null, choices: null });
    },
    /** The analysis for the photo that was sent. */
    finish(ownerId: number, result: ScanResult, imageUri: string, choices: ScanChoices | null = null): void {
      if (state.ownerId !== ownerId) return; // someone else is signed in by now
      set({ ...state, result, resultImageUri: imageUri, choices });
    },
    /** Back to "no photo". */
    clear(): void {
      set({ ...EMPTY, ownerId: state.ownerId });
    },
  };
}

export type ScanSession = ReturnType<typeof createScanSession>;
