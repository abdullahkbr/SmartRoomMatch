import { describe, expect, it } from 'vitest';

import { ApiError } from '../../api/errors';
import { classifyScanError, describeRoomSize, fetchStage, fitLabel, newProgressId, parseScan, stageStep, stageText, uploadScan, type ScanApi } from '../analysis';
import { formatSize, imageProblem, MAX_UPLOAD_BYTES, resolveMimeType, TOO_LARGE_MESSAGE, UNSUPPORTED_MESSAGE, uploadFileName } from '../image';
import { createScanSession } from '../session';
import type { ScanResult } from '../analysis';

const uploadId = 'ab'.repeat(16);
const scanRaw = {
  upload_id: uploadId,
  filename: 'room.jpg',
  original_image_url: '/uploads/x_original.jpg',
  processed_image_url: '/processed/x_processed.jpg',
  markers: { found: false, count: 0, ids: [] },
  message: 'No ArUco markers detected.',
  scene_analysis: {
    image_quality: { status: 'low', message: 'Small photo' },
    room_space: { calibration_mode: 'estimated_contextual', is_metric_reliable: false, user_guidance_message: 'Add a marker', dimensions: { length_cm: 420, width_cm: 310, area_cm2: 1, margin_of_error_pct: 12 }, warnings: ['Rough', 4] },
    objects: [{ label: 'sofa', kind: 'physical', confidence: 0.8 }, { label: '', kind: 'x' }, { label: 'lamp', kind: 'physical' }],
    recommendations: [
      { id: 3, name: 'Oak Sofa', category: 'Living Room', subcategory: 'sofas', price: 500, image_url: './a.png', stock: 4, fit_status: 'fits', width_cm: 200, depth_cm: 90, height_cm: 80, similarity: 0.9 },
      { id: 'bad', name: 'x', price: 1 },
      { id: 4, name: 'No price' },
    ],
  },
};

describe('image checks', () => {
  it('accepts JPEG, PNG and WebP, and refuses other types', () => {
    expect(resolveMimeType('image/jpeg', null)).toBe('image/jpeg');
    expect(resolveMimeType('image/jpg', null)).toBe('image/jpeg');
    expect(resolveMimeType('image/webp', null)).toBe('image/webp');
    expect(resolveMimeType('image/heic', 'a.heic')).toBeNull();
    expect(resolveMimeType('image/gif', null)).toBeNull();
  });
  it('falls back to the file extension only when no type was reported', () => {
    expect(resolveMimeType(undefined, 'file:///a/b/photo.PNG?x=1')).toBe('image/png');
    expect(resolveMimeType('', 'photo.jpeg')).toBe('image/jpeg');
    expect(resolveMimeType(null, 'photo')).toBeNull();
    expect(resolveMimeType(null, 'photo.bmp')).toBeNull();
  });
  it('names the upload with an extension the backend accepts', () => {
    expect(uploadFileName('image/png')).toBe('room-scan.png');
    expect(uploadFileName('image/jpeg')).toBe('room-scan.jpg');
    expect(uploadFileName('image/webp')).toBe('room-scan.webp');
  });
  it('refuses a photo that is too large, empty, unreadable or of an unsupported type', () => {
    const ok = { mimeType: 'image/jpeg', size: 1000, width: 100, height: 100 };
    expect(imageProblem(ok)).toBeNull();
    expect(imageProblem({ ...ok, size: null })).toBeNull();
    expect(imageProblem({ ...ok, size: MAX_UPLOAD_BYTES })).toBeNull();
    expect(imageProblem({ ...ok, size: MAX_UPLOAD_BYTES + 1 })).toBe(TOO_LARGE_MESSAGE);
    expect(imageProblem({ ...ok, size: 0 })).toContain('could not be read');
    expect(imageProblem({ ...ok, width: 0 })).toContain('could not be read');
    expect(imageProblem({ ...ok, mimeType: 'image/heic' })).toBe(UNSUPPORTED_MESSAGE);
  });
  it('formats sizes', () => {
    expect(formatSize(2 * 1024 * 1024)).toBe('2.0 MB');
    expect(formatSize(512)).toBe('1 KB');
    expect(formatSize(300 * 1024)).toBe('300 KB');
  });
});

