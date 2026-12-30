/** zoneRecommendations.js — "what fits this empty space", one zone at a time. */

import { recommendForZones, zonePayload } from "../api/room3dApi.js";
import { formatPrice } from "./layoutEditor.js";
import { fromMetres, trimNumber } from "../utils/roomSize.js?v=1";
import { obstaclePayload } from "../utils/roomObjects.js?v=1";

const SOURCE_LABEL = {
  auto: "seen in your photo",
  assumed: "below the photo, assumed empty",
  manual: "drawn or edited by you",
};

/** Requests are coalesced: zone drags call refresh() many times a second. */
const DEBOUNCE_MS = 250;

export function createZoneRecommendations(root, opts) {
  const {
    uploadId,
    getState,
    getFilter = () => ({}),
    unit = "m",
    thumbUrl,
  } = opts;
  let selected = null;
  let timer = null;
  let request = 0;
  let lastKey = "";
  let result = null;
  let error = "";
  let loading = false;

  root.classList.add("zrec");
  root.addEventListener("click", onClick);

  function zones() {
    return getState()?.zones || [];
  }

  function refresh() {
    const ids = zones().map((z) => z.id);
    if (!ids.includes(selected)) selected = ids[0] ?? null;
    render();
    clearTimeout(timer);
    timer = setTimeout(load, DEBOUNCE_MS);
  }

  async function load() {
    const state = getState();
    if (!state || !state.zones.length) {
      result = null;
      render();
      return;
    }
    const filter = getFilter() || {};
    const body = {
      upload_id: uploadId,
      room: state.room,
      zones: zonePayload(state.zones),
      openings: state.openings || [],
      obstacles: obstaclePayload(state.obstacles),
      category: filter.category || undefined,
      subcategories: filter.subcategories?.length
        ? filter.subcategories
        : undefined,
      max_price: filter.max_price || undefined,
      color: filter.color || undefined,
    };
    const key = JSON.stringify(body);
    if (key === lastKey && result) {
      render();
      return;
    }
    const mine = ++request;
    loading = true;
    error = "";
    render();
    try {
      const res = await recommendForZones(body);
      if (mine !== request) return;
      result = res;
      lastKey = key;
    } catch (err) {
      if (mine !== request) return;
      result = null;
      error = err.message || "Could not check what fits.";
    } finally {
      if (mine === request) {
        loading = false;
        render();
      }
    }
  }

  function select(id) {
    selected = id;
    render();
    opts.onSelectZone?.(id);
  }

  function render() {
    const list = zones();
    if (!list.length) {
      root.innerHTML = `<p class="zrec__empty">No empty spaces yet. Draw one on the floor in zone mode.</p>`;
      return;
    }
    const entry = result?.zones?.find((z) => z.zone_id === selected);
    root.innerHTML = `
      <div class="zrec__tabs" role="tablist" aria-label="Empty spaces">
        ${list
          .map(
            (z, i) => `
          <button type="button" role="tab" class="zrec__tab${z.id === selected ? " is-active" : ""}${z.source === "manual" ? " is-manual" : ""}${z.source === "assumed" ? " is-assumed" : ""}"
                  aria-selected="${z.id === selected}" data-zone="${esc(z.id)}">
            <strong>Empty Space ${i + 1}</strong>
            <small>${esc(size(z.width_m))} × ${esc(size(z.depth_m))}</small>
          </button>`,
          )
          .join("")}
      </div>
      ${zoneDetails(list.find((z) => z.id === selected))}
      ${body(entry)}
      ${result?.note ? `<p class="zrec__note">${esc(result.note)}</p>` : ""}`;
  }

  function zoneDetails(z) {
    if (!z) return "";
    const facts = [
      SOURCE_LABEL[z.source] || "detected",
      z.dims_status === "user_adjusted" ? "size set by you" : "size estimated",
    ];
    if (z.source !== "manual" && Number.isFinite(z.confidence)) {
      facts.push(`photo evidence ${Math.round(z.confidence * 100)}%`);
    }
    if (z.against_wall) facts.push(`against the ${z.against_wall} wall`);
    if (z.near?.length) facts.push(`near a ${z.near.join(" and ")}`);
    const actions = opts.onArrangeZone
      ? `<button type="button" class="btn btn--outline btn--sm" data-arrange="${esc(z.id)}">Arrange this space</button>`
      : "";
    return `<div class="zrec__zone"><p>${esc(facts.join(" · "))}</p>${actions}</div>`;
  }

  function body(entry) {
    if (error) return `<p class="zrec__msg zrec__msg--error">${esc(error)}</p>`;
    if (loading && !entry)
      return `<p class="zrec__msg">Checking what fits…</p>`;
    if (!entry) return "";
    if (!entry.recommendations.length) {
      // Said plainly, so an empty list under a colour choice is not mistaken
      // for "nothing fits": only that colour was searched.
      const colour = (getFilter() || {}).color;
      const note = colour
        ? ` Only ${colour} furniture was searched; choose another colour to see more.`
        : "";
      return `<p class="zrec__msg">${esc((entry.reason || "Nothing in the catalogue fits this space.") + note)}</p>`;
    }
    return `
      <p class="zrec__count">${entry.fitting_count} of ${entry.considered} pieces fit this space. Best matches:</p>
      <ul class="zrec__list">${entry.recommendations
        .map(
          (r) => `
        <li class="zrec__item">
          <img src="${esc(thumbUrl(r))}" alt="" loading="lazy" width="64" height="64" />
          <div class="zrec__info">
            <a href="product-detail.html?id=${encodeURIComponent(r.product_id)}">${esc(r.name)}</a>
            <small>${esc(cm(r.width_cm))} W × ${esc(cm(r.depth_cm))} D × ${esc(cm(r.height_cm))} H
              ${r.size_verified ? "" : `<span class="zrec__badge" title="Typical size for this type, not a manufacturer measurement">size estimated</span>`}</small>
            <small class="zrec__why">${esc(r.fit_reason)}</small>
          </div>
          <div class="zrec__buy">
            <strong>Rs ${esc(formatPrice(r.price))}</strong>
            ${opts.onAddToRoom ? `<button type="button" class="btn btn--outline btn--sm" data-room="${r.product_id}">Place in room</button>` : ""}
            ${opts.onAddToCart ? `<button type="button" class="btn btn--primary btn--sm" data-cart="${r.product_id}">Add to cart</button>` : ""}
          </div>
        </li>`,
        )
        .join("")}
      </ul>`;
  }

  function onClick(evt) {
    const t = evt.target.closest("button");
    if (!t) return;
    if (t.dataset.zone) return select(t.dataset.zone);
    if (t.dataset.arrange) return opts.onArrangeZone?.(t.dataset.arrange);
    const rec = findRec(t.dataset.room || t.dataset.cart);
    if (!rec) return;
    const product = { ...rec, id: rec.product_id };
    if (t.dataset.room) opts.onAddToRoom?.(product, selected);
    else opts.onAddToCart?.(product);
  }

  function findRec(id) {
    if (!id) return null;
    const entry = result?.zones?.find((z) => z.zone_id === selected);
    return (
      entry?.recommendations.find((r) => String(r.product_id) === String(id)) ||
      null
    );
  }

  function size(metres) {
    return unit === "ft"
      ? `${trimNumber(fromMetres(metres, "ft"))} ft`
      : `${metres.toFixed(2)} m`;
  }

  function cm(value) {
    return unit === "ft"
      ? `${trimNumber(value / 30.48)} ft`
      : `${Math.round(value)} cm`;
  }

  return {
    refresh,
    select,
    get selected() {
      return selected;
    },
    destroy() {
      clearTimeout(timer);
      request += 1;
      root.removeEventListener("click", onClick);
      root.innerHTML = "";
    },
  };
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
