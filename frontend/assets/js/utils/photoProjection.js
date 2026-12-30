/** photoProjection.js — room points onto the shopper's photo. */

import { footprintCorners as floorCorners, zoneRect } from "./layoutGeometry.js";

/** Points nearer the camera than this (metres) are not projected. */
export const NEAR_M = 0.1;

/** A projector for one built room, or null when the room response lacks the lens (older backend). */
export function roomProjector(camera, vanishingPoint) {
  const c = camera || {};
  const [vpx, vpy] = vanishingPoint || [];
  const ok = [c.x, c.y, c.z, c.f, c.fy, c.image_w, c.image_h, vpx, vpy].every(Number.isFinite)
    && c.f > 0 && c.fy > 0 && c.z > 0 && c.image_w > 0 && c.image_h > 0;
  if (!ok) return null;
  const { x: cx, y: cy, z: cz, f, fy, image_w: iw, image_h: ih } = c;

  /** [u, v] in photo pixels, or null at or behind the camera. */
  function project(x, y, z) {
    const d = cz - z;
    if (!(d > NEAR_M)) return null;
    return [vpx + (f * (x - cx)) / d, vpy - (fy * (y - cy)) / d];
  }

  return {
    width: iw,
    height: ih,
    camera: { x: cx, y: cy, z: cz },
    lens: { vpx, vpy, f, fy },
    project,
    /** Vertical field of view of the photo, degrees. */
    vfovDeg: (360 / Math.PI) * Math.atan(ih / 2 / fy),
    /** Horizontal over vertical pixel scale (f / fy). */
    pixelAspect: f / fy,
    /** Is the pixel on the photo (with `margin` px of slack)? */
    inFrame([u, v], margin = 0) {
      return u >= -margin && u <= iw + margin && v >= -margin && v <= ih + margin;
    },
    /** Furthest-forward z still in front of the camera. */
    zMax: cz - NEAR_M,
  };
}

/** The four corners of a placement's (turned) footprint, at height y. */
export function footprintCorners(p, y = 0) {
  return floorCorners(p).map(([x, z]) => [x, y, z]);
}

/** Where a placement stands in the photo. */
export function placementInPhoto(proj, p) {
  const centre = proj.project(p.x, 0, p.z);
  const visible = Boolean(centre) && proj.inFrame(centre);
  const base = footprintCorners(p, 0).map(([x, y, z]) => proj.project(x, y, z));
  const top = footprintCorners(p, p.height_m || 0).map(([x, y, z]) => proj.project(x, y, z));
  const label = proj.project(p.x, p.height_m || 0, p.z);
  return {
    visible,
    centre,
    depth: proj.camera.z - p.z,
    // Box corners only when all are in front of the camera.
    base: base.every(Boolean) ? base : null,
    top: top.every(Boolean) ? top : null,
    label,
  };
}

/** The <model-viewer> orbit that shows a piece as the photo's camera sees it. */
export function orbitFor(proj, p) {
  const { x: cx, y: cy, z: cz } = proj.camera;
  const dx = cx - p.x;
  const dz = cz - p.z;
  const flat = Math.hypot(dx, dz);
  const radiusM = Math.hypot(flat, cy);
  const at = proj.project(p.x, 0, p.z);
  if (!at || !(radiusM > 0)) return null;
  const thetaDeg = (Math.atan2(dx, dz) * 180) / Math.PI;
  return {
    thetaDeg,
    phiDeg: (Math.atan2(flat, cy) * 180) / Math.PI,
    radiusM,
    yawDeg: -(p.rotation_deg || 0),
    targetPct: [at[0] / proj.width, at[1] / proj.height],
    pixelAspect: proj.pixelAspect,
  };
}

/** The floor point under a photo pixel, {x, z} in room metres, or null at or above the horizon (the inverse of project() at y = 0). */
export function floorPoint(proj, u, v) {
  const { vpx, vpy, f, fy } = proj.lens;
  const dv = v - vpy;
  if (!(dv > 1e-6) || !(proj.camera.y > 0)) return null;
  const d = (fy * proj.camera.y) / dv;
  return { x: proj.camera.x + ((u - vpx) * d) / f, z: proj.camera.z - d };
}

/** Floor grid lines inside the room, as [[u1, v1], [u2, v2]] segments. */
export function floorGrid(proj, room, stepM) {
  const W = room.width, L = room.length;
  const z1 = Math.min(L, proj.zMax);
  if (!(stepM > 0) || !(W > 0) || !(z1 > 0)) return { lines: [], outline: null };
  const seg = (a, b) => {
    const p = proj.project(...a), q = proj.project(...b);
    return p && q ? [p, q] : null;
  };
  const lines = [];
  for (let x = stepM; x < W - 1e-6; x += stepM) lines.push(seg([x, 0, 0], [x, 0, z1]));
  for (let z = stepM; z < z1 - 1e-6; z += stepM) lines.push(seg([0, 0, z], [W, 0, z]));
  const outline = [[0, 0, 0], [W, 0, 0], [W, 0, z1], [0, 0, z1]].map((pt) => proj.project(...pt));
  return { lines: lines.filter(Boolean), outline: outline.every(Boolean) ? outline : null };
}

/** A zone's floor rectangle on the photo, clipped to what is in front of the camera. */
export function zoneInPhoto(proj, zone) {
  const r = zoneRect(zone);
  const z1 = Math.min(r.z1, proj.zMax);
  if (!(z1 > r.z0)) return null;
  const pts = [[r.x0, 0, r.z0], [r.x1, 0, r.z0], [r.x1, 0, z1], [r.x0, 0, z1]]
    .map((pt) => proj.project(...pt));
  return pts.every(Boolean) ? pts : null;
}
