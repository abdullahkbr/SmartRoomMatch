import { ROUTES } from "../../../config.js?v=3";
import { apiFetch } from "./apiClient.js?v=2";
import { SESSION_KEY, parseSession, sessionFromReply } from "../utils/accountLogic.js?v=1";

// Same server as the orders: /api/orders -> /api/account
const BASE = ROUTES.orders.replace(/\/orders$/, "/account");

/** Fired on document when the shopper signs in or out (or a session is found to be over). */
export const ACCOUNT_CHANGED = "account:changed";

function changed() {
  try {
    document.dispatchEvent(new CustomEvent(ACCOUNT_CHANGED));
  } catch {
    /* no document (tests) */
  }
}

/** The signed-in session {token, name, email, expires_at}, or null. An expired one is dropped. */
export function getSession() {
  let raw = null;
  try {
    raw = localStorage.getItem(SESSION_KEY);
  } catch {
    return null;
  }
  const session = parseSession(raw);
  if (!session && raw) {
    try {
      localStorage.removeItem(SESSION_KEY);
    } catch {
      /* ignore */
    }
  }
  return session;
}

function storeSession(reply) {
  try {
    localStorage.setItem(SESSION_KEY, sessionFromReply(reply));
  } catch {
    throw new Error("Your browser is blocking storage, so you cannot stay signed in here.");
  }
  changed();
}

export function clearSession() {
  try {
    localStorage.removeItem(SESSION_KEY);
  } catch {
    /* ignore */
  }
  changed();
}

const json = (method, body) => ({
  method,
  headers: { "Content-Type": "application/json" },
  body: body === undefined ? undefined : JSON.stringify(body),
});

/** A request with the session token. A 401 means the session is over: forget it everywhere. */
async function authed(path, options = {}) {
  const session = getSession();
  if (!session) {
    const err = new Error("Please sign in.");
    err.status = 401;
    throw err;
  }
  try {
    return await apiFetch(`${BASE}${path}`, {
      ...options,
      headers: { ...(options.headers || {}), Authorization: `Bearer ${session.token}` },
    });
  } catch (err) {
    if (err?.status === 401) clearSession();
    throw err;
  }
}

export async function register({ name, email, password }) {
  const reply = await apiFetch(`${BASE}/register`, json("POST", { name, email, password }));
  storeSession(reply);
  return reply.customer;
}

export async function login({ email, password }) {
  const reply = await apiFetch(`${BASE}/login`, json("POST", { email, password }));
  storeSession(reply);
  return reply.customer;
}

/** Sign out here; the server is told too, but being offline never keeps you signed in. */
export async function logout() {
  try {
    await authed("/logout", { method: "POST" });
  } catch {
    /* the session is dropped below either way */
  }
  clearSession();
}

export const fetchMe = () => authed("/me");
export const updateName = (name) => authed("/me", json("PATCH", { name }));
export const changePassword = (current_password, new_password) =>
  authed("/password", json("POST", { current_password, new_password }));

export const listFavorites = () => authed("/favorites");
export const addFavorite = (id) => authed(`/favorites/${encodeURIComponent(id)}`, { method: "PUT" });
export const removeFavorite = (id) => authed(`/favorites/${encodeURIComponent(id)}`, { method: "DELETE" });

export const listDesigns = () => authed("/designs");
export const getDesign = (id) => authed(`/designs/${encodeURIComponent(id)}`);
export const saveDesign = ({ name, upload_id, layout }) => authed("/designs", json("POST", { name, upload_id, layout }));
export const updateDesign = (id, patch) => authed(`/designs/${encodeURIComponent(id)}`, json("PUT", patch));
export const deleteDesign = (id) => authed(`/designs/${encodeURIComponent(id)}`, { method: "DELETE" });
