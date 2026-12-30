// node --test frontend/tests/existingObjects.test.mjs
// Existing room objects as obstacles, and the door/window rules the editor shares with the layout service.
import { test } from "node:test";
import assert from "node:assert/strict";
import {
  blockingObjects, reviewObjects, obstaclePayload, objectNote, objectName,
} from "../assets/js/utils/roomObjects.js";
import {
  checkPlacement, checkZone, placementConflicts, doorSwings, windowStrips, findFreeSpot,
  DOOR_CLEAR_M, WINDOW_DEPTH_M,
} from "../assets/js/utils/layoutGeometry.js";

const room = { width: 4, length: 5, height: 2.7 };
const sofa = {
  id: "O1", label: "sofa", kind: "physical", blocks: true, estimated: true,
  x: 0, z: 0, width_m: 1.8, depth_m: 0.9, height_m: 0.85, clearance_m: 0.45,
};
const piece = (id, x, z, w = 0.5, d = 0.5) => ({
  placement_id: id, product_id: 1, name: `Piece ${id}`, subcategory: "end_tables",
  zone_id: null, x, z, rotation_deg: 0, width_m: w, depth_m: d, height_m: 0.5, price: 1,
});
const state = (over = {}) => ({ room, zones: [], placements: [], openings: [], obstacles: [], ...over });

test("only a placed physical object blocks; pictures, doubts and unplaced ones do not", () => {
  const objects = [
    sofa,
    { ...sofa, id: "O2", kind: "uncertain", blocks: false },
    { ...sofa, id: "O3", kind: "wall_picture", blocks: false, x: null, z: null },
    { ...sofa, id: "O4", blocks: true, x: null, z: null },
  ];
  assert.deepEqual(blockingObjects(objects).map((o) => o.id), ["O1"]);
  assert.deepEqual(reviewObjects(objects).map((o) => o.id), ["O2"]);
  assert.deepEqual(blockingObjects(undefined), []);
});

test("furniture cannot be placed on an existing object", () => {
  const s = state({ obstacles: [sofa] });
  const p = piece("f1", 0.5, 0.3);
  const check = checkPlacement(s, p, p, { free: true });
  assert.equal(check.ok, false);
  assert.match(check.reason, /overlap the existing sofa/);
});

test("furniture cannot stand in an object's walking space, and the reason says how much", () => {
  const s = state({ obstacles: [sofa] });
  const p = piece("f1", 0.5, 1.35);                  // 0.1 m beyond the sofa's front edge
  const check = checkPlacement(s, p, p, { free: true });
  assert.equal(check.ok, false);
  assert.match(check.reason, /too close to the existing sofa.*45 cm/);
  const far = piece("f2", 0.5, 2.2);
  assert.equal(checkPlacement(s, far, far, { free: true }).ok, true);
});

test("an object that does not block (a picture, a doubt) never refuses a placement", () => {
  const s = state({ obstacles: [{ ...sofa, blocks: false, kind: "uncertain" }] });
  const p = piece("f1", 0.5, 0.3);
  assert.equal(checkPlacement(s, p, p, { free: true }).ok, true);
});

test("a door's swing is at least 90 cm, like the layout service", () => {
  assert.equal(DOOR_CLEAR_M, 0.9);
  const door = { type: "door", wall: "back", x: 1, y: 0, w: 0.7, h: 2 };
  const [swing] = doorSwings([door], room);
  assert.equal(swing.z1, 0.9);
  const s = state({ openings: [door] });
  const p = piece("f1", 1.3, 0.8, 0.4, 0.4);          // inside the 0.9 m sweep, outside a 0.7 m one
  assert.equal(checkPlacement(s, p, p, { free: true }).ok, false);
  assert.match(checkPlacement(s, p, p, { free: true }).reason, /block a door/);
});

test("the floor in front of a window is kept free", () => {
  assert.equal(WINDOW_DEPTH_M, 0.6);
  const win = { type: "window", wall: "left", x: 1, y: 1, w: 1.2, h: 1.1 };
  assert.deepEqual(windowStrips([win], room), [{ x0: 0, z0: 1, x1: 0.6, z1: 2.2 }]);
  const s = state({ openings: [win] });
  const blocked = piece("f1", 0.4, 1.5);
  assert.equal(checkPlacement(s, blocked, blocked, { free: true }).ok, false);
  assert.match(checkPlacement(s, blocked, blocked, { free: true }).reason, /window/);
  const clear = piece("f2", 2.0, 1.5);
  assert.equal(checkPlacement(s, clear, clear, { free: true }).ok, true);
});

test("a piece already standing too near an object is flagged again after any change", () => {
  const s = state({ obstacles: [sofa], placements: [piece("f1", 0.5, 1.35)] });
  const conflicts = placementConflicts(s);
  assert.equal(conflicts.length, 1);
  assert.match(conflicts[0].reason, /existing sofa/);
});

test("a zone cannot be drawn over an existing object", () => {
  const s = state({ obstacles: [sofa] });
  const bad = checkZone(s, { id: "Z9", x: 0.5, z: 0.2, width_m: 1, depth_m: 1 });
  assert.equal(bad.ok, false);
  assert.match(bad.reason, /existing sofa/);
  assert.equal(checkZone(s, { id: "Z9", x: 2.5, z: 2, width_m: 1, depth_m: 1 }).ok, true);
});

test("the free-spot search steps around objects", () => {
  const s = state({ obstacles: [sofa] });
  const product = { ...piece("p", 0, 0, 0.5, 0.5), placement_id: undefined };
  const spot = findFreeSpot(s, product);
  assert.ok(spot);
  const at = { ...product, placement_id: "n", ...spot };
  assert.equal(checkPlacement(s, at, at, { free: true }).ok, true);
});

test("without obstacles or windows the editor behaves as before", () => {
  const s = { room, zones: [], placements: [], openings: undefined };
  const p = piece("f1", 0.5, 0.3);
  assert.equal(checkPlacement(s, p, p, { free: true }).ok, true);
});

test("the obstacle payload matches what the layout endpoints accept", () => {
  const payload = obstaclePayload([sofa, { ...sofa, id: "O2", x: null }, { ...sofa, id: "O3", clearance_m: 9 }]);
  assert.equal(payload.length, 2);
  assert.deepEqual(Object.keys(payload[0]).sort(), ["clearance_m", "depth_m", "id", "label", "width_m", "x", "z"]);
  assert.equal(payload[1].clearance_m, 1.5);
});

test("the room note says what was kept clear of and what needs checking", () => {
  assert.equal(objectNote([]), "");
  const note = objectNote([sofa, { ...sofa, id: "O2", kind: "uncertain", blocks: false }]);
  assert.match(note, /1 existing object is kept clear of/);
  assert.match(note, /1 unconfirmed object outlined/);
  assert.equal(objectName({ label: "potted plant" }), "Potted plant");
});
