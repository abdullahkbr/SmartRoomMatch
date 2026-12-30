/** "View in 3D" — opens a product's mesh in a dialog. */

import { ensureModelViewer } from "./model3dStage.js";

let dialog = null;
let viewer = null;
let titleEl = null;
let statusEl = null;
let lastFocused = null;

/** Where a model lives, relative to the page that asked for it. */
function resolveModelUrl(url, depth) {
  if (/^https?:\/\//i.test(url)) return url;
  return `${depth}${url.replace(/^\.\//, "")}`;
}

function build() {
  if (dialog) return dialog;

  dialog = document.createElement("div");
  dialog.className = "model3d-modal";
  dialog.hidden = true;
  dialog.setAttribute("role", "dialog");
  dialog.setAttribute("aria-modal", "true");
  dialog.setAttribute("aria-label", "3D product view");
  dialog.innerHTML = `
    <div class="model3d-modal__backdrop" data-close></div>
    <div class="model3d-modal__panel">
      <header class="model3d-modal__head">
        <h3 class="model3d-modal__title"></h3>
        <button type="button" class="model3d-modal__close" data-close aria-label="Close 3D view">
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
            <path d="M18 6 6 18M6 6l12 12"/>
          </svg>
        </button>
      </header>
      <div class="model3d-modal__stage">
        <p class="model3d-modal__status">Loading 3D model…</p>
      </div>
      <p class="model3d-modal__hint">Drag to rotate · scroll to zoom</p>
    </div>`;

  document.body.appendChild(dialog);
  titleEl = dialog.querySelector(".model3d-modal__title");
  statusEl = dialog.querySelector(".model3d-modal__status");

  dialog.addEventListener("click", (event) => {
    if (event.target.closest("[data-close]")) close();
  });
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && !dialog.hidden) close();
  });

  return dialog;
}

function close() {
  if (!dialog || dialog.hidden) return;
  dialog.hidden = true;
  document.body.style.overflow = "";
  // Drop the source so the mesh stops being held in memory once the dialog
  // is shut; a few of these at 50 MB would otherwise add up over a session.
  if (viewer) viewer.removeAttribute("src");
  lastFocused?.focus?.();
}

export async function openModelViewer({ src, name, depth = "" }) {
  if (!src) return;
  lastFocused = document.activeElement;
  build();

  titleEl.textContent = name || "3D view";
  dialog.hidden = false;
  document.body.style.overflow = "hidden";
  dialog.querySelector(".model3d-modal__close")?.focus();

  statusEl.hidden = false;
  statusEl.textContent = "Loading 3D model…";

  const ready = await ensureModelViewer();
  if (!ready) {
    statusEl.textContent = "3D viewer could not be loaded.";
    return;
  }

  if (!viewer) {
    viewer = document.createElement("model-viewer");
    viewer.className = "model3d-modal__viewer";
    viewer.setAttribute("camera-controls", "");
    viewer.setAttribute("auto-rotate", "");
    viewer.setAttribute("rotation-per-second", "18deg");
    viewer.setAttribute("shadow-intensity", "0.9");
    viewer.setAttribute("shadow-softness", "1");
    viewer.setAttribute("exposure", "1.05");
    viewer.setAttribute("environment-image", "neutral");
    viewer.setAttribute("interaction-prompt", "none");
    viewer.addEventListener("load", () => {
      statusEl.hidden = true;
    });
    viewer.addEventListener("error", () => {
      statusEl.hidden = false;
      statusEl.textContent = "This model could not be loaded.";
    });
    dialog.querySelector(".model3d-modal__stage").appendChild(viewer);
  }

  viewer.setAttribute("alt", name || "Product model");
  viewer.src = resolveModelUrl(src, depth);
}

/** Wire every "View in 3D" control inside `root`. */
export function initModel3dButtons(root = document, depth = "") {
  root
    .querySelectorAll("[data-model-src]:not([data-model-bound])")
    .forEach((btn) => {
      btn.dataset.modelBound = "1";
      btn.addEventListener("click", (event) => {
        // The control sits inside the card's link to the detail page.
        event.preventDefault();
        event.stopPropagation();
        openModelViewer({
          src: btn.dataset.modelSrc,
          name: btn.dataset.modelName,
          depth: btn.dataset.modelDepth ?? depth,
        });
      });
    });
}
