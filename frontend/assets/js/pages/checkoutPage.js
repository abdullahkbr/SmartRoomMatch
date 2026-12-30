/** Checkout, as four steps. */

import { cart } from "../components/cart.js";
import { limitFor, lineTotal } from "../utils/cartLogic.js";
import { formatRs } from "../utils/couponLogic.js";
import { applyQuote, priceHtml, totals } from "../utils/offers.js";
import {
  placeOrder,
  quoteCart,
  fetchPaymentInfo,
  startSafepay,
  fetchSafepayStatus,
  rememberOrderPhone,
  recallOrderPhone,
} from "../api/ordersApi.js?v=9";
import { fetchVerificationStatus, sendPhoneCode, verifyPhoneCode } from "../api/verificationApi.js?v=1";
import { clearedOtp, cleanCode, isCode, phoneDigits, phoneStepDone, secondsLeft } from "../utils/otpLogic.js?v=1";
import { toastError } from "../components/toast.js";
import { PLACEHOLDER_IMG } from "../utils/placeholder.js";
import { createStatusPoller } from "../utils/trackStatus.js";

const STEPS = [
  { id: "cart", label: "Your cart" },
  { id: "delivery", label: "Delivery" },
  { id: "payment", label: "Payment" },
  { id: "confirm", label: "Confirm" },
];

/** The four things an order cannot be placed without. */
const FIELDS = {
  name: {
    label: "Full name",
    test: (v) => v.trim().length >= 2,
    error: "Please enter your full name.",
  },
  email: {
    label: "Email",
    test: (v) => /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(v.trim()),
    error: "Please enter a valid email — the confirmation goes here.",
  },
  phone: {
    label: "Phone number",
    test: (v) => v.replace(/\D/g, "").length >= 10,
    error: "Enter at least 10 digits — you will track the order with this.",
  },
  address: {
    label: "Delivery address",
    test: (v) => v.trim().length >= 10,
    error: "Enter the full address, including city.",
  },
};

export const PAY_LABEL = {
  cod: "Cash on Delivery",
  nayapay: "NayaPay",
  jazzcash: "JazzCash",
  safepay: "Safepay",
  easypaisa: "EasyPaisa",
};

const money = formatRs; // whole rupees plain; paisa shown when a discount leaves any

function esc(s) {
  const d = document.createElement("div");
  d.textContent = String(s ?? "");
  return d.innerHTML;
}

