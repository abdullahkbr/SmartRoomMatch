/** receiptPage.js — pages/receipt.html?order=<id> */
import { fetchReceipt, recallOrderPhone, rememberOrderPhone } from "../api/ordersApi.js";
import { receiptHTML, esc } from "../utils/receiptView.js";
import { parseProductId } from "../utils/productView.js";

export function initReceiptPage(rootId = "receipt-root") {
  const root = document.getElementById(rootId);
  if (!root) return;

  // Same digits-only rule as ids elsewhere; anything else makes no request.
  const orderId = parseProductId(new URLSearchParams(location.search).get("order") ?? "");
  if (orderId === null) {
    askOrderAndPhone(root);
    return;
  }
  const phone = recallOrderPhone(orderId);
  if (phone) show(root, orderId, phone);
  else askPhone(root, orderId);
}

function message(root, title, text, extra = "") {
  root.innerHTML = `
    <div class="checkout-done" role="alert">
      <h2>${esc(title)}</h2>
      <p>${esc(text)}</p>
      ${extra}
    </div>`;
}

function askPhone(root, orderId, problem = "") {
  root.innerHTML = `
    <div class="checkout-done">
      <h2>Receipt for order #${esc(orderId)}</h2>
      <p>Enter the phone number you used at checkout to see this receipt.</p>
      ${problem ? `<p class="pay-msg is-error" role="alert">${esc(problem)}</p>` : ""}
      <div class="track-search">
        <input id="rc-phone" type="tel" placeholder="Phone number (e.g. 03XXXXXXXXX)" />
        <button type="button" class="btn btn--primary" data-go>Show receipt</button>
      </div>
    </div>`;
  const input = root.querySelector("#rc-phone");
  const go = () => show(root, orderId, input.value.trim());
  root.querySelector("[data-go]").addEventListener("click", go);
  input.addEventListener("keydown", (e) => e.key === "Enter" && go());
  input.focus();
}

function askOrderAndPhone(root) {
  root.innerHTML = `
    <div class="checkout-done">
      <h2>Find your receipt</h2>
      <p>Enter your order number and the phone number you used at checkout.</p>
      <div class="track-search">
        <input id="rc-order" type="text" inputmode="numeric" placeholder="Order number (e.g. 42)" />
        <input id="rc-phone" type="tel" placeholder="Phone number" />
        <button type="button" class="btn btn--primary" data-go>Show receipt</button>
      </div>
    </div>`;
  const go = () => {
    const id = parseProductId(root.querySelector("#rc-order").value.trim().replace(/^#/, ""));
    if (id === null) return message(root, "That is not an order number", "Order numbers are digits only.",
      `<p><a class="btn btn--outline" href="./receipt.html">Try again</a></p>`);
    show(root, id, root.querySelector("#rc-phone").value.trim());
  };
  root.querySelector("[data-go]").addEventListener("click", go);
}

async function show(root, orderId, phone) {
  if (phone.replace(/\D/g, "").length < 10) {
    askPhone(root, orderId, "Enter a valid phone number.");
    return;
  }
  root.innerHTML = `<p class="empty-state">Loading your receipt…</p>`;
  let receipt;
  try {
    receipt = await fetchReceipt(orderId, phone);
  } catch (err) {
    // 404/400: the number and phone do not match (one answer, on purpose).
    if (err?.status === 404 || err?.status === 400) {
      askPhone(root, orderId, "No order matches that order number and phone number.");
    } else if (err?.status === 429) {
      message(root, "Too many attempts", "Please wait a few minutes and try again.");
    } else {
      message(root, "Can’t load the receipt right now", "The store could not be reached. Try again in a moment.",
        `<button type="button" class="btn btn--primary" data-retry>Try again</button>`);
      root.querySelector("[data-retry]")?.addEventListener("click", () => show(root, orderId, phone));
    }
    return;
  }
  rememberOrderPhone(orderId, phone);
  document.title = `${receipt.title} ${receipt.receipt_number} — RoomFit`;
  root.innerHTML = `
    <div class="receipt-actions">
      <a class="btn btn--outline" href="./track-order.html">Track order</a>
      <button type="button" class="btn btn--primary" data-print>Print / save as PDF</button>
    </div>
    <p class="receipt-hint">In the print window choose “Save as PDF” as the printer to keep a copy.</p>
    ${receiptHTML(receipt)}`;
  root.querySelector("[data-print]").addEventListener("click", () => window.print());
}
