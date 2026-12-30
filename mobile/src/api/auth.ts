/**
 * Where the future sign-in plugs into the API client.
 *
 * src/auth registers, once at start-up, a function that returns the signed-in
 * customer's token (setTokenProvider), so every request from the shared client
 * carries `Authorization: Bearer ...`, and a handler for a rejected session
 * (setUnauthorizedHandler). Nothing else touches the token.
 */
import type { ApiError } from './errors';
import type { TokenProvider } from './client';

let provider: TokenProvider | null = null;

export function setTokenProvider(next: TokenProvider | null): void {
  provider = next;
}

/** What the shared client calls on each request. */
export const currentToken: TokenProvider = () => (provider ? provider() : null);

let unauthorizedHandler: ((error: ApiError) => void) | null = null;

/** Registers what happens when the server rejects the session (a 401 on a request that sent a token). */
export function setUnauthorizedHandler(next: ((error: ApiError) => void) | null): void {
  unauthorizedHandler = next;
}

/** What the shared client calls on each 401. */
export const onUnauthorized = (error: ApiError): void => unauthorizedHandler?.(error);