export function initCheckoutPage(rootId = "checkout-root") {
  const root = document.getElementById(rootId);
  if (!root) return;

  // Paying an order already placed: no cart needed.
  const payId = Number(new URLSearchParams(location.search).get("pay"));
  if (Number.isInteger(payId) && payId > 0) {
    const phone = recallOrderPhone(payId);
    if (phone) goToSafepay(root, payId, null, phone);
    else askPhoneToPay(root, payId);
    return;
  }

  let items = cart.items;
  // Rule one: an order needs something in it. Checked before anything is
  // rendered, so there is no form to fill in and no button to press.
  if (!items.length) {
    root.innerHTML = `
      <div class="checkout-empty">
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.3" aria-hidden="true">
          <path d="M6 2L3 6v14a2 2 0 002 2h14a2 2 0 002-2V6l-3-4z"/>
          <line x1="3" y1="6" x2="21" y2="6"/><path d="M16 10a4 4 0 01-8 0"/>
        </svg>
        <h2>Your cart is empty</h2>
        <p>You need at least one item before you can place an order.</p>
        <a href="./products.html" class="btn btn--primary">Browse Products</a>
      </div>`;
    return;
  }

  // `subtotal` is before discounts, `total` is what will be paid. Both come from
  // the server's quote for this cart; until it answers, the stored prices show.
  let subtotal = cart.total;
  let total = subtotal;
  let discount = 0;
  let quote = null;         // the server's prices for the cart, or null
  let quoting = true;       // no order while the total is still being fetched
  let quoteRun = 0;
  const values = { name: "", email: "", phone: "", address: "" };
  let payment = "cod";
  // Safepay can be chosen only when the backend says it is set up (keys
  // present). It is still listed, so the choice is always the same two.
  let safepayOn = false;
  fetchPaymentInfo()
    .then((info) => {
      safepayOn = Boolean(info?.safepay);
      if (STEPS[step].id === "payment") render();
    })
    .catch(() => {});
  let step = 0;
  let placing = false;

  // Phone verification. Nothing here changes checkout unless the server says
  // verification is required (it is off until an SMS provider is set up).
  let otp = {
    required: false,
    available: false,
    stage: "idle", // idle -> sent -> verified
    token: "",
    verifiedPhone: "",
    resendAt: 0,
    code: "",
    busy: false,
    message: "",
    problem: false,
  };
  let otpTimer = null;
  fetchVerificationStatus()
    .then((info) => {
      otp = { ...otp, required: Boolean(info?.required), available: Boolean(info?.available) };
      if (otp.required && STEPS[step].id === "confirm") render();
    })
    .catch(() => {
      // Cannot tell: assume the strict case is off, the server enforces it anyway.
    });

  const invalidFields = () =>
    Object.keys(FIELDS).filter((k) => !FIELDS[k].test(values[k]));

  /** Every condition for placing an order, in one place. */
  const canPlaceOrder = () =>
    cart.items.length > 0 &&
    invalidFields().length === 0 &&
    (payment !== "safepay" || safepayOn) &&
    phoneStepDone(otp, values.phone);

  // ── Render ──────────────────────────────────────────

  function stepper() {
    return `
      <ol class="steps" aria-label="Checkout progress">
        ${STEPS.map(
          (s, i) => `
          <li class="steps__item${i === step ? " is-current" : ""}${i < step ? " is-done" : ""}"
              ${i === step ? 'aria-current="step"' : ""}>
            <span class="steps__dot">${
              i < step
                ? `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="3"><polyline points="20 6 9 17 4 12"/></svg>`
                : i + 1
            }</span>
            <span class="steps__label">${esc(s.label)}</span>
          </li>`,
        ).join("")}
      </ol>`;
  }

  function field(key, type = "text", extra = "") {
    const bad = values[key] && !FIELDS[key].test(values[key]);
    return `
      <div class="form-group${bad ? " invalid" : ""}" data-field="${key}">
        <label for="cf-${key}">${esc(FIELDS[key].label)}</label>
        ${
          type === "textarea"
            ? `<textarea id="cf-${key}" rows="3" ${extra}>${esc(values[key])}</textarea>`
            : `<input id="cf-${key}" type="${type}" value="${esc(values[key])}" ${extra} />`
        }
        <div class="form-error">${esc(FIELDS[key].error)}</div>
      </div>`;
  }

  function summaryAside() {
    return `
      <aside class="checkout-summary">
        <h2>Order Summary</h2>
        <div class="checkout-summary__items">
          ${items
            .map(
              (i) => `
            <div class="checkout-summary__item">
              <img src="${esc(i.image_url)}" alt="${esc(i.name)}" loading="lazy"
                   onerror="this.onerror=null;this.src='${PLACEHOLDER_IMG}'" />
              <div>
                <div class="name">${esc(i.name)}</div>
                <div class="price">${i.quantity > 1 ? `${i.quantity} × ${money(i.price)} = ` : ""}${priceHtml(lineTotal(i), i.original_price && i.original_price * i.quantity)}</div>
              </div>
            </div>`,
            )
            .join("")}
        </div>
        ${
          discount > 0
            ? `<div class="checkout-summary__row"><span>Subtotal</span><span>${money(subtotal)}</span></div>
               <div class="checkout-summary__row checkout-summary__row--discount"><span>Discount</span><span>−${money(discount)}</span></div>`
            : ""
        }
        <div class="checkout-summary__total"><span>Total</span><span>${money(total)}</span></div>
      </aside>`;
  }

  /** Ask the server what the cart costs now. */
  async function refreshQuote() {
    const run = ++quoteRun;
    quoting = true;
    let answer = null;
    try {
      answer = await quoteCart(cart.items);
    } catch {
      /* stored prices stay; the server still prices the order itself */
    }
    if (run !== quoteRun) return; // the cart changed again meanwhile
    quote = answer;
    quoting = false;
    reprice();
    render();
  }

  function reprice() {
    items = applyQuote(cart.items, quote);
    ({ subtotal, total, discount } = totals(items));
  }

  function stepBody() {
    if (STEPS[step].id === "cart") {
      return `
        <h2>Your cart</h2>
        <p class="checkout-step__hint">${cart.count} item${cart.count > 1 ? "s" : ""} · ${money(total)}</p>
        <div class="checkout-lines">
          ${items
            .map(
              (i) => `
            <div class="checkout-line">
              <img src="${esc(i.image_url)}" alt="${esc(i.name)}" loading="lazy"
                   onerror="this.onerror=null;this.src='${PLACEHOLDER_IMG}'" />
              <div class="checkout-line__info">
                <p class="checkout-line__name">${esc(i.name)}</p>
                <p class="checkout-line__meta">${esc(i.category || "")}</p>
              </div>
              <div class="checkout-qty" role="group" aria-label="Quantity of ${esc(i.name)}">
                <button type="button" data-qty="-1" data-id="${esc(i.id)}" aria-label="Decrease quantity" ${i.quantity <= 1 ? "disabled" : ""}>−</button>
                <span aria-live="polite">${i.quantity}</span>
                <button type="button" data-qty="1" data-id="${esc(i.id)}" aria-label="Increase quantity" ${i.quantity >= limitFor(i) ? "disabled" : ""}>+</button>
              </div>
              <p class="checkout-line__price">${priceHtml(lineTotal(i), i.original_price && i.original_price * i.quantity)}</p>
              <button type="button" class="checkout-line__remove" data-remove="${esc(i.id)}" aria-label="Remove ${esc(i.name)}">✕</button>
            </div>`,
            )
            .join("")}
        </div>
        <a class="checkout-step__link" href="./products.html">Add something else</a>`;
    }

    if (STEPS[step].id === "delivery") {
      return `
        <h2>Where is it going?</h2>
        <p class="checkout-step__hint">All four are required before an order can be placed.</p>
        ${field("name", "text", 'autocomplete="name"')}
        ${field("email", "email", 'autocomplete="email"')}
        ${field("phone", "tel", 'autocomplete="tel" placeholder="03XXXXXXXXX"')}
        ${field("address", "textarea", 'autocomplete="street-address"')}`;
    }

    if (STEPS[step].id === "payment") {
      return `
        <h2>How would you like to pay?</h2>
        <div class="payment-options" role="radiogroup" aria-label="Payment method">
          <label class="payment-option${payment === "cod" ? " is-selected" : ""}">
            <input type="radio" name="payment" value="cod" ${payment === "cod" ? "checked" : ""} />
            <div>
              <div class="payment-option__label">Cash on Delivery</div>
              <div class="payment-option__desc">Pay when your order arrives</div>
            </div>
          </label>
          <label class="payment-option${payment === "safepay" ? " is-selected" : ""}${safepayOn ? "" : " is-disabled"}">
            <input type="radio" name="payment" value="safepay" ${payment === "safepay" ? "checked" : ""} ${safepayOn ? "" : "disabled"} />
            <div>
              <div class="payment-option__label">Safepay</div>
              <div class="payment-option__desc">${
                safepayOn
                  ? "Card, bank account or wallet, on Safepay's secure checkout"
                  : "Not available right now"
              }</div>
            </div>
          </label>
        </div>
        ${
          payment === "safepay" && safepayOn
            ? `
        <p class="np-box__note">After you place the order you will finish paying <strong>${money(total)}</strong>
          on Safepay's secure page, then come back here. Your order is marked paid only once Safepay confirms it.</p>`
            : ""
        }`;
    }

    const missing = invalidFields();
    return `
      <h2>Check and confirm</h2>
      ${
        missing.length
          ? `
        <p class="checkout-step__blocked">
          Still needed: ${missing.map((k) => esc(FIELDS[k].label.toLowerCase())).join(", ")}.
          <button type="button" class="checkout-step__link" data-goto="1">Go back and fix</button>
        </p>`
          : ""
      }
      ${
        payment === "safepay" && !safepayOn
          ? `
        <p class="checkout-step__blocked">
          Safepay is not available right now.
          <button type="button" class="checkout-step__link" data-goto="2">Choose another way to pay</button>
        </p>`
          : ""
      }
      <dl class="checkout-review">
        <div><dt>Name</dt><dd>${esc(values.name) || "—"}</dd></div>
        <div><dt>Email</dt><dd>${esc(values.email) || "—"}</dd></div>
        <div><dt>Phone</dt><dd>${esc(values.phone) || "—"}</dd></div>
        <div><dt>Address</dt><dd>${esc(values.address) || "—"}</dd></div>
        <div><dt>Payment</dt><dd>${PAY_LABEL[payment]}</dd></div>
        <div><dt>Items</dt><dd>${cart.count} · ${money(subtotal)}</dd></div>
        ${discount > 0 ? `<div><dt>Discount</dt><dd>−${money(discount)}</dd></div>` : ""}
        <div><dt>You pay</dt><dd><strong>${money(total)}</strong></dd></div>
      </dl>
      ${otpPanel()}
      <p class="checkout-step__hint">A confirmation goes to ${esc(values.email) || "your email"} once the order is placed.</p>`;
  }

  /** "Verify your phone": shown only when the server requires it. */
  function otpPanel() {
    if (!otp.required) return "";
    const done = phoneStepDone(otp, values.phone);
    const wait = secondsLeft(otp.resendAt);
    let body;
    if (done) {
      body = `<p class="otp-box__ok" role="status">✓ ${esc(values.phone)} is verified.</p>`;
    } else if (!otp.available) {
      body = `<p class="checkout-step__blocked" role="alert">Phone verification is not available right now, so an order cannot be placed. Please try again later.</p>`;
    } else if (otp.stage === "sent") {
      body = `
        <p>We texted a ${6}-digit code to <strong>${esc(values.phone)}</strong>.</p>
        <div class="form-group">
          <label for="otp-code">Verification code</label>
          <input id="otp-code" type="text" inputmode="numeric" autocomplete="one-time-code" maxlength="7"
                 value="${esc(otp.code)}" ${otp.busy ? "disabled" : ""} />
        </div>
        <div class="otp-box__row">
          <button type="button" class="btn btn--primary" data-otp-verify ${otp.busy ? "disabled" : ""}>Verify</button>
          <button type="button" class="btn btn--outline" data-otp-send ${otp.busy || wait > 0 ? "disabled" : ""}>
            Resend code<span data-otp-wait>${wait > 0 ? ` in ${wait}s` : ""}</span>
          </button>
        </div>`;
    } else {
      body = `
        <p>To protect against orders placed under someone else's name, we text a code to <strong>${esc(values.phone)}</strong>.</p>
        <div class="otp-box__row">
          <button type="button" class="btn btn--primary" data-otp-send ${otp.busy ? "disabled" : ""}>Send code</button>
        </div>`;
    }
    return `
      <section class="otp-box" aria-labelledby="otp-title">
        <h3 id="otp-title">Verify your phone number</h3>
        ${body}
        <p class="otp-box__msg${otp.problem ? " is-error" : ""}" aria-live="polite">${esc(otp.message)}</p>
      </section>`;
  }

  function setOtp(patch) {
    otp = { ...otp, ...patch };
    render();
  }

  async function sendCode() {
    if (otp.busy) return;
    setOtp({ busy: true, message: "", problem: false });
    try {
      const res = await sendPhoneCode(phoneDigits(values.phone));
      setOtp({
        busy: false,
        stage: "sent",
        code: "",
        resendAt: Date.now() + (res.resend_in || 60) * 1000,
        message: "Code sent. It expires in a few minutes.",
      });
      startOtpTimer();
      root.querySelector("#otp-code")?.focus();
    } catch (err) {
      setOtp({ busy: false, problem: true, message: err?.message || "Could not send the code. Please try again." });
    }
  }

  async function checkCode() {
    if (otp.busy) return;
    const input = root.querySelector("#otp-code");
    const typed = input ? input.value : otp.code;
    otp = { ...otp, code: typed };
    if (!isCode(typed)) {
      setOtp({ problem: true, message: "Enter the 6-digit code from the text message." });
      root.querySelector("#otp-code")?.focus();
      return;
    }
    const phone = phoneDigits(values.phone);
    setOtp({ busy: true, message: "", problem: false });
    try {
      const res = await verifyPhoneCode(phone, cleanCode(typed));
      setOtp({
        busy: false,
        stage: "verified",
        token: res.token,
        verifiedPhone: phone,
        code: "",
        message: "",
      });
    } catch (err) {
      setOtp({ busy: false, problem: true, message: err?.message || "Could not check the code. Please try again." });
      root.querySelector("#otp-code")?.focus();
    }
  }

  /** Count the resend wait down on screen without re-drawing the page (which would clear the code being typed). */
  function startOtpTimer() {
    clearInterval(otpTimer);
    otpTimer = setInterval(() => {
      const wait = secondsLeft(otp.resendAt);
      const label = root.querySelector("[data-otp-wait]");
      if (label) label.textContent = wait > 0 ? ` in ${wait}s` : "";
      const resend = root.querySelector("[data-otp-send]");
      if (resend && otp.stage === "sent" && !otp.busy) resend.disabled = wait > 0;
      if (wait <= 0) clearInterval(otpTimer);
    }, 1000);
  }

  function nav() {
    const last = step === STEPS.length - 1;
    const blocked = last ? !canPlaceOrder() : false;
    return `
      <div class="checkout-nav">
        <button type="button" class="btn btn--outline" data-back ${step === 0 ? "disabled" : ""}>Back</button>
        ${
          last
            ? `<button type="button" class="btn btn--primary btn--lg" data-place
                     ${blocked || placing || quoting ? "disabled" : ""}>
               ${
                 placing
                   ? "Placing order…"
                   : payment === "safepay"
                     ? `Place order and pay with Safepay — ${money(total)}`
                     : `Place Order — ${money(total)}`
               }
             </button>`
            : `<button type="button" class="btn btn--primary" data-next>Continue</button>`
        }
      </div>`;
  }

  /** The cart changed under the page: re-read it, and show the empty state if it is now empty. */
  function resync() {
    items = cart.items;
    // Emptied here: reload so the page's own empty-cart state takes over.
    if (!items.length) {
      location.reload();
      return;
    }
    quote = null;
    reprice();
    refreshQuote();
    render();
  }

  function render({ toTop = false } = {}) {
    root.innerHTML = `
      ${stepper()}
      <div class="checkout-layout">
        <section class="checkout-form checkout-step" aria-live="polite">
          ${stepBody()}
          ${nav()}
        </section>
        ${summaryAside()}
      </div>`;
    bind();
    if (toTop) root.scrollIntoView({ behavior: "smooth", block: "start" });
  }

  // ── Behaviour ───────────────────────────────────────

  function markInvalid(keys) {
    keys.forEach((k) =>
      root.querySelector(`[data-field="${k}"]`)?.classList.add("invalid"),
    );
    const first = root.querySelector(
      `[data-field="${keys[0]}"] input, [data-field="${keys[0]}"] textarea`,
    );
    first?.focus();
  }

  function bind() {
    Object.keys(FIELDS).forEach((key) => {
      const input = root.querySelector(`#cf-${key}`);
      if (!input) return;
      input.addEventListener("input", () => {
        values[key] = input.value;
        // Clear the error as soon as it is fixed, but do not raise one while
        // someone is still part-way through typing a valid value.
        const group = input.closest(".form-group");
        if (FIELDS[key].test(input.value)) group?.classList.remove("invalid");
      });
      input.addEventListener("blur", () => {
        const group = input.closest(".form-group");
        group?.classList.toggle(
          "invalid",
          Boolean(input.value) && !FIELDS[key].test(input.value),
        );
      });
    });

    root.querySelectorAll('input[name="payment"]').forEach((radio) => {
      radio.addEventListener("change", () => {
        payment = radio.value;
        render();
      });
    });

    root.querySelector("[data-back]")?.addEventListener("click", () => {
      if (step > 0) {
        step -= 1;
        render({ toTop: true });
      }
    });

    root.querySelector("[data-next]")?.addEventListener("click", () => {
      // The delivery step is the only one that can hold you up, and it does
      // so here rather than at the end.
      if (STEPS[step].id === "delivery") {
        const bad = invalidFields();
        if (bad.length) {
          markInvalid(bad);
          return;
        }
      }
      step += 1;
      render({ toTop: true });
    });

    root.querySelectorAll("[data-qty]").forEach((b) =>
      b.addEventListener("click", () => {
        const id = b.dataset.id;
        cart.setQuantity(id, cart.quantityOf(id) + Number(b.dataset.qty));
        resync();
      }),
    );
    root.querySelectorAll("[data-remove]").forEach((b) =>
      b.addEventListener("click", () => {
        cart.remove(b.dataset.remove);
        resync();
      }),
    );

    root.querySelector("[data-goto]")?.addEventListener("click", (e) => {
      step = Number(e.currentTarget.dataset.goto);
      render({ toTop: true });
    });

    root.querySelector("[data-place]")?.addEventListener("click", submit);
    root.querySelector("[data-otp-send]")?.addEventListener("click", sendCode);
    root.querySelector("[data-otp-verify]")?.addEventListener("click", checkCode);
    root.querySelector("#otp-code")?.addEventListener("keydown", (e) => {
      if (e.key === "Enter") {
        e.preventDefault();
        checkCode();
      }
    });
  }

  async function submit() {
    // Re-checked here on purpose: the button being enabled is a convenience,
    // not the guarantee.
    if (placing || quoting || !canPlaceOrder()) {
      toastError(
        payment === "safepay" && !safepayOn
          ? "Safepay is not available right now. Please choose Cash on Delivery."
          : "Please complete your delivery details first.",
      );
      return;
    }
    const payTab = payment === "safepay" ? openPayTab() : null;
    placing = true;
    render();

    try {
      const order = await placeOrder({
        name: values.name.trim(),
        email: values.email.trim(),
        phone: values.phone.trim(),
        address: values.address.trim(),
        paymentMethod: payment,
        items: cart.items,
        // Only when every line was priced; otherwise the server says what is wrong.
        expectedTotal: quote?.complete ? quote.total : null,
        verificationToken: otp.token || null,
      });
      cart.clear();
      if (order.payment_method === "safepay") {
        // The order now holds its stock at the server's price; it is paid on
        // Safepay's page and is not "paid" until the backend verifies it.
        rememberOrderPhone(order.id, values.phone.trim());
        goToSafepay(root, order.id, order.total_amount, values.phone.trim(), payTab);
        return;
      }
      showPlaced(root, order, {
        email: values.email,
        phone: values.phone,
        address: values.address,
      });
    } catch (err) {
      placing = false;
      closeTab(payTab);
      if (otp.required && (err?.status === 403 || (err?.status === 400 && otp.token))) {
        // The verification was refused (expired, already used, wrong phone):
        // ask for a fresh one, on the page that has the button for it.
        otp = { ...clearedOtp(otp), message: err.message, problem: true };
        step = STEPS.findIndex((x) => x.id === "confirm");
        render({ toTop: true });
        toastError(err.message || "Please verify your phone number again.");
        return;
      }
      if (err?.status === 409) {
        step = STEPS.findIndex((x) => x.id === "cart");
        render({ toTop: true });
        refreshQuote(); // a price or discount may be what changed
        toastError(err.message || "An item just went out of stock.");
        return;
      }
      const serverFields = err?.details?.fields || {};
      const mapped = Object.keys(serverFields)
        .map((f) =>
          f.replace(/^customer_/, "").replace("shipping_address", "address"),
        )
        .filter((f) => f in FIELDS);
      if (mapped.length) {
        step = STEPS.findIndex((x) => x.id === "delivery");
        render({ toTop: true });
        markInvalid(mapped);
      } else {
        render();
      }
      toastError(err?.message || "Could not place order. Please try again.");
    }
  }

  render();
  refreshQuote();
}

