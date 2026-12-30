import { ROUTES } from "../../../config.js";
import { apiFetch } from "./apiClient.js";

/** 3D room view API. */

/** Pre-filled back-wall corners for a scanned photo. */
export function suggestCorners(uploadId, dims = {}) {
  const params = new URLSearchParams();
  if (dims.width && dims.height) {
    params.set("unit", dims.unit || "m");
    params.set("width", String(dims.width));
    params.set("height", String(dims.height));
    if (dims.length) params.set("length", String(dims.length));
  }
  const query = params.toString();
  return apiFetch(ROUTES.room3dSuggest(uploadId) + (query ? `?${query}` : ""));
}

/** Build the textured room at real size. back_wall_corners:number[][], vanishing_point?:number[]}} body */
export function buildRoom(body) {
  return apiFetch(ROUTES.room3d, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
}

/** Fill the zones with furniture that fits. */
export function autoLayout(body) {
  return apiFetch(ROUTES.layoutAuto, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
}

/** Products that physically fit each zone, best first, with the reason each fits. */
export function recommendForZones(body) {
  return apiFetch(ROUTES.layoutRecommend, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
}

/** Zone fields the layout endpoints accept (they reject unknown shapes). */
export function zonePayload(zones) {
  return (zones || []).map(({ id, x, z, width_m, depth_m, source }) => ({
    id,
    x,
    z,
    width_m,
    depth_m,
    source: ["auto", "assumed", "manual"].includes(source) ? source : "auto",
  }));
}

/** Save the editor's whole state for this scan. */
export function saveLayout(uploadId, layout) {
  return apiFetch(ROUTES.layoutSaved(uploadId), {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ layout }),
  });
}

/** A previously saved layout, or null when there is none. */
export async function loadLayout(uploadId) {
  try {
    const res = await apiFetch(ROUTES.layoutSaved(uploadId));
    return res?.layout ?? null;
  } catch {
    return null;
  }
}
