/** promoBar.js — the animated bar that announces active discounts. */

import { ROTATE_MS, announceable, msToNextEnd, promoText, signature } from "../utils/promo.js";

const DISMISS_KEY = "srm_promo_dismissed";
/** setTimeout cannot wait longer than this. */
const MAX_DELAY = 2 ** 31 - 1;

let bar = null;
let slides = [];
let index = 0;
let rotation = null;
let expiry = null;
let held = false;

const still = () => window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;

function dismissed(sig) {
  try {
    return sessionStorage.getItem(DISMISS_KEY) === sig;
  } catch {
    return false;
  }
}

function remove() {
  clearInterval(rotation);
  clearTimeout(expiry);
  bar?.remove();
  bar = null;
}

function show(i) {
  index = (i + slides.length) % slides.length;
  const offer = slides[index];
  const link = bar.querySelector(".promo-bar__text");
  const base = location.pathname.includes("/pages/") ? "./" : "./pages/";
  link.href = `${base}product-detail.html?id=${encodeURIComponent(offer.product_id)}`;
  link.querySelector("span").textContent = promoText(offer);
  // Restart the entrance animation for the new message.
  link.classList.remove("is-entering");
  void link.offsetWidth;
  link.classList.add("is-entering");
}

function rotate() {
  clearInterval(rotation);
  if (slides.length < 2 || still()) return;
  rotation = setInterval(() => {
    if (!held && !document.hidden) show(index + 1);
  }, ROTATE_MS);
}

function build(header) {
  bar = document.createElement("div");
  bar.className = "promo-bar";
  bar.setAttribute("role", "region");
  bar.setAttribute("aria-label", "Special offers");
  bar.innerHTML = `
    <button type="button" class="promo-bar__btn" data-step="-1" aria-label="Previous offer">‹</button>
    <a class="promo-bar__text"><strong>Special Offer!</strong> <span></span></a>
    <button type="button" class="promo-bar__btn" data-step="1" aria-label="Next offer">›</button>
    <button type="button" class="promo-bar__btn promo-bar__close" aria-label="Close offers">×</button>`;
  bar.querySelectorAll("[data-step]").forEach((b) =>
    b.addEventListener("click", () => {
      show(index + Number(b.dataset.step));
      rotate(); // give the chosen one its full time
    }),
  );
  bar.querySelector(".promo-bar__close").addEventListener("click", () => {
    try {
      sessionStorage.setItem(DISMISS_KEY, signature(slides));
    } catch {
      /* it just comes back on the next page */
    }
    remove();
  });
  const hold = (on) => () => (held = on);
  bar.addEventListener("mouseenter", hold(true));
  bar.addEventListener("mouseleave", hold(false));
  bar.addEventListener("focusin", hold(true));
  bar.addEventListener("focusout", hold(false));
  header.prepend(bar);
}

/** Show, update or remove the bar for this list of active offers. */
export function renderPromoBar(offers) {
  const header = document.getElementById("site-header");
  // The admin manages offers; it is not advertised to them.
  if (!header || location.pathname.endsWith("/admin.html")) return;
  const next = announceable(offers);
  if (!next.length || dismissed(signature(next))) return remove();

  const shown = slides[index]?.product_id;
  slides = next;
  if (!bar) build(header);
  bar.classList.toggle("is-single", slides.length < 2);
  show(Math.max(0, slides.findIndex((o) => o.product_id === shown)));
  rotate();

  // An offer that ends while the page is open leaves the bar by itself.
  clearTimeout(expiry);
  const wait = msToNextEnd(slides);
  if (wait != null) expiry = setTimeout(() => renderPromoBar(slides), Math.min(wait + 500, MAX_DELAY));
}
