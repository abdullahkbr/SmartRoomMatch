// node --test frontend/tests/roomViewMath.test.mjs
// Camera framing, cutaway, model scaling and units for the 3D room view.
import { test } from "node:test";
import assert from "node:assert/strict";
import {
  WALL_T, cutaway, fitDistance, formatArea, formatLength, orthoHalfExtents,
  outsidePose, overlapArea, roomSphere, uniformModelScale,
} from "../assets/js/utils/roomViewMath.js";
import { footprint, zoneContaining } from "../assets/js/utils/layoutGeometry.js";

const room = { width: 3.66, length: 3.66, height: 3.05 };
const close = (a, b, eps = 1e-6) => assert.ok(Math.abs(a - b) < eps, `${a} ≉ ${b}`);

test("the room's world size is exactly the entered size (no extra scale)", () => {
  const { centre } = roomSphere(room);
  // Width -> x, height -> y, length -> z, centred on the interior.
  close(centre[0], room.width / 2);
  close(centre[1], room.height / 2);
  close(centre[2], room.length / 2);
});

test("outside camera frames the room from its bounds", () => {
  for (const aspect of [0.6, 1, 1.6, 2.4]) {
    const { position, target } = outsidePose(room, 40, aspect);
    // In front of the room (+z), above it, and aimed into it.
    assert.ok(position[2] > room.length && position[1] > room.height);
    assert.ok(target[0] > 0 && target[0] < room.width && target[2] > 0 && target[2] < room.length);
    // A narrow viewport stands further back, so the room is never clipped.
    const d = Math.hypot(...position.map((p, i) => p - target[i]));
    assert.ok(d > roomSphere(room).radius);
  }
  const wide = outsidePose(room, 40, 2);
  const narrow = outsidePose(room, 40, 0.6);
  const dist = (p) => Math.hypot(...p.position.map((v, i) => v - p.target[i]));
  assert.ok(dist(narrow) > dist(wide));
});

test("framing scales with the room, not a fixed distance", () => {
  const small = outsidePose(room, 40, 1.5);
  const big = outsidePose({ width: 8, length: 10, height: 3 }, 40, 1.5);
  const dist = (p) => Math.hypot(...p.position.map((v, i) => v - p.target[i]));
  assert.ok(dist(big) > dist(small) * 1.8);
});

test("camera side flips the azimuth only", () => {
  const right = outsidePose(room, 40, 1.5, 1);
  const left = outsidePose(room, 40, 1.5, -1);
  close(right.position[0] - right.target[0], -(left.position[0] - left.target[0]));
  close(right.position[2], left.position[2]);
});

test("fitDistance uses the narrower field of view", () => {
  assert.ok(fitDistance(2, 40, 0.5) > fitDistance(2, 40, 2));
});

test("orthographic plan fits the floor plus walls in any aspect", () => {
  for (const aspect of [0.5, 1, 2]) {
    const { halfW, halfH } = orthoHalfExtents(room, aspect, 0);
    assert.ok(halfW * 2 >= room.width + 2 * WALL_T - 1e-9);
    assert.ok(halfH * 2 >= room.length + 2 * WALL_T - 1e-9);
    close(halfW / halfH, aspect);
  }
});

test("cutaway hides only walls the camera is outside of", () => {
  assert.deepEqual(cutaway([1.8, 3, 9], room), { back: false, front: true, left: false, right: false });
  assert.deepEqual(cutaway([6, 3, 9], room), { back: false, front: true, left: false, right: true });
  assert.deepEqual(cutaway([-2, 3, 9], room), { back: false, front: true, left: true, right: false });
  assert.deepEqual(cutaway([1.8, 1.6, 2], room, true), { back: false, front: false, left: false, right: false });
});

test("models scale uniformly and never exceed the catalogue box", () => {
  // A model whose proportions differ slightly from the catalogue size.
  const { scale, mismatch } = uniformModelScale([1.0, 0.5, 2.0], [1.6, 1.1, 2.1]);
  close(scale, Math.min(1.6 / 1, 1.1 / 0.5, 2.1 / 2));
  assert.ok(1.0 * scale <= 1.6 + 1e-9 && 0.5 * scale <= 1.1 + 1e-9 && 2.0 * scale <= 2.1 + 1e-9);
  assert.ok(mismatch > 0);
  // Matching proportions: exact fit, no mismatch.
  const exact = uniformModelScale([2, 1, 4], [1, 0.5, 2]);
  close(exact.scale, 0.5); close(exact.mismatch, 0);
  assert.equal(uniformModelScale([0, 1, 1], [1, 1, 1]).scale, 0);
});

test("lengths and areas in the shopper's unit", () => {
  assert.equal(formatLength(3.6576, "ft"), "12 ft");
  assert.equal(formatLength(3.2, "ft"), "10 ft 6 in");
  assert.equal(formatLength(3.66, "m"), "3.66 m");
  assert.equal(formatArea(3.6576 * 3.6576, "ft"), "144 sq ft");
  assert.equal(formatArea(13.4, "m"), "13.4 m²");
});

test("overlap area of rectangles", () => {
  close(overlapArea({ x0: 0, z0: 0, x1: 2, z1: 2 }, { x0: 1, z0: 1, x1: 3, z1: 3 }), 1);
  assert.equal(overlapArea({ x0: 0, z0: 0, x1: 1, z1: 1 }, { x0: 2, z0: 2, x1: 3, z1: 3 }), 0);
});

