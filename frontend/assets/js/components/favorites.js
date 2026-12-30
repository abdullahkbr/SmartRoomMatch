/** favorites.js — the shopper's favourites.

A guest's list lives in this browser. A signed-in customer's list lives in
their account (the server is the truth; this browser keeps a copy so the hearts
and counts answer at once). The two are kept apart: signing in never reads,
changes or deletes the guest list, and signing out brings it back untouched.
*/
import { add, remove, toggle, has, normalize } from "../utils/favoritesLogic.js";
import {
  ACCOUNT_CHANGED,
  addFavorite,
  getSession,
  listFavorites,
  removeFavorite,
} from "../api/accountApi.js?v=1";

const GUEST_KEY = "srm_favorites";
const ACCOUNT_KEY = "srm_favorites_account";

/** Which stored list is in use right now. */
const storageKey = () => (getSession() ? ACCOUNT_KEY : GUEST_KEY);

function load() {
  try {
    return normalize(JSON.parse(localStorage.getItem(storageKey())));
  } catch {
    return [];
  }
}
function save(list) {
  try {
    localStorage.setItem(storageKey(), JSON.stringify(list));
    return true;
  } catch {
    return false; // storage blocked or full: the caller says so
  }
}
function notify() {
  try {
    document.dispatchEvent(new CustomEvent("favorites:changed"));
  } catch {}
}

/** Replace the copy of the account list with what the server has. */
async function syncFromServer() {
  if (!getSession()) return false;
  try {
    const res = await listFavorites();
    if (!getSession()) return false; // signed out meanwhile
    localStorage.setItem(ACCOUNT_KEY, JSON.stringify(normalize(res?.ids)));
    notify();
    return true;
  } catch {
    return false; // offline or session over: the copy stays as it was
  }
}

/** Tell the server about one change; if it refuses or cannot be reached, show the server's truth again. */
function pushToServer(id, wanted) {
  if (!getSession()) return;
  (wanted ? addFavorite(id) : removeFavorite(id)).catch(() => syncFromServer());
}

try {
  window.addEventListener("storage", (e) => {
    if (e.key === GUEST_KEY || e.key === ACCOUNT_KEY || e.key === null) notify();
  });
} catch {}
try {
  // Signing in or out changes which list is shown.
  document.addEventListener(ACCOUNT_CHANGED, () => {
    notify();
    syncFromServer();
  });
  if (getSession()) syncFromServer();
} catch {}

export const favorites = {
  get ids() {
    return load();
  },
  get count() {
    return load().length;
  },
  has: (id) => has(load(), id),
  /** Fetch the account list now (for pages that must show it up to date). */
  sync: syncFromServer,

  /** {favorite, full, saved}: the state after the call. */
  toggle(id) {
    const was = has(load(), id);
    const r = toggle(load(), id);
    const saved = save(r.list);
    if (saved) {
      notify();
      // Only a real change goes to the account (a full list changes nothing).
      if (was || r.favorite) pushToServer(id, r.favorite);
    }
    return { favorite: saved && r.favorite, full: r.full, saved };
  },
  add(id) {
    const r = add(load(), id);
    if (r.changed && save(r.list)) {
      notify();
      pushToServer(id, true);
    }
    return r;
  },
  remove(id) {
    const r = remove(load(), id);
    if (r.changed && save(r.list)) {
      notify();
      pushToServer(id, false);
    }
    return r;
  },
};
