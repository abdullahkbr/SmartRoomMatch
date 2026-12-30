/** Back-to-top button. */

/** How far down before the button is worth offering. */
const SHOW_AFTER_PX = 480;

let button = null;

function build() {
  if (button) return button;
  button = document.createElement("button");
  button.type = "button";
  button.className = "to-top";
  button.id = "to-top";
  button.setAttribute("aria-label", "Back to top");
  button.setAttribute("title", "Back to top");
  button.innerHTML = `
    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2"
         stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
      <path d="M12 19V5M5 12l7-7 7 7"/>
    </svg>`;
  document.body.appendChild(button);
  return button;
}

export function initBackToTop() {
  const btn = build();

  const reduced = window.matchMedia?.(
    "(prefers-reduced-motion: reduce)",
  ).matches;
  btn.addEventListener("click", () => {
    window.scrollTo({ top: 0, behavior: reduced ? "auto" : "smooth" });
    // Move focus back to the top of the document, or a keyboard user is
    // returned visually but left tabbing from the footer.
    document
      .querySelector("a, button, [tabindex]")
      ?.focus?.({ preventScroll: true });
  });

  // Scroll fires continuously; the class only changes at one threshold, so
  // the work is deferred to a frame and skipped while one is already queued.
  let queued = false;
  const sync = () => {
    queued = false;
    btn.classList.toggle("is-visible", window.scrollY > SHOW_AFTER_PX);
  };
  window.addEventListener(
    "scroll",
    () => {
      if (queued) return;
      queued = true;
      requestAnimationFrame(sync);
    },
    { passive: true },
  );

  sync(); // a reload part-way down the page should show it immediately
  return btn;
}
