/** scannerPage.js — AI Room Scanner page logic Works with the updated scanner.html structure. */

import {
  uploadImage,
  refreshOcclusion,
  fetchScanProgress,
} from "../api/uploadApi.js?v=5";
import { createScanProgress } from "../components/scanProgress.js?v=1";
import { advance, initialProgress } from "../utils/scanStages.js?v=1";
import {
  parseRoomSize,
  convertInput,
  formatFloor,
} from "../utils/roomSize.js?v=1";

// The 3D room needs Three.js from a CDN. Loaded only once results exist, so a
// slow CDN can never hold up choosing a photo or running the scan.
let room3dModule = null;
const loadRoom3d = () =>
  (room3dModule ??= import("../components/scanRoom3d.js?v=18"));
import { fetchCategories, fetchColors } from "../api/productsApi.js";
import { ApiError } from "../api/apiClient.js";
import { toast, toastError, toastSuccess } from "../components/toast.js";
import { productCard, initCartButtons } from "../components/productCard.js";
import {
  bindModel3dStage,
  fitStageToImage,
  isPoseUsable,
} from "../components/model3dStage.js?v=11";
import { createPhotoLayout } from "../components/photoLayout.js?v=4";
import { roomProjector } from "../utils/photoProjection.js?v=3";
import { bindPlacementControls } from "../components/placementControls.js?v=1";
import { createFloorFrame } from "../utils/floorFrame.js?v=1";
import { cart } from "../components/cart.js";
import {
  feedbackBarHTML,
  setFeedbackContext,
  syncFeedbackBars,
} from "../components/feedbackBar.js?v=1";
import { API_BASE } from "../../../config.js";

const SHOW_PHOTO_SECTION = false;

const ALLOWED_TYPES = ["image/jpeg", "image/png"];
const ALLOWED_EXTENSIONS = [".jpg", ".jpeg", ".png"];
const MAX_BYTES = 10 * 1024 * 1024;
const CART_ADD_HTML = `<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M6 2L3 6v14a2 2 0 002 2h14a2 2 0 002-2V6l-3-4z"/><line x1="3" y1="6" x2="21" y2="6"/><path d="M16 10a4 4 0 01-8 0"/></svg> Add to Cart`;
const CART_ADDED_HTML = `<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5"><polyline points="20 6 9 17 4 12"/></svg> Added`;

export function initScannerPage() {
  // Inject upload area and preview
  const uploadArea = document.getElementById("upload-area");
  const previewArea = document.getElementById("preview-area");
  const tipsArea = document.getElementById("scanner-tips");

  if (uploadArea) uploadArea.innerHTML = _uploadAreaHTML();
  if (previewArea) previewArea.innerHTML = "";
  if (tipsArea) tipsArea.innerHTML = _tipsHTML();

  const dropzone = document.getElementById("drop-zone");
  const fileInput = document.getElementById("room-image");
  const preview = document.getElementById("preview-image");
  const browseBtn = document.getElementById("browse-btn");
  const replaceBtn = document.getElementById("replace-btn");
  const removeBtn = document.getElementById("remove-btn");
  const fileMeta = document.getElementById("file-meta");
  const analyzeBtn = document.getElementById("analyze-btn");
  const rescanBtn = document.getElementById("rescan-btn");
  const categorySelect = document.getElementById("furniture-category");
  const budgetSelect = document.getElementById("budget-select");
  const filtersStatus = document.getElementById("scan-filters-status");

  if (!dropzone || !fileInput || !analyzeBtn) return;

  let selectedFile = null;

  /** Is everything needed to run a scan present? */
  function _readyToScan() {
    return (
      Boolean(selectedFile && categorySelect?.value && budgetSelect?.value) &&
      !_roomSize().error
    );
  }

  /** Enable the button only when it would work, and say what is missing. */
  function _refreshScanState() {
    const missing = [];
    if (!categorySelect?.value) missing.push("a room type");
    if (!budgetSelect?.value) missing.push("a budget");
    if (!selectedFile) missing.push("a room photo");
    const size = _roomSize();
    _showSizeError(size);
    if (size.error) missing.push("a valid room size (or leave it empty)");

    analyzeBtn.disabled = missing.length > 0;
    if (filtersStatus) {
      filtersStatus.textContent = missing.length
        ? `Still needed: ${missing.join(", ")}.`
        : "Ready to scan.";
      filtersStatus.classList.toggle("is-ready", missing.length === 0);
    }
  }

  if (categorySelect) {
    fetchCategories()
      .then((cats) => {
        categorySelect.innerHTML =
          `<option value="" disabled selected>Select a room…</option>` +
          cats
            .map((c) => `<option value="${_esc(c)}">${_esc(c)}</option>`)
            .join("");
      })
      .catch(() => {
        categorySelect.innerHTML = `<option value="" disabled selected>Could not load rooms</option>`;
      })
      .finally(_refreshScanState);
  }

  const colorsWrap = document.getElementById("scan-colors");
  const colorsRow = document.getElementById("scan-colors-row");
  let selectedColor = "";

  async function _loadColors(category) {
    selectedColor = "";
    if (!colorsWrap || !colorsRow) return;
    if (!category) {
      colorsWrap.hidden = true;
      colorsRow.innerHTML = "";
      return;
    }
    const colors = await fetchColors(category);
    // One colour is not a choice — showing a single swatch that changes
    // nothing would just be another thing to click.
    if (colors.length < 2) {
      colorsWrap.hidden = true;
      colorsRow.innerHTML = "";
      return;
    }
    colorsRow.innerHTML =
      `<button type="button" class="scan-color is-active" data-color=""
               role="radio" aria-checked="true">Any colour</button>` +
      colors
        .map(
          (c) => `
        <button type="button" class="scan-color" data-color="${_esc(c.value)}"
                role="radio" aria-checked="false"
                title="${_esc(c.label)} — ${c.count} available">
          <span class="scan-color__chip" style="background:${_esc(c.hex)}"></span>
          ${_esc(c.label)} <span class="scan-color__count">${c.count}</span>
        </button>`,
        )
        .join("");
    colorsWrap.hidden = false;

    colorsRow.querySelectorAll(".scan-color").forEach((btn) => {
      btn.addEventListener("click", () => {
        selectedColor = btn.dataset.color || "";
        colorsRow.querySelectorAll(".scan-color").forEach((b) => {
          const on = b === btn;
          b.classList.toggle("is-active", on);
          b.setAttribute("aria-checked", String(on));
        });
      });
    });
  }

  categorySelect?.addEventListener("change", () => {
    _loadColors(categorySelect.value);
    _refreshScanState();
  });
  budgetSelect?.addEventListener("change", _refreshScanState);
  _initRoomSize(_refreshScanState);

  let previewUrl = "";

  fileInput.addEventListener("change", (e) => {
    _selectFile(e.target.files[0]);
    // Cleared so choosing the same file again still fires "change".
    fileInput.value = "";
  });
  browseBtn?.addEventListener("click", () => fileInput.click());
  replaceBtn?.addEventListener("click", () => fileInput.click());
  removeBtn?.addEventListener("click", _clearFile);
  dropzone.addEventListener("click", (e) => {
    // The empty zone is one big target; once a photo is in, only the
    // Replace / Remove buttons act, so a stray click cannot swap it.
    if (!selectedFile && !e.target.closest("button")) fileInput.click();
  });
  dropzone.addEventListener("keydown", (e) => {
    if (!selectedFile && (e.key === "Enter" || e.key === " ")) {
      e.preventDefault();
      fileInput.click();
    }
  });
  dropzone.addEventListener("dragover", (e) => {
    e.preventDefault();
    dropzone.classList.add("dropzone--over");
  });
  dropzone.addEventListener("dragleave", () =>
    dropzone.classList.remove("dropzone--over"),
  );
  dropzone.addEventListener("drop", (e) => {
    e.preventDefault();
    dropzone.classList.remove("dropzone--over");
    const files = e.dataTransfer?.files;
    if (files?.length > 1) {
      _fileMsg("Please drop one photo at a time.", "error");
      return;
    }
    _selectFile(files?.[0]);
  });

  async function _selectFile(file) {
    if (!file) return;
    const problem = _fileProblem(file);
    if (problem) {
      _rejectFile(problem);
      return;
    }
    const url = URL.createObjectURL(file);
    const readable = await _decodes(url);
    if (!readable) {
      URL.revokeObjectURL(url);
      _rejectFile(
        "This file could not be opened as an image. It may be damaged — please try another photo.",
      );
      return;
    }

    if (previewUrl) URL.revokeObjectURL(previewUrl);
    previewUrl = url;
    selectedFile = file;
    preview.src = url;
    preview.alt = `Preview of ${file.name}`;
    if (fileMeta)
      fileMeta.textContent = `${file.name} · ${_formatBytes(file.size)}`;
    dropzone.classList.add("dropzone--filled");
    dropzone.removeAttribute("tabindex");
    dropzone.setAttribute("aria-label", "Selected room photo");
    // Results belong to the previous photo; never show them against this one.
    document.getElementById("results-section")?.classList.add("hidden");
    document.getElementById("msg-slot").innerHTML = "";
    _fileMsg(
      "Photo looks good. Choose your options, then select <strong>Analyse my room</strong>.",
      "success",
    );
    _refreshScanState();
  }

  function _rejectFile(message) {
    const kept = selectedFile ? " Your previous photo is still selected." : "";
    // Shown inline, next to the upload, rather than as a pop-up: trying a
    // few files in a row would otherwise stack a notice for each.
    _fileMsg(_esc(message) + kept, "error");
  }

  function _clearFile() {
    if (previewUrl) URL.revokeObjectURL(previewUrl);
    previewUrl = "";
    selectedFile = null;
    preview.removeAttribute("src");
    preview.alt = "";
    if (fileMeta) fileMeta.textContent = "";
    dropzone.classList.remove("dropzone--filled");
    dropzone.setAttribute("tabindex", "0");
    dropzone.setAttribute("aria-label", "Upload a room photo");
    document.getElementById("results-section")?.classList.add("hidden");
    document.getElementById("msg-slot").innerHTML = "";
    _fileMsg("", "");
    _refreshScanState();
    browseBtn?.focus();
  }

  // ── Rescan ──────────────────────────────────────────
  rescanBtn?.addEventListener("click", () => {
    document.getElementById("results-section")?.classList.add("hidden");
    window.scrollTo({ top: 0, behavior: "smooth" });
  });

  // ── Analyze ─────────────────────────────────────────
  analyzeBtn.addEventListener("click", async () => {
    if (!_readyToScan()) {
      // The button is disabled in this state, so this only runs if something
      // re-enabled it; the message still has to say what is wrong.
      toastError("Choose a room, a furniture type and a budget first.");
      (!categorySelect?.value ? categorySelect : budgetSelect)?.focus();
      return;
    }
    const category = categorySelect.value;
    // No furniture type: every suitable type is considered for each space.
    const subcategory = "";
    const maxPrice = Number(budgetSelect.value);
    const roomM = _roomSize().metres;

    document.getElementById("results-section")?.classList.add("hidden");
    room3dModule?.then((m) =>
      m.clearScanRoom3d(document.getElementById("scan-room3d")),
    );
    document.getElementById("msg-slot").innerHTML = "";
    _setLoading(true, analyzeBtn);

    const token = ++_scanToken;
    _scanAbort?.abort();
    const abort = new AbortController();
    _scanAbort = abort;
    const progressId = _newProgressId();
    let progress = initialProgress();
    const push = (event, message) => {
      if (token !== _scanToken) return;
      progress = advance(progress, event);
      _progressUi().update(progress, message);
    };
    _progressUi().start(progress);
    const stopPolling = _pollScanProgress(
      progressId,
      () => token === _scanToken,
      (stage) => push({ type: "stage", stage }),
    );

    try {
      const color = selectedColor;
      const result = await uploadImage(
        selectedFile,
        category,
        {
          subcategory,
          maxPrice,
          color,
          roomM,
          roomUnit: _sizeUnit(),
        },
        {
          progressId,
          signal: abort.signal,
          onUploadProgress: (fraction) => push({ type: "upload", fraction }),
        },
      );
      if (token !== _scanToken) return;
      stopPolling();
      push({ type: "stage", stage: "finishing" });
      _renderResults(result, preview.src, category, {
        subcategory,
        color,
        maxPrice,
        roomM,
      });
      const found = (result.scene_analysis?.recommendations || []).length;
      // 100% only now: the server has finished and the results are on the page.
      push(
        { type: "done" },
        found
          ? "Your results are below."
          : "Your photo was analysed, but nothing in the catalogue matched your choices. See below.",
      );
      document
        .getElementById("results-section")
        ?.scrollIntoView({ behavior: "smooth", block: "start" });
      const quality = result.scene_analysis?.image_quality;
      if (quality && quality.status !== "ok" && quality.message) {
        // A small photo still builds a room; say plainly that its objects are less reliable.
        toast(quality.message, "info", 10000);
      }
      if (found) {
        toastSuccess("Room analysis complete.");
      } else {
        // The analysis itself succeeded; it is the shopper's constraints that
        // matched nothing, and saying so is more use than "complete".
        toastError(
          _emptyReason(
            { subcategory, color, maxPrice, roomM },
            result.scene_analysis?.recommendation_filter || {},
          ),
        );
      }
    } catch (err) {
      if (token !== _scanToken) return; // superseded by a newer scan
      stopPolling();
      document.getElementById("results-section")?.classList.add("hidden");
      if (err instanceof ApiError && err.code === "aborted") {
        push({ type: "cancelled" });
        return;
      }
      const msg =
        err instanceof ApiError
          ? err.code === "network_error"
            ? "Could not reach the server. Check your connection and that the backend is running, then try again."
            : err.message
          : "Something went wrong while analysing the photo. Please try again.";
      // An answer from the server (an HTTP error) means the photo arrived and
      // was being checked when it was refused, so the bar says so.
      if (err instanceof ApiError && err.status > 0)
        push({ type: "stage", stage: "validating" });
      push({ type: "failed" }, msg);
      toastError(msg);
      console.error(err);
    } finally {
      stopPolling();
      if (token === _scanToken) {
        _scanAbort = null;
        _setLoading(false, analyzeBtn);
      }
    }
  });

  _progressUiHandlers = {
    onCancel: () => _scanAbort?.abort(),
    onRetry: () => {
      if (!analyzeBtn.disabled) analyzeBtn.click();
      else analyzeBtn.focus();
    },
  };
}