// ── Safepay ────────────────────────────────────────────────────────────────

/** Create (or reuse) the order's Safepay payment and go to Safepay's checkout. */
async function goToSafepay(root, orderId, total = null, phone = "", payTab = null) {
  const sideTab = payTab && !payTab.closed ? payTab : null;
  root.innerHTML = `<div class="checkout-done">
    <h2>Order #${esc(orderId)}${total != null ? ` · ${money(total)}` : ""}</h2>
    <p role="status">${sideTab ? "Opening Safepay's secure checkout in a new tab…" : "Taking you to Safepay's secure checkout…"}</p></div>`;
  try {
    const res = await startSafepay(orderId, phone);
    rememberOrderPhone(orderId, phone);
    if (res.payment_status === "paid" || !res.checkout_url) {
      closeTab(sideTab);
      showPlaced(
        root,
        {
          id: orderId,
          total_amount: res.total_amount,
          payment_method: "safepay",
        },
        {},
        { paid: true },
      );
      return;
    }
    if (sideTab) {
      sideTab.location.href = res.checkout_url;
      waitForPayment(root, orderId, total ?? res.total_amount, phone, res.checkout_url, sideTab);
      return;
    }
    window.location.assign(res.checkout_url);
  } catch (err) {
    closeTab(sideTab);
    // The phone did not match this order (or too many wrong tries): ask again
    // rather than offering a retry that cannot succeed.
    if (err?.status === 404 || err?.status === 400) {
      askPhoneToPay(root, orderId, err.message);
      return;
    }
    // The order is closed (expired unpaid, cancelled, or awaiting a refund): a
    // retry cannot succeed, so say why and offer the ways forward instead.
    if (err?.status === 409) {
      root.innerHTML = `<div class="checkout-done">
        <h2>Order #${esc(orderId)}</h2>
        <p class="pay-msg is-error" role="alert">${esc(err.message)}</p>
        <div class="checkout-nav">
          <a class="btn btn--outline" href="./track-order.html">Track your order</a>
          <a class="btn btn--primary" href="./products.html">Keep shopping</a>
        </div></div>`;
      return;
    }
    root.innerHTML = `<div class="checkout-done">
      <h2>Order #${esc(orderId)}${total != null ? ` · ${money(total)}` : ""}</h2>
      <p class="pay-msg is-error" role="alert">${esc(err?.message || "Could not reach Safepay.")}</p>
      <p class="checkout-step__hint">Your order is held for you. You can try again now or pay later from order tracking.</p>
      <div class="checkout-nav">
        <a class="btn btn--outline" href="./track-order.html">Track your order</a>
        <button type="button" class="btn btn--primary" data-retry>Try again</button>
      </div></div>`;
    root
      .querySelector("[data-retry]")
      .addEventListener("click", () => goToSafepay(root, orderId, total, phone));
  }
}

