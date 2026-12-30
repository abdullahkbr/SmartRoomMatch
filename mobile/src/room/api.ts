/**
 * The 3D room through the backend's existing routes (backend/app/api/room3d.py and layout.py):
 *
 *   GET  /api/room3d/suggest/{upload_id}?unit&width&height&length -> suggested back-wall corners
 *   POST /api/room3d                  -> the built room (textures, openings, zones, objects)
 *   POST /api/layout/auto             -> furniture the server arranged in the empty zones
 *   POST /api/layout/{upload_id}      body { layout }  -> save the editor's state for this scan
 *   GET  /api/layout/{upload_id}      -> { upload_id, layout }, or 404 when nothing was saved
 *
 * Only fields the website also reads are read here; nothing is invented.
 */
import { isApiError } from '../api/errors';
import { routes } from '../api/routes';
import type { BuiltRoom, CornerSuggestion, EditorState, Opening, Placement, RoomObject, SavedLayout, Zone, ZoneSource } from './types';
import type { Room } from './types';

type Json = Record<string, unknown>;
const isObject = (v: unknown): v is Json => typeof v === 'object' && v !== null && !Array.isArray(v);
const num = (v: unknown): number | null => (typeof v === 'number' && Number.isFinite(v) ? v : null);
const str = (v: unknown): string => (typeof v === 'string' ? v : '');
const ZONE_SOURCES: readonly string[] = ['auto', 'assumed', 'manual'];

export interface RoomApi {
  get<T>(path: string, options?: { auth?: boolean; query?: Record<string, string | number | boolean | null | undefined>; timeoutMs?: number }): Promise<T>;
  post<T>(path: string, body?: unknown, options?: { auth?: boolean; timeoutMs?: number }): Promise<T>;
}

/** Building textures on the server takes a while, so these are given longer than an ordinary request. */
const BUILD_TIMEOUT_MS = 120_000;

const corners = (v: unknown): number[][] | null =>
  Array.isArray(v) && v.length === 4 && v.every((c) => Array.isArray(c) && c.length === 2 && c.every((n) => num(n) !== null)) ? (v as number[][]) : null;

export function parseSuggestion(raw: unknown): CornerSuggestion | null {
  if (!isObject(raw)) return null;
  const c = corners(raw.corners);
  const vp = Array.isArray(raw.vanishing_point) && raw.vanishing_point.length === 2 && raw.vanishing_point.every((n) => num(n) !== null) ? (raw.vanishing_point as number[]) : null;
  if (!c || !vp) return null;
  return {
    corners: c,
    vanishingPoint: vp,
    imageUrl: str(raw.image_url),
    cornerSource: str(raw.corner_source) || 'default',
    cornerConfidence: num(raw.corner_confidence) ?? 0,
    needsReview: raw.needs_review === true,
    reviewReasons: Array.isArray(raw.review_reasons) ? raw.review_reasons.filter((r): r is string => typeof r === 'string' && r !== '') : [],
  };
}

function parseOpening(raw: unknown): Opening | null {
  if (!isObject(raw)) return null;
  const x = num(raw.x), y = num(raw.y), w = num(raw.w), h = num(raw.h);
  if ((raw.type !== 'door' && raw.type !== 'window') || (raw.wall !== 'back' && raw.wall !== 'left' && raw.wall !== 'right')) return null;
  if (x === null || w === null || h === null || w <= 0 || h <= 0) return null;
  return { type: raw.type, wall: raw.wall, x, y: y ?? 0, w, h };
}

export function parseZone(raw: unknown): Zone | null {
  if (!isObject(raw)) return null;
  const x = num(raw.x), z = num(raw.z), w = num(raw.width_m), d = num(raw.depth_m);
  if (!str(raw.id) || x === null || z === null || w === null || d === null || w <= 0 || d <= 0) return null;
  return { ...raw, id: str(raw.id), x, z, width_m: w, depth_m: d, source: (ZONE_SOURCES.includes(str(raw.source)) ? raw.source : 'auto') as ZoneSource };
}

function parseObject(raw: unknown): RoomObject | null {
  if (!isObject(raw) || !str(raw.id)) return null;
  return {
    id: str(raw.id),
    label: str(raw.label),
    kind: str(raw.kind),
    blocks: raw.blocks === true,
    x: num(raw.x),
    z: num(raw.z),
    width_m: num(raw.width_m),
    depth_m: num(raw.depth_m),
    clearance_m: Math.max(0, Math.min(1.5, num(raw.clearance_m) ?? 0)),
  };
}

