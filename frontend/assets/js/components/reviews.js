/** Product reviews: the summary, the list, and the form. */

import { ROUTES } from "../../../config.js";
import { apiFetch, ApiError } from "../api/apiClient.js?v=2";
import { toastSuccess, toastError } from "./toast.js";

const STAR = (filled, size = 16) => `
  <svg viewBox="0 0 24 24" width="${size}" height="${size}" fill="${filled ? "currentColor" : "none"}"
       stroke="currentColor" stroke-width="1.5" aria-hidden="true">
    <polygon points="12 2 15.09 8.63 22 9.24 17 14.14 18.18 21 12 17.77 5.82 21 7 14.14 2 9.24 8.91 8.63 12 2"/>
  </svg>`;

const stars = (value, size) =>
  Array.from({ length: 5 }, (_, i) => STAR(i < Math.round(value), size)).join(
    "",
  );

function esc(s) {
  const d = document.createElement("div");
  d.textContent = String(s ?? "");
  return d.innerHTML;
}

function when(iso) {
  const d = new Date(iso);
  return Number.isNaN(d.getTime())
    ? ""
    : d.toLocaleDateString("en-GB", {
        day: "numeric",
        month: "short",
        year: "numeric",
      });
}

export async function initReviews(root, productId, onSummary) {
  if (!root) return;
  root.innerHTML = `<p class="rv__loading">Loading reviews…</p>`;

  let data;
  try {
    data = await apiFetch(ROUTES.productReviews(productId));
  } catch {
    root.innerHTML = `<p class="rv__loading">Reviews could not be loaded.</p>`;
    onSummary?.({ count: 0, average: 0 });
    return;
  }
  onSummary?.(data.summary);
  draw(root, productId, data, onSummary);
}

function draw(root, productId, data, onSummary) {
  const { summary, reviews } = data;

  const bars = [5, 4, 3, 2, 1]
    .map((n) => {
      const count = summary.distribution[String(n)] || 0;
      const pct = summary.count ? Math.round((count / summary.count) * 100) : 0;
      return `
      <div class="rv__bar">
        <span>${n}</span>
        <div class="rv__bar-track"><div class="rv__bar-fill" style="width:${pct}%"></div></div>
        <span class="rv__bar-count">${count}</span>
      </div>`;
    })
    .join("");

  root.innerHTML = `
    <h2 class="rv__title">Customer reviews</h2>
    <div class="rv__layout">
      <div class="rv__summary">
        ${
          summary.count
            ? `
          <p class="rv__avg">${summary.average.toFixed(1)}</p>
          <div class="rv__avg-stars">${stars(summary.average, 20)}</div>
          <p class="rv__avg-count">${summary.count} review${summary.count === 1 ? "" : "s"}</p>
          <div class="rv__bars">${bars}</div>`
            : `
          <p class="rv__none">No reviews yet.</p>
          <p class="rv__avg-count">Be the first to review this piece.</p>`
        }
      </div>

      <form class="rv__form" novalidate>
        <h3>Write a review</h3>
        <fieldset class="rv__rate">
          <legend>Your rating</legend>
          <div class="rv__pick" role="radiogroup" aria-label="Rating">
            ${[1, 2, 3, 4, 5]
              .map(
                (n) => `
              <button type="button" class="rv__star" data-rate="${n}" role="radio"
                      aria-checked="false" aria-label="${n} star${n === 1 ? "" : "s"}">${STAR(false, 26)}</button>`,
              )
              .join("")}
          </div>
        </fieldset>
        <label class="rv__field">Your name
          <input name="author" maxlength="60" autocomplete="name" placeholder="e.g. Ayesha K." />
        </label>
        <label class="rv__field">Your review <span class="rv__opt">(optional)</span>
          <textarea name="comment" rows="4" maxlength="1000"
                    placeholder="What did you think of the quality, size and look?"></textarea>
        </label>
        <p class="rv__error" role="alert" hidden></p>
        <button type="submit" class="btn btn--primary btn--sm">Post review</button>
      </form>
    </div>

    <ul class="rv__list">
      ${reviews
        .map(
          (r) => `
        <li class="rv__item">
          <div class="rv__item-head">
            <span class="rv__item-stars" aria-label="${r.rating} out of 5">${stars(r.rating, 14)}</span>
            <strong>${esc(r.author)}</strong>
            <time datetime="${esc(r.created_at)}">${esc(when(r.created_at))}</time>
          </div>
          ${r.comment ? `<p>${esc(r.comment)}</p>` : ""}
        </li>`,
        )
        .join("")}
    </ul>`;

  bindForm(root, productId, onSummary);
}

function bindForm(root, productId, onSummary) {
  const form = root.querySelector(".rv__form");
  const errorEl = form.querySelector(".rv__error");
  let rating = 0;

  const paintPicker = (hover = 0) => {
    form.querySelectorAll(".rv__star").forEach((btn) => {
      const n = Number(btn.dataset.rate);
      const on = n <= (hover || rating);
      btn.classList.toggle("is-on", on);
      btn.setAttribute("aria-checked", String(n === rating));
      btn
        .querySelector("svg")
        .setAttribute("fill", on ? "currentColor" : "none");
    });
  };
  form.querySelectorAll(".rv__star").forEach((btn) => {
    btn.addEventListener("click", () => {
      rating = Number(btn.dataset.rate);
      paintPicker();
      showError("");
    });
    btn.addEventListener("mouseenter", () =>
      paintPicker(Number(btn.dataset.rate)),
    );
    btn.addEventListener("mouseleave", () => paintPicker());
  });

  function showError(msg) {
    errorEl.textContent = msg;
    errorEl.hidden = !msg;
  }

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const author = form.author.value.trim();
    const comment = form.comment.value.trim();

    // Checked here so the shopper sees which field is wrong; the server
    // enforces the same limits regardless.
    if (!rating) return showError("Please choose a star rating.");
    if (author.length < 2) return showError("Please enter your name.");
    showError("");

    const submit = form.querySelector("button[type=submit]");
    submit.disabled = true;
    try {
      await apiFetch(ROUTES.productReviews(productId), {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ author, rating, comment }),
      });
      toastSuccess("Thanks for your review!");
      // Re-read rather than patch locally: the average and the bars are
      // computed on the server, and this keeps one source of truth.
      const fresh = await apiFetch(ROUTES.productReviews(productId));
      onSummary?.(fresh.summary);
      draw(root, productId, fresh, onSummary);
    } catch (err) {
      const msg =
        err instanceof ApiError ? err.message : "Could not post your review.";
      showError(msg);
      toastError(msg);
    } finally {
      submit.disabled = false;
    }
  });
}

/** Header rating line on the product page, from the real summary. */
export function ratingLineHTML(summary) {
  if (!summary || !summary.count) {
    return `<span class="pd-rating-count">No reviews yet</span>`;
  }
  return `
    <span class="pd-stars" aria-label="${summary.average} out of 5 stars">${stars(summary.average, 16)}</span>
    <span class="pd-rating-num">${summary.average.toFixed(1)}</span>
    <a class="pd-rating-count" href="#pd-reviews">(${summary.count} review${summary.count === 1 ? "" : "s"})</a>`;
}
