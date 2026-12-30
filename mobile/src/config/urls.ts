/**
 * URL helpers for the two base addresses the app needs (the FastAPI backend and
 * the existing website). Pure functions: no React Native or Expo imports, so
 * they behave the same in the app and in a plain test.
 */

const PLACEHOLDER = /YOUR_|<|>|\s/i;

/** localhost in any spelling: from a phone this is the phone itself, never the PC. */
const LOCAL_HOST = /^(localhost|0\.0\.0\.0|127(\.\d{1,3}){3}|\[?::1\]?)$/i;

/** http(s)://host[:port][/path], with no query or fragment. */
const BASE_URL = /^(https?):\/\/(\[[^\]]+\]|[^/:?#\s]+)(?::(\d{1,5}))?(\/[^?#\s]*)?$/i;

/** Trim, and drop trailing slashes, so "http://pc:8000/" and "http://pc:8000" are one value. */
export function normalizeBaseUrl(raw: string | undefined | null): string {
  return (raw ?? '').trim().replace(/\/+$/, '');
}

/** Why this base URL cannot work from a phone, or null when it looks usable. */
export function baseUrlProblem(name: string, url: string): string | null {
  if (!url) return `${name} is not set.`;
  if (PLACEHOLDER.test(url)) return `${name} still contains the placeholder from .env.example. Put your PC's LAN address in .env.`;
  const m = BASE_URL.exec(url);
  if (!m) return `${name} is not a valid http:// or https:// address.`;
  if (LOCAL_HOST.test(m[2])) {
    return `${name} points at ${m[2]}, which on a phone is the phone itself. Use your PC's LAN address.`;
  }
  const port = m[3] ? Number(m[3]) : null;
  if (port !== null && (port < 1 || port > 65535)) return `${name} has an invalid port.`;
  return null;
}

/** Join a base URL and a path ("/api/products"), whatever slashes either has. */
export function joinUrl(base: string, path: string): string {
  return `${normalizeBaseUrl(base)}/${path.replace(/^\/+/, '')}`;
}

/** Add ?a=1&b=2 for the values that are set (null and undefined are left out). */
export function withQuery(url: string, query?: Record<string, string | number | boolean | null | undefined>): string {
  if (!query) return url;
  const parts: string[] = [];
  for (const [key, value] of Object.entries(query)) {
    if (value === null || value === undefined) continue;
    parts.push(`${encodeURIComponent(key)}=${encodeURIComponent(String(value))}`);
  }
  if (!parts.length) return url;
  return `${url}${url.includes('?') ? '&' : '?'}${parts.join('&')}`;
}

/**
 * An address the backend hands out as "./assets/products/x.jpg" (relative to the
 * website, which serves the images and 3D models) made absolute against the
 * website's base URL. Absolute http(s) addresses pass through unchanged.
 */
export function resolveWebAsset(webBase: string, path: string): string {
  if (/^https?:\/\//i.test(path)) return path;
  return joinUrl(webBase, path.replace(/^\.\//, ''));
}
