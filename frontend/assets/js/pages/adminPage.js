/** Admin dashboard — order confirmation and fulfilment. */

import {
  login,
  getToken,
  clearToken,
  fetchStats,
  fetchOrders,
  updateOrderStatus,
  updatePayment,
} from "../api/adminApi.js";
import { toastSuccess, toastError } from "../components/toast.js";
import {
  renderCatalogue,
  renderAnalytics,
  renderReviews,
} from "./adminCatalogue.js?v=2";
import { renderDiscounts } from "./adminDiscounts.js?v=1";

const PAY_LABEL = {
  cod: "Cash on Delivery",
  nayapay: "NayaPay",
  jazzcash: "JazzCash",
  safepay: "Safepay",
  easypaisa: "EasyPaisa",
};
const PAY_STATUS_LABEL = {
  awaiting: "Awaiting check",
  paid: "Received",
  rejected: "Rejected",
  refund_required: "Paid — refund required",
  cod: "On delivery",
  unpaid: "Unpaid",
};
const PAY_BADGE = {
  awaiting: "pending",
  paid: "delivered",
  rejected: "cancelled",
  refund_required: "cancelled",
};

const STATUS_LABEL = {
  pending: "Pending",
  confirmed: "Confirmed",
  shipped: "Shipped",
  delivered: "Delivered",
  cancelled: "Cancelled",
  expired: "Expired",
};

const money = (n) => `Rs. ${Number(n || 0).toLocaleString("en-PK")}`;

function esc(s) {
  const d = document.createElement("div");
  d.textContent = String(s ?? "");
  return d.innerHTML;
}

function when(iso) {
  if (!iso) return "—";
  const d = new Date(iso);
  return Number.isNaN(d.getTime())
    ? "—"
    : d.toLocaleString("en-PK", {
        day: "numeric",
        month: "short",
        hour: "2-digit",
        minute: "2-digit",
      });
}

