import { describe, expect, it } from 'vitest';

import { ApiError } from '../../api/errors';
import { cleanDesignName, createDesign, defaultDesignName, deleteDesign, getDesign, listDesigns, parseDesign, parseSummary, roomText, updateDesign, type DesignsApi } from '../api';

const uploadId = 'cd'.repeat(16);
const layout = {
  room: { width: 5, length: 4, height: 2.8 },
  zones: [{ id: 'Z1', x: 0, z: 0, width_m: 2, depth_m: 2, source: 'auto' }],
  placements: [{ placement_id: 'f7', product_id: 3, name: 'Sofa', category: 'Living Room', subcategory: 'sofas', price: 100, zone_id: 'Z1', x: 1, z: 1, rotation_deg: 90, width_m: 2, depth_m: 1, height_m: 0.9 }],
  corners: [[1, 1], [9, 1], [9, 8], [1, 8]],
  color: 'Beige',
};
const summaryRaw = { id: 12, name: 'Living room', upload_id: uploadId, pieces: 1, room: { width: 5, length: 4, height: 2.8 }, created_at: '2026-12-01T10:00:00', updated_at: null };
const designRaw = { ...summaryRaw, layout };

type Call = { method: string; path: string; body?: unknown };
function fakeApi(reply: unknown): DesignsApi & { calls: Call[] } {
  const calls: Call[] = [];
  const answer = (method: string) => async (path: string, body?: unknown) => {
    calls.push({ method, path, body });
    if (reply instanceof Error) throw reply;
    return reply as never;
  };
  return { calls, get: answer('GET'), post: answer('POST'), put: answer('PUT'), delete: answer('DELETE') } as unknown as DesignsApi & { calls: Call[] };
}

describe('reading designs', () => {
  it('reads a summary and hides what the backend did not send', () => {
    const s = parseSummary(summaryRaw)!;
    expect(s).toMatchObject({ id: 12, name: 'Living room', uploadId, pieces: 1, room: { width: 5, length: 4, height: 2.8 }, createdAt: '2026-12-01T10:00:00', updatedAt: null });
    const bare = parseSummary({ id: 1, name: 'x', upload_id: uploadId })!;
    expect(bare).toMatchObject({ pieces: 0, room: null, createdAt: null });
  });
  it('refuses a summary that is not one', () => {
    expect(parseSummary({ ...summaryRaw, id: 0 })).toBeNull();
    expect(parseSummary({ ...summaryRaw, upload_id: 'nope' })).toBeNull();
    expect(parseSummary({ ...summaryRaw, name: 4 })).toBeNull();
    expect(parseSummary(null)).toBeNull();
  });
  it('reads the full design with every placement id, rotation, zone, corner and the colour', () => {
    const d = parseDesign(designRaw)!;
    expect(d.layout.placements[0]).toMatchObject({ placement_id: 'f7', product_id: 3, rotation_deg: 90, zone_id: 'Z1' });
    expect(d.layout.zones[0].id).toBe('Z1');
    expect(d.layout.corners).toEqual(layout.corners);
    expect(d.layout.color).toBe('Beige');
    expect(d.layout.room).toEqual(layout.room);
  });
  it('has no design when its layout has no room size', () => {
    expect(parseDesign({ ...summaryRaw, layout: { placements: [] } })).toBeNull();
    expect(parseDesign(summaryRaw)).toBeNull();
  });
});

describe('the five operations', () => {
  it('lists the designs, skipping unreadable ones', async () => {
    const api = fakeApi([summaryRaw, { junk: true }]);
    expect(await listDesigns(api)).toHaveLength(1);
    expect(api.calls[0]).toMatchObject({ method: 'GET', path: '/api/account/designs' });
    await expect(listDesigns(fakeApi({ not: 'a list' }))).rejects.toMatchObject({ code: 'invalid_response' });
  });
  it('opens one design by id, and refuses a reply for a different one', async () => {
    const api = fakeApi(designRaw);
    expect((await getDesign(api, 12)).name).toBe('Living room');
    expect(api.calls[0]).toMatchObject({ method: 'GET', path: '/api/account/designs/12' });
    await expect(getDesign(fakeApi(designRaw), 99)).rejects.toMatchObject({ code: 'invalid_response' });
  });
  it('creates a design with its name, scan and layout', async () => {
    const api = fakeApi(designRaw);
    const d = await createDesign(api, { name: 'Living room', uploadId, layout: parseDesign(designRaw)!.layout });
    expect(d.id).toBe(12);
    expect(api.calls[0]).toMatchObject({ method: 'POST', path: '/api/account/designs', body: { name: 'Living room', upload_id: uploadId, layout: { color: 'Beige' } } });
  });
  it('updates by id with only what changed', async () => {
    const api = fakeApi({ ...designRaw, name: 'New name' });
    const d = await updateDesign(api, 12, { name: 'New name' });
    expect(d.name).toBe('New name');
    expect(api.calls[0]).toMatchObject({ method: 'PUT', path: '/api/account/designs/12', body: { name: 'New name' } });
    expect('layout' in (api.calls[0].body as object)).toBe(false);
  });
  it('deletes by id and passes failures on', async () => {
    const api = fakeApi(null);
    await deleteDesign(api, 12);
    expect(api.calls[0]).toMatchObject({ method: 'DELETE', path: '/api/account/designs/12' });
    await expect(deleteDesign(fakeApi(new ApiError('request_failed', 'Design not found.', 404)), 12)).rejects.toMatchObject({ status: 404, message: 'Design not found.' });
  });
});

describe('names and text', () => {
  it('cleans a name the way the backend does', () => {
    expect(cleanDesignName('  My   room ')).toEqual({ ok: true, name: 'My room' });
    expect(cleanDesignName('   ')).toMatchObject({ ok: false });
    expect(cleanDesignName('x'.repeat(100))).toMatchObject({ ok: true });
    expect(cleanDesignName('x'.repeat(101))).toMatchObject({ ok: false });
    expect(cleanDesignName('bad\u0007name')).toMatchObject({ ok: false });
  });
  it('gives a dated default name', () => {
    expect(defaultDesignName(new Date(2026, 11, 28))).toBe('Room design, 28 Dec 2026');
  });
  it('shows the room size only when there is one', () => {
    expect(roomText({ width: 4.25, length: 5.1, height: 2.8 })).toBe('4.3 × 5.1 m');
    expect(roomText(null)).toBe('');
  });
});
