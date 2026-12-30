import { describe, expect, it } from 'vitest';

import { autoLayout, buildRoom, layoutMatches, layoutPayload, loadLayout, obstaclePayload, parseBuiltRoom, parseLayout, parseSuggestion, restorePlacements, saveLayout, suggestCorners, zonePayload, type RoomApi } from '../api';
import { ApiError } from '../../api/errors';
import { emptyState, piece } from './helpers';

const corners = [[10, 10], [90, 10], [90, 80], [10, 80]];
const uploadId = 'a'.repeat(32);
const builtRaw = {
  dimensions_m: { width: 5, length: 4, height: 2.8 },
  textures: { floor: '/t/floor.jpg', back: '/t/back.jpg', fallback_wall_color: '#aabbcc' },
  openings: [{ type: 'door', wall: 'back', x: 1, y: 0, w: 0.9, h: 2 }, { type: 'gate', wall: 'back', x: 1, y: 0, w: 1, h: 1 }],
  zones: [{ id: 'Z1', x: 0, z: 0, width_m: 2, depth_m: 2, source: 'weird' }, { id: '', x: 0, z: 0, width_m: 1, depth_m: 1 }],
  objects: [{ id: 'o1', label: 'sofa', kind: 'physical', blocks: true, x: 1, z: 1, width_m: 1, depth_m: 1, clearance_m: 9 }],
  warnings: ['Estimated', 3],
};

describe("parsing the server's room", () => {
  it('reads the dimensions, textures, openings, zones and objects, dropping what it cannot read', () => {
    const room = parseBuiltRoom(builtRaw, corners)!;
    expect(room.dimensions).toEqual({ width: 5, length: 4, height: 2.8 });
    expect(room.textures.floor).toBe('/t/floor.jpg');
    expect(room.textures.left).toBeUndefined();
    expect(room.textures.fallbackWallColor).toBe('#aabbcc');
    expect(room.openings).toHaveLength(1);
    expect(room.zones.map((z) => [z.id, z.source])).toEqual([['Z1', 'auto']]);
    expect(room.objects[0].clearance_m).toBe(1.5); // capped as the backend does
    expect(room.warnings).toEqual(['Estimated']);
    expect(room.corners).toBe(corners);
  });
  it('refuses a room with no usable size', () => {
    expect(parseBuiltRoom({ ...builtRaw, dimensions_m: { width: 0, length: 4, height: 2 } }, corners)).toBeNull();
    expect(parseBuiltRoom(null, corners)).toBeNull();
    expect(parseBuiltRoom({ dimensions_m: { width: 1, length: 1, height: 1 } }, corners)).toBeNull();
  });
  it('reads suggested corners', () => {
    const s = parseSuggestion({ corners, vanishing_point: [50, 40], image_url: '/u/x.jpg', corner_source: 'image_lines', corner_confidence: 0.8, needs_review: true, review_reasons: ['Tilted', 4] })!;
    expect(s).toMatchObject({ needsReview: true, reviewReasons: ['Tilted'], cornerSource: 'image_lines' });
    expect(parseSuggestion({ corners: [[1, 2]], vanishing_point: [1, 1] })).toBeNull();
  });
});

describe('payloads', () => {
  it('sends zones in the shape the backend accepts', () => {
    const zone = { id: 'Z1', x: 0, z: 0, width_m: 1, depth_m: 1, source: 'manual' as const, extra: 1 };
    expect(zonePayload([zone])).toEqual([{ id: 'Z1', x: 0, z: 0, width_m: 1, depth_m: 1, source: 'manual' }]);
  });
  it('sends only placed, blocking objects, with a capped clearance', () => {
    const out = obstaclePayload([
      { id: 'a', label: 'sofa', kind: 'physical', blocks: true, x: 1, z: 1, width_m: 1, depth_m: 1, clearance_m: 5 },
      { id: 'b', label: 'plant', kind: 'uncertain', blocks: false, x: 1, z: 1, width_m: 1, depth_m: 1, clearance_m: 0 },
      { id: 'c', label: 'lamp', kind: 'physical', blocks: true, x: null, z: null, width_m: null, depth_m: null, clearance_m: 0 },
    ]);
    expect(out).toEqual([{ id: 'a', label: 'sofa', x: 1, z: 1, width_m: 1, depth_m: 1, clearance_m: 1.5 }]);
  });
  it('saves the room, zones, placements, corners and colour', () => {
    const state = emptyState({ placements: [piece()] });
    const built = parseBuiltRoom(builtRaw, corners)!;
    expect(layoutPayload(state, built, 'Beige')).toEqual({ room: state.room, zones: [], placements: state.placements, corners, color: 'Beige' });
    expect(layoutPayload(state, built).color).toBeNull();
  });
});

