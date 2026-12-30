/**
 * Floor-plan maths for placing furniture: a direct port of the website's
 * frontend/assets/js/utils/layoutGeometry.js, so a piece is allowed or refused here
 * for the same reasons as on the website. Rotation is handled throughout: a turned
 * piece is checked by its real turned footprint. Pure.
 */
import type { EditorState, Opening, Placement, Room, RoomObject, Zone } from './types';

const EPS = 1e-6;

export interface Rect {
  x0: number;
  z0: number;
  x1: number;
  z1: number;
}

export interface At {
  x: number;
  z: number;
  rotation_deg: number;
}

/** Pieces whose back belongs against a wall (as backend layout_service.WALL_BACKED). */
export const WALL_BACKED: ReadonlySet<string> = new Set([
  'beds', 'wardrobes', 'chest_of_drawers', 'tv_stands', 'sideboards', 'credenzas',
  'desks', 'bookshelves', 'kitchen_sets', 'bars', 'consoles', 'shoe_cabinets', 'dressing_tables',
]);
/** A wall piece's back may stand at most this far from the wall, metres. */
export const WALL_SNAP_M = 0.2;
/** Grid step when searching for a free spot, metres. */
export const SEARCH_STEP_M = 0.1;
const QUARTER_TOL_DEG = 0.5;

export const clamp = (v: number, lo: number, hi: number): number => Math.min(hi, Math.max(lo, v));
export const round3 = (v: number): number => Math.round(v * 1000) / 1000;

/** Distance from a piece's back to the wall behind it (rotation 0 faces +z). */
export function backGap(rect: Rect, rotationDeg: number, room: Room): number {
  const r = ((((Math.round(rotationDeg / 90) % 4) + 4) % 4) * 90);
  if (r === 0) return rect.z0;
  if (r === 180) return room.length - rect.z1;
  if (r === 90) return rect.x0;
  return room.width - rect.x1;
}

/** Whole degrees in [0, 360): the form a placement's rotation_deg is stored in. */
export const normalizeDeg = (deg: number): number => ((Math.round(Number(deg) || 0) % 360) + 360) % 360;
export const isQuarterTurn = (deg: number): boolean => normalizeDeg(deg) % 90 === 0;

type Sized = Pick<Placement, 'width_m' | 'depth_m' | 'rotation_deg'>;

/** (size along x, size along z) of a piece once turned. */
export function footprintSize(p: Pick<Placement, 'width_m' | 'depth_m'>, rotationDeg: number): [number, number] {
  const deg = Number(rotationDeg) || 0;
  const nearest = Math.round(deg / 90) * 90;
  if (Math.abs(deg - nearest) <= QUARTER_TOL_DEG) {
    const quarter = (((nearest / 90) % 4) + 4) % 4;
    return quarter % 2 === 0 ? [p.width_m, p.depth_m] : [p.depth_m, p.width_m];
  }
  // Any other angle: the box around the turned rectangle.
  const a = (deg * Math.PI) / 180;
  const c = Math.abs(Math.cos(a)), s = Math.abs(Math.sin(a));
  return [p.width_m * c + p.depth_m * s, p.width_m * s + p.depth_m * c];
}

/** Floor rectangle a placement covers when standing at `at`. */
export function footprint(p: Sized, at: Partial<At> & { x: number; z: number } = p as unknown as At): Rect {
  const [fx, fz] = footprintSize(p, at.rotation_deg ?? p.rotation_deg);
  return { x0: at.x - fx / 2, z0: at.z - fz / 2, x1: at.x + fx / 2, z1: at.z + fz / 2 };
}

export const zoneRect = (z: Pick<Zone, 'x' | 'z' | 'width_m' | 'depth_m'>): Rect => ({ x0: z.x, z0: z.z, x1: z.x + z.width_m, z1: z.z + z.depth_m });

/** Interiors intersect; touching edges do not count. */
export function overlaps(a: Rect, b: Rect): boolean {
  return a.x0 < b.x1 - EPS && b.x0 < a.x1 - EPS && a.z0 < b.z1 - EPS && b.z0 < a.z1 - EPS;
}

export function inside(inner: Rect, outer: Rect): boolean {
  return inner.x0 >= outer.x0 - EPS && inner.z0 >= outer.z0 - EPS && inner.x1 <= outer.x1 + EPS && inner.z1 <= outer.z1 + EPS;
}

