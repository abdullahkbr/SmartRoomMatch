import { describe, expect, it } from 'vitest';

import { checkPlacement, clampToRoom, findFreeSpot, footprint, footprintSize, normalizeDeg, overlaps, placementConflicts, zoneAfterMove } from '../geometry';
import { emptyState, piece } from './helpers';

describe('footprint and rotation', () => {
  it('swaps width and depth on a quarter turn', () => {
    expect(footprintSize(piece(), 0)).toEqual([2, 1]);
    expect(footprintSize(piece(), 90)).toEqual([1, 2]);
    expect(footprintSize(piece(), 180)).toEqual([2, 1]);
    expect(footprintSize(piece(), 270)).toEqual([1, 2]);
  });
  it('uses the box around a piece turned to another angle', () => {
    const [fx, fz] = footprintSize(piece(), 45);
    const expected = (2 + 1) * Math.SQRT1_2;
    expect(fx).toBeCloseTo(expected);
    expect(fz).toBeCloseTo(expected);
  });
  it('normalises degrees into [0, 360)', () => {
    expect(normalizeDeg(-90)).toBe(270);
    expect(normalizeDeg(450)).toBe(90);
    expect(normalizeDeg(Number.NaN)).toBe(0);
  });
  it('centres the footprint on the piece', () => {
    expect(footprint(piece({ x: 2, z: 2 }))).toEqual({ x0: 1, z0: 1.5, x1: 3, z1: 2.5 });
  });
  it('does not count touching edges as overlap', () => {
    expect(overlaps({ x0: 0, z0: 0, x1: 1, z1: 1 }, { x0: 1, z0: 0, x1: 2, z1: 1 })).toBe(false);
    expect(overlaps({ x0: 0, z0: 0, x1: 1.1, z1: 1 }, { x0: 1, z0: 0, x1: 2, z1: 1 })).toBe(true);
  });
});

describe('boundaries', () => {
  it('refuses a piece through a wall, and accepts one flush with it', () => {
    const state = emptyState();
    expect(checkPlacement(state, piece({ x: 0.5 })).ok).toBe(false);
    expect(checkPlacement(state, piece({ x: 1 })).ok).toBe(true); // 2 m wide, so x0 = 0
  });
  it('checks the rotated footprint against the walls', () => {
    const state = emptyState();
    // 2 x 1 at z = 0.6 fits (z0 = 0.1), but turned 90 degrees it is 2 deep: z0 = -0.4.
    expect(checkPlacement(state, piece({ x: 2, z: 0.6 })).ok).toBe(true);
    expect(checkPlacement(state, piece({ x: 2, z: 0.6, rotation_deg: 90 })).ok).toBe(false);
  });
  it('clamps a centre back inside the room, using the turned size', () => {
    const room = emptyState().room;
    expect(clampToRoom(piece(), { x: -5, z: -5, rotation_deg: 0 }, room)).toMatchObject({ x: 1, z: 0.5 });
    expect(clampToRoom(piece(), { x: 99, z: 99, rotation_deg: 90 }, room)).toMatchObject({ x: 4.5, z: 3 });
  });
});

