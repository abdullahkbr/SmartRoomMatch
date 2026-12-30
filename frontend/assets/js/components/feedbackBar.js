/** Good / bad buttons on a recommendation. */

import { API_BASE } from "../../../config.js";
import { apiFetch, ApiError } from "../api/apiClient.js?v=2";
import { toast, toastError } from "./toast.js";

const votes = new Map(); // productId -> 1 | -1
let uploadId = null;
let bound = false;

const UP = `<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M7 10v11H3V10h4zm0 0 4-8a2.5 2.5 0 0 1 2.5 2.5V8H19a2 2 0 0 1 2 2.3l-1.3 8A2 2 0 0 1 17.7 20H7"/></svg>`;
const DOWN = `<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M17 14V3h4v11h-4zm0 0-4 8a2.5 2.5 0 0 1-2.5-2.5V16H5a2 2 0 0 1-2-2.3l1.3-8A2 2 0 0 1 6.3 4H17"/></svg>`;

/** A new scan starts with no votes. */
export function setFeedbackContext(id) {
  uploadId = id || null;
  votes.clear();
  bind();
}

export function feedbackBarHTML(productId) {
  return `
    <div class="fb" data-fb="${Number(productId)}" role="group" aria-label="Was this a good match for your room?">
      <span class="fb__label">Good match?</span>
      <button type="button" class="fb__btn fb__btn--up" data-vote="1" aria-pressed="false" title="Good match — show more like this">${UP}<span>Good</span></button>
      <button type="button" class="fb__btn fb__btn--down" data-vote="-1" aria-pressed="false" title="Bad match — show fewer like this">${DOWN}<span>Bad</span></button>
    </div>`;
}

/** Repaint every bar on the page from the current votes. */
export function syncFeedbackBars(root = document) {
  root.querySelectorAll(".fb[data-fb]").forEach((bar) => {
    const v = votes.get(Number(bar.dataset.fb)) || 0;
    bar.querySelectorAll(".fb__btn").forEach((btn) => {
      const on = Number(btn.dataset.vote) === v;
      btn.classList.toggle("is-active", on);
      btn.setAttribute("aria-pressed", String(on));
    });
  });
}

function bind() {
  if (bound) return;
  bound = true;
  document.addEventListener("click", async (event) => {
    const btn = event.target.closest?.(".fb__btn");
    if (!btn) return;
    event.preventDefault();
    event.stopPropagation();

    const productId = Number(btn.closest(".fb")?.dataset.fb);
    if (!uploadId || !productId) return;

    const previous = votes.get(productId) || 0;
    const clicked = Number(btn.dataset.vote);
    const next = previous === clicked ? 0 : clicked;

    // Optimistic: the buttons answer at once, and are put back if the
    // server refuses.
    if (next === 0) votes.delete(productId);
    else votes.set(productId, next);
    syncFeedbackBars();

    try {
      await apiFetch(`${API_BASE}/api/feedback`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          upload_id: uploadId,
          product_id: productId,
          vote: next,
        }),
      });
      if (next === 1)
        toast(
          "Thanks. We'll rank pieces like this higher for rooms like yours.",
          "success",
        );
      else if (next === -1)
        toast(
          "Noted. We'll rank pieces like this lower for rooms like yours.",
          "success",
        );
    } catch (err) {
      if (previous === 0) votes.delete(productId);
      else votes.set(productId, previous);
      syncFeedbackBars();
      toastError(
        err instanceof ApiError ? err.message : "Could not save your feedback.",
      );
    }
  });
}
