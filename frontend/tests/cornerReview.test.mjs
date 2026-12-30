import test from "node:test";
import assert from "node:assert/strict";
import {
  DEFAULT_WALL_HINT,
  cornerNote,
  cornersMoved,
  reviewHint,
} from "../assets/js/utils/cornerReview.js";

const quad = [
  [100, 50],
  [500, 50],
  [500, 300],
  [100, 300],
];

test("identical corners are not moved, and sub-pixel jitter is ignored", () => {
  assert.equal(cornersMoved(quad, quad.map((p) => [...p])), false);
  assert.equal(cornersMoved(quad, quad.map(([x, y]) => [x + 0.4, y - 0.4])), false);
});

test("a corner moved by a pixel or more counts as moved", () => {
  const dragged = quad.map((p) => [...p]);
  dragged[2][0] += 1;
  assert.equal(cornersMoved(quad, dragged), true);
  assert.equal(cornersMoved(quad, quad, 0.5), false);
  assert.equal(cornersMoved(quad, dragged, 5), false);
});

test("unreadable corners count as moved rather than as the suggestion", () => {
  assert.equal(cornersMoved(null, quad), true);
  assert.equal(cornersMoved(quad, undefined), true);
  assert.equal(cornersMoved(quad, quad.slice(0, 3)), true);
  assert.equal(cornersMoved(quad, [[1, 2], null, [3, 4], [5, 6]]), true);
});

test("the review hint says what happened, why, and what to do", () => {
  const text = reviewHint([
    "73% of the floor the photo shows lies inside the suggested far wall, so it covers more than the wall.",
  ]);
  assert.match(text, /could not reliably find the far wall/);
  assert.match(text, /not been built from a guess/);
  assert.match(text, /Why: 73% of the floor/);
  assert.match(text, /Rebuild 3D room/);
});

test("the review hint copes with no reasons and with junk", () => {
  for (const input of [undefined, [], null, [""], ["  "], [42, null]]) {
    const text = reviewHint(input);
    assert.doesNotMatch(text, /Why:/);
    assert.match(text, /Drag the four dots/);
  }
  assert.match(reviewHint(["one", "two."]), /Why: one\. two\./);
});

test("the default hint is the plain placement instruction", () => {
  assert.match(DEFAULT_WALL_HINT, /Drag the four dots/);
  assert.doesNotMatch(DEFAULT_WALL_HINT, /could not/);
});

test("the corner note tells suggested corners from the shopper's own", () => {
  assert.equal(cornerNote("user"), "Far wall: corners placed by you.");
  for (const source of ["image_lines", "camera_model", "wall_detection", "floor_detection", "default"]) {
    const note = cornerNote(source);
    assert.match(note, /^Far wall: /);
    assert.match(note, /Adjust far wall/);
    assert.doesNotMatch(note, /placed by you/);
  }
  assert.match(cornerNote("camera_model"), /not measured/);
  assert.match(cornerNote("default"), /not detected/);
  assert.equal(cornerNote(undefined), "");
  assert.equal(cornerNote("something-new"), "");
});
