import { isApiError } from '../api/errors';

/** Raised when the device cannot keep the sign-in in its secure store. */
export class AuthStorageError extends Error {
  constructor() {
    super('This phone could not save your sign-in securely, so you were not signed in. Please try again.');
    this.name = 'AuthStorageError';
  }
}

/**
 * What to show when sign-in or registration fails. The backend's own wording
 * is used where it has one ("Incorrect e-mail or password.", "An account with
 * this e-mail already exists...", the rate-limit messages); only connection
 * problems and the unexpected get app-side text.
 */
export function describeAuthError(error: unknown): string {
  if (isApiError(error)) {
    if (error.isConnectionProblem) return error.message;
    if (error.message) return error.message;
    return `Something went wrong (HTTP ${error.status}). Please try again.`;
  }
  if (error instanceof Error && error.message) return error.message;
  return 'Something went wrong. Please try again.';
}
