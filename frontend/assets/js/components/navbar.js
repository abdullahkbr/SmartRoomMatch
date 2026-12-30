/** navbar.js — shared navbar + cart drawer component Injected into every page via renderNavbar() */

import { cart } from "./cart.js";
import { currentOffers, loadOffers, startOfferPrices } from "./offerPrices.js?v=2";
import { applyOffers, priceHtml, totals } from "../utils/offers.js";
import { favorites } from "./favorites.js";
import { ACCOUNT_CHANGED, getSession } from "../api/accountApi.js?v=1";
import { limitFor } from "../utils/cartLogic.js";
import { PLACEHOLDER_IMG } from "../utils/placeholder.js";
import { logoLockup } from "./logo.js";
import { trackVisit, trackSearch } from "../utils/track.js";
import { initBackToTop } from "./backToTop.js";
import { initBackNav } from "../utils/backNav.js";

const BASE = {
  fromRoot: "",
  fromPages: "../",
};

/** Small camera-frame icon for the Scanner link. */
const SCAN_ICON = `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true">
  <path d="M3 8V5a2 2 0 0 1 2-2h3M16 3h3a2 2 0 0 1 2 2v3M21 16v3a2 2 0 0 1-2 2h-3M8 21H5a2 2 0 0 1-2-2v-3"/>
  <circle cx="12" cy="12" r="3.2"/></svg>`;

export function renderNavbar(activePage = "home", depth = "root") {
  const b = depth === "pages" ? BASE.fromPages : BASE.fromRoot;
  // Four destinations, IKEA-simple. "Rooms" is the shop-by-room section on
  // the homepage; "products" covers the shop and its product pages.
  const links = [
    { href: `${b}index.html`, key: "home", label: "Home" },
    { href: `${b}pages/products.html`, key: "products", label: "Shop" },
    { href: `${b}index.html#rooms`, key: "rooms", label: "Rooms" },
    {
      href: `${b}pages/scanner.html`,
      key: "scanner",
      label: "Scanner",
      scanner: true,
    },
  ];

  const navLinks = links
    .map(
      (l) => `
    <a href="${l.href}" class="nav-link${l.scanner ? " nav-link--scanner" : ""}${activePage === l.key ? " nav-link--active" : ""}"
       ${activePage === l.key ? 'aria-current="page"' : ""}>
      ${l.scanner ? SCAN_ICON : ""}${l.label}
    </a>`,
    )
    .join("");

  return `
    <header class="site-header" id="site-header">
    <nav class="navbar" aria-label="Main">
      <div class="container navbar__inner">
        ${logoLockup(`${b}index.html`, { size: 30 })}

        <div class="navbar__links" id="nav-links">
          ${navLinks}
        </div>

        <!-- Search lives in the navbar so it works from any page. Submitting
             posts to the products page, which is the only place results can
             be shown with the rest of the filters intact; the drawer below
             shows matches as you type so a known product can be reached
             without that round trip. -->
        <form class="nav-search" id="nav-search" role="search"
              action="${b}pages/products.html" method="get"
              data-depth="${depth === "pages" ? "pages" : "root"}">
          <svg class="nav-search__icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true">
            <circle cx="11" cy="11" r="7"/><path d="m21 21-4.3-4.3"/>
          </svg>
          <input type="search" name="q" class="nav-search__input" id="nav-search-input"
                 placeholder="Search sofas, bedroom…" aria-label="Search furniture or room type"
                 autocomplete="off" role="combobox" aria-expanded="false"
                 aria-controls="nav-search-results" aria-autocomplete="list" />
          <div class="nav-search__drawer" id="nav-search-results" role="listbox" hidden></div>
        </form>

        <div class="navbar__actions">
          <a class="account-link" href="${b}pages/account.html" id="account-link" aria-label="Sign in or create an account">
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" aria-hidden="true">
              <circle cx="12" cy="8" r="4"/><path d="M4 21c0-4.2 3.6-7 8-7s8 2.8 8 7"/>
            </svg>
            <span class="account-dot" id="account-dot" hidden></span>
          </a>
          <a class="fav-link" href="${b}pages/favorites.html" id="fav-link" aria-label="Favorites">
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round" aria-hidden="true">
              <path d="M12 21s-7.5-4.6-9.6-9.1C.8 8.4 2.7 5 6 5c2 0 3.3 1 4 2.2h4C14.7 6 16 5 18 5c3.3 0 5.2 3.4 3.6 6.9C19.5 16.4 12 21 12 21z"/>
            </svg>
            <span class="fav-count" id="fav-count" style="display:none">0</span>
          </a>
          <button class="cart-btn" id="cart-toggle" aria-label="Open cart" type="button">
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true">
              <path d="M6 2L3 6v14a2 2 0 002 2h14a2 2 0 002-2V6l-3-4z"/>
              <line x1="3" y1="6" x2="21" y2="6"/>
              <path d="M16 10a4 4 0 01-8 0"/>
            </svg>
            <span class="cart-count" id="cart-count">0</span>
          </button>
          <button class="icon-btn menu-toggle" id="menu-toggle" type="button"
                  aria-label="Open menu" aria-expanded="false" aria-controls="nav-links">
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true">
              <path d="M3 12h18M3 6h18M3 18h18"/>
            </svg>
          </button>
        </div>
      </div>
    </nav>
    </header>

    <!-- Cart overlay + drawer -->
    <div class="cart-overlay" id="cart-overlay"></div>
    <div class="cart-drawer" id="cart-drawer">
      <div class="cart-drawer__head">
        <h3>Your Cart</h3>
        <button class="cart-close" id="cart-close" type="button" aria-label="Close cart">
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
            <path d="M18 6L6 18M6 6l12 12"/>
          </svg>
        </button>
      </div>
      <div class="cart-drawer__body" id="cart-body"></div>
      <div class="cart-drawer__foot" id="cart-foot" style="display:none"></div>
    </div>`;
}

