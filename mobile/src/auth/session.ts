/**
 * The customer session: sign in, register, restore on start-up, sign out.
 *
 * Plain TypeScript with its dependencies passed in (the API client and a token
 * store), so it carries no React Native code and can be tested on its own.
 * The one live instance is created in ./index.ts.
 *
 * What it keeps, and where:
 *  - the token, in memory (for requests) and in the secure store (to survive a
 *    restart), never anywhere else;
 *  - the customer's name and e-mail, in memory only, fetched again from /me on
 *    each start;
 *  - never the password.
 */
import type { ApiClient } from '../api/client';
import { ApiError, isApiError } from '../api/errors';
import { routes } from '../api/routes';
import { AuthStorageError } from './messages';

export interface Customer {
  id: number;
  name: string;
  email: string;
  created_at?: string | null;
}

export type AuthStatus =
  | 'restoring' // looking at the stored session
  | 'signedOut'
  | 'signedIn'
  | 'unreachable'; // a session is stored but the server could not be asked about it

export interface AuthState {
  status: AuthStatus;
  customer: Customer | null;
  /** Something to tell the shopper on the sign-in screen (for example, that the session ended). */
  notice: string | null;
  /** Why the session could not be checked, while status is "unreachable". */
  problem: string | null;
}

/** Where the token is kept between runs. The live one is the device's secure store. */
export interface TokenStorage {
  get(): Promise<string | null>;
  set(token: string): Promise<boolean>;
  remove(): Promise<void>;
}

export interface AuthSession {
  getState(): AuthState;
  subscribe(listener: () => void): () => void;
  /** Check the stored session. Calls made while one check is running share it. */
  restore(): Promise<void>;
  signIn(email: string, password: string): Promise<Customer>;
  register(input: { name: string; email: string; password: string }): Promise<Customer>;
  /** Signs out on this phone at once, then tells the server (best effort). */
  signOut(): Promise<void>;
  /**
   * Show an edited profile (the server's reply to a name change). Ignored unless the same customer is still
   * signed in, so a late reply cannot put one customer's details on another's session.
   */
  updateCustomer(customer: Customer): void;
  /** The token for requests, or null when signed out. Registered with the API client. */
  getToken(): string | null;
  /** The API client calls this when the server rejects the session. */
  handleUnauthorized(): void;
}

export const SESSION_ENDED = 'Your session has ended. Please sign in again.';

const invalid = (what: string) => new ApiError('invalid_response', `The server sent a ${what} the app could not read.`);

function asCustomer(value: unknown): Customer {
  const c = value as Partial<Customer> | null;
  if (!c || typeof c.id !== 'number' || typeof c.name !== 'string' || typeof c.email !== 'string') throw invalid('profile');
  return { id: c.id, name: c.name, email: c.email, created_at: c.created_at ?? null };
}

/** The sign-in reply is { token, expires_at, customer }. The expiry is not kept: the server decides. */
function asSignIn(value: unknown): { token: string; customer: Customer } {
  const r = value as { token?: unknown; customer?: unknown } | null;
  if (!r || typeof r.token !== 'string' || !r.token || r.token.length > 512) throw invalid('sign-in reply');
  return { token: r.token, customer: asCustomer(r.customer) };
}

export function createAuthSession({ api, storage }: { api: ApiClient; storage: TokenStorage }): AuthSession {
  let state: AuthState = { status: 'restoring', customer: null, notice: null, problem: null };
  let token: string | null = null;
  /** Bumped whenever the session changes hands, so an answer that arrives late is ignored. */
  let epoch = 0;
  let restoring: Promise<void> | null = null;
  let authenticating: Promise<Customer> | null = null;
  const listeners = new Set<() => void>();

  const set = (patch: Partial<AuthState>) => {
    state = { ...state, ...patch };
    listeners.forEach((listener) => listener());
  };

  /** Drop the session on this phone. The screen changes first; clearing the store follows. */
  async function endSession(notice: string | null): Promise<void> {
    epoch++;
    token = null;
    set({ status: 'signedOut', customer: null, notice, problem: null });
    await storage.remove();
  }

  function restore(): Promise<void> {
    if (restoring) return restoring;
    const started = epoch;
    restoring = (async () => {
      set({ status: 'restoring', problem: null });
      const stored = await storage.get();
      if (started !== epoch) return;
      if (!stored) {
        token = null;
        set({ status: 'signedOut', customer: null });
        return;
      }
      token = stored;
      try {
        const me = await api.get<unknown>(routes.account.me);
        if (started !== epoch) return;
        set({ status: 'signedIn', customer: asCustomer(me), notice: null, problem: null });
      } catch (error) {
        if (started !== epoch) return;
        if (isApiError(error) && error.status === 401) {
          await endSession(SESSION_ENDED); // the server no longer knows this session
          return;
        }
        // Offline, a server error, a timeout: the session may well be fine. Keep it, say so, let the shopper retry.
        set({
          status: 'unreachable',
          problem: isApiError(error) ? error.message : 'Could not check your sign-in.',
        });
      }
    })().finally(() => {
      restoring = null;
    });
    return restoring;
  }

  function authenticate(path: string, body: unknown): Promise<Customer> {
    if (authenticating) return authenticating; // a second tap while one is running
    authenticating = (async () => {
      const reply = asSignIn(await api.post<unknown>(path, body, { auth: false }));
      if (!(await storage.set(reply.token))) {
        // Not signed in rather than half signed in: undo the server's session too (best effort).
        await api
          .post(routes.account.logout, undefined, { auth: false, headers: { Authorization: `Bearer ${reply.token}` } })
          .catch(() => undefined);
        throw new AuthStorageError();
      }
      epoch++;
      token = reply.token;
      set({ status: 'signedIn', customer: reply.customer, notice: null, problem: null });
      return reply.customer;
    })().finally(() => {
      authenticating = null;
    });
    return authenticating;
  }

  return {
    getState: () => state,
    subscribe(listener) {
      listeners.add(listener);
      return () => listeners.delete(listener);
    },
    restore,
    signIn: (email, password) => authenticate(routes.account.login, { email: email.trim(), password }),
    register: ({ name, email, password }) => authenticate(routes.account.register, { name, email: email.trim(), password }),
    async signOut() {
      const had = token;
      await endSession(null);
      if (!had) return;
      try {
        // The token is already gone locally, so it is sent explicitly. A failure
        // (offline) leaves the server session to expire by itself; this phone is signed out regardless.
        await api.post(routes.account.logout, undefined, { auth: false, headers: { Authorization: `Bearer ${had}` }, timeoutMs: 8000 });
      } catch {
        /* signed out here either way */
      }
    },
    updateCustomer(customer) {
      if (state.status !== 'signedIn' || state.customer?.id !== customer.id) return;
      set({ customer });
    },
    getToken: () => token,
    handleUnauthorized() {
      if (token === null) return; // already signed out (for example, the sign-out request itself)
      void endSession(SESSION_ENDED);
    },
  };
}
