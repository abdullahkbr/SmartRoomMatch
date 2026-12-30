/** photoLayout.js — the room layout drawn over the shopper's photo. */

import { bindLayoutModels } from "./model3dStage.js?v=11";
import {
  floorGrid,
  floorPoint,
  orbitFor,
  placementInPhoto,
  roomProjector,
  zoneInPhoto,
} from "../utils/photoProjection.js?v=3";

const SVG_NS = "http://www.w3.org/2000/svg";
const FT = 0.3048;

export function createPhotoLayout({ stageEl, onPick, onStatus }) {
  const floor = document.createElementNS(SVG_NS, "svg");
  floor.setAttribute("class", "staged-overlay staged-overlay--floor");
  floor.setAttribute("aria-hidden", "true");
  floor.setAttribute("preserveAspectRatio", "none");
  const marks = document.createElement("div");
  marks.className = "staged-marks";
  const boxes = document.createElementNS(SVG_NS, "svg");
  boxes.setAttribute("class", "staged-overlay staged-overlay--boxes");
  boxes.setAttribute("aria-hidden", "true");
  boxes.setAttribute("preserveAspectRatio", "none");
  stageEl.append(floor, boxes, marks);

  const status = new Map(); // key -> "model" | "box"
  const models = bindLayoutModels({
    stageEl,
    onStatus: (key, s) => {
      status.set(key, s);
      onStatus?.();
    },
  });
  let grid = false;
  let last = null; // { view, proj }
  /** A piece being dragged: drawn at `at` without touching the layout. */
  let preview = null; // { id, at: {x, z, rotation_deg}, ok }

  marks.addEventListener("click", (e) => {
    const btn = e.target.closest("[data-pick]");
    if (btn) onPick?.(btn.dataset.pick);
  });

  const key = (p) => `${p.placement_id}:${p.product_id}`;

  /** Placements in display order (a dragged one at its preview spot), with where each stands on the photo. */
  function layout(view, proj) {
    return view.state.placements.map((p0, i) => {
      const p = preview?.id === p0.placement_id ? { ...p0, ...preview.at } : p0;
      return { p, n: i + 1, at: placementInPhoto(proj, p) };
    });
  }

  function draw() {
    if (!last) return;
    const { view, proj } = last;
    const items = layout(view, proj);
    const vb = `0 0 ${proj.width} ${proj.height}`;
    floor.setAttribute("viewBox", vb);
    boxes.setAttribute("viewBox", vb);

    // Floor layer: grid and zones only while the grid is on; the selected
    // piece's footprint always, so the selection is visible on the photo.
    const parts = [];
    if (grid) {
      const step = view.unit === "ft" ? FT : 0.5;
      const { lines, outline } = floorGrid(proj, view.state.room, step);
      parts.push(
        `<g class="staged-grid">${lines
          .map(
            ([a, b]) =>
              `<line x1="${a[0]}" y1="${a[1]}" x2="${b[0]}" y2="${b[1]}" />`,
          )
          .join("")}</g>`,
      );
      if (outline)
        parts.push(
          `<polygon class="staged-grid__room" points="${pts(outline)}" />`,
        );
      view.state.zones.forEach((z) => {
        const poly = zoneInPhoto(proj, z);
        if (poly) {
          parts.push(
            `<polygon class="staged-zone${z.source === "assumed" ? " is-assumed" : ""}" points="${pts(poly)}" />`,
          );
        }
      });
    }
    const sel = items.find(
      (it) => it.p.placement_id === (preview?.id ?? view.selectedId),
    );
    if (sel?.at.base) {
      const bad = preview
        ? !preview.ok
        : view.conflicts.has(sel.p.placement_id);
      // A white halo under the outline keeps it readable on dark floors.
      parts.push(
        `<polygon class="staged-foot__halo" points="${pts(sel.at.base)}" />`,
      );
      parts.push(
        `<polygon class="staged-foot${bad ? " is-bad" : ""}${preview ? " is-dragging" : ""}" points="${pts(sel.at.base)}" />`,
      );
      // The edge it faces, so a turn reads at a glance.
      parts.push(
        `<line class="staged-foot__front" x1="${sel.at.base[0][0]}" y1="${sel.at.base[0][1]}" x2="${sel.at.base[1][0]}" y2="${sel.at.base[1][1]}" />`,
      );
    }
    floor.innerHTML = parts.join("");

    // Pieces with no model are shown as their catalogue box, as in 3D.
    boxes.innerHTML = items
      .filter(
        (it) =>
          it.at.visible &&
          it.at.base &&
          it.at.top &&
          pieceStatus(it.p) === "box",
      )
      .map(({ p, at }) => {
        const b = at.base,
          t = at.top;
        const edges = [0, 1, 2, 3]
          .map((i) => `M${b[i][0]} ${b[i][1]}L${t[i][0]} ${t[i][1]}`)
          .join("");
        return `<path class="staged-box${p.placement_id === view.selectedId ? " is-selected" : ""}"
          d="${ring(b)} ${ring(t)} ${edges}" />`;
      })
      .join("");

    // Markers, and zone names while the grid is on.
    const pct = ([u, v]) =>
      `left:${((u / proj.width) * 100).toFixed(3)}%;top:${((v / proj.height) * 100).toFixed(3)}%`;
    const html = items
      .filter(
        (it) => it.at.visible && it.at.label && proj.inFrame(it.at.label, 4),
      )
      .map(
        ({ p, n, at }) => `
        <button type="button" class="staged-mark${p.placement_id === view.selectedId ? " is-active" : ""}${view.conflicts.has(p.placement_id) ? " is-bad" : ""}"
                style="${pct(at.label)}" data-pick="${esc(p.placement_id)}"
                aria-label="${esc(`${n}. ${p.name}`)}" title="${esc(p.name)}">${n}</button>`,
      );
    if (grid) {
      view.state.zones.forEach((z) => {
        const poly = zoneInPhoto(proj, z);
        if (!poly) return;
        const c = [
          poly.reduce((s, q) => s + q[0], 0) / 4,
          poly.reduce((s, q) => s + q[1], 0) / 4,
        ];
        if (proj.inFrame(c))
          html.push(
            `<span class="staged-zone-tag" style="${pct(c)}">${esc(z.id)}</span>`,
          );
      });
    }
    marks.innerHTML = html.join("");

    // Models: visible pieces with a model file, farthest first.
    const shown = items
      .filter((it) => it.at.visible && it.p.model_url)
      .sort((a, b) => b.at.depth - a.at.depth);
    models.sync(
      shown
        .map((it, order) => {
          const o = orbitFor(proj, it.p);
          return (
            o && {
              key: key(it.p),
              modelUrl: it.p.model_url,
              name: it.p.name,
              order,
              size: { w: it.p.width_m, h: it.p.height_m, d: it.p.depth_m },
              vfovDeg: proj.vfovDeg,
              ...o,
            }
          );
        })
        .filter(Boolean),
    );
  }

  function pieceStatus(p) {
    if (!p.model_url) return "box";
    return status.get(key(p)) ?? "loading";
  }

  return {
    /** Draw `view` (scanRoom3d layoutView). False when it cannot be projected. */
    update(view) {
      const proj = view && roomProjector(view.camera, view.vanishingPoint);
      if (!proj) return false;
      last = { view, proj };
      draw();
      return true;
    },
    /** Per piece: is it on the photo, and is it shown as a model or a box? */
    describe(p) {
      if (!last) return null;
      const at = placementInPhoto(last.proj, p);
      return { visible: at.visible, shownAs: pieceStatus(p) };
    },
    setGrid(on) {
      grid = Boolean(on);
      draw();
    },
    /** Draw piece `id` at `at` ({x, z, rotation_deg}); `ok` colours its footprint. */
    preview(id, at, ok) {
      preview = { id, at, ok };
      draw();
    },
    clearPreview() {
      if (preview) {
        preview = null;
        draw();
      }
    },
    /** The pointer as a photo pixel [u, v]. */
    pixelAt(evt) {
      if (!last) return null;
      const r = stageEl.getBoundingClientRect();
      if (!(r.width > 0) || !(r.height > 0)) return null;
      return [
        ((evt.clientX - r.left) / r.width) * last.proj.width,
        ((evt.clientY - r.top) / r.height) * last.proj.height,
      ];
    },
    /** Where a piece stands on the photo (its floor centre), as a pixel, or null. */
    standPixel(p) {
      return last ? last.proj.project(p.x, 0, p.z) : null;
    },
    /** The floor point (room metres) under a photo pixel, or null above the horizon. */
    floorAt(px) {
      return last && px ? floorPoint(last.proj, px[0], px[1]) : null;
    },
    /** The piece drawn under a photo pixel, nearest the camera first: its projected box. */
    hit(px) {
      if (!last || !px) return null;
      const [u, v] = px;
      const slack = last.proj.width * 0.01;
      const hits = layout(last.view, last.proj)
        .filter(({ at }) => {
          if (!at.visible || !at.base || !at.top) return false;
          const all = [...at.base, ...at.top];
          const us = all.map((q) => q[0]),
            vs = all.map((q) => q[1]);
          return (
            u >= Math.min(...us) - slack &&
            u <= Math.max(...us) + slack &&
            v >= Math.min(...vs) - slack &&
            v <= Math.max(...vs) + slack
          );
        })
        .sort((a, b) => a.at.depth - b.at.depth);
      return hits[0]?.p.placement_id ?? null;
    },
    get grid() {
      return grid;
    },
    /** Width/height of the photo the camera was solved on. */
    get imageSize() {
      return last ? [last.proj.width, last.proj.height] : null;
    },
    relayout() {
      models.relayout();
    },
    destroy() {
      models.destroy();
      floor.remove();
      boxes.remove();
      marks.remove();
      last = null;
    },
  };
}

/** SVG `points` for a polygon. */
function pts(list) {
  return list.map(([u, v]) => `${u.toFixed(2)},${v.toFixed(2)}`).join(" ");
}

/** A closed SVG path through the points. */
function ring(list) {
  return (
    "M" +
    list.map(([u, v]) => `${u.toFixed(2)} ${v.toFixed(2)}`).join("L") +
    "Z"
  );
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
