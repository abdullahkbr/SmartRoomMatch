/** layoutGeometry.js — floor-plan maths for the 3D layout editor. */

const EPS = 1e-6;

/** Pieces whose back belongs against a wall (as backend layout_service.WALL_BACKED). */
export const WALL_BACKED = new Set([
  "beds", "wardrobes", "chest_of_drawers", "tv_stands", "sideboards", "credenzas",
  "desks", "bookshelves", "kitchen_sets", "bars", "consoles", "shoe_cabinets",
  "dressing_tables",
]);
/** A wall piece's back may stand at most this far from the wall, metres. */
export const WALL_SNAP_M = 0.2;

/** Distance from a piece's back to the wall behind it (rotation 0 faces +z). */
export function backGap(rect, rotationDeg, room) {
  const r = (((Math.round(rotationDeg / 90) % 4) + 4) % 4) * 90;
  if (r === 0) return rect.z0;
  if (r === 180) return room.length - rect.z1;
  if (r === 90) return rect.x0;
  return room.width - rect.x1;
}
/** Grid step when searching for a free spot, metres. */
export const SEARCH_STEP_M = 0.1;
/** Smallest zone the editor will create or resize to, metres. */
export const MIN_ZONE_SIDE_M = 0.3;

/** Angles this close to a quarter turn are treated as one, degrees. */
const QUARTER_TOL_DEG = 0.5;

/** Angles a turn snaps to, and how close the pointer must be to snap, degrees. */
export const ROTATION_SNAP_DEG = 15;
export const ROTATION_SNAP_TOL_DEG = 4;

/** Whole degrees in [0, 360): the form a placement's rotation_deg is stored in. */
export function normalizeDeg(deg) {
  return ((Math.round(Number(deg) || 0) % 360) + 360) % 360;
}

/** Whether `deg` is a multiple of 90 (the only angles the footprint is exact for). */
export const isQuarterTurn = (deg) => normalizeDeg(deg) % 90 === 0;

/**
 * The turn a piece at (cx, cz) needs so that its front (+z when rotation_deg is
 * 0, which a turn of t degrees points towards (sin t, cos t)) faces the point
 * (px, pz), in degrees; null when the point is on top of the centre.
 */
export function angleFromCenter(cx, cz, px, pz, minDistance = 0.05) {
  const dx = px - cx, dz = pz - cz;
  if (Math.hypot(dx, dz) < minDistance) return null;
  return (Math.atan2(dx, dz) * 180) / Math.PI;
}

/** `deg` pulled onto the nearest multiple of `step` when within `tol` of it; otherwise unchanged. */
export function snapAngle(deg, step = ROTATION_SNAP_DEG, tol = ROTATION_SNAP_TOL_DEG) {
  const nearest = Math.round(deg / step) * step;
  return Math.abs(deg - nearest) <= tol ? nearest : deg;
}

