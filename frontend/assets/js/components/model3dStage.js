/** 3D furniture stage — renders a GLB standing on the floor of the user's room photo, seen from the camera that took the photo. */

/** Narrowest a piece may appear, as a share of the photo width, when the
 *  scale is estimated. Smaller than this reads as a speck on the floor. */
export const MIN_DISPLAY_WIDTH_FRAC = 0.15;
/** Widest a piece may appear when the scale is estimated. Wider than this
 *  swamps the room it is meant to be judged against. */
export const MAX_DISPLAY_WIDTH_FRAC = 0.45;

const MODEL_VIEWER_SRC =
  "https://cdn.jsdelivr.net/npm/@google/model-viewer@3.5.0/dist/model-viewer.min.js";

let _loaderPromise = null;

/** Loads the model-viewer custom element once, shared across calls. */
export function ensureModelViewer() {
  if (_loaderPromise) return _loaderPromise;
  if (customElements.get("model-viewer")) {
    _loaderPromise = Promise.resolve(true);
    return _loaderPromise;
  }
  _loaderPromise = new Promise((resolve) => {
    const script = document.createElement("script");
    script.type = "module";
    script.src = MODEL_VIEWER_SRC;
    script.onload = () => resolve(true);
    script.onerror = () => resolve(false);
    document.head.appendChild(script);
  });
  return _loaderPromise;
}

/** Size the stage to match the room photo exactly. */
export function fitStageToImage(stageEl, roomImg) {
  if (!stageEl || !roomImg?.naturalWidth || !roomImg.naturalHeight) return;
  const wrap = stageEl.parentElement;
  const maxW = Math.max(1, wrap?.clientWidth || roomImg.naturalWidth);
  const maxH = Math.min(window.innerHeight * 0.72, 740);
  const scale = Math.min(
    maxW / roomImg.naturalWidth,
    maxH / roomImg.naturalHeight,
  );
  const w = Math.max(1, Math.round(roomImg.naturalWidth * scale));
  const h = Math.max(1, Math.round(roomImg.naturalHeight * scale));
  roomImg.style.width = `${w}px`;
  roomImg.style.height = `${h}px`;
  stageEl.style.width = `${w}px`;
  stageEl.style.height = `${h}px`;
}

export function isPoseUsable(pose) {
  return Boolean(
    pose &&
    Number.isFinite(pose.orbit_radius_m) &&
    pose.orbit_radius_m > 0 &&
    Number.isFinite(pose.orbit_theta_deg) &&
    Number.isFinite(pose.orbit_phi_deg) &&
    Number.isFinite(pose.fov_deg),
  );
}

