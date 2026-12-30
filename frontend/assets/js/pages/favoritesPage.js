/** favoritesPage.js — pages/favorites.html */
import { favorites } from "../components/favorites.js";
import { fetchProductById } from "../api/productsApi.js";
import { productCard, initCartButtons } from "../components/productCard.js";
import { initScrollReveal } from "../utils/scrollReveal.js";
import { partition } from "../utils/favoritesLogic.js";

const esc = (s) => {
  const d = document.createElement("div");
  d.textContent = String(s ?? "");
  return d.innerHTML;
};

let root;
let token = 0; // a newer render supersedes a slower, older one

export function initFavoritesPage(rootId = "fav-root") {
  root = document.getElementById(rootId);
  if (!root) return;
  render();
  // A heart toggled here (or in another tab) re-draws the list.
  document.addEventListener("favorites:changed", onChange);
}

/** ids currently drawn as cards or "unavailable" rows */
let drawn = [];

function onChange() {
  const now = favorites.ids;
  // Only removals (the usual case: un-hearting here): drop those items from the
  // page instead of re-fetching everything. Anything else, redraw.
  const removedOnly = drawn.length && now.every((id) => drawn.includes(id)) && now.length < drawn.length;
  if (!removedOnly || !now.length) return render();
  for (const id of drawn.filter((x) => !now.includes(x))) {
    root.querySelector(`.product-card[data-id="${id}"], [data-gone="${id}"]`)?.remove();
  }
  drawn = now.filter((id) => drawn.includes(id));
  const line = root.querySelector(".fav-count-line");
  if (line) line.textContent = `${now.length} saved item${now.length > 1 ? "s" : ""}`;
}

async function render() {
  const mine = ++token;
  const ids = favorites.ids;
  drawn = ids;

  if (!ids.length) {
    root.innerHTML = `
      <div class="empty-state fav-empty">
        <h2>No favorites yet</h2>
        <p>Tap the heart on any product to save it here.</p>
        <a class="btn btn--primary" href="./products.html">Browse products</a>
      </div>`;
    return;
  }

  root.innerHTML = `<p class="empty-state">Loading your favorites…</p>`;
  const settled = await Promise.allSettled(ids.map((id) => fetchProductById(id)));
  if (mine !== token) return;
  // fulfilled(product) | fulfilled(null) = gone | rejected = could not check
  const results = settled.map((r) => (r.status === "fulfilled" ? r.value : undefined));
  const { available, gone, unknown } = partition(ids, results);

  const cards = available.map((p) => productCard(p, { depth: "pages", showBadge: true, reveal: false })).join("");
  const goneRows = gone
    .map(
      (id) => `
      <div class="fav-unavailable" data-gone="${esc(id)}">
        <strong>A saved product is no longer available</strong>
        <span>It was removed from the store.</span>
        <button type="button" class="btn btn--outline btn--sm" data-fav-id="${esc(id)}" data-fav-name="this product">Remove from favorites</button>
      </div>`,
    )
    .join("");
  const unknownNote = unknown.length
    ? `<div class="fav-unavailable" role="alert">
         <strong>${unknown.length} saved product${unknown.length > 1 ? "s" : ""} could not be loaded</strong>
         <span>The store could not be reached. They are still saved.</span>
         <button type="button" class="btn btn--primary btn--sm" data-retry>Try again</button>
       </div>`
    : "";

  root.innerHTML = `
    <p class="fav-count-line">${ids.length} saved item${ids.length > 1 ? "s" : ""}</p>
    <div class="product-grid" id="fav-grid">${cards}${goneRows}${unknownNote}</div>`;
  initScrollReveal(root);
  initCartButtons(root);
  root.querySelector("[data-retry]")?.addEventListener("click", render);
}
