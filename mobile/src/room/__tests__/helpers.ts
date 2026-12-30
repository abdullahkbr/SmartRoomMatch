import type { EditorState, Placement } from '../types';

export function piece(over: Partial<Placement> = {}): Placement {
  return {
    placement_id: 'f1',
    product_id: 1,
    name: 'Sofa',
    category: 'Living Room',
    subcategory: 'sofas',
    price: 100,
    zone_id: null,
    x: 2,
    z: 2,
    rotation_deg: 0,
    width_m: 2,
    depth_m: 1,
    height_m: 0.9,
    model_url: null,
    image_url: null,
    dims_source: null,
    ...over,
  };
}

/** A 5 x 4 m room with nothing in it. */
export function emptyState(over: Partial<EditorState> = {}): EditorState {
  return { room: { width: 5, length: 4, height: 2.8 }, openings: [], obstacles: [], zones: [], placements: [], ...over };
}
