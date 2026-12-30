/** pageTransition.js — lightweight cross-page fade transition. */

// Fade the current page out, then navigate.
export function goTo(href, ms = 320) {
  document.body.classList.add("page-exit");
  setTimeout(() => { window.location.href = href; }, ms);
}

// Bind fade-out navigation to any links matching selector (default: product card links).
export function initPageTransitions(root = document, selector = ".product-card__link, [data-transition]") {
  root.querySelectorAll(selector).forEach(link => {
    if (link.dataset.transitionBound) return;
    link.dataset.transitionBound = "1";
    link.addEventListener("click", (e) => {
      if (e.defaultPrevented || e.metaKey || e.ctrlKey || e.shiftKey || e.button === 1) return;
      const href = link.getAttribute("href");
      if (!href || href.startsWith("#")) return;
      e.preventDefault();
      goTo(href);
    });
  });
}