export function initNavbar() {
  // Mobile menu
  const menuBtn = document.getElementById("menu-toggle");
  const menu = document.getElementById("nav-links");
  menuBtn?.addEventListener("click", () => {
    const open = menu?.classList.toggle("open");
    menuBtn.setAttribute("aria-expanded", String(Boolean(open)));
    menuBtn.setAttribute("aria-label", open ? "Close menu" : "Open menu");
  });
  // Following a link (e.g. "Rooms" on the same page) closes the menu.
  menu?.addEventListener("click", (e) => {
    if (e.target.closest("a")) {
      menu.classList.remove("open");
      menuBtn?.setAttribute("aria-expanded", "false");
    }
  });

  // Cart open/close
  const toggle = document.getElementById("cart-toggle");
  const overlay = document.getElementById("cart-overlay");
  const drawer = document.getElementById("cart-drawer");
  const close = document.getElementById("cart-close");

  const openCart = () => {
    overlay.classList.add("open");
    drawer.classList.add("open");
    renderCart();
  };
  const closeCart = () => {
    overlay.classList.remove("open");
    drawer.classList.remove("open");
  };

  toggle?.addEventListener("click", openCart);
  overlay?.addEventListener("click", closeCart);
  close?.addEventListener("click", closeCart);

  // Initial count
  updateCartCount();
  startOfferPrices();
  loadOffers().then(renderCart); // the drawer may already be open
  document.addEventListener("cart:changed", updateCartCount);
  updateFavCount();
  document.addEventListener("favorites:changed", updateFavCount);
  updateAccountLink();
  document.addEventListener(ACCOUNT_CHANGED, updateAccountLink);
  window.addEventListener("storage", (e) => {
    if (e.key === null || e.key === "rf_customer_session") updateAccountLink(); // signed in or out in another tab
  });

  initSearchDrawer();
  initBackToTop();
  initBackNav();
  trackHeaderHeight();
  // One per page load. The navbar is on every page, so this is the one
  // place it can live without being wired into each of them.
  trackVisit();
}