/** once each piece has loaded (1 = real size) (missing file, bad download). */
export function bindModel3dStage({
  stageEl,
  pose,
  onDisplayScale,
  onModelError,
}) {
  if (!stageEl || !isPoseUsable(pose)) return null;

  const viewer = document.createElement("model-viewer");
  viewer.className = "staged-model3d";
  viewer.setAttribute("camera-target", "0m 0m 0m");
  viewer.setAttribute("disable-zoom", "");
  viewer.setAttribute("interaction-prompt", "none");
  viewer.setAttribute("shadow-intensity", "1");
  viewer.setAttribute("shadow-softness", "0.9");
  viewer.setAttribute("exposure", "1");
  viewer.setAttribute("environment-image", "neutral");
  // No `camera-controls`: a drag on the stage means whatever the placement
  // toggles say it means, and nothing at all when they are off.
  viewer.hidden = true;
  stageEl.appendChild(viewer);

  /** Where the backend placed the piece — what Reset returns to. */
  const home = Object.freeze({
    thetaDeg: pose.orbit_theta_deg,
    phiDeg: pose.orbit_phi_deg,
    radiusM: pose.orbit_radius_m,
    targetPct: pose.target_pixel_pct || [0.5, 0.5],
    yawDeg: facingYawDeg(pose.orbit_theta_deg),
  });
  let placement = { ...home };
  let destroyed = false;
  let displayScale = 1;

  /** Match the photo's lens exactly. <model-viewer> clamps the field of view to its own limits. */
  function setLens() {
    const deg = `${num(narrowSideFovDeg(pose.fov_deg, stageEl))}deg`;
    viewer.setAttribute("field-of-view", deg);
    viewer.setAttribute("min-field-of-view", deg);
    viewer.setAttribute("max-field-of-view", deg);
  }

  viewer.addEventListener("load", () => {
    if (destroyed) return;
    const dims = viewer.getDimensions?.();
    const viewW = viewWidthAtM(pose, placement.radiusM, stageEl);
    displayScale = displayScaleFor(pose, dims?.x, viewW);
    viewer.setAttribute(
      "scale",
      `${num(displayScale)} ${num(displayScale)} ${num(displayScale)}`,
    );
    viewer.style.visibility = "";
    onDisplayScale?.(displayScale);
  });
  viewer.addEventListener("error", () => {
    viewer.style.visibility = "";
    if (!destroyed) onModelError?.();
  });

  function apply(animate) {
    if (destroyed) return;
    setLens();
    const { thetaDeg, phiDeg, radiusM, targetPct, yawDeg } = placement;

    // Elevation and distance are locked: the floor only lines up with the
    // photo at the solved values, so only the yaw may differ from them.
    const phi = `${num(phiDeg)}deg`;
    const radius = `${num(radiusM)}m`;
    viewer.setAttribute("min-camera-orbit", `-Infinity ${phi} ${radius}`);
    viewer.setAttribute("max-camera-orbit", `Infinity ${phi} ${radius}`);

    const [xPct, yPct] = targetPct;
    viewer.style.transform = `translate(${((xPct - 0.5) * 100).toFixed(3)}%, ${((yPct - 0.5) * 100).toFixed(3)}%)`;

    // Turning the camera about the piece is how the piece is turned: the
    // room photo behind it does not move, so the two are indistinguishable.
    if (!animate) viewer.setAttribute("interpolation-decay", "0");
    viewer.setAttribute(
      "camera-orbit",
      `${num(thetaDeg + yawDeg)}deg ${phi} ${radius}`,
    );
    if (!animate) {
      // Restore the default easing after the jump has been applied.
      requestAnimationFrame(() =>
        viewer.removeAttribute("interpolation-decay"),
      );
    }
  }

  return {
    async load(product) {
      if (destroyed) return false;
      const url = product?.model_url;
      if (!url) {
        viewer.hidden = true;
        return false;
      }
      const ok = await ensureModelViewer();
      if (!ok || destroyed) return false;

      viewer.setAttribute("alt", product.name || "Furniture model");
      viewer.style.visibility = "hidden";
      viewer.setAttribute("scale", "1 1 1");
      viewer.src = _resolveModelUrl(url);
      viewer.hidden = false;
      // A new piece starts facing the camera; a turn chosen for the last one
      // is not a property of this one.
      placement = { ...placement, yawDeg: facingYawDeg(placement.thetaDeg) };
      apply(false);
      return true;
    },
    /** Show the piece at a new placement. */
    setPlacement(next, { animate = false } = {}) {
      placement = { ...placement, ...next };
      apply(animate);
    },
    /** Turn the piece by `delta` degrees, for callers with no floor to check. */
    rotate(delta = 30) {
      placement = {
        ...placement,
        yawDeg: placement.yawDeg + (Number(delta) || 0),
      };
      apply(true);
    },
    reset() {
      placement = { ...home };
      apply(true);
    },
    /** 1 when the piece is shown at its real size. */
    displayScale() {
      return displayScale;
    },
    relayout() {
      apply(false);
    },
    hide() {
      viewer.hidden = true;
    },
    destroy() {
      destroyed = true;
      viewer.remove();
    },
  };
}

/** How much to scale a piece so it reads at a comfortable size in the photo. */
export function displayScaleFor(pose, widthM, viewWidthM) {
  if (pose?.source === "marker") return 1;
  if (!(widthM > 0) || !(viewWidthM > 0)) return 1;
  const frac = widthM / viewWidthM;
  if (frac > MAX_DISPLAY_WIDTH_FRAC) return MAX_DISPLAY_WIDTH_FRAC / frac;
  if (frac < MIN_DISPLAY_WIDTH_FRAC) return MIN_DISPLAY_WIDTH_FRAC / frac;
  return 1;
}

/** The field of view across the stage's narrower side, which is what <model-viewer> expects. */
export function narrowSideFovDeg(vfovDeg, stageEl) {
  const w = stageEl?.clientWidth;
  const h = stageEl?.clientHeight;
  const v = Number(vfovDeg);
  if (!(w > 0) || !(h > 0) || w >= h) return v;
  const halfV = (v * Math.PI) / 360;
  return (360 / Math.PI) * Math.atan(Math.tan(halfV) * (w / h));
}

/** Width of the photo, in metres, at `radiusM` from the camera. */
function viewWidthAtM(pose, radiusM, stageEl) {
  const w = stageEl?.clientWidth;
  const h = stageEl?.clientHeight;
  if (!(w > 0) || !(h > 0) || !(radiusM > 0)) return NaN;
  const halfV = (Number(pose.fov_deg) * Math.PI) / 360;
  return 2 * radiusM * Math.tan(halfV) * (w / h);
}

/** A number as <model-viewer> attributes need it. */
function num(value) {
  return Number(Number(value).toFixed(3));
}

/** The yaw that turns a piece to face the camera from an orbit of `thetaDeg`. */
export function facingYawDeg(thetaDeg) {
  return -(Number(thetaDeg) || 0);
}

