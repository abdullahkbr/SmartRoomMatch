/** room3dControls.js — plain-language controls and guidance for the 3D room. */

import {
  formatArea,
  formatLength,
  formatSize,
  gridSpec,
  overlapArea,
} from "../utils/roomViewMath.js";
import { footprint, formatPrice } from "./layoutEditor.js";
import { zoneRect } from "../utils/layoutGeometry.js";

/** localStorage key: the first-visit tip has been dismissed. */
const TIP_KEY = "srm.room3dTipDismissed";
/** How long a view's how-to hint stays under its name, ms. */
const HINT_MS = 8000;

const VIEW_INFO = {
  orbit: {
    label: "My room",
    short: "My room",
    title: "Your room from outside, at an angle: the starting view",
    caption: "My room · from outside",
    hint: "Drag to turn the room. Scroll or pinch to zoom.",
  },
  inside: {
    label: "Walk inside",
    short: "Inside",
    title: "Stand in the room at eye height and look around",
    caption: "Inside · at eye height",
    hint: "Drag to look around. Choose “My room” to step back outside.",
  },
  top: {
    label: "Top view",
    short: "Top",
    title:
      "Look straight down: furniture footprints and empty spaces at true scale",
    caption: "Top view · from above",
    hint: "True-scale floor plan. Drag to slide, scroll or pinch to zoom.",
  },
  front: {
    label: "Front view",
    short: "Front",
    title: "Face the far wall, as in your photo",
    caption: "Front view · facing the far wall",
    hint: "Compare furniture heights with the wall. Drag to turn.",
  },
  side: {
    label: "Side view",
    short: "Side",
    title: "Look across the room from one side",
    caption: "Side view · across the room",
    hint: "See depth and spacing between pieces. Drag to turn.",
  },
};

const LAYER_INFO = {
  grid: {
    label: "Floor grid",
    short: "Grid",
    title: "Squares on the floor for judging size and alignment",
  },
  zones: {
    label: "Empty spaces",
    short: "Spaces",
    title: "Highlight the free floor where furniture can go",
  },
  furniture: {
    label: "Furniture",
    short: "Furniture",
    title: "Show or hide the suggested furniture (nothing is removed)",
  },
  measurements: {
    label: "Measurements",
    short: "Sizes",
    title: "Room width, length and ceiling height",
  },
  clean: {
    label: "Clean view",
    short: "Clean",
    title: "Hide the grid, spaces and labels to see the room itself",
  },
};

const SIZE_SOURCE = {
  verified: "Manufacturer's size",
  model_measured: "Measured from the product's 3D model",
  manual: "Size set by the store",
  estimated: "Estimated: a typical size for this type",
};

const ZONE_SOURCE = {
  auto: "Seen in your photo. Its size is estimated from the photo and your room size.",
  assumed:
    "Outside your photo, assumed empty. It may extend beyond what the photo shows.",
  manual: "Drawn or adjusted by you.",
};

const ICONS = {
  orbit: '<path d="M3 10.5 12 4l9 6.5V20H3z"/><path d="M9.5 20v-5h5v5"/>',
  inside:
    '<circle cx="12" cy="5" r="2"/><path d="M12 8v6m0 0-3 6m3-6 3 6M8 11h8"/>',
  top: '<rect x="4" y="4" width="16" height="16" rx="1.5"/><path d="M4 12h16M12 4v16"/>',
  front:
    '<rect x="5" y="5" width="14" height="14" rx="1"/><path d="M5 15h14"/>',
  side: '<path d="M4 6l8-3 8 3v12l-8 3-8-3z"/><path d="M12 3v18"/>',
  reset: '<path d="M4 4v6h6"/><path d="M5.5 15A7.5 7.5 0 1 0 6 8.3L4 10"/>',
  help: '<circle cx="12" cy="12" r="9"/><path d="M9.5 9.5a2.5 2.5 0 1 1 3.5 2.3c-.7.3-1 1-1 1.7v.5M12 17h.01"/>',
  close: '<path d="M6 6l12 12M18 6 6 18"/>',
  check: '<path d="M5 12.5l4.5 4.5L19 7.5"/>',
};

/** Full label, with a shorter one for narrow screens; the button's
 *  accessible name is always the full label. */
const labelHtml = ({ label, short }) =>
  `<span class="r3dc__full">${label}</span><span class="r3dc__short" aria-hidden="true">${short || label}</span>`;

const icon = (name) =>
  `<svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true" focusable="false" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">${ICONS[name]}</svg>`;

let instances = 0;

