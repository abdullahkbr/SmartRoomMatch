import { ROUTES } from "../../../config.js";
import { apiFetch, apiUpload } from "./apiClient.js";

/** Upload a room image. */
export function uploadImage(file, category = null, filters = {}, opts = {}) {
  const fd = new FormData();
  fd.append("file", file);
  if (category) fd.append("category", category);
  if (filters.subcategory) fd.append("subcategory", filters.subcategory);
  if (filters.maxPrice) fd.append("max_price", String(filters.maxPrice));
  if (filters.color) fd.append("color", filters.color);
  if (filters.roomM) {
    const [w, l, h] = filters.roomM;
    fd.append("room_width_m", w.toFixed(3));
    fd.append("room_length_m", l.toFixed(3));
    if (h) fd.append("room_height_m", h.toFixed(3));
    fd.append("room_unit", filters.roomUnit || "m");
  }
  if (opts.progressId) fd.append("progress_id", opts.progressId);
  // No Content-Type header — browser sets multipart boundary automatically.
  return apiUpload(ROUTES.upload, fd, {
    onUploadProgress: opts.onUploadProgress,
    signal: opts.signal,
  });
}

/** The step a scan has reached: {stage, stages, done, failed}. */
export function fetchScanProgress(progressId) {
  return apiFetch(ROUTES.uploadProgress(progressId));
}

/** Recut a scan's occlusion layer after the shopper moves the piece. */
export function refreshOcclusion(uploadId, x, y) {
  return apiFetch(ROUTES.occlusion, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ upload_id: uploadId, x, y }),
  });
}
