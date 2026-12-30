/** scanRoom3d.js — the scanned room in 3D, inside the scanner's results. */

import {
  suggestCorners,
  buildRoom,
  autoLayout,
  zonePayload,
} from "../api/room3dApi.js";
import { createRoom3dViewer } from "./room3dViewer.js";
import { createFloorPlan } from "./floorPlan.js";
import { createRoomInfoPanel } from "./roomInfoPanel.js";
import { createRoom3dControls } from "./room3dControls.js";
import { createLayoutEditor, formatPrice } from "./layoutEditor.js";
import { createCornerPicker } from "./cornerPicker.js";
import { createZoneRecommendations } from "./zoneRecommendations.js";
import { cart } from "./cart.js";
import { fetchProducts } from "../api/productsApi.js";
import { toastSuccess, toastError } from "./toast.js";
import { formatFloor, fromMetres, trimNumber } from "../utils/roomSize.js?v=1";
import {
  DEFAULT_WALL_HINT,
  cornerNote,
  cornersMoved,
  reviewHint,
} from "../utils/cornerReview.js?v=1";
import { blockingObjects, obstaclePayload } from "../utils/roomObjects.js?v=1";
import { API_BASE } from "../../../config.js";

const ZONE_SOURCE = {
  auto: "seen in your photo",
  assumed: "outside the photo, assumed empty",
  manual: "drawn by you",
};

/** A single photo cannot see behind furniture or past the frame: said every time. */
const LIMITATION =
  "Built from one photo: your measurements set the room's scale, but parts the camera " +
  "cannot see are estimated, and positions are approximate rather than exact.";

let viewer = null;
let editor = null;
let picker = null;
let zoneRecs = null;
let plan = null;
let info = null;
let controls = null;
let runId = 0;
/** The scan being shown, so size changes and wall edits rebuild the same room. */
let current = null;

const esc = (s) => {
  const d = document.createElement("div");
  d.textContent = String(s ?? "");
  return d.innerHTML;
};

// A piece added to the cart elsewhere (the photo section, a product card)
// shows as "In cart" in the list here too.
document.addEventListener("cart:changed", () => {
  if (editor) renderPlaced(editor.state);
});

/** Remove the current 3D room and free its GPU resources. */
export function clearScanRoom3d(root) {
  runId += 1;
  teardown();
  current?.onLayout?.(null);
  picker = null;
  current = null;
  if (root) {
    root.hidden = true;
    root.innerHTML = "";
  }
}

/** Show the room for one scan. */
export function showScanRoom3d(root, scan) {
  clearScanRoom3d(root);
  if (!root || !scan.uploadId) return;
  current = {
    ...scan,
    root,
    corners: null,
    vanishingPoint: null,
    suggestion: null,
  };
  root.hidden = false;
  root.innerHTML = skeleton();
  bindControls(root);
  renderPixelZones();

  // Suggestions come from the whole room type, not from the 2D results, so
  // an empty 2D list (a strict budget or colour) does not stop the 3D room.
  const size = scan.roomM;
  if (!size || !size[2]) {
    askForSize(
      size ? "Add the ceiling height too, then build your room." : null,
    );
    return;
  }
  build(size, scan.unit);
}

// ── Building ──────────────────────────────────────────────────────────────