/** The newest scan; events tagged with an older token are dropped. */
let _scanToken = 0;
let _scanAbort = null;
let _progress = null;
let _progressUiHandlers = {};
/** How often to ask the server which step a scan is on, ms. */
const PROGRESS_POLL_MS = 700;

function _progressUi() {
  if (!_progress) {
    _progress = createScanProgress(document.getElementById("scan-progress"), {
      onCancel: () => _progressUiHandlers.onCancel?.(),
      onRetry: () => _progressUiHandlers.onRetry?.(),
    });
  }
  return _progress;
}

function _newProgressId() {
  if (globalThis.crypto?.randomUUID) return crypto.randomUUID();
  return `scan-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 10)}`;
}

/** Poll the server for this scan's step until it is done, failed, superseded or stopped. */
function _pollScanProgress(progressId, isCurrent, onStage) {
  let stopped = false;
  let timer = 0;
  const loop = async () => {
    if (stopped || !isCurrent()) return;
    try {
      const p = await fetchScanProgress(progressId);
      if (stopped || !isCurrent()) return;
      onStage(p.stage);
      if (p.done || p.failed) return;
    } catch {
      /* not started yet, or a dropped poll: try again */
    }
    if (!stopped) timer = setTimeout(loop, PROGRESS_POLL_MS);
  };
  timer = setTimeout(loop, PROGRESS_POLL_MS);
  return () => {
    stopped = true;
    clearTimeout(timer);
  };
}

const SIZE_STORE = "srm.roomSize";
const SIZE_IDS = {
  width: "room-width",
  length: "room-length",
  height: "room-height",
};

function _sizeUnit() {
  return (
    document.querySelector('input[name="size-unit"]:checked')?.value || "ft"
  );
}

/** What the shopper typed, as `{metres: [w, l, h|null] | null, error, field}`. */
function _roomSize() {
  const raw = {},
    bad = {};
  for (const [key, id] of Object.entries(SIZE_IDS)) {
    const input = document.getElementById(id);
    raw[key] = input?.value ?? "";
    // A number input reports "abc" as "", so badInput is the only way to
    // tell a typo from a field left empty.
    bad[key] = Boolean(input?.validity?.badInput);
  }
  return parseRoomSize(raw, _sizeUnit(), bad);
}

function _showSizeError({ error, field }) {
  const box = document.getElementById("room-size-error");
  if (box) box.textContent = error || "";
  for (const [key, id] of Object.entries(SIZE_IDS)) {
    document
      .getElementById(id)
      ?.setAttribute("aria-invalid", String(Boolean(error) && field === key));
  }
}

/** "3.7 × 4.3 m" or "12 × 14 ft", in the unit the shopper is using. */
function _roomLabel(metres) {
  return formatFloor(metres, _sizeUnit());
}