export function initAdminPage(rootId = "admin-root") {
  const root = document.getElementById(rootId);
  if (!root) return;

  let filter = "";
  let orders = [];
  let stats = null;
  let busyId = null;
  let tab = "orders";

  const TABS = [
    { id: "orders", label: "Orders" },
    { id: "catalogue", label: "Catalogue" },
    { id: "discounts", label: "Discounts" },
    { id: "reviews", label: "Reviews" },
    { id: "insights", label: "Insights" },
  ];

  /** Chrome shared by all three tabs: the switcher and the sign-out. */
  function shell() {
    return `
      <div class="admin-tabs" role="tablist">
        ${TABS.map(
          (t) => `
          <button type="button" role="tab" aria-selected="${t.id === tab}"
                  class="admin-tab${t.id === tab ? " is-active" : ""}"
                  data-tab="${t.id}">${t.label}</button>`,
        ).join("")}
        <button type="button" class="btn btn--outline btn--sm admin-tabs__out"
                id="admin-signout">Sign out</button>
      </div>
      <div id="admin-tabpanel"></div>`;
  }

  function mountShell() {
    root.innerHTML = shell();
    root.querySelectorAll("[data-tab]").forEach((btn) => {
      btn.addEventListener("click", () => {
        tab = btn.dataset.tab;
        show();
      });
    });
    document.getElementById("admin-signout").addEventListener("click", () => {
      clearToken();
      renderLogin();
    });
    return document.getElementById("admin-tabpanel");
  }

  /** Render whichever tab is selected into the shared panel. */
  function show() {
    const panel = mountShell();
    if (tab === "catalogue") {
      // A deleted or hidden product changes the storefront, so the orders
      // tab's counts are refetched next time it is opened.
      renderCatalogue(panel, {
        onReload: () => {
          stats = null;
        },
      });
    } else if (tab === "discounts") {
      renderDiscounts(panel);
    } else if (tab === "reviews") {
      renderReviews(panel);
    } else if (tab === "insights") {
      renderAnalytics(panel);
    } else {
      panelRoot = panel;
      load();
    }
  }

  let panelRoot = null;

  document.addEventListener("admin:signed-out", () => {
    toastError("Your session expired — please sign in again.");
    renderLogin();
  });

  // ── Sign in ─────────────────────────────────────────

  function renderLogin(message = "") {
    root.innerHTML = `
      <div class="admin-login">
        <h1>Admin sign-in</h1>
        <p>Orders contain customers' personal details, so this area is protected.</p>
        ${message ? `<p class="admin-login__error">${esc(message)}</p>` : ""}
        <form id="admin-login-form" autocomplete="off">
          <div class="form-group">
            <label for="admin-pw">Password</label>
            <input id="admin-pw" type="password" autocomplete="current-password" required />
          </div>
          <button type="submit" class="btn btn--primary btn--lg" id="admin-login-btn">Sign in</button>
        </form>
      </div>`;

    const form = document.getElementById("admin-login-form");
    form.addEventListener("submit", async (event) => {
      event.preventDefault();
      const btn = document.getElementById("admin-login-btn");
      const password = document.getElementById("admin-pw").value;
      btn.disabled = true;
      btn.textContent = "Signing in…";
      try {
        await login(password);
        show();
      } catch (err) {
        // 503 means nobody set a password, which is a different problem from
        // getting one wrong, and the message says so.
        renderLogin(err?.message || "Could not sign in.");
      }
    });
    document.getElementById("admin-pw")?.focus();
  }

  // ── Dashboard ───────────────────────────────────────

  function statCards() {
    if (!stats) return "";
    return `
      <div class="admin-stats">
        <div class="admin-stat"><strong>${stats.total_orders}</strong><span>Orders</span></div>
        <div class="admin-stat"><strong>${stats.pending}</strong><span>Awaiting confirmation</span></div>
        <div class="admin-stat"><strong>${money(stats.revenue)}</strong><span>Revenue (excl. cancelled)</span></div>
      </div>`;
  }

  function filterBar() {
    const counts = stats?.by_status || {};
    const options = [
      "",
      "pending",
      "confirmed",
      "shipped",
      "delivered",
      "cancelled",
      "expired",
    ];
    return `
      <div class="admin-filters" role="group" aria-label="Filter orders by status">
        ${options
          .map((value) => {
            const label = value ? STATUS_LABEL[value] : "All";
            const n = value ? counts[value] || 0 : (stats?.total_orders ?? 0);
            return `<button type="button" class="admin-filter${filter === value ? " is-active" : ""}"
                          data-filter="${value}">${label} <span>${n}</span></button>`;
          })
          .join("")}
      </div>`;
  }

  function orderCard(o) {
    const items = (o.items || [])
      .map((i) => `${esc(i.name)} ×${i.quantity || 1}`)
      .join(", ");
    return `
      <article class="admin-order">
        <header class="admin-order__head">
          <div>
            <h3>Order #${o.id}</h3>
            <p class="admin-order__when">${when(o.created_at)}</p>
          </div>
          <span class="admin-badge admin-badge--${esc(o.status)}">${esc(STATUS_LABEL[o.status] || o.status)}</span>
        </header>

        <dl class="admin-order__facts">
          <div><dt>Customer</dt><dd>${esc(o.customer_name)}</dd></div>
          <div><dt>Phone</dt><dd><a href="tel:${esc(o.customer_phone)}">${esc(o.customer_phone)}</a></dd></div>
          <div><dt>Email</dt><dd><a href="mailto:${esc(o.customer_email)}">${esc(o.customer_email)}</a></dd></div>
          <div><dt>Address</dt><dd>${esc(o.shipping_address || "—")}</dd></div>
          <div><dt>Items</dt><dd>${items || "—"}</dd></div>
          <div><dt>Payment</dt><dd>${PAY_LABEL[o.payment_method] || esc(o.payment_method)}</dd></div>
          ${
            ["nayapay", "jazzcash", "safepay"].includes(o.payment_method)
              ? `
            <div><dt>Transaction ID</dt><dd><code>${esc(o.payment_reference || "—")}</code></dd></div>
            <div><dt>Payment status</dt><dd><span class="admin-badge admin-badge--${PAY_BADGE[o.payment_status] || "pending"}">${esc(PAY_STATUS_LABEL[o.payment_status] || o.payment_status)}</span></dd></div>`
              : ""
          }
        </dl>

        <footer class="admin-order__foot">
          <strong class="admin-order__total">${money(o.total_amount)}</strong>
          <div class="admin-order__actions">
            ${(o.next_payments || [])
              .map(
                (s) => `
              <button type="button"
                      class="btn btn--sm ${s === "rejected" ? "btn--outline admin-danger" : "btn--primary"}"
                      data-pay="${o.id}" data-to="${s}" ${busyId === o.id ? "disabled" : ""}>
                ${s === "paid" ? "Payment received" : "Reject payment"}
              </button>`,
              )
              .join("")}
            ${
              o.next_statuses.length
                ? o.next_statuses
                    .map(
                      (s) => `
                  <button type="button"
                          class="btn btn--sm ${s === "cancelled" ? "btn--outline admin-danger" : "btn--primary"}"
                          data-advance="${o.id}" data-to="${s}" ${busyId === o.id ? "disabled" : ""}>
                    ${busyId === o.id ? "Working…" : `Mark ${esc(STATUS_LABEL[s].toLowerCase())}`}
                  </button>`,
                    )
                    .join("")
                : `<span class="admin-order__final">No further action</span>`
            }
          </div>
        </footer>
      </article>`;
  }

  function renderDashboard() {
    const target = panelRoot || root;
    target.innerHTML = `
      <div class="admin-head">
        <div>
          <h1>Orders</h1>
          <p>Confirm, ship and close out customer orders.</p>
        </div>
      </div>
      ${statCards()}
      ${filterBar()}
      ${
        orders.length
          ? `<div class="admin-orders">${orders.map(orderCard).join("")}</div>`
          : `<p class="admin-empty">No ${filter ? esc(STATUS_LABEL[filter].toLowerCase()) : ""} orders yet.</p>`
      }`;

    target.querySelectorAll("[data-filter]").forEach((btn) => {
      btn.addEventListener("click", () => {
        filter = btn.dataset.filter;
        load();
      });
    });

    target.querySelectorAll("[data-pay]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        const id = Number(btn.dataset.pay);
        const to = btn.dataset.to;
        const order = orders.find((x) => x.id === id);
        const ask =
          to === "paid"
            ? `Mark payment received for order #${id}?\n\nCheck NayaPay first: transaction ${order?.payment_reference}, amount ${money(order?.total_amount)}.`
            : `Reject the payment for order #${id}? The customer is emailed to send the correct ID.`;
        if (!confirm(ask)) return;
        busyId = id;
        renderDashboard();
        try {
          await updatePayment(id, to);
          toastSuccess(
            to === "paid"
              ? `Order #${id}: payment received. You can confirm it now.`
              : `Order #${id}: payment rejected.`,
          );
          busyId = null;
          await load();
        } catch (err) {
          busyId = null;
          renderDashboard();
          toastError(err?.message || "Could not update the payment.");
        }
      });
    });

    target.querySelectorAll("[data-advance]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        const id = Number(btn.dataset.advance);
        const to = btn.dataset.to;
        if (
          to === "cancelled" &&
          !confirm(
            `Cancel order #${id}? This cannot be undone, and the customer is emailed.`,
          )
        ) {
          return;
        }
        busyId = id;
        renderDashboard();
        try {
          await updateOrderStatus(id, to);
          toastSuccess(
            `Order #${id} marked ${STATUS_LABEL[to].toLowerCase()}.`,
          );
          busyId = null;
          await load();
        } catch (err) {
          busyId = null;
          renderDashboard();
          toastError(err?.message || "Could not update the order.");
        }
      });
    });
  }

  async function load() {
    try {
      // Both together: the filter counts come from stats, so a stale stats
      // block would label the buttons with numbers the list contradicts.
      [stats, orders] = await Promise.all([fetchStats(), fetchOrders(filter)]);
      renderDashboard();
    } catch (err) {
      if (!getToken()) return; // the signed-out handler already reacted
      (panelRoot || root).innerHTML =
        `<p class="admin-empty">${esc(err?.message || "Could not load orders.")}</p>`;
    }
  }

  if (getToken()) show();
  else renderLogin();
}