export function createRoom3dControls(
  host,
  { viewer, editor, unit, zoneName, onShowZoneFits, zoneReasons = () => ({}) },
) {
  const uid = `r3dc-${++instances}`;
  const stage = viewer.container;
  const nameOf =
    zoneName ||
    ((id) => {
      const i = editor.state.zones.findIndex((z) => z.id === id);
      return i >= 0 ? `Empty Space ${i + 1}` : id;
    });

  // ── Toolbar (outside the canvas) ──────────────────────────────────────
  host.innerHTML = `
    <div class="r3dc" role="toolbar" aria-label="3D view controls">
      <div class="r3dc__group" role="group" aria-labelledby="${uid}-view">
        <span class="r3dc__label" id="${uid}-view">View</span>
        ${Object.entries(VIEW_INFO)
          .map(
            ([v, info]) => `
          <button type="button" class="r3dc__btn" data-view="${v}" aria-pressed="false" aria-label="${info.label}" title="${info.title}">
            ${icon(v)}${labelHtml(info)}</button>`,
          )
          .join("")}
        <button type="button" class="r3dc__btn r3dc__btn--plain" data-reset aria-label="Reset view" title="Put the camera back where this view starts">
          ${icon("reset")}${labelHtml({ label: "Reset view", short: "Reset" })}</button>
      </div>
      <div class="r3dc__group" role="group" aria-labelledby="${uid}-show">
        <span class="r3dc__label" id="${uid}-show">Show</span>
        ${Object.entries(LAYER_INFO)
          .map(
            ([k, info]) => `
          <button type="button" class="r3dc__toggle" data-layer="${k}" aria-pressed="false" aria-label="${info.label}" title="${info.title}">
            <span class="r3dc__box">${icon("check")}</span>${labelHtml(info)}</button>`,
          )
          .join("")}
        <button type="button" class="r3dc__btn r3dc__btn--plain" data-help aria-expanded="false" aria-controls="${uid}-help">
          ${icon("help")}<span>Help</span></button>
      </div>
    </div>`;
  const toolbar = host.firstElementChild;

  // ── Overlays (inside the canvas's positioned box) ─────────────────────
  const caption = el("div", "r3dc__caption");
  caption.setAttribute("aria-live", "polite");
  const help = el("section", "r3dc__help");
  help.id = `${uid}-help`;
  help.hidden = true;
  help.setAttribute("aria-label", "How to use the 3D room");
  help.innerHTML = helpHtml();
  const tip = el("div", "r3dc__tip");
  tip.hidden = tipDismissed();
  tip.innerHTML = `
    <p>New here? <strong>Drag</strong> to look around, <strong>scroll or pinch</strong> to zoom,
      and <strong>click a piece or a highlighted space</strong> for details.</p>
    <button type="button" class="r3dc__mini" data-tip-close>Got it</button>`;
  const card = el("section", "r3dc__card");
  card.hidden = true;
  card.setAttribute("aria-live", "polite");
  stage.append(caption, help, tip, card);

  // The canvas box: focusable for the arrow keys, and described for screen readers.
  const keysId = `${uid}-keys`;
  const keys = el("p", "r3dc__sr");
  keys.id = keysId;
  keys.textContent =
    "Arrow keys turn and tilt the view, plus and minus zoom, 0 resets it. Use the View buttons above to change viewpoint.";
  stage.append(keys);
  stage.setAttribute("role", "region");
  stage.setAttribute("aria-describedby", keysId);

  // ── Events ────────────────────────────────────────────────────────────
  function onToolbarClick(e) {
    const b = e.target.closest("button");
    if (!b) return;
    if (b.dataset.view) {
      viewer.setView(b.dataset.view);
      dismissTip();
    } else if (b.hasAttribute("data-reset")) {
      viewer.resetCamera();
    } else if (b.dataset.layer) {
      viewer.setLayer(b.dataset.layer, !viewer.layers[b.dataset.layer]);
    } else if (b.hasAttribute("data-help")) {
      setHelp(help.hidden);
    }
  }
  toolbar.addEventListener("click", onToolbarClick);

  function onStageClick(e) {
    const b = e.target.closest("button");
    if (!b || !stage.contains(b)) return;
    if (b.hasAttribute("data-help-close")) setHelp(false);
    else if (b.hasAttribute("data-tip-close")) dismissTip();
    else if (b.hasAttribute("data-deselect")) deselect();
    else if (b.dataset.fits) onShowZoneFits?.(b.dataset.fits);
  }
  stage.addEventListener("click", onStageClick);
  // Presses on the overlays never reach the canvas: no orbit, no deselect.
  for (const o of [caption, help, tip, card])
    o.addEventListener("pointerdown", (e) => e.stopPropagation());

  function onKey(e) {
    if (e.key !== "Escape") return;
    if (!help.hidden) {
      setHelp(false);
      return;
    }
    if (stage.contains(document.activeElement) && !card.hidden) deselect();
  }
  document.addEventListener("keydown", onKey);

  // A new view shows its how-to hint again for a while; a layer change does not.
  let shownView = null;
  let hintTimer = 0;
  const unsubscribe = viewer.subscribe(() => {
    renderToolbar();
    renderCaption();
  });

  function setHelp(open) {
    help.hidden = !open;
    toolbar
      .querySelector("[data-help]")
      .setAttribute("aria-expanded", String(open));
    if (open) {
      dismissTip();
      help.querySelector("[data-help-close]")?.focus();
    }
  }

  function deselect() {
    editor.select(null);
    editor.selectZone(null);
    stage.focus({ preventScroll: true });
  }

  function dismissTip() {
    if (tip.hidden) return;
    tip.hidden = true;
    try {
      localStorage.setItem(TIP_KEY, "1");
    } catch {
      /* private mode: it just shows again next time */
    }
  }

  // ── Rendering ─────────────────────────────────────────────────────────

  function renderToolbar() {
    const { view, layers } = { view: viewer.view, layers: viewer.layers };
    toolbar.querySelectorAll("[data-view]").forEach((b) => {
      const on = b.dataset.view === view;
      b.classList.toggle("is-active", on);
      b.setAttribute("aria-pressed", String(on));
    });
    toolbar.querySelectorAll("[data-layer]").forEach((b) => {
      const k = b.dataset.layer;
      const on = Boolean(layers[k]);
      b.classList.toggle("is-on", on);
      b.setAttribute("aria-pressed", String(on));
      // Clean view overrides the overlays; say so rather than look broken.
      const overridden =
        layers.clean && ["grid", "zones", "measurements"].includes(k);
      b.classList.toggle("is-overridden", overridden);
      b.title = overridden
        ? `${LAYER_INFO[k].title} (hidden while Clean view is on)`
        : LAYER_INFO[k].title;
    });
  }

  function renderCaption() {
    const info = VIEW_INFO[viewer.view] || VIEW_INFO.orbit;
    const layers = viewer.layers;
    const notes = [];
    if (layers.clean) notes.push("Clean view: grid, spaces and labels hidden.");
    else if (layers.grid) notes.push(gridSpec(viewer.unit).caption);
    if (!layers.furniture) notes.push("Furniture hidden; your layout is kept.");
    caption.innerHTML =
      `<strong>${info.caption}</strong><span>${info.hint}</span>` +
      notes.map((n) => `<span class="r3dc__note">${esc(n)}</span>`).join("");
    if (viewer.view !== shownView) {
      shownView = viewer.view;
      caption.classList.remove("is-compact");
      clearTimeout(hintTimer);
      hintTimer = setTimeout(
        () => caption.classList.add("is-compact"),
        HINT_MS,
      );
    }
  }

  /** What is selected, from the editor's state: a piece first, else a space. */
  function renderCard() {
    const p = editor.selected;
    const z = p ? null : editor.selectedZone;
    if (!p && !z) {
      card.hidden = true;
      card.innerHTML = "";
      return;
    }
    dismissTip();
    card.hidden = false;
    card.innerHTML = p ? pieceHtml(p) : zoneHtml(z);
  }

  function pieceHtml(p) {
    const estimated = p.dims_source === "estimated";
    const len = (m) => (estimated ? "≈ " : "") + formatLength(m, unit);
    const conflict = editor
      .conflicts()
      .find((c) => c.placement_id === p.placement_id);
    const status = editor.modelStatus(p.placement_id);
    return `
      ${cardHead("Selected furniture")}
      <p class="r3dc__title">${esc(p.name)}</p>
      <p class="r3dc__price">Rs ${esc(formatPrice(p.price))}</p>
      <dl class="r3dc__dims">
        <div><dt>Width</dt><dd>${esc(len(p.width_m))}</dd></div>
        <div><dt>Depth</dt><dd>${esc(len(p.depth_m))}</dd></div>
        <div><dt>Height</dt><dd>${esc(len(p.height_m))}</dd></div>
      </dl>
      <p class="r3dc__row"><span>Space</span> ${esc(p.zone_id ? nameOf(p.zone_id) : "Outside the detected spaces")}</p>
      ${
        conflict
          ? `<p class="r3dc__fit is-bad">${icon("close")} Does not fit: ${esc(conflict.reason)}</p>`
          : `<p class="r3dc__fit is-ok">${icon("check")} Fits here</p>`
      }
      <p class="r3dc__muted">${esc(SIZE_SOURCE[p.dims_source] || "Catalogue size")}${
        status === "box"
          ? " · shown as a size box (no 3D model)"
          : status === "loading"
            ? " · 3D model loading"
            : ""
      }</p>`;
  }

  function zoneHtml(z) {
    const exact = z.source === "manual";
    const approx = exact ? "" : "≈ ";
    const area = z.width_m * z.depth_m;
    const rect = zoneRect(z);
    const here = editor.state.placements.filter((p) => p.zone_id === z.id);
    // Free floor: the space minus what furniture covers inside it.
    const covered = editor.state.placements.reduce(
      (t, p) => t + overlapArea(rect, footprint(p)),
      0,
    );
    const free = Math.max(0, area - covered);
    const reason = zoneReasons()[z.id];
    return `
      ${cardHead("Selected empty space")}
      <p class="r3dc__title">${esc(nameOf(z.id))} <span class="r3dc__chip${z.source === "assumed" ? " is-assumed" : exact ? " is-manual" : ""}">${esc(z.id)}</span></p>
      <p class="r3dc__muted">${esc(ZONE_SOURCE[z.source] || ZONE_SOURCE.auto)}</p>
      <dl class="r3dc__dims">
        <div><dt>Size</dt><dd>${esc(approx + formatSize(z.width_m, z.depth_m, unit))}</dd></div>
        <div><dt>Area</dt><dd>${esc(approx + formatArea(area, unit))}</dd></div>
        <div><dt>Free floor</dt><dd>${esc(approx + formatArea(free, unit))}</dd></div>
      </dl>
      <p class="r3dc__row"><span>Furniture here</span> ${
        here.length
          ? esc(here.map((p) => p.name).join(", "))
          : esc(reason || "Nothing placed here yet.")
      }</p>
      ${onShowZoneFits ? `<button type="button" class="r3dc__mini r3dc__mini--primary" data-fits="${esc(z.id)}">See what fits this space</button>` : ""}`;
  }

  function cardHead(kind) {
    return `<header class="r3dc__cardhead"><span>${kind}</span>
      <button type="button" class="r3dc__icon" data-deselect aria-label="Deselect and close" title="Deselect (Esc)">${icon("close")}</button></header>`;
  }

  function update() {
    renderToolbar();
    renderCaption();
    renderCard();
  }
  update();

  return {
    /** Re-read the editor's selection and state (call after every change). */
    update,
    destroy() {
      unsubscribe();
      clearTimeout(hintTimer);
      toolbar.removeEventListener("click", onToolbarClick);
      stage.removeEventListener("click", onStageClick);
      document.removeEventListener("keydown", onKey);
      for (const o of [caption, help, tip, card, keys]) o.remove();
      stage.removeAttribute("aria-describedby");
      host.innerHTML = "";
    },
  };
}

