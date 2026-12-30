/** roomViewPage.js — the 3D room view: room size -> far wall -> 3D layout. */

import {
  suggestCorners,
  buildRoom,
  autoLayout,
  saveLayout,
  loadLayout,
  zonePayload,
} from "../api/room3dApi.js";
import {
  fetchCategories,
  fetchColors,
  fetchProducts,
} from "../api/productsApi.js";
import { createCornerPicker } from "../components/cornerPicker.js";
import { createRoom3dViewer } from "../components/room3dViewer.js";
import { createLayoutEditor, formatPrice } from "../components/layoutEditor.js";
import {
  createFurniturePanel,
  matchesColour,
} from "../components/furniturePanel.js";
import { createZoneRecommendations } from "../components/zoneRecommendations.js";
import { createFloorPlan } from "../components/floorPlan.js";
import { createRoomInfoPanel } from "../components/roomInfoPanel.js";
import { createRoom3dControls } from "../components/room3dControls.js";
import { formatLength } from "../utils/roomViewMath.js";
import { cornersMoved, reviewHint } from "../utils/cornerReview.js?v=1";
import { blockingObjects, obstaclePayload } from "../utils/roomObjects.js?v=1";
import {
  convertInput,
  fromMetres,
  parseRoomSize,
  trimNumber,
} from "../utils/roomSize.js?v=1";
import { cart } from "../components/cart.js";
import { getDesign, getSession, saveDesign, updateDesign } from "../api/accountApi.js?v=1";
import { defaultDesignName } from "../utils/accountLogic.js?v=1";
import { toast, toastError, toastSuccess } from "../components/toast.js";
import { API_BASE } from "../../../config.js";

/** Shared with the scanner, so a size typed there is already filled in here. */
const SIZE_STORE = "srm.roomSize";
const DIM_IDS = {
  width: "dim-width",
  length: "dim-length",
  height: "dim-height",
};
/** Examples only (placeholders), never submitted as a size. */
const PLACEHOLDERS = {
  ft: { "dim-width": "12", "dim-length": "14", "dim-height": "10" },
  m: { "dim-width": "3.7", "dim-length": "4.3", "dim-height": "3.0" },
};

const ZONE_SOURCE = {
  auto: "seen in photo",
  assumed: "not in photo — assumed empty",
  manual: "drawn or edited by you",
};

const MODE_HINTS = {
  furniture:
    "Click a piece to select it, drag it to move. Drag the round handle in front of a selected piece to turn it any angle. Green outline: it fits there. Red: it does not, and it will snap back. Press R to rotate 90°, Delete to remove.",
  zones:
    "Drag on empty floor to draw a new zone. Drag a zone to move it; select it and drag a white corner to resize. Right-drag (or two fingers) pans.",
};

let uploadId = "";
/** The account design this page is editing (opened from the account page, or saved from here), or null. */
let designId = null;
let suggestion = null;
let picker = null;
let viewer = null;
let editor = null;
let panel = null;
let catalog = [];
let room = null;
let zoneRecs = null;
/** The furniture colour the shopper prefers ("" = any). */
let preferredColor = "";
let plan = null;
let info = null;
let controls = null;
/** Why the arranger left a space empty, by zone id (shown on the space's card). */
let zoneReasons = {};
/** Zones as the 3D build detected them, for "Reset spaces". */
let detectedZones = [];

export function initRoomViewPage() {
  const params = new URLSearchParams(location.search);
  uploadId = params.get("upload_id") || "";
  const wantedDesign = Number(params.get("design"));
  designId = Number.isInteger(wantedDesign) && wantedDesign > 0 ? wantedDesign : null;
  const category = params.get("category") || "";
  preferredColor = (params.get("color") || "").slice(0, 30);

  if (!/^[0-9a-f]{32}$/.test(uploadId)) {
    showMessage(
      `No scan selected. <a href="scanner.html">Scan a room photo</a> first, then choose “View my room in 3D”.`,
    );
    document.getElementById("step-dims").hidden = true;
    return;
  }

  prefillDims(params);
  bindUnitSwitch();

  // Start the catalogue request now; the shopper is busy typing dimensions.
  const catalogReady = Promise.all([
    fetchProducts(),
    fetchCategories(),
    fetchColors(),
  ]).then(
    ([products, categories, colors]) => {
      catalog = products;
      fillColorSelect(colors);
      const sel = document.getElementById("arrange-category");
      sel.innerHTML =
        `<option value="">Any</option>` +
        categories
          .map((c) => `<option value="${esc(c)}">${esc(c)}</option>`)
          .join("");
      if (categories.includes(category)) sel.value = category;
      return categories;
    },
  );

  document.getElementById("dims-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const dims = readDims();
    if (!dims) return;
    showStep("corners");
    if (!picker) {
      try {
        suggestion = await suggestCorners(uploadId, dims);
      } catch (err) {
        showMessage(
          `${esc(err.message || "This scan could not be loaded.")} <a href="scanner.html">Scan again</a>.`,
        );
        showStep("dims");
        return;
      }
      picker = createCornerPicker(document.getElementById("corner-picker"), {
        imageUrl: API_BASE + suggestion.image_url,
        imageSize: suggestion.image_size,
        corners: suggestion.corners,
        vanishingPoint: suggestion.vanishing_point,
      });
      showCornerReviewNote(suggestion);
    } else {
      picker.relayout();
    }
  });

  document
    .getElementById("corners-back")
    .addEventListener("click", () => showStep("dims"));
  document
    .getElementById("corners-reset")
    .addEventListener("click", () => picker?.reset());
  document
    .getElementById("corners-vp")
    .addEventListener("click", () => picker?.recentreVanishingPoint());
  document
    .getElementById("corners-build")
    .addEventListener("click", async (e) => {
      const dims = readDims();
      if (!dims || !picker) return;
      const btn = e.currentTarget;
      setBusy(btn, true, "Building…");
      try {
        const corners = picker.getCorners();
        room = await buildRoom({
          upload_id: uploadId,
          unit: dims.unit,
          width: dims.width,
          length: dims.length,
          height: dims.height,
          back_wall_corners: corners,
          vanishing_point: picker.getVanishingPoint(),
          // The shopper's own placement is never replaced by the server; a
          // suggestion left untouched keeps its source so it can be questioned.
          corner_source: cornersMoved(suggestion?.corners, corners)
            ? "user"
            : (suggestion?.corner_source ?? null),
        });
        // Kept with the room so a saved layout can tell which corners it used.
        room.corners = corners;
        const categories = await catalogReady;
        await openRoom(room, categories, category);
      } catch (err) {
        toastError(err.message || "The room could not be built.");
      } finally {
        setBusy(btn, false);
      }
    });

  document.getElementById("view-edit-wall").addEventListener("click", () => {
    closeRoom();
    showStep("dims");
  });

  bindViewControls();
}

