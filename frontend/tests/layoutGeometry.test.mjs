// node --test frontend/tests/layoutGeometry.test.mjs
// Zone containment and the conflicts a zone edit can leave behind.
import { test } from "node:test";
import assert from "node:assert/strict";
import {
  checkPlacement, placementConflicts, zoneContaining, footprint, checkZone,
} from "../assets/js/utils/layoutGeometry.js";

const room = { width: 4, length: 5, height: 2.7 };
const zone = (id, x, z, w, d) => ({ id, x, z, width_m: w, depth_m: d });
const piece = (id, zoneId, x, z, w = 1, d = 1) => ({
  placement_id: id, product_id: 1, name: `Piece ${id}`, subcategory: "armchairs",
  zone_id: zoneId, x, z, rotation_deg: 0, width_m: w, depth_m: d, height_m: 0.8, price: 1,
});
const state = (zones, placements, openings = []) => ({ room, zones, placements, openings });

test("a zoned piece may move into another zone but not out of all zones", () => {
  const s = state([zone("Z1", 0, 0, 2, 2), zone("Z2", 2.5, 0, 1.5, 2)], [piece("f1", "Z1", 1, 1)]);
  assert.equal(checkPlacement(s, s.placements[0], { x: 3.2, z: 1, rotation_deg: 0 }).ok, true);
  const out = checkPlacement(s, s.placements[0], { x: 1, z: 3.5, rotation_deg: 0 });
  assert.equal(out.ok, false);
  assert.match(out.reason, /empty spaces/);
});

test("a piece added with no zone is held only to the room", () => {
  const s = state([zone("Z1", 0, 0, 2, 2)], [piece("f1", null, 1, 3.5)]);
  assert.equal(checkPlacement(s, s.placements[0]).ok, true);
});

test("zoneContaining needs the whole footprint inside", () => {
  const s = state([zone("Z1", 0, 0, 2, 2)], []);
  assert.equal(zoneContaining(s, footprint(piece("a", "Z1", 1, 1)))?.id, "Z1");
  assert.equal(zoneContaining(s, footprint(piece("b", "Z1", 1.8, 1))), null);
});

test("shrinking or deleting a zone flags its furniture with a reason", () => {
  const p = piece("f1", "Z1", 1, 1, 1.2, 1.2);
  assert.deepEqual(placementConflicts(state([zone("Z1", 0, 0, 2, 2)], [p])), []);
  const shrunk = placementConflicts(state([zone("Z1", 0, 0, 1, 1)], [p]));
  assert.equal(shrunk.length, 1);
  assert.match(shrunk[0].reason, /empty spaces/);
  const gone = placementConflicts(state([zone("Z2", 3, 3, 1, 1)], [p]));
  assert.match(gone[0].reason, /Z1\) was removed/);
});

test("overlapping pieces are reported as conflicts", () => {
  const s = state([zone("Z1", 0, 0, 3, 3)], [piece("f1", "Z1", 1, 1), piece("f2", "Z1", 1.5, 1)]);
  assert.equal(placementConflicts(s).length, 2);
});

test("zones cannot leave the room or overlap", () => {
  const s = state([zone("Z1", 0, 0, 2, 2)], []);
  assert.equal(checkZone(s, zone("Z2", 3.5, 0, 1, 1)).ok, false);
  assert.equal(checkZone(s, zone("Z2", 1.5, 1.5, 1, 1)).ok, false);
  assert.equal(checkZone(s, zone("Z2", 2.5, 2.5, 1, 1)).ok, true);
});