/** A blank tab for Safepay, or null when the browser blocks it (then the page itself goes to Safepay). */
function openPayTab() {
  try {
    const tab = window.open("about:blank", "_blank");
    if (!tab) return null;
    tab.opener = null;               // Safepay's page gets no handle on this one
    return tab;
  } catch {
    return null;
  }
}

function closeTab(tab) {
  try {
    if (tab && !tab.closed) tab.close();
  } catch {
    /* already gone */
  }
}

/** This tab, while the customer pays in the Safepay tab. */
function waitForPayment(root, orderId, total, phone, checkoutUrl, payTab) {
  root.innerHTML = `<div class="checkout-done">
    <h2>Order #${esc(orderId)} placed</h2>
    <p role="status" data-wait>Your order has been placed${total != null ? ` (${money(total)})` : ""} and is waiting for payment.
      Finish paying in the Safepay tab that just opened. This page updates by itself as soon as Safepay confirms the payment.
      If you have already paid, please do not pay again.</p>
    <div class="checkout-nav">
      <a class="btn btn--outline" href="${esc(checkoutUrl)}" target="_blank" rel="noopener noreferrer">Reopen Safepay</a>
      <a class="btn btn--primary" href="./track-order.html?order=${encodeURIComponent(orderId)}">Track this order</a>
    </div></div>`;

  const poller = createStatusPoller({
    order: { id: orderId, payment_method: "safepay", payment_status: "awaiting", status: "pending" },
    fetchStatus: () => fetchSafepayStatus(orderId, phone),
    onStop: (reason) => {
      const o = poller.order;
      if (o.payment_status === "paid" && o.status !== "cancelled" && o.status !== "expired") {
        closeTab(payTab);
        showPlaced(root, { id: orderId, total_amount: total, payment_method: "safepay" }, {}, { paid: true });
        const note = document.createElement("p");
        note.setAttribute("role", "status");
        note.textContent = "Your order has been placed and your payment is confirmed. Taking you to your order…";
        root.querySelector(".checkout-done").appendChild(note);
        setTimeout(() => location.assign(`./track-order.html?order=${encodeURIComponent(orderId)}`), 4000);
        return;
      }
      if (reason === "stopped") return;
      const text =
        o.payment_status === "refund_required"
          ? "Safepay took a payment for an order that was already closed, so it will not be delivered. Please contact us with your order number to arrange the refund. Do not pay again."
          : o.payment_status === "rejected"
            ? "The payment did not go through. Your order is still held for you."
            : o.status === "expired" || o.status === "cancelled"
              ? "This order is no longer open for payment."
              : "We have not received confirmation of the payment yet. If you have just paid, it will be confirmed shortly: do not pay again, and check your order in a moment.";
      const msg = root.querySelector("[data-wait]");
      if (msg) {
        msg.textContent = text;
        msg.className = "pay-msg";
      }
    },
  });
  poller.start();
}