function helpHtml() {
  return `
    <header class="r3dc__cardhead"><span>How to use the 3D room</span>
      <button type="button" class="r3dc__icon" data-help-close aria-label="Close help">${icon("close")}</button></header>
    <ul class="r3dc__tips">
      <li><strong>Drag</strong> to look around the room; <strong>scroll or pinch</strong> to zoom.</li>
      <li><strong>Right-drag</strong> or two fingers slides the view.</li>
      <li><strong>Click a piece</strong> to see its size and price; drag it to move it.</li>
      <li><strong>Click a highlighted space</strong> to see its size and what fits there.</li>
      <li>Switch to <strong>Top view</strong> to see how the furniture fits the floor.</li>
      <li><strong>Walk inside</strong> stands you in the room; <strong>My room</strong> steps back out.</li>
      <li>Keyboard: click the room, then <kbd>←</kbd><kbd>→</kbd><kbd>↑</kbd><kbd>↓</kbd> turn,
        <kbd>+</kbd><kbd>−</kbd> zoom, <kbd>0</kbd> resets, <kbd>Esc</kbd> deselects.</li>
    </ul>
    <p class="r3dc__legend-title">What you see</p>
    <ul class="r3dc__legend">
      <li><i class="is-seen"></i> Empty space seen in your photo (size estimated)</li>
      <li><i class="is-assumed"></i> Dashed: estimated space outside your photo. It may extend beyond what the photo shows.</li>
      <li><i class="is-manual"></i> Dashed label: a space you drew or changed</li>
      <li><i class="is-bad"></i> Red outline: a piece that does not fit where it stands</li>
      <li><i class="is-box"></i> See-through box: the product's size, where no 3D model exists</li>
    </ul>
    <p class="r3dc__muted">Built from one photo: your measurements set the scale; parts the camera did not see are estimated.</p>`;
}

function tipDismissed() {
  try {
    return localStorage.getItem(TIP_KEY) === "1";
  } catch {
    return false;
  }
}

function el(tag, className) {
  const e = document.createElement(tag);
  e.className = className;
  return e;
}

function esc(s) {
  return String(s ?? "").replace(
    /[&<>"']/g,
    (c) =>
      ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[
        c
      ],
  );
}
