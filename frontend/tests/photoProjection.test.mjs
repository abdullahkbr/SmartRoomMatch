// node --test frontend/tests/photoProjection.test.mjs
// Room layout onto the photo: projection, visibility, model-viewer orbit, floor grid.
import { test } from "node:test";
import assert from "node:assert/strict";
import {
  NEAR_M, floorGrid, floorPoint, footprintCorners, orbitFor, placementInPhoto, roomProjector, zoneInPhoto,
} from "../assets/js/utils/photoProjection.js";
import { checkPlacement, footprint, footprintSize, footprintCorners as floorCorners } from "../assets/js/utils/layoutGeometry.js";

const close = (a, b, eps = 1e-6) => assert.ok(Math.abs(a - b) < eps, `${a} ≉ ${b}`);

// A 4 x 5 x 2.5 m room seen from 2 m beyond its open front, 1.5 m up.
const camera = { x: 2, y: 1.5, z: 7, f: 500, fy: 480, image_w: 640, image_h: 480 };
const vp = [320, 240];
const room = { width: 4, length: 5, height: 2.5 };
const proj = roomProjector(camera, vp);

/** Pixel -> floor point, the inverse the backend's RoomCamera uses. */
function floorFromPixel([u, v]) {
  const d = (camera.fy * camera.y) / (v - vp[1]);
  return [camera.x + ((u - vp[0]) * d) / camera.f, camera.z - d];
}

const piece = (over = {}) => ({
  placement_id: "p1", product_id: 1, name: "Bed", x: 2, z: 2, rotation_deg: 0,
  width_m: 1.6, depth_m: 2.0, height_m: 1.0, ...over,
});

test("projects exactly as the backend RoomCamera does", () => {
  const [u, v] = proj.project(0, 0, 0);
  close(u, 320 + (500 * (0 - 2)) / 7);
  close(v, 240 - (480 * (0 - 1.5)) / 7);
  // The vanishing point is where depth runs to infinity: the camera's own axis.
  const far = proj.project(2, 1.5, -1e6);
  close(far[0], 320, 1e-3);
  close(far[1], 240, 1e-3);
});

test("no projector without the lens (older room response)", () => {
  assert.equal(roomProjector({ x: 2, y: 1.5, z: 7 }, vp), null);
  assert.equal(roomProjector(camera, null), null);
  assert.equal(roomProjector({ ...camera, f: 0 }, vp), null);
});

test("points at or behind the camera are not projected", () => {
  assert.equal(proj.project(2, 0, camera.z), null);
  assert.equal(proj.project(2, 0, camera.z - NEAR_M / 2), null);
  assert.ok(proj.project(2, 0, camera.z - 1));
});

test("vertical field of view follows fy and the photo height", () => {
  close(proj.vfovDeg, (360 / Math.PI) * Math.atan(240 / 480));
});

test("a piece in view is visible, with its box and label on the photo", () => {
  const at = placementInPhoto(proj, piece());
  assert.equal(at.visible, true);
  assert.equal(at.base.length, 4);
  assert.equal(at.top.length, 4);
  // The label (top of the piece) is above its base on the photo.
  assert.ok(at.label[1] < at.centre[1]);
  close(at.depth, camera.z - 2);
});

test("a piece below the photo's frame is not pinned to the photo", () => {
  // Close to the camera and low: projects far below the bottom edge.
  const near = { ...camera, z: 5.2 };
  const p2 = roomProjector(near, vp);
  const at = placementInPhoto(p2, piece({ z: 4.9, width_m: 0.4, depth_m: 0.4 }));
  assert.equal(at.visible, false);
  assert.ok(at.centre[1] > 480);
});

test("footprint corners follow the rotation (quarter turn swaps width and depth)", () => {
  const spanX = (cs) => Math.max(...cs.map((c) => c[0])) - Math.min(...cs.map((c) => c[0]));
  close(spanX(footprintCorners(piece())), 1.6);
  close(spanX(footprintCorners(piece({ rotation_deg: 90 }))), 2.0);
});

test("orbit: camera straight ahead of a piece is theta 0; rotation becomes yaw", () => {
  const o = orbitFor(proj, piece({ rotation_deg: 90 }));
  close(o.thetaDeg, 0);
  close(o.yawDeg, -90);
  close(o.radiusM, Math.hypot(5, 1.5));
  close(o.phiDeg, (Math.atan2(5, 1.5) * 180) / Math.PI);
  const at = proj.project(2, 0, 2);
  close(o.targetPct[0], at[0] / 640);
  close(o.targetPct[1], at[1] / 480);
});

test("orbit: a piece left of the camera sees it from +x (positive theta)", () => {
  const o = orbitFor(proj, piece({ x: 0.5 }));
  assert.ok(o.thetaDeg > 0);
});

test("floor grid stays on the room's floor and in front of the camera", () => {
  const { lines, outline } = floorGrid(proj, room, 0.5);
  // 7 lines across (0.5 .. 3.5) and 9 along (0.5 .. 4.5).
  assert.equal(lines.length, 7 + 9);
  for (const seg of lines) {
    for (const px of seg) {
      const [x, z] = floorFromPixel(px);
      assert.ok(x >= -1e-6 && x <= room.width + 1e-6, `x ${x}`);
      assert.ok(z >= -1e-6 && z <= room.length + 1e-6, `z ${z}`);
    }
  }
  assert.equal(outline.length, 4);
});