/** The size inputs: unit switch with conversion, live validation. */
function _initRoomSize(onChange) {
  const placeholders = { ft: ["12", "14", "10"], m: ["3.7", "4.3", "3.0"] };
  const ids = Object.values(SIZE_IDS);

  try {
    const saved = JSON.parse(localStorage.getItem(SIZE_STORE) || "null");
    if (saved && (saved.unit === "ft" || saved.unit === "m")) {
      const radio = document.querySelector(
        `input[name="size-unit"][value="${saved.unit}"]`,
      );
      if (radio) radio.checked = true;
      ids.forEach((id, i) => {
        const input = document.getElementById(id);
        const value = saved.values?.[i];
        if (input && value != null && value !== "") input.value = value;
      });
    }
  } catch {
    /* storage unavailable: start empty */
  }

  const remember = () => {
    try {
      localStorage.setItem(
        SIZE_STORE,
        JSON.stringify({
          unit: _sizeUnit(),
          values: ids.map((id) => document.getElementById(id)?.value ?? ""),
        }),
      );
    } catch {
      /* not essential */
    }
  };

  let unit = _sizeUnit();
  ids.forEach((id, i) => {
    const input = document.getElementById(id);
    if (input) input.placeholder = `e.g. ${placeholders[unit][i]}`;
  });
  document.querySelectorAll('input[name="size-unit"]').forEach((radio) => {
    radio.addEventListener("change", () => {
      const next = _sizeUnit();
      ids.forEach((id, i) => {
        const input = document.getElementById(id);
        if (!input) return;
        input.value = convertInput(input.value, unit, next);
        input.placeholder = `e.g. ${placeholders[next][i]}`;
      });
      unit = next;
      remember();
      onChange();
    });
  });
  ids.forEach((id) =>
    document.getElementById(id)?.addEventListener("input", () => {
      remember();
      onChange();
    }),
  );
}

/** Why a scan returned nothing, in the shopper's own terms. */
/** The real reason a scan came back empty, for the toast and the results panel. */
function _emptyReason(filters, f = {}) {
  const clashed = (f.removed_lighting || 0) + (f.removed_colour || 0);
  if (f.out_of_stock) {
    const type = (filters.subcategory || "furniture").replace(/_/g, " ");
    return `${type.replace(/^./, (c) => c.toUpperCase())} matching your choices ${f.out_of_stock === 1 ? "is" : "are"} out of stock right now.`;
  }
  if (f.removed_room_size && filters.roomM) {
    const type = (filters.subcategory || "furniture").replace(/_/g, " ");
    return `No ${type} in your budget fits a ${_roomLabel(filters.roomM)} room.`;
  }
  if (f.removed_size) {
    const type = (filters.subcategory || "furniture").replace(/_/g, " ");
    return `No ${type} fits the empty floor in this photo.`;
  }
  if (clashed)
    return "Nothing in stock suits this room's colours and lighting.";
  return _noMatchMessage(filters);
}

function _noMatchMessage({ subcategory, color, maxPrice }) {
  const type = (subcategory || "furniture").replace(/_/g, " ");
  const budget =
    maxPrice && maxPrice < 99999999
      ? ` under Rs. ${Number(maxPrice).toLocaleString("en-PK")}`
      : "";
  if (color) {
    return (
      `No ${color.toLowerCase()} ${type} available${budget}. ` +
      `Try another colour or raise the budget.`
    );
  }
  return `No ${type} available${budget}. Try raising the budget.`;
}

// ── Render results ─────────────────────────────────────────────────────────
function _renderResults(r, previewSrc, category, filters = {}) {
  setFeedbackContext(r.upload_id);
  const section = document.getElementById("results-section");
  section.classList.remove("hidden");

  const originalImg = document.getElementById("original-image");
  if (originalImg) originalImg.src = previewSrc;

  const sizeNote = document.getElementById("recs-size-note");
  if (sizeNote) {
    sizeNote.hidden = !filters.roomM;
    if (filters.roomM) {
      const removed =
        r.scene_analysis?.recommendation_filter?.removed_room_size || 0;
      sizeNote.textContent =
        `Only pieces that fit your ${_roomLabel(filters.roomM)} room` +
        (removed
          ? ` (${removed} too large ${removed === 1 ? "was" : "were"} left out).`
          : ".");
    }
  }

  const titleEl = document.getElementById("recommendations-title");
  if (titleEl) {
    titleEl.textContent = category
      ? `Recommended for your ${category.toLowerCase()}`
      : "Recommended for your room";
  }

  const subtitle = document.getElementById("results-subtitle");
  if (subtitle) {
    subtitle.textContent =
      "Your room in 3D, with furniture that fits each empty space.";
  }

  const scene = r.scene_analysis || {
    step1: {},
    step2: {},
    step3: {},
    items: [],
    timings: {},
    recommendations: [],
  };

  // The room in 3D, with one recommended piece in each empty space. Built
  // in the background: the 2D results are already usable while it loads.
  const room3dRoot = document.getElementById("scan-room3d");
  loadRoom3d()
    .then((m) =>
      m.showScanRoom3d(room3dRoot, {
        uploadId: r.upload_id,
        recommendations: scene.recommendations || [],
        category,
        subcategory: "",
        maxPrice: filters.maxPrice,
        color: filters.color,
        pixelZones: scene.zones || [],
        roomM: filters.roomM || null,
        // The photo section shows the same layout as the 3D room once it exists.
        onLayout: SHOW_PHOTO_SECTION ? _onLayout : undefined,
        unit: _sizeUnit(),
        readRoomSize: () => ({ ..._roomSize(), unit: _sizeUnit() }),
        focusRoomSize: () => {
          document
            .getElementById("scan-size")
            ?.scrollIntoView({ behavior: "smooth", block: "center" });
          const size = _roomSize();
          _showSizeError(size);
          document
            .getElementById(SIZE_IDS[size.field || "width"])
            ?.focus({ preventScroll: true });
        },
      }),
    )
    .catch(() => {
      room3dModule = null; // let the next scan try again
      if (room3dRoot) {
        room3dRoot.hidden = false;
        room3dRoot.innerHTML = `<p class="scan3d__status">The 3D view could not be loaded. Check your connection and scan again.</p>`;
      }
    });

  _renderRoomReadout(scene);
  // Until (unless) the 3D room's layout arrives, the photo shows the 2D
  // recommendations one at a time, as it always has.
  _exitLayoutMode({ rerender: false });
  _stagedArgs = {
    recommendations: scene.recommendations || [],
    originalRoomUrl: r.original_image_url,
    previewSrc,
    cameraPose: scene.camera_pose,
    placementCtx: { placement: scene.placement, uploadId: r.upload_id },
    floorDebugUrl: scene.floor_debug_url,
    occlusionUrl: scene.occlusion_url,
  };
  if (SHOW_PHOTO_SECTION) _renderStagedFromArgs();
  _renderRecommendations(
    scene.recommendations || [],
    filters,
    scene.recommendation_filter || {},
  );

  section.scrollIntoView({ behavior: "smooth" });

  // Trigger scroll-in animations for result cards
  _initScrollAnimations(section);
}

// ── Furniture composited into a copy of the room photo ────────────────────
const IMG_PLACEHOLDER =
  "data:image/svg+xml," +
  encodeURIComponent(
    `<svg xmlns="http://www.w3.org/2000/svg" width="240" height="180" viewBox="0 0 24 24" fill="#f4f4f4" stroke="#c4b8ae" stroke-width="1.15">
    <rect x="3" y="3" width="18" height="18" rx="2" fill="#f4f4f4"/>
    <circle cx="8.5" cy="8.5" r="1.5"/>
    <polyline points="21 15 16 10 5 21"/>
  </svg>`,
  );

function _processedUrl(path) {
  if (!path) return "";
  if (
    path.startsWith("http") ||
    path.startsWith("data:") ||
    path.startsWith("blob:")
  )
    return path;
  return `${API_BASE}${path}`;
}

