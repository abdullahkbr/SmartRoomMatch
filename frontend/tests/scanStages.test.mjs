// node --test frontend/tests/scanStages.test.mjs
// Scanner progress: real stages only, monotonic, 100% only when finished.
import { test } from "node:test";
import assert from "node:assert/strict";
import { STEPS, advance, describe, initialProgress, stepOfStage } from "../assets/js/utils/scanStages.js";

const run = (events) => events.reduce(advance, initialProgress());

test("every backend stage maps to a step, in pipeline order", () => {
  const order = ["queued", "validating", "detecting", "mapping", "recommending", "finishing"];
  const steps = order.map(stepOfStage);
  assert.ok(steps.every((s) => s >= 1));
  assert.deepEqual([...steps].sort((a, b) => a - b), steps);
  assert.equal(stepOfStage("nonsense"), -1);
});

test("upload progress moves within step 1 only, from bytes sent", () => {
  assert.equal(describe(run([{ type: "upload", fraction: 0.5 }])).percent, Math.floor((0.5 / STEPS.length) * 100));
  const s = run([{ type: "upload", fraction: 0.8 }, { type: "upload", fraction: 0.3 }]);
  assert.equal(s.upload, 0.8);                          // never backwards
  assert.match(describe(s).detail, /80% of the photo sent/);
});

test("percentages never decrease and stay below 100 until done", () => {
  const events = [
    { type: "upload", fraction: 0.2 }, { type: "upload", fraction: 1 },
    { type: "stage", stage: "queued" }, { type: "stage", stage: "validating" },
    { type: "stage", stage: "detecting" }, { type: "stage", stage: "validating" },  // late, ignored
    { type: "stage", stage: "mapping" }, { type: "upload", fraction: 0.1 },          // stale, ignored
    { type: "stage", stage: "recommending" }, { type: "stage", stage: "finishing" },
    { type: "stage", stage: "done" },
  ];
  let s = initialProgress();
  let last = -1;
  for (const e of events) {
    s = advance(s, e);
    const p = describe(s).percent;
    assert.ok(p >= last, `${p} after ${last} on ${JSON.stringify(e)}`);
    assert.ok(p < 100);
    last = p;
  }
  assert.equal(describe(advance(s, { type: "done" })).percent, 100);
});

test("the server saying done is not the end: results must be shown first", () => {
  const s = run([{ type: "stage", stage: "done" }]);
  assert.equal(s.status, "running");
  assert.equal(describe(s).label, "Preparing your results");
});

test("failed and cancelled are final; later events change nothing", () => {
  const failed = run([{ type: "stage", stage: "mapping" }, { type: "failed" }, { type: "stage", stage: "recommending" }, { type: "done" }]);
  assert.equal(failed.status, "failed");
  assert.equal(describe(failed).label, "Mapping the floor and empty spaces");   // where it stopped
  assert.equal(run([{ type: "stage", stage: "failed" }]).status, "failed");
  assert.equal(run([{ type: "cancelled" }, { type: "done" }]).status, "cancelled");
});

test("steps are numbered for the shopper", () => {
  const d = describe(run([{ type: "stage", stage: "detecting" }]));
  assert.equal(d.stepNumber, 3);
  assert.equal(d.total, STEPS.length);
  assert.match(describe(run([{ type: "stage", stage: "queued" }])).detail, /previous scan/);
});