test("floor grid is cut where the floor passes the camera", () => {
  const inside = roomProjector({ ...camera, z: 4 }, vp);   // camera inside the room
  const { lines } = floorGrid(inside, room, 0.5);
  for (const seg of lines) {
    for (const px of seg) assert.ok(floorFromPixelAt(inside, px)[1] <= 4 - NEAR_M + 1e-6);
  }
});

function floorFromPixelAt(p, [u, v]) {
  const d = (camera.fy * camera.y) / (v - vp[1]);
  return [camera.x + ((u - vp[0]) * d) / camera.f, p.camera.z - d];
}

test("grid step and an empty room give nothing to draw", () => {
  assert.deepEqual(floorGrid(proj, room, 0).lines, []);
  assert.deepEqual(floorGrid(proj, { width: 0, length: 5 }, 0.5).lines, []);
});

test("zones project to their floor rectangle", () => {
  const poly = zoneInPhoto(proj, { id: "Z1", x: 1, z: 1, width_m: 2, depth_m: 1 });
  assert.equal(poly.length, 4);
  const [x0, z0] = floorFromPixel(poly[0]);
  close(x0, 1, 1e-9);
  close(z0, 1, 1e-9);
  // A zone wholly behind the camera has no outline.
  assert.equal(zoneInPhoto(proj, { id: "Z9", x: 0, z: 7.5, width_m: 1, depth_m: 1 }), null);
});

test("pixel aspect carries the room camera's f / fy to the model layer", () => {
  close(proj.pixelAspect, 500 / 480);
  close(orbitFor(proj, piece()).pixelAspect, 500 / 480);
});

test("a photo pixel maps back to the floor point it shows", () => {
  for (const [x, z] of [[0.5, 0.5], [2, 3], [3.7, 4.2]]) {
    const px = proj.project(x, 0, z);
    const back = floorPoint(proj, ...px);
    close(back.x, x, 1e-9);
    close(back.z, z, 1e-9);
  }
  // At or above the horizon there is no floor.
  assert.equal(floorPoint(proj, 320, 240), null);
  assert.equal(floorPoint(proj, 320, 100), null);
});

test("free rotation: quarter turns unchanged, other angles reserve the box around the piece", () => {
  const p = piece();
  assert.deepEqual(footprintSize(p, 0), [1.6, 2.0]);
  assert.deepEqual(footprintSize(p, 90), [2.0, 1.6]);
  assert.deepEqual(footprintSize(p, 270.3), [2.0, 1.6]);
  const [fx, fz] = footprintSize(p, 45);
  close(fx, (1.6 + 2.0) * Math.SQRT1_2);
  close(fz, (1.6 + 2.0) * Math.SQRT1_2);
  // The box contains every turned corner.
  const r = footprint(p, { x: 2, z: 2, rotation_deg: 30 });
  for (const [x, z] of floorCorners(p, { x: 2, z: 2, rotation_deg: 30 })) {
    assert.ok(x >= r.x0 - 1e-9 && x <= r.x1 + 1e-9 && z >= r.z0 - 1e-9 && z <= r.z1 + 1e-9);
  }
});

test("turned corners: the front edge follows the rotation (90 faces +x)", () => {
  const p = piece({ x: 2, z: 2 });
  const front0 = floorCorners(p, { x: 2, z: 2, rotation_deg: 0 }).slice(0, 2);
  front0.forEach(([, z]) => close(z, 3.0));          // +z side
  const front90 = floorCorners(p, { x: 2, z: 2, rotation_deg: 90 }).slice(0, 2);
  front90.forEach(([x]) => close(x, 3.0));           // +x side
});

test("a turn that would hit a wall is refused; the same turn in open floor is allowed", () => {
  const state = { room, zones: [], openings: [], placements: [] };
  const p = piece({ x: 0.85, z: 2.5 });               // 1.6 wide, near the left wall
  assert.equal(checkPlacement(state, p, { x: 0.85, z: 2.5, rotation_deg: 0 }).ok, true);
  assert.equal(checkPlacement(state, p, { x: 0.85, z: 2.5, rotation_deg: 45 }).ok, false);
  assert.equal(checkPlacement(state, p, { x: 2, z: 2.5, rotation_deg: 45 }).ok, true);
});

test("by hand a piece may leave the detected spaces; walls and other pieces still apply", async () => {
  const { zoneAfterMove } = await import("../assets/js/utils/layoutGeometry.js");
  const zone = { id: "Z1", x: 0, z: 0, width_m: 2, depth_m: 2 };
  const chair = { placement_id: "c", name: "Chair", zone_id: "Z1", x: 1, z: 1, rotation_deg: 0, width_m: 0.8, depth_m: 0.7 };
  const sofa = { placement_id: "s", name: "Sofa", zone_id: null, x: 3, z: 4, rotation_deg: 0, width_m: 1.6, depth_m: 0.9 };
  const state = { room, zones: [zone], openings: [], placements: [chair, sofa] };
  const out = { x: 3, z: 2.5, rotation_deg: 30 };
  assert.equal(checkPlacement(state, chair, out).ok, false);                  // arranger rule
  assert.equal(checkPlacement(state, chair, out, { free: true }).ok, true);   // by hand
  assert.equal(zoneAfterMove(state, chair, out), null);
  assert.equal(zoneAfterMove(state, chair, { x: 1, z: 1, rotation_deg: 0 }), "Z1");
  assert.equal(checkPlacement(state, chair, { x: 3, z: 4, rotation_deg: 0 }, { free: true }).ok, false);   // onto the sofa
  assert.equal(checkPlacement(state, chair, { x: 3.9, z: 2, rotation_deg: 0 }, { free: true }).ok, false); // through a wall
});
