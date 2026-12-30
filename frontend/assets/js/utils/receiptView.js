/** receiptView.js — turns the backend's receipt into HTML. */

export function esc(s) {
  return String(s ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

/** Whole rupees plain; paisa shown when there are any (a discounted total can have them). */
export const money = (n) => {
  const v = Number(n);
  const whole = Math.round(v * 100) % 100 === 0;
  return `Rs. ${v.toLocaleString("en-PK", {
    minimumFractionDigits: whole ? 0 : 2,
    maximumFractionDigits: whole ? 0 : 2,
  })}`;
};

/** "1 Dec 2026, 3:30 pm" in Pakistan time, or "—" when there is no date. */
export function formatDate(iso) {
  if (!iso) return "—";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "—";
  return d.toLocaleString("en-GB", {
    day: "numeric", month: "short", year: "numeric",
    hour: "numeric", minute: "2-digit", hour12: true, timeZone: "Asia/Karachi",
  });
}

export function receiptHTML(r) {
  const p = r.payment;
  const c = r.customer;
  const rows = r.items
    .map(
      (i) => `
      <tr>
        <td>${esc(i.name)}</td>
        <td class="num">${esc(i.quantity)}</td>
        <td class="num">${money(i.unit_price)}</td>
        <td class="num">${money(i.line_total)}</td>
      </tr>`,
    )
    .join("");
  return `
    <article class="receipt" aria-label="${esc(r.title)}">
      <header class="receipt__head">
        <div>
          <p class="receipt__brand">RoomFit</p>
          <h1 class="receipt__title">${esc(r.title)}</h1>
        </div>
        <dl class="receipt__meta">
          <div><dt>Receipt no.</dt><dd>${esc(r.receipt_number)}</dd></div>
          <div><dt>Order no.</dt><dd>#${esc(r.order_id)}</dd></div>
          <div><dt>Order date</dt><dd>${esc(formatDate(r.order_date))}</dd></div>
          <div><dt>Order status</dt><dd>${esc(r.order_status_label)}</dd></div>
        </dl>
      </header>

      <div class="receipt__pay receipt__pay--${esc(p.key)}${p.is_paid ? " is-paid" : ""}">
        <strong>${esc(p.method_label)}</strong>
        <span>${esc(p.label)}</span>
        ${p.notice ? `<em>${esc(p.notice)}</em>` : ""}
      </div>

      <section class="receipt__cols">
        <div>
          <h2>Customer</h2>
          <p>${esc(c.name)}<br>${esc(c.email)}<br>${esc(c.phone)}</p>
        </div>
        <div>
          <h2>Delivery address</h2>
          <p>${c.address ? esc(c.address) : "Not recorded"}</p>
        </div>
      </section>

      <table class="receipt__items">
        <thead><tr><th>Item</th><th class="num">Qty</th><th class="num">Unit price</th><th class="num">Amount</th></tr></thead>
        <tbody>${rows}</tbody>
      </table>

      <dl class="receipt__totals">
        <div><dt>Subtotal</dt><dd>${money(r.subtotal)}</dd></div>
        ${r.discount ? `<div><dt>Discount${r.discount.code ? ` (${esc(r.discount.code)})` : ""}</dt><dd>−${money(r.discount.amount)}</dd></div>` : ""}
        ${r.adjustments ? `<div><dt>Other adjustments (as recorded)</dt><dd>${money(r.adjustments)}</dd></div>` : ""}
        <div class="receipt__grand"><dt>Total</dt><dd>${money(r.total)}</dd></div>
      </dl>
      ${r.refund_due != null ? `<p class="receipt__refund">Amount to be refunded: <strong>${money(r.refund_due)}</strong> (the amount actually paid). It has not been refunded yet.</p>` : ""}
      <p class="receipt__foot">Prices are those charged when the order was placed.</p>
    </article>`;
}