/** (size along x, size along z) of a piece once turned. */
export function footprintSize(p, rotationDeg = p.rotation_deg) {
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

/** The four floor corners of a turned piece, [x, z] each, front edge first (front-left, front-right, back-right. */
export function footprintCorners(p, at = p) {
  const a = ((at.rotation_deg ?? p.rotation_deg ?? 0) * Math.PI) / 180;
  const c = Math.cos(a), s = Math.sin(a);
  const hw = p.width_m / 2, hd = p.depth_m / 2;
  // Local (lx along the piece's width, lz towards its front) -> room.
  const to = (lx, lz) => [at.x + lx * c + lz * s, at.z - lx * s + lz * c];
  return [to(hw, hd), to(-hw, hd), to(-hw, -hd), to(hw, -hd)];
}

/** Floor rectangle a placement covers. */
export function footprint(p, at = p) {
  const [fx, fz] = footprintSize(p, at.rotation_deg ?? p.rotation_deg);
  return { x0: at.x - fx / 2, z0: at.z - fz / 2, x1: at.x + fx / 2, z1: at.z + fz / 2 };
}

export function zoneRect(z) {
  return { x0: z.x, z0: z.z, x1: z.x + z.width_m, z1: z.z + z.depth_m };
}

/** Interiors intersect; touching edges do not count. */
export function overlaps(a, b) {
  return a.x0 < b.x1 - EPS && b.x0 < a.x1 - EPS && a.z0 < b.z1 - EPS && b.z0 < a.z1 - EPS;
}

export function inside(inner, outer) {
  return inner.x0 >= outer.x0 - EPS && inner.z0 >= outer.z0 - EPS
    && inner.x1 <= outer.x1 + EPS && inner.z1 <= outer.z1 + EPS;
}

export function roomRect(room) {
  return { x0: 0, z0: 0, x1: room.width, z1: room.length };
}

/** Floor kept clear in front of a door and of a window, and the least a door sweeps. */
export const DOOR_CLEAR_M = 0.9;
export const WINDOW_DEPTH_M = 0.6;

/** Floor each door sweeps as it opens. */
export function doorSwings(openings = [], room) {
  const out = [];
  for (const op of openings) {
    if (op.type !== "door") continue;
    const a0 = op.x, a1 = op.x + op.w, s = Math.max(op.w, DOOR_CLEAR_M);
    if (op.wall === "back") out.push({ x0: a0, z0: 0, x1: a1, z1: Math.min(s, room.length) });
    else if (op.wall === "left") out.push({ x0: 0, z0: a0, x1: Math.min(s, room.width), z1: a1 });
    else if (op.wall === "right") out.push({ x0: Math.max(room.width - s, 0), z0: a0, x1: room.width, z1: a1 });
  }
  return out;
}

/** Floor in front of each window, where nothing may stand. */
export function windowStrips(openings = [], room) {
  const out = [];
  for (const op of openings) {
    if (op.type !== "window") continue;
    const a0 = op.x, a1 = op.x + op.w, s = WINDOW_DEPTH_M;
    if (op.wall === "back") out.push({ x0: a0, z0: 0, x1: a1, z1: s });
    else if (op.wall === "left") out.push({ x0: 0, z0: a0, x1: s, z1: a1 });
    else if (op.wall === "right") out.push({ x0: room.width - s, z0: a0, x1: room.width, z1: a1 });
  }
  return out;
}

/** An existing object's floor footprint, and that footprint plus its walking space. */
export function obstacleRects(ob) {
  const body = { x0: ob.x, z0: ob.z, x1: ob.x + ob.width_m, z1: ob.z + ob.depth_m };
  const c = Math.max(0, ob.clearance_m || 0);
  return { body, clear: { x0: body.x0 - c, z0: body.z0 - c, x1: body.x1 + c, z1: body.z1 + c } };
}

const isBlocking = (ob) => ob && ob.blocks && ob.x != null && ob.z != null;

/** Can `placement` stand at `at` ({x, z, rotation_deg})? */
export function checkPlacement(state, placement, at = placement, { free = false } = {}) {
  const rect = footprint(placement, at);
  if (!inside(rect, roomRect(state.room))) return { ok: false, reason: "It would go through a wall." };
  // A piece that belongs to a zone stays inside one (it may move to another
  // zone). Pieces added with no zone free are only held to the room.
  if (!free && placement.zone_id && state.zones.length && !zoneContaining(state, rect)) {
    return { ok: false, reason: "It would leave the empty spaces. Move it inside a zone, or resize the zone first." };
  }
  for (const other of state.placements) {
    if (other.placement_id === placement.placement_id) continue;
    if (overlaps(rect, footprint(other))) return { ok: false, reason: `It would overlap the ${other.name}.` };
  }
  for (const swing of doorSwings(state.openings, state.room)) {
    if (overlaps(rect, swing)) return { ok: false, reason: "It would block a door." };
  }
  for (const strip of windowStrips(state.openings, state.room)) {
    if (overlaps(rect, strip)) return { ok: false, reason: "It would stand in front of a window." };
  }
  for (const ob of state.obstacles || []) {
    if (!isBlocking(ob)) continue;
    const { body, clear } = obstacleRects(ob);
    const name = String(ob.label || "object");
    if (overlaps(rect, body)) return { ok: false, reason: `It would overlap the existing ${name}.` };
    if (overlaps(rect, clear)) {
      return {
        ok: false,
        reason: `It is too close to the existing ${name}; keep ${Math.round((ob.clearance_m || 0) * 100)} cm of walking space.`,
      };
    }
  }
  return { ok: true };
}

/** The zone a piece belongs to once placed by hand at `at`: the zone that wholly contains it, or null ("elsewhere in the room"). */
export function zoneAfterMove(state, placement, at) {
  return zoneContaining(state, footprint(placement, at))?.id ?? null;
}

/** Centre clamped so the footprint stays inside the room. */
export function clampToRoom(placement, at, room) {
  const [fx, fz] = footprintSize(placement, at.rotation_deg ?? placement.rotation_deg);
  return {
    ...at,
    x: clamp(at.x, fx / 2, Math.max(fx / 2, room.width - fx / 2)),
    z: clamp(at.z, fz / 2, Math.max(fz / 2, room.length - fz / 2)),
  };
}

/** Containment slack for zones, metres. */
const ZONE_SLACK_M = 0.002;

/** The zone whose rectangle wholly contains `rect`, or null. */
export function zoneContaining(state, rect) {
  return state.zones.find((z) => {
    const r = zoneRect(z);
    return inside(rect, { x0: r.x0 - ZONE_SLACK_M, z0: r.z0 - ZONE_SLACK_M, x1: r.x1 + ZONE_SLACK_M, z1: r.z1 + ZONE_SLACK_M });
  }) || null;
}

/** Pieces that are no longer valid where they stand — typically after the shopper deleted, moved or shrank a zone. */
export function placementConflicts(state) {
  const out = [];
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

/** Can `zone` exist as drawn? Inside the room, clear of other zones and door swings. */
export function checkZone(state, zone) {
  if (zone.width_m < MIN_ZONE_SIDE_M - EPS || zone.depth_m < MIN_ZONE_SIDE_M - EPS) {
    return { ok: false, reason: "Too small for a zone." };
  }
  const rect = zoneRect(zone);
  if (!inside(rect, roomRect(state.room))) return { ok: false, reason: "Zones must stay inside the room." };
  for (const other of state.zones) {
    if (other.id === zone.id) continue;
    if (overlaps(rect, zoneRect(other))) return { ok: false, reason: `It would overlap ${other.id}.` };
  }
  for (const swing of doorSwings(state.openings, state.room)) {
    if (overlaps(rect, swing)) return { ok: false, reason: "Zones cannot cover a door's swing." };
  }
  for (const ob of state.obstacles || []) {
    if (isBlocking(ob) && overlaps(rect, obstacleRects(ob).body)) {
      return { ok: false, reason: `Zones cannot cover the existing ${String(ob.label || "object")}.` };
    }
  }
  return { ok: true };
}

/** A zone rectangle kept inside the room, with the given corner fixed when resizing. */
export function clampZone(zone, room) {
  const w = clamp(zone.width_m, MIN_ZONE_SIDE_M, room.width);
  const d = clamp(zone.depth_m, MIN_ZONE_SIDE_M, room.length);
  return {
    ...zone,
    width_m: round3(w),
    depth_m: round3(d),
    x: round3(clamp(zone.x, 0, room.width - w)),
    z: round3(clamp(zone.z, 0, room.length - d)),
  };
}

/** Does a product fit a zone at all (either way round)? */
export function fitsZone(product, zone) {
  const w = product.width_m, d = product.depth_m;
  return (w <= zone.width_m + EPS && d <= zone.depth_m + EPS)
    || (d <= zone.width_m + EPS && w <= zone.depth_m + EPS);
}

/** First free spot for `product`, searching `zone` first and then the whole room, centre-out so a new piece lands somewhere sensible. */
export function findFreeSpot(state, product, zone = null) {
  const wallPiece = WALL_BACKED.has(product.subcategory);
  const passes = wallPiece ? [true, false] : [false];
  for (const againstWall of passes) {
    const spot = searchSpot(state, product, zone, againstWall);
    if (spot) return spot;
  }
  return null;
}

function searchSpot(state, product, zone, againstWall) {
  const probe = { ...product, placement_id: "__probe__" };
  const areas = [];
  if (zone) areas.push(zoneRect(zone));
  areas.push(roomRect(state.room));
  for (const area of areas) {
    const cx = (area.x0 + area.x1) / 2, cz = (area.z0 + area.z1) / 2;
    const spots = [];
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

/** Next unused zone id: Z1, Z2, and so on. */
export function nextZoneId(zones) {
  const used = new Set(zones.map((z) => z.id));
  for (let i = 1; ; i++) if (!used.has(`Z${i}`)) return `Z${i}`;
}

function steps(lo, hi) {
  if (hi < lo - EPS) return [];
  const out = [];
  for (let v = lo; v < hi - EPS; v += SEARCH_STEP_M) out.push(v);
  out.push(hi);
  return out;
}

export const clamp = (v, lo, hi) => Math.min(hi, Math.max(lo, v));
export const round3 = (v) => Math.round(v * 1000) / 1000;