describe('saved layouts', () => {
  const saved = { room: { width: 5, length: 4, height: 2.8 }, zones: [], placements: [piece()], corners, color: 'Beige' };
  it('reads a saved layout with its colour and placement ids', () => {
    const l = parseLayout({ room: saved.room, zones: [], placements: [{ ...piece(), placement_id: 'f7' }], corners, color: 'Beige' })!;
    expect(l.color).toBe('Beige');
    expect(l.placements[0].placement_id).toBe('f7');
    expect(l.corners).toEqual(corners);
  });
  it('has no layout without a room size, and skips broken placements', () => {
    expect(parseLayout({ placements: [] })).toBeNull();
    expect(parseLayout(null)).toBeNull();
    const l = parseLayout({ room: saved.room, placements: [{ placement_id: 'x' }, piece()] })!;
    expect(l.placements).toHaveLength(1);
    expect(l.corners).toBeNull();
    expect(l.color).toBeNull();
  });
  it('belongs to a room only when the size and corners match', () => {
    expect(layoutMatches(saved, saved.room, corners)).toBe(true);
    expect(layoutMatches(saved, { ...saved.room, width: 5.5 }, corners)).toBe(false);
    expect(layoutMatches(saved, saved.room, corners.map(([x, y]) => [x + 5, y]))).toBe(false);
    expect(layoutMatches({ ...saved, corners: null }, saved.room, corners)).toBe(false);
  });
  it('restores only pieces with a size', () => {
    expect(restorePlacements({ ...saved, placements: [piece(), piece({ width_m: 0 })] })).toHaveLength(1);
  });
});

type Call = { method: string; path: string; body?: unknown; options?: unknown };

function fakeApi(handlers: { get?: (path: string) => unknown; post?: (path: string, body?: unknown) => unknown }): RoomApi & { calls: Call[] } {
  const calls: Call[] = [];
  return {
    calls,
    async get(path, options) {
      calls.push({ method: 'GET', path, options });
      return handlers.get?.(path) as never;
    },
    async post(path, body, options) {
      calls.push({ method: 'POST', path, body, options });
      return handlers.post?.(path, body) as never;
    },
  };
}

describe('calls', () => {
  it('asks for corners with the typed size', async () => {
    const api = fakeApi({ get: () => ({ corners, vanishing_point: [50, 40], image_url: '/u/x.jpg' }) });
    await suggestCorners(api, uploadId, { unit: 'ft', width: 12, length: 14, height: 9 });
    expect(api.calls[0].path).toContain(uploadId);
    expect(api.calls[0].options).toMatchObject({ query: { unit: 'ft', width: 12, length: 14, height: 9 } });
  });
  it('builds a room from corners, leaving the vanishing point out when there is none', async () => {
    const api = fakeApi({ post: () => builtRaw });
    await buildRoom(api, { uploadId, unit: 'm', width: 5, length: 4, height: 2.8, corners, cornerSource: 'user' });
    const body = api.calls[0].body as Record<string, unknown>;
    expect(body).toMatchObject({ upload_id: uploadId, back_wall_corners: corners, corner_source: 'user' });
    expect('vanishing_point' in body).toBe(false);
    await expect(buildRoom(fakeApi({ post: () => ({}) }), { uploadId, unit: 'm', width: 5, length: 4, height: 2.8, corners, cornerSource: 'user' })).rejects.toThrow();
  });
  it('sends the colour with the automatic layout and marks the pieces as suggested', async () => {
    const api = fakeApi({ post: () => ({ placements: [{ ...piece(), placement_id: 'a1' }, { bad: true }], unfilled_zones: ['Z2'], zone_reasons: { Z2: 'too small', Z3: 5 } }) });
    const state = emptyState({ zones: [{ id: 'Z1', x: 0, z: 0, width_m: 2, depth_m: 2, source: 'auto' }] });
    const result = await autoLayout(api, uploadId, state, 'Living Room', 'Beige');
    expect(api.calls[0].body).toMatchObject({ category: 'Living Room', color: 'Beige', mode: 'groups', zones: [{ id: 'Z1' }] });
    expect(result.placements).toHaveLength(1);
    expect(result.placements[0].origin).toBe('suggested');
    expect(result.unfilledZones).toEqual(['Z2']);
    expect(result.zoneReasons).toEqual({ Z2: 'too small' });
    await expect(autoLayout(fakeApi({ post: () => ({}) }), 'x', emptyState(), null)).rejects.toThrow();
  });
  it('saves a layout under the scan id and loads it back', async () => {
    const api = fakeApi({ get: () => ({ layout: { room: { width: 5, length: 4, height: 2.8 }, placements: [], color: 'Grey' } }) });
    await saveLayout(api, uploadId, { room: emptyState().room, zones: [], placements: [], corners, color: 'Grey' });
    expect(api.calls[0].body).toMatchObject({ layout: { color: 'Grey' } });
    expect((await loadLayout(api, uploadId)).layout?.color).toBe('Grey');
  });
  it('tells "nothing saved" from "could not read it"', async () => {
    const notFound: RoomApi = { get: async () => { throw new ApiError('request_failed', 'none', 404); }, post: async () => undefined as never };
    const broken: RoomApi = { get: async () => { throw new ApiError('network_error', 'down', 0); }, post: async () => undefined as never };
    expect(await loadLayout(notFound, 'x')).toEqual({ layout: null, failed: false });
    expect(await loadLayout(broken, 'x')).toEqual({ layout: null, failed: true });
  });
});