export const roomRect = (room: Room): Rect => ({ x0: 0, z0: 0, x1: room.width, z1: room.length });

/** Floor kept clear in front of a door and of a window, and the least a door sweeps. */
export const DOOR_CLEAR_M = 0.9;
export const WINDOW_DEPTH_M = 0.6;

/** Floor each door sweeps as it opens. */
export function doorSwings(openings: readonly Opening[] = [], room: Room): Rect[] {
  const out: Rect[] = [];
  for (const op of openings) {
    if (op.type !== 'door') continue;
    const a0 = op.x, a1 = op.x + op.w, s = Math.max(op.w, DOOR_CLEAR_M);
    if (op.wall === 'back') out.push({ x0: a0, z0: 0, x1: a1, z1: Math.min(s, room.length) });
    else if (op.wall === 'left') out.push({ x0: 0, z0: a0, x1: Math.min(s, room.width), z1: a1 });
    else if (op.wall === 'right') out.push({ x0: Math.max(room.width - s, 0), z0: a0, x1: room.width, z1: a1 });
  }
  return out;
}

/** Floor in front of each window, where nothing may stand. */
export function windowStrips(openings: readonly Opening[] = [], room: Room): Rect[] {
  const out: Rect[] = [];
  for (const op of openings) {
    if (op.type !== 'window') continue;
    const a0 = op.x, a1 = op.x + op.w, s = WINDOW_DEPTH_M;
    if (op.wall === 'back') out.push({ x0: a0, z0: 0, x1: a1, z1: s });
    else if (op.wall === 'left') out.push({ x0: 0, z0: a0, x1: s, z1: a1 });
    else if (op.wall === 'right') out.push({ x0: room.width - s, z0: a0, x1: room.width, z1: a1 });
  }
  return out;
}

type PlacedObstacle = RoomObject & { x: number; z: number; width_m: number; depth_m: number };
const isBlocking = (ob: RoomObject | null | undefined): ob is PlacedObstacle =>
  !!ob && ob.blocks && ob.x != null && ob.z != null && (ob.width_m ?? 0) > 0 && (ob.depth_m ?? 0) > 0;

/** An existing object's floor footprint, and that footprint plus its walking space. */
export function obstacleRects(ob: PlacedObstacle): { body: Rect; clear: Rect } {
  const body = { x0: ob.x, z0: ob.z, x1: ob.x + ob.width_m, z1: ob.z + ob.depth_m };
  const c = Math.max(0, ob.clearance_m || 0);
  return { body, clear: { x0: body.x0 - c, z0: body.z0 - c, x1: body.x1 + c, z1: body.z1 + c } };
}

export type Check = { ok: true } | { ok: false; reason: string };

/** The zone whose rectangle wholly contains `rect`, or null. */
const ZONE_SLACK_M = 0.002;
export function zoneContaining(state: Pick<EditorState, 'zones'>, rect: Rect): Zone | null {
  return (
    state.zones.find((z) => {
      const r = zoneRect(z);
      return inside(rect, { x0: r.x0 - ZONE_SLACK_M, z0: r.z0 - ZONE_SLACK_M, x1: r.x1 + ZONE_SLACK_M, z1: r.z1 + ZONE_SLACK_M });
    }) ?? null
  );
}

/** Can `placement` stand at `at`? Same rules as the website, in the same order. */
export function checkPlacement(state: EditorState, placement: Placement, at: At = placement, { free = false } = {}): Check {
  const rect = footprint(placement, at);
  if (!inside(rect, roomRect(state.room))) return { ok: false, reason: 'It would go through a wall.' };
  if (!free && placement.zone_id && state.zones.length && !zoneContaining(state, rect)) {
    return { ok: false, reason: 'It would leave the empty spaces. Move it inside a zone first.' };
  }
  for (const other of state.placements) {
    if (other.placement_id === placement.placement_id) continue;
    if (overlaps(rect, footprint(other))) return { ok: false, reason: `It would overlap the ${other.name}.` };
  }
  for (const swing of doorSwings(state.openings, state.room)) {
    if (overlaps(rect, swing)) return { ok: false, reason: 'It would block a door.' };
  }
  for (const strip of windowStrips(state.openings, state.room)) {
    if (overlaps(rect, strip)) return { ok: false, reason: 'It would stand in front of a window.' };
  }
  for (const ob of state.obstacles) {
    if (!isBlocking(ob)) continue;
    const { body, clear } = obstacleRects(ob);
    const name = String(ob.label || 'object');
    if (overlaps(rect, body)) return { ok: false, reason: `It would overlap the existing ${name}.` };
    if (overlaps(rect, clear)) return { ok: false, reason: `It is too close to the existing ${name}; keep ${Math.round((ob.clearance_m || 0) * 100)} cm of walking space.` };
  }
  return { ok: true };
}