/** Ask for the phone an order was placed with before opening its payment. */
function askPhoneToPay(root, orderId, problem = "") {
  root.innerHTML = `<div class="checkout-done">
    <h2>Pay for order #${esc(orderId)}</h2>
    <p>Enter the phone number you used at checkout to continue to Safepay.</p>
    ${problem ? `<p class="pay-msg is-error" role="alert">${esc(problem)}</p>` : ""}
    <div class="track-search">
      <input id="pay-phone" type="tel" placeholder="Phone number (e.g. 03XXXXXXXXX)" />
      <button type="button" class="btn btn--primary" data-continue>Continue</button>
    </div></div>`;
  const input = root.querySelector("#pay-phone");
  const go = () => {
    const phone = input.value.trim();
    if (phone.replace(/\D/g, "").length < 10) {
      toastError("Enter a valid phone number.");
      return;
    }
    goToSafepay(root, orderId, null, phone);
  };
  root.querySelector("[data-continue]").addEventListener("click", go);
  input.addEventListener("keydown", (e) => {
    if (e.key === "Enter") go();
  });
  input.focus();
}

function showPlaced(root, order, delivery = {}, { paid = false } = {}) {
  // So the receipt page opens without asking again (this tab only; the phone
  // is never put in the link).
  if (delivery.phone) rememberOrderPhone(order.id, delivery.phone);
  // The email is reported as it actually happened. Promising a confirmation
  // that was never sent is worse than saying it did not go.
  const emailLine =
    order.email_sent === undefined || order.email_sent === null
      ? ""
      : order.email_sent
        ? `A confirmation has been sent to <strong>${esc(delivery.email)}</strong>.`
        : `We could not send the confirmation email just now — your order is safe, and you can track it with your phone number.`;
  const payLine = paid
    ? `${PAY_LABEL[order.payment_method] || "Online"} · paid`
    : PAY_LABEL[order.payment_method] || esc(order.payment_method);
  root.innerHTML = `
    <div class="checkout-done">
      <div class="checkout-done__tick">
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.6"
             stroke-linecap="round" stroke-linejoin="round"><polyline points="20 6 9 17 4 12"/></svg>
      </div>
      <h2>Order #${esc(order.id)} ${paid ? "paid" : "placed"}</h2>
      ${emailLine ? `<p>${emailLine}</p>` : ""}
      ${paid ? "<p>Your payment has been confirmed.</p>" : ""}
      <dl class="checkout-review">
        ${Number(order.discount_amount) > 0
          ? `<div><dt>Subtotal</dt><dd>${money(Number(order.total_amount) + Number(order.discount_amount))}</dd></div>
             <div><dt>Discount${order.discount_code ? ` (${esc(order.discount_code)})` : ""}</dt><dd>−${money(order.discount_amount)}</dd></div>`
          : ""}
        <div><dt>Total</dt><dd>${money(order.total_amount)}</dd></div>
        <div><dt>Payment</dt><dd>${payLine}</dd></div>
        ${order.shipping_address || delivery.address ? `<div><dt>Delivering to</dt><dd>${esc(order.shipping_address || delivery.address)}</dd></div>` : ""}
      </dl>
      <div class="checkout-nav">
        <a class="btn btn--outline" href="./products.html">Keep shopping</a>
        <a class="btn btn--outline" href="./receipt.html?order=${encodeURIComponent(order.id)}">View receipt</a>
        <a class="btn btn--primary" href="./track-order.html${delivery.phone ? `?order=${encodeURIComponent(order.id)}&phone=${encodeURIComponent(delivery.phone)}` : ""}">Track this order</a>
      </div>
    </div>`;
}
