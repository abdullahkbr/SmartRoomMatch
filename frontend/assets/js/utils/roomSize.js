/** roomSize.js — the shopper's room measurements: units, parsing, validation. */

export const FT_M = 0.3048;

/** Accepted range per field, in metres. */
export const LIMITS_M = Object.freeze({
  width: [1.5, 20],
  length: [1.5, 20],
  height: [2, 6],
});

const LABELS = { width: "Width", length: "Length", height: "Ceiling height" };

/** A value in `unit` ("ft" | "m") as metres. */
export function toMetres(value, unit) {
  return unit === "ft" ? value * FT_M : value;
}

/** Metres as a value in `unit`. */
export function fromMetres(metres, unit) {
  return unit === "ft" ? metres / FT_M : metres;
}

/** Re-express a typed value when the unit switch changes. */
export function convertInput(text, from, to) {
  const value = Number(String(text).trim());
  if (String(text).trim() === "" || !Number.isFinite(value) || from === to) return text;
  return trimNumber(fromMetres(toMetres(value, from), to));
}

/** One decimal place, without a trailing ".0". */
export function trimNumber(value) {
  return value.toFixed(1).replace(/\.0$/, "");
}

/** Parse what the shopper typed. */
export function parseRoomSize(raw, unit, badInput = {}) {
  const fields = ["width", "length", "height"];
  for (const key of fields) {
    if (badInput[key]) return { metres: null, error: `${LABELS[key]} must be a number.`, field: key };
  }
  const text = Object.fromEntries(fields.map((k) => [k, String(raw[k] ?? "").trim()]));
  if (fields.every((k) => text[k] === "")) return { metres: null, error: "" };
  if (text.width === "" || text.length === "") {
    return {
      metres: null,
      error: "Enter both width and length, or leave the room size empty.",
      field: text.width === "" ? "width" : "length",
    };
  }
  const metres = {};
  for (const key of fields) {
    if (text[key] === "") { metres[key] = null; continue; }
    const value = Number(text[key]);
    if (!Number.isFinite(value)) {
      return { metres: null, error: `${LABELS[key]} must be a number.`, field: key };
    }
    if (value <= 0) {
      return { metres: null, error: `${LABELS[key]} must be greater than zero.`, field: key };
    }
    const m = toMetres(value, unit);
    const [lo, hi] = LIMITS_M[key];
    if (m < lo || m > hi) {
      const fmt = (v) => `${trimNumber(fromMetres(v, unit))} ${unit === "ft" ? "ft" : "m"}`;
      return { metres: null, error: `${LABELS[key]} must be between ${fmt(lo)} and ${fmt(hi)}.`, field: key };
    }
    metres[key] = m;
  }
  return { metres: [metres.width, metres.length, metres.height], error: "" };
}

/** "12 × 14 ft" or "3.7 × 4.3 m": the floor, in the shopper's own unit. */
export function formatFloor([width, length], unit) {
  if (unit === "ft") return `${Math.round(width / FT_M)} × ${Math.round(length / FT_M)} ft`;
  return `${width.toFixed(1)} × ${length.toFixed(1)} m`;
}
