import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { createApiClient } from '../../api/client';
import { ApiError } from '../../api/errors';
import { AuthStorageError } from '../messages';
import { SESSION_ENDED, createAuthSession, type TokenStorage } from '../session';

/** The error a request fails with (the test fails if it does not fail). */
async function failure(request: Promise<unknown>): Promise<ApiError> {
  try {
    await request;
  } catch (error) {
    return error as ApiError;
  }
  throw new Error('expected the request to fail');
}

const CUSTOMER = { id: 7, name: 'Ayesha Khan', email: 'ayesha@example.com', created_at: '2026-12-01T10:00:00Z' };
const TOKEN = `rfc_${'A'.repeat(43)}`;
const PASSWORD = 'correct horse battery';
/** What POST /api/account/login and /register return (backend SessionOut). */
const signInReply = (token = TOKEN) => ({ token, expires_at: '2027-01-01T00:00:00Z', customer: CUSTOMER });

interface Seen {
  method: string;
  path: string;
  headers: Record<string, string>;
  body: unknown;
}
type Answer = { status: number; body?: unknown } | 'offline';

/** A stand-in for the backend: `answer` decides each reply; every request is recorded. */
function setup(answer: (seen: Seen) => Answer, stored: string | null = null, canStore = true) {
  const calls: Seen[] = [];
  const writes: string[] = [];
  const store = { value: stored };
  const storage: TokenStorage = {
    get: async () => store.value,
    set: async (token) => {
      writes.push(token);
      if (!canStore) return false;
      store.value = token;
      return true;
    },
    remove: async () => {
      store.value = null;
    },
  };
  const fetchImpl = (async (input: RequestInfo | URL, init?: RequestInit) => {
    const seen: Seen = {
      method: init?.method ?? 'GET',
      path: new URL(String(input)).pathname,
      headers: (init?.headers ?? {}) as Record<string, string>,
      body: init?.body ? JSON.parse(String(init.body)) : undefined,
    };
    calls.push(seen);
    const a = answer(seen);
    if (a === 'offline') throw new TypeError('Network request failed');
    return a.status === 204 ? new Response(null, { status: 204 }) : new Response(JSON.stringify(a.body ?? {}), { status: a.status });
  }) as typeof fetch;

  // Wired as in src/auth/index.ts: the client reads the session's token and reports a rejected session to it.
  const ref: { session?: ReturnType<typeof createAuthSession> } = {};
  const api = createApiClient({
    baseUrl: 'http://pc:8000',
    fetchImpl,
    getToken: () => ref.session?.getToken() ?? null,
    onUnauthorized: () => ref.session?.handleUnauthorized(),
  });
  const session = createAuthSession({ api, storage });
  ref.session = session;
  return { session, api, calls, writes, store };
}

const ok = (body: unknown, status = 200): Answer => ({ status, body });
const me = (s: Seen) => s.method === 'GET' && s.path === '/api/account/me';

