/**
 * A small typed HTTP client for the RoomFit backend.
 *
 * - GET / POST / PUT / PATCH / DELETE with JSON in and out.
 * - Multipart file upload with progress (fetch cannot report upload progress, so
 *   uploads use XMLHttpRequest, as the website's own client does).
 * - Every failure is an ApiError; callers never see a raw fetch error.
 * - The base URL is a parameter, so moving to HTTPS hosting is a configuration change.
 * - A Bearer token is attached when a token provider is given and returns one.
 *   Nothing here signs anyone in; that is a later task.
 */
import { joinUrl, withQuery } from '../config/urls';
import { ApiError, toApiError } from './errors';

export type HttpMethod = 'GET' | 'POST' | 'PUT' | 'PATCH' | 'DELETE';
export type QueryValue = string | number | boolean | null | undefined;
export type Query = Record<string, QueryValue>;
export type TokenProvider = () => string | null | undefined | Promise<string | null | undefined>;

export interface ClientConfig {
  baseUrl: string;
  /** Returns the customer's Bearer token, or nothing when signed out. */
  getToken?: TokenProvider;
  /** For tests; defaults to the global fetch. */
  fetchImpl?: typeof fetch;
  /** Default for ordinary requests, in milliseconds. */
  timeoutMs?: number;
  /**
   * Called when the server answers 401 to a request that carried a Bearer token:
   * the session is no longer valid. One place for the app to react (sign out),
   * instead of every screen checking for it. The error is still thrown.
   */
  onUnauthorized?: (error: ApiError) => void;
}

export interface RequestOptions {
  query?: Query;
  /** Sent as JSON. */
  body?: unknown;
  headers?: Record<string, string>;
  signal?: AbortSignal;
  timeoutMs?: number;
  /** Set false to leave the token off (public calls). Default true: attached whenever there is one. */
  auth?: boolean;
}

/** A picked or captured file, as React Native's FormData wants it. */
export interface UploadFile {
  uri: string;
  name: string;
  type: string;
}

export interface UploadOptions {
  /** The form field the backend reads the file from. The room scan upload reads "file". */
  fileField?: string;
  /** Extra form fields (the backend reads them as Form values). Unset ones are left out. */
  fields?: Record<string, QueryValue>;
  /** 0 to 1, as the request body is sent. */
  onProgress?: (fraction: number) => void;
  signal?: AbortSignal;
  timeoutMs?: number;
  auth?: boolean;
  headers?: Record<string, string>;
}

export interface ApiClient {
  readonly baseUrl: string;
  get<T>(path: string, options?: Omit<RequestOptions, 'body'>): Promise<T>;
  post<T>(path: string, body?: unknown, options?: Omit<RequestOptions, 'body'>): Promise<T>;
  put<T>(path: string, body?: unknown, options?: Omit<RequestOptions, 'body'>): Promise<T>;
  patch<T>(path: string, body?: unknown, options?: Omit<RequestOptions, 'body'>): Promise<T>;
  delete<T>(path: string, options?: Omit<RequestOptions, 'body'>): Promise<T>;
  upload<T>(path: string, file: UploadFile, options?: UploadOptions): Promise<T>;
  /** The full URL for a path, for places that need to hand a URL to something else. */
  url(path: string, query?: Query): string;
}

const DEFAULT_TIMEOUT_MS = 30_000;
/** Room scans are large and the server may take a while to answer. */
const DEFAULT_UPLOAD_TIMEOUT_MS = 180_000;

const CONNECTION_MESSAGE =
  'Cannot reach the RoomFit server. Check that your phone and PC are on the same Wi-Fi and that the server is running.';

function parseJson(text: string): { ok: true; value: unknown } | { ok: false } {
  if (!text) return { ok: true, value: null }; // 204 and empty bodies
  try {
    return { ok: true, value: JSON.parse(text) };
  } catch {
    return { ok: false };
  }
}

/** Abort `controller` when `signal` fires; returns a clean-up function. */
function follow(signal: AbortSignal | undefined, controller: AbortController): () => void {
  if (!signal) return () => {};
  if (signal.aborted) {
    controller.abort();
    return () => {};
  }
  const onAbort = () => controller.abort();
  signal.addEventListener('abort', onAbort, { once: true });
  return () => signal.removeEventListener('abort', onAbort);
}

