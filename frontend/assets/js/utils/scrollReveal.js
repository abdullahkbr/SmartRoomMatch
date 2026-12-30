export function initScrollReveal(root = document) {
  const els = root.querySelectorAll("[data-reveal]:not(.is-visible)");
  if (!els.length) return;

  if (!("IntersectionObserver" in window)) {
    els.forEach(el => el.classList.add("is-visible"));
    return;
  }

  const obs = new IntersectionObserver((entries) => {
    entries.forEach((entry) => {
      if (!entry.isIntersecting) return;
      const el = entry.target;
      const delay = Number(el.dataset.revealDelay || 0);
      if (delay) {
        el.style.transitionDelay = `${delay}ms`;
      }
      el.classList.add("is-visible");
      obs.unobserve(el);
    });
  }, { threshold: 0.12, rootMargin: "0px 0px -40px 0px" });

  els.forEach(el => obs.observe(el));
}
