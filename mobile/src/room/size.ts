/** The room measurements a shopper types: units, limits and parsing. Port of the website's utils/roomSize.js. Pure. */
export const FT_M = 0.3048;

/** Accepted range per field, in metres (the backend's own limits, room3d.py / upload.py). */
export const LIMITS_M = { width: [1.5, 20], length: [1.5, 20], height: [2, 6] } as const;
export type Unit = 'ft' | 'm';
export type Field = 'width' | 'length' | 'height';
const LABELS: Record<Field, string> = { width: 'Width', length: 'Length', height: 'Ceiling height' };

export const toMetres = (value: number, unit: Unit): number => (unit === 'ft' ? value * FT_M : value);
export const fromMetres = (metres: number, unit: Unit): number => (unit === 'ft' ? metres / FT_M : metres);
export const trimNumber = (value: number): string => value.toFixed(1).replace(/\.0$/, '');

/** Re-express a typed value when the unit switch changes. */
export function convertInput(text: string, from: Unit, to: Unit): string {
  const value = Number(text.trim());
  if (text.trim() === '' || !Number.isFinite(value) || from === to) return text;
  return trimNumber(fromMetres(toMetres(value, from), to));
}

export type RoomSizeResult = { ok: true; width: number; length: number; height: number; unit: Unit; input: { width: number; length: number; height: number } } | { ok: false; error: string; field: Field };

/** All three sizes are needed to build the 3D room (the backend's build takes all of them). */
export function parseRoomSize(raw: Record<Field, string>, unit: Unit): RoomSizeResult {
  const out: Partial<Record<Field, { typed: number; m: number }>> = {};
  for (const key of ['width', 'length', 'height'] as const) {
    const text = raw[key].trim();
    if (text === '') return { ok: false, error: `Enter the ${LABELS[key].toLowerCase()}.`, field: key };
    const value = Number(text);
    if (!Number.isFinite(value)) return { ok: false, error: `${LABELS[key]} must be a number.`, field: key };
    if (value <= 0) return { ok: false, error: `${LABELS[key]} must be greater than zero.`, field: key };
    const m = toMetres(value, unit);
    const [lo, hi] = LIMITS_M[key];
    if (m < lo || m > hi) {
      const fmt = (v: number) => `${trimNumber(fromMetres(v, unit))} ${unit}`;
      return { ok: false, error: `${LABELS[key]} must be between ${fmt(lo)} and ${fmt(hi)}.`, field: key };
    }
    out[key] = { typed: value, m };
  }
  const { width, length, height } = out as Record<Field, { typed: number; m: number }>;
  return { ok: true, width: width.m, length: length.m, height: height.m, unit, input: { width: width.typed, length: length.typed, height: height.typed } };
}

export type OptionalSizeResult = { ok: true; metres: [number, number, number | null] | null } | { ok: false; error: string; field: Field };

/** The size typed on the scanner: all empty is fine; width and length go together; the height is optional. (Port of the website's parseRoomSize.) */
export function parseOptionalRoomSize(raw: Record<Field, string>, unit: Unit): OptionalSizeResult {
  const text = { width: raw.width.trim(), length: raw.length.trim(), height: raw.height.trim() };
  if (!text.width && !text.length && !text.height) return { ok: true, metres: null };
  if (!text.width || !text.length) return { ok: false, error: 'Enter both width and length, or leave the room size empty.', field: text.width ? 'length' : 'width' };
  const metres: Partial<Record<Field, number | null>> = {};
  for (const key of ['width', 'length', 'height'] as const) {
    if (text[key] === '') {
      metres[key] = null;
      continue;
    }
    const value = Number(text[key]);
    if (!Number.isFinite(value) || value <= 0) return { ok: false, error: `${LABELS[key]} must be a number greater than zero.`, field: key };
    const m = toMetres(value, unit);
    const [lo, hi] = LIMITS_M[key];
    if (m < lo || m > hi) return { ok: false, error: `${LABELS[key]} must be between ${trimNumber(fromMetres(lo, unit))} and ${trimNumber(fromMetres(hi, unit))} ${unit}.`, field: key };
    metres[key] = m;
  }
  return { ok: true, metres: [metres.width as number, metres.length as number, metres.height ?? null] };
}
