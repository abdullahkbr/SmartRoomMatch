/**
 * Room analysis through the backend's existing scanner (backend/app/api/upload.py):
 *
 *   POST /api/upload   multipart: file, and optionally category, progress_id (and others the app does not send)
 *     -> UploadResponse { upload_id, original_image_url, processed_image_url, markers, scene_analysis, message, ... }
 *        The reply comes when the analysis is finished: there is no job to poll for the result.
 *   GET  /api/upload/progress/{progress_id}
 *     -> { stage, stages[], done, failed }   which step the running scan has reached
 *
 * Only what these replies contain is shown. Every part of scene_analysis other
 * than the fields read below is ignored, and any block that is missing is simply absent.
 */
import { ApiError, isApiError } from '../api/errors';
import type { ApiClient, UploadFile } from '../api/client';
import { routes } from '../api/routes';

type Json = Record<string, unknown>;
const isObject = (v: unknown): v is Json => typeof v === 'object' && v !== null && !Array.isArray(v);
const num = (v: unknown): number | null => (typeof v === 'number' && Number.isFinite(v) ? v : null);
const str = (v: unknown): string => (typeof v === 'string' ? v : '');
const optStr = (v: unknown): string | null => (typeof v === 'string' && v.trim() ? v : null);

// ── The result ───────────────────────────────────────────────────────────────

export interface Recommendation {
  id: number;
  name: string;
  category: string;
  subcategory: string;
  price: number;
  imageUrl: string;
  stock: number;
  /** "fits" | "tight" | "too_large", when the backend could judge. */
  fitStatus: string | null;
  fitWarning: string | null;
  oversized: boolean;
  widthCm: number | null;
  depthCm: number | null;
  heightCm: number | null;
}

export interface DetectedObject {
  label: string;
  kind: string;
  /** As the backend sent it. */
  confidence: number | null;
}

export interface RoomSpace {
  mode: string;
  isMetricReliable: boolean;
  guidance: string;
  lengthCm: number | null;
  widthCm: number | null;
  marginPct: number | null;
  warnings: string[];
}

export interface ScanResult {
  uploadId: string;
  /** Paths on the backend ("/uploads/...", "/processed/..."), turned into addresses by the screen. */
  originalPath: string;
  processedPath: string;
  message: string;
  markers: { found: boolean; count: number };
  quality: { status: string; message: string } | null;
  roomSpace: RoomSpace | null;
  objects: DetectedObject[];
  recommendations: Recommendation[];
}

const UPLOAD_ID = /^[0-9a-f]{32}$/;

function parseRecommendation(raw: unknown): Recommendation | null {
  if (!isObject(raw)) return null;
  const id = num(raw.id);
  const price = num(raw.price);
  if (id === null || !Number.isInteger(id) || id < 1 || price === null || !str(raw.name)) return null;
  return {
    id,
    name: str(raw.name),
    category: str(raw.category),
    subcategory: str(raw.subcategory),
    price,
    imageUrl: str(raw.image_url),
    stock: num(raw.stock) ?? 0,
    fitStatus: optStr(raw.fit_status),
    fitWarning: optStr(raw.fit_warning),
    oversized: raw.oversized === true,
    widthCm: num(raw.width_cm),
    depthCm: num(raw.depth_cm),
    heightCm: num(raw.height_cm),
  };
}

function parseRoomSpace(raw: unknown): RoomSpace | null {
  if (!isObject(raw) || typeof raw.calibration_mode !== 'string') return null;
  const dims = isObject(raw.dimensions) ? raw.dimensions : null;
  return {
    mode: raw.calibration_mode,
    isMetricReliable: raw.is_metric_reliable === true,
    guidance: str(raw.user_guidance_message),
    lengthCm: dims ? num(dims.length_cm) : null,
    widthCm: dims ? num(dims.width_cm) : null,
    marginPct: dims ? num(dims.margin_of_error_pct) : null,
    warnings: Array.isArray(raw.warnings) ? raw.warnings.filter((w): w is string => typeof w === 'string' && w !== '') : [],
  };
}

/** The scan from the server's reply, or null when it is not clearly one. */
export function parseScan(raw: unknown): ScanResult | null {
  if (!isObject(raw) || typeof raw.upload_id !== 'string' || !UPLOAD_ID.test(raw.upload_id)) return null;
  if (!isObject(raw.scene_analysis)) return null;
  const sa = raw.scene_analysis;
  const markers = isObject(raw.markers) ? raw.markers : {};
  const quality = isObject(sa.image_quality) && typeof sa.image_quality.status === 'string' ? { status: sa.image_quality.status, message: str(sa.image_quality.message) } : null;
  return {
    uploadId: raw.upload_id,
    originalPath: str(raw.original_image_url),
    processedPath: str(raw.processed_image_url),
    message: str(raw.message),
    markers: { found: markers.found === true, count: num(markers.count) ?? 0 },
    quality,
    roomSpace: parseRoomSpace(sa.room_space),
    objects: Array.isArray(sa.objects)
      ? sa.objects.filter(isObject).filter((o) => str(o.label)).map((o) => ({ label: str(o.label), kind: str(o.kind), confidence: num(o.confidence) }))
      : [],
    recommendations: Array.isArray(sa.recommendations) ? sa.recommendations.map(parseRecommendation).filter((r): r is Recommendation => r !== null) : [],
  };
}

// ── Sending ──────────────────────────────────────────────────────────────────