function _catalogUrl(p) {
  const rel = String(p?.image_url || "").replace(/^\.\//, "");
  if (!rel) return "";
  if (/^https?:/i.test(rel) || rel.startsWith("data:")) return rel;
  if (rel.startsWith("/")) return _processedUrl(rel);
  return `../${rel}`;
}

function _setImg(img, urls) {
  if (!img) return;
  const queue = [...new Set((urls || []).filter(Boolean))];
  const next = () => {
    const url = queue.shift();
    if (!url) {
      img.onerror = null;
      img.src = IMG_PLACEHOLDER;
      return;
    }
    img.onerror = next;
    img.src = url;
  };
  next();
}

function _renderStagedPreviews(
  recommendations,
  originalRoomUrl,
  previewSrc,
  cameraPose,
  placementCtx = {},
) {
  const section = document.getElementById("staged-section");
  const hero = document.getElementById("staged-hero");
  const roomImg = document.getElementById("staged-room-img");
  const heroTitle = document.getElementById("staged-hero-title");
  const heroDims = document.getElementById("staged-hero-dims");
  const heroPrice = document.getElementById("staged-hero-price");
  const thumbs = document.getElementById("staged-thumbs");
  const caption = document.getElementById("staged-caption");
  if (!section || !hero || !roomImg || !thumbs) return;

  const staged = (recommendations || []).filter((p) => p.image_url);
  if (!staged.length) {
    section.classList.add("hidden");
    hero.classList.add("hidden");
    thumbs.innerHTML = "";
    return;
  }

  section.classList.remove("hidden");
  hero.classList.remove("hidden");

  const model3d = _rebuildModel3dStage(cameraPose, placementCtx);
  const roomFallbacks = [previewSrc, _processedUrl(originalRoomUrl)];
  if (caption) {
    caption.textContent = model3d
      ? cameraPose?.source === "marker"
        ? "Marker detected — placed in 3D at measured scale. Use the buttons to rotate."
        : "Placed in 3D on your floor (estimated scale). Use the buttons to rotate."
      : "Showing catalog images — no floor area could be measured in this photo.";
  }

  const show = (p) => {
    _stagedProduct = p;
    const showToken = ++_showToken;
    if (heroTitle) heroTitle.textContent = p.name;
    if (heroDims) {
      heroDims.textContent =
        p.width_cm && p.depth_cm ? `${p.width_cm} × ${p.depth_cm} cm` : "";
    }
    if (heroPrice) {
      heroPrice.textContent =
        p.price != null ? `Rs. ${Number(p.price).toLocaleString("en-PK")}` : "";
    }
    _syncStagedCartButton(p);
    const fbSlot = document.getElementById("staged-feedback");
    if (fbSlot) {
      fbSlot.innerHTML = feedbackBarHTML(p.id);
      syncFeedbackBars(fbSlot);
    }
    thumbs.querySelectorAll(".staged-thumb").forEach((btn) => {
      btn.classList.toggle("is-active", btn.dataset.id === String(p.id));
    });

    // The room photo is the backdrop; the mesh is rendered over it in 3D.
    const fit = () =>
      fitStageToImage(document.getElementById("staged-stage"), roomImg);
    roomImg.onload = fit;
    roomImg.alt = "Your room";
    roomImg.dataset.roomSrc = roomFallbacks.find(Boolean) || "";
    _setImg(roomImg, roomFallbacks);
    if (roomImg.complete && roomImg.naturalWidth) fit();

    _showFit(p);

    _setPlacementAvailable(false);
    _showSizeNote(1);
    if (!model3d || !p.model_url) {
      // No pose, or no mesh for this product — show the catalog image alone
      // rather than compositing something that cannot be placed correctly.
      model3d?.hide();
      return;
    }
    model3d.load(p).then((ok) => {
      // A later click may have replaced this piece while its mesh loaded.
      if (showToken !== _showToken) return;
      if (!ok) {
        model3d.hide();
        return;
      }
      // Each piece starts where the backend placed it, unturned.
      _placementCtl?.setProduct(p);
      _setPlacementAvailable(Boolean(_placementCtl));
    });
  };

  thumbs.innerHTML = staged
    .map(
      (p, i) => `
    <button type="button" class="staged-thumb${i === 0 ? " is-active" : ""}" data-id="${p.id}" aria-label="${_esc(p.name)}">
      <img alt="${_esc(p.name)}" />
    </button>`,
    )
    .join("");

  thumbs.querySelectorAll(".staged-thumb").forEach((btn, i) => {
    const p = staged[i];
    _setImg(btn.querySelector("img"), [_catalogUrl(p)]);
    btn.addEventListener("click", () => show(p));
  });
  show(staged[0]);
  _bindToolbarButtons();
  _bindStagedCartButton();
  _bindStageResize();
}

/** How a piece measures up against the free floor, in the shopper's terms. */
function _fitLabel(p) {
  const status = p?.fit_status;
  if (!status) return null;
  const need =
    p.width_cm && p.depth_cm
      ? `${Math.round(p.width_cm)} × ${Math.round(p.depth_cm)} cm`
      : "";
  const [fw, fd] = p.free_space_cm || [];
  const free = fw && fd ? `${Math.round(fw)} × ${Math.round(fd)} cm` : "";
  const detail =
    need && free ? `Needs ${need}; largest free floor ≈ ${free}.` : "";
  if (status === "too_large") {
    return { kind: "too-large", short: "Too large for this space", detail };
  }
  if (status === "tight") {
    return {
      kind: "tight",
      short: "Tight fit — measure first",
      detail: `${detail} Scale is estimated.`,
    };
  }
  return { kind: "fits", short: "Fits this space", detail: "" };
}

/** Flag a preview drawn at other than real size (scale 1 = real). */
const SIZE_NOTE_TEXT = "Preview size adjusted for viewing";

function _showSizeNote(scale) {
  const note = document.getElementById("staged-size-note");
  if (!note) return;
  note.textContent = SIZE_NOTE_TEXT;
  note.hidden = Math.abs(scale - 1) < 0.01;
}

/** The piece's 3D model failed to load: say so over the photo. */
function _showModelMissing() {
  const note = document.getElementById("staged-size-note");
  if (!note) return;
  note.textContent = "3D model for this piece is not available — try another";
  note.hidden = false;
}

function _showFit(p) {
  const chip = document.getElementById("staged-fit-chip");
  const note = document.getElementById("staged-hero-fit");
  const fit = _fitLabel(p);
  // Only a misfit earns a label over the render; a piece that fits needs no
  // warning drawn across the room.
  const warn = fit && fit.kind !== "fits";
  if (chip) {
    chip.hidden = !warn;
    chip.textContent = warn ? fit.short : "";
    chip.dataset.kind = warn ? fit.kind : "";
  }
  if (note) {
    note.hidden = !fit;
    note.textContent = fit
      ? [fit.short, fit.detail].filter(Boolean).join(" — ")
      : "";
    note.dataset.kind = fit ? fit.kind : "";
  }
}

/** The fit line once the shopper has moved or turned the piece. */
function _showPlacementFit({ fitsHere, changed }) {
  if (!_stagedProduct) return;
  _showFit(
    changed && fitsHere
      ? { ..._stagedProduct, fit_status: "fits" }
      : _stagedProduct,
  );
}

let _model3dCtl = null;
let _placementCtl = null;
let _floorDebugUrl = null;
/** The piece on the 3D stage, and a counter so a slow mesh load cannot
 *  overwrite a piece the shopper has since switched to. */
let _stagedProduct = null;
let _showToken = 0;

/** Diagnostic view: the 1m grid the backend drew on the solved floor. */
function _bindFloorDebugToggle(url) {
  const btn = document.getElementById("staged-floor-debug");
  const roomImg = document.getElementById("staged-room-img");
  if (!btn || !roomImg) return;
  _floorDebugUrl = url || null;
  btn.hidden = !_floorDebugUrl && !_layoutMode;
  btn.dataset.showing = "0";
  btn.textContent = "Show floor grid";
  btn.setAttribute("aria-pressed", "false");
  if (btn.dataset.bound) return;
  btn.dataset.bound = "1";
  btn.addEventListener("click", () => {
    if (_layoutMode && _photoLayout) {
      const on = !_photoLayout.grid;
      _photoLayout.setGrid(on);
      btn.textContent = on ? "Hide floor grid" : "Show floor grid";
      btn.setAttribute("aria-pressed", String(on));
      return;
    }
    // Without it: the scan's own diagnostic image, the photo with the
    // solved floor drawn on (image_processor, "<id>_floorgrid").
    if (!_floorDebugUrl) return;
    const showing = btn.dataset.showing === "1";
    const viewer = document.querySelector(".staged-model3d");
    const occl = document.getElementById("staged-occlusion");
    if (showing) {
      btn.dataset.showing = "0";
      btn.textContent = "Show floor grid";
      if (viewer) viewer.hidden = false;
      if (occl && occl.dataset.available === "1") occl.hidden = false;
      _setImg(roomImg, [roomImg.dataset.roomSrc].filter(Boolean));
    } else {
      btn.dataset.showing = "1";
      btn.textContent = "Hide floor grid";
      _placementCtl?.setMode("off");
      if (viewer) viewer.hidden = true;
      if (occl) occl.hidden = true;
      _setImg(roomImg, [_processedUrl(_floorDebugUrl)]);
    }
  });
}
/** Reinstate the parts of the photo that stand in front of the furniture. */
function _applyOcclusionLayer(url) {
  const layer = document.getElementById("staged-occlusion");
  if (!layer) return;
  if (!url) {
    layer.hidden = true;
    layer.removeAttribute("src");
    layer.dataset.available = "0";
    return;
  }
  layer.dataset.available = "1";
  layer.src = _processedUrl(url);
  layer.hidden = false;
}

/** Show or hide the occlusion layer without forgetting whether one exists. */
function _setOcclusionVisible(visible) {
  const layer = document.getElementById("staged-occlusion");
  if (layer) layer.hidden = !visible || layer.dataset.available !== "1";
}

let _stageResizeBound = false;

/** The pose is per-photo, so the 3D stage is rebuilt on every analysis. */
function _rebuildModel3dStage(cameraPose, { placement, uploadId } = {}) {
  _placementCtl?.destroy();
  _placementCtl = null;
  _model3dCtl?.destroy();
  _model3dCtl = null;
  _setPlacementAvailable(false);
  if (!isPoseUsable(cameraPose)) return null;

  const stageEl = document.getElementById("staged-stage");
  try {
    _model3dCtl = bindModel3dStage({
      stageEl,
      pose: cameraPose,
      onDisplayScale: _showSizeNote,
      onModelError: _showModelMissing,
    });
  } catch (err) {
    console.error("3D stage init failed", err);
    _model3dCtl = null;
  }
  if (_model3dCtl) {
    _placementCtl = _bindPlacement(
      stageEl,
      _model3dCtl,
      cameraPose,
      placement,
      uploadId,
    );
  }
  return _model3dCtl;
}

const MODE_HINTS = {
  rotate: "Drag left or right across the photo to turn the piece.",
  move: "Drag the piece across the floor — it stays clear of everything in the room.",
};

/** Rotate / Move toggles for this scan. */
function _bindPlacement(stageEl, stage, cameraPose, placement, uploadId) {
  const frame = createFloorFrame(placement);
  if (!frame) return null;

  const hint = document.getElementById("staged-mode-hint");
  // Only the newest recut may land: an older one finishing late would put the
  // occlusion for a spot the piece has already left.
  let occlusionRequest = 0;

  return bindPlacementControls({
    stageEl,
    stage,
    frame,
    homePct: cameraPose.target_pixel_pct || [0.5, 0.5],
    buttons: {
      rotate: document.getElementById("staged-mode-rotate"),
      move: document.getElementById("staged-mode-move"),
    },
    onModeChange: (mode) => {
      if (!hint) return;
      hint.textContent = MODE_HINTS[mode] || "";
      hint.hidden = !MODE_HINTS[mode];
    },
    onChange: _showPlacementFit,
    // The cut-out belongs to the spot the piece is leaving.
    onMoveStart: () => _setOcclusionVisible(false),
    onMoved: async (pixel) => {
      const request = ++occlusionRequest;
      if (!pixel) {
        _setOcclusionVisible(true);
        return;
      }
      let url = null;
      try {
        ({ occlusion_url: url } = await refreshOcclusion(
          uploadId,
          pixel.px,
          pixel.py,
        ));
      } catch (err) {
        // No cut-out is the safe failure: the piece is simply drawn in front.
        console.warn("Occlusion refresh failed", err);
      }
      if (request === occlusionRequest) _applyOcclusionLayer(url);
    },
    onBlocked: (message) => toast(message, "info", 2500),
  });
}

/** The Rotate / Move toggles only make sense while a movable piece is shown. */
function _setPlacementAvailable(available) {
  if (_layoutMode) return;
  for (const id of ["staged-mode-rotate", "staged-mode-move"]) {
    const btn = document.getElementById(id);
    if (btn) btn.hidden = !available;
  }
  if (!available) _placementCtl?.setMode("off");
}

/** The stage currently showing the product, if any. */
function _activeStage() {
  const viewer = document.querySelector(".staged-model3d");
  return _model3dCtl && viewer && !viewer.hidden ? _model3dCtl : null;
}

function _bindStageResize() {
  if (_stageResizeBound) return;
  _stageResizeBound = true;
  window.addEventListener("resize", () => {
    const roomImg = document.getElementById("staged-room-img");
    const stageEl = document.getElementById("staged-stage");
    fitStageToImage(stageEl, roomImg);
    _model3dCtl?.relayout?.();
    _photoLayout?.relayout();
  });
}

function _bindToolbarButtons() {
  const actions = [
    ["staged-rot-left", (s, p) => (p ? p.rotateBy(-30) : s.rotate(-30))],
    ["staged-rot-right", (s, p) => (p ? p.rotateBy(30) : s.rotate(30))],
    ["staged-reset", (s, p) => (p ? p.reset() : s.reset())],
  ];
  for (const [id, run] of actions) {
    const btn = document.getElementById(id);
    if (!btn || btn.dataset.bound) continue;
    btn.dataset.bound = "1";
    btn.addEventListener("click", (e) => {
      e.preventDefault();
      e.stopPropagation();
      if (_layoutMode) {
        _layoutToolbar(id);
        return;
      }
      const stage = _activeStage();
      if (stage) run(stage, _placementCtl);
    });
  }
}

function _cartProduct(p) {
  return {
    id: p.id,
    name: p.name,
    category: p.category,
    subcategory: p.subcategory,
    price: p.price,
    image_url: _catalogUrl(p),
    width_cm: p.width_cm,
    depth_cm: p.depth_cm,
    height_cm: p.height_cm,
  };
}

function _syncStagedCartButton(p) {
  const btn = document.getElementById("staged-add-cart");
  if (!btn || !p) return;
  const inCart = cart.has(p.id);
  btn.dataset.id = String(p.id);
  btn.dataset.product = encodeURIComponent(JSON.stringify(_cartProduct(p)));
  btn.classList.toggle("in-cart", inCart);
  btn.innerHTML = inCart ? CART_ADDED_HTML : CART_ADD_HTML;
}

function _bindStagedCartButton() {
  const btn = document.getElementById("staged-add-cart");
  if (!btn || btn.dataset.bound) return;
  btn.dataset.bound = "1";
  btn.addEventListener("click", (e) => {
    e.preventDefault();
    e.stopPropagation();
    const raw = btn.dataset.product;
    if (!raw) return;
    try {
      const product = JSON.parse(decodeURIComponent(raw));
      if (cart.has(product.id)) return;
      cart.add(product);
      btn.classList.add("in-cart");
      btn.innerHTML = CART_ADDED_HTML;
      toastSuccess(`${product.name ?? "Product"} added to cart!`);
    } catch (err) {
      console.error("Cart error", err);
    }
  });
}

// ── The 3D room's layout on the photo ─────────────────────────────────────
/** Once the 3D room has its suggested layout, the photo section shows that same layout: every piece, numbered. */
let _layoutMode = false;
let _layoutView = null;
let _photoLayout = null;
/** The piece shown in the caption; kept when the 3D room clears its selection. */
let _photoSel = null;
/** The 2D results, to return to when the layout goes away. */
let _stagedArgs = null;
/** Drag mode on the photo in layout mode: "off" | "move" | "rotate". */
let _layoutDrag = "off";
/** Removes every layout-mode listener at once (stage pointer, mode buttons). */
let _layoutAbort = null;
/** Turn per click of Rotate left / right, degrees. */
const LAYOUT_TURN_STEP_DEG = 15;
/** Drag-to-turn: degrees per pixel dragged, and the angle it snaps to. */
const LAYOUT_TURN_PER_PX = 0.6;
const LAYOUT_TURN_SNAP_DEG = 5;

function _renderStagedFromArgs() {
  const a = _stagedArgs;
  if (!a) return;
  _renderStagedPreviews(
    a.recommendations,
    a.originalRoomUrl,
    a.previewSrc,
    a.cameraPose,
    a.placementCtx,
  );
  _bindFloorDebugToggle(a.floorDebugUrl);
  _applyOcclusionLayer(a.occlusionUrl);
}

function _onLayout(view) {
  if (!view) {
    _exitLayoutMode();
    return;
  }
  if (!_layoutMode && !_enterLayoutMode(view)) return;
  _layoutView = view;
  if (view.selectedId) _photoSel = view.selectedId;
  if (!view.state.placements.some((p) => p.placement_id === _photoSel)) {
    _photoSel = view.state.placements[0]?.placement_id ?? null;
  }
  _drawLayoutPhoto();
}

function _enterLayoutMode(view) {
  const section = document.getElementById("staged-section");
  const hero = document.getElementById("staged-hero");
  const stageEl = document.getElementById("staged-stage");
  const roomImg = document.getElementById("staged-room-img");
  if (!section || !hero || !stageEl || !roomImg) return false;
  if (!roomProjector(view.camera, view.vanishingPoint)) return false;

  // The single-piece preview steps aside: its pose is the scan's own, not
  // the 3D room's, so the two would disagree about where things stand.
  _showToken += 1;
  _placementCtl?.destroy();
  _placementCtl = null;
  _model3dCtl?.destroy();
  _model3dCtl = null;
  _setPlacementAvailable(false);
  const occl = document.getElementById("staged-occlusion");
  if (occl) occl.hidden = true;
  for (const id of ["staged-fit-chip", "staged-size-note"]) {
    const el = document.getElementById(id);
    if (el) el.hidden = true;
  }

  _layoutMode = true;
  section.classList.remove("hidden");
  hero.classList.remove("hidden");
  // The photo the room's camera was solved on (same size and orientation).
  const a = _stagedArgs || {};
  const fit = () => {
    fitStageToImage(stageEl, roomImg);
    _photoLayout?.relayout();
  };
  roomImg.onload = fit;
  roomImg.alt = "Your room";
  const srcs = [_processedUrl(a.originalRoomUrl), a.previewSrc];
  roomImg.dataset.roomSrc = srcs.find(Boolean) || "";
  _setImg(roomImg, srcs);
  if (roomImg.complete && roomImg.naturalWidth) fit();

  _photoLayout = createPhotoLayout({
    stageEl,
    onPick: (id) => _pickPhotoPiece(id),
    onStatus: () => _drawLayoutPhoto(),
  });
  _bindFloorDebugToggle(a.floorDebugUrl);
  _bindToolbarButtons();
  _bindStagedCartButton();
  _bindStageResize();
  _bindLayoutInteractions(stageEl);
  return true;
}

function _exitLayoutMode({ rerender = true } = {}) {
  if (!_layoutMode) return;
  _layoutMode = false;
  _layoutView = null;
  _photoSel = null;
  _setLayoutDrag("off");
  _layoutAbort?.abort();
  _layoutAbort = null;
  const auto = document.getElementById("staged-auto");
  if (auto) auto.hidden = true;
  _photoLayout?.destroy();
  _photoLayout = null;
  const hint = document.getElementById("staged-mode-hint");
  if (hint) hint.hidden = true;
  const cartBtn = document.getElementById("staged-add-cart");
  if (cartBtn) cartBtn.hidden = false;
  if (rerender) _renderStagedFromArgs();
}

function _pickPhotoPiece(id) {
  _photoSel = id;
  _layoutView?.actions.select(id);
  _drawLayoutPhoto();
}

function _layoutToolbar(id) {
  const view = _layoutView;
  if (!view || !_photoSel) return;
  if (id === "staged-reset") {
    const res = view.actions.resetPiece(_photoSel);
    if (!res.ok)
      toast(
        res.reason || "It cannot go back to its suggested spot right now.",
        "info",
        3000,
      );
    return;
  }
  const p = view.state.placements.find((q) => q.placement_id === _photoSel);
  if (!p) return;
  const turn =
    id === "staged-rot-left" ? -LAYOUT_TURN_STEP_DEG : LAYOUT_TURN_STEP_DEG;
  const at = { x: p.x, z: p.z, rotation_deg: p.rotation_deg + turn };
  const check = view.actions.checkMove(p.placement_id, at);
  if (!check.ok) {
    toast(
      `No room to turn it here. ${check.reason || ""}`.trim(),
      "info",
      3000,
    );
    return;
  }
  view.actions.moveTo(p.placement_id, at);
}

const LAYOUT_HINTS = {
  off: "Select a number or a picture to see that piece. Use Move or Rotate 360° to arrange it here, or Auto-arrange for a fresh suggestion.",
  move: "Drag any piece anywhere on the floor. Its outline turns red where it would hit a wall, another piece or a door's swing, and it goes back if you let go there.",
  rotate:
    "Drag left or right to turn the selected piece to any angle (or pick another piece first).",
};

/** Move / Rotate 360° on the photo, for the shared layout. */
function _setLayoutDrag(mode) {
  _layoutDrag = mode;
  const stageEl = document.getElementById("staged-stage");
  for (const [name, id] of [
    ["rotate", "staged-mode-rotate"],
    ["move", "staged-mode-move"],
  ]) {
    const btn = document.getElementById(id);
    if (!btn) continue;
    btn.setAttribute("aria-pressed", String(mode === name));
    btn.classList.toggle("is-active", mode === name);
  }
  if (stageEl) {
    stageEl.classList.toggle("is-placing", mode !== "off");
    stageEl.classList.remove("is-dragging");
    if (mode === "off") delete stageEl.dataset.placeMode;
    else stageEl.dataset.placeMode = mode;
  }
  const hint = document.getElementById("staged-mode-hint");
  if (hint && _layoutMode) {
    hint.textContent = LAYOUT_HINTS[mode];
    hint.hidden = !_layoutView?.state.placements.length;
  }
}

/** Drag on the photo to move or turn a piece. */
function _bindLayoutInteractions(stageEl) {
  _layoutAbort?.abort();
  _layoutAbort = new AbortController();
  const { signal } = _layoutAbort;

  for (const [name, id] of [
    ["rotate", "staged-mode-rotate"],
    ["move", "staged-mode-move"],
  ]) {
    const btn = document.getElementById(id);
    if (!btn) continue;
    btn.hidden = false;
    btn.addEventListener(
      "click",
      (e) => {
        e.preventDefault();
        e.stopPropagation();
        if (_layoutMode) _setLayoutDrag(_layoutDrag === name ? "off" : name);
      },
      { signal },
    );
  }
  const auto = document.getElementById("staged-auto");
  if (auto) {
    auto.hidden = false;
    auto.addEventListener(
      "click",
      async (e) => {
        e.preventDefault();
        if (!_layoutView || auto.disabled) return;
        auto.disabled = true;
        auto.textContent = "Arranging…";
        try {
          const res = await _layoutView.actions.autoArrange();
          if (res)
            toastSuccess(
              `Arranged ${(res.placements || []).length} pieces in your empty spaces.`,
            );
        } catch (err) {
          toastError(err.message || "Could not arrange the room.");
        } finally {
          auto.disabled = false;
          auto.textContent = "Auto-arrange";
        }
      },
      { signal },
    );
  }

  let drag = null;
  stageEl.addEventListener(
    "pointerdown",
    (e) => {
      const view = _layoutView;
      if (
        !_layoutMode ||
        _layoutDrag === "off" ||
        !view ||
        !_photoLayout ||
        e.button > 0
      )
        return;
      // A numbered marker is for choosing a piece: capturing the pointer here
      // would swallow its click.
      if (e.target.closest?.(".staged-mark")) return;
      const px = _photoLayout.pixelAt(e);
      const hitId = _photoLayout.hit(px);
      const id = hitId ?? (_layoutDrag === "rotate" ? _photoSel : null);
      const p = view.state.placements.find((q) => q.placement_id === id);
      if (!p) return;
      const stand = _photoLayout.standPixel(p);
      if (!px || !stand) return;
      e.preventDefault();
      if (id !== _photoSel) _pickPhotoPiece(id);
      drag = {
        id,
        x0: e.clientX,
        grab: [px[0] - stand[0], px[1] - stand[1]],
        start: { x: p.x, z: p.z, rotation_deg: p.rotation_deg },
        at: { x: p.x, z: p.z, rotation_deg: p.rotation_deg },
        ok: true,
        reason: "",
        moved: false,
      };
      stageEl.setPointerCapture?.(e.pointerId);
      stageEl.classList.add("is-dragging");
    },
    { signal },
  );

  stageEl.addEventListener(
    "pointermove",
    (e) => {
      if (!drag || !_layoutView || !_photoLayout) return;
      let at;
      if (_layoutDrag === "move") {
        const px = _photoLayout.pixelAt(e);
        const floor =
          px &&
          _photoLayout.floorAt([px[0] - drag.grab[0], px[1] - drag.grab[1]]);
        if (!floor) return;
        at = { ...drag.at, x: floor.x, z: floor.z };
      } else {
        const raw =
          drag.start.rotation_deg + (e.clientX - drag.x0) * LAYOUT_TURN_PER_PX;
        at = {
          ...drag.at,
          rotation_deg:
            Math.round(raw / LAYOUT_TURN_SNAP_DEG) * LAYOUT_TURN_SNAP_DEG,
        };
      }
      const check = _layoutView.actions.checkMove(drag.id, at);
      drag = {
        ...drag,
        at,
        ok: check.ok,
        reason: check.reason || "",
        moved: true,
      };
      _photoLayout.preview(drag.id, at, check.ok);
    },
    { signal },
  );

  const end = (e) => {
    if (!drag) return;
    const d = drag;
    drag = null;
    stageEl.releasePointerCapture?.(e.pointerId);
    stageEl.classList.remove("is-dragging");
    _photoLayout?.clearPreview();
    if (!d.moved || !_layoutView) return;
    if (!d.ok) {
      toast(d.reason || "It does not fit there.", "info", 3000);
      return;
    }
    _layoutView.actions.moveTo(d.id, d.at);
  };
  stageEl.addEventListener("pointerup", end, { signal });
  stageEl.addEventListener("pointercancel", end, { signal });
}

/** Room-layout piece as the store's product shape (cart, feedback). */
function _layoutProduct(p) {
  return {
    id: p.product_id,
    name: p.name,
    category: p.category,
    subcategory: p.subcategory,
    price: p.price,
    image_url: p.image_url,
    width_cm: Math.round(p.width_m * 100),
    depth_cm: Math.round(p.depth_m * 100),
    height_cm: Math.round(p.height_m * 100),
  };
}

function _drawLayoutPhoto() {
  const view = _layoutView;
  if (!_layoutMode || !view || !_photoLayout) return;
  _photoLayout.update({ ...view, selectedId: _photoSel });

  const placements = view.state.placements;
  const zones = view.state.zones;
  const describe = (p) =>
    _photoLayout.describe(p) || { visible: false, shownAs: "box" };
  const offPhoto = placements.filter((p) => !describe(p).visible).length;
  const filled = new Set(placements.map((p) => p.zone_id)).size;

  const caption = document.getElementById("staged-caption");
  if (caption) {
    caption.textContent = placements.length
      ? `${placements.length} suggested piece${placements.length === 1 ? "" : "s"} across ${filled} empty space${filled === 1 ? "" : "s"}, ` +
        "standing where the 3D room below places them (positions approximate)." +
        (offPhoto
          ? ` ${offPhoto} ${offPhoto === 1 ? "is" : "are"} outside the photo's frame and listed below.`
          : "")
      : "Nothing in the catalogue fits the empty spaces in this room with your budget and colour.";
  }
  const hint = document.getElementById("staged-mode-hint");
  if (hint) {
    hint.hidden = !placements.length;
    hint.textContent = LAYOUT_HINTS[_layoutDrag];
  }

  // Thumbnails, grouped by empty space, numbered as on the photo.
  const thumbs = document.getElementById("staged-thumbs");
  if (thumbs) {
    const number = new Map(placements.map((p, i) => [p.placement_id, i + 1]));
    // Pieces moved by hand outside every detected space come last.
    const known = new Set(zones.map((z) => z.id));
    const loose = placements.filter((p) => !known.has(p.zone_id));
    const sections = loose.length
      ? [...zones, { id: null, elsewhere: true }]
      : zones;
    thumbs.innerHTML = sections
      .map((z, i) => {
        const items = z.elsewhere
          ? loose
          : placements.filter((p) => p.zone_id === z.id);
        const head = z.elsewhere
          ? `<p class="staged-zgroup__head"><strong>Elsewhere in your room</strong> · placed by you · ${items.length} item${items.length === 1 ? "" : "s"}</p>`
          : `<p class="staged-zgroup__head"><strong>Empty Space ${i + 1}</strong> · ${_esc(z.id)} · ` +
            `${items.length} item${items.length === 1 ? "" : "s"}${z.source === "assumed" ? " · outside your photo" : ""}</p>`;
        if (!items.length) {
          return `<div class="staged-zgroup is-empty">${head}<p class="staged-zgroup__none">${_esc(
            view.zoneReasons[z.id] || "No suitable furniture fits this space.",
          )}</p></div>`;
        }
        return `<div class="staged-zgroup">${head}<div class="staged-zgroup__items">${items
          .map((p) => {
            const d = describe(p);
            const flag = view.conflicts.has(p.placement_id)
              ? "Does not fit"
              : !d.visible
                ? "Outside photo"
                : d.shownAs === "box"
                  ? "Size box"
                  : "";
            return `<button type="button" class="staged-thumb staged-thumb--layout${p.placement_id === _photoSel ? " is-active" : ""}"
                  data-pid="${_esc(p.placement_id)}" aria-label="${_esc(`${number.get(p.placement_id)}. ${p.name}`)}" title="${_esc(p.name)}">
            <img alt="" />
            <span class="staged-thumb__n">${number.get(p.placement_id)}</span>
            ${flag ? `<span class="staged-thumb__flag">${flag}</span>` : ""}
          </button>`;
          })
          .join("")}</div></div>`;
      })
      .join("");
    thumbs.querySelectorAll("[data-pid]").forEach((btn) => {
      const p = placements.find((q) => q.placement_id === btn.dataset.pid);
      _setImg(btn.querySelector("img"), [_catalogUrl(p)]);
      btn.addEventListener("click", () => _pickPhotoPiece(p.placement_id));
    });
  }

  // The selected piece's details, cart button and feedback.
  const p = placements.find((q) => q.placement_id === _photoSel);
  const title = document.getElementById("staged-hero-title");
  const dims = document.getElementById("staged-hero-dims");
  const fitEl = document.getElementById("staged-hero-fit");
  const price = document.getElementById("staged-hero-price");
  const cartBtn = document.getElementById("staged-add-cart");
  const fbSlot = document.getElementById("staged-feedback");
  if (cartBtn) cartBtn.hidden = !p;
  if (!p) {
    if (title) title.textContent = "";
    if (dims) dims.textContent = "";
    if (price) price.textContent = "";
    if (fitEl) fitEl.hidden = true;
    if (fbSlot) fbSlot.innerHTML = "";
    _stagedProduct = null;
    return;
  }
  const zi = zones.findIndex((z) => z.id === p.zone_id);
  const type = String(p.subcategory || "").replace(/_/g, " ");
  if (title) title.textContent = p.name;
  if (dims) {
    dims.textContent =
      `${Math.round(p.width_m * 100)} × ${Math.round(p.depth_m * 100)} × ${Math.round(p.height_m * 100)} cm` +
      (p.dims_source === "estimated" ? " (size estimated)" : "") +
      (type ? ` · ${type.replace(/^./, (c) => c.toUpperCase())}` : "") +
      (zi >= 0
        ? ` · Empty Space ${zi + 1} (${p.zone_id})`
        : " · Placed by you outside the detected empty spaces");
  }
  if (fitEl) {
    const d = describe(p);
    const conflict = view.conflicts.get(p.placement_id);
    const where = !d.visible
      ? " Its spot is outside the photo's frame: see it in the 3D room below."
      : zi < 0
        ? " Make sure that patch of floor is clear: it was not detected as empty."
        : d.shownAs === "box"
          ? " Its 3D model is unavailable, so its size is shown as a box."
          : "";
    fitEl.hidden = false;
    fitEl.dataset.kind = conflict ? "too-large" : "fits";
    fitEl.textContent =
      (conflict ? `Does not fit: ${conflict}` : "Fits this space") + where;
  }
  if (price)
    price.textContent = `Rs. ${Number(p.price || 0).toLocaleString("en-PK")}`;
  const product = _layoutProduct(p);
  if (_stagedProduct?.id !== product.id && fbSlot) {
    fbSlot.innerHTML = feedbackBarHTML(product.id);
    syncFeedbackBars(fbSlot);
  }
  _stagedProduct = product;
  _syncStagedCartButton(product);
}

// ── What the scan measured ─────────────────────────────────────────────────
/** Floor, free space, light and palette, in one strip above the results. */
function _renderRoomReadout(scene) {
  const el = document.getElementById("room-readout");
  if (!el) return;
  const fs = scene.free_space;
  const rs = scene.room_style;
  if (!fs && !rs) {
    el.classList.add("hidden");
    return;
  }

  // In the unit the shopper typed their room in, like the rest of the page.
  const feet = _sizeUnit() === "ft";
  const m2 = (v) =>
    feet
      ? `${Math.round(Number(v) * 10.7639)} sq ft`
      : `${Number(v).toFixed(1)} m²`;
  const len = (m) =>
    feet ? `${(m * 3.28084).toFixed(1)}` : `${(m * 100).toFixed(0)}`;
  const tiles = [];

  if (fs) {
    if (fs.floor_area_m2 > 0) {
      tiles.push([
        "Floor visible",
        m2(fs.floor_area_m2),
        "at least, floor under furniture is hidden",
      ]);
      tiles.push([
        "Free",
        m2(fs.total_area_m2),
        `${Math.round(fs.free_pct)}% of the floor`,
      ]);
      tiles.push([
        "Occupied",
        m2(fs.occupied_area_m2),
        "furniture and walkways",
      ]);
    } else {
      tiles.push([
        "Free floor",
        m2(fs.total_area_m2),
        "open floor you can place on",
      ]);
    }
    tiles.push([
      "Largest piece that fits",
      `${len(fs.max_width_m)} × ${len(fs.max_depth_m)} ${feet ? "ft" : "cm"}`,
      "biggest clear rectangle",
    ]);
  }

  if (rs) {
    const lum = rs.luminance;
    const light = lum < 0.4 ? "Dim" : lum > 0.68 ? "Bright" : "Balanced";
    const tone =
      rs.warmth > 0.08 ? "warm" : rs.warmth < -0.08 ? "cool" : "neutral";
    tiles.push([
      "Room light",
      `${light}, ${tone}`,
      `${Math.round(lum * 100)}% brightness`,
    ]);
  }

  const swatches = (rs?.palette || [])
    .map(
      (c) =>
        `<span class="room-readout__swatch" style="background:rgb(${c.join(",")})" title="rgb(${c.join(", ")})"></span>`,
    )
    .join("");

  const scale = fs
    ? fs.scale_source === "marker"
      ? "Measured from your ArUco marker."
      : "Estimated without a marker: place one in the photo for exact measurements."
    : "";

  el.innerHTML = `
    <div class="room-readout__grid">
      ${tiles
        .map(
          ([label, value, note]) => `
        <div class="room-readout__tile">
          <span class="room-readout__label">${_esc(label)}</span>
          <strong class="room-readout__value">${_esc(value)}</strong>
          <span class="room-readout__note">${_esc(note)}</span>
        </div>`,
        )
        .join("")}
      ${
        swatches
          ? `
        <div class="room-readout__tile">
          <span class="room-readout__label">Room colours</span>
          <span class="room-readout__swatches">${swatches}</span>
          <span class="room-readout__note">furniture is matched to these</span>
        </div>`
          : ""
      }
    </div>
    ${scale ? `<p class="room-readout__scale">${_esc(scale)}</p>` : ""}`;
  el.classList.remove("hidden");
}

// ── Recommended furniture (CLIP visual matching) ────────────────────────────
function _renderRecommendations(
  recommendations,
  filters = {},
  styleFilter = {},
) {
  const section = document.getElementById("recommendations-section");
  const grid = document.getElementById("recommendations-grid");
  if (!section || !grid) return;

  if (!recommendations.length) {
    const clashed =
      (styleFilter.removed_lighting || 0) + (styleFilter.removed_colour || 0);
    const tooBig = styleFilter.removed_size || 0;
    const noStock = styleFilter.out_of_stock || 0;
    const tooBigForRoom = styleFilter.removed_room_size || 0;
    if (tooBigForRoom && filters.roomM && !noStock) {
      section.classList.remove("hidden");
      grid.innerHTML = `
        <div class="recs-empty">
          <p class="recs-empty__title">${_esc(_emptyReason(filters, styleFilter))}</p>
          <p class="recs-empty__hint">${tooBigForRoom} matching piece${tooBigForRoom === 1 ? " is" : "s are"} longer than your room or taller than its ceiling. Check the measurements, or try a smaller furniture type.</p>
        </div>`;
      return;
    }
    if (!clashed && !tooBig && noStock) {
      section.classList.remove("hidden");
      grid.innerHTML = `
        <div class="recs-empty">
          <p class="recs-empty__title">${_esc(_emptyReason(filters, styleFilter))}</p>
          <p class="recs-empty__hint">Your room was analysed successfully. These pieces exist in the catalogue but have no units available, so they cannot be recommended. Try another furniture type or check back soon.</p>
        </div>`;
      return;
    }
    if (!clashed && tooBig) {
      section.classList.remove("hidden");
      grid.innerHTML = `
        <div class="recs-empty">
          <p class="recs-empty__title">Nothing in stock fits the empty floor in this photo.</p>
          <p class="recs-empty__hint">${tooBig} piece${tooBig === 1 ? " was" : "s were"} too large for the free space, which would have covered furniture already in the room. Try another furniture type or a photo showing more open floor.</p>
        </div>`;
      return;
    }
    const title = clashed
      ? "Nothing in stock suits this room's colours and lighting."
      : _noMatchMessage(filters);
    const hint = clashed
      ? `${clashed} piece${clashed === 1 ? " was" : "s were"} left out because ${
          styleFilter.removed_lighting
            ? "dark furniture would disappear in this light"
            : "their colours clash with the room"
        }. Try a brighter photo, or pick a specific colour.`
      : "Your room was analysed successfully — only the catalogue came up short.";
    section.classList.remove("hidden");
    grid.innerHTML = `
      <div class="recs-empty">
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.4" aria-hidden="true">
          <circle cx="11" cy="11" r="8"/><path d="m21 21-4.35-4.35"/>
        </svg>
        <p class="recs-empty__title">${_esc(title)}</p>
        <p class="recs-empty__hint">${_esc(hint)}</p>
      </div>`;
    return;
  }

  section.classList.remove("hidden");
  grid.innerHTML = recommendations
    .map((p) =>
      productCard(p, { depth: "pages", reveal: false, showReasons: true }),
    )
    .join("");
  initCartButtons(grid);
  const byId = new Map(recommendations.map((p) => [String(p.id), p]));
  grid.querySelectorAll(".product-card[data-id]").forEach((card) => {
    const fit = _fitLabel(byId.get(card.dataset.id));
    if (fit && fit.kind !== "fits") {
      card
        .querySelector(".product-card__img-wrap")
        ?.insertAdjacentHTML(
          "beforeend",
          `<span class="product-card__fit" data-kind="${fit.kind}" title="${_esc(fit.detail)}">${_esc(fit.short)}</span>`,
        );
    }
    card.insertAdjacentHTML("beforeend", feedbackBarHTML(card.dataset.id));
  });
  syncFeedbackBars(grid);
}

// ── Scroll animations for result cards ─────────────────────────────────────
function _initScrollAnimations(root) {
  const cards = root.querySelectorAll(
    ".result-card, .result-images-grid > div",
  );
  cards.forEach((card, i) => {
    card.style.opacity = "0";
    card.style.transform = "translateY(24px)";
    card.style.transition = `opacity 0.5s ease ${i * 0.1}s, transform 0.5s ease ${i * 0.1}s`;
  });
  const obs = new IntersectionObserver(
    (entries) => {
      entries.forEach((e) => {
        if (e.isIntersecting) {
          e.target.style.opacity = "1";
          e.target.style.transform = "translateY(0)";
          obs.unobserve(e.target);
        }
      });
    },
    { threshold: 0.08 },
  );
  cards.forEach((card) => obs.observe(card));
}

// ── Upload area HTML ───────────────────────────────────────────────────────
function _uploadAreaHTML() {
  return `
    <div id="drop-zone" class="dropzone" tabindex="0" role="group" aria-label="Upload a room photo"
         aria-describedby="upload-msg">
      <input id="room-image" type="file" accept=".jpg,.jpeg,.png,image/jpeg,image/png" hidden />
      <div class="dropzone__prompt">
        <svg class="dropzone__icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" aria-hidden="true">
          <rect x="3" y="3" width="18" height="18" rx="3"/><circle cx="8.5" cy="9" r="1.5"/><path d="m21 15-5-5L5 21"/>
        </svg>
        <p class="dropzone__label">Drag and drop your room photo here</p>
        <p class="dropzone__or">or</p>
        <button type="button" id="browse-btn" class="btn btn--dark">Browse files</button>
        <p class="dropzone__hint">JPG, JPEG or PNG · Max 10 MB</p>
      </div>
      <figure class="dropzone__preview">
        <img id="preview-image" class="preview-image" alt="" />
        <figcaption class="dropzone__file">
          <span id="file-meta" class="dropzone__meta"></span>
          <span class="dropzone__actions">
            <button type="button" id="replace-btn" class="btn btn--outline btn--sm">Replace</button>
            <button type="button" id="remove-btn" class="btn btn--outline btn--sm">Remove</button>
          </span>
        </figcaption>
      </figure>
    </div>
    <div id="upload-msg" class="upload-msg" aria-live="polite"></div>`;
}

function _tipsHTML() {
  const tips = [
    "Stand at one end of the room and face the opposite wall.",
    "Keep as much of the floor in view as you can.",
    "Use daylight or bright, even lighting.",
    "Hold the phone level, at about chest height.",
  ];
  return `
    <div class="tips-card">
      <h3>For the best results</h3>
      <ul>${tips.map((t) => `<li>${t}</li>`).join("")}</ul>
    </div>`;
}

/** Why `file` cannot be used, or "" when it is acceptable. */
function _fileProblem(file) {
  const name = String(file.name || "").toLowerCase();
  const ext = name.includes(".") ? name.slice(name.lastIndexOf(".")) : "";
  // Some systems leave the type empty; the extension decides then.
  const typeOk = file.type ? ALLOWED_TYPES.includes(file.type) : true;
  if (!ALLOWED_EXTENSIONS.includes(ext) || !typeOk) {
    return `"${file.name}" is not a supported format. Please upload a JPG, JPEG or PNG photo.`;
  }
  if (file.size === 0)
    return `"${file.name}" is empty. Please choose another photo.`;
  if (file.size > MAX_BYTES) {
    return `"${file.name}" is ${_formatBytes(file.size)}. The maximum size is 10 MB.`;
  }
  return "";
}

/** Resolves true when the browser can actually decode the image. */
function _decodes(url) {
  return new Promise((resolve) => {
    const img = new Image();
    img.onload = () => resolve(img.naturalWidth > 0 && img.naturalHeight > 0);
    img.onerror = () => resolve(false);
    img.src = url;
  });
}

function _formatBytes(n) {
  return n >= 1024 * 1024
    ? `${(n / (1024 * 1024)).toFixed(1)} MB`
    : `${Math.max(1, Math.round(n / 1024))} KB`;
}

function _fileMsg(html, type) {
  const slot = document.getElementById("upload-msg");
  if (!slot) return;
  slot.innerHTML = html
    ? `<div class="validation-message ${type}"><span>${html}</span></div>`
    : "";
}

// ── Helpers ────────────────────────────────────────────────────────────────
function _showMsg(html, type = "error") {
  const slot = document.getElementById("msg-slot");
  if (!slot) return;
  slot.innerHTML = `<div class="validation-message ${type}"><span>${html}</span></div>`;
}

function _setLoading(on, btn) {
  btn.disabled = on;
  btn.innerHTML = on
    ? `<span class="btn__spinner"></span> Analysing…`
    : `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true"><circle cx="11" cy="11" r="8"/><path d="m21 21-4.35-4.35"/></svg> Analyse my room`;
}

function _esc(s) {
  const d = document.createElement("div");
  d.textContent = String(s ?? "");
  return d.innerHTML;
}
