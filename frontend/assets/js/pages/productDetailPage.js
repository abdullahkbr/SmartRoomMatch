/** productDetailPage.js Boots the Product Detail page (pages/product-detail.html): - Reads ?id= from the URL. */

import { fetchProductById, fetchProducts } from "../api/productsApi.js";
import { productCard, initCartButtons } from "../components/productCard.js";
import { initScrollReveal } from "../utils/scrollReveal.js";
import { cart } from "../components/cart.js";
import { parseProductId, stockState } from "../utils/productView.js";
import { toastSuccess, toastError } from "../components/toast.js";
import { initFavoriteButtons } from "../components/favorites.js";
import { PLACEHOLDER_IMG } from "../utils/placeholder.js";
import { initModel3dButtons } from "../components/model3dViewer.js";
import { trackView } from "../utils/track.js";
import { initReviews, ratingLineHTML } from "../components/reviews.js?v=1";

let root, relatedSection, relatedGrid, crumbName;

export function initProductDetailPage() {
  root = document.getElementById("pd-root");
  relatedSection = document.getElementById("pd-related-section");
  relatedGrid = document.getElementById("pd-related-grid");
  crumbName = document.getElementById("pd-breadcrumb-name");

  const productId = new URLSearchParams(location.search).get("id");
  load(productId);
}

/** Seconds before a missing product sends the shopper back to the catalogue. */
const REDIRECT_AFTER_S = 5;

function showNotFound() {
  document.title = "Product not found — RoomFit";
  crumbName.textContent = "Not found";
  root.innerHTML = `
    <div class="pd-missing" role="alert">
      <h1>This product isn’t available</h1>
      <p>It may have been removed, or the link is wrong.
         Taking you back to the catalogue in <span id="pd-redirect-s">${REDIRECT_AFTER_S}</span> s.</p>
      <a class="btn btn--primary" href="./products.html">Browse products now</a>
    </div>`;
  let left = REDIRECT_AFTER_S;
  const timer = setInterval(() => {
    left -= 1;
    const el = document.getElementById("pd-redirect-s");
    if (el) el.textContent = Math.max(0, left);
    if (left <= 0) {
      clearInterval(timer);
      // replace, not assign: with assign, Back from the catalogue returns to
      // this page, which sends the shopper straight on again — a loop.
      location.replace("./products.html");
    }
  }, 1000);
}

async function load(rawId) {
  // Not a usable id at all: no request is made.
  const productId = parseProductId(String(rawId ?? ""));
  if (productId === null) {
    showNotFound();
    return;
  }

  let product;
  try {
    product = await fetchProductById(productId);
  } catch (err) {
    // The server could not be asked (or failed). That says nothing about
    // whether the product exists, so do not claim it is gone or redirect.
    root.innerHTML = `
      <div class="pd-missing" role="alert">
        <h1>Can’t load this product right now</h1>
        <p>The store could not be reached. Check your connection and try again.</p>
        <button class="btn btn--primary" type="button" id="pd-retry">Try again</button>
      </div>`;
    document.getElementById("pd-retry")?.addEventListener("click", () => load(rawId));
    return;
  }

  if (!product) {
    showNotFound();
    return;
  }

  // Counted only once the product actually resolved, so a bad id in the URL
  // does not register as interest in something that is not there.
  trackView(product.id);

  document.title = `${product.name} — RoomFit`;
  crumbName.textContent = product.name;

  renderProduct(product);
  loadRelated(product);
}

function buildGallery(imgSrc) {
  const match = imgSrc.match(/^(.*_)(\d{2})(\.\w+)$/);
  if (!match) return [imgSrc];
  const [, prefix, num, ext] = match;
  const base = parseInt(num, 10);
  const variants = [base, base + 1, base + 2, base - 1]
    .filter((n) => n > 0)
    .map((n) => `${prefix}${String(n).padStart(2, "0")}${ext}`);
  return [imgSrc, ...variants.filter((v) => v !== imgSrc)];
}

