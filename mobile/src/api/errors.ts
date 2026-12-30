/**
 * One error type for every failed request, built from the shapes the RoomFit
 * backend actually sends (see frontend/assets/js/api/apiClient.js, which does the same):
 *
 *   { "error": { "code", "message", "details" } }     the backend's own errors
 *   { "detail": "text" }                               FastAPI HTTPException
 *   { "detail": [ { "loc": [...], "msg": "..." } ] }   FastAPI validation (HTTP 422)
 */
export interface ApiErrorDetails {
  /** Per-field messages for a validation error, keyed by field name. */
  fields?: Record<string, string>;
  [key: string]: unknown;
}

export type ApiErrorCode =
  | 'network_error' // the server could not be reached at all
  | 'timeout'
  | 'aborted'
  | 'invalid_response' // a success status with a body that is not JSON
  | 'validation_error'
  | 'request_failed'
  | 'unknown'
  | (string & {}); // the backend's own codes pass through

export class ApiError extends Error {
  readonly code: ApiErrorCode;
  readonly status: number;
  readonly details: ApiErrorDetails;

  constructor(code: ApiErrorCode, message: string, status = 0, details: ApiErrorDetails = {}) {
    super(message);
    this.name = 'ApiError';
    this.code = code;
    this.status = status;
    this.details = details;
    Object.setPrototypeOf(this, ApiError.prototype); // instanceof works after transpiling
  }

  /** The request never got an answer (no network, wrong address, firewall, timeout). */
  get isConnectionProblem(): boolean {
    return this.code === 'network_error' || this.code === 'timeout';
  }

  /** The session is missing or over (for the future sign-in). */
  get isUnauthorized(): boolean {
    return this.status === 401;
  }
}

export const isApiError = (value: unknown): value is ApiError => value instanceof ApiError;

const prettyField = (field: string): string => {
  const last = field.split('.').pop() ?? field;
  const words = last.replace(/^customer_/, '').replace(/_/g, ' ');
  return words.charAt(0).toUpperCase() + words.slice(1);
};

interface ErrorBody {
  error?: { code?: string; message?: string; details?: ApiErrorDetails };
  detail?: unknown;
}

/** Turn whatever the backend sent into an ApiError. */
export function toApiError(body: unknown, status: number): ApiError {
  const b = (body && typeof body === 'object' ? body : {}) as ErrorBody;

  if (b.error && typeof b.error === 'object') {
    const e = b.error;
    return new ApiError(e.code ?? 'request_failed', e.message ?? `Request failed (HTTP ${status}).`, status, e.details ?? {});
  }

  if (typeof b.detail === 'string') {
    return new ApiError('request_failed', b.detail, status);
  }

  if (Array.isArray(b.detail) && b.detail.length) {
    const fields: Record<string, string> = {};
    const parts = b.detail.map((d: { loc?: unknown[]; msg?: unknown }) => {
      // loc is ["body", "field", ...]: the first entry is where it came from.
      const field = Array.isArray(d.loc) ? d.loc.slice(1).join('.') : '';
      const msg = String(d.msg ?? 'Invalid value').replace(/^Value error,\s*/, '');
      if (field) fields[field] = msg;
      return field ? `${prettyField(field)}: ${msg}` : msg;
    });
    return new ApiError('validation_error', parts.join(' · '), status, { fields });
  }

  return new ApiError('unknown', `Request failed (HTTP ${status}).`, status);
}
