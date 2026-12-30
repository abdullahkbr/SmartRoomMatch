/** accountLogic.js — the account rules that need no browser: stored session, form checks, links. */

export const SESSION_KEY = "rf_customer_session";
export const PASSWORD_MIN = 8;
export const PASSWORD_MAX = 128;

/**
 * The stored session, or null when it is missing, malformed or past its expiry.
 * Stored as JSON {token, expires_at (ms since 1970), name, email}.
 */
export function parseSession(raw, now = Date.now()) {
  if (!raw) return null;
  let s;
  try {
    s = JSON.parse(raw);
  } catch {
    return null;
  }
  if (!s || typeof s !== "object") return null;
  if (typeof s.token !== "string" || !/^rfc_[A-Za-z0-9_-]{20,190}$/.test(s.token)) return null;
  if (!Number.isFinite(s.expires_at) || s.expires_at <= now) return null;
  return {
    token: s.token,
    expires_at: s.expires_at,
    name: typeof s.name === "string" ? s.name : "",
    email: typeof s.email === "string" ? s.email : "",
  };
}

/** What to keep from the server's sign-in reply (the token is the only secret). */
export function sessionFromReply(reply) {
  const expires = Date.parse(reply?.expires_at);
  return JSON.stringify({
    token: reply?.token,
    expires_at: Number.isFinite(expires) ? expires : 0,
    name: reply?.customer?.name ?? "",
    email: reply?.customer?.email ?? "",
  });
}

/** The first thing wrong with a password, or "" (the server checks again). */
export function passwordProblem(password, email = "") {
  if (password.length < PASSWORD_MIN) return `Use at least ${PASSWORD_MIN} characters.`;
  if (password.length > PASSWORD_MAX) return `Use at most ${PASSWORD_MAX} characters.`;
  if (email && password.trim().toLowerCase() === email.trim().toLowerCase())
    return "The password must not be your e-mail address.";
  return "";
}

export const looksLikeEmail = (v) => /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(String(v).trim());

/** Where "Open" takes a saved design: the room view for its scan, loading this design. */
export function designUrl(design) {
  const id = Number(design?.id);
  if (!/^[0-9a-f]{32}$/.test(String(design?.upload_id)) || !Number.isInteger(id) || id < 1) return null;
  return `./room-view.html?upload_id=${design.upload_id}&design=${id}`;
}

/** "4.2 × 5.1 m" from a design's room, or "". */
export function roomText(room) {
  const w = Number(room?.width), l = Number(room?.length);
  return w > 0 && l > 0 ? `${w.toFixed(1)} × ${l.toFixed(1)} m` : "";
}

/** A name for a new design when the shopper gives none. */
export function defaultDesignName(now = new Date()) {
  return `Room design, ${now.toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" })}`;
}
