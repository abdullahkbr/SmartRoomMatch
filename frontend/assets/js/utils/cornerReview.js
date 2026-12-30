/** Far-wall corner review helpers (pure, no DOM). */

/** Shown above the corner picker when the corners are the shopper's to place. */
export const DEFAULT_WALL_HINT =
  "Drag the four dots onto the corners of the far wall: where it meets the ceiling and the floor. Dots may sit outside the photo when a corner is out of frame.";

const REVIEW_INTRO =
  "We could not reliably find the far wall in this photo, so your 3D room has not been built from a guess. The dots show only a starting position.";

/** The picker hint when the corners need the shopper's review. */
export function reviewHint(reasons = []) {
  const why = (Array.isArray(reasons) ? reasons : [])
    .filter((r) => typeof r === "string" && r.trim())
    .map((r) => r.trim().replace(/\.?$/, "."));
  const reasonText = why.length ? ` Why: ${why.join(" ")}` : "";
  return `${REVIEW_INTRO}${reasonText} Drag the four dots onto the corners of the far wall (where it meets the ceiling and the floor), then press “Rebuild 3D room”.`;
}

/** True when the shopper has moved any corner away from where it was suggested. */
export function cornersMoved(suggested, current, tolerancePx = 1) {
  if (
    !Array.isArray(suggested) ||
    !Array.isArray(current) ||
    suggested.length !== 4 ||
    current.length !== 4
  ) {
    return true;
  }
  return !current.every(
    (p, i) =>
      Array.isArray(p) &&
      Array.isArray(suggested[i]) &&
      Math.abs(p[0] - suggested[i][0]) < tolerancePx &&
      Math.abs(p[1] - suggested[i][1]) < tolerancePx,
  );
}

/** One line saying where the far wall came from, so the shopper can tell a suggestion from their own placement. */
export function cornerNote(source) {
  const fix = " Not right? Use “Adjust far wall”.";
  switch (source) {
    case "user":
      return "Far wall: corners placed by you.";
    case "image_lines":
      return `Far wall: found automatically from the photo's lines.${fix}`;
    case "camera_model":
      return `Far wall: estimated from your room size and a typical phone camera, not measured.${fix}`;
    case "wall_detection":
    case "floor_detection":
      return `Far wall: estimated from the detected walls and floor, not measured.${fix}`;
    case "default":
      return `Far wall: a starting guess, not detected.${fix}`;
    default:
      return "";
  }
}
