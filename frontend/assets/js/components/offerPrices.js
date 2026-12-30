/** offerPrices.js — puts active discounts on the prices already on the page. */

import { ROUTES } from "../../../config.js?v=3";
import { apiFetch } from "../api/apiClient.js?v=2";
import { offersById, priceHtml } from "../utils/offers.js";
import { renderPromoBar } from "./promoBar.js";

let offers = new Map();
let loading = null;

/** The active discounts, fetched once per page. Empty when they cannot be read. */
export function loadOffers() {
  loading ??= apiFetch(ROUTES.discountsActive)
    .then((list) => (offers = offersById(list)))
    .catch(() => offers); // full prices; checkout still asks the server
  return loading;
}

export const currentOffers = () => offers;

function decorate() {
  document.querySelectorAll("[data-offer-price]:not([data-offered])").forEach((el) => {
    const offer = offers.get(el.dataset.offerPrice);
    if (!offer) return;
    // Marked first: changing the content wakes the observer again.
    el.dataset.offered = "1";
    el.innerHTML = priceHtml(offer.sale_price, offer.original_price);
    const host = el.closest(".product-card")?.querySelector(".product-card__img-wrap")
      || (el.classList.contains("pd-info__price") ? el : null);
    if (!host || host.querySelector(".deal-badge")) return;
    const badge = document.createElement("span");
    badge.className = "deal-badge";
    badge.textContent = offer.label;
    host.appendChild(badge);
  });
}

let started = false;

export function startOfferPrices() {
  if (started) return;
  started = true;
  loadOffers().then(() => {
    renderPromoBar([...offers.values()]);
    if (!offers.size) return;
    decorate();
    new MutationObserver(decorate).observe(document.body, { childList: true, subtree: true });
  });
  // Coming back to an open tab: an offer may have been switched off meanwhile.
  document.addEventListener("visibilitychange", () => {
    if (document.hidden) return;
    apiFetch(ROUTES.discountsActive)
      .then((list) => renderPromoBar([...offersById(list).values()]))
      .catch(() => {});
  });
}
