import test from "node:test";
import assert from "node:assert/strict";
import { esc, money, formatDate, receiptHTML } from "../assets/js/utils/receiptView.js";

const base = () => ({
  receipt_number: "RF-000007", order_id: 7, title: "Order receipt",
  order_date: "2026-12-01T10:30:00+00:00", order_status_label: "Order placed",
  items: [
    { name: "Oak Sofa", unit_price: 22500, quantity: 2, line_total: 45000 },
    { name: "Side Lamp", unit_price: 1500, quantity: 3, line_total: 4500 },
  ],
  subtotal: 49500, adjustments: 0, total: 49500,
  customer: { name: "Ayesha Khan", email: "a@example.com", phone: "03001234567", address: "House 12, Islamabad" },
  payment: { method_label: "Cash on Delivery", key: "cod_due", is_paid: false,
             label: "Cash on Delivery — to be paid when the order is delivered.", notice: "Payment has not been collected yet." },
});

test("escapes everything that came from a customer", () => {
  assert.equal(esc(`<img src=x onerror="a('b')">&`), "&lt;img src=x onerror=&quot;a(&#39;b&#39;)&quot;&gt;&amp;");
  const r = base();
  r.customer.name = "<script>alert(1)</script>";
  r.customer.address = `"><b>`;
  r.items[0].name = "<i>Sofa</i>";
  const html = receiptHTML(r);
  assert.ok(!html.includes("<script>") && !html.includes("<i>Sofa</i>") && !html.includes('"><b>'));
  assert.ok(html.includes("&lt;script&gt;"));
});

test("shows number, date, items, quantities, unit prices and totals", () => {
  const html = receiptHTML(base());
  for (const t of ["RF-000007", "#7", "Oak Sofa", "Side Lamp", "Rs. 22,500", "Rs. 45,000", "Rs. 1,500", "Rs. 4,500", "Subtotal", "Rs. 49,500", "Ayesha Khan", "House 12, Islamabad"])
    assert.ok(html.includes(t), t);
  assert.match(html, /1 Dec 2026/);
});

test("payment wording is exactly what the server said, and unpaid is never styled as paid", () => {
  const html = receiptHTML(base());
  assert.ok(html.includes("to be paid when the order is delivered"));
  assert.ok(html.includes("Payment has not been collected yet."));
  assert.ok(!html.includes("is-paid"));
  const p = base();
  p.payment = { method_label: "Safepay", key: "paid", is_paid: true, label: "Paid via Safepay.", notice: "" };
  const paid = receiptHTML(p);
  assert.ok(paid.includes("is-paid") && paid.includes("Paid via Safepay."));
  assert.ok(!paid.includes("<em>"));
});

test("adjustments only appear when the backend reports one; no invented delivery or discount rows", () => {
  assert.ok(!receiptHTML(base()).includes("adjustments"));
  const r = base(); r.adjustments = 500; r.total = 50000;
  const html = receiptHTML(r);
  assert.ok(html.includes("Other adjustments (as recorded)") && html.includes("Rs. 50,000"));
  for (const html2 of [receiptHTML(base()), html]) {
    assert.ok(!/delivery charge|discount|shipping fee|tax/i.test(html2));
  }
});

test("a missing address and a bad date are shown plainly", () => {
  const r = base(); r.customer.address = null; r.order_date = null;
  const html = receiptHTML(r);
  assert.ok(html.includes("Not recorded"));
  assert.equal(formatDate(null), "—");
  assert.equal(formatDate("nonsense"), "—");
});

test("never prints a payment reference or tracker even if one were sent", () => {
  const r = base(); r.payment.payment_reference = "track_SECRET"; r.payment_reference = "track_SECRET";
  assert.ok(!receiptHTML(r).includes("track_SECRET"));
});

test("money formatting", () => assert.equal(money(1234567), "Rs. 1,234,567"));