/** The zone a piece belongs to once placed by hand at `at`: the zone that wholly contains it, or null. */
export const zoneAfterMove = (state: EditorState, placement: Placement, at: At): string | null => zoneContaining(state, footprint(placement, at))?.id ?? null;

/** Centre clamped so the footprint stays inside the room. */
export function clampToRoom(placement: Pick<Placement, 'width_m' | 'depth_m' | 'rotation_deg'>, at: At, room: Room): At {
  const [fx, fz] = footprintSize(placement, at.rotation_deg ?? placement.rotation_deg);
  return {
    ...at,
    x: clamp(at.x, fx / 2, Math.max(fx / 2, room.width - fx / 2)),
    z: clamp(at.z, fz / 2, Math.max(fz / 2, room.length - fz / 2)),
  };
}

/** Pieces no longer valid where they stand. */
export function placementConflicts(state: EditorState): { placement_id: string; reason: string }[] {
  const out: { placement_id: string; reason: string }[] = [];
  for (const p of state.placements) {
    if (p.zone_id && !state.zones.some((z) => z.id === p.zone_id) && !zoneContaining(state, footprint(p))) {
      out.push({ placement_id: p.placement_id, reason: `Its space (${p.zone_id}) was removed.` });
      continue;
    }
    const check = checkPlacement(state, p);
    if (!check.ok) out.push({ placement_id: p.placement_id, reason: check.reason });
  }
  return out;
}

function steps(lo: number, hi: number): number[] {
  if (hi < lo - EPS) return [];
  const out: number[] = [];
  for (let v = lo; v < hi - EPS; v += SEARCH_STEP_M) out.push(v);
  out.push(hi);
  return out;
}

function searchSpot(state: EditorState, product: Placement, zone: Zone | null, againstWall: boolean): At | null {
  const probe: Placement = { ...product, placement_id: '__probe__' };
  const areas: Rect[] = [];
  if (zone) areas.push(zoneRect(zone));
  areas.push(roomRect(state.room));
  for (const area of areas) {
    const cx = (area.x0 + area.x1) / 2, cz = (area.z0 + area.z1) / 2;
    const spots: (At & { d: number })[] = [];
    for (const rotation_deg of againstWall ? [0, 90, 180, 270] : [0, 90]) {
      const [fx, fz] = footprintSize(product, rotation_deg);
      for (const x of steps(area.x0 + fx / 2, area.x1 - fx / 2)) {
        for (const z of steps(area.z0 + fz / 2, area.z1 - fz / 2)) {
          let gap = 0;
          if (againstWall) {
            const rect = { x0: x - fx / 2, z0: z - fz / 2, x1: x + fx / 2, z1: z + fz / 2 };
            gap = backGap(rect, rotation_deg, state.room);
            if (gap > WALL_SNAP_M + EPS) continue;
          }
          // Flush against the wall first, then as central as possible.
          spots.push({ x, z, rotation_deg, d: gap * 10 + Math.abs(x - cx) + Math.abs(z - cz) });
        }
      }
    }
    spots.sort((a, b) => a.d - b.d || a.rotation_deg - b.rotation_deg || a.x - b.x || a.z - b.z);
    for (const s of spots) {
      if (checkPlacement(state, probe, s).ok) return { x: round3(s.x), z: round3(s.z), rotation_deg: s.rotation_deg };
    }
  }
  return null;
}

/** First free spot for `product`, searching `zone` first and then the whole room, centre-out. */
export function findFreeSpot(state: EditorState, product: Placement, zone: Zone | null = null): At | null {
  const passes = WALL_BACKED.has(product.subcategory) ? [true, false] : [false];
  for (const againstWall of passes) {
    const spot = searchSpot(state, product, zone, againstWall);
    if (spot) return spot;
  }
  return null;
}