export function parseBuiltRoom(raw: unknown, usedCorners: number[][]): BuiltRoom | null {
  if (!isObject(raw) || !isObject(raw.dimensions_m) || !isObject(raw.textures)) return null;
  const width = num(raw.dimensions_m.width), length = num(raw.dimensions_m.length), height = num(raw.dimensions_m.height);
  if (width === null || length === null || height === null || width <= 0 || length <= 0 || height <= 0) return null;
  const t = raw.textures;
  const path = (k: string) => (str(t[k]) ? str(t[k]) : undefined);
  const list = <T>(v: unknown, f: (x: unknown) => T | null): T[] => (Array.isArray(v) ? v.map(f).filter((x): x is T => x !== null) : []);
  return {
    dimensions: { width, length, height },
    textures: { floor: path('floor'), back: path('back'), left: path('left'), right: path('right'), ceiling: path('ceiling'), fallbackWallColor: str(t.fallback_wall_color) || '#d8d2c8' },
    openings: list(raw.openings, parseOpening),
    zones: list(raw.zones, parseZone),
    objects: list(raw.objects, parseObject),
    warnings: Array.isArray(raw.warnings) ? raw.warnings.filter((w): w is string => typeof w === 'string' && w !== '') : [],
    corners: usedCorners,
  };
}

export async function suggestCorners(api: RoomApi, uploadId: string, size: { unit: string; width: number; length: number; height: number }): Promise<CornerSuggestion> {
  const raw = await api.get<unknown>(routes.room3dSuggest(uploadId), {
    auth: false,
    query: { unit: size.unit, width: size.width, length: size.length, height: size.height },
    timeoutMs: BUILD_TIMEOUT_MS,
  });
  const s = parseSuggestion(raw);
  if (!s) throw new Error('The server sent room corners the app could not read.');
  return s;
}

export async function buildRoom(
  api: RoomApi,
  body: { uploadId: string; unit: 'ft' | 'm'; width: number; length: number; height: number; corners: number[][]; vanishingPoint?: number[]; cornerSource: string },
): Promise<BuiltRoom> {
  const raw = await api.post<unknown>(
    routes.room3d,
    { upload_id: body.uploadId, unit: body.unit, width: body.width, length: body.length, height: body.height, back_wall_corners: body.corners, ...(body.vanishingPoint ? { vanishing_point: body.vanishingPoint } : {}), corner_source: body.cornerSource },
    { auth: false, timeoutMs: BUILD_TIMEOUT_MS },
  );
  const room = parseBuiltRoom(raw, body.corners);
  if (!room) throw new Error('The server sent a 3D room the app could not read.');
  return room;
}

// ── Auto layout ──────────────────────────────────────────────────────────────

/** Zone fields the layout endpoints accept (they reject unknown shapes). */
export const zonePayload = (zones: readonly Zone[]) => zones.map(({ id, x, z, width_m, depth_m, source }) => ({ id, x, z, width_m, depth_m, source: ZONE_SOURCES.includes(source) ? source : 'auto' }));

/** Fields the layout endpoints accept for an existing object that blocks the floor. */
export const obstaclePayload = (objects: readonly RoomObject[]) =>
  objects
    .filter((o) => o.blocks && o.x != null && o.z != null && (o.width_m ?? 0) > 0 && (o.depth_m ?? 0) > 0)
    .map((o) => ({ id: o.id, label: o.label, x: o.x, z: o.z, width_m: o.width_m, depth_m: o.depth_m, clearance_m: Math.max(0, Math.min(1.5, o.clearance_m || 0)) }));

function parsePlacement(raw: unknown): Placement | null {
  if (!isObject(raw)) return null;
  const x = num(raw.x), z = num(raw.z), w = num(raw.width_m), d = num(raw.depth_m), h = num(raw.height_m), id = num(raw.product_id);
  if (!str(raw.placement_id) || id === null || x === null || z === null || w === null || d === null || h === null || w <= 0 || d <= 0 || h <= 0) return null;
  return {
    placement_id: str(raw.placement_id),
    product_id: id,
    name: str(raw.name),
    category: str(raw.category),
    subcategory: str(raw.subcategory),
    price: num(raw.price) ?? 0,
    zone_id: str(raw.zone_id) || null,
    x,
    z,
    rotation_deg: Math.round(num(raw.rotation_deg) ?? 0),
    width_m: w,
    depth_m: d,
    height_m: h,
    model_url: str(raw.model_url) || null,
    image_url: str(raw.image_url) || null,
    dims_source: str(raw.dims_source) || null,
    origin: typeof raw.origin === 'string' ? raw.origin : undefined,
  };
}

