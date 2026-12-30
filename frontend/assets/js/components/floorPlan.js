/** floorPlan.js — the top view / floor plan, drawn from the live layout state. */

import { footprint, footprintCorners } from "../utils/layoutGeometry.js";
import {
  WALL_T,
  formatArea,
  formatLength,
  overlapArea,
} from "../utils/roomViewMath.js";

const SVG = "http://www.w3.org/2000/svg";
const MARGIN = 0.75;

export function createFloorPlan(root, opts) {
  const { getState, floorTextureUrl, camera } = opts;
  let unit = opts.unit || "m";
  let show = "both"; // "both" | "zones" | "furniture"
  let drag = null;

  root.classList.add("fplan");
  root.innerHTML = `
    <div class="fplan__bar">
      <div class="fplan__seg" role="group" aria-label="Show on the plan">
        <button type="button" data-show="both" class="is-active">Zones and furniture</button>
        <button type="button" data-show="zones">Zones</button>
        <button type="button" data-show="furniture">Furniture</button>
      </div>
      <div class="fplan__legend" aria-hidden="true">
        <span><i class="is-usable"></i>Usable (empty)</span>
        <span><i class="is-assumed"></i>Estimated, outside photo</span>
        <span><i class="is-occupied"></i>Furniture</span>
      </div>
    </div>
    <svg class="fplan__svg" role="img" aria-label="Floor plan"></svg>
    <p class="fplan__stats"></p>`;
  const svg = root.querySelector("svg");
  root.querySelector(".fplan__seg").addEventListener("click", (e) => {
    const b = e.target.closest("[data-show]");
    if (!b) return;
    show = b.dataset.show;
    root
      .querySelectorAll("[data-show]")
      .forEach((x) => x.classList.toggle("is-active", x === b));
    render();
  });

  function render() {
    const state = getState();
    if (!state) return;
    const { width: W, length: L } = state.room;
    svg.setAttribute(
      "viewBox",
      `${-MARGIN} ${-MARGIN} ${W + 2 * MARGIN} ${L + 2 * MARGIN + 0.25}`,
    );
    svg.innerHTML = "";

    // Walls: a frame of WALL_T around the interior, as in 3D.
    add("rect", {
      x: -WALL_T,
      y: -WALL_T,
      width: W + 2 * WALL_T,
      height: L + 2 * WALL_T,
      class: "fplan__wall",
    });
    add("rect", { x: 0, y: 0, width: W, height: L, class: "fplan__floor" });
    if (floorTextureUrl) {
      add("image", {
        href: floorTextureUrl,
        x: 0,
        y: 0,
        width: W,
        height: L,
        preserveAspectRatio: "none",
        class: "fplan__tex",
      });
    }
    for (const op of state.openings || []) drawOpening(op, W);
    for (const ob of state.obstacles || []) drawObstacle(ob);

    if (show !== "furniture") {
      for (const z of state.zones) {
        const cls =
          z.source === "assumed"
            ? "is-assumed"
            : z.source === "manual"
              ? "is-manual"
              : "is-usable";
        add("rect", {
          x: z.x,
          y: z.z,
          width: z.width_m,
          height: z.depth_m,
          class: `fplan__zone ${cls}`,
        });
        text(`${z.id}`, z.x + 0.06, z.z + 0.16, "fplan__zone-label");
      }
    }
    if (show !== "zones") {
      const selected = opts.getSelectedId?.();
      for (const p of state.placements) {
        const at = drag?.id === p.placement_id ? drag.at : p;
        const r = footprint(p, at);
        const g = add("g", {
          class:
            "fplan__piece" +
            (p.placement_id === selected ? " is-selected" : "") +
            (drag?.id === p.placement_id && !drag.valid ? " is-invalid" : "") +
            (opts.modelStatus?.(p.placement_id) === "box" ? " is-box" : ""),
        });
        g.dataset.id = p.placement_id;
        // The piece as turned (any angle), and the edge it faces (rotation 0
        // faces +z, down the page). Checks use its box `r`.
        const corners = footprintCorners(p, at);
        add(
          "polygon",
          { points: corners.map(([x, z]) => `${x},${z}`).join(" ") },
          g,
        );
        add(
          "line",
          {
            x1: corners[0][0],
            y1: corners[0][1],
            x2: corners[1][0],
            y2: corners[1][1],
            class: "fplan__front",
          },
          g,
        );
        // Truncated to the footprint's width: a label never spills past its piece.
        const t = text(
          fitName(p.name, r.x1 - r.x0),
          (r.x0 + r.x1) / 2,
          (r.z0 + r.z1) / 2,
          "fplan__piece-label",
          g,
        );
        t.setAttribute("text-anchor", "middle");
        t.setAttribute("dominant-baseline", "middle");
        const title = document.createElementNS(SVG, "title");
        title.textContent = `${p.name} · ${Math.round(p.width_m * 100)} × ${Math.round(p.depth_m * 100)} cm`;
        g.appendChild(title);
      }
    }

    drawDimensions(W, L);
    if (camera && camera.x >= -0.5 && camera.x <= W + 0.5) {
      const cx = Math.min(Math.max(camera.x, 0), W);
      const y = L + WALL_T + 0.42;
      add("path", {
        d: `M ${cx - 0.09} ${y + 0.08} L ${cx} ${y - 0.06} L ${cx + 0.09} ${y + 0.08} Z`,
        class: "fplan__cam",
      });
      const t = text(
        "photo taken from here",
        cx + 0.14,
        y + 0.06,
        "fplan__cam-label",
      );
      t.setAttribute("text-anchor", "start");
    }
    renderStats(state);
  }

  /** An existing object: its footprint solid, its walking space dashed around it. */
  function drawObstacle(ob) {
    if (ob.x == null || ob.z == null) return;
    const c = Math.max(0, ob.clearance_m || 0);
    if (c > 0) {
      add("rect", {
        x: ob.x - c,
        y: ob.z - c,
        width: ob.width_m + 2 * c,
        height: ob.depth_m + 2 * c,
        class: "fplan__obstacle-clear",
      });
    }
    add("rect", { x: ob.x, y: ob.z, width: ob.width_m, height: ob.depth_m, class: "fplan__obstacle" });
  }

  function drawOpening(op, W) {
    const cls = `fplan__opening is-${op.type}`;
    const a0 = op.x,
      a1 = op.x + op.w;
    let line;
    if (op.wall === "back") line = [a0, -WALL_T / 2, a1, -WALL_T / 2];
    else if (op.wall === "left") line = [-WALL_T / 2, a0, -WALL_T / 2, a1];
    else line = [W + WALL_T / 2, a0, W + WALL_T / 2, a1];
    add("line", {
      x1: line[0],
      y1: line[1],
      x2: line[2],
      y2: line[3],
      class: cls,
    });
    if (op.type === "door") {
      // Swing: a quarter circle into the room, as the layout rules assume.
      const r = op.w;
      let d;
      if (op.wall === "back")
        d = `M ${a0} 0 L ${a0} ${r} A ${r} ${r} 0 0 0 ${a1} 0`;
      else if (op.wall === "left")
        d = `M 0 ${a0} L ${r} ${a0} A ${r} ${r} 0 0 1 0 ${a1}`;
      else d = `M ${W} ${a0} L ${W - r} ${a0} A ${r} ${r} 0 0 0 ${W} ${a1}`;
      add("path", { d, class: "fplan__swing" });
    }
  }

  function drawDimensions(W, L) {
    const o = WALL_T + 0.2;
    add("path", {
      d: `M 0 ${-o} L ${W} ${-o} M 0 ${-o - 0.06} L 0 ${-o + 0.06} M ${W} ${-o - 0.06} L ${W} ${-o + 0.06}`,
      class: "fplan__dim",
    });
    const tw = text(
      formatLength(W, unit),
      W / 2,
      -o - 0.07,
      "fplan__dim-label",
    );
    tw.setAttribute("text-anchor", "middle");
    add("path", {
      d: `M ${-o} 0 L ${-o} ${L} M ${-o - 0.06} 0 L ${-o + 0.06} 0 M ${-o - 0.06} ${L} L ${-o + 0.06} ${L}`,
      class: "fplan__dim",
    });
    const tl = text(
      formatLength(L, unit),
      -o - 0.08,
      L / 2,
      "fplan__dim-label",
    );
    tl.setAttribute("text-anchor", "middle");
    tl.setAttribute("transform", `rotate(-90 ${-o - 0.08} ${L / 2})`);
  }

  /** Usable vs occupied floor: only what can be computed from the state. */
  function renderStats(state) {
    const el = root.querySelector(".fplan__stats");
    const floor = state.room.width * state.room.length;
    const zoneArea = state.zones.reduce((t, z) => t + z.width_m * z.depth_m, 0);
    let occupied = 0;
    for (const p of state.placements) {
      const r = footprint(p);
      for (const z of state.zones)
        occupied += overlapArea(r, {
          x0: z.x,
          z0: z.z,
          x1: z.x + z.width_m,
          z1: z.z + z.depth_m,
        });
    }
    el.textContent =
      `Floor ${formatArea(floor, unit)} · empty spaces ${formatArea(zoneArea, unit)} (estimated)` +
      (state.placements.length
        ? ` · furniture uses ${formatArea(occupied, unit)} of them, ${formatArea(Math.max(zoneArea - occupied, 0), unit)} left`
        : "");
  }

  // ── Interaction ───────────────────────────────────────────────────────

  function toPlan(evt) {
    const pt = svg.createSVGPoint();
    pt.x = evt.clientX;
    pt.y = evt.clientY;
    const m = svg.getScreenCTM();
    if (!m) return null;
    const p = pt.matrixTransform(m.inverse());
    return { x: p.x, z: p.y };
  }

  svg.addEventListener("pointerdown", (evt) => {
    const g = evt.target.closest(".fplan__piece");
    if (!g) {
      opts.onSelect?.(null);
      return;
    }
    const id = g.dataset.id;
    const p = getState().placements.find((q) => q.placement_id === id);
    const at = toPlan(evt);
    if (!p || !at) return;
    opts.onSelect?.(id);
    drag = {
      id,
      offset: { x: at.x - p.x, z: at.z - p.z },
      at: { x: p.x, z: p.z, rotation_deg: p.rotation_deg },
      valid: true,
      moved: false,
    };
    svg.setPointerCapture(evt.pointerId);
    evt.preventDefault();
  });
  svg.addEventListener("pointermove", (evt) => {
    if (!drag) return;
    const at = toPlan(evt);
    if (!at) return;
    drag.moved = true;
    drag.at = { ...drag.at, x: at.x - drag.offset.x, z: at.z - drag.offset.z };
    // Same check the editor applies on release, so red here means refused.
    drag.valid = opts.checkMove ? opts.checkMove(drag.id, drag.at).ok : true;
    render();
  });
  const end = () => {
    if (!drag) return;
    const d = drag;
    drag = null;
    if (d.moved) opts.onMove?.(d.id, { x: d.at.x, z: d.at.z });
    render();
  };
  svg.addEventListener("pointerup", end);
  svg.addEventListener("pointercancel", end);

  function add(tag, attrs, parent = svg) {
    const el = document.createElementNS(SVG, tag);
    for (const [k, v] of Object.entries(attrs)) el.setAttribute(k, String(v));
    parent.appendChild(el);
    return el;
  }

  function text(content, x, y, cls, parent = svg) {
    const t = add("text", { x, y, class: cls }, parent);
    t.textContent = content;
    return t;
  }

  return {
    render,
    setUnit(next) {
      unit = next;
      render();
    },
    destroy() {
      root.innerHTML = "";
      root.classList.remove("fplan");
    },
  };
}

/** Average glyph width of the plan's label font, metres (font-size .12). */
const GLYPH_M = 0.066;

function fitName(name = "", widthM) {
  const max = Math.floor((widthM - 0.06) / GLYPH_M);
  if (max < 3) return "";
  return name.length > max ? name.slice(0, max - 1) + "…" : name;
}
