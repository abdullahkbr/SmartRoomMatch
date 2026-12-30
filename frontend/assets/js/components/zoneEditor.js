/** zoneEditor.js — show the empty floor zones and let the shopper fix them. */

import {
  MIN_ZONE_SIDE_M,
  checkZone,
  clampZone,
  nextZoneId,
  round3,
} from "../utils/layoutGeometry.js";
import { formatSize } from "../utils/roomViewMath.js";

const COLOURS = {
  normal: 0x5fbf6a,
  selected: 0x9be27a,
  invalid: 0xe0705a,
  assumed: 0xe0a84f,
};
const FLOOR_LIFT = 0.006; // above the floor texture, below furniture
const HANDLE_SIZE = 0.16;

export function createZoneEditor({
  viewer,
  getState,
  commit,
  onSelect = () => {},
  onBlocked = () => {},
}) {
  const { THREE, zonesGroup, renderer } = viewer;
  let enabled = false;
  let selectedId = null;
  let drag = null; // { kind: "move"|"resize"|"create", ... }
  let preview = null; // zone being dragged, not yet committed
  const meshes = new Map(); // id -> { group, fill, edge, label, handles }

  // ── Rendering ─────────────────────────────────────────────────────────

  function render() {
    const state = getState();
    const shown = preview
      ? state.zones.map((z) => (z.id === preview.id ? preview : z))
      : [...state.zones];
    if (preview && !state.zones.some((z) => z.id === preview.id))
      shown.push(preview);

    const ids = new Set(shown.map((z) => z.id));
    for (const [id, m] of meshes) {
      if (!ids.has(id)) {
        disposeZone(m);
        meshes.delete(id);
      }
    }
    for (const zone of shown) {
      const m = meshes.get(zone.id) || createZoneMesh(zone.id);
      updateZoneMesh(m, zone, zone === preview && preview._invalid);
    }
    viewer.invalidate?.();
  }

  function createZoneMesh(id) {
    const fill = new THREE.Mesh(
      new THREE.PlaneGeometry(1, 1).rotateX(-Math.PI / 2),
      new THREE.MeshBasicMaterial({
        color: COLOURS.normal,
        transparent: true,
        opacity: 0.28,
        depthWrite: false,
      }),
    );
    fill.userData.zoneId = id;
    fill.renderOrder = 1;
    const edge = new THREE.LineLoop(
      new THREE.BufferGeometry().setFromPoints([
        new THREE.Vector3(-0.5, 0, -0.5),
        new THREE.Vector3(0.5, 0, -0.5),
        new THREE.Vector3(0.5, 0, 0.5),
        new THREE.Vector3(-0.5, 0, 0.5),
      ]),
      new THREE.LineDashedMaterial({
        color: COLOURS.normal,
        dashSize: 1,
        gapSize: 0,
      }),
    );
    edge.computeLineDistances();
    const label = viewer.makeLabel("", "room3d__tag room3d__tag--zone");
    const handles = [0, 1, 2, 3].map((corner) => {
      const h = new THREE.Mesh(
        new THREE.BoxGeometry(HANDLE_SIZE, 0.04, HANDLE_SIZE),
        new THREE.MeshBasicMaterial({ color: 0xffffff }),
      );
      h.userData = { zoneId: id, corner };
      h.visible = false;
      return h;
    });
    const group = new THREE.Group();
    group.add(fill, edge, label, ...handles);
    zonesGroup.add(group);
    const m = { group, fill, edge, label, handles };
    meshes.set(id, m);
    return m;
  }

  function updateZoneMesh(m, zone, invalid) {
    const selected = zone.id === selectedId;
    const base = zone.source === "assumed" ? COLOURS.assumed : COLOURS.normal;
    const colour = invalid
      ? COLOURS.invalid
      : selected
        ? COLOURS.selected
        : base;
    m.group.position.set(
      zone.x + zone.width_m / 2,
      FLOOR_LIFT,
      zone.z + zone.depth_m / 2,
    );
    m.fill.scale.set(zone.width_m, 1, zone.depth_m);
    m.edge.scale.set(zone.width_m, 1, zone.depth_m);
    m.fill.material.color.setHex(colour);
    const assumed = zone.source === "assumed";
    m.fill.material.opacity = !enabled
      ? selected
        ? 0.24
        : assumed
          ? 0.04
          : 0.08
      : selected
        ? 0.4
        : 0.26;
    m.label.element.classList.toggle("is-dim", !enabled && !selected);
    m.label.element.classList.toggle("is-selected", selected);
    m.edge.material.color.setHex(colour);
    // Dashes are in the unit square's units, so they scale with the zone.
    m.edge.material.dashSize = assumed ? 0.04 : 1;
    m.edge.material.gapSize = assumed ? 0.03 : 0;
    // In the shopper's unit, like every other size on the page.
    const size = formatSize(zone.width_m, zone.depth_m, viewer.unit);
    // Id and details in separate parts: where labels crowd (a narrow
    // viewer), the viewer drops the details and keeps the id.
    const detail = assumed
      ? `${size} · estimated, outside photo`
      : zone.source === "manual"
        ? `${size} · set by you`
        : `${size} · est.`;
    m.label.element.innerHTML = `<span class="room3d__zid">${esc(zone.id)}</span><span class="room3d__zdetail"> · ${esc(detail)}</span>`;
    m.label.element.title = assumed
      ? "Floor below the bottom edge of your photo. It is assumed empty, not seen."
      : zone.source === "manual"
        ? "Drawn or edited by you."
        : "Empty floor seen in your photo; size estimated from it and your room size.";
    m.label.element.classList.toggle("is-manual", zone.source === "manual");
    m.label.element.classList.toggle("is-assumed", assumed);
    // At the zone's back-left corner, not its centre, so it never covers the
    // furniture standing in it.
    m.label.position.set(
      -zone.width_m / 2 + 0.05,
      0.02,
      -zone.depth_m / 2 + 0.05,
    );
    m.label.center.set(0, 0);
    const hx = zone.width_m / 2,
      hz = zone.depth_m / 2;
    const corners = [
      [-hx, -hz],
      [hx, -hz],
      [hx, hz],
      [-hx, hz],
    ];
    m.handles.forEach((h, i) => {
      h.position.set(corners[i][0], 0.02, corners[i][1]);
      h.visible = enabled && selected;
    });
  }

  function disposeZone(m) {
    zonesGroup.remove(m.group);
    m.group.traverse((o) => {
      o.geometry?.dispose?.();
      o.material?.dispose?.();
    });
    m.label.element.remove();
  }

  // ── Interaction ───────────────────────────────────────────────────────

  function zoneById(id) {
    return getState().zones.find((z) => z.id === id) || null;
  }

  function select(id) {
    selectedId = id;
    render();
    onSelect(id ? zoneById(id) : null);
  }

  function onPointerDown(evt) {
    // Hidden zones are not edited: nothing changes that cannot be seen.
    if (!enabled || evt.button > 0 || viewer.isShown?.("zones") === false)
      return;
    const state = getState();
    const point = viewer.floorPoint(evt);
    if (!point) return;

    const handleHit = viewer.pick(
      evt,
      [...meshes.values()].flatMap((m) => m.handles.filter((h) => h.visible)),
    );
    if (handleHit) {
      const { zoneId, corner } = handleHit.object.userData;
      const z = zoneById(zoneId);
      // The corner opposite the one grabbed stays fixed while resizing.
      const opp = [
        [z.x + z.width_m, z.z + z.depth_m],
        [z.x, z.z + z.depth_m],
        [z.x, z.z],
        [z.x + z.width_m, z.z],
      ][corner];
      drag = { kind: "resize", id: zoneId, anchor: opp, original: { ...z } };
      return begin(evt);
    }

    const zoneHit = viewer.pick(
      evt,
      [...meshes.values()].map((m) => m.fill),
    );
    if (zoneHit) {
      const id = zoneHit.object.userData.zoneId;
      const z = zoneById(id);
      if (!z) return;
      select(id);
      drag = {
        kind: "move",
        id,
        offset: [point.x - z.x, point.z - z.z],
        original: { ...z },
      };
      return begin(evt);
    }

    // Empty floor inside the room: draw a new zone.
    if (
      point.x < 0 ||
      point.z < 0 ||
      point.x > state.room.width ||
      point.z > state.room.length
    ) {
      select(null);
      return;
    }
    select(null);
    drag = {
      kind: "create",
      id: nextZoneId(state.zones),
      anchor: [point.x, point.z],
    };
    begin(evt);
  }

  function begin(evt) {
    // Listeners run in the capture phase, before OrbitControls': stopping
    // here means a drag on a zone never also starts an orbit.
    evt.stopImmediatePropagation();
    viewer.setControlsEnabled(false);
    renderer.domElement.setPointerCapture?.(evt.pointerId);
    evt.preventDefault();
  }

  function onPointerMove(evt) {
    if (!drag) return;
    const state = getState();
    const p = viewer.floorPoint(evt);
    if (!p) return;
    let zone;
    if (drag.kind === "move") {
      zone = clampZone(
        { ...drag.original, x: p.x - drag.offset[0], z: p.z - drag.offset[1] },
        state.room,
      );
    } else {
      const [ax, az] = drag.anchor;
      const x = clampNum(p.x, 0, state.room.width),
        z = clampNum(p.z, 0, state.room.length);
      zone = {
        ...(drag.original || { id: drag.id, source: "manual" }),
        x: round3(Math.min(ax, x)),
        z: round3(Math.min(az, z)),
        width_m: round3(Math.abs(x - ax)),
        depth_m: round3(Math.abs(z - az)),
      };
    }
    zone.area_m2 = round3(zone.width_m * zone.depth_m);
    const check = checkZone(state, zone);
    preview = { ...zone, _invalid: !check.ok, _reason: check.reason };
    render();
  }

  function onPointerUp(evt) {
    if (!drag) return;
    renderer.domElement.releasePointerCapture?.(evt.pointerId);
    viewer.setControlsEnabled(true);
    const finished = preview;
    const kind = drag.kind;
    drag = null;
    preview = null;

    if (!finished) {
      render();
      return;
    } // a click, not a drag
    const { _invalid, _reason, ...zone } = finished;
    if (_invalid) {
      // Too small to be a zone is just a click on the floor when creating.
      if (
        !(
          kind === "create" &&
          (zone.width_m < MIN_ZONE_SIDE_M || zone.depth_m < MIN_ZONE_SIDE_M)
        )
      ) {
        onBlocked(_reason || "That zone does not fit there.");
      }
      render();
      return;
    }
    if (kind === "create") {
      commit((s) => {
        s.zones.push({
          ...zone,
          near: [],
          against_wall: null,
          source: "manual",
          dims_status: "user_adjusted",
        });
      }, "Add zone");
      select(zone.id);
    } else {
      commit(
        (s) => {
          const i = s.zones.findIndex((z) => z.id === zone.id);
          // An edited zone is the shopper's measurement, not the photo's:
          // relabel it so detected and edited zones stay distinguishable.
          if (i >= 0)
            s.zones[i] = {
              ...s.zones[i],
              ...zone,
              source: "manual",
              dims_status: "user_adjusted",
            };
        },
        kind === "move" ? "Move zone" : "Resize zone",
      );
    }
  }

  function onKey(evt) {
    if (!enabled || !selectedId) return;
    if (evt.key === "Delete" || evt.key === "Backspace") {
      if (/input|select|textarea/i.test(evt.target?.tagName || "")) return;
      deleteSelected();
    }
  }

  function deleteSelected() {
    if (!selectedId) return false;
    const id = selectedId;
    commit((s) => {
      s.zones = s.zones.filter((z) => z.id !== id);
    }, "Delete zone");
    select(null);
    return true;
  }

  const el = renderer.domElement;
  el.addEventListener("pointerdown", onPointerDown, true);
  el.addEventListener("pointermove", onPointerMove, true);
  el.addEventListener("pointerup", onPointerUp, true);
  el.addEventListener("pointercancel", onPointerUp, true);
  window.addEventListener("keydown", onKey);

  return {
    render,
    setEnabled(on) {
      enabled = on;
      if (!on) select(null);
      else render();
    },
    get selected() {
      return selectedId ? zoneById(selectedId) : null;
    },
    select,
    /** Id of the visible zone under the pointer, or null. */
    zoneAt(evt) {
      if (viewer.isShown?.("zones") === false) return null;
      const hit = viewer.pick(
        evt,
        [...meshes.values()].map((m) => m.fill),
      );
      return hit?.object.userData.zoneId ?? null;
    },
    deleteSelected,
    destroy() {
      el.removeEventListener("pointerdown", onPointerDown, true);
      el.removeEventListener("pointermove", onPointerMove, true);
      el.removeEventListener("pointerup", onPointerUp, true);
      el.removeEventListener("pointercancel", onPointerUp, true);
      window.removeEventListener("keydown", onKey);
      for (const m of meshes.values()) disposeZone(m);
      meshes.clear();
    },
  };
}

const clampNum = (v, lo, hi) => Math.min(hi, Math.max(lo, v));

function esc(s) {
  return String(s ?? "").replace(
    /[&<>"']/g,
    (c) =>
      ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[
        c
      ],
  );
}