export interface AutoLayoutResult {
  placements: Placement[];
  unfilledZones: string[];
  zoneReasons: Record<string, string>;
}

/** Ask the server to arrange furniture in the empty zones (the same request the website's "Auto-arrange" sends). */
export async function autoLayout(api: RoomApi, uploadId: string, state: EditorState, category: string | null, color: string | null = null): Promise<AutoLayoutResult> {
  const raw = await api.post<unknown>(
    routes.layoutAuto,
    {
      upload_id: uploadId,
      room: state.room,
      zones: zonePayload(state.zones),
      openings: state.openings,
      obstacles: obstaclePayload(state.obstacles),
      category: category || undefined,
      color: color || undefined,
      mode: 'groups',
    },
    { auth: false, timeoutMs: BUILD_TIMEOUT_MS },
  );
  if (!isObject(raw) || !Array.isArray(raw.placements)) throw new Error('The server sent a layout the app could not read.');
  const reasons: Record<string, string> = {};
  if (isObject(raw.zone_reasons)) for (const [k, v] of Object.entries(raw.zone_reasons)) if (typeof v === 'string') reasons[k] = v;
  return {
    placements: raw.placements.map(parsePlacement).filter((p): p is Placement => p !== null).map((p) => ({ ...p, origin: 'suggested' })),
    unfilledZones: Array.isArray(raw.unfilled_zones) ? raw.unfilled_zones.filter((z): z is string => typeof z === 'string') : [],
    zoneReasons: reasons,
  };
}

// ── Saving and loading ───────────────────────────────────────────────────────

/** What the website saves for a scan: the editor's state, the corners the room was built from, and the colour chosen. */
export function layoutPayload(state: EditorState, built: BuiltRoom, color: string | null = null): SavedLayout {
  return { room: state.room, zones: state.zones, placements: state.placements, corners: built.corners, color };
}

export async function saveLayout(api: RoomApi, uploadId: string, layout: SavedLayout): Promise<void> {
  await api.post<unknown>(routes.layoutSaved(uploadId), { layout }, { auth: false });
}

/** A saved layout (the scan's, or an account design's) from the server's JSON, or null when it has no usable room size. */
export function parseLayout(raw: unknown): SavedLayout | null {
  if (!isObject(raw)) return null;
  const r = isObject(raw.room) ? raw.room : null;
  const room: Room | null = r && num(r.width) && num(r.length) && num(r.height) ? { width: num(r.width)!, length: num(r.length)!, height: num(r.height)! } : null;
  if (!room) return null;
  return {
    room,
    zones: Array.isArray(raw.zones) ? raw.zones.map(parseZone).filter((z): z is Zone => z !== null) : [],
    placements: Array.isArray(raw.placements) ? raw.placements.map(parsePlacement).filter((p): p is Placement => p !== null) : [],
    corners: corners(raw.corners),
    color: typeof raw.color === 'string' && raw.color ? raw.color : null,
  };
}

/** The layout saved for this scan, or null when there is none or it cannot be read. */
export async function loadLayout(api: RoomApi, uploadId: string): Promise<{ layout: SavedLayout | null; failed: boolean }> {
  try {
    const raw = await api.get<unknown>(routes.layoutSaved(uploadId), { auth: false });
    if (!isObject(raw) || !isObject(raw.layout)) return { layout: null, failed: false };
    return { layout: parseLayout(raw.layout), failed: false };
  } catch (e) {
    // 404: nothing saved yet. Anything else: the save could not be read.
    return { layout: null, failed: !(isApiError(e) && e.status === 404) };
  }
}

const near = (a: number, b: number, tol: number) => Math.abs(a - b) <= tol;

/** A saved layout belongs to this room only when the size and the corners it was built from match. */
export function layoutMatches(saved: SavedLayout, room: Room, usedCorners: number[][]): boolean {
  if (!near(saved.room.width, room.width, 0.01) || !near(saved.room.length, room.length, 0.01) || !near(saved.room.height, room.height, 0.01)) return false;
  if (!saved.corners) return false;
  return saved.corners.every((c, i) => near(c[0], usedCorners[i][0], 1) && near(c[1], usedCorners[i][1], 1));
}

/** Pieces from a saved layout, as long as they are still a valid record (a size, a position). */
export const restorePlacements = (saved: SavedLayout): Placement[] => saved.placements.filter((p) => p.width_m > 0 && p.depth_m > 0 && p.height_m > 0);
