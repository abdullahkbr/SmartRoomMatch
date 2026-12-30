/**
 * Editing the furniture in a room: pure functions from one editor state to the next,
 * following the website's layoutEditor.js (add, move, turn, remove, replace all). Every
 * change is checked with the same rules as a drag on the website; a change that is not
 * allowed returns the reason and leaves the state alone.
 */
import { checkPlacement, clampToRoom, findFreeSpot, footprint, normalizeDeg, round3, zoneAfterMove, zoneContaining, type At } from './geometry';
import type { EditorState, Placement } from './types';

/** The least a catalogue product needs to be placed: its size, in centimetres. */
export interface CatalogueProduct {
  id: number;
  name: string;
  category: string;
  subcategory: string;
  price: number;
  width_cm: number | null;
  depth_cm: number | null;
  height_cm: number | null;
  model_url: string | null;
  image_url: string;
  dims_source: string | null;
}

export type EditResult = { ok: true; state: EditorState; placementId?: string } | { ok: false; reason: string };

export const hasSize = (p: Pick<CatalogueProduct, 'width_cm' | 'depth_cm' | 'height_cm'>): boolean =>
  (p.width_cm ?? 0) > 0 && (p.depth_cm ?? 0) > 0 && (p.height_cm ?? 0) > 0;

/** A catalogue product (centimetres) as a placement (metres) at `at`. */
export function asPlacement(product: CatalogueProduct, at: At, zoneId: string | null, placementId = ''): Placement {
  return {
    placement_id: placementId,
    product_id: product.id,
    name: product.name,
    category: product.category,
    subcategory: product.subcategory,
    price: Number(product.price) || 0,
    zone_id: zoneId,
    x: round3(at.x),
    z: round3(at.z),
    rotation_deg: at.rotation_deg ?? 0,
    width_m: round3((product.width_cm ?? 0) / 100),
    depth_m: round3((product.depth_cm ?? 0) / 100),
    height_m: round3((product.height_cm ?? 0) / 100),
    model_url: product.model_url ?? null,
    image_url: product.image_url ?? null,
    dims_source: product.dims_source ?? null,
    origin: 'added',
  };
}

/** Next unused placement id: f1, f2, and so on. */
export function nextPlacementId(placements: readonly Placement[]): string {
  const used = new Set(placements.map((p) => p.placement_id));
  for (let i = 1; ; i++) if (!used.has(`f${i}`)) return `f${i}`;
}

/** Add one piece at the first free spot (the given zone first, then the whole room). Each addition is its own record. */
export function addProduct(state: EditorState, product: CatalogueProduct, zone: EditorState['zones'][number] | null = null): EditResult {
  if (!hasSize(product)) return { ok: false, reason: 'This product has no size on record.' };
  const probe = asPlacement(product, { x: 0, z: 0, rotation_deg: 0 }, null);
  const spot = findFreeSpot(state, probe, zone);
  if (!spot) return { ok: false, reason: `There is no free spot big enough for the ${product.name}.` };
  const placement = asPlacement(product, spot, zoneContaining(state, footprint(probe, spot))?.id ?? null, nextPlacementId(state.placements));
  return { ok: true, state: { ...state, placements: [...state.placements, placement] }, placementId: placement.placement_id };
}

const replaceOne = (state: EditorState, id: string, patch: Partial<Placement>): EditorState => ({
  ...state,
  placements: state.placements.map((p) => (p.placement_id === id ? { ...p, ...patch } : p)),
});

/** What a drag at `at` would do: the position kept inside the room, and whether it is allowed. */
export function previewMove(state: EditorState, id: string, at: { x: number; z: number }): { at: At; check: ReturnType<typeof checkPlacement> } | null {
  const p = state.placements.find((q) => q.placement_id === id);
  if (!p) return null;
  const clamped = clampToRoom(p, { x: at.x, z: at.z, rotation_deg: p.rotation_deg }, state.room);
  return { at: clamped, check: checkPlacement(state, p, clamped, { free: true }) };
}

/** Move a piece to `at`, after the same checks a drag gets. */
export function moveTo(state: EditorState, id: string, at: { x: number; z: number }): EditResult {
  const preview = previewMove(state, id, at);
  const p = state.placements.find((q) => q.placement_id === id);
  if (!preview || !p) return { ok: false, reason: 'That piece is not in the room.' };
  if (!preview.check.ok) return { ok: false, reason: preview.check.reason };
  return { ok: true, state: replaceOne(state, id, { x: round3(preview.at.x), z: round3(preview.at.z), zone_id: zoneAfterMove(state, p, preview.at) }) };
}

const turnedNote = (deg: number) => (deg % 90 === 0 ? '' : ' A turned piece is checked by the box around it, so it needs a little extra room.');

/**
 * Turn a piece about its own centre by `delta` degrees. Only a piece that would then poke
 * through a wall is nudged back in; every other rule is checked on the turned footprint.
 */
export function rotateBy(state: EditorState, id: string, delta: number): EditResult {
  const p = state.placements.find((q) => q.placement_id === id);
  if (!p) return { ok: false, reason: 'That piece is not in the room.' };
  const rotation_deg = normalizeDeg(p.rotation_deg + delta);
  if (rotation_deg === normalizeDeg(p.rotation_deg)) return { ok: true, state };
  const at = clampToRoom(p, { x: p.x, z: p.z, rotation_deg }, state.room);
  const check = checkPlacement(state, p, at, { free: true });
  if (!check.ok) return { ok: false, reason: `No room to turn it here. ${check.reason}${turnedNote(rotation_deg)}` };
  return { ok: true, state: replaceOne(state, id, { rotation_deg, x: round3(at.x), z: round3(at.z), zone_id: zoneAfterMove(state, p, at) }) };
}

export function removePlacement(state: EditorState, id: string): EditResult {
  if (!state.placements.some((p) => p.placement_id === id)) return { ok: false, reason: 'That piece is not in the room.' };
  return { ok: true, state: { ...state, placements: state.placements.filter((p) => p.placement_id !== id) } };
}

/** Replace every piece (auto-arrange, or a saved layout). */
export const setPlacements = (state: EditorState, placements: readonly Placement[]): EditorState => ({ ...state, placements: placements.map((p) => ({ ...p })) });

/** Whole pounds of rupees for display, e.g. "Rs 12,500" is built by the caller; this is the total of all pieces. */
export const totalPrice = (placements: readonly Placement[]): number => placements.reduce((sum, p) => sum + (Number(p.price) || 0), 0);
