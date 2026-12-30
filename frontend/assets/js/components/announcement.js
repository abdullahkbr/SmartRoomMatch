/** Announcement bar. */

const STORAGE_KEY = "srm_announcement";

/** Bump `id` whenever the wording changes, or nobody will see the new text. */
const MESSAGE = {
  id: "scanner-3d-1",
  text: "Photograph your room and see furniture standing in it, measured to fit.",
  cta: "Try the Room Scanner",
  href: "pages/scanner.html",
};

function dismissed() {
  try {
    return localStorage.getItem(STORAGE_KEY) === MESSAGE.id;
  } catch {
    return false; // blocked storage: show it rather than hide it
  }
}

/** Markup for the bar, or an empty string when it has been dismissed. */
export function renderAnnouncement(depth = "root") {
  if (dismissed()) return "";
  const base = depth === "pages" ? "../" : "";
  return `
    <div class="announce" id="announce" role="region" aria-label="Announcement">
      <div class="container announce__inner">
        <span class="announce__badge">
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true">
            <path d="M12 2 3 7v10l9 5 9-5V7z"/><path d="M3 7l9 5 9-5M12 12v10"/>
          </svg>
          New
        </span>
        <p class="announce__text">${MESSAGE.text}</p>
        <a class="announce__cta" href="${base}${MESSAGE.href}">
          ${MESSAGE.cta}
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" aria-hidden="true">
            <path d="M5 12h13M12 5l7 7-7 7"/>
          </svg>
        </a>
        <button type="button" class="announce__close" id="announce-close"
                aria-label="Dismiss announcement">
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true">
            <path d="M18 6 6 18M6 6l12 12"/>
          </svg>
        </button>
      </div>
    </div>`;
}

export function initAnnouncement() {
  const bar = document.getElementById("announce");
  if (!bar) return;
  document.getElementById("announce-close")?.addEventListener("click", () => {
    // Collapse rather than remove, so the page below does not jump up by the
    // bar's height the instant it is clicked.
    bar.classList.add("is-closing");
    bar.addEventListener("transitionend", () => bar.remove(), { once: true });
    try {
      localStorage.setItem(STORAGE_KEY, MESSAGE.id);
    } catch {
      /* not fatal */
    }
  });
}
