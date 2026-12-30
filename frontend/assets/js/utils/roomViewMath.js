/** roomViewMath.js — camera framing, cutaway and measurement maths for the 3D room viewer and floor plan. */

export const FT_PER_M = 1 / 0.3048;

/** Wall thickness drawn around the room, metres. Purely visual: the room's
 *  interior is exactly width x length x height, and nothing is placed in it. */
export const WALL_T = 0.08;

/** Outside view direction: from in front of the room (+z), a little to the
 *  right, looking down. Shows the back and both side walls at once. */
export const OUTSIDE_AZIMUTH_DEG = 32;
export const OUTSIDE_ELEVATION_DEG = 40;

/** Distance at which a sphere of `radius` just fills a perspective view. */
export function fitDistance(radius, vfovDeg, aspect, margin = 1.05) {
  const v = (vfovDeg * Math.PI) / 180;
  const h = 2 * Math.atan(Math.tan(v / 2) * aspect);
  const half = Math.min(v, h) / 2;
  return (radius * margin) / Math.sin(half);
}

/** Room bounds as a sphere: the walls' outer faces included. */
export function roomSphere({ width, length, height }) {
  const w = width + 2 * WALL_T, l = length + 2 * WALL_T;
  return {
    centre: [width / 2, height / 2, length / 2],
    radius: 0.5 * Math.sqrt(w * w + l * l + height * height),
  };
}

/** Outside (doll's-house) camera: position and target, framed from the room's bounds — never hard-coded. */
export function outsidePose(room, vfovDeg, aspect, side = 1) {
  const { centre, radius } = roomSphere(room);
  // Aim a little below the centre: the floor and furniture are the subject.
  const target = [centre[0], room.height * 0.32, centre[2]];
  // Tighter than a full bounding sphere: the front wall is cut away and the
  // sphere's top is mostly empty air above the walls.
  const d = fitDistance(radius, vfovDeg, aspect, 0.86);
  const az = (side * OUTSIDE_AZIMUTH_DEG * Math.PI) / 180;
  const el = (OUTSIDE_ELEVATION_DEG * Math.PI) / 180;
  return {
    position: [
      target[0] + d * Math.cos(el) * Math.sin(az),
      target[1] + d * Math.sin(el),
      target[2] + d * Math.cos(el) * Math.cos(az),
    ],
    target,
  };
}

/** Orthographic frustum (half-extents) that fits the floor plan — room plus walls plus `margin` metres. */
export function orthoHalfExtents({ width, length }, aspect, margin = 0.45) {
  const w = width + 2 * (WALL_T + margin);
  const l = length + 2 * (WALL_T + margin);
  const halfH = Math.max(l / 2, w / 2 / aspect);
  return { halfW: halfH * aspect, halfH };
}

/** Which walls to cut away so the room reads from the camera: any wall whose outside the camera is on. */
export function cutaway([cx, , cz], { width, length }, inside = false) {
  if (inside) return { back: false, front: false, left: false, right: false };
  return { back: cz < 0, front: cz > length, left: cx < 0, right: cx > width };
}

/** Uniform scale that fits a model of `size` (x, y, z metres) inside the catalogue box `target` without distorting it. */
export function uniformModelScale(size, target) {
  const ratios = [target[0] / size[0], target[1] / size[1], target[2] / size[2]];
  if (!ratios.every((r) => Number.isFinite(r) && r > 0)) return { scale: 0, mismatch: Infinity };
  const scale = Math.min(...ratios);
  const mismatch = Math.max(...ratios) / scale - 1;
  return { scale, mismatch };
}

/** "3.66 m" or "12 ft 0 in" — a length in the shopper's unit. */
export function formatLength(metres, unit = "m") {
  if (!Number.isFinite(metres)) return "–";
  if (unit === "ft") {
    const totalIn = Math.round(metres * FT_PER_M * 12);
    const ft = Math.floor(totalIn / 12), inch = totalIn % 12;
    return inch ? `${ft} ft ${inch} in` : `${ft} ft`;
  }
  return `${metres.toFixed(2)} m`;
}

