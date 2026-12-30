/**
 * Saved designs, owned by the signed-in customer, through the backend's existing routes
 * (backend/app/api/account.py). All require the session token (the shared API client attaches it,
 * and a 401 signs the customer out through the app's one handler):
 *
 *   GET    /api/account/designs        -> DesignSummary[] { id, name, upload_id, pieces, room, created_at, updated_at }, newest first, at most 50
 *   POST   /api/account/designs        body { name, upload_id, layout } -> DesignOut (201); 409 at 50 designs
 *   GET    /api/account/designs/{id}   -> DesignOut (summary + layout); 404 when not this customer's
 *   PUT    /api/account/designs/{id}   body { name? , layout? } -> DesignOut; 404 when not this customer's
 *   DELETE /api/account/designs/{id}   -> 204
 *
 * There is no thumbnail, preview image or colour in a summary: only what is listed above is shown.
 */
import type { ApiClient } from '../api/client';
import { ApiError } from '../api/errors';
import { routes } from '../api/routes';
import { parseLayout } from '../room/api';
import type { Room, SavedLayout } from '../room/types';

type Json = Record<string, unknown>;
const isObject = (v: unknown): v is Json => typeof v === 'object' && v !== null && !Array.isArray(v);
const UPLOAD_ID = /^[0-9a-f]{32}$/;

export interface DesignSummary {
  id: number;
  name: string;
  uploadId: string;
  /** Furniture pieces in the design. */
  pieces: number;
  room: Room | null;
  createdAt: string | null;
  updatedAt: string | null;
}

export interface Design extends DesignSummary {
  layout: SavedLayout;
}

export type DesignsApi = Pick<ApiClient, 'get' | 'post' | 'put' | 'delete'>;

const date = (v: unknown): string | null => (typeof v === 'string' && v ? v : null);

export function parseSummary(raw: unknown): DesignSummary | null {
  if (!isObject(raw)) return null;
  const id = raw.id;
  if (typeof id !== 'number' || !Number.isInteger(id) || id < 1 || typeof raw.name !== 'string' || typeof raw.upload_id !== 'string' || !UPLOAD_ID.test(raw.upload_id)) return null;
  const r = isObject(raw.room) ? raw.room : null;
  const w = typeof r?.width === 'number' ? r.width : 0, l = typeof r?.length === 'number' ? r.length : 0, h = typeof r?.height === 'number' ? r.height : 0;
  return {
    id,
    name: raw.name,
    uploadId: raw.upload_id,
    pieces: typeof raw.pieces === 'number' && raw.pieces >= 0 ? Math.floor(raw.pieces) : 0,
    room: w > 0 && l > 0 ? { width: w, length: l, height: h } : null,
    createdAt: date(raw.created_at),
    updatedAt: date(raw.updated_at),
  };
}

export function parseDesign(raw: unknown): Design | null {
  const summary = parseSummary(raw);
  if (!summary || !isObject(raw)) return null;
  const layout = parseLayout(raw.layout);
  return layout ? { ...summary, layout } : null;
}

const UNREADABLE = 'The server sent a design the app could not read.';

export async function listDesigns(api: DesignsApi): Promise<DesignSummary[]> {
  const raw = await api.get<unknown>(routes.account.designs);
  if (!Array.isArray(raw)) throw new ApiError('invalid_response', UNREADABLE);
  return raw.map(parseSummary).filter((d): d is DesignSummary => d !== null);
}

export async function getDesign(api: DesignsApi, id: number): Promise<Design> {
  const design = parseDesign(await api.get<unknown>(routes.account.design(id)));
  if (!design || design.id !== id) throw new ApiError('invalid_response', UNREADABLE);
  return design;
}

export async function createDesign(api: DesignsApi, input: { name: string; uploadId: string; layout: SavedLayout }): Promise<Design> {
  const design = parseDesign(await api.post<unknown>(routes.account.designs, { name: input.name, upload_id: input.uploadId, layout: input.layout }));
  if (!design) throw new ApiError('invalid_response', UNREADABLE);
  return design;
}

/** Rename and/or replace the layout of one design. At least one of the two. */
export async function updateDesign(api: DesignsApi, id: number, patch: { name?: string; layout?: SavedLayout }): Promise<Design> {
  const design = parseDesign(await api.put<unknown>(routes.account.design(id), patch));
  if (!design || design.id !== id) throw new ApiError('invalid_response', UNREADABLE);
  return design;
}

export async function deleteDesign(api: DesignsApi, id: number): Promise<void> {
  await api.delete<unknown>(routes.account.design(id));
}

// ── Names ────────────────────────────────────────────────────────────────────

/** The name as the server will keep it (spaces collapsed), or an error: 1 to 100 characters, no control characters. */
export function cleanDesignName(value: string): { ok: true; name: string } | { ok: false; error: string } {
  const name = value.split(/\s+/).filter(Boolean).join(' ');
  // eslint-disable-next-line no-control-regex
  if (name.length < 1 || name.length > 100 || /[\u0000-\u001f\u007f]/.test(name)) return { ok: false, error: 'Enter a design name of 1 to 100 characters.' };
  return { ok: true, name };
}

/** A name for a new design when the customer has not typed one. */
export const defaultDesignName = (now: Date = new Date()): string => `Room design, ${now.toLocaleDateString('en-GB', { day: 'numeric', month: 'short', year: 'numeric' })}`;

/** "4.2 × 5.1 m", or "" when the design has no room size. */
export const roomText = (room: Room | null): string => (room ? `${room.width.toFixed(1)} × ${room.length.toFixed(1)} m` : '');