describe('collisions', () => {
  it('refuses to overlap another piece, naming it', () => {
    const other = piece({ placement_id: 'f2', name: 'Table', x: 2, z: 2 });
    const state = emptyState({ placements: [other] });
    const result = checkPlacement(state, piece({ placement_id: 'f1', x: 2.5, z: 2 }));
    expect(result).toEqual({ ok: false, reason: 'It would overlap the Table.' });
  });
  it('ignores itself', () => {
    const me = piece();
    expect(checkPlacement(emptyState({ placements: [me] }), me).ok).toBe(true);
  });
  it('accounts for rotation when checking another piece', () => {
    const other = piece({ placement_id: 'f2', name: 'Table', x: 3.6, z: 2, width_m: 1, depth_m: 1 });
    const state = emptyState({ placements: [other] });
    // 2 x 1 at x = 2 spans x 1..3: clear of the table (3.1..4.1).
    expect(checkPlacement(state, piece({ x: 2, z: 2 })).ok).toBe(true);
    // The same piece turned 90 degrees at x = 2.7 spans x 2.2..3.2 and reaches the table.
    expect(checkPlacement(state, piece({ x: 2.7, z: 2, rotation_deg: 90 })).ok).toBe(false);
    // Unturned at x = 2.7 it spans 1.7..3.7 and reaches it too, but turned at x = 2.5 it spans 2..3: clear.
    expect(checkPlacement(state, piece({ x: 2.5, z: 2, rotation_deg: 90 })).ok).toBe(true);
  });
  it('keeps clear of a door swing and a window strip', () => {
    const door = { type: 'door' as const, wall: 'back' as const, x: 1, y: 0, w: 1, h: 2 };
    const window = { type: 'window' as const, wall: 'left' as const, x: 1, y: 1, w: 1, h: 1 };
    expect(checkPlacement(emptyState({ openings: [door] }), piece({ x: 1.5, z: 0.6 }))).toEqual({ ok: false, reason: 'It would block a door.' });
    expect(checkPlacement(emptyState({ openings: [window] }), piece({ x: 1, z: 1.5 }))).toEqual({ ok: false, reason: 'It would stand in front of a window.' });
  });
  it('keeps clear of an existing object and its walking space', () => {
    const sofa = { id: 'o1', label: 'sofa', kind: 'physical', blocks: true, x: 3.5, z: 1, width_m: 1, depth_m: 1, clearance_m: 0.3 };
    const state = emptyState({ obstacles: [sofa] });
    expect(checkPlacement(state, piece({ x: 3.5, z: 1.5 })).ok).toBe(false); // on top
    const near = checkPlacement(state, piece({ x: 2.4, z: 1.5, width_m: 1, depth_m: 1 })); // 0.6 m wide gap: inside the 0.3 m walking space? no: edge at 2.9, object at 3.5
    expect(near.ok).toBe(true);
    const tooClose = checkPlacement(state, piece({ x: 2.8, z: 1.5, width_m: 1, depth_m: 1 })); // right edge 3.3, walking space starts 3.2
    expect(tooClose.ok).toBe(false);
    expect(!tooClose.ok && tooClose.reason).toContain('walking space');
  });
  it('ignores an object that does not block', () => {
    const plant = { id: 'o2', label: 'plant', kind: 'uncertain', blocks: false, x: 2, z: 2, width_m: 1, depth_m: 1, clearance_m: 0 };
    expect(checkPlacement(emptyState({ obstacles: [plant] }), piece()).ok).toBe(true);
  });
});

describe('zones', () => {
  const zone = { id: 'Z1', x: 0, z: 0, width_m: 3, depth_m: 4, source: 'auto' as const };
  it('holds a piece that belongs to a zone inside one unless free', () => {
    const state = emptyState({ zones: [zone] });
    const inZone = piece({ zone_id: 'Z1', x: 1.5, z: 2 });
    const outside = piece({ zone_id: 'Z1', x: 4, z: 2 });
    expect(checkPlacement(state, inZone).ok).toBe(true);
    expect(checkPlacement(state, outside).ok).toBe(false);
    expect(checkPlacement(state, outside, outside, { free: true }).ok).toBe(true);
  });
  it('names the zone a moved piece ends up in, or none', () => {
    const state = emptyState({ zones: [zone] });
    expect(zoneAfterMove(state, piece(), { x: 1.5, z: 2, rotation_deg: 0 })).toBe('Z1');
    expect(zoneAfterMove(state, piece(), { x: 4, z: 2, rotation_deg: 0 })).toBeNull();
  });
  it('reports pieces left invalid', () => {
    const bad = piece({ placement_id: 'f9', zone_id: 'GONE', x: 2, z: 2 });
    expect(placementConflicts(emptyState({ placements: [bad] })).map((c) => c.placement_id)).toEqual(['f9']);
    expect(placementConflicts(emptyState({ placements: [piece()] }))).toEqual([]);
  });
});

describe('finding a free spot', () => {
  it('finds a valid spot in an empty room', () => {
    const state = emptyState();
    const spot = findFreeSpot(state, piece());
    expect(spot).not.toBeNull();
    expect(checkPlacement(state, piece({ placement_id: 'new' }), spot!).ok).toBe(true);
  });
  it('puts a wall-backed piece against a wall', () => {
    const bed = piece({ subcategory: 'beds', width_m: 1.6, depth_m: 2 });
    const spot = findFreeSpot(emptyState(), bed)!;
    const rect = footprint(bed, spot);
    const gaps = [rect.z0, 4 - rect.z1, rect.x0, 5 - rect.x1];
    expect(Math.min(...gaps)).toBeLessThanOrEqual(0.2);
  });
  it('returns null when the piece cannot fit anywhere', () => {
    expect(findFreeSpot(emptyState(), piece({ width_m: 6, depth_m: 6 }))).toBeNull();
  });
  it('does not overlap pieces already in the room', () => {
    const first = piece({ placement_id: 'f1', width_m: 4.8, depth_m: 3.8, x: 2.5, z: 2 });
    expect(findFreeSpot(emptyState({ placements: [first] }), piece({ width_m: 1, depth_m: 1 }))).toBeNull();
  });
});
