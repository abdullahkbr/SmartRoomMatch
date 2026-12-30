/** Existing objects in the room (sofa, plant, ...) as the 3D room reports them. */

const isPlaced = (o) =>
  o && o.x != null && o.z != null && o.width_m > 0 && o.depth_m > 0;

/** Objects that are obstacles: physical, and with a floor footprint. */
export function blockingObjects(objects) {
  return (objects || []).filter((o) => o.blocks && isPlaced(o));
}

/** Detections to ask the shopper to check; they are not obstacles. */
export function reviewObjects(objects) {
  return (objects || []).filter((o) => o.kind === "uncertain");
}

export function objectName(o) {
  const text = String(o?.label || "object");
  return text.charAt(0).toUpperCase() + text.slice(1);
}

/** Fields the layout endpoints accept for an obstacle. */
export function obstaclePayload(obstacles) {
  return (obstacles || []).filter(isPlaced).map((o) => ({
    id: o.id,
    label: o.label || "",
    x: o.x,
    z: o.z,
    width_m: o.width_m,
    depth_m: o.depth_m,
    clearance_m: Math.max(0, Math.min(1.5, Number(o.clearance_m) || 0)),
  }));
}

/** One short line for the room panel, or "" when there is nothing to say. */
export function objectNote(objects) {
  const blocking = blockingObjects(objects).length;
  const unsure = reviewObjects(objects).length;
  const parts = [];
  if (blocking) {
    parts.push(
      `${blocking} existing ${blocking === 1 ? "object is" : "objects are"} kept clear of (position estimated from the photo)`,
    );
  }
  if (unsure) {
    parts.push(`${unsure} unconfirmed ${unsure === 1 ? "object" : "objects"} outlined for you to check`);
  }
  return parts.join("; ");
}