// ── Step 1 ────────────────────────────────────────────────────────────────

/** Fill the size form from the scanner, when the shopper already gave it there (`w_cm`, `l_cm`, `h_cm`). */
function prefillDims(params) {
  const fromUrl = ["w_cm", "l_cm", "h_cm"].map((k) => Number(params.get(k)));
  if (fromUrl.some((cm) => cm > 0)) {
    const unit = params.get("unit") === "m" ? "m" : "ft";
    setUnit(unit);
    Object.values(DIM_IDS).forEach((id, i) => {
      if (fromUrl[i] > 0)
        document.getElementById(id).value = trimNumber(
          fromMetres(fromUrl[i] / 100, unit),
        );
    });
    return;
  }
  // Otherwise the size last typed on the scanner, if this browser kept one.
  // Nothing is filled in when there is none: a size is never assumed.
  try {
    const saved = JSON.parse(localStorage.getItem(SIZE_STORE) || "null");
    if (saved && (saved.unit === "ft" || saved.unit === "m")) {
      setUnit(saved.unit);
      Object.values(DIM_IDS).forEach((id, i) => {
        const value = saved.values?.[i];
        if (value != null && value !== "")
          document.getElementById(id).value = value;
      });
    }
  } catch {
    /* storage unavailable: start empty */
  }
}

const currentUnit = () =>
  document.querySelector('input[name="unit"]:checked')?.value || "ft";

function setUnit(unit) {
  const radio = document.querySelector(`input[name="unit"][value="${unit}"]`);
  if (radio) radio.checked = true;
  for (const id of Object.values(DIM_IDS)) {
    document.getElementById(id).placeholder = `e.g. ${PLACEHOLDERS[unit][id]}`;
  }
}

/** Switching units re-expresses what is typed, so the room keeps its size. */
function bindUnitSwitch() {
  let unit = currentUnit();
  document.querySelectorAll('input[name="unit"]').forEach((radio) =>
    radio.addEventListener("change", () => {
      const next = currentUnit();
      for (const id of Object.values(DIM_IDS)) {
        const input = document.getElementById(id);
        input.value = convertInput(input.value, unit, next);
        input.placeholder = `e.g. ${PLACEHOLDERS[next][id]}`;
      }
      unit = next;
      setUnit(next);
    }),
  );
}

/** The typed size, validated; null (with the reason shown) when unusable. */
function readDims() {
  const unit = currentUnit();
  const raw = {},
    bad = {};
  for (const [key, id] of Object.entries(DIM_IDS)) {
    const input = document.getElementById(id);
    raw[key] = input.value;
    bad[key] = Boolean(input.validity?.badInput);
  }
  const err = document.getElementById("dims-error");
  let parsed = parseRoomSize(raw, unit, bad);
  if (!parsed.error && !parsed.metres) {
    parsed = {
      error: "Enter your room's width, length and ceiling height.",
      field: "width",
    };
  } else if (!parsed.error && parsed.metres[2] == null) {
    // Optional on the scanner, but the 3D room is built at real height.
    parsed = {
      error:
        "Enter the ceiling height too: the 3D room is built at real scale.",
      field: "height",
    };
  }
  if (parsed.error) {
    err.textContent = parsed.error;
    document.getElementById(DIM_IDS[parsed.field || "width"])?.focus();
    return null;
  }
  err.textContent = "";
  try {
    localStorage.setItem(
      SIZE_STORE,
      JSON.stringify({
        unit,
        values: Object.values(DIM_IDS).map(
          (id) => document.getElementById(id).value,
        ),
      }),
    );
  } catch {
    /* not essential */
  }
  return {
    unit,
    width: Number(raw.width),
    length: Number(raw.length),
    height: Number(raw.height),
  };
}

