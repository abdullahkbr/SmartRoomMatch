/** Admin dashboard — catalogue and analytics tabs. */

import {
  fetchAdminProducts,
  createProduct,
  patchProduct,
  deleteProduct,
  fetchAnalytics,
  fetchAdminReviews,
  setReviewHidden,
  deleteReview,
} from "../api/adminApi.js";
import { toastSuccess, toastError } from "../components/toast.js";
import { PLACEHOLDER_IMG } from "../utils/placeholder.js";

const money = (n) => `Rs. ${Number(n || 0).toLocaleString("en-PK")}`;

function esc(s) {
  const d = document.createElement("div");
  d.textContent = String(s ?? "");
  return d.innerHTML;
}

/** Product images are either a backend URL or a path relative to the site. */
function imageSrc(url) {
  const raw = String(url || "");
  if (/^https?:\/\//i.test(raw)) return raw;
  return `../${raw.replace(/^\.\//, "")}`;
}

export function renderCatalogue(root, { onReload }) {
  let products = [];
  let query = "";
  let busy = null;
  let adding = false;

  function productRow(p) {
    const low = (p.stock ?? 0) <= 3;
    return `
      <tr class="${p.is_hidden ? "is-hidden-row" : ""}">
        <td class="admin-cell-img">
          <img src="${esc(imageSrc(p.image_url))}" alt="" loading="lazy"
               onerror="this.onerror=null;this.src='${PLACEHOLDER_IMG}'" />
        </td>
        <td>
          <span class="admin-prod__name">${esc(p.name)}</span>
          <span class="admin-prod__meta">${esc(p.category)} · ${esc((p.subcategory || "").replace(/_/g, " "))}</span>
        </td>
        <td class="admin-cell-num">${money(p.price)}</td>
        <td class="admin-cell-stock">
          <div class="admin-stepper">
            <button type="button" data-stock="${p.id}" data-by="-1"
                    ${busy === p.id ? "disabled" : ""} aria-label="Decrease stock">−</button>
            <span class="${low ? "is-low" : ""}">${p.stock ?? 0}</span>
            <button type="button" data-stock="${p.id}" data-by="1"
                    ${busy === p.id ? "disabled" : ""} aria-label="Increase stock">+</button>
          </div>
        </td>
        <td>
          <span class="admin-badge admin-badge--${p.is_hidden ? "cancelled" : "delivered"}">
            ${p.is_hidden ? "Hidden" : "Live"}
          </span>
        </td>
        <td class="admin-cell-actions">
          <button type="button" class="btn btn--outline btn--sm" data-toggle="${p.id}"
                  ${busy === p.id ? "disabled" : ""}>${p.is_hidden ? "Show" : "Hide"}</button>
          <button type="button" class="btn btn--outline btn--sm admin-danger" data-delete="${p.id}"
                  ${busy === p.id ? "disabled" : ""}>Delete</button>
        </td>
      </tr>`;
  }

  function addForm() {
    if (!adding) {
      return `<button type="button" class="btn btn--primary" id="admin-add-open">+ Add product</button>`;
    }
    return `
      <form class="admin-form" id="admin-add-form">
        <h3>New product</h3>
        <div class="admin-form__grid">
          <label>Name<input name="name" required minlength="2" /></label>
          <label>Room<input name="category" required placeholder="Living Room" list="admin-cats" /></label>
          <label>Type<input name="subcategory" required placeholder="sofas" /></label>
          <label>Price (Rs.)<input name="price" type="number" min="1" step="any" required /></label>
          <label>Stock<input name="stock" type="number" min="0" step="1" value="1" /></label>
          <label>Width (cm)<input name="width_cm" type="number" min="1" step="any" /></label>
          <label>Depth (cm)<input name="depth_cm" type="number" min="1" step="any" /></label>
          <label>Height (cm)<input name="height_cm" type="number" min="1" step="any" /></label>
          <label>Colour<input name="color" placeholder="Beige" /></label>
          <label>Swatch<input name="color_hex" type="color" value="#C9A96E" /></label>
        </div>
        <label class="admin-form__wide">Image
          <input name="image" type="file" accept="image/jpeg,image/png,image/webp" />
        </label>
        <p class="admin-form__hint">A product needs an image — it appears in the store grid,
           the cart and the scanner results.</p>
        <div class="admin-form__actions">
          <button type="button" class="btn btn--outline" id="admin-add-cancel">Cancel</button>
          <button type="submit" class="btn btn--primary" id="admin-add-save">Save product</button>
        </div>
      </form>
      <datalist id="admin-cats">
        ${[...new Set(products.map((p) => p.category))]
          .map((c) => `<option value="${esc(c)}"></option>`)
          .join("")}
      </datalist>`;
  }

  function render() {
    root.innerHTML = `
      <div class="admin-head">
        <div>
          <h1>Catalogue</h1>
          <p>${products.length} product${products.length === 1 ? "" : "s"} ·
             ${products.filter((p) => p.is_hidden).length} hidden</p>
        </div>
        <input class="admin-search" id="admin-prod-search" type="search"
               placeholder="Search products…" value="${esc(query)}" />
      </div>
      <div class="admin-addbar">${addForm()}</div>
      ${
        products.length
          ? `
        <div class="admin-table-wrap">
          <table class="admin-table">
            <thead><tr>
              <th></th><th>Product</th><th>Price</th><th>Stock</th><th>Status</th><th></th>
            </tr></thead>
            <tbody>${products.map(productRow).join("")}</tbody>
          </table>
        </div>`
          : `<p class="admin-empty">No products match.</p>`
      }`;
    bind();
  }

  function bind() {
    const search = document.getElementById("admin-prod-search");
    if (search) {
      let timer;
      search.addEventListener("input", () => {
        clearTimeout(timer);
        query = search.value;
        timer = setTimeout(load, 250);
      });
    }

    document.getElementById("admin-add-open")?.addEventListener("click", () => {
      adding = true;
      render();
    });
    document
      .getElementById("admin-add-cancel")
      ?.addEventListener("click", () => {
        adding = false;
        render();
      });
    document
      .getElementById("admin-add-form")
      ?.addEventListener("submit", submitNew);

    root.querySelectorAll("[data-stock]").forEach((btn) => {
      btn.addEventListener("click", () =>
        nudgeStock(Number(btn.dataset.stock), Number(btn.dataset.by)),
      );
    });
    root.querySelectorAll("[data-toggle]").forEach((btn) => {
      btn.addEventListener("click", () =>
        toggleHidden(Number(btn.dataset.toggle)),
      );
    });
    root.querySelectorAll("[data-delete]").forEach((btn) => {
      btn.addEventListener("click", () =>
        removeProduct(Number(btn.dataset.delete)),
      );
    });
  }

  async function nudgeStock(id, by) {
    busy = id;
    render();
    try {
      // Sent as a delta, not a total: two people nudging at once then add up
      // instead of overwriting each other.
      const updated = await patchProduct(id, { stock_delta: by });
      products = products.map((p) =>
        p.id === id ? { ...p, stock: updated.stock } : p,
      );
    } catch (err) {
      toastError(err?.message || "Could not update stock.");
    } finally {
      busy = null;
      render();
    }
  }

  async function toggleHidden(id) {
    const current = products.find((p) => p.id === id);
    busy = id;
    render();
    try {
      const updated = await patchProduct(id, { is_hidden: !current.is_hidden });
      products = products.map((p) =>
        p.id === id ? { ...p, is_hidden: updated.is_hidden } : p,
      );
      toastSuccess(
        `${updated.name} is now ${updated.is_hidden ? "hidden" : "live"}.`,
      );
    } catch (err) {
      toastError(err?.message || "Could not change visibility.");
    } finally {
      busy = null;
      render();
    }
  }

  async function removeProduct(id) {
    const product = products.find((p) => p.id === id);
    if (
      !confirm(
        `Delete "${product?.name}" permanently?\n\n` +
          `Hiding is usually better — a hidden product leaves the store but stays ` +
          `in your records. Deleting cannot be undone.`,
      )
    )
      return;
    busy = id;
    render();
    try {
      await deleteProduct(id);
      products = products.filter((p) => p.id !== id);
      toastSuccess("Product deleted.");
      onReload?.();
    } catch (err) {
      toastError(err?.message || "Could not delete the product.");
    } finally {
      busy = null;
      render();
    }
  }

  async function submitNew(event) {
    event.preventDefault();
    const form = event.currentTarget;
    const save = document.getElementById("admin-add-save");
    save.disabled = true;
    save.textContent = "Saving…";
    try {
      const data = new FormData(form);
      // An empty file input still serialises as a part; drop it so the
      // backend sees "no image" rather than a zero-byte upload.
      const file = data.get("image");
      if (!file || !file.size) data.delete("image");
      for (const [k, v] of [...data.entries()]) {
        if (v === "") data.delete(k);
      }
      const created = await createProduct(data);
      toastSuccess(`${created.name} added.`);
      adding = false;
      await load();
      onReload?.();
    } catch (err) {
      toastError(err?.message || "Could not add the product.");
      save.disabled = false;
      save.textContent = "Save product";
    }
  }

  async function load() {
    try {
      products = await fetchAdminProducts(query);
      render();
    } catch (err) {
      root.innerHTML = `<p class="admin-empty">${esc(err?.message || "Could not load products.")}</p>`;
    }
  }

  load();
}

/** Horizontal bars, widths relative to the largest value in the set. */
function barChart(title, rows, { empty = "Nothing recorded yet." } = {}) {
  if (!rows.length) {
    return `<section class="admin-chart"><h3>${esc(title)}</h3>
            <p class="admin-chart__empty">${esc(empty)}</p></section>`;
  }
  const max = Math.max(...rows.map((r) => r.value), 1);
  return `
    <section class="admin-chart">
      <h3>${esc(title)}</h3>
      <ul class="admin-bars">
        ${rows
          .map(
            (r) => `
          <li class="admin-bar">
            <span class="admin-bar__label" title="${esc(r.label)}">${esc(r.label)}</span>
            <span class="admin-bar__track">
              <span class="admin-bar__fill" style="width:${Math.max(3, (r.value / max) * 100)}%"></span>
            </span>
            <span class="admin-bar__value">${r.value}</span>
          </li>`,
          )
          .join("")}
      </ul>
    </section>`;
}

/** Visits per day as a filled sparkline. */
function sparkline(rows) {
  if (rows.length < 2) {
    return `<section class="admin-chart admin-chart--wide"><h3>Visits per day</h3>
            <p class="admin-chart__empty">Not enough days recorded yet.</p></section>`;
  }
  const w = 600,
    h = 120,
    pad = 6;
  const max = Math.max(...rows.map((r) => r.value), 1);
  const step = (w - pad * 2) / (rows.length - 1);
  const pt = (r, i) => [
    pad + i * step,
    h - pad - (r.value / max) * (h - pad * 2),
  ];
  const points = rows.map(pt);
  const line = points
    .map(([x, y], i) => `${i ? "L" : "M"}${x.toFixed(1)} ${y.toFixed(1)}`)
    .join(" ");
  const area = `${line} L${points.at(-1)[0].toFixed(1)} ${h - pad} L${points[0][0].toFixed(1)} ${h - pad} Z`;
  return `
    <section class="admin-chart admin-chart--wide">
      <h3>Visits per day <span class="admin-chart__peak">peak ${max}</span></h3>
      <svg class="admin-spark" viewBox="0 0 ${w} ${h}" preserveAspectRatio="none" role="img"
           aria-label="Visits per day, peak ${max}">
        <path d="${area}" class="admin-spark__area"/>
        <path d="${line}" class="admin-spark__line"/>
      </svg>
      <div class="admin-spark__axis">
        <span>${esc(rows[0].label)}</span><span>${esc(rows.at(-1).label)}</span>
      </div>
    </section>`;
}

export function renderAnalytics(root) {
  let days = 30;

  async function load() {
    root.innerHTML = `<p class="admin-empty">Loading…</p>`;
    let data;
    try {
      data = await fetchAnalytics(days);
    } catch (err) {
      root.innerHTML = `<p class="admin-empty">${esc(err?.message || "Could not load analytics.")}</p>`;
      return;
    }

    const t = data.totals || {};
    root.innerHTML = `
      <div class="admin-head">
        <div>
          <h1>Insights</h1>
          <p>What people looked at, searched for and bought.</p>
        </div>
        <div class="admin-filters" role="group" aria-label="Date range">
          ${[7, 30, 90]
            .map(
              (d) => `
            <button type="button" class="admin-filter${d === days ? " is-active" : ""}"
                    data-days="${d}">${d} days</button>`,
            )
            .join("")}
        </div>
      </div>

      <div class="admin-stats">
        <div class="admin-stat"><strong>${t.visits ?? 0}</strong><span>Visits</span></div>
        <div class="admin-stat"><strong>${t.clicks ?? 0}</strong><span>Product clicks</span></div>
        <div class="admin-stat"><strong>${t.searches ?? 0}</strong><span>Searches</span></div>
        <div class="admin-stat"><strong>${t.units_sold ?? 0}</strong><span>Units sold</span></div>
      </div>

      ${sparkline(data.daily_visits || [])}

      <div class="admin-charts">
        ${barChart("Trending — actually sold", data.trending, {
          empty: "No orders in this period.",
        })}
        ${barChart("Most clicked", data.most_clicked, {
          empty: "No product clicks recorded yet.",
        })}
        ${barChart("Most searched", data.most_searched, {
          empty: "No searches recorded yet.",
        })}
        ${barChart("Where visitors come from", data.sources, {
          empty: "No visits recorded yet.",
        })}
      </div>
      <p class="admin-note">
        Trending counts units on real orders, so it cannot be inflated — clicks
        and searches are reported by the browser and are indicative only.
      </p>`;

    root.querySelectorAll("[data-days]").forEach((btn) => {
      btn.addEventListener("click", () => {
        days = Number(btn.dataset.days);
        load();
      });
    });
  }

  load();
}

export async function renderReviews(root) {
  root.innerHTML = `<p class="admin-empty">Loading reviews…</p>`;
  let rows;
  try {
    rows = await fetchAdminReviews();
  } catch (err) {
    root.innerHTML = `<p class="admin-empty">${esc(err.message || "Could not load reviews.")}</p>`;
    return;
  }
  if (!rows.length) {
    root.innerHTML = `<p class="admin-empty">No reviews yet. They appear here as shoppers post them.</p>`;
    return;
  }

  const draw = () => {
    root.innerHTML = `
      <div class="admin-table-wrap">
        <table class="admin-table">
          <thead><tr><th>Product</th><th>Rating</th><th>Review</th><th>Author</th><th>Date</th><th>Status</th><th></th></tr></thead>
          <tbody>
            ${rows
              .map(
                (r) => `
              <tr data-id="${r.id}">
                <td>${esc(r.product_name)}</td>
                <td>${"&#9733;".repeat(r.rating)}${"&#9734;".repeat(5 - r.rating)}</td>
                <td class="admin-review-text">${r.comment ? esc(r.comment) : "<em>(rating only)</em>"}</td>
                <td>${esc(r.author)}</td>
                <td>${esc(new Date(r.created_at).toLocaleDateString("en-GB"))}</td>
                <td><span class="admin-badge admin-badge--${r.is_hidden ? "cancelled" : "delivered"}">${r.is_hidden ? "Hidden" : "Visible"}</span></td>
                <td class="admin-actions">
                  <button type="button" class="btn btn--outline btn--sm" data-act="toggle">${r.is_hidden ? "Show" : "Hide"}</button>
                  <button type="button" class="btn btn--outline btn--sm" data-act="delete">Delete</button>
                </td>
              </tr>`,
              )
              .join("")}
          </tbody>
        </table>
      </div>`;
  };
  draw();

  root.addEventListener("click", async (event) => {
    const btn = event.target.closest("[data-act]");
    if (!btn) return;
    const id = Number(btn.closest("tr").dataset.id);
    const row = rows.find((r) => r.id === id);
    if (!row) return;
    btn.disabled = true;
    try {
      if (btn.dataset.act === "delete") {
        if (!confirm("Delete this review permanently?")) {
          btn.disabled = false;
          return;
        }
        await deleteReview(id);
        rows = rows.filter((r) => r.id !== id);
        toastSuccess("Review deleted.");
      } else {
        const updated = await setReviewHidden(id, !row.is_hidden);
        Object.assign(row, updated);
        toastSuccess(
          updated.is_hidden
            ? "Review hidden from the store."
            : "Review is visible again.",
        );
      }
      rows.length
        ? draw()
        : (root.innerHTML = `<p class="admin-empty">No reviews left.</p>`);
    } catch (err) {
      toastError(err.message || "That did not work.");
      btn.disabled = false;
    }
  });
}
