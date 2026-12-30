/** Admin dashboard — the Discounts tab. */

import {
  fetchAdminProducts,
  fetchDiscounts,
  createDiscount,
  patchDiscount,
  deleteDiscount,
} from "../api/adminApi.js?v=2";
import { toastSuccess, toastError } from "../components/toast.js";
import {
  STATUS,
  discountPayload,
  pickableProducts,
  toLocalInput,
} from "../utils/discountForm.js?v=1";

const money = (n) => `Rs. ${Number(n || 0).toLocaleString("en-PK")}`;

function esc(s) {
  const d = document.createElement("div");
  d.textContent = String(s ?? "");
  return d.innerHTML.replace(/"/g, "&quot;");
}

const when = (iso) =>
  iso
    ? new Date(iso).toLocaleString("en-PK", {
        day: "numeric",
        month: "short",
        year: "numeric",
        hour: "2-digit",
        minute: "2-digit",
      })
    : null;

function period(d) {
  const from = when(d.starts_at);
  const to = when(d.ends_at);
  if (!from && !to) return "No end date";
  return [from && `From ${from}`, to && `Until ${to}`].filter(Boolean).join("<br>");
}

export async function renderDiscounts(root) {
  let discounts = [];
  let products = [];
  /** null (closed), "new", or the discount being edited. */
  let form = null;
  let busy = null;

  root.innerHTML = `<p class="admin-empty">Loading discounts…</p>`;
  try {
    [discounts, products] = await Promise.all([fetchDiscounts(), fetchAdminProducts()]);
  } catch (err) {
    root.innerHTML = `<p class="admin-empty">${esc(err.message || "Could not load discounts.")}</p>`;
    return;
  }

  function productOptions(query) {
    const list = pickableProducts(products, discounts, query);
    return (
      `<option value="">${list.length ? "Choose a product…" : "No matching product"}</option>` +
      list
        .map((p) => `<option value="${p.id}">${esc(p.name)} — ${money(p.price)}</option>`)
        .join("")
    );
  }

  function formHtml() {
    if (!form) {
      return `<button type="button" class="btn btn--primary" id="disc-open">+ Add discount</button>`;
    }
    const d = form === "new" ? null : form;
    return `
      <form class="admin-form" id="disc-form" novalidate>
        <h3>${d ? `Edit discount — ${esc(d.product_name)}` : "New discount"}</h3>
        ${
          d
            ? `<p class="admin-form__hint">Original price ${money(d.original_price)}.</p>`
            : `<div class="admin-form__grid">
                 <label>Find product<input id="disc-search" type="search" placeholder="Type part of the name" /></label>
                 <label>Product<select name="product_id">${productOptions("")}</select></label>
               </div>`
        }
        <div class="admin-form__grid">
          <label>Type
            <select name="discount_type">
              <option value="percent" ${d?.discount_type !== "fixed" ? "selected" : ""}>Percentage (%)</option>
              <option value="fixed" ${d?.discount_type === "fixed" ? "selected" : ""}>Fixed amount (Rs.)</option>
            </select>
          </label>
          <label>Value<input name="value" type="number" min="0.01" step="0.01" value="${d ? d.value : ""}" /></label>
          <label>Starts (optional)<input name="starts_at" type="datetime-local" value="${toLocalInput(d?.starts_at)}" /></label>
          <label>Expires (optional)<input name="ends_at" type="datetime-local" value="${toLocalInput(d?.ends_at)}" /></label>
        </div>
        <label class="admin-check">
          <input name="is_active" type="checkbox" ${!d || d.is_active ? "checked" : ""} /> Active
        </label>
        <p class="admin-form__error" id="disc-error" role="alert"></p>
        <div class="admin-form__actions">
          <button type="button" class="btn btn--outline" id="disc-cancel">Cancel</button>
          <button type="submit" class="btn btn--primary" id="disc-save">Save discount</button>
        </div>
      </form>`;
  }

  function row(d) {
    const s = STATUS[d.status] || { label: d.status, badge: "cancelled" };
    const off = busy === d.id ? "disabled" : "";
    return `
      <tr>
        <td>
          <span class="admin-prod__name">${esc(d.product_name)}</span>
          ${d.product_hidden ? `<span class="admin-prod__meta">Hidden from the store</span>` : ""}
        </td>
        <td class="admin-cell-num">${esc(d.label)}</td>
        <td>${money(d.original_price)}</td>
        <td class="admin-cell-num">${d.sale_price == null ? "—" : money(d.sale_price)}</td>
        <td>${period(d)}</td>
        <td><span class="admin-badge admin-badge--${s.badge}">${esc(s.label)}</span></td>
        <td class="admin-cell-actions">
          <button type="button" class="btn btn--outline btn--sm" data-edit="${d.id}" ${off}>Edit</button>
          <button type="button" class="btn btn--outline btn--sm" data-toggle="${d.id}" ${off}>${d.is_active ? "Deactivate" : "Activate"}</button>
          <button type="button" class="btn btn--outline btn--sm admin-danger" data-delete="${d.id}" ${off}>Delete</button>
        </td>
      </tr>`;
  }

  function render() {
    const live = discounts.filter((d) => d.status === "active").length;
    root.innerHTML = `
      <div class="admin-head">
        <div>
          <h1>Discounts</h1>
          <p>${discounts.length} discount${discounts.length === 1 ? "" : "s"} · ${live} live</p>
        </div>
      </div>
      <div class="admin-addbar">${formHtml()}</div>
      ${
        discounts.length
          ? `<div class="admin-table-wrap">
               <table class="admin-table">
                 <thead><tr><th>Product</th><th>Discount</th><th>Price</th><th>Sale price</th><th>Dates</th><th>Status</th><th></th></tr></thead>
                 <tbody>${discounts.map(row).join("")}</tbody>
               </table>
             </div>`
          : `<p class="admin-empty">No discounts yet.</p>`
      }`;
    bind();
  }

  /** Read the list again, so statuses and sale prices are the server's. */
  async function reload() {
    discounts = await fetchDiscounts();
    render();
  }

  async function act(id, work, done) {
    busy = id;
    render();
    try {
      await work();
      toastSuccess(done);
    } catch (err) {
      toastError(err.message || "That did not work.");
    }
    busy = null;
    try {
      await reload();
    } catch {
      render();
    }
  }

  function bind() {
    const $ = (sel) => root.querySelector(sel);
    $("#disc-open")?.addEventListener("click", () => {
      form = "new";
      render();
    });
    $("#disc-cancel")?.addEventListener("click", () => {
      form = null;
      render();
    });
    $("#disc-search")?.addEventListener("input", (e) => {
      $("select[name=product_id]").innerHTML = productOptions(e.target.value);
    });
    $("#disc-form")?.addEventListener("submit", async (e) => {
      e.preventDefault();
      const el = e.target;
      const editing = form !== "new";
      const fields = Object.fromEntries(new FormData(el));
      fields.is_active = el.elements.is_active.checked;
      const { body, error } = discountPayload(fields, { editing });
      const show = (msg) => ($("#disc-error").textContent = msg);
      show(error || "");
      if (error) return;
      const save = $("#disc-save");
      save.disabled = true;
      try {
        if (editing) await patchDiscount(form.id, body);
        else await createDiscount(body);
      } catch (err) {
        // The form stays open with what was typed.
        save.disabled = false;
        return show(err.message || "Could not save the discount.");
      }
      form = null;
      toastSuccess(editing ? "Discount updated." : "Discount added.");
      try {
        await reload();
      } catch (err) {
        render();
        toastError(err.message || "Saved, but the list could not be refreshed.");
      }
    });

    const find = (id) => discounts.find((d) => d.id === Number(id));
    root.querySelectorAll("[data-edit]").forEach((b) =>
      b.addEventListener("click", () => {
        form = find(b.dataset.edit);
        render();
      }),
    );
    root.querySelectorAll("[data-toggle]").forEach((b) =>
      b.addEventListener("click", () => {
        const d = find(b.dataset.toggle);
        act(
          d.id,
          () => patchDiscount(d.id, { is_active: !d.is_active }),
          d.is_active ? "Discount switched off." : "Discount switched on.",
        );
      }),
    );
    root.querySelectorAll("[data-delete]").forEach((b) =>
      b.addEventListener("click", () => {
        const d = find(b.dataset.delete);
        if (!confirm(`Delete the discount on "${d.product_name}"?`)) return;
        if (form !== "new" && form?.id === d.id) form = null;
        act(d.id, () => deleteDiscount(d.id), "Discount deleted.");
      }),
    );
  }

  render();
}