function renderProduct(product) {
  const imgSrc = `../${product.image_url.replace("./", "")}`;
  const fallback = PLACEHOLDER_IMG;
  const gallery = buildGallery(imgSrc);
  const price = `Rs. ${Number(product.price).toLocaleString("en-PK")}`;
  // tags are [subcategory, type, "3d"]: the type is the readable one.
  const typeName = (product.tags || [])[1] || "";
  // Chips show only what is recorded about the product. The tags used to be
  // shown here, which put internal values ("sofas", "3d") in front of shoppers.
  const facts = [product.style, product.material, product.color].filter(
    Boolean,
  );

  root.innerHTML = `
    <div class="pd-layout" data-reveal="fade">
      <!-- Gallery -->
      <div class="pd-gallery">
        <div class="pd-gallery__main">
          <img id="pd-main-img" src="${e(gallery[0])}" alt="${e(product.name)}"
               onerror="this.src='${fallback}'" />
        </div>
        ${
          gallery.length > 1
            ? `
          <div class="pd-gallery__thumbs" id="pd-thumbs">
            ${gallery
              .map(
                (src, i) => `
              <button type="button" class="pd-thumb ${i === 0 ? "pd-thumb--active" : ""}" data-src="${e(src)}">
                <img src="${e(src)}" alt="${e(product.name)} thumbnail ${i + 1}"
                     onerror="this.closest('.pd-thumb').remove()" />
              </button>`,
              )
              .join("")}
          </div>`
            : ""
        }
      </div>

      <!-- Info -->
      <div class="pd-info">
        <p class="pd-info__category">${e(product.category)}</p>
        <h1 class="pd-info__title">${e(product.name)}</h1>

        <div class="pd-info__rating" id="pd-rating"><span class="pd-rating-count">Loading reviews…</span></div>

        <p class="pd-info__price" data-offer-price="${e(product.id)}">${price}</p>
        ${stockLine(product)}

        <p class="pd-info__desc">${e(describe(product, typeName))}</p>

        ${
          facts.length
            ? `
          <div class="pd-tags">
            ${facts.map((t) => `<span class="pd-tag">${e(t)}</span>`).join("")}
          </div>`
            : ""
        }

        <!-- Options -->
        <div class="pd-options">
          <div class="pd-option-group">
            <label>Finish</label>
            <div class="pd-swatches" id="pd-finish">
              <button type="button" class="pd-swatch pd-swatch--active" data-finish="Natural" style="background:#A67C52" title="Natural"></button>
              <button type="button" class="pd-swatch" data-finish="Walnut" style="background:#6B4F3A" title="Walnut"></button>
              <button type="button" class="pd-swatch" data-finish="Charcoal" style="background:#3F3A36" title="Charcoal"></button>
            </div>
          </div>

          <div class="pd-option-group">
            <label>Quantity</label>
            <div class="pd-qty">
              <button type="button" class="pd-qty__btn" id="pd-qty-minus" aria-label="Decrease quantity">−</button>
              <input type="text" id="pd-qty-val" value="1" readonly inputmode="numeric" aria-live="polite" />
              <button type="button" class="pd-qty__btn" id="pd-qty-plus" aria-label="Increase quantity">+</button>
            </div>
          </div>
        </div>

        <!-- Actions -->
        <div class="pd-actions">
          <button class="btn btn--primary btn--lg pd-add-to-cart" id="pd-add-cart" type="button">
            <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M6 2L3 6v14a2 2 0 002 2h14a2 2 0 002-2V6l-3-4z"/><line x1="3" y1="6" x2="21" y2="6"/><path d="M16 10a4 4 0 01-8 0"/></svg>
            <span>Add to Cart</span>
          </button>
          <button class="btn btn--accent btn--lg pd-buy-now" id="pd-buy-now" type="button">
            Buy Now
          </button>
        </div>
        <button type="button" class="pd-fav" id="pd-fav" data-fav-id="${e(product.id)}" data-fav-name="${e(product.name)}" aria-pressed="false">
          <svg viewBox="0 0 24 24" width="18" height="18" stroke="currentColor" stroke-width="2" stroke-linejoin="round" aria-hidden="true"><path d="M12 21s-7.5-4.6-9.6-9.1C.8 8.4 2.7 5 6 5c2 0 3.3 1 4 2.2h4C14.7 6 16 5 18 5c3.3 0 5.2 3.4 3.6 6.9C19.5 16.4 12 21 12 21z"/></svg>
          <span data-fav-text>Save to favorites</span>
        </button>
        ${
          product.model_url
            ? `
        <!-- The product is a 3D model, so it can be inspected rather than
             only looked at. Full width because on this page it is a primary
             thing to do, not a corner affordance as it is on a card. -->
        <button type="button" class="btn btn--outline btn--lg pd-view-3d"
                data-model-src="${product.model_url}"
                data-model-name="${String(product.name).replace(/"/g, "&quot;")}"
                data-model-depth="../">
          <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8">
            <path d="M12 2 3 7v10l9 5 9-5V7z"/><path d="M3 7l9 5 9-5M12 12v10"/>
          </svg>
          <span>View in 3D</span>
        </button>`
            : ""
        }

        <!-- Trust badges -->
        <div class="pd-trust">
          <div class="pd-trust__item">
            <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M20 12V8H6a2 2 0 010-4h12v4"/><path d="M4 6v12a2 2 0 002 2h14v-4"/><path d="M18 12a2 2 0 000 4h4v-4z"/></svg>
            Cash on delivery
          </div>
          <div class="pd-trust__item">
            <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><rect x="1" y="3" width="15" height="13"/><path d="M16 8h4l3 3v5h-7V8z"/><circle cx="5.5" cy="18.5" r="2.5"/><circle cx="18.5" cy="18.5" r="2.5"/></svg>
            Free delivery in major cities
          </div>
          <div class="pd-trust__item">
            <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M9 12l2 2 4-4"/><circle cx="12" cy="12" r="10"/></svg>
            7-day easy returns
          </div>
        </div>

        <!-- Accordion -->
        <div class="pd-accordion" id="pd-accordion">
          ${accordionItem("Description", e(describe(product, typeName)), true)}
          ${accordionItem(
            "Specifications",
            `
            <ul class="pd-spec-list">
              <li><span>Category</span><span>${e(product.category)}</span></li>
              <li><span>Product ID</span><span>${e(product.id)}</span></li>
              ${product.width_cm && product.depth_cm ? `<li><span>Dimensions</span><span>${e(product.width_cm)} × ${e(product.depth_cm)} × ${e(product.height_cm)} cm (W × D × H)</span></li>` : ""}
              ${product.style ? `<li><span>Style</span><span>${e(product.style)}</span></li>` : ""}
              ${product.material ? `<li><span>Material</span><span>${e(product.material)}</span></li>` : ""}
              ${product.source ? `<li><span>3D model</span><span>${e(product.source)} · <a href="./credits.html">${e(product.license || "credits")}</a></span></li>` : ""}
              <li><span>Assembly</span><span>Minimal assembly required</span></li>
            </ul>`,
          )}
          ${accordionItem("Shipping &amp; Returns", `Standard delivery takes 5–9 business days depending on your city. Items can be returned within 7 days of delivery if unused and in original packaging.`)}
        </div>
      </div>
    </div>
    <section class="pd-reviews" id="pd-reviews" aria-label="Customer reviews"></section>`;

  initScrollReveal(root);
  initGallery();
  initQuantity(product);
  initAccordion();
  initActions(product);
  // The heart on this page and on the related cards, kept in step with each other.
  initFavoriteButtons((msg, kind) => (kind === "error" ? toastError(msg) : toastSuccess(msg)));
  initModel3dButtons(document, "../");
  initReviews(document.getElementById("pd-reviews"), product.id, (summary) => {
    const line = document.getElementById("pd-rating");
    if (line) line.innerHTML = ratingLineHTML(summary);
  });
}

