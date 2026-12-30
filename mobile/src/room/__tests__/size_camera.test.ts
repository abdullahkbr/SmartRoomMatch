import { describe, expect, it } from 'vitest';

import { cameraPosition, defaultView, MAX_ELEVATION, MIN_ELEVATION, orbitBy, panBy, topView, zoomBy, ZOOM_LIMITS } from '../camera';
import { convertInput, FT_M, parseOptionalRoomSize, parseRoomSize } from '../size';

const room = { width: 5, length: 4, height: 2.8 };
const full = (w: string, l: string, h: string) => ({ width: w, length: l, height: h });

describe('room size', () => {
  it('parses metres and feet into metres, keeping what was typed', () => {
    const m = parseRoomSize(full('3.7', '4.3', '2.8'), 'm');
    expect(m).toMatchObject({ ok: true, width: 3.7, input: { width: 3.7 } });
    const ft = parseRoomSize(full('12', '14', '9'), 'ft');
    expect(ft.ok && ft.width).toBeCloseTo(12 * FT_M);
    expect(ft.ok && ft.input.width).toBe(12);
  });
  it('enforces the backend limits and names the field', () => {
    expect(parseRoomSize(full('1', '4', '2.8'), 'm')).toMatchObject({ ok: false, field: 'width' });
    expect(parseRoomSize(full('3', '21', '2.8'), 'm')).toMatchObject({ ok: false, field: 'length' });
    expect(parseRoomSize(full('3', '4', '7'), 'm')).toMatchObject({ ok: false, field: 'height' });
    expect(parseRoomSize(full('3', '4', ''), 'm')).toMatchObject({ ok: false, field: 'height' });
    expect(parseRoomSize(full('abc', '4', '3'), 'm')).toMatchObject({ ok: false, field: 'width' });
    expect(parseRoomSize(full('0', '4', '3'), 'm')).toMatchObject({ ok: false, field: 'width' });
  });
  it('converts a typed value when the unit changes', () => {
    expect(convertInput('10', 'ft', 'm')).toBe('3');
    expect(convertInput('3', 'm', 'ft')).toBe('9.8');
    expect(convertInput('', 'm', 'ft')).toBe('');
    expect(convertInput('abc', 'm', 'ft')).toBe('abc');
    expect(convertInput('5', 'm', 'm')).toBe('5');
  });
  it('accepts an empty scanner size, needs width and length together, and the height is optional', () => {
    expect(parseOptionalRoomSize(full('', '', ''), 'm')).toEqual({ ok: true, metres: null });
    expect(parseOptionalRoomSize(full('3', '', ''), 'm')).toMatchObject({ ok: false, field: 'length' });
    expect(parseOptionalRoomSize(full('', '4', ''), 'm')).toMatchObject({ ok: false, field: 'width' });
    expect(parseOptionalRoomSize(full('3', '4', ''), 'm')).toEqual({ ok: true, metres: [3, 4, null] });
    expect(parseOptionalRoomSize(full('3', '4', '2.5'), 'm')).toEqual({ ok: true, metres: [3, 4, 2.5] });
    expect(parseOptionalRoomSize(full('3', '4', '9'), 'm')).toMatchObject({ ok: false, field: 'height' });
  });
});

describe('camera', () => {
  it('starts in front of and above the room, looking at it', () => {
    const v = defaultView(room, 0.6);
    const [x, y, z] = cameraPosition(v);
    expect(z).toBeGreaterThan(room.length);
    expect(y).toBeGreaterThan(0);
    expect(v.target[0]).toBeCloseTo(2.5);
    expect(Number.isFinite(x)).toBe(true);
  });
  it('looks almost straight down from the top view', () => {
    const v = topView(room, 1);
    expect(v.elevation).toBe(MAX_ELEVATION);
    expect(cameraPosition(v)[1]).toBeGreaterThan(v.distance * 0.99);
  });
  it('keeps the elevation between the floor and straight down', () => {
    const v = defaultView(room, 1);
    expect(orbitBy(v, 0, -10_000).elevation).toBe(MIN_ELEVATION);
    expect(orbitBy(v, 0, 10_000).elevation).toBe(MAX_ELEVATION);
    expect(orbitBy(v, 100, 0).azimuth).not.toBe(v.azimuth);
  });
  it('limits zoom in and out', () => {
    const v = defaultView(room, 1);
    const { min, max } = ZOOM_LIMITS(room);
    expect(zoomBy(v, 1000, room).distance).toBe(min);
    expect(zoomBy(v, 0.001, room).distance).toBe(max);
    expect(zoomBy(v, 2, room).distance).toBeLessThan(v.distance);
  });
  it('pans across the floor but never far from the room', () => {
    const v = defaultView(room, 1);
    expect(panBy(v, 50, 0, 600, room).target[0]).not.toBe(v.target[0]);
    const far = panBy(v, -1e7, -1e7, 600, room);
    expect(far.target[0]).toBeGreaterThanOrEqual(-room.width * 0.25);
    expect(far.target[0]).toBeLessThanOrEqual(room.width * 1.25);
    expect(far.target[1]).toBe(v.target[1]);
  });
});