describe('restoring a session at start-up', () => {
  it('goes to signed-out, with no request, when nothing is stored', async () => {
    const t = setup(() => ok({}));
    await t.session.restore();
    expect(t.session.getState()).toMatchObject({ status: 'signedOut', customer: null, notice: null });
    expect(t.calls).toHaveLength(0);
  });

  it('checks a stored token with GET /api/account/me and signs in', async () => {
    const t = setup(() => ok(CUSTOMER), TOKEN);
    expect(t.session.getState().status).toBe('restoring');
    await t.session.restore();
    expect(t.session.getState()).toMatchObject({ status: 'signedIn', customer: { id: 7, name: 'Ayesha Khan', email: 'ayesha@example.com' } });
    expect(t.calls).toHaveLength(1);
    expect(t.calls[0]).toMatchObject({ method: 'GET', path: '/api/account/me' });
    expect(t.calls[0].headers.Authorization).toBe(`Bearer ${TOKEN}`);
    expect(t.writes).toEqual([]); // restoring never rewrites the token
  });

  it('clears a session the server rejects, and says so', async () => {
    const t = setup(() => ok({ detail: 'Please sign in.' }, 401), TOKEN);
    await t.session.restore();
    expect(t.session.getState()).toMatchObject({ status: 'signedOut', customer: null, notice: SESSION_ENDED });
    expect(t.store.value).toBeNull();
    expect(t.session.getToken()).toBeNull();
  });

  it('keeps the session when the server cannot be reached, and recovers on retry', async () => {
    let up = false;
    const t = setup(() => (up ? ok(CUSTOMER) : 'offline'), TOKEN);
    await t.session.restore();
    expect(t.session.getState().status).toBe('unreachable');
    expect(t.session.getState().problem).toMatch(/Cannot reach/);
    expect(t.session.getState().notice).toBeNull();
    expect(t.store.value).toBe(TOKEN); // not deleted: it may well be valid
    expect(t.session.getToken()).toBe(TOKEN);
    up = true;
    await t.session.restore();
    expect(t.session.getState()).toMatchObject({ status: 'signedIn', customer: { id: 7 } });
  });

  it('keeps the session on a server error too', async () => {
    const t = setup(() => ok({ detail: 'oops' }, 500), TOKEN);
    await t.session.restore();
    expect(t.session.getState().status).toBe('unreachable');
    expect(t.store.value).toBe(TOKEN);
  });

  it('keeps the session when /me answers with something unreadable', async () => {
    const t = setup(() => ok({ nope: true }), TOKEN);
    await t.session.restore();
    expect(t.session.getState().status).toBe('unreachable');
    expect(t.store.value).toBe(TOKEN);
  });

  it('sends one request however many times it is asked at once (no duplicate checks)', async () => {
    const t = setup(() => ok(CUSTOMER), TOKEN);
    await Promise.all([t.session.restore(), t.session.restore(), t.session.restore()]);
    expect(t.calls.filter(me)).toHaveLength(1);
    expect(t.session.getState().status).toBe('signedIn');
  });
});

describe('signing in', () => {
  it('posts the credentials without a token, stores only the token, and signs in', async () => {
    const t = setup(() => ok(signInReply()));
    const customer = await t.session.signIn('  ayesha@example.com ', PASSWORD);
    expect(customer).toMatchObject({ id: 7, name: 'Ayesha Khan' });
    expect(t.calls).toHaveLength(1);
    expect(t.calls[0]).toMatchObject({ method: 'POST', path: '/api/account/login', body: { email: 'ayesha@example.com', password: PASSWORD } });
    expect(t.calls[0].headers.Authorization).toBeUndefined();
    expect(t.writes).toEqual([TOKEN]); // the one thing stored, and it is the backend's token as given
    expect(t.writes.join()).not.toContain(PASSWORD);
    expect(t.session.getState()).toMatchObject({ status: 'signedIn', notice: null });
    expect(t.session.getToken()).toBe(TOKEN);
  });

  it('attaches the token to the next request', async () => {
    const t = setup((s) => (s.path.endsWith('/login') ? ok(signInReply()) : ok({ ids: [] })));
    await t.session.signIn('ayesha@example.com', PASSWORD);
    await t.api.get('/api/account/favorites');
    expect(t.calls[1].headers.Authorization).toBe(`Bearer ${TOKEN}`);
  });

  it('shows the backend message for a wrong password and stays signed out', async () => {
    const t = setup(() => ok({ detail: 'Incorrect e-mail or password.' }, 401));
    const err = await failure(t.session.signIn('ayesha@example.com', 'wrong'));
    expect(err).toBeInstanceOf(ApiError);
    expect(err.message).toBe('Incorrect e-mail or password.');
    expect(t.session.getState()).toMatchObject({ status: 'restoring', customer: null, notice: null }); // untouched by a failed attempt
    expect(t.writes).toEqual([]);
    expect(t.session.getToken()).toBeNull();
  });

  it('a wrong password is not mistaken for an expired session', async () => {
    const t = setup(() => ok({ detail: 'Incorrect e-mail or password.' }, 401));
    await t.session.restore(); // signed out
    await t.session.signIn('a@example.com', 'wrong').catch(() => undefined);
    expect(t.session.getState()).toMatchObject({ status: 'signedOut', notice: null });
  });

  it('is not signed in at all when the phone cannot save the token securely', async () => {
    const t = setup(() => ok(signInReply()), null, false);
    const err = await failure(t.session.signIn('ayesha@example.com', PASSWORD));
    expect(err).toBeInstanceOf(AuthStorageError);
    expect(t.session.getState().status).not.toBe('signedIn');
    expect(t.session.getToken()).toBeNull();
    // and the server's new session is undone (best effort), using that very token
    const undo = t.calls.find((c) => c.path === '/api/account/logout');
    expect(undo?.headers.Authorization).toBe(`Bearer ${TOKEN}`);
  });

  it('refuses a sign-in reply it cannot read', async () => {
    const t = setup(() => ok({ token: '', customer: CUSTOMER }));
    const err = await failure(t.session.signIn('a@example.com', PASSWORD));
    expect(err).toMatchObject({ code: 'invalid_response' });
    expect(t.writes).toEqual([]);
  });

  it('ignores a second tap while one sign-in is running', async () => {
    const t = setup(() => ok(signInReply()));
    const [a, b] = await Promise.all([t.session.signIn('a@example.com', PASSWORD), t.session.signIn('a@example.com', PASSWORD)]);
    expect(a).toBe(b);
    expect(t.calls.filter((c) => c.path === '/api/account/login')).toHaveLength(1);
  });
});