describe('reading the analysis', () => {
  it('keeps only what the backend sent, and drops what it cannot read', () => {
    const scan = parseScan(scanRaw)!;
    expect(scan.uploadId).toBe(uploadId);
    expect(scan.quality).toEqual({ status: 'low', message: 'Small photo' });
    expect(scan.roomSpace).toMatchObject({ mode: 'estimated_contextual', isMetricReliable: false, lengthCm: 420, widthCm: 310, marginPct: 12, warnings: ['Rough'] });
    expect(scan.objects.map((o) => [o.label, o.confidence])).toEqual([['sofa', 0.8], ['lamp', null]]);
    expect(scan.recommendations).toHaveLength(1);
    expect(scan.recommendations[0]).toMatchObject({ id: 3, name: 'Oak Sofa', price: 500, stock: 4, fitStatus: 'fits', fitWarning: null, widthCm: 200 });
  });
  it('has no room size or quality when the backend gave none', () => {
    const scan = parseScan({ ...scanRaw, scene_analysis: {} })!;
    expect(scan.roomSpace).toBeNull();
    expect(scan.quality).toBeNull();
    expect(scan.recommendations).toEqual([]);
    expect(describeRoomSize({ mode: 'x', isMetricReliable: true, guidance: '', lengthCm: null, widthCm: null, marginPct: null, warnings: [] })).toBeNull();
  });
  it('refuses a reply that is not a scan', () => {
    expect(parseScan(null)).toBeNull();
    expect(parseScan({ ...scanRaw, upload_id: 'short' })).toBeNull();
    expect(parseScan({ upload_id: uploadId })).toBeNull();
  });
  it('describes a measured and an estimated room size differently', () => {
    const base = { mode: 'x', guidance: '', lengthCm: 420.4, widthCm: 310, marginPct: 12.4, warnings: [] };
    expect(describeRoomSize({ ...base, isMetricReliable: true })).toBe('About 420 × 310 cm (±12%)');
    expect(describeRoomSize({ ...base, isMetricReliable: false })).toBe('Rough estimate: 420 × 310 cm (±12%)');
  });
  it('words the fit status', () => {
    expect(fitLabel('fits')).toMatchObject({ tone: 'good' });
    expect(fitLabel('tight')).toMatchObject({ tone: 'warn' });
    expect(fitLabel('too_large')).toMatchObject({ tone: 'bad' });
    expect(fitLabel(null)).toBeNull();
    expect(fitLabel('unknown')).toBeNull();
  });
});

describe('sending a scan', () => {
  it('makes a progress id the backend accepts', () => {
    const id = newProgressId();
    expect(id).toMatch(/^[A-Za-z0-9-]{8,64}$/);
    expect(newProgressId()).not.toBe(id);
    expect(newProgressId(() => 0)).toBe('0'.repeat(32));
  });
  function fakeApi(reply: unknown) {
    const calls: { path: string; file: unknown; options: Record<string, unknown> }[] = [];
    const api = {
      async upload(path: string, file: unknown, options: Record<string, unknown>) {
        calls.push({ path, file, options });
        return reply;
      },
      async get() {
        return reply;
      },
    } as unknown as ScanApi;
    return { api, calls };
  }
  it('sends the file with the colour, the room size and the progress id', async () => {
    const { api, calls } = fakeApi(scanRaw);
    const scan = await uploadScan(api, { uri: 'file:///a.jpg', name: 'room-scan.jpg', type: 'image/jpeg' }, { category: 'Living Room', color: 'Beige', roomM: [3.7, 4.3, 2.8], roomUnit: 'ft', progressId: 'p'.repeat(32) });
    expect(scan.uploadId).toBe(uploadId);
    expect(calls[0].path).toBe('/api/upload');
    expect(calls[0].options.fields).toEqual({
      category: 'Living Room',
      color: 'Beige',
      room_width_m: '3.700',
      room_length_m: '4.300',
      room_height_m: '2.800',
      room_unit: 'ft',
      progress_id: 'p'.repeat(32),
    });
  });
  it('leaves out what was not chosen', async () => {
    const { api, calls } = fakeApi(scanRaw);
    await uploadScan(api, { uri: 'u', name: 'n.jpg', type: 'image/jpeg' }, { progressId: 'p'.repeat(32) });
    expect(calls[0].options.fields).toEqual({ category: undefined, color: undefined, room_width_m: undefined, room_length_m: undefined, room_height_m: undefined, room_unit: undefined, progress_id: 'p'.repeat(32) });
    await uploadScan(api, { uri: 'u', name: 'n.jpg', type: 'image/jpeg' }, { roomM: [3, 4, null], progressId: 'p'.repeat(32) });
    expect(calls[1].options.fields).toMatchObject({ room_height_m: undefined, room_unit: 'm' });
  });
  it('treats an unreadable reply as a failure, never a result', async () => {
    const { api } = fakeApi({ nope: true });
    await expect(uploadScan(api, { uri: 'u', name: 'n.jpg', type: 'image/jpeg' }, { progressId: 'p'.repeat(32) })).rejects.toMatchObject({ code: 'invalid_response' });
  });
});

