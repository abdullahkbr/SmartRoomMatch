/** Drag-to-compare: one image revealed over another by a draggable handle. */

/** Where the seam sits before anyone touches it. */
const START_PCT = 52;
/** Kept off the edges so a sliver of both images is always visible. */
const MIN_PCT = 4;
const MAX_PCT = 96;
/** Arrow-key step, and the larger step for Page Up/Down. */
const KEY_STEP = 3;
const KEY_PAGE = 12;

export function initRevealShot(selector) {
  const root =
    typeof selector === "string" ? document.querySelector(selector) : selector;
  if (!root || root.dataset.revealBound) return null;
  root.dataset.revealBound = "1";

  const frame = root.querySelector(".reveal-shot__frame");
  const after = root.querySelector(".reveal-shot__after");
  const handle = root.querySelector(".reveal-shot__handle");
  const grip = root.querySelector(".reveal-shot__grip");
  if (!frame || !after || !handle) return null;

  let pct = START_PCT;
  let dragging = false;

  function apply(next) {
    pct = Math.min(MAX_PCT, Math.max(MIN_PCT, next));
    // inset() clips from the left, so the "after" image is revealed from the
    // seam rightwards while staying exactly aligned with the one beneath it.
    after.style.clipPath = `inset(0 0 0 ${pct}%)`;
    handle.style.left = `${pct}%`;
    grip?.setAttribute("aria-valuenow", String(Math.round(pct)));
  }

  function pctFromEvent(event) {
    const rect = frame.getBoundingClientRect();
    if (!rect.width) return pct;
    return ((event.clientX - rect.left) / rect.width) * 100;
  }

  frame.addEventListener("pointerdown", (event) => {
    if (event.button !== 0) return;
    dragging = true;
    root.classList.add("is-dragging");
    stopHint();
    frame.setPointerCapture(event.pointerId);
    apply(pctFromEvent(event));
  });

  frame.addEventListener("pointermove", (event) => {
    if (dragging) apply(pctFromEvent(event));
  });

  const end = (event) => {
    if (!dragging) return;
    dragging = false;
    root.classList.remove("is-dragging");
    try {
      frame.releasePointerCapture(event.pointerId);
    } catch {
      /* already released */
    }
  };
  frame.addEventListener("pointerup", end);
  frame.addEventListener("pointercancel", end);

  // Hovering the image moves the seam with the cursor: the comparison reads
  // as live without anyone having to realise it is draggable first.
  frame.addEventListener("pointermove", (event) => {
    if (!dragging && event.pointerType === "mouse") {
      stopHint();
      apply(pctFromEvent(event));
    }
  });

  grip?.addEventListener("keydown", (event) => {
    const step = {
      ArrowLeft: -KEY_STEP,
      ArrowRight: KEY_STEP,
      PageDown: -KEY_PAGE,
      PageUp: KEY_PAGE,
    }[event.key];
    if (step !== undefined) {
      event.preventDefault();
      stopHint();
      apply(pct + step);
      return;
    }
    if (event.key === "Home" || event.key === "End") {
      event.preventDefault();
      stopHint();
      apply(event.key === "Home" ? MIN_PCT : MAX_PCT);
    }
  });

  let hint = null;
  const reduced = window.matchMedia?.(
    "(prefers-reduced-motion: reduce)",
  ).matches;

  function stopHint() {
    if (hint) {
      cancelAnimationFrame(hint);
      hint = null;
    }
  }

  function runHint() {
    if (reduced) return;
    const from = START_PCT;
    const to = 86;
    const duration = 2600;
    const startedAt = performance.now();
    const tick = (now) => {
      const t = Math.min(1, (now - startedAt) / duration);
      // Out and back, eased, so it settles where it started.
      const eased = Math.sin(t * Math.PI) ** 2;
      apply(from + (to - from) * eased);
      hint = t < 1 ? requestAnimationFrame(tick) : null;
    };
    hint = requestAnimationFrame(tick);
  }

  apply(START_PCT);
  // Only hint once the images are actually on screen and decoded, or the
  // sweep plays against an empty frame on a slow connection.
  const imgs = [...root.querySelectorAll("img")];
  Promise.all(
    imgs.map((i) =>
      i.complete ? Promise.resolve() : i.decode().catch(() => {}),
    ),
  ).then(() => setTimeout(runHint, 450));

  return { set: apply, stopHint };
}
