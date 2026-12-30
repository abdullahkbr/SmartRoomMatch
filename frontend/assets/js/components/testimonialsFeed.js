/** Fill the home page testimonial slider with real customer reviews. */

import { ROUTES } from "../../../config.js";
import { apiFetch } from "../api/apiClient.js?v=2";

function esc(s) {
  const d = document.createElement("div");
  d.textContent = String(s ?? "");
  return d.innerHTML;
}

function initials(name) {
  const parts = String(name || "")
    .trim()
    .split(/\s+/)
    .filter(Boolean);
  if (!parts.length) return "?";
  const first = parts[0][0] || "";
  const last =
    parts.length > 1 ? parts[parts.length - 1][0] : parts[0][1] || "";
  return (first + last).toUpperCase();
}

/** @returns {Promise<number>} how many real reviews were put in the slider */
export async function loadRealTestimonials(selector = "#testi-slider") {
  const root = document.querySelector(selector);
  const track = root?.querySelector(".testi-slider__track");
  if (!track) return 0;

  let reviews;
  try {
    reviews = await apiFetch(ROUTES.featuredReviews);
  } catch {
    return 0; // backend down: keep the shipped content
  }
  if (!Array.isArray(reviews) || !reviews.length) return 0;

  track.innerHTML = reviews
    .map(
      (r) => `
    <div class="testi-slider__slide">
      <div class="testimonial">
        <div class="testimonial__stars" aria-label="${r.rating} out of 5">${"★".repeat(r.rating)}${"☆".repeat(5 - r.rating)}</div>
        <p class="testimonial__text">"${esc(r.comment)}"</p>
        <div class="testimonial__author">
          <div class="testimonial__av">${esc(initials(r.author))}</div>
          <div><strong>${esc(r.author)}</strong><span>${esc(r.product_name)}</span></div>
        </div>
      </div>
    </div>`,
    )
    .join("");
  return reviews.length;
}
