/**
 * The viewing camera as an orbit around a target: angles and distance in, a position out.
 * Pure of three.js and React Native, so the touch controls and the scene share one definition.
 */
import type { Room } from './types';

export interface OrbitView {
  /** Where the camera looks, metres. */
  target: [number, number, number];
  /** Turn about the vertical axis, radians (0 = looking from +z, the open front of the room). */
  azimuth: number;
  /** Angle above the floor, radians. */
  elevation: number;
  distance: number;
}

export const FOV_DEG = 40;
/** Never under the floor, and not past straight down. */
export const MIN_ELEVATION = (5 * Math.PI) / 180;
export const MAX_ELEVATION = (88 * Math.PI) / 180;

export const clamp = (v: number, lo: number, hi: number): number => Math.min(hi, Math.max(lo, v));

/** The room as a sphere, the walls' thickness ignored (the app draws none). */
function roomRadius(room: Room): number {
  return 0.5 * Math.sqrt(room.width * room.width + room.length * room.length + room.height * room.height);
}

/** Distance at which a sphere of `radius` just fills a perspective view. */
export function fitDistance(radius: number, vfovDeg: number, aspect: number, margin = 1.05): number {
  const v = (vfovDeg * Math.PI) / 180;
  const h = 2 * Math.atan(Math.tan(v / 2) * aspect);
  return (radius * margin) / Math.sin(Math.min(v, h) / 2);
}

/** The starting view: from in front of the room, a little to one side, looking down at the floor. */
export function defaultView(room: Room, aspect: number): OrbitView {
  return {
    target: [room.width / 2, room.height * 0.3, room.length / 2],
    azimuth: (32 * Math.PI) / 180,
    elevation: (40 * Math.PI) / 180,
    distance: fitDistance(roomRadius(room), FOV_DEG, Math.max(0.3, aspect), 0.9),
  };
}

/** A view straight down on the floor. */
export function topView(room: Room, aspect: number): OrbitView {
  const v = defaultView(room, aspect);
  return { ...v, azimuth: 0, elevation: MAX_ELEVATION, target: [room.width / 2, 0, room.length / 2] };
}

export function cameraPosition(v: OrbitView): [number, number, number] {
  const ce = Math.cos(v.elevation);
  return [v.target[0] + v.distance * ce * Math.sin(v.azimuth), v.target[1] + v.distance * Math.sin(v.elevation), v.target[2] + v.distance * ce * Math.cos(v.azimuth)];
}

export const ZOOM_LIMITS = (room: Room): { min: number; max: number } => ({ min: Math.max(0.8, roomRadius(room) * 0.25), max: roomRadius(room) * 4 });

/** One finger turning the view: `dx`, `dy` in pixels. */
export function orbitBy(v: OrbitView, dx: number, dy: number): OrbitView {
  return { ...v, azimuth: v.azimuth - dx * 0.008, elevation: clamp(v.elevation + dy * 0.008, MIN_ELEVATION, MAX_ELEVATION) };
}

/** Two fingers pinching: `scale` > 1 brings the fingers apart (zoom in). */
export function zoomBy(v: OrbitView, scale: number, room: Room): OrbitView {
  const { min, max } = ZOOM_LIMITS(room);
  return { ...v, distance: clamp(v.distance / Math.max(0.2, scale), min, max) };
}

/** Two fingers sliding together: the view moves with them, across the floor, kept near the room. */
export function panBy(v: OrbitView, dx: number, dy: number, viewHeightPx: number, room: Room): OrbitView {
  const perPx = (2 * v.distance * Math.tan((FOV_DEG * Math.PI) / 360)) / Math.max(1, viewHeightPx);
  // Screen-right and screen-up, flattened onto the floor.
  const rx = Math.cos(v.azimuth), rz = -Math.sin(v.azimuth);
  const ux = -Math.sin(v.azimuth), uz = -Math.cos(v.azimuth);
  const x = v.target[0] - dx * perPx * rx + dy * perPx * ux;
  const z = v.target[2] - dx * perPx * rz + dy * perPx * uz;
  return { ...v, target: [clamp(x, -room.width * 0.25, room.width * 1.25), v.target[1], clamp(z, -room.length * 0.25, room.length * 1.25)] };
}