describe('registering', () => {
  it('posts name, e-mail and password, then is signed in like a login', async () => {
    const t = setup(() => ok(signInReply(), 201));
    await t.session.register({ name: 'Ayesha Khan', email: ' ayesha@example.com ', password: PASSWORD });
    expect(t.calls[0]).toMatchObject({ method: 'POST', path: '/api/account/register', body: { name: 'Ayesha Khan', email: 'ayesha@example.com', password: PASSWORD } });
    expect(t.writes).toEqual([TOKEN]);
    expect(t.session.getState().status).toBe('signedIn');
  });

  it("surfaces the backend's refusals", async () => {
    const dup = setup(() => ok({ detail: 'An account with this e-mail already exists. Sign in instead.' }, 409));
    expect(await failure(dup.session.register({ name: 'A', email: 'a@example.com', password: PASSWORD }))).toMatchObject({ status: 409, message: expect.stringContaining('already exists') });

    const weak = setup(() => ok({ detail: 'Use at least 8 characters.' }, 422));
    expect(await failure(weak.session.register({ name: 'A', email: 'a@example.com', password: 'x' }))).toMatchObject({ status: 422 });

    const limited = setup(() => ok({ detail: 'Too many sign-ups from here. Try again later.' }, 429));
    expect(await failure(limited.session.register({ name: 'A', email: 'a@example.com', password: PASSWORD }))).toMatchObject({ status: 429 });
    for (const t of [dup, weak, limited]) expect(t.writes).toEqual([]);
  });
});

