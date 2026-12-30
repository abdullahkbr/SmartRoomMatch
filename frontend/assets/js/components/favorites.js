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


/**
 * Make every heart button under `root` show the current state. Buttons carry
 * data-fav-id (and data-fav-name for the accessible label).
 */
export function syncFavoriteButtons(root = document) {
  const saved = new Set(load());
  root.querySelectorAll("[data-fav-id]").forEach((btn) => {
    const on = saved.has(Number(btn.dataset.favId));
    const name = btn.dataset.favName || "this product";
    btn.classList.toggle("is-fav", on);
    btn.setAttribute("aria-pressed", String(on));
    btn.setAttribute("aria-label", on ? `Remove ${name} from favorites` : `Add ${name} to favorites`);
    btn.title = on ? "Remove from favorites" : "Add to favorites";
    const text = btn.querySelector("[data-fav-text]");
    if (text) text.textContent = on ? "Saved to favorites" : "Save to favorites";
  });
}

let wired = false;
/**
 * One document-level listener for every heart on any page (cards drawn later
 * included) and one for keeping all hearts in step. Safe to call repeatedly.
 */
export function initFavoriteButtons(onMessage = () => {}) {
  if (wired) {
    syncFavoriteButtons();
    return;
  }
  wired = true;
  document.addEventListener("click", (event) => {
    const btn = event.target.closest?.("[data-fav-id]");
    if (!btn) return;
    // A heart on a card must not follow the card's link.
    event.preventDefault();
    event.stopPropagation();
    const r = favorites.toggle(btn.dataset.favId);
    if (!r.saved) onMessage("Could not save favorites (browser storage is blocked).", "error");
    else if (r.full) onMessage("Your favorites list is full. Remove one to add another.", "error");
    else onMessage(r.favorite ? "Added to favorites" : "Removed from favorites", "ok");
  }, true);
  document.addEventListener("favorites:changed", () => syncFavoriteButtons());
  syncFavoriteButtons();
}
