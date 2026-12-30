/**
 * The 3D room's data, in the shapes the backend and the website's layout editor use
 * (backend/app/api/room3d.py and layout.py; frontend layoutEditor.js). Metres, with
 * x across the room (0 = left wall), z from the back wall (0) towards the viewer, y up.
 */
export interface Room {
  width: number;
  length: number;
  height: number;
}

export type ZoneSource = 'auto' | 'assumed' | 'manual';

export interface Zone {
  id: string;
  x: number;
  z: number;
  width_m: number;
  depth_m: number;
  source: ZoneSource;
  [extra: string]: unknown;
}

export interface Opening {
  type: 'door' | 'window';
  wall: 'back' | 'left' | 'right';
  x: number;
  y: number;
  w: number;
  h: number;
}

/** An existing object in the room, as the 3D room reports it. */
export interface RoomObject {
  id: string;
  label: string;
  kind: string;
  /** Physical and with a floor footprint: new furniture keeps clear of it. */
  blocks: boolean;
  x: number | null;
  z: number | null;
  width_m: number | null;
  depth_m: number | null;
  clearance_m: number;
}

/** One piece of furniture in the room: an independent record, so several of the same product can stand side by side. */
export interface Placement {
  placement_id: string;
  product_id: number;
  name: string;
  category: string;
  subcategory: string;
  price: number;
  zone_id: string | null;
  x: number;
  z: number;
  /** Whole degrees in [0, 360); the piece's front faces +z at 0. */
  rotation_deg: number;
  width_m: number;
  depth_m: number;
  height_m: number;
  model_url: string | null;
  image_url: string | null;
  dims_source: string | null;
  /** "suggested" (auto-arrange) or "added" (by the shopper). */
  origin?: string;
}

export interface EditorState {
  room: Room;
  openings: Opening[];
  obstacles: RoomObject[];
  zones: Zone[];
  placements: Placement[];
}

/** The built 3D room (POST /api/room3d). */
export interface BuiltRoom {
  dimensions: Room;
  /** Paths on the backend ("/..."), or absent when the photo did not show that surface. */
  textures: { floor?: string; back?: string; left?: string; right?: string; ceiling?: string; fallbackWallColor: string };
  openings: Opening[];
  zones: Zone[];
  objects: RoomObject[];
  warnings: string[];
  /** The corners this room was built from (kept so a saved layout can tell which room it belongs to). */
  corners: number[][];
}

/** Corners the backend suggests (GET /api/room3d/suggest/{id}). */
export interface CornerSuggestion {
  corners: number[][];
  vanishingPoint: number[];
  imageUrl: string;
  cornerSource: string;
  cornerConfidence: number;
  needsReview: boolean;
  reviewReasons: string[];
}

/** What is saved for a scan (POST /api/layout/{upload_id}): the editor's state, plus the corners and colour. */
export interface SavedLayout {
  room: Room;
  zones: Zone[];
  placements: Placement[];
  corners: number[][] | null;
  color: string | null;
}
