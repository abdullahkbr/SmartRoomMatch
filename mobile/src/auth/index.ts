import { api, setTokenProvider, setUnauthorizedHandler } from '../api';
import { createAuthSession } from './session';
import { secureTokenStorage } from './tokenStorage';

/** The app's one session. Created here, wired into the shared API client once. */
export const session = createAuthSession({ api, storage: secureTokenStorage });

// Every request from the shared client now carries the session's token, and a
// 401 on one of them signs the phone out. Nothing else reads or sets the token.
setTokenProvider(session.getToken);
setUnauthorizedHandler(() => session.handleUnauthorized());

export { AuthProvider, useAuth } from './AuthContext';
export type { AuthContextValue } from './AuthContext';
export { describeAuthError } from './messages';
export type { AuthState, AuthStatus, Customer } from './session';
export * from './validation';