/** A description built only from what is recorded about the product: its type, style, material, room and size. */
function describe(product, typeName) {
  const type = typeName || "piece";
  const lead = [product.style, type].filter(Boolean).join(" ").toLowerCase();
  const material = product.material
    ? ` in ${product.material.toLowerCase()}`
    : "";
  const room = product.category
    ? ` for the ${product.category.toLowerCase()}`
    : "";
  let text = `A ${lead}${material}${room}.`;
  if (product.width_cm && product.depth_cm && product.height_cm) {
    text +=
      ` It measures ${Math.round(product.width_cm)} × ${Math.round(product.depth_cm)} × ` +
      `${Math.round(product.height_cm)} cm (W × D × H), so you can check it against your ` +
      `room before you buy.`;
  }
  return text.charAt(0).toUpperCase() + text.slice(1);
}

function accordionItem(title, bodyHtml, open = false) {
  return `
    <div class="pd-accordion__item ${open ? "pd-accordion__item--open" : ""}">
      <button type="button" class="pd-accordion__head">
        <span>${title}</span>
        <svg class="pd-accordion__icon" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5"><polyline points="6 9 12 15 18 9"/></svg>
      </button>
      <div class="pd-accordion__panel">
        <div class="pd-accordion__panel-inner">${bodyHtml}</div>
      </div>
    </div>`;
}

/* ── Gallery: click thumbnail → fade-swap main image ── */
function initGallery() {
  const main = document.getElementById("pd-main-img");
  const thumbs = document.querySelectorAll(".pd-thumb");
  if (!main || !thumbs.length) return;

  thumbs.forEach((btn) => {
    btn.addEventListener("click", () => {
      if (btn.classList.contains("pd-thumb--active")) return;
      thumbs.forEach((b) => b.classList.remove("pd-thumb--active"));
      btn.classList.add("pd-thumb--active");

      main.classList.add("pd-fade-out");
      setTimeout(() => {
        main.src = btn.dataset.src;
        main.classList.remove("pd-fade-out");
      }, 180);
    });
  });
}