/** An id the app invents so it can ask how the scan is going: 32 hex characters (the backend wants 8–64 letters, digits or "-"). */
export function newProgressId(random: () => number = Math.random): string {
  let id = '';
  for (let i = 0; i < 32; i++) id += Math.floor(random() * 16).toString(16);
  return id;
}

export interface UploadHandlers {
  signal?: AbortSignal;
  /** 0 to 1: the share of the photo the phone has actually sent. */
  onUploadProgress?: (fraction: number) => void;
}

export type ScanApi = Pick<ApiClient, 'upload' | 'get'>;

/** Sends the photo and waits for the finished analysis. One attempt: the app never retries by itself. */
export async function uploadScan(
  api: ScanApi,
  file: UploadFile,
  options: { category?: string | null; color?: string | null; roomM?: [number, number, number | null] | null; roomUnit?: 'ft' | 'm'; progressId: string } & UploadHandlers,
): Promise<ScanResult> {
  const [w, l, h] = options.roomM ?? [];
  const raw = await api.upload<unknown>(routes.upload, file, {
    fields: {
      category: options.category || undefined,
      color: options.color || undefined,
      // The same fields the website sends: the size in metres, and the unit it was typed in.
      room_width_m: w ? w.toFixed(3) : undefined,
      room_length_m: l ? l.toFixed(3) : undefined,
      room_height_m: h ? h.toFixed(3) : undefined,
      room_unit: w ? options.roomUnit || 'm' : undefined,
      progress_id: options.progressId,
    },
    signal: options.signal,
    onProgress: options.onUploadProgress,
  });
  const scan = parseScan(raw);
  if (!scan) throw new ApiError('invalid_response', 'The server sent an analysis the app could not read.');
  return scan;
}

export interface ScanStage {
  stage: string;
  /** The server's full ordered list of steps. */
  stages: string[];
  done: boolean;
  failed: boolean;
}

/** Which step the scan has reached, or null when the server does not know the scan (yet) or the call failed. */
export async function fetchStage(api: Pick<ApiClient, 'get'>, progressId: string): Promise<ScanStage | null> {
  try {
    const raw = await api.get<unknown>(routes.uploadProgress(progressId), { auth: false });
    if (!isObject(raw) || typeof raw.stage !== 'string' || !Array.isArray(raw.stages)) return null;
    return { stage: raw.stage, stages: raw.stages.filter((s): s is string => typeof s === 'string'), done: raw.done === true, failed: raw.failed === true };
  } catch {
    return null;
  }
}

const STAGE_TEXT: Record<string, string> = {
  queued: 'Waiting for the scan before yours…',
  validating: 'Checking your photo…',
  detecting: 'Looking for markers and furniture…',
  mapping: 'Mapping the floor, walls and free space…',
  recommending: 'Choosing furniture that suits the room…',
  finishing: 'Putting your results together…',
  done: 'Done.',
};

export const stageText = (stage: string): string => STAGE_TEXT[stage] ?? 'Analysing your room…';

/** "Step 3 of 6" from the server's own list (the end states are not steps). */
export function stageStep(stage: string, stages: readonly string[]): { step: number; of: number } | null {
  const steps = stages.filter((s) => s !== 'done');
  const index = steps.indexOf(stage);
  return index < 0 ? null : { step: index + 1, of: steps.length };
}

// ── Failures ─────────────────────────────────────────────────────────────────

export type ScanFailure = { kind: 'cancelled' } | { kind: 'offline' | 'timeout' | 'rejected' | 'server' | 'unreadable'; message: string };

export function classifyScanError(error: unknown): ScanFailure {
  if (!isApiError(error)) return { kind: 'server', message: 'Something went wrong while analysing the photo. Please try again.' };
  if (error.code === 'aborted') return { kind: 'cancelled' };
  if (error.code === 'network_error') return { kind: 'offline', message: 'Could not reach RoomFit. Check your connection and try again.' };
  if (error.code === 'timeout') return { kind: 'timeout', message: 'The analysis took too long. Please try again, perhaps with a smaller photo.' };
  if (error.code === 'invalid_response') return { kind: 'unreadable', message: error.message };
  if (error.status === 401) return { kind: 'rejected', message: 'Your session has ended. Please sign in again.' };
  if (error.status === 429) return { kind: 'rejected', message: error.message || 'Too many scans. Please wait a moment and try again.' };
  // The server looked at the photo and refused it (wrong type, too large, not a readable image).
  if (error.status >= 400 && error.status < 500) return { kind: 'rejected', message: error.message };
  return { kind: 'server', message: 'The RoomFit server could not analyse this photo. Please try again in a moment.' };
}

// ── Wording ──────────────────────────────────────────────────────────────────

export function fitLabel(status: string | null): { text: string; tone: 'good' | 'warn' | 'bad' } | null {
  if (status === 'fits') return { text: 'Fits the free space', tone: 'good' };
  if (status === 'tight') return { text: 'A tight fit', tone: 'warn' };
  if (status === 'too_large') return { text: 'Too large for the free space', tone: 'bad' };
  return null;
}

/** "about 420 × 310 cm", only for a measurement the backend gives. */
export function describeRoomSize(space: RoomSpace): string | null {
  if (space.lengthCm === null || space.widthCm === null) return null;
  const size = `${Math.round(space.lengthCm)} × ${Math.round(space.widthCm)} cm`;
  const margin = space.marginPct !== null ? ` (±${Math.round(space.marginPct)}%)` : '';
  return `${space.isMetricReliable ? 'About' : 'Rough estimate:'} ${size}${margin}`;
}
