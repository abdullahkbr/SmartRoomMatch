import { cart } from "./cart.js";
import { favorites, initFavoriteButtons } from "./favorites.js";
import { toastSuccess, toastError } from "./toast.js";
import { initPageTransitions } from "../utils/pageTransition.js";
import { PLACEHOLDER_IMG } from "../utils/placeholder.js";
import { initModel3dButtons } from "./model3dViewer.js";
import { trackClick } from "../utils/track.js";

/** Plain-language reasons for a recommendation, from the recommender's own per-signal scores (`match_reasons`, each 0..1). */
const REASON_LABELS = {
  style: "Matches your room's style",
  colour: "Suits your colours",
  lighting: "Works in your light",
  space: "Right size for your space",
};
const REASON_THRESHOLD = 0.7;

function reasonChips(reasons) {
  if (!reasons || typeof reasons !== "object") return "";
  const strong = Object.entries(reasons)
    .filter(
      ([key, value]) => REASON_LABELS[key] && Number(value) >= REASON_THRESHOLD,
    )
    .sort((a, b) => b[1] - a[1])
    .slice(0, 2);
  if (!strong.length) return "";
  return `<p class="product-card__reason">${strong.map(([key]) => `<span>${REASON_LABELS[key]}</span>`).join("")}</p>`;
}

