/** scanStages.js — the scanner's progress steps, from real events only. */

/** The steps the shopper sees, in pipeline order. `server` lists the
 *  backend stage names that belong to each step. */
export const STEPS = [
  { key: "upload", label: "Uploading your photo", server: [] },
  { key: "check", label: "Checking your photo", server: ["queued", "validating"] },
  { key: "detect", label: "Spotting furniture already in the room", server: ["detecting"] },
  { key: "map", label: "Mapping the floor and empty spaces", server: ["mapping"] },
  { key: "recommend", label: "Finding furniture that fits", server: ["recommending"] },
  { key: "finish", label: "Preparing your results", server: ["finishing"] },
];

/** Plain-language detail for a server stage, where it says more than the step. */
const DETAIL = {
  queued: "Waiting for the previous scan to finish.",
  validating: "Making sure the photo can be read.",
  detecting: "Looking for markers and the furniture in the photo.",
  mapping: "Finding the floor, walls and free space. This is the longest step.",
  recommending: "Checking which catalogue pieces fit each empty space.",
  finishing: "Putting your results together.",
};

/** Step index (0-based) for a server stage name; -1 if unknown. */
export function stepOfStage(stage) {
  return STEPS.findIndex((s) => s.server.includes(stage));
}

/** A fresh progress state for one scan. */
export function initialProgress() {
  return { step: 0, upload: 0, stage: null, status: "running" };
}

/**
 * Apply one event; never moves backwards and never leaves a finished state.
 *   {type: "upload", fraction}   bytes sent (0..1)
 *   {type: "stage", stage}       a server stage name
 *   {type: "done"}               results received and shown
 *   {type: "failed"} / {type: "cancelled"}
 */
export function advance(state, event) {
  if (state.status !== "running") return state;
  switch (event.type) {
    case "upload": {
      const fraction = Math.min(1, Math.max(state.upload, Number(event.fraction) || 0));
      return state.step === 0 ? { ...state, upload: fraction } : state;
    }
    case "stage": {
      if (event.stage === "done") return advance(state, { type: "stage", stage: "finishing" });
      if (event.stage === "failed") return { ...state, status: "failed" };
      const step = stepOfStage(event.stage);
      if (step < 0 || step < state.step) return state;
      if (step === state.step && state.stage === event.stage) return state;
      // The server only reports once the whole upload has arrived.
      return { ...state, step, stage: event.stage, upload: 1 };
    }
    case "done":
      return { ...state, step: STEPS.length, upload: 1, stage: "done", status: "done" };
    case "failed":
      return { ...state, status: "failed" };
    case "cancelled":
      return { ...state, status: "cancelled" };
    default:
      return state;
  }
}

/** What to show for a state: whole percent, "Step n of N", label and detail. */
export function describe(state) {
  const n = STEPS.length;
  const done = state.status === "done";
  const finished = done ? n : state.step + (state.step === 0 ? state.upload : 0);
  const percent = done ? 100 : Math.min(99, Math.floor((finished / n) * 100));
  const index = Math.min(state.step, n - 1);
  const step = STEPS[index];
  let detail = DETAIL[state.stage] || "";
  if (index === 0 && !done) detail = `${Math.round(state.upload * 100)}% of the photo sent.`;
  return {
    percent,
    stepNumber: done ? n : index + 1,
    total: n,
    label: done ? "Analysis complete" : step.label,
    detail: done ? "Your results are below." : detail,
  };
}
