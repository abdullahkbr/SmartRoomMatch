/** roomInfoPanel.js — the room's facts beside the 3D view. */

import { footprint } from "../utils/layoutGeometry.js";
import {
  formatArea,
  formatLength,
  overlapArea,
} from "../utils/roomViewMath.js";

const STATUS = {
  auto: ["Usable", "seen in your photo"],
  manual: ["Usable", "set by you"],
  assumed: ["Estimated", "outside your photo, assumed empty"],
};

export function createRoomInfoPanel(root, opts) {
  const { room } = opts;
  let unit = opts.unit || room.input?.unit || "m";
  root.classList.add("rinfo");
  root.addEventListener("click", (e) => {
    if (e.target.closest("[data-rinfo-edit]")) opts.onEdit?.();
    const z = e.target.closest("[data-zone]");
    if (z) opts.onZoneClick?.(z.dataset.zone);
  });

  function render() {
    const state = opts.getState();
    if (!state) return;
    const { width: W, length: L, height: H } = state.room;
    const doors = (room.openings || []).filter((o) => o.type === "door").length;
    const windows = (room.openings || []).filter(
      (o) => o.type === "window",
    ).length;
    const unseen = Object.entries(room.coverage || {})
      .filter(([, v]) => v < 0.15)
      .map(([k]) => SURFACE[k] || k);

    root.innerHTML = `
      <section class="rinfo__card">
        <header><h3>Room dimensions</h3>${opts.onEdit ? `<button type="button" class="rinfo__edit" data-rinfo-edit>Edit</button>` : ""}</header>
        <dl class="rinfo__grid">
          <div><dt>Width</dt><dd>${esc(formatLength(W, unit))}</dd></div>
          <div><dt>Length</dt><dd>${esc(formatLength(L, unit))}</dd></div>
          <div><dt>Ceiling height</dt><dd>${esc(formatLength(H, unit))}</dd></div>
          <div><dt>Unit</dt><dd>${unit === "ft" ? "Feet" : "Metres"}</dd></div>
        </dl>
      </section>
      <section class="rinfo__card">
        <header><h3>Room info</h3></header>
        <dl class="rinfo__rows">
          <div><dt>Floor area</dt><dd>${esc(formatArea(W * L, unit))}</dd></div>
          <div><dt>Volume</dt><dd>${unit === "ft" ? `${Math.round(W * L * H * 35.3147)} cu ft` : `${(W * L * H).toFixed(1)} m³`}</dd></div>
        </dl>
        <p class="rinfo__note">Approximate 3D view from one photo. Your measurements set the room's size; zone sizes and anything the photo does not show are estimates${unseen.length ? ` (not in the photo: ${esc(unseen.join(", "))})` : ""}.</p>
      </section>
      <section class="rinfo__card">
        <header><h3>Detected zones</h3><span class="rinfo__count">${state.zones.length}</span></header>
        ${
          state.zones.length
            ? `<ul class="rinfo__zones">${state.zones.map((z, i) => zoneRow(z, i, state)).join("")}</ul>`
            : `<p class="rinfo__muted">No empty floor space was found. Draw one in the zone editor.</p>`
        }
      </section>
      <section class="rinfo__card">
        <header><h3>Features</h3></header>
        <dl class="rinfo__rows">
          <div><dt>Doors</dt><dd>${doors || "None detected"}</dd></div>
          <div><dt>Windows</dt><dd>${windows || "None detected"}</dd></div>
          <div><dt>Placed furniture</dt><dd>${state.placements.length}</dd></div>
        </dl>
        ${
          room.aruco_check?.used && room.aruco_check.scale_mismatch_pct != null
            ? `<p class="rinfo__muted">Marker check: ${Math.abs(room.aruco_check.scale_mismatch_pct).toFixed(0)}% ${room.aruco_check.scale_mismatch_pct > 0 ? "larger" : "smaller"} than printed.</p>`
            : ""
        }
      </section>`;
  }

  function zoneRow(z, i, state) {
    const area = z.width_m * z.depth_m;
    const rect = { x0: z.x, z0: z.z, x1: z.x + z.width_m, z1: z.z + z.depth_m };
    const used = state.placements.reduce(
      (t, p) => t + overlapArea(footprint(p), rect),
      0,
    );
    const [status, why] = STATUS[z.source] || STATUS.auto;
    return `<li>
      <button type="button" class="rinfo__zone is-${esc(z.source || "auto")}" data-zone="${esc(z.id)}">
        <span class="rinfo__zone-id">${esc(z.id)}</span>
        <span class="rinfo__zone-body">
          <strong>${esc(formatArea(area, unit))}</strong>
          <small>${esc(formatLength(z.width_m, unit))} × ${esc(formatLength(z.depth_m, unit))}${z.source === "manual" ? "" : " · est."}</small>
          <small>${status} · ${why}${used > 0.01 ? ` · ${Math.round((used / area) * 100)}% furnished` : ""}</small>
        </span>
      </button>
    </li>`;
  }

  return {
    render,
    setUnit(next) {
      unit = next;
      render();
    },
    destroy() {
      root.innerHTML = "";
      root.classList.remove("rinfo");
    },
  };
}

const SURFACE = {
  back: "far wall",
  left: "left wall",
  right: "right wall",
  floor: "floor",
  ceiling: "ceiling",
};

function esc(s) {
  return String(s ?? "").replace(
    /[&<>"']/g,
    (c) =>
      ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[
        c
      ],
  );
}
