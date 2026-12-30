/** favoritesLogic.js — the rules of the favourites list, with no browser in it. */

export const MAX_FAVORITES = 100;

/** "7" and 7 are the same product (ids come back as strings from the DOM). */
export function toId(value) {
  if (typeof value === "number") {
    return Number.isInteger(value) && value >= 1 && value <= 2147483647 ? value : null;
  }
  if (typeof value === "string" && /^\d{1,10}$/.test(value.trim())) {
    const n = Number(value.trim());
    return n >= 1 && n <= 2147483647 ? n : null;
  }
  return null;
}

/** Whatever was stored → a clean list: valid ids only, no duplicates, capped. */
export function normalize(raw) {
  if (!Array.isArray(raw)) return [];
  const seen = new Set();
  const out = [];
  for (const v of raw) {
    const id = toId(v);
    if (id !== null && !seen.has(id)) {
      seen.add(id);
      out.push(id);
    }
  }
  return out.slice(0, MAX_FAVORITES);
}

export const has = (list, id) => normalize(list).includes(toId(id));

/** {list, changed, full}. Adding one already there changes nothing. */
export function add(list, id) {
  const current = normalize(list);
  const n = toId(id);
  if (n === null || current.includes(n)) return { list: current, changed: false, full: false };
  if (current.length >= MAX_FAVORITES) return { list: current, changed: false, full: true };
  return { list: [...current, n], changed: true, full: false };
}

export function remove(list, id) {
  const current = normalize(list);
  const n = toId(id);
  const next = current.filter((x) => x !== n);
  return { list: next, changed: next.length !== current.length };
}

/** Add if absent, remove if present. {list, favorite, full} */
export function toggle(list, id) {
  if (has(list, id)) {
    const r = remove(list, id);
    return { list: r.list, favorite: false, full: false };
  }
  const r = add(list, id);
  return { list: r.list, favorite: r.changed, full: r.full };
}

/** Split saved ids into what the server still has and what it does not. */
export function partition(ids, results) {
  const available = [], gone = [], unknown = [];
  ids.forEach((id, i) => {
    const r = results[i];
    if (r && typeof r === "object") available.push(r);
    else if (r === null) gone.push(id);
    else unknown.push(id);
  });
  return { available, gone, unknown };
}
