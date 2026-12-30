/** Independent 360-degree furniture rotation: the geometry the editor's turns, handle drag and save rely on. */

import { test } from "node:test";
import assert from "node:assert/strict";

import {
  ROTATION_SNAP_DEG,
  angleFromCenter,
  checkPlacement,
  clampToRoom,
  footprint,
  footprintCorners,
  footprintSize,
  isQuarterTurn,
  normalizeDeg,
  placementConflicts,
  snapAngle,
} from "../assets/js/utils/layoutGeometry.js";

const sofa = (over = {}) => ({
  placement_id: "f1", name: "Sofa", product_id: 1, subcategory: "sofas", zone_id: null,
  x: 2, z: 2, rotation_deg: 0, width_m: 2, depth_m: 0.8, height_m: 0.8, price: 1, ...over,
});
const world = (placements, extra = {}) => ({
  room: { width: 5, length: 5 }, zones: [], openings: [], obstacles: [], placements, ...extra,
});
const near = (a, b, eps = 1e-9) => assert.ok(Math.abs(a - b) <= eps, `${a} vs ${b}`);

// ── Angles ─────────────────────────────────────────────────────────────────

test("angles are kept as whole degrees in [0, 360)", () => {
  assert.equal(normalizeDeg(0), 0);
  assert.equal(normalizeDeg(360), 0);
  assert.equal(normalizeDeg(-15), 345);
  assert.equal(normalizeDeg(725), 5);
  assert.equal(normalizeDeg(44.6), 45);
  assert.equal(normalizeDeg(undefined), 0);
  assert.equal(normalizeDeg("abc"), 0);
});

test("only multiples of 90 are quarter turns", () => {
  for (const d of [0, 90, 180, 270, 360, -90]) assert.ok(isQuarterTurn(d), String(d));
  for (const d of [15, 45, 89, 135]) assert.equal(isQuarterTurn(d), false, String(d));
});

test("snapping pulls to 15 degrees only when close", () => {
  assert.equal(ROTATION_SNAP_DEG, 15);
  assert.equal(snapAngle(43), 45);
  assert.equal(snapAngle(47.5), 45);
  assert.equal(snapAngle(52), 52); // 7 degrees from 45 and 8 from 60: left alone
  assert.equal(snapAngle(88), 90);
  assert.equal(snapAngle(359), 360); // the caller wraps 360 to 0
});

test("a piece faces the pointer: the handle's angle matches how the piece is drawn", () => {
  // Facing +z (rotation 0), +x (90), -z (180), -x (270), exactly as placeEntry turns the model.
  near(angleFromCenter(0, 0, 0, 1), 0);
  near(angleFromCenter(0, 0, 1, 0), 90);
  near(Math.abs(angleFromCenter(0, 0, 0, -1)), 180);
  near(angleFromCenter(0, 0, -1, 0), -90);
  assert.equal(angleFromCenter(1, 1, 1.01, 1.01), null, "on top of the centre there is no direction");
});

test("the angle the handle yields puts the piece's front where the pointer is", () => {
  for (let deg = 0; deg < 360; deg += 15) {
    const p = sofa({ rotation_deg: deg });
    // Front edge midpoint = mean of the first two corners (front-left, front-right).
    const [a, b] = footprintCorners(p);
    const front = { x: (a[0] + b[0]) / 2, z: (a[1] + b[1]) / 2 };
    const back = angleFromCenter(p.x, p.z, front.x, front.z);
    near(normalizeDeg(back), deg, 1e-6);
  }
});

// ── Rotating around its own centre ─────────────────────────────────────────

test("the footprint stays centred on the piece at every angle", () => {
  for (let deg = 0; deg < 360; deg += 5) {
    const r = footprint(sofa(), { x: 2.3, z: 1.7, rotation_deg: deg });
    near((r.x0 + r.x1) / 2, 2.3);
    near((r.z0 + r.z1) / 2, 1.7);
  }
});

test("every corner of the turned piece lies inside its footprint, which touches it", () => {
  for (let deg = 0; deg < 360; deg += 1) {
    const p = sofa({ rotation_deg: deg });
    const r = footprint(p);
    const corners = footprintCorners(p);
    for (const [x, z] of corners) {
      assert.ok(x >= r.x0 - 1e-9 && x <= r.x1 + 1e-9 && z >= r.z0 - 1e-9 && z <= r.z1 + 1e-9, `${deg}`);
    }
    near(Math.max(...corners.map((c) => c[0])), r.x1, 1e-9);
    near(Math.min(...corners.map((c) => c[1])), r.z0, 1e-9);
  }
});

test("a half turn gives the same footprint; a quarter turn swaps width and depth exactly", () => {
  for (let deg = 0; deg < 180; deg += 15) {
    const a = footprintSize(sofa({ rotation_deg: deg }));
    const b = footprintSize(sofa({ rotation_deg: deg + 180 }));
    near(a[0], b[0]);
    near(a[1], b[1]);
  }
  assert.deepEqual(footprintSize(sofa({ rotation_deg: 0 })), [2, 0.8]);
  assert.deepEqual(footprintSize(sofa({ rotation_deg: 90 })), [0.8, 2]);
  assert.deepEqual(footprintSize(sofa({ rotation_deg: 270 })), [0.8, 2]);
});

// ── Placement is checked after the turn ────────────────────────────────────