// ── Step 3 ────────────────────────────────────────────────────────────────

async function openRoom(roomData, categories, category) {
  closeRoom();
  showStep("view");
  const container = document.getElementById("room3d");
  const unit = roomData.input?.unit === "m" ? "m" : currentUnit();
  viewer = createRoom3dViewer(container, {
    room: roomData,
    apiBase: API_BASE,
    unit,
    onError: (msg) => toast(msg, "error", 4000),
  });

  const dims = roomData.dimensions_m;
  detectedZones = roomData.zones || [];
  const initial = {
    room: { width: dims.width, length: dims.length, height: dims.height },
    openings: roomData.openings || [],
    // Existing objects that keep new furniture away (physical, with a footprint).
    obstacles: blockingObjects(roomData.objects),
    zones: roomData.zones || [],
    placements: [],
  };

  // A saved layout for the same room size comes back as it was left.
  const saved = await loadStartLayout();
  // A colour chosen on the scanner wins; otherwise the one saved with the
  // layout comes back. Layouts saved before colours existed have none.
  if (!preferredColor && typeof saved?.color === "string" && saved.color) {
    setPreferredColor(saved.color);
  }
  const restorable =
    saved &&
    sameRoom(saved.room, initial.room) &&
    sameCorners(saved.corners, roomData.corners);
  if (restorable) {
    initial.zones = saved.zones || initial.zones;
    initial.placements = saved.placements || [];
  }

  editor = createLayoutEditor({
    viewer,
    initial,
    resolveAsset: (url) =>
      new URL(String(url).replace(/^\.\//, "../"), location.href).href,
    onChange: (state) => {
      renderSummary(state);
      renderSelection();
      panel?.refresh();
      updateUndo();
      renderConflicts();
      zoneRecs?.refresh();
      updateArrangeZone();
      plan?.render();
      info?.render();
      controls?.update();
    },
    onSelect: () => {
      renderSelection();
      plan?.render();
      controls?.update();
    },
    onZoneSelect: (z) => {
      renderSelection();
      panel?.refresh();
      controls?.update();
      // Keep the two selections in step without echoing back and forth.
      if (z && zoneRecs && zoneRecs.selected !== z.id) zoneRecs.select(z.id);
    },
    onBlocked: (msg) => toast(msg, "error", 2600),
    // The angle shows live while the handle is dragged; saved only on release.
    onRotating: (deg) => {
      const out = document.getElementById("sel-angle");
      if (out && deg !== null) out.textContent = `${deg}°`;
    },
  });
  editor.render();

  panel = createFurniturePanel(document.getElementById("furniture-panel"), {
    products: catalog,
    categories,
    category,
    onAdd: (p) => {
      if (editor.addProduct(p)) toastSuccess(`${p.name} added.`);
    },
    fitsSelectedZone: (p) => editor.fitsSelectedZone(p),
    thumbUrl: catalogUrl,
    getColor: () => preferredColor,
  });

  zoneRecs = createZoneRecommendations(document.getElementById("zone-recs"), {
    uploadId,
    unit: room?.input?.unit === "m" ? "m" : currentUnit(),
    getState: () => editor?.state,
    getFilter: () => ({
      category: document.getElementById("arrange-category").value || undefined,
      color: preferredColor || undefined,
    }),
    thumbUrl: catalogUrl,
    onSelectZone: (id) => {
      editor?.selectZone(id);
      updateArrangeZone();
    },
    onAddToRoom: (product, zoneId) => {
      const zone = editor?.state.zones.find((z) => z.id === zoneId) || null;
      if (editor?.addProduct(product, zone))
        toastSuccess(`${product.name} added.`);
    },
    onAddToCart: (product) => addProductsToCart([product]),
    onArrangeZone: (id) => runAutoArrange({ zoneId: id }),
  });
  zoneRecs.refresh();

  zoneReasons = {};
  controls = createRoom3dControls(document.getElementById("view-controls"), {
    viewer,
    editor,
    unit,
    zoneName,
    zoneReasons: () => zoneReasons,
    onShowZoneFits: (id) => {
      zoneRecs?.select(id);
      document
        .getElementById("zone-recs")
        ?.closest(".rv-panel")
        ?.scrollIntoView({ behavior: "smooth", block: "start" });
    },
  });

  // The info panel and the floor plan read the same editor state as the 3D
  // view on every change: one set of dimensions, zones and placements.
  info = createRoomInfoPanel(document.getElementById("room-info"), {
    room: roomData,
    unit,
    getState: () => editor?.state,
    onEdit: () => {
      closeRoom();
      showStep("dims");
    },
    onZoneClick: (id) => {
      zoneRecs?.select(id);
      editor?.selectZone(id);
    },
  });
  plan = createFloorPlan(document.getElementById("floor-plan"), {
    unit,
    getState: () => editor?.state,
    floorTextureUrl: roomData.textures?.floor
      ? API_BASE + roomData.textures.floor
      : null,
    camera: roomData.camera,
    getSelectedId: () => editor?.selected?.placement_id ?? null,
    onSelect: (id) => {
      if (editor?.mode !== "furniture") setMode("furniture");
      editor?.select(id);
    },
    onMove: (id, at) => editor?.moveTo(id, at) ?? false,
    modelStatus: (id) => editor?.modelStatus(id),
    checkMove: (id, at) => editor?.checkMove(id, at) ?? { ok: false },
  });
  info.render();
  plan.render();

  renderFacts(roomData);
  renderConflicts();
  updateArrangeZone();
  renderSummary(editor.state);
  renderSelection();
  setMode("furniture");
  updateUndo();

  if (restorable) toastSuccess("Restored your saved layout.");
  else if (initial.zones.length) runAutoArrange({ quiet: true });
}

function closeRoom() {
  controls?.destroy();
  zoneRecs?.destroy();
  plan?.destroy();
  info?.destroy();
  editor?.destroy();
  viewer?.destroy();
  editor = viewer = panel = zoneRecs = plan = info = controls = null;
}

function bindViewControls() {
  // View presets and display toggles live in room3dControls, built with the room.
  document
    .querySelectorAll("[data-mode]")
    .forEach((btn) =>
      btn.addEventListener("click", () => setMode(btn.dataset.mode)),
    );
  document
    .getElementById("auto-arrange")
    .addEventListener("click", () => runAutoArrange());
  document.getElementById("arrange-zone").addEventListener("click", () => {
    if (zoneRecs?.selected) runAutoArrange({ zoneId: zoneRecs.selected });
  });
  document
    .getElementById("arrange-category")
    .addEventListener("change", () => zoneRecs?.refresh());
  document.getElementById("arrange-color").addEventListener("change", (e) => {
    setPreferredColor(e.target.value);
    panel?.refresh();
    zoneRecs?.refresh();
    renderSelection();
  });
  document.getElementById("zones-reset").addEventListener("click", () => {
    if (!editor) return;
    editor.setZones(detectedZones, "Reset spaces");
    const stray = editor.conflicts().length;
    toast(
      stray
        ? `Spaces reset to the detected ones. ${stray} piece${stray === 1 ? " no longer fits" : "s no longer fit"}: see “Needs attention”.`
        : "Spaces reset to the detected ones.",
      "info",
    );
  });
  document.getElementById("undo").addEventListener("click", () => {
    const label = editor?.undo();
    if (label) toast(`Undid: ${label}`, "info", 1800);
  });
  document
    .getElementById("add-all-cart")
    .addEventListener("click", addAllToCart);
  document
    .getElementById("layout-save-account")
    .addEventListener("click", (e) => saveToAccount(e.currentTarget));
  document
    .getElementById("layout-save")
    .addEventListener("click", async (e) => {
      if (!editor) return;
      const btn = e.currentTarget;
      setBusy(btn, true, "Saving…");
      try {
        await saveLayout(uploadId, layoutPayload());
        toastSuccess(
          "Layout saved. It will be here when you come back to this scan.",
        );
      } catch (err) {
        toastError(err.message || "The layout could not be saved.");
      } finally {
        setBusy(btn, false);
      }
    });
}

/**
 * The layout to start from: the account design this page was opened for, when
 * it is the signed-in customer's and belongs to this scan; otherwise the
 * layout saved for this scan on this server, as always.
 */
async function loadStartLayout() {
  if (designId && getSession()) {
    try {
      const design = await getDesign(designId);
      if (design?.upload_id === uploadId && design.layout) {
        toast(`Opened your design “${design.name}”.`, "info", 2600);
        return design.layout;
      }
    } catch {
      /* not theirs, or gone: handled below */
    }
    designId = null;
    toast("That design is not in your account, so the last layout saved for this scan is shown.", "info", 4500);
  } else if (designId) {
    designId = null;
    toast("Sign in to open your saved design. The last layout saved for this scan is shown.", "info", 4500);
  }
  return loadLayout(uploadId);
}

/** What the editor saves, for a guest's layout and for an account design alike. */
function layoutPayload() {
  const { room: r, zones, placements } = editor.state;
  return {
    room: r,
    zones,
    placements,
    corners: room?.corners ?? null,
    color: preferredColor || null,
  };
}

async function saveToAccount(btn) {
  if (!editor) return;
  if (!getSession()) {
    toast("Sign in to keep this design in your account. The account page is opening in a new tab.", "info", 5000);
    window.open("./account.html", "_blank", "noopener");
    return;
  }
  const layout = layoutPayload();
  let name = null;
  if (!designId) {
    name = window.prompt("Name this design", defaultDesignName());
    if (name === null) return;
    name = name.trim() || defaultDesignName();
  }
  setBusy(btn, true, "Saving…");
  try {
    if (designId) {
      await updateDesign(designId, { layout });
      toastSuccess("Design updated in your account.");
    } else {
      const created = await saveDesign({ name, upload_id: uploadId, layout });
      designId = created.id;
      toastSuccess(`Saved “${created.name}” to your account.`);
    }
  } catch (err) {
    if (err?.status === 404) designId = null; // deleted elsewhere: the next click saves a new one
    toastError(err?.message || "The design could not be saved to your account.");
  } finally {
    setBusy(btn, false);
  }
}

function setMode(mode) {
  if (!editor) return;
  editor.setMode(mode);
  document
    .querySelectorAll("[data-mode]")
    .forEach((b) => b.classList.toggle("is-active", b.dataset.mode === mode));
  document.getElementById("mode-hint").textContent = MODE_HINTS[mode];
  if (mode === "zones") {
    // Zones are edited from above, and only while they can be seen.
    viewer.setLayer("clean", false);
    viewer.setLayer("zones", true);
    viewer.setView("top");
  }
  renderSelection();
}

/** Whole room: replaces every piece. */
async function runAutoArrange({ quiet = false, zoneId = null } = {}) {
  if (!editor) return;
  const state = editor.state;
  if (!state.zones.length) {
    toast(
      "There are no empty zones. Switch to Zones and draw one on the floor.",
      "info",
    );
    return;
  }
  const btn = document.getElementById(zoneId ? "arrange-zone" : "auto-arrange");
  setBusy(btn, true, "Arranging…");
  try {
    const category =
      document.getElementById("arrange-category").value || undefined;
    const kept = zoneId
      ? state.placements.filter((p) => p.zone_id !== zoneId)
      : [];
    const res = await autoLayout({
      upload_id: uploadId,
      room: state.room,
      zones: zonePayload(state.zones),
      openings: state.openings,
      obstacles: obstaclePayload(state.obstacles),
      category,
      color: preferredColor || undefined,
      // Every suitable type, grouped per space (bed + nightstands, desk +
      // chair); no furniture type is chosen.
      mode: "groups",
      ...(zoneId
        ? {
            zone_ids: [zoneId],
            fixed: kept.map(
              ({
                placement_id,
                product_id,
                subcategory,
                zone_id,
                x,
                z,
                rotation_deg,
                width_m,
                depth_m,
                height_m,
              }) => ({
                placement_id,
                product_id,
                subcategory,
                zone_id: zone_id || "",
                x,
                z,
                rotation_deg,
                width_m,
                depth_m,
                height_m,
              }),
            ),
          }
        : {}),
    });
    const placed = (res.placements || []).map((p) => ({
      ...p,
      origin: "suggested",
    }));
    zoneReasons = zoneId
      ? { ...zoneReasons, ...(res.zone_reasons || {}) }
      : { ...(res.zone_reasons || {}) };
    editor.setPlacements(
      zoneId ? [...kept, ...placed] : placed,
      zoneId ? "Arrange space" : "Auto-arrange",
    );
    const n = placed.length;
    const unfilled = res.unfilled_zones || [];
    const name = (id) => zoneName(id);
    if (!quiet || n) {
      toast(
        n
          ? `Suggested ${n} piece${n === 1 ? "" : "s"}${unfilled.length ? ` — nothing suitable fits ${unfilled.map(name).join(", ")}` : ""}. Review them, then add what you want to your cart.`
          : (zoneId
              ? `Nothing in the catalogue fits ${name(zoneId)}. See “Empty spaces” for why.`
              : "Nothing in the catalogue fits these zones. Try a larger zone or another room type.") +
            (preferredColor
              ? ` Only ${preferredColor} furniture was searched; choose “Any colour” to see other colours.`
              : ""),
        n ? "success" : "info",
      );
    }
  } catch (err) {
    toastError(err.message || "Auto-arrange failed.");
  } finally {
    setBusy(btn, false);
  }
}

// ── Colour preference ─────────────────────────────────────────────────────

/** The Colour control's options: the colours the catalogue actually has. */
function fillColorSelect(colors) {
  const sel = document.getElementById("arrange-color");
  if (!sel) return;
  sel.innerHTML =
    `<option value="">Any colour</option>` +
    (colors || [])
      .map((c) => `<option value="${esc(c.value)}">${esc(c.label)}</option>`)
      .join("");
  showPreferredColor();
}

/** Select the current preference, adding it as an option if the catalogue
 *  list does not carry it (a stale link), so it is never silently dropped. */
function showPreferredColor() {
  const sel = document.getElementById("arrange-color");
  if (!sel) return;
  if (
    preferredColor &&
    ![...sel.options].some((o) => o.value === preferredColor)
  ) {
    sel.add(new Option(preferredColor, preferredColor));
  }
  sel.value = preferredColor;
}

/** Change the preference and keep the page address in step with it, so a
 *  reload or a shared link keeps the colour. */
function setPreferredColor(value) {
  preferredColor = String(value || "").slice(0, 30);
  showPreferredColor();
  const url = new URL(location.href);
  if (preferredColor) url.searchParams.set("color", preferredColor);
  else url.searchParams.delete("color");
  history.replaceState(null, "", url);
}

// ── Panels ────────────────────────────────────────────────────────────────

function renderFacts(r) {
  const d = r.dimensions_m;
  const parts = [
    `${d.width.toFixed(2)} × ${d.length.toFixed(2)} m, ${d.height.toFixed(2)} m high`,
  ];
  const seen = (r.zones || []).filter((z) => z.source !== "assumed").length;
  const assumed = (r.zones || []).length - seen;
  parts.push(
    `${seen} empty zone${seen === 1 ? "" : "s"} seen in the photo` +
      (assumed ? `, ${assumed} assumed below it (amber)` : ""),
  );
  const doors = (r.openings || []).filter((o) => o.type === "door").length;
  const windows = (r.openings || []).filter((o) => o.type === "window").length;
  if (doors || windows)
    parts.push(
      `${doors} door${doors === 1 ? "" : "s"}, ${windows} window${windows === 1 ? "" : "s"}`,
    );
  const a = r.aruco_check;
  if (a?.used && a.scale_mismatch_pct != null) {
    const off = Math.abs(a.scale_mismatch_pct);
    parts.push(
      off <= 10
        ? `marker check: sizes agree within ${off.toFixed(0)}%`
        : `marker check: the marker measures ${off.toFixed(0)}% ${a.scale_mismatch_pct > 0 ? "larger" : "smaller"} than printed — check your dimensions or the wall corners`,
    );
  }
  document.getElementById("room-facts").textContent = parts.join(" · ");
  // The first warning repeats the general caveat already on the page.
  const warnings = (r.warnings || []).slice(1);
  const list = document.getElementById("room-warnings");
  list.hidden = !warnings.length;
  list.innerHTML = warnings.map((w) => `<li>${esc(w)}</li>`).join("");
}

/** "Empty Space 2" for zone id "Z2" — the label the shopper sees everywhere. */
function zoneName(id) {
  const i = editor?.state.zones.findIndex((z) => z.id === id) ?? -1;
  return i >= 0 ? `Empty Space ${i + 1}` : id;
}

function updateArrangeZone() {
  const btn = document.getElementById("arrange-zone");
  if (!btn || btn.dataset.label) return; // busy
  const id = zoneRecs?.selected;
  btn.disabled = !id;
  btn.textContent = id ? `Arrange ${zoneName(id)}` : "Arrange selected space";
}

/** Pieces a zone edit left invalid, each with a way out. */
function renderConflicts() {
  const panelEl = document.getElementById("conflicts-panel");
  const list = document.getElementById("conflicts-list");
  const items = editor ? editor.conflicts() : [];
  panelEl.hidden = !items.length;
  list.innerHTML = items
    .map((c) => {
      const p = editor.state.placements.find(
        (q) => q.placement_id === c.placement_id,
      );
      return `<li>
      <p><strong>${esc(p?.name || "A piece")}</strong> ${esc(c.reason)}</p>
      <div class="rv-sel__actions">
        <button type="button" class="btn btn--outline btn--sm" data-fix-move="${esc(c.placement_id)}">Move to a free spot</button>
        <button type="button" class="btn btn--outline btn--sm" data-fix-select="${esc(c.placement_id)}">Replace…</button>
        <button type="button" class="btn btn--outline btn--sm" data-fix-remove="${esc(c.placement_id)}">Remove</button>
      </div>
    </li>`;
    })
    .join("");
  list.querySelectorAll("[data-fix-move]").forEach((b) =>
    b.addEventListener("click", () => {
      if (editor.relocate(b.dataset.fixMove))
        toastSuccess("Moved to a spot where it fits.");
    }),
  );
  list
    .querySelectorAll("[data-fix-remove]")
    .forEach((b) =>
      b.addEventListener("click", () =>
        editor.removePlacement(b.dataset.fixRemove),
      ),
    );
  list.querySelectorAll("[data-fix-select]").forEach((b) =>
    b.addEventListener("click", () => {
      setMode("furniture");
      editor.select(b.dataset.fixSelect);
    }),
  );
}

function renderSummary(state) {
  const n = state.placements.length;
  const total = state.placements.reduce(
    (s, p) => s + (Number(p.price) || 0),
    0,
  );
  document.getElementById("sum-count").textContent =
    `${n} item${n === 1 ? "" : "s"}`;
  document.getElementById("sum-zones").textContent =
    `${state.zones.length} zone${state.zones.length === 1 ? "" : "s"}`;
  document.getElementById("sum-total").textContent = `Rs ${formatPrice(total)}`;
  document.getElementById("add-all-cart").disabled = n === 0;
}

function renderSelection() {
  const body = document.getElementById("selection-body");
  if (!editor) {
    body.innerHTML = "";
    return;
  }

  if (editor.mode === "zones") {
    const z = editor.selectedZone;
    if (!z) {
      body.innerHTML = `<p class="rv-muted">Select a zone, or drag on the floor to draw one.</p>`;
      return;
    }
    body.innerHTML = `
      <p class="rv-sel__title">${esc(zoneName(z.id))} <span class="rv-chip${z.source === "manual" ? " rv-chip--manual" : ""}">${ZONE_SOURCE[z.source] || "detected"}</span></p>
      ${z.source === "assumed" ? `<p class="rv-muted">This floor is below the bottom of your photo, so it is assumed to be empty. Resize or delete it if something stands there.</p>` : ""}
      <p>${z.width_m.toFixed(2)} × ${z.depth_m.toFixed(2)} m · ${(z.width_m * z.depth_m).toFixed(2)} m²
         <span class="rv-muted">(${z.dims_status === "user_adjusted" ? "size set by you" : "estimated from the photo"})</span></p>
      ${z.against_wall ? `<p class="rv-muted">Against the ${esc(z.against_wall)} wall</p>` : ""}
      <div class="rv-sel__actions">
        <button type="button" class="btn btn--outline btn--sm" id="sel-zone-delete">Delete zone</button>
      </div>`;
    body
      .querySelector("#sel-zone-delete")
      .addEventListener("click", () => editor.deleteSelectedZone());
    return;
  }

  const p = editor.selected;
  if (!p) {
    body.innerHTML = `<p class="rv-muted">Click a piece of furniture to select it.</p>`;
    return;
  }
  // Swaps come from the same catalogue, so they follow the colour preference.
  const alternatives = editor
    .alternativesFor(catalog.filter((c) => matchesColour(c, preferredColor)))
    .slice(0, 6);
  const unit = currentUnit();
  const conflict = editor
    .conflicts()
    .find((c) => c.placement_id === p.placement_id);
  const status = editor.modelStatus(p.placement_id);
  const sizeNote =
    {
      estimated: "typical size for this type (estimated)",
      model_measured: "catalogue size, measured from its 3D model",
      manual: "catalogue size (set by the store)",
      verified: "manufacturer size",
    }[p.dims_source] || "catalogue size";
  body.innerHTML = `
    <p class="rv-sel__title">${esc(p.name)}</p>
    <dl class="rv-sel__dims">
      <div><dt>Width</dt><dd>${esc(formatLength(p.width_m, unit))}</dd></div>
      <div><dt>Depth</dt><dd>${esc(formatLength(p.depth_m, unit))}</dd></div>
      <div><dt>Height</dt><dd>${esc(formatLength(p.height_m, unit))}</dd></div>
    </dl>
    <p class="rv-muted">${esc(pretty(p.subcategory))} · ${esc(sizeNote)}${status === "box" ? " · shown as a size box (no 3D model)" : ""}</p>
    <p class="rv-muted">Space: ${esc(p.zone_id ? zoneName(p.zone_id) : "none")} ·
      ${conflict ? `<span class="rv-bad">does not fit: ${esc(conflict.reason)}</span>` : `<span class="rv-ok">fits</span>`}</p>
    <p class="rv-sel__price">Rs ${formatPrice(p.price)}</p>
    <div class="rv-rot" role="group" aria-label="Turn this piece">
      <p class="rv-rot__angle">Rotation <strong id="sel-angle">${esc(String(p.rotation_deg ?? 0))}°</strong>
        <span class="rv-muted">· turns about its own centre</span></p>
      <div class="rv-rot__row">
        <button type="button" class="btn btn--outline btn--sm" data-turn="90" aria-label="Turn left 90 degrees">↺ 90°</button>
        <button type="button" class="btn btn--outline btn--sm" data-turn="15" aria-label="Turn left 15 degrees">↺ 15°</button>
        <button type="button" class="btn btn--outline btn--sm" data-turn="-15" aria-label="Turn right 15 degrees">15° ↻</button>
        <button type="button" class="btn btn--outline btn--sm" data-turn="-90" aria-label="Turn right 90 degrees">90° ↻</button>
      </div>
      <div class="rv-rot__row">
        <label for="sel-angle-input">Exact angle</label>
        <input type="number" id="sel-angle-input" min="0" max="359" step="1" inputmode="numeric" value="${esc(String(p.rotation_deg ?? 0))}" />
        <button type="button" class="btn btn--outline btn--sm" id="sel-angle-set">Set</button>
        <button type="button" class="btn btn--outline btn--sm" id="sel-angle-reset" aria-label="Reset rotation to 0 degrees">Reset</button>
      </div>
      <p class="rv-muted">Or drag the round handle in front of the piece in the 3D view.</p>
    </div>
    <div class="rv-sel__actions">
      <button type="button" class="btn btn--outline btn--sm" id="sel-rotate">Rotate 90°</button>
      <button type="button" class="btn btn--outline btn--sm" id="sel-delete">Delete</button>
    </div>
    <h4 class="rv-sel__sub">Alternatives that fit here${preferredColor ? ` · ${esc(preferredColor)}` : ""}</h4>
    ${
      alternatives.length
        ? `<ul class="rv-alts">${alternatives
            .map(
              (a) => `
      <li>
        <img src="${esc(catalogUrl(a))}" alt="" loading="lazy" />
        <span><strong>${esc(a.name)}</strong><small>Rs ${formatPrice(a.price)}</small></span>
        <button type="button" class="btn btn--outline btn--sm" data-replace="${a.id}">Use</button>
      </li>`,
            )
            .join("")}</ul>`
        : `<p class="rv-muted">No other ${preferredColor ? `${esc(preferredColor.toLowerCase())} ` : ""}${esc(pretty(p.subcategory).toLowerCase())} fits this spot.${preferredColor ? " Choose “Any colour” to see other colours." : ""}</p>`
    }`;
  body
    .querySelector("#sel-rotate")
    .addEventListener("click", () => editor.rotateSelected());
  body.querySelectorAll("[data-turn]").forEach((btn) =>
    btn.addEventListener("click", () =>
      editor.rotateSelected(Number(btn.dataset.turn)),
    ),
  );
  const angleInput = body.querySelector("#sel-angle-input");
  const applyAngle = () => {
    const deg = Number(angleInput.value);
    if (angleInput.value.trim() === "" || !Number.isFinite(deg)) {
      toast("Enter an angle from 0 to 359.", "error", 2200);
      return;
    }
    editor.rotateTo(deg);
  };
  body.querySelector("#sel-angle-set").addEventListener("click", applyAngle);
  angleInput.addEventListener("keydown", (e) => {
    if (e.key === "Enter") {
      e.preventDefault();
      applyAngle();
    }
  });
  body
    .querySelector("#sel-angle-reset")
    .addEventListener("click", () => editor.rotateTo(0));
  body
    .querySelector("#sel-delete")
    .addEventListener("click", () => editor.deleteSelected());
  body.querySelectorAll("[data-replace]").forEach((btn) =>
    btn.addEventListener("click", () => {
      const product = catalog.find((c) => String(c.id) === btn.dataset.replace);
      if (product && editor.replaceSelected(product))
        toastSuccess(`Swapped for ${product.name}.`);
    }),
  );
}

function updateUndo() {
  document.getElementById("undo").disabled = !editor?.canUndo();
}

function addAllToCart() {
  if (!editor) return;
  addProductsToCart(
    editor.state.placements.map((p) => {
      const product = catalog.find((c) => c.id === p.product_id);
      return {
        id: p.product_id,
        name: p.name,
        category: p.category,
        subcategory: p.subcategory,
        price: p.price,
        image_url: (product || p).image_url,
        width_cm: Math.round(p.width_m * 100),
        depth_cm: Math.round(p.depth_m * 100),
        height_cm: Math.round(p.height_m * 100),
      };
    }),
  );
}

/** Through the store's cart; it holds one row per product, so repeats count once. */
function addProductsToCart(products) {
  let added = 0;
  const seen = new Set();
  for (const p of products) {
    if (seen.has(p.id) || cart.has(p.id)) continue;
    seen.add(p.id);
    cart.add({
      id: p.id,
      name: p.name,
      category: p.category,
      subcategory: p.subcategory,
      price: p.price,
      image_url: catalogUrl(p),
      width_cm: p.width_cm,
      depth_cm: p.depth_cm,
      height_cm: p.height_cm,
    });
    added++;
  }
  toastSuccess(
    added
      ? `Added ${added} product${added === 1 ? "" : "s"} to your cart.`
      : products.length === 1
        ? "That product is already in your cart."
        : "Everything in this room is already in your cart.",
  );
}

// ── Helpers ───────────────────────────────────────────────────────────────

function showStep(step) {
  for (const s of ["dims", "corners", "view"]) {
    document.getElementById(`step-${s}`).hidden = s !== step;
  }
  document.querySelectorAll(".rv-steps li").forEach((li) => {
    li.classList.toggle("is-active", li.dataset.step === step);
  });
  // Bring the new step itself into view: the hero above it is tall enough
  // that scrolling to the top left the 3D room below the fold.
  requestAnimationFrame(() => {
    document
      .getElementById(`step-${step}`)
      ?.scrollIntoView({ behavior: "smooth", block: "start" });
  });
}

function showMessage(html) {
  document.getElementById("rv-message").innerHTML =
    `<div class="rv-alert">${html}</div>`;
}

function setBusy(btn, busy, label) {
  if (busy) {
    btn.dataset.label = btn.textContent;
    btn.textContent = label;
    btn.disabled = true;
  } else {
    btn.textContent = btn.dataset.label || btn.textContent;
    btn.disabled = false;
  }
}

/** Same far-wall corners (within a pixel), as used to build the room. */
/** The suggestion is only a draft when the server could not vouch for it: say so above the picker. */
function showCornerReviewNote(s) {
  const el = document.getElementById("corners-review");
  if (!el) return;
  const review = Boolean(s && s.needs_review);
  el.textContent = review ? reviewHint(s.review_reasons) : "";
  el.hidden = !review;
}

function sameCorners(a, b) {
  if (
    !Array.isArray(a) ||
    !Array.isArray(b) ||
    a.length !== 4 ||
    b.length !== 4
  )
    return false;
  return a.every(
    (p, i) => Math.abs(p[0] - b[i][0]) < 1 && Math.abs(p[1] - b[i][1]) < 1,
  );
}

function sameRoom(a, b) {
  return (
    a &&
    ["width", "length", "height"].every(
      (k) => Math.abs(Number(a[k]) - Number(b[k])) < 0.01,
    )
  );
}

/** Catalog image paths are relative to the site root ("./assets/..."). */
function catalogUrl(p) {
  const rel = String(p?.image_url || "").replace(/^\.\//, "");
  if (!rel) return "";
  if (/^https?:/i.test(rel) || rel.startsWith("data:")) return rel;
  if (rel.startsWith("/")) return `${API_BASE}${rel}`;
  return `../${rel}`;
}

const pretty = (s) =>
  String(s || "")
    .replace(/_/g, " ")
    .replace(/^\w/, (c) => c.toUpperCase());

function esc(s) {
  return String(s ?? "").replace(
    /[&<>"']/g,
    (c) =>
      ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[
        c
      ],
  );
}