test("a piece flush with a zone edge stays inside after mm rounding", () => {
  const zone = { id: "Z2", x: 0, z: 2.95, width_m: 3.65, depth_m: 0.7 };
  // Backend: depth 0.505 against the front wall; rounded to mm on the way.
  const p = { placement_id: "f1", zone_id: "Z2", x: 1.0, z: 3.3975, rotation_deg: 0, width_m: 1.61, depth_m: 0.506 };
  const r = footprint(p);
  assert.ok(r.z1 > 3.65);                               // half a mm past the edge
  assert.equal(zoneContaining({ zones: [zone] }, r)?.id, "Z2");
  const far = footprint({ ...p, z: 3.45 });             // 5 cm past: really outside
  assert.equal(zoneContaining({ zones: [zone] }, far), null);
});

// ── Viewer presets, floor grid and label sizes ─────────────────────────────
import { DIM_PAD_M, formatSize, gridLines, gridSpec, presetPose } from "../assets/js/utils/roomViewMath.js";

/** Project a world point for a camera at `pose` (perspective, up = +y). */
function project(pose, p, vfovDeg, aspect) {
  const f = pose.target.map((t, i) => t - pose.position[i]);
  const n = Math.hypot(...f); const fw = f.map((v) => v / n);
  const r = [fw[1] * 0 - fw[2] * 1, fw[2] * 0 - fw[0] * 0, fw[0] * 1 - fw[1] * 0];
  const rn = Math.hypot(...r); const right = r.map((v) => v / rn);
  const up = [right[1] * fw[2] - right[2] * fw[1], right[2] * fw[0] - right[0] * fw[2], right[0] * fw[1] - right[1] * fw[0]];
  const q = p.map((v, i) => v - pose.position[i]);
  const depth = q[0] * fw[0] + q[1] * fw[1] + q[2] * fw[2];
  const t = Math.tan((vfovDeg * Math.PI) / 360);
  return {
    x: (q[0] * right[0] + q[1] * right[1] + q[2] * right[2]) / (depth * t * aspect),
    y: (q[0] * up[0] + q[1] * up[1] + q[2] * up[2]) / (depth * t),
    depth,
  };
}

test("front and side presets keep the room and its dimension labels on screen", () => {
  const e = WALL_T + DIM_PAD_M;
  for (const r of [room, { width: 8, length: 3, height: 2.6 }, { width: 2.2, length: 9, height: 3.4 }]) {
    for (const aspect of [0.6, 1, 1.8]) {
      for (const azimuthDeg of [0, 90, -90]) {
        const pose = presetPose(r, 40, aspect, { azimuthDeg });
        let edge = 0;
        for (const x of [-e, r.width + e]) for (const y of [0, r.height]) for (const z of [-e, r.length + e]) {
          const s = project(pose, [x, y, z], 40, aspect);
          assert.ok(s.depth > 0, "corner behind the camera");
          assert.ok(Math.abs(s.x) <= 1 + 1e-9 && Math.abs(s.y) <= 1 + 1e-9, `corner off screen (${s.x}, ${s.y})`);
          edge = Math.max(edge, Math.abs(s.x), Math.abs(s.y));
        }
        // Tight: the room fills the view rather than floating small in it.
        assert.ok(edge > 0.9, `room only fills ${edge}`);
      }
    }
  }
});

test("presets look from the stated side, at the room's centre", () => {
  const front = presetPose(room, 40, 1.5, { azimuthDeg: 0 });
  close(front.position[0], room.width / 2);
  assert.ok(front.position[2] > room.length);
  const right = presetPose(room, 40, 1.5, { azimuthDeg: 90 });
  assert.ok(right.position[0] > room.width);
  close(right.position[2], room.length / 2);
  const left = presetPose(room, 40, 1.5, { azimuthDeg: -90 });
  assert.ok(left.position[0] < 0);
  for (const p of [front, right, left]) {
    close(p.target[0], room.width / 2);
    close(p.target[2], room.length / 2);
    assert.ok(p.position[1] > p.target[1]);       // a little above, looking down
  }
});

test("the floor grid starts at the back-left corner and closes at the walls", () => {
  const { minor, major } = gridLines(1.2, 1.0, 0.5, 2);
  const xs = [...minor, ...major].filter(([x0, , x1]) => x0 === x1).map(([x]) => x).sort((a, b) => a - b);
  assert.deepEqual(xs, [0, 0.5, 1, 1.2]);
  // Whole-metre lines and both edges are major; 0.5 m is minor.
  assert.ok(major.some(([x0, , x1]) => x0 === 0 && x1 === 0));
  assert.ok(major.some(([x0, , x1]) => x0 === 1.2 && x1 === 1.2));
  assert.ok(minor.some(([x0, , x1]) => x0 === 0.5 && x1 === 0.5));
  // Every line stays on the floor.
  for (const [x0, z0, x1, z1] of [...minor, ...major]) {
    for (const v of [x0, x1]) assert.ok(v >= 0 && v <= 1.2);
    for (const v of [z0, z1]) assert.ok(v >= 0 && v <= 1.0);
  }
  // A room an exact number of squares wide has no duplicate edge line.
  const exact = gridLines(1.0, 1.0, 0.5, 2);
  assert.equal(exact.major.filter(([x0, , x1]) => x0 === 1 && x1 === 1).length, 1);
});

test("grid spacing and label sizes follow the shopper's unit", () => {
  close(gridSpec("m").step, 0.5);
  close(gridSpec("ft").step, 0.3048);
  assert.equal(formatSize(2.04, 1.94, "m"), "2.0 × 1.9 m");
  assert.equal(formatSize(3.048, 1.524, "ft"), "10.0 × 5.0 ft");
});