describe('progress', () => {
  it('reads the stage the server reports, and nothing when it does not know the scan', async () => {
    const api = { get: async () => ({ stage: 'mapping', stages: ['queued', 'validating', 'detecting', 'mapping', 'recommending', 'finishing', 'done'], done: false, failed: false }) } as unknown as ScanApi;
    const stage = await fetchStage(api, 'p'.repeat(32));
    expect(stage?.stage).toBe('mapping');
    expect(stageStep('mapping', stage!.stages)).toEqual({ step: 4, of: 6 });
    expect(stageStep('done', stage!.stages)).toBeNull();
    const missing = { get: async () => { throw new ApiError('request_failed', 'none', 404); } } as unknown as ScanApi;
    expect(await fetchStage(missing, 'x')).toBeNull();
    expect(await fetchStage({ get: async () => ({ stage: 5 }) } as unknown as ScanApi, 'x')).toBeNull();
  });
  it('has wording for each stage and a fallback', () => {
    expect(stageText('queued')).toContain('Waiting');
    expect(stageText('whatever')).toBe('Analysing your room…');
  });
});

describe('failures', () => {
  it('tells the failures apart', () => {
    expect(classifyScanError(new ApiError('aborted', 'x'))).toEqual({ kind: 'cancelled' });
    expect(classifyScanError(new ApiError('network_error', 'x'))).toMatchObject({ kind: 'offline' });
    expect(classifyScanError(new ApiError('timeout', 'x'))).toMatchObject({ kind: 'timeout' });
    expect(classifyScanError(new ApiError('invalid_response', 'unreadable'))).toMatchObject({ kind: 'unreadable', message: 'unreadable' });
    expect(classifyScanError(new ApiError('x', "'image/gif' is not supported.", 400))).toEqual({ kind: 'rejected', message: "'image/gif' is not supported." });
    expect(classifyScanError(new ApiError('x', 'big', 413))).toMatchObject({ kind: 'rejected' });
    expect(classifyScanError(new ApiError('x', 'boom', 500))).toMatchObject({ kind: 'server' });
    expect(classifyScanError(new ApiError('x', 'expired', 401))).toMatchObject({ kind: 'rejected' });
    expect(classifyScanError(new Error('?'))).toMatchObject({ kind: 'server' });
  });
});

describe('the scan session', () => {
  const result = parseScan(scanRaw) as ScanResult;
  const photo = { uri: 'file:///a.jpg', width: 100, height: 100, mimeType: 'image/jpeg', size: 10, source: 'gallery' as const };

  it('holds the photo and the result for one customer', () => {
    const s = createScanSession();
    s.setOwner(7);
    s.pick(7, photo);
    expect(s.getState().picked).toBe(photo);
    s.finish(7, result, photo.uri, { category: 'Living Room', color: 'Beige', roomSize: null });
    expect(s.getState()).toMatchObject({ ownerId: 7, resultImageUri: photo.uri, choices: { color: 'Beige' } });
    expect(s.getState().result?.uploadId).toBe(uploadId);
  });
  it('drops an old result and its choices when a new photo is picked', () => {
    const s = createScanSession();
    s.pick(7, photo);
    s.finish(7, result, photo.uri, { category: null, color: 'Beige', roomSize: null });
    s.pick(7, { ...photo, uri: 'file:///b.jpg' });
    expect(s.getState()).toMatchObject({ result: null, resultImageUri: null, choices: null });
    expect(s.getState().picked?.uri).toBe('file:///b.jpg');
  });
  it('clears everything for another customer or a sign-out', () => {
    const s = createScanSession();
    s.pick(7, photo);
    s.finish(7, result, photo.uri);
    s.setOwner(8);
    expect(s.getState()).toMatchObject({ ownerId: 8, picked: null, result: null, choices: null });
    s.pick(8, photo);
    s.setOwner(null);
    expect(s.getState()).toMatchObject({ ownerId: null, picked: null });
  });
  it('ignores a result that arrives for a customer who is no longer signed in', () => {
    const s = createScanSession();
    s.pick(7, photo);
    s.setOwner(8);
    s.finish(7, result, photo.uri);
    expect(s.getState().result).toBeNull();
  });
  it('clear() forgets the photo but keeps the owner, and tells listeners', () => {
    const s = createScanSession();
    let calls = 0;
    const off = s.subscribe(() => calls++);
    s.pick(7, photo);
    s.clear();
    expect(s.getState()).toMatchObject({ ownerId: 7, picked: null });
    off();
    s.pick(7, photo);
    expect(calls).toBe(2);
  });
});