export function productCard(p, opts = {}) {
  const depth = opts.depth === "root" ? "" : "../";
  // Where does the detail page live relative to the page this card is rendered on?
  const detailHref =
    (opts.depth === "root" ? "pages/" : "") +
    `product-detail.html?id=${encodeURIComponent(p.id)}`;
  const price = `Rs. ${Number(p.price).toLocaleString("en-PK")}`;
  const inCart = cart.has(p.id);
  const stock = Number(p.stock ?? 0);
  const soldOut = stock <= 0;
  const lastFew = !soldOut && stock <= 3;
  const imgSrc = `${depth}${p.image_url.replace("./", "")}`;
  const fallback = PLACEHOLDER_IMG;
  const safeProduct = encodeURIComponent(
    JSON.stringify({ ...p, image_url: imgSrc }),
  );

  const revealAttr =
    opts.reveal === false
      ? ""
      : ` data-reveal data-reveal-delay="${Number(opts.revealDelay || 0)}"`;

  return `
    <article class="product-card"${revealAttr} data-id="${e(p.id)}">
      <a class="product-card__link" href="${e(detailHref)}" aria-label="View ${e(p.name)} details">
        <div class="product-card__img-wrap">
          <img src="${e(imgSrc)}" alt="${e(p.name)}" loading="lazy"
               onerror="this.onerror=null;this.src='${fallback}';" />
          ${
            p.model_url
              ? `
          <button type="button" class="product-card__3d"
                  data-model-src="${e(p.model_url)}"
                  data-model-name="${e(p.name)}"
                  data-model-depth="${e(depth)}"
                  title="View ${e(p.name)} in 3D"
                  aria-label="View ${e(p.name)} in 3D">
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8">
              <path d="M12 2 3 7v10l9 5 9-5V7z"/><path d="M3 7l9 5 9-5M12 12v10"/>
            </svg>
            <span>3D</span>
          </button>`
              : ""
          }
          ${opts.showBadge ? `<span class="product-card__badge">${e(p.category)}</span>` : ""}
          ${soldOut ? `<span class="product-card__stock product-card__stock--out">Out of stock</span>` : ""}
          ${lastFew ? `<span class="product-card__stock product-card__stock--low">Only ${stock} left</span>` : ""}
        </div>
        <div class="product-card__body">
          <p class="product-card__category">${e(p.category)}</p>
          <h3 class="product-card__name">${e(p.name)}</h3>
          ${
            p.width_cm && p.depth_cm
              ? `<p class="product-card__dims">${Number(p.width_cm)} × ${Number(p.depth_cm)} × ${Number(p.height_cm || 0)} cm</p>`
              : ""
          }
          <p class="product-card__price" data-offer-price="${e(p.id)}">${price}</p>
          ${opts.showReasons ? reasonChips(p.match_reasons) : ""}
        </div>
      </a>
      <button type="button" class="product-card__fav${favorites.has(p.id) ? " is-fav" : ""}"
              data-fav-id="${e(p.id)}" data-fav-name="${e(p.name)}"
              aria-pressed="${favorites.has(p.id)}"
              aria-label="${favorites.has(p.id) ? "Remove" : "Add"} ${e(p.name)} ${favorites.has(p.id) ? "from" : "to"} favorites"
              title="${favorites.has(p.id) ? "Remove from favorites" : "Add to favorites"}">
        <svg viewBox="0 0 24 24" width="18" height="18" stroke="currentColor" stroke-width="2" stroke-linejoin="round" aria-hidden="true">
          <path d="M12 21s-7.5-4.6-9.6-9.1C.8 8.4 2.7 5 6 5c2 0 3.3 1 4 2.2h4C14.7 6 16 5 18 5c3.3 0 5.2 3.4 3.6 6.9C19.5 16.4 12 21 12 21z"/>
        </svg>
      </button>
      <div class="product-card__body product-card__body--action">
        <button class="btn btn--primary btn--sm add-to-cart ${inCart ? "in-cart" : ""}"
                type="button" data-id="${e(p.id)}" data-product='${safeProduct}'
                ${soldOut ? "disabled" : ""}>
          ${
            soldOut
              ? "Out of stock"
              : inCart
                ? `<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5"><polyline points="20 6 9 17 4 12"/></svg> Added`
                : `<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M6 2L3 6v14a2 2 0 002 2h14a2 2 0 002-2V6l-3-4z"/><line x1="3" y1="6" x2="21" y2="6"/><path d="M16 10a4 4 0 01-8 0"/></svg> Add to Cart`
          }
        </button>
      </div>
    </article>`;
}

/** Activate the interactive parts of rendered product cards. */
export function initCartButtons(root = document) {
  // Hearts: one shared listener for the whole page (see favorites.js).
  initFavoriteButtons((msg, kind) => (kind === "error" ? toastError(msg) : toastSuccess(msg)));
  initPageTransitions(root);
  initModel3dButtons(root);
  // Bound on the card link rather than the whole card, so opening the 3D
  // dialog or adding to the cart is not counted as browsing to the product.
  root
    .querySelectorAll(".product-card__link:not([data-click-tracked])")
    .forEach((link) => {
      link.dataset.clickTracked = "1";
      const id = link.closest(".product-card")?.dataset.id;
      if (id) link.addEventListener("click", () => trackClick(id));
    });
  root.querySelectorAll(".add-to-cart:not(.in-cart)").forEach((btn) => {
    btn.addEventListener("click", () => {
      const raw = btn.dataset.product;
      if (!raw) return;
      try {
        const product = JSON.parse(decodeURIComponent(raw));
        if (cart.has(product.id)) return;
        if (Number(product.stock ?? 0) <= 0) {
          toastError(`${product.name ?? "This product"} is out of stock.`);
          return;
        }
        cart.add(product);
        btn.classList.add("in-cart");
        btn.innerHTML = `<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5"><polyline points="20 6 9 17 4 12"/></svg> Added`;
        toastSuccess(`${product.name ?? "Product"} added to cart!`);
        // Update cart count badge
        const badge = document.getElementById("cart-count");
        if (badge) {
          const n = cart.count;
          badge.textContent = n;
          badge.style.display = "flex";
          badge.classList.add("bump");
          setTimeout(() => badge.classList.remove("bump"), 400);
        }
      } catch (err) {
        console.error("Cart error", err);
      }
    });
  });
}

function e(s) {
  const d = document.createElement("div");
  d.textContent = String(s ?? "");
  return d.innerHTML;
}