/** Keep the page clear of the fixed header. */
function trackHeaderHeight() {
  const header = document.getElementById("site-header");
  if (!header) return;

  const publish = () => {
    const h = Math.round(header.getBoundingClientRect().height);
    document.documentElement.style.setProperty("--header-h", `${h}px`);
  };

  publish();
  if (typeof ResizeObserver === "function") {
    new ResizeObserver(publish).observe(header);
  } else {
    window.addEventListener("resize", publish);
  }
}

/** How long to wait after the last keystroke before asking the server. */
const SEARCH_DEBOUNCE_MS = 220;
/** Below this a query matches most of the catalogue, so the drawer is noise. */
const MIN_SEARCH_LEN = 2;

/** Live suggestions under the navbar search. */
function initSearchDrawer() {
  const form = document.getElementById("nav-search");
  const input = document.getElementById("nav-search-input");
  const drawer = document.getElementById("nav-search-results");
  if (!form || !input || !drawer) return;

  const fromRoot = form.dataset.depth !== "pages";
  const assetBase = fromRoot ? "" : "../";
  const pageBase = fromRoot ? "pages/" : "";

  let timer = null;
  let seq = 0;

  const hide = () => {
    drawer.hidden = true;
    drawer.innerHTML = "";
    input.setAttribute("aria-expanded", "false");
  };

  const show = (html) => {
    drawer.innerHTML = html;
    drawer.hidden = false;
    input.setAttribute("aria-expanded", "true");
  };

  const run = async (term) => {
    const mine = ++seq;
    show(`<p class="nav-search__note">Searching…</p>`);
    const { searchProducts } = await import("../api/productsApi.js");
    const rows = await searchProducts(term);
    if (mine !== seq) return; // a newer query has already answered
    if (!rows.length) {
      show(`<p class="nav-search__note">No matches for “${esc(term)}”.</p>`);
      return;
    }
    const items = rows
      .map(
        (p) => `
      <a class="nav-search__item" role="option"
         href="${pageBase}product-detail.html?id=${encodeURIComponent(p.id)}">
        <img class="nav-search__thumb" src="${esc(`${assetBase}${String(p.image_url || "").replace("./", "")}`)}"
             alt="" loading="lazy"
             onerror="this.onerror=null;this.src='${PLACEHOLDER_IMG}'" />
        <span class="nav-search__text">
          <span class="nav-search__name">${esc(p.name)}</span>
          <span class="nav-search__meta">${esc(p.category)} · <span data-offer-price="${esc(p.id)}">Rs. ${Number(p.price).toLocaleString("en-PK")}</span></span>
        </span>
      </a>`,
      )
      .join("");
    show(`${items}
      <button type="submit" class="nav-search__all">See all results for “${esc(term)}”</button>`);
  };

  input.addEventListener("input", () => {
    clearTimeout(timer);
    const term = input.value.trim();
    if (term.length < MIN_SEARCH_LEN) {
      hide();
      return;
    }
    timer = setTimeout(() => run(term), SEARCH_DEBOUNCE_MS);
  });

  input.addEventListener("focus", () => {
    if (input.value.trim().length >= MIN_SEARCH_LEN && drawer.innerHTML) {
      drawer.hidden = false;
      input.setAttribute("aria-expanded", "true");
    }
  });

  // A click inside the drawer is a navigation, so it must not be treated as
  // a click away — hence the containment check rather than a blur handler.
  document.addEventListener("click", (event) => {
    if (!form.contains(event.target)) hide();
  });
  input.addEventListener("keydown", (event) => {
    if (event.key === "Escape") hide();
  });
  form.addEventListener("submit", () => {
    trackSearch(input.value);
    hide();
  });
}

/** The account icon says whether someone is signed in (a dot, and the label for screen readers). */
function updateAccountLink() {
  const link = document.getElementById("account-link");
  const dot = document.getElementById("account-dot");
  if (!link) return;
  const session = getSession();
  if (dot) dot.hidden = !session;
  link.setAttribute(
    "aria-label",
    session ? `Your account${session.name ? `, signed in as ${session.name}` : ""}` : "Sign in or create an account",
  );
  link.title = session ? "Your account" : "Sign in";
}