async function build(
  metres,
  unit,
  { corners = null, vanishingPoint = null, userCorners = false } = {},
) {
  const myRun = ++runId;
  const { root, uploadId } = current;
  teardown();
  // The photo section shows the old layout no longer.
  current.layoutReady = false;
  current.onLayout?.(null);
  current.metres = metres;
  current.unit = unit;
  hideStage(false);
  root.querySelector(".scan3d__need")?.setAttribute("hidden", "");
  root.querySelector(".scan3d__tools").hidden = false;
  const [width, length, height] = metres;

  try {
    setStatus("Building your room in 3D…");
    if (!corners) {
      current.suggestion = await suggestCorners(uploadId, {
        unit: "m",
        width,
        length,
        height,
      });
      if (myRun !== runId) return;
      // No candidate agreed with the floor the photo shows: do not build a 3D
      // room from a guess. Ask the shopper to place the corners instead.
      if (current.suggestion.needs_review) {
        showCornerReview(current.suggestion);
        return;
      }
      corners = current.suggestion.corners;
      vanishingPoint = current.suggestion.vanishing_point;
    }
    current.userCorners = userCorners;
    current.corners = corners;
    current.vanishingPoint = vanishingPoint;
    const room = await buildRoom({
      upload_id: uploadId,
      unit: "m",
      width,
      length,
      height,
      back_wall_corners: corners,
      vanishing_point: vanishingPoint,
      // "user" once the shopper has moved the dots; otherwise where the
      // suggestion came from. The server never replaces a shopper's corners.
      corner_source: userCorners
        ? "user"
        : (current.suggestion?.corner_source ?? null),
    });
    if (myRun !== runId) return;

    const size = room.dimensions_m;
    const zones = room.zones || [];
    const stage = root.querySelector(".scan3d__stage");
    viewer = createRoom3dViewer(stage, {
      room,
      apiBase: API_BASE,
      unit,
      onError: (msg) => setStatus(msg),
    });
    editor = createLayoutEditor({
      viewer,
      initial: {
        room: { width: size.width, length: size.length, height: size.height },
        openings: room.openings || [],
        obstacles: blockingObjects(room.objects),
        zones,
        placements: [],
      },
      // Model and image URLs are relative to the site root; this page is in /pages.
      resolveAsset: (url) =>
        new URL(String(url).replace(/^\.\//, "../"), location.href).href,
      onChange: (state) => {
        renderPlaced(state);
        zoneRecs?.refresh();
        plan?.render();
        info?.render();
        controls?.update();
        publish();
      },
      onSelect: () => {
        plan?.render();
        controls?.update();
        publish();
      },
      // A space clicked in 3D is also chosen in "what fits" below, without
      // echoing back (the list calls selectZone, which lands here again).
      onZoneSelect: (z) => {
        controls?.update();
        if (z && zoneRecs && zoneRecs.selected !== z.id) zoneRecs.select(z.id);
      },
      onBlocked: (msg) => setStatus(msg),
    });
    editor.render();
    // One state, two views: the plan and the info panel read the editor's
    // state on every change, so moving a piece in either view moves it in both.
    info = createRoomInfoPanel(root.querySelector(".scan3d__info"), {
      room,
      unit,
      getState: () => editor?.state,
      onEdit: () => current.focusRoomSize(),
      onZoneClick: (id) => {
        zoneRecs?.select(id);
        root
          .querySelector(".scan3d__zones")
          ?.scrollIntoView({ behavior: "smooth", block: "nearest" });
      },
    });
    plan = createFloorPlan(root.querySelector(".scan3d__plan"), {
      unit,
      getState: () => editor?.state,
      floorTextureUrl: room.textures?.floor
        ? API_BASE + room.textures.floor
        : null,
      camera: room.camera,
      getSelectedId: () => editor?.selected?.placement_id ?? null,
      onSelect: (id) => editor?.select(id),
      onMove: (id, at) => editor?.moveTo(id, at) ?? false,
      modelStatus: (id) => editor?.modelStatus(id),
      checkMove: (id, at) => editor?.checkMove(id, at) ?? { ok: false },
    });
    current.room = room;
    current.layoutReady = false;
    info.render();
    plan.render();
    renderFacts(size, zones, room.warnings || []);
    renderCornerNote();
    updateEditorLink();
    mountZoneRecs();
    controls = createRoom3dControls(root.querySelector(".scan3d__controls"), {
      viewer,
      editor,
      unit,
      zoneReasons: () => current?.zoneReasons || {},
      onShowZoneFits: (id) => {
        zoneRecs?.select(id);
        root
          .querySelector(".scan3d__zones")
          ?.scrollIntoView({ behavior: "smooth", block: "start" });
      },
    });

    if (!zones.length) {
      setStatus(
        "No empty floor was found in this photo, so nothing could be placed. " +
          "Try adjusting the far wall, or a photo showing more open floor.",
      );
      return;
    }

    const res = await suggestLayout(myRun);
    if (!res) return;
    const n = (res.placements || []).length;
    const filled = new Set((res.placements || []).map((p) => p.zone_id)).size;
    const unfilled = (res.unfilled_zones || []).length;
    setStatus(
      n
        ? `${n} suggested piece${n === 1 ? "" : "s"} across ${filled} empty space${filled === 1 ? "" : "s"}, shown in your room` +
            (unfilled
              ? `. Nothing suitable fits ${unfilled} space${unfilled === 1 ? "" : "s"}.`
              : ".")
        : "Nothing in the catalogue fits the empty spaces in this room with your budget and colour. " +
            "Check the room size, adjust the far wall, or widen your budget.",
    );
  } catch (err) {
    if (myRun !== runId) return;
    hideStage(true);
    setStatus(
      `The 3D room could not be built: ${err.message || "unknown error"}.`,
    );
  }
}

/** Ask the arranger for a coherent set in every current empty space (mode "groups") and show it. */
async function suggestLayout(myRun = runId) {
  const { uploadId } = current;
  const state = editor.state;
  setStatus("Finding furniture that fits each empty space…");
  const res = await autoLayout({
    upload_id: uploadId,
    room: {
      width: state.room.width,
      length: state.room.length,
      height: state.room.height,
    },
    zones: zonePayload(state.zones),
    openings: state.openings || [],
    obstacles: obstaclePayload(state.obstacles),
    mode: "groups",
    category: current.category || undefined,
    max_price:
      current.maxPrice && current.maxPrice < 99999999
        ? current.maxPrice
        : undefined,
    color: current.color || undefined,
  });
  if (myRun !== runId || !editor) return null;
  current.zoneReasons = res.zone_reasons || {};
  current.suggested = (res.placements || []).map((p) => ({
    ...p,
    origin: "suggested",
  }));
  current.layoutReady = true;
  editor.setPlacements(current.suggested, "Suggestions");
  renderPlaced(editor.state);
  return res;
}

/** Auto-arrange again, from the photo section: a fresh set for the current spaces. */
async function autoArrange() {
  if (!editor || !current?.layoutReady) return null;
  try {
    const res = await suggestLayout(runId);
    if (!res) return null;
    const n = (res.placements || []).length;
    setStatus(
      n
        ? `Auto-arranged ${n} piece${n === 1 ? "" : "s"} across your empty spaces.`
        : "Nothing in the catalogue fits the empty spaces in this room with your budget and colour.",
    );
    return res;
  } catch (err) {
    setStatus(`Could not arrange the room: ${err.message || "unknown error"}.`);
    throw err;
  }
}

// ── Empty spaces ──────────────────────────────────────────────────────────

/** Per-zone "what fits here", for the zones of the room just built. */
function mountZoneRecs() {
  const box = current.root.querySelector(".scan3d__zones");
  const host = box?.querySelector(".scan3d__zrec");
  if (!box || !host || !editor) return;
  box.hidden = false;
  box.querySelector(".scan3d__zones-pre").hidden = true;
  const anyType = box.querySelector("[data-any-type]");
  zoneRecs = createZoneRecommendations(host, {
    uploadId: current.uploadId,
    unit: current.unit,
    getState: () => editor?.state,
    getFilter: () => ({
      category: current.category || undefined,
      // The type the shopper chose is a hard filter unless they widen it.
      subcategories:
        current.subcategory && !anyType?.checked
          ? [current.subcategory]
          : undefined,
      max_price:
        current.maxPrice && current.maxPrice < 99999999
          ? current.maxPrice
          : undefined,
      color: current.color || undefined,
    }),
    thumbUrl: (p) =>
      new URL(String(p.image_url || "").replace(/^\.\//, "../"), location.href)
        .href,
    onSelectZone: (id) => editor?.selectZone(id),
    onAddToRoom: (product, zoneId) => {
      const zone = editor?.state.zones.find((z) => z.id === zoneId) || null;
      if (editor?.addProduct(product, zone))
        toastSuccess(`${product.name} placed in the room.`);
    },
    onAddToCart: (product) => addToCart([product]),
  });
  if (anyType) anyType.onchange = () => zoneRecs?.refresh();
  zoneRecs.refresh();
}

/** Before the room is built (no size yet), the zones exist only in photo pixels: list them. */
function renderPixelZones() {
  const box = current.root.querySelector(".scan3d__zones");
  const pre = box?.querySelector(".scan3d__zones-pre");
  const zones = current.pixelZones || [];
  if (!box || !pre) return;
  box.hidden = false;
  pre.hidden = false;
  if (!zones.length) {
    pre.innerHTML = `<p>No empty floor space was detected in this photo. You can draw spaces yourself in the full editor.</p>`;
    return;
  }
  pre.innerHTML = `
    <p>${zones.length} empty space${zones.length === 1 ? "" : "s"} found in your photo.
       Enter your room size above to see which furniture fits each one.</p>
    <ul class="scan3d__pxzones">${zones
      .map(
        (z, i) => `
      <li><strong>Empty Space ${i + 1}</strong>
        <small>about ${Math.max(1, Math.round((z.area_frac || 0) * 100))}% of the photo${
          z.confidence != null
            ? ` · ${z.confidence >= 0.5 ? "clear floor" : "rough estimate"}`
            : ""
        }</small></li>`,
      )
      .join("")}
    </ul>`;
}

/** The full editor (zone drawing, add/replace furniture) for this scan and size. */
function updateEditorLink() {
  const link = current.root.querySelector("[data-editor-link]");
  if (!link) return;
  const params = new URLSearchParams({ upload_id: current.uploadId });
  if (current.category) params.set("category", current.category);
  // The furniture colour the shopper picked on the scanner travels with them.
  if (current.color) params.set("color", current.color);
  if (current.metres) {
    ["w_cm", "l_cm", "h_cm"].forEach((k, i) => {
      if (current.metres[i])
        params.set(k, String(Math.round(current.metres[i] * 100)));
    });
    params.set("unit", current.unit || "ft");
  }
  link.href = `room-view.html?${params}`;
}

// ── Asking for a size ─────────────────────────────────────────────────────

function askForSize(message) {
  const { root } = current;
  hideStage(true);
  root.querySelector(".scan3d__tools").hidden = true;
  const need = root.querySelector(".scan3d__need");
  need.hidden = false;
  need.querySelector(".scan3d__need-msg").textContent =
    message ||
    "The 3D room is built at real scale, so it needs your room's width, length and ceiling height.";
  setStatus("");
}

/** Read the size inputs; build if they hold a full size, otherwise point at them. */
function buildFromInputs() {
  const size = current.readRoomSize();
  if (size.error || !size.metres) {
    current.focusRoomSize();
    askForSize(size.error || "Enter your room size above first.");
    return;
  }
  if (!size.metres[2]) {
    current.focusRoomSize();
    askForSize("Add the ceiling height too, then build your room.");
    return;
  }
  closePicker();
  // A new size changes the room's proportions, so the corners are suggested again.
  build(size.metres, size.unit);
}

// ── Adjusting the far wall ────────────────────────────────────────────────

/** The server found no far wall it could vouch for. */
function showCornerReview(suggestion) {
  const { root } = current;
  hideStage(true);
  root.querySelector(".scan3d__tools").hidden = false;
  current.corners = suggestion.corners;
  current.vanishingPoint = suggestion.vanishing_point;
  current.userCorners = false;
  setStatus(
    "Your 3D room has not been built yet: the far wall could not be found reliably in this photo.",
  );
  openPicker();
}

/** One line on where the far wall came from: suggested, or placed by the shopper. */
function renderCornerNote() {
  const el = current?.root.querySelector(".scan3d__corner-note");
  if (!el) return;
  const text = cornerNote(
    current.userCorners ? "user" : current.suggestion?.corner_source,
  );
  el.textContent = text;
  el.hidden = !text;
}

function openPicker() {
  const { root, suggestion } = current;
  if (!suggestion) return;
  const panel = root.querySelector(".scan3d__wall");
  panel.hidden = false;
  // The review message only while the corners are still the server's guess.
  panel.querySelector(".scan3d__wall-hint").textContent =
    suggestion.needs_review && !current.userCorners
      ? reviewHint(suggestion.review_reasons)
      : DEFAULT_WALL_HINT;
  picker = createCornerPicker(panel.querySelector(".corner-picker"), {
    imageUrl: API_BASE + suggestion.image_url,
    imageSize: suggestion.image_size,
    corners: current.corners || suggestion.corners,
    vanishingPoint: current.vanishingPoint || suggestion.vanishing_point,
  });
  panel.scrollIntoView({ behavior: "smooth", block: "nearest" });
}

function closePicker() {
  const panel = current?.root.querySelector(".scan3d__wall");
  if (panel) panel.hidden = true;
  picker = null;
}

// ── Markup and controls ───────────────────────────────────────────────────

function skeleton() {
  return `
    <div class="scan3d__head">
      <div>
        <h2>Your room in 3D</h2>
        <p>Your photo as a 3D room, with the recommended furniture standing in its empty spaces. Drag to look around; drag a piece to move it.</p>
      </div>
      <div class="scan3d__tools">
        <button type="button" class="btn btn--outline btn--sm" data-action="wall">Adjust far wall</button>
        <button type="button" class="btn btn--outline btn--sm" data-action="resize">Update room size</button>
        <a class="btn btn--outline btn--sm" data-editor-link href="room-view.html">Edit spaces in full editor</a>
      </div>
    </div>
    <div class="scan3d__need" hidden>
      <p class="scan3d__need-msg"></p>
      <button type="button" class="btn btn--primary" data-action="build">Build my 3D room</button>
    </div>
    <div class="scan3d__wall" hidden>
      <p class="scan3d__wall-hint">Drag the four dots onto the corners of the far wall: where it meets the ceiling and the floor. Dots may sit outside the photo when a corner is out of frame.</p>
      <div class="corner-picker"></div>
      <div class="scan3d__wall-actions">
        <button type="button" class="btn btn--outline btn--sm" data-action="wall-reset">Reset dots</button>
        <button type="button" class="btn btn--outline btn--sm" data-action="wall-cancel">Cancel</button>
        <button type="button" class="btn btn--primary btn--sm" data-action="wall-apply">Rebuild 3D room</button>
      </div>
    </div>
    <p class="scan3d__status" role="status" aria-live="polite"></p>
    <p class="scan3d__corner-note" hidden></p>
    <div class="scan3d__controls"></div>
    <div class="r3d-layout scan3d__layout">
      <div class="room3d scan3d__stage" aria-label="3D room. Drag to rotate, scroll or pinch to zoom."></div>
      <aside class="scan3d__info" aria-label="Room information"></aside>
    </div>
    <section class="r3d-plan scan3d__plan-wrap" aria-labelledby="scan3d-plan-title">
      <h3 id="scan3d-plan-title">Top view · floor plan</h3>
      <div class="scan3d__plan"></div>
    </section>
    <p class="scan3d__facts"></p>
    <ul class="scan3d__warnings" hidden></ul>
    <p class="scan3d__limit">${esc(LIMITATION)}</p>
    <section class="scan3d__zones" aria-label="Empty spaces" hidden>
      <div class="scan3d__zones-head">
        <h3>Empty spaces and what fits them</h3>
        ${
          current?.subcategory
            ? `<label class="scan3d__anytype"><input type="checkbox" data-any-type />
          Show any ${esc((current.category || "room").toLowerCase())} furniture, not only ${esc(current.subcategory.replace(/_/g, " "))}</label>`
            : ""
        }
      </div>
      <div class="scan3d__zones-pre"></div>
      <div class="scan3d__zrec"></div>
    </section>
    <section class="scan3d__placed" aria-label="Suggested furniture by space" hidden>
      <div class="scan3d__placed-head">
        <h3>Suggested furniture, space by space</h3>
        <p>Shown in your 3D room as a suggestion. Nothing is in your cart until you add it.</p>
      </div>
      <dl class="scan3d__summary"></dl>
      <div class="scan3d__groups"></div>
      <div class="scan3d__total">
        <span>Total <strong class="scan3d__sum"></strong></span>
        <button type="button" class="btn btn--primary" data-action="cart">Add all to cart</button>
      </div>
    </section>`;
}

function bindControls(root) {
  // View presets and display toggles: room3dControls, built with each room.
  const on = (action, fn) =>
    root
      .querySelector(`[data-action="${action}"]`)
      ?.addEventListener("click", fn);
  on("build", buildFromInputs);
  on("resize", buildFromInputs);
  on("wall", openPicker);
  on("wall-cancel", closePicker);
  on("wall-reset", () => picker?.reset());
  on("wall-apply", () => {
    if (!picker || !current.metres) return;
    const corners = picker.getCorners();
    const vanishingPoint = picker.getVanishingPoint();
    // Corners left where they were suggested stay "suggested"; moved ones are the shopper's.
    const userCorners = cornersMoved(current.suggestion?.corners, corners);
    closePicker();
    build(current.metres, current.unit, { corners, vanishingPoint, userCorners });
  });
  on("cart", addAllToCart);
  root.addEventListener("click", (e) => {
    const rm = e.target.closest("[data-remove]");
    if (rm) {
      editor?.removePlacement(rm.dataset.remove);
      return;
    }
    const rp = e.target.closest("[data-replace]");
    if (rp) replacePiece(rp.dataset.replace);
  });
}

function addAllToCart() {
  // Only pieces that currently fit: one left invalid by an edit is fixed first.
  const bad = new Set((editor?.conflicts() || []).map((c) => c.placement_id));
  const placements = (editor?.state.placements || []).filter(
    (p) => !bad.has(p.placement_id),
  );
  if (!placements.length) return;
  addToCart(
    placements.map((p) => ({
      id: p.product_id,
      name: p.name,
      category: p.category,
      subcategory: p.subcategory,
      price: p.price,
      image_url: p.image_url,
      width_cm: Math.round(p.width_m * 100),
      depth_cm: Math.round(p.depth_m * 100),
      height_cm: Math.round(p.height_m * 100),
    })),
  );
}

/** Through the store's own cart, one row per product (as everywhere else). */
function addToCart(products) {
  try {
    let added = 0;
    for (const p of products) {
      if (cart.has(p.id)) continue;
      cart.add({
        id: p.id,
        name: p.name,
        category: p.category,
        subcategory: p.subcategory,
        price: p.price,
        image_url: p.image_url,
        width_cm: p.width_cm,
        depth_cm: p.depth_cm,
        height_cm: p.height_cm,
      });
      added += 1;
    }
    toastSuccess(
      added
        ? `Added ${added} piece${added === 1 ? "" : "s"} to your cart.`
        : products.length === 1
          ? "That piece is already in your cart."
          : "Everything in this room is already in your cart.",
    );
    if (editor) renderPlaced(editor.state); // "In cart" badges
  } catch (err) {
    toastError(err.message || "Could not add to cart.");
  }
}

function setStatus(text) {
  const el = current?.root.querySelector(".scan3d__status");
  if (el) el.textContent = text;
}

/** The layout as the photo section needs it: the editor's state (the same objects the 3D room, floor plan and list read). */
function layoutView() {
  if (!editor || !current?.room || !current.layoutReady) return null;
  const room = current.room;
  return {
    state: editor.state,
    camera: room.camera,
    vanishingPoint: room.vanishing_point,
    unit: current.unit,
    selectedId: editor.selected?.placement_id ?? null,
    conflicts: new Map(
      editor.conflicts().map((c) => [c.placement_id, c.reason]),
    ),
    zoneReasons: current.zoneReasons || {},
    modelStatus: (id) => editor?.modelStatus(id),
    actions: {
      select: (id) => editor?.select(id),
      rotate: (id, delta) => {
        editor?.select(id);
        return editor?.rotateSelected(delta) ?? false;
      },
      /** Move and/or turn a piece ({x, z, rotation_deg?}), through the editor's checks. */
      moveTo: (id, at) => editor?.moveTo(id, at) ?? false,
      checkMove: (id, at) => editor?.checkMove(id, at) ?? { ok: false },
      /** A fresh suggested set for every current empty space. */
      autoArrange,
      /** The piece back where it was suggested ({ok, reason}). */
      resetPiece: (id) => {
        const home = current?.suggested?.find((q) => q.placement_id === id);
        if (!home)
          return {
            ok: false,
            reason: "This piece was added by you, so it has no suggested spot.",
          };
        const at = { x: home.x, z: home.z, rotation_deg: home.rotation_deg };
        const check = editor?.checkMove(id, at) ?? { ok: false };
        if (!check.ok) return check;
        return { ok: Boolean(editor?.moveTo(id, at)) };
      },
    },
  };
}

/** Tell the photo section, at most once a frame. */
let publishQueued = false;
function publish() {
  if (publishQueued) return;
  publishQueued = true;
  requestAnimationFrame(() => {
    publishQueued = false;
    current?.onLayout?.(layoutView());
  });
}

function teardown() {
  controls?.destroy();
  zoneRecs?.destroy();
  plan?.destroy();
  info?.destroy();
  editor?.destroy();
  viewer?.destroy();
  editor = viewer = zoneRecs = plan = info = controls = null;
}

function hideStage(hidden) {
  const { root } = current;
  root.querySelector(".scan3d__layout").hidden = hidden;
  root.querySelector(".scan3d__controls").hidden = hidden;
  root.querySelector(".scan3d__plan-wrap").hidden = hidden;
  root.querySelector(".scan3d__facts").hidden = hidden;
  if (hidden) root.querySelector(".scan3d__placed").hidden = true;
}

/** Room size in the shopper's unit, where the empty spaces came from, and caveats. */
function renderFacts(size, zones, warnings = []) {
  const el = current.root.querySelector(".scan3d__facts");
  const unit = current.unit;
  const ceiling =
    unit === "ft"
      ? `${trimNumber(fromMetres(size.height, "ft"))} ft`
      : `${size.height.toFixed(1)} m`;
  const seen = zones.filter((z) => z.source === "auto").length;
  const assumed = zones.filter((z) => z.source === "assumed").length;
  el.textContent =
    `Room ${formatFloor([size.width, size.length], unit)}, ceiling ${ceiling}. ` +
    (zones.length
      ? `${zones.length} empty space${zones.length === 1 ? "" : "s"}: ${seen} ${ZONE_SOURCE.auto}` +
        (assumed ? `, ${assumed} ${ZONE_SOURCE.assumed}` : "") +
        "."
      : "");
  // The first warning is the general one-photo caveat, already shown below.
  const extra = warnings.slice(1);
  const list = current.root.querySelector(".scan3d__warnings");
  if (list) {
    list.hidden = !extra.length;
    list.innerHTML = extra.map((w) => `<li>${esc(w)}</li>`).join("");
  }
}

/** The suggested furniture grouped by empty space, with a room summary. */
function renderPlaced(state) {
  const root = current?.root;
  const box = root?.querySelector(".scan3d__placed");
  const groups = root?.querySelector(".scan3d__groups");
  if (!box || !groups || !editor) return;
  const placements = state.placements || [];
  const zones = state.zones || [];
  box.hidden = zones.length === 0;
  const bad = new Map(
    editor.conflicts().map((c) => [c.placement_id, c.reason]),
  );
  const reasons = current.zoneReasons || {};
  const unit = current.unit;
  const size = (m) =>
    unit === "ft"
      ? `${trimNumber(fromMetres(m, "ft"))} ft`
      : `${m.toFixed(2)} m`;
  const area = (m2) =>
    unit === "ft" ? `${Math.round(m2 * 10.7639)} sq ft` : `${m2.toFixed(1)} m²`;
  const valid = placements.filter((p) => !bad.has(p.placement_id));

  // Pieces the shopper moved outside every detected space, listed last.
  const known = new Set(zones.map((z) => z.id));
  const loose = placements.filter((p) => !known.has(p.zone_id));
  const sections = loose.length
    ? [...zones, { id: null, elsewhere: true, width_m: 0, depth_m: 0 }]
    : zones;
  groups.innerHTML = sections
    .map((z, i) => {
      const items = z.elsewhere
        ? loose
        : placements.filter((p) => p.zone_id === z.id);
      const total = items.reduce((t, p) => t + Number(p.price || 0), 0);
      const head = z.elsewhere
        ? `
      <header>
        <strong>Elsewhere in your room</strong>
        <small>Placed by you outside the detected empty spaces: check that floor is clear.</small>
        <span class="scan3d__zcount">${items.length} item${items.length === 1 ? "" : "s"} · Rs. ${esc(formatPrice(total))}</span>
      </header>`
        : `
      <header>
        <strong>Empty Space ${i + 1}</strong> <span class="scan3d__zid">${esc(z.id)}</span>
        <small>${esc(size(z.width_m))} × ${esc(size(z.depth_m))} · ${esc(area(z.width_m * z.depth_m))}${z.source === "manual" ? "" : " (estimated)"}
          ${z.source === "assumed" ? " · outside your photo" : ""}</small>
        <span class="scan3d__zcount">${items.length} item${items.length === 1 ? "" : "s"}${items.length ? ` · Rs. ${esc(formatPrice(total))}` : ""}</span>
      </header>`;
      if (!items.length) {
        return `<article class="scan3d__group is-empty">${head}
        <p class="scan3d__none">${esc(reasons[z.id] || "No suitable furniture fits this space.")}</p></article>`;
      }
      return `<article class="scan3d__group">${head}<ul class="scan3d__list">${items
        .map((p) => {
          const conflict = bad.get(p.placement_id);
          const inCart = cart.has(p.product_id);
          const state = conflict
            ? `<span class="scan3d__state is-bad">Does not fit: ${esc(conflict)}</span>`
            : `<span class="scan3d__state is-ok">${p.origin === "suggested" ? "Suggested" : "Added by you"} · fits</span>`;
          return `
      <li>
        <img src="${esc(assetUrl(p.image_url))}" alt="" loading="lazy" width="56" height="56" />
        <span class="scan3d__item">
          <a href="product-detail.html?id=${encodeURIComponent(p.product_id)}">${esc(p.name)}</a>
          <small>${esc(pretty(p.subcategory))} · ${Math.round(p.width_m * 100)} × ${Math.round(p.depth_m * 100)} × ${Math.round(p.height_m * 100)} cm${p.dims_source === "estimated" ? " (size estimated)" : ""}</small>
          ${state}${inCart ? ` <span class="scan3d__state is-cart">In cart</span>` : ""}
        </span>
        <span class="scan3d__buy">
          <strong>Rs. ${esc(formatPrice(p.price))}</strong>
          <span class="scan3d__actions">
            <button type="button" class="btn btn--outline btn--sm" data-replace="${esc(p.placement_id)}">Replace</button>
            <button type="button" class="btn btn--outline btn--sm" data-remove="${esc(p.placement_id)}">Remove</button>
          </span>
        </span>
      </li>`;
        })
        .join("")}</ul></article>`;
    })
    .join("");

  const empty = zones.filter(
    (z) => !placements.some((p) => p.zone_id === z.id),
  );
  const total = valid.reduce((t, p) => t + Number(p.price || 0), 0);
  root.querySelector(".scan3d__summary").innerHTML = `
    <div><dt>Empty spaces</dt><dd>${zones.length}</dd></div>
    <div><dt>Suggested items</dt><dd>${valid.length}${bad.size ? ` <small>(+${bad.size} needing a fix)</small>` : ""}</dd></div>
    <div><dt>Total</dt><dd>Rs. ${esc(formatPrice(total))}</dd></div>
    <div><dt>Spaces with nothing suitable</dt><dd>${empty.length ? esc(empty.map((z) => z.id).join(", ")) : "None"}</dd></div>`;
  const sum = root.querySelector(".scan3d__sum");
  if (sum) sum.textContent = "Rs. " + formatPrice(total);
}

/** Catalogue for "Replace", loaded once per room type. */
let catalogFor = { category: null, products: [] };
async function catalog() {
  const category = current?.category || null;
  if (catalogFor.category !== category || !catalogFor.products.length) {
    catalogFor = {
      category,
      products: await fetchProducts(category || undefined),
    };
  }
  return catalogFor.products;
}

/** Swap a piece for another of its type that fits the same spot (next one each click). */
const tried = new Map();
async function replacePiece(id) {
  const p = editor?.state.placements.find((q) => q.placement_id === id);
  if (!p) return;
  const seen = tried.get(id) || new Set([p.product_id]);
  seen.add(p.product_id);
  editor.select(id);
  const options = editor
    .alternativesFor(await catalog())
    .filter((c) => !seen.has(c.id));
  if (!options.length) {
    tried.delete(id);
    setStatus(
      `No other ${pretty(p.subcategory).toLowerCase()} fits that spot.`,
    );
    return;
  }
  seen.add(options[0].id);
  tried.set(id, seen);
  if (editor.replaceSelected(options[0]))
    setStatus(`Replaced with ${options[0].name}.`);
}

function assetUrl(url) {
  return new URL(String(url || "").replace(/^\.\//, "../"), location.href).href;
}

const pretty = (s) =>
  String(s || "")
    .replace(/_/g, " ")
    .replace(/^\w/, (c) => c.toUpperCase());