/** Catalog URLs are stored "./assets/models/x.glb", relative to the site root. */
function _resolveModelUrl(url) {
  if (/^https?:\/\//i.test(url)) return url;
  return new URL(url.replace(/^\.\//, "../../../"), import.meta.url).href;
}

/** Every piece of a room layout on the photo at once: one <model-viewer> per piece, stacked over the photo. */
export function bindLayoutModels({ stageEl, onStatus }) {
  const layers = new Map(); // key -> { viewer, item, ready }
  let destroyed = false;
  let visible = true;

  function apply(layer) {
    const { viewer, item } = layer;
    const deg = `${num(narrowSideFovDeg(item.vfovDeg, stageEl))}deg`;
    viewer.setAttribute("field-of-view", deg);
    viewer.setAttribute("min-field-of-view", deg);
    viewer.setAttribute("max-field-of-view", deg);
    const phi = `${num(item.phiDeg)}deg`;
    const radius = `${num(item.radiusM)}m`;
    viewer.setAttribute("min-camera-orbit", `-Infinity ${phi} ${radius}`);
    viewer.setAttribute("max-camera-orbit", `Infinity ${phi} ${radius}`);
    viewer.setAttribute("interpolation-decay", "0");
    viewer.setAttribute(
      "camera-orbit",
      `${num(item.thetaDeg + item.yawDeg)}deg ${phi} ${radius}`,
    );
    const [xPct, yPct] = item.targetPct;
    // Stretched about the piece's standing point (the layer's centre) by the
    // room camera's pixel aspect, so it matches the photo's floor.
    const stretch =
      Number.isFinite(item.pixelAspect) && item.pixelAspect > 0
        ? item.pixelAspect
        : 1;
    viewer.style.transform = `translate(${((xPct - 0.5) * 100).toFixed(3)}%, ${((yPct - 0.5) * 100).toFixed(3)}%) scaleX(${stretch.toFixed(4)})`;
    // Nearer pieces are drawn over farther ones.
    viewer.style.zIndex = String(2 + item.order);
  }

  function create(key, item) {
    const viewer = document.createElement("model-viewer");
    viewer.className = "staged-model3d staged-model3d--layout";
    viewer.setAttribute("interaction-prompt", "none");
    viewer.setAttribute("disable-zoom", "");
    viewer.setAttribute("shadow-intensity", "1");
    viewer.setAttribute("shadow-softness", "0.9");
    viewer.setAttribute("exposure", "1");
    viewer.setAttribute("environment-image", "neutral");
    viewer.setAttribute("camera-target", "0m 0m 0m");
    viewer.setAttribute("alt", item.name || "Furniture model");
    viewer.style.visibility = "hidden";
    viewer.hidden = !visible;
    const layer = { viewer, item, ready: false };
    // Fitted like the 3D room fits it: uniformly inside the catalogue box,
    // standing on its own base (whatever the file's origin is).
    viewer.addEventListener("load", () => {
      if (destroyed || layers.get(key) !== layer) return;
      const d = viewer.getDimensions?.();
      const c = viewer.getBoundingBoxCenter?.();
      const { w, h, d: depth } = layer.item.size;
      const s =
        d && d.x > 0 && d.y > 0 && d.z > 0
          ? Math.min(w / d.x, h / d.y, depth / d.z)
          : 1;
      viewer.setAttribute("scale", `${num(s)} ${num(s)} ${num(s)}`);
      if (c && d) {
        viewer.setAttribute(
          "camera-target",
          `${num(c.x * s)}m ${num((c.y - d.y / 2) * s)}m ${num(c.z * s)}m`,
        );
      }
      layer.ready = true;
      viewer.style.visibility = "";
      onStatus?.(key, "model");
    });
    viewer.addEventListener("error", () => {
      if (destroyed || layers.get(key) !== layer) return;
      layer.failed = true;
      viewer.hidden = true;
      onStatus?.(key, "box");
    });
    stageEl.appendChild(viewer);
    layers.set(key, layer);
    apply(layer);
    viewer.src = _resolveModelUrl(item.modelUrl);
    return layer;
  }

  return {
    /** Show exactly these pieces. */
    async sync(items) {
      if (destroyed) return false;
      const ok = await ensureModelViewer();
      if (!ok || destroyed) return false;
      const keep = new Set(items.map((i) => i.key));
      for (const [key, layer] of layers) {
        if (!keep.has(key)) {
          layer.viewer.remove();
          layers.delete(key);
        }
      }
      for (const item of items) {
        const layer = layers.get(item.key);
        if (layer) {
          layer.item = item;
          apply(layer);
        } else create(item.key, item);
      }
      return true;
    },
    relayout() {
      for (const layer of layers.values()) apply(layer);
    },
    setVisible(next) {
      visible = next;
      for (const layer of layers.values())
        layer.viewer.hidden = !next || Boolean(layer.failed);
    },
    destroy() {
      destroyed = true;
      for (const layer of layers.values()) layer.viewer.remove();
      layers.clear();
    },
  };
}