describe('signing out', () => {
  async function signedIn(answer: (s: Seen) => Answer = () => ok(signInReply())) {
    const t = setup(answer);
    await t.session.signIn('ayesha@example.com', PASSWORD);
    t.calls.length = 0;
    return t;
  }

  it('signs out on the phone at once, then tells the server with the old token', async () => {
    const t = await signedIn((s) => (s.path.endsWith('/logout') ? { status: 204 } : ok(signInReply())));
    const pending = t.session.signOut();
    expect(t.session.getState()).toMatchObject({ status: 'signedOut', customer: null, notice: null }); // before the server answers
    await pending;
    expect(t.store.value).toBeNull();
    expect(t.session.getToken()).toBeNull();
    expect(t.calls).toHaveLength(1);
    expect(t.calls[0]).toMatchObject({ method: 'POST', path: '/api/account/logout' });
    expect(t.calls[0].headers.Authorization).toBe(`Bearer ${TOKEN}`);
  });

  it('still signs out when the server cannot be reached', async () => {
    const t = await signedIn((s) => (s.path.endsWith('/logout') ? 'offline' : ok(signInReply())));
    await expect(t.session.signOut()).resolves.toBeUndefined();
    expect(t.session.getState().status).toBe('signedOut');
    expect(t.store.value).toBeNull();
  });

  it('does not show "session ended" when the server says the session was already gone', async () => {
    const t = await signedIn((s) => (s.path.endsWith('/logout') ? ok({ detail: 'Please sign in.' }, 401) : ok(signInReply())));
    await t.session.signOut();
    expect(t.session.getState()).toMatchObject({ status: 'signedOut', notice: null });
  });
});

describe('a session that ends while the app is in use', () => {
  it('signs out with a notice when any authenticated request gets a 401', async () => {
    const t = setup((s) => (s.path.endsWith('/login') ? ok(signInReply()) : ok({ detail: 'Please sign in.' }, 401)));
    await t.session.signIn('ayesha@example.com', PASSWORD);
    await t.api.get('/api/account/designs').catch(() => undefined);
    expect(t.session.getState()).toMatchObject({ status: 'signedOut', customer: null, notice: SESSION_ENDED });
    expect(t.session.getToken()).toBeNull();
    expect(t.store.value).toBeNull();
  });

  it('is not triggered by a 401 on a call that sent no token', async () => {
    const t = setup((s) => (s.path.endsWith('/login') ? ok(signInReply()) : ok({ detail: 'x' }, 401)));
    await t.session.signIn('ayesha@example.com', PASSWORD);
    await t.api.get('/api/anything', { auth: false }).catch(() => undefined);
    expect(t.session.getState().status).toBe('signedIn');
  });

  it('a new sign-in clears the notice', async () => {
    const t = setup((s) => (s.path.endsWith('/login') ? ok(signInReply()) : ok({ detail: 'Please sign in.' }, 401)));
    await t.session.signIn('ayesha@example.com', PASSWORD);
    await t.api.get('/api/account/me').catch(() => undefined);
    expect(t.session.getState().notice).toBe(SESSION_ENDED);
    await t.session.signIn('ayesha@example.com', PASSWORD);
    expect(t.session.getState()).toMatchObject({ status: 'signedIn', notice: null });
  });
});

describe('secrets stay out of logs and subscribers see changes', () => {
  const spies: ReturnType<typeof vi.spyOn>[] = [];
  beforeEach(() => {
    for (const m of ['log', 'info', 'warn', 'error', 'debug'] as const) spies.push(vi.spyOn(console, m).mockImplementation(() => undefined));
  });
  afterEach(() => {
    spies.forEach((s) => s.mockRestore());
    spies.length = 0;
  });

  it('writes nothing to the console through a whole sign-in, restore and sign-out', async () => {
    const t = setup((s) => (s.path.endsWith('/logout') ? { status: 204 } : s.path.endsWith('/me') ? ok(CUSTOMER) : ok(signInReply())));
    await t.session.signIn('ayesha@example.com', PASSWORD);
    await t.session.restore();
    await t.session.signOut();
    for (const spy of spies) expect(spy).not.toHaveBeenCalled();
  });

  it('notifies subscribers on each change and stops after unsubscribe', async () => {
    const t = setup(() => ok(signInReply()));
    const listener = vi.fn();
    const off = t.session.subscribe(listener);
    await t.session.signIn('ayesha@example.com', PASSWORD);
    expect(listener).toHaveBeenCalled();
    const count = listener.mock.calls.length;
    off();
    await t.session.signOut();
    expect(listener.mock.calls.length).toBe(count);
  });
});