function updateFavCount() {
  const el = document.getElementById("fav-count");
  const link = document.getElementById("fav-link");
  if (!el) return;
  const n = favorites.count;
  el.textContent = n;
  el.style.display = n === 0 ? "none" : "flex";
  link?.setAttribute("aria-label", n ? `Favorites (${n})` : "Favorites");
}

function updateCartCount() {
  const el = document.getElementById("cart-count");
  if (el) {
    const n = cart.count;
    el.textContent = n;
    el.style.display = n === 0 ? "none" : "flex";
  }
}

function renderCart() {
  const body = document.getElementById("cart-body");
  const foot = document.getElementById("cart-foot");
  if (!body) return;

  if (cart.items.length === 0) {
    body.innerHTML = `
      <div class="cart-empty">
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5">
          <path d="M6 2L3 6v14a2 2 0 002 2h14a2 2 0 002-2V6l-3-4z"/>
          <line x1="3" y1="6" x2="21" y2="6"/>
          <path d="M16 10a4 4 0 01-8 0"/>
        </svg>
        <p>Your cart is empty</p>
      </div>`;
    foot.style.display = "none";
    return;
  }

  const items = applyOffers(cart.items, currentOffers());
  body.innerHTML = items
    .map(
      (item) => `
    <div class="cart-item">
      <img class="cart-item__img" src="${esc(item.image_url)}" alt="${esc(item.name)}"
           onerror="this.onerror=null;this.src='${PLACEHOLDER_IMG}'" />
      <div class="cart-item__info">
        <p class="cart-item__name">${esc(item.name)}</p>
        <p class="cart-item__price">${priceHtml(item.price, item.original_price)}</p>
        <div class="cart-qty" role="group" aria-label="Quantity of ${esc(item.name)}">
          <button type="button" class="cart-qty__btn" data-qty="-1" data-id="${esc(item.id)}" aria-label="Decrease quantity" ${item.quantity <= 1 ? "disabled" : ""}>−</button>
          <span class="cart-qty__val" aria-live="polite">${item.quantity}</span>
          <button type="button" class="cart-qty__btn" data-qty="1" data-id="${esc(item.id)}" aria-label="Increase quantity" ${item.quantity >= limitFor(item) ? "disabled" : ""}>+</button>
        </div>
        ${item.quantity >= limitFor(item) && Number.isFinite(Number(item.stock)) ? `<p class="cart-item__note">Only ${limitFor(item)} in stock</p>` : ""}
      </div>
      <button class="cart-item__remove" data-remove="1" data-id="${esc(item.id)}" type="button" aria-label="Remove">
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
          <path d="M18 6L6 18M6 6l12 12"/>
        </svg>
      </button>
    </div>`,
    )
    .join("");

  const { total } = totals(items);
  const checkoutHref = location.pathname.includes("/pages/")
    ? "./checkout.html"
    : "./pages/checkout.html";
  foot.style.display = "block";
  foot.innerHTML = `
    <div class="cart-total"><span>Total</span><span>Rs. ${total.toLocaleString("en-PK")}</span></div>
    <a class="btn btn--primary" href="${checkoutHref}" style="display:block;text-align:center;">
      Proceed to Checkout
    </a>`;

  // Remove items
  body.querySelectorAll("[data-remove]").forEach((btn) => {
    btn.addEventListener("click", () => {
      cart.remove(btn.dataset.id);
      updateCartCount();
      renderCart();
    });
  });
  // Quantity steppers: clamped to 1..stock by the cart itself.
  body.querySelectorAll("[data-qty]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const id = btn.dataset.id;
      cart.setQuantity(id, cart.quantityOf(id) + Number(btn.dataset.qty));
      updateCartCount();
      renderCart();
    });
  });
}

function esc(s) {
  const d = document.createElement("div");
  d.textContent = String(s ?? "");
  return d.innerHTML;
}

// Export so product cards can call it
export { updateCartCount };