/* ── Quantity stepper ── */
function stockLine(product) {
  const st = stockState(product.stock);
  return `<p class="pd-stock pd-stock--${st.kind}" id="pd-stock">${e(st.label)}</p>`;
}

function initQuantity(product) {
  const val = document.getElementById("pd-qty-val");
  const minus = document.getElementById("pd-qty-minus");
  const plus = document.getElementById("pd-qty-plus");
  if (!val) return;

  // The stepper stops at the stock on hand (and the 20-per-line ceiling).
  const limit = stockState(product.stock).max;
  const sync = () => {
    minus.disabled = Number(val.value) <= 1 || limit <= 0;
    plus.disabled = Number(val.value) >= limit;
  };
  if (limit <= 0) val.value = "0";
  minus.addEventListener("click", () => {
    val.value = Math.max(1, parseInt(val.value, 10) - 1);
    sync();
  });
  plus.addEventListener("click", () => {
    val.value = Math.min(limit, parseInt(val.value, 10) + 1);
    sync();
  });
  sync();

  document.querySelectorAll(".pd-swatch").forEach((s) => {
    s.addEventListener("click", () => {
      document
        .querySelectorAll(".pd-swatch")
        .forEach((x) => x.classList.remove("pd-swatch--active"));
      s.classList.add("pd-swatch--active");
    });
  });
}

/* ── Accordion expand/collapse ── */
function initAccordion() {
  document.querySelectorAll(".pd-accordion__head").forEach((head) => {
    head.addEventListener("click", () => {
      head
        .closest(".pd-accordion__item")
        .classList.toggle("pd-accordion__item--open");
    });
  });
}

/* ── Add to Cart / Buy Now ── */
function initActions(product) {
  const imgSrc = `../${product.image_url.replace("./", "")}`;
  const cartProduct = { ...product, image_url: imgSrc };

  const addBtn = document.getElementById("pd-add-cart");
  const buyBtn = document.getElementById("pd-buy-now");

  const st = stockState(product.stock);
  const soldOut = !st.canBuy;
  if (soldOut) {
    for (const b of [addBtn, buyBtn]) {
      b.disabled = true;
      b.title = st.label;
    }
    addBtn.querySelector("span").textContent =
      st.kind === "out" ? "Out of stock" : "Unavailable";
  }

  /** Returns true when the cart now holds this product. */
  const addToCart = () => {
    if (soldOut) {
      toastError(`${product.name}: ${st.label.toLowerCase()}.`);
      return false;
    }
    const qty = parseInt(document.getElementById("pd-qty-val")?.value, 10) || 1;
    const r = cart.add(cartProduct, qty);
    if (r.added > 0) {
      toastSuccess(
        `${r.added > 1 ? r.added + " × " : ""}${product.name} added to cart!`,
      );
    } else if (r.capped) {
      toastError(`All ${cart.quantityOf(product.id)} in stock are already in your cart.`);
    }
    if (r.capped && r.added > 0) {
      toastError(`Only ${cart.quantityOf(product.id)} in stock — cart updated to that.`);
    }
    addBtn.classList.add("in-cart");
    addBtn.querySelector("span").textContent = "Added to Cart";
    return cart.has(product.id);
  };

  addBtn.addEventListener("click", () => {
    addBtn.classList.add("pd-btn-pop");
    setTimeout(() => addBtn.classList.remove("pd-btn-pop"), 300);
    addToCart();
  });

  buyBtn.addEventListener("click", () => {
    buyBtn.classList.add("pd-btn-pop");
    setTimeout(() => buyBtn.classList.remove("pd-btn-pop"), 300);
    if (!addToCart()) return;
    toastSuccess("Redirecting to checkout…");
    setTimeout(() => {
      window.location.href = "./checkout.html";
    }, 400);
  });

  if (!soldOut && cart.has(product.id)) {
    addBtn.classList.add("in-cart");
    addBtn.querySelector("span").textContent = "Added to Cart";
  }
}

/* ── Related products (same category, excluding current) ── */
async function loadRelated(product) {
  try {
    const all = await fetchProducts(product.category);
    const related = all.filter((p) => p.id !== product.id).slice(0, 4);

    if (!related.length) return;

    relatedSection.style.display = "";
    relatedGrid.innerHTML = related
      .map((p, i) =>
        productCard(p, {
          showBadge: false,
          depth: "pages",
          revealDelay: i * 60,
        }),
      )
      .join("");
    initCartButtons(relatedGrid);
    initScrollReveal(relatedGrid);
  } catch (err) {
    /* related products are a bonus section — fail silently, keep it hidden */
  }
}

function e(s) {
  const d = document.createElement("div");
  d.textContent = String(s ?? "");
  return d.innerHTML;
}