/** "13.4 m²" or "144 sq ft". */
export function formatArea(m2, unit = "m") {
  if (!Number.isFinite(m2)) return "–";
  return unit === "ft" ? `${Math.round(m2 * FT_PER_M * FT_PER_M)} sq ft` : `${m2.toFixed(1)} m²`;
}

/** Area of the overlap of two axis-aligned rectangles {x0, z0, x1, z1}. */
export function overlapArea(a, b) {
  const w = Math.min(a.x1, b.x1) - Math.max(a.x0, b.x0);
  const d = Math.min(a.z1, b.z1) - Math.max(a.z0, b.z0);
  return w > 0 && d > 0 ? w * d : 0;
}

/** Front and side presets look a little down into the room: low enough to
 *  read furniture heights against the walls, high enough to see the floor. */
export const PRESET_ELEVATION_DEG = 16;

/** Room the dimension annotations need outside the walls, metres: the lines
 *  sit 0.22 m out and their labels a little further (room3dViewer.js). */
export const DIM_PAD_M = 0.45;

/** Camera for a preset direction (front, side), framed so the whole room box (walls included) fits the viewport. */
export function presetPose(room, vfovDeg, aspect, {
  azimuthDeg = 0, elevationDeg = PRESET_ELEVATION_DEG, margin = 1.06, pad = DIM_PAD_M,
} = {}) {
  const { width: W, length: L, height: H } = room;
  const target = [W / 2, H * 0.42, L / 2];
  const az = (azimuthDeg * Math.PI) / 180;
  const el = (elevationDeg * Math.PI) / 180;
  // Unit vector from the target toward the camera, and the camera's own axes.
  const dir = [Math.cos(el) * Math.sin(az), Math.sin(el), Math.cos(el) * Math.cos(az)];
  const right = [Math.cos(az), 0, -Math.sin(az)];
  const up = cross(dir, right);
  const tanV = Math.tan((vfovDeg * Math.PI) / 360) / margin;
  const tanH = tanV * aspect;
  let d = 0;
  const e = WALL_T + pad;
  for (const x of [-e, W + e]) for (const y of [0, H]) for (const z of [-e, L + e]) {
    const p = [x - target[0], y - target[1], z - target[2]];
    // The corner's depth in front of the camera is d - p·dir; it fits when
    // its sideways and vertical offsets stay inside the half-angles there.
    const need = dot(p, dir) + Math.max(Math.abs(dot(p, right)) / tanH, Math.abs(dot(p, up)) / tanV);
    d = Math.max(d, need);
  }
  return { position: target.map((t, i) => t + d * dir[i]), target };
}

/** Floor-grid lines in room metres, starting at the back-left corner so they line up with the room's own coordinates. */
export function gridLines(width, length, step, majorEvery = 2) {
  const minor = [], major = [];
  const eps = 1e-6;
  const add = (along, extent, make) => {
    const n = Math.floor(along / step + eps);
    for (let i = 0; i <= n; i++) (i % majorEvery === 0 ? major : minor).push(make(i * step, extent));
    if (along - n * step > eps) major.push(make(along, extent));   // the far edge
  };
  add(width, length, (x, l) => [x, 0, x, l]);
  add(length, width, (z, w) => [0, z, w, z]);
  return { minor, major };
}

/** Grid spacing in the shopper's unit: 50 cm squares (bold each metre) or 1 ft (bold each 5 ft). */
export function gridSpec(unit = "m") {
  return unit === "ft"
    ? { step: 1 / FT_PER_M, majorEvery: 5, caption: "Each grid square is 1 ft; bold lines every 5 ft." }
    : { step: 0.5, majorEvery: 2, caption: "Each grid square is 50 cm; bold lines every 1 m." };
}

/** "2.1 × 1.6 m" or "6.9 × 5.2 ft" — a compact footprint for labels. */
export function formatSize(a, b, unit = "m") {
  const k = unit === "ft" ? FT_PER_M : 1;
  return `${(a * k).toFixed(1)} × ${(b * k).toFixed(1)} ${unit === "ft" ? "ft" : "m"}`;
}

function dot(a, b) { return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]; }
function cross(a, b) { return [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]]; }
