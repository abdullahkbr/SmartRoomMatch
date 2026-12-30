/** placementControls.js — let the shopper turn and move the staged piece. */

/** A drag across the full width of the photo turns the piece once around. */
const DEGREES_PER_STAGE_WIDTH = 360;
/** Step for the Rotate left / right buttons. */
const BUTTON_STEP_DEG = 30;
/** Footprint for a piece with no recorded size: a small square, so the
 *  point it stands on must still be free floor. */
const UNKNOWN_FOOTPRINT_M = 0.1;
/** At most one "blocked" notice in this long, however hard the shopper drags. */
const BLOCKED_NOTICE_MS = 1800;

const MODES = new Set(["rotate", "move"]);

/** where the piece now stands (analysed-image pixels), or null when it ended where it began */
export function bindPlacementControls({
  stageEl,
  stage,
  frame,
  homePct,
  buttons,
  onModeChange = () => {},
  onChange = () => {},
  onMoveStart = () => {},
  onMoved = () => {},
  onBlocked = () => {},
}) {
  const { width: imageW, height: imageH } = frame.imageSize;
  const homePoint = frame.toFloor(homePct[0] * imageW, homePct[1] * imageH);
  if (!homePoint) return null;
  // Where the backend placed the piece, facing the camera — the same start
  // the stage uses (see facingYawDeg in model3dStage.js). Reset returns here.
  const home = Object.freeze({
    x: homePoint.x,
    z: homePoint.z,
    yaw: -frame.orbitTo(homePoint.x, homePoint.z).thetaDeg,
  });

  let state = { ...home };
  let footprint = square(UNKNOWN_FOOTPRINT_M);
  let mode = "off";
  let drag = null;
  let pendingEvent = null;
  let frameRequest = 0;
  let lastNotice = 0;

  // Every listener hangs off one signal, so destroy() removes them all.
  const listeners = new AbortController();
  const { signal } = listeners;

  // ── State ───────────────────────────────────────────────────────────

  function fitsAt(s) {
    return frame.footprintIsFree(
      s.x,
      s.z,
      footprint.width,
      footprint.depth,
      s.yaw,
    );
  }

  function render(animate = false) {
    const pixel = frame.toPixel(state.x, state.z);
    if (!pixel) return;
    stage.setPlacement(
      {
        ...frame.orbitTo(state.x, state.z),
        targetPct: [pixel.px / imageW, pixel.py / imageH],
        yawDeg: state.yaw,
      },
      { animate },
    );
    onChange({
      fitsHere: fitsAt(state),
      changed:
        state.x !== home.x || state.z !== home.z || state.yaw !== home.yaw,
    });
  }

  function notifyBlocked(message) {
    const now = performance.now();
    if (now - lastNotice < BLOCKED_NOTICE_MS) return;
    lastNotice = now;
    onBlocked(message);
  }

  /** Turn to `yaw` if the turned footprint fits, or if nothing fits here anyway. */
  function turnTo(yaw, animate) {
    const next = { ...state, yaw };
    if (fitsAt(state) && !fitsAt(next)) {
      notifyBlocked("No room to turn it any further here.");
      return false;
    }
    state = next;
    render(animate);
    return true;
  }

  /** Move towards (x, z), sliding along whatever is in the way. */
  function moveTowards(x, z) {
    const candidates = [
      { ...state, x, z },
      { ...state, x }, // slide along an obstacle ahead or behind
      { ...state, z }, // slide along an obstacle to one side
    ];
    const next = candidates.find(fitsAt);
    if (!next) {
      notifyBlocked(
        "That spot is taken — the piece stays clear of everything in the room.",
      );
      return;
    }
    if (next.x === state.x && next.z === state.z) return;
    state = next;
    render(false);
  }

  function settle() {
    const pixel = frame.toPixel(state.x, state.z);
    if (pixel) onMoved(pixel);
  }

  // ── Toggles ─────────────────────────────────────────────────────────

  function setMode(next) {
    mode = MODES.has(next) ? next : "off";
    for (const name of MODES) {
      const btn = buttons[name];
      if (!btn) continue;
      btn.setAttribute("aria-pressed", String(mode === name));
      btn.classList.toggle("is-active", mode === name);
    }
    stageEl.classList.toggle("is-placing", mode !== "off");
    stageEl.dataset.placeMode = mode;
    onModeChange(mode);
  }

  for (const name of MODES) {
    buttons[name]?.addEventListener(
      "click",
      (e) => {
        e.preventDefault();
        setMode(mode === name ? "off" : name);
      },
      { signal },
    );
  }

  // ── Dragging ────────────────────────────────────────────────────────

  function floorUnderPointer(e) {
    const rect = stageEl.getBoundingClientRect();
    if (!rect.width || !rect.height) return null;
    const fx = (e.clientX - rect.left) / rect.width;
    const fy = (e.clientY - rect.top) / rect.height;
    return frame.toFloor(fx * imageW, fy * imageH);
  }

  function onPointerDown(e) {
    if (mode === "off" || e.button !== 0) return;
    if (mode === "move") {
      if (!fitsAt(state)) {
        notifyBlocked(
          "This piece is larger than the free floor here — turn it until it fits, then move it.",
        );
        return;
      }
      const grabbed = floorUnderPointer(e);
      if (!grabbed) return;
      // Keep the offset between pointer and piece, so it does not jump to
      // the pointer the moment it is touched.
      drag = {
        mode,
        dx: state.x - grabbed.x,
        dz: state.z - grabbed.z,
        from: { ...state },
      };
      onMoveStart();
    } else {
      const rect = stageEl.getBoundingClientRect();
      drag = {
        mode,
        startX: e.clientX,
        startYaw: state.yaw,
        width: rect.width || 1,
      };
    }
    e.preventDefault();
    stageEl.setPointerCapture?.(e.pointerId);
    stageEl.classList.add("is-dragging");
  }

  function onPointerMove(e) {
    if (!drag) return;
    // Pointer events can outpace the screen; handle at most one per frame.
    pendingEvent = e;
    if (!frameRequest) frameRequest = requestAnimationFrame(applyPendingMove);
  }

  function applyPendingMove() {
    frameRequest = 0;
    const e = pendingEvent;
    pendingEvent = null;
    if (!drag || !e) return;
    if (drag.mode === "rotate") {
      const turned =
        ((e.clientX - drag.startX) / drag.width) * DEGREES_PER_STAGE_WIDTH;
      turnTo(drag.startYaw + turned, false);
    } else {
      const point = floorUnderPointer(e);
      if (point) moveTowards(point.x + drag.dx, point.z + drag.dz);
    }
  }

  function onPointerUp() {
    if (!drag) return;
    // A move still waiting for its frame is the pointer's final position.
    if (frameRequest) {
      cancelAnimationFrame(frameRequest);
      applyPendingMove();
    }
    const finished = drag;
    drag = null;
    stageEl.classList.remove("is-dragging");
    if (finished.mode === "move") {
      if (finished.from.x !== state.x || finished.from.z !== state.z) settle();
      else onMoved(null); // touched but not moved: nothing to recompute
    }
  }

  stageEl.addEventListener("pointerdown", onPointerDown, { signal });
  stageEl.addEventListener("pointermove", onPointerMove, { signal });
  stageEl.addEventListener("pointerup", onPointerUp, { signal });
  stageEl.addEventListener("pointercancel", onPointerUp, { signal });

  setMode("off");

  // ── Public API ──────────────────────────────────────────────────────

  return {
    /** A new piece is shown: back to where the backend placed it, facing the camera. */
    setProduct(product) {
      const width = Number(product?.width_cm) / 100;
      const depth = Number(product?.depth_cm) / 100;
      footprint =
        width > 0 && depth > 0 ? { width, depth } : square(UNKNOWN_FOOTPRINT_M);
      state = { ...home };
      render(false);
    },
    rotateBy(delta = BUTTON_STEP_DEG) {
      turnTo(state.yaw + delta, true);
    },
    reset() {
      const moved = state.x !== home.x || state.z !== home.z;
      state = { ...home };
      render(true);
      if (moved) settle();
    },
    setMode,
    get mode() {
      return mode;
    },
    destroy() {
      listeners.abort();
      cancelAnimationFrame(frameRequest);
      stageEl.classList.remove("is-placing", "is-dragging");
      delete stageEl.dataset.placeMode;
      for (const name of MODES) buttons[name]?.classList.remove("is-active");
    },
  };
}

function square(sizeM) {
  return { width: sizeM, depth: sizeM };
}