export function createApiClient(config: ClientConfig): ApiClient {
  const baseUrl = config.baseUrl.replace(/\/+$/, '');
  const doFetch = config.fetchImpl ?? ((input, init) => fetch(input, init));
  const defaultTimeout = config.timeoutMs ?? DEFAULT_TIMEOUT_MS;

  const url = (path: string, query?: Query) => withQuery(joinUrl(baseUrl, path), query);

  async function authHeaders(auth: boolean | undefined): Promise<Record<string, string>> {
    if (auth === false || !config.getToken) return {};
    const token = await config.getToken();
    return token ? { Authorization: `Bearer ${token}` } : {};
  }

  async function request<T>(method: HttpMethod, path: string, options: RequestOptions = {}): Promise<T> {
    const headers: Record<string, string> = {
      Accept: 'application/json',
      ...(await authHeaders(options.auth)),
      ...options.headers,
    };
    let body: string | undefined;
    if (options.body !== undefined) {
      headers['Content-Type'] = 'application/json';
      body = JSON.stringify(options.body);
    }

    const controller = new AbortController();
    const unfollow = follow(options.signal, controller);
    let timedOut = false;
    const timer = setTimeout(() => {
      timedOut = true;
      controller.abort();
    }, options.timeoutMs ?? defaultTimeout);

    let response: Response;
    let text: string;
    try {
      response = await doFetch(url(path, options.query), { method, headers, body, signal: controller.signal });
      text = await response.text();
    } catch {
      if (timedOut) throw new ApiError('timeout', 'The server took too long to answer. Please try again.');
      if (options.signal?.aborted) throw new ApiError('aborted', 'The request was cancelled.');
      throw new ApiError('network_error', CONNECTION_MESSAGE);
    } finally {
      clearTimeout(timer);
      unfollow();
    }

    const parsed = parseJson(text);
    if (!response.ok) {
      const error = toApiError(parsed.ok ? parsed.value : null, response.status);
      if (error.status === 401 && headers.Authorization) config.onUnauthorized?.(error);
      throw error;
    }
    if (!parsed.ok) throw new ApiError('invalid_response', 'The server sent a reply the app could not read.', response.status);
    return parsed.value as T;
  }

  async function upload<T>(path: string, file: UploadFile, options: UploadOptions = {}): Promise<T> {
    const form = new FormData();
    // React Native reads { uri, name, type } as a file; the cast is the documented way to append one.
    form.append(options.fileField ?? 'file', file as unknown as Blob);
    for (const [key, value] of Object.entries(options.fields ?? {})) {
      if (value !== null && value !== undefined) form.append(key, String(value));
    }
    const headers: Record<string, string> = {
      Accept: 'application/json',
      ...(await authHeaders(options.auth)),
      ...options.headers,
      // No Content-Type: the runtime adds multipart/form-data with its boundary.
    };
    const target = url(path);
    const timeout = options.timeoutMs ?? DEFAULT_UPLOAD_TIMEOUT_MS;

    return new Promise<T>((resolve, reject) => {
      const xhr = new XMLHttpRequest();
      xhr.open('POST', target);
      xhr.responseType = 'text';
      xhr.timeout = timeout;
      for (const [key, value] of Object.entries(headers)) xhr.setRequestHeader(key, value);

      if (options.onProgress) {
        const report = options.onProgress;
        xhr.upload.onprogress = (e) => {
          if (e.lengthComputable && e.total) report(Math.min(1, e.loaded / e.total));
        };
      }
      xhr.onload = () => {
        const parsed = parseJson(xhr.responseText ?? '');
        if (xhr.status >= 200 && xhr.status < 300) {
          if (parsed.ok) resolve(parsed.value as T);
          else reject(new ApiError('invalid_response', 'The server sent a reply the app could not read.', xhr.status));
        } else {
          const error = toApiError(parsed.ok ? parsed.value : null, xhr.status);
          if (error.status === 401 && headers.Authorization) config.onUnauthorized?.(error);
          reject(error);
        }
      };
      xhr.onerror = () => reject(new ApiError('network_error', CONNECTION_MESSAGE));
      xhr.ontimeout = () => reject(new ApiError('timeout', 'The upload took too long. Please try again.'));
      xhr.onabort = () => reject(new ApiError('aborted', 'The upload was cancelled.'));

      const signal = options.signal;
      if (signal) {
        if (signal.aborted) {
          reject(new ApiError('aborted', 'The upload was cancelled.'));
          return;
        }
        signal.addEventListener('abort', () => xhr.abort(), { once: true });
      }
      xhr.send(form);
    });
  }

  return {
    baseUrl,
    url,
    get: (path, options) => request('GET', path, options),
    post: (path, body, options) => request('POST', path, { ...options, body }),
    put: (path, body, options) => request('PUT', path, { ...options, body }),
    patch: (path, body, options) => request('PATCH', path, { ...options, body }),
    delete: (path, options) => request('DELETE', path, options),
    upload,
  };
}