test("a turn that would put the piece through a wall is refused, at any angle", () => {
  const p = sofa({ x: 2, z: 0.4 }); // flat against the back wall at 0 degrees
  const s = world([p]);
  assert.equal(checkPlacement(s, p, { x: 2, z: 0.4, rotation_deg: 0 }, { free: true }).ok, true);
  for (const deg of [30, 45, 90, 135, 270]) {
    const r = checkPlacement(s, p, { x: 2, z: 0.4, rotation_deg: deg }, { free: true });
    assert.equal(r.ok, false, String(deg));
    assert.match(r.reason, /through a wall/);
  }
});

test("clamping a turned piece back into the room keeps it inside at every angle", () => {
  const room = { width: 5, length: 5 };
  for (let deg = 0; deg < 360; deg += 15) {
    const p = sofa();
    const at = clampToRoom(p, { x: 0.1, z: 4.95, rotation_deg: deg }, room);
    const r = footprint(p, at);
    assert.ok(r.x0 >= -1e-9 && r.z0 >= -1e-9 && r.x1 <= 5 + 1e-9 && r.z1 <= 5 + 1e-9, String(deg));
  }
});

test("a turn that would overlap another piece is refused, and the other piece is untouched", () => {
  const mine = sofa();
  // Directly behind the sofa: clear when it faces forward, in the way once it turns diagonally.
  const neighbour = sofa({ placement_id: "f2", name: "Table", x: 2, z: 3.1, width_m: 0.8, depth_m: 0.8 });
  const s = world([mine, neighbour]);
  const before = JSON.stringify(s);
  assert.equal(checkPlacement(s, mine, { x: 2, z: 2, rotation_deg: 0 }, { free: true }).ok, true);
  const turned = checkPlacement(s, mine, { x: 2, z: 2, rotation_deg: 45 }, { free: true });
  assert.equal(turned.ok, false);
  assert.match(turned.reason, /overlap the Table/);
  assert.equal(JSON.stringify(s), before, "checking a turn never changes the layout");
});

test("doors, windows and existing objects are still respected after a turn", () => {
  const p = sofa({ x: 2.5, z: 2.5 });
  const door = world([p], { openings: [{ type: "door", wall: "back", x: 2, w: 1 }] });
  assert.equal(checkPlacement(door, p, { x: 2.5, z: 2.5, rotation_deg: 0 }, { free: true }).ok, true);
  assert.match(checkPlacement(door, p, { x: 2.5, z: 1.3, rotation_deg: 90 }, { free: true }).reason, /door/);

  const win = world([p], { openings: [{ type: "window", wall: "back", x: 0, w: 5 }] });
  assert.match(checkPlacement(win, p, { x: 2.5, z: 1.2, rotation_deg: 45 }, { free: true }).reason, /window/);

  const obj = world([p], {
    obstacles: [{ label: "pillar", blocks: true, x: 4, z: 2, width_m: 0.5, depth_m: 0.5, clearance_m: 0 }],
  });
  assert.match(checkPlacement(obj, p, { x: 3.7, z: 2.2, rotation_deg: 90 }, { free: true }).reason, /existing pillar/);
});

test("a piece inside a zone is held to it when not free, at the turned footprint", () => {
  const p = sofa({ zone_id: "Z1", x: 1.5, z: 1.5 });
  const s = world([p], { zones: [{ id: "Z1", x: 0, z: 0, width_m: 3, depth_m: 1.4 }] });
  assert.equal(checkPlacement(s, p, { x: 1.5, z: 0.7, rotation_deg: 0 }).ok, true);
  assert.equal(checkPlacement(s, p, { x: 1.5, z: 0.7, rotation_deg: 90 }).ok, false);
});

test("rotating one piece does not change what is said about the others", () => {
  const a = sofa(), b = sofa({ placement_id: "f2", name: "Chair", x: 4, z: 4, width_m: 0.6, depth_m: 0.6 });
  const s = world([a, b]);
  const base = placementConflicts(s);
  const turned = world([{ ...a, rotation_deg: 135 }, b]);
  assert.deepEqual(placementConflicts(turned), base);
  assert.deepEqual(turned.placements[1], b);
});

// ── Saved layouts ──────────────────────────────────────────────────────────

test("a saved layout restores the same positions, angles and verdicts", () => {
  const placements = [15, 45, 90, 137, 270, 359].map((deg, i) =>
    sofa({ placement_id: `f${i + 1}`, x: 0.8 + i * 0.8, z: 2.5, rotation_deg: deg, width_m: 0.6, depth_m: 0.5 }),
  );
  const s = world(placements);
  const restored = JSON.parse(JSON.stringify(s)); // what the API stores and returns
  assert.deepEqual(restored.placements.map((p) => p.rotation_deg), [15, 45, 90, 137, 270, 359]);
  assert.deepEqual(restored.placements.map((p) => [p.x, p.z]), placements.map((p) => [p.x, p.z]));
  assert.deepEqual(placementConflicts(restored), placementConflicts(s));
  for (const [i, p] of restored.placements.entries()) assert.deepEqual(footprint(p), footprint(placements[i]));
});

test("layouts saved before free rotation still work: quarter turns, and no angle at all", () => {
  const old = [0, 90, 180, 270].map((deg) => sofa({ rotation_deg: deg }));
  assert.deepEqual(old.map((p) => footprintSize(p)), [[2, 0.8], [0.8, 2], [2, 0.8], [0.8, 2]]);
  const noAngle = { ...sofa() };
  delete noAngle.rotation_deg;
  assert.deepEqual(footprintSize(noAngle), [2, 0.8]);
  assert.equal(footprint(noAngle).x0, 1);
});
