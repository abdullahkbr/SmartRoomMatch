import { config } from '../config';
import { currentToken, onUnauthorized } from './auth';
import { createApiClient } from './client';

/** The app's one client, pointed at the configured backend. */
export const api = createApiClient({ baseUrl: config.apiBaseUrl, getToken: currentToken, onUnauthorized });

export { createApiClient } from './client';
export type { ApiClient, ClientConfig, Query, RequestOptions, TokenProvider, UploadFile, UploadOptions } from './client';
export { ApiError, isApiError, toApiError } from './errors';
export type { ApiErrorCode, ApiErrorDetails } from './errors';
export { setTokenProvider, setUnauthorizedHandler } from './auth';
export { routes } from './routes';
