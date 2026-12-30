import { describe, expect, it, vi } from 'vitest';

import { createApiClient } from '../client';
import { ApiError, isApiError } from '../errors';

/** The error a request fails with (the test fails if it does not fail). */
async function failure(request: Promise<unknown>): Promise<ApiError> {
  try {
    await request;
  } catch (error) {
    return error as ApiError;
  }
  throw new Error('expected the request to fail');
}

interface Seen {
  url: string;
  method: string;
  headers: Record<string, string>;
  body?: string;
}

/** A fetch that records what it was asked and answers with `respond`. */
function fakeFetch(respond: (seen: Seen) => Response | Promise<Response>) {
  const calls: Seen[] = [];
  const impl = (async (input: RequestInfo | URL, init?: RequestInit) => {
    const seen: Seen = {
      url: String(input),
      method: init?.method ?? 'GET',
      headers: (init?.headers ?? {}) as Record<string, string>,
      body: init?.body as string | undefined,
    };
    calls.push(seen);
    return respond(seen);
  }) as typeof fetch;
  return { impl, calls };
}

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status });

describe('request building', () => {
  it('joins base and path whatever the slashes, and adds the query', async () => {
    const { impl, calls } = fakeFetch(() => json({ ok: true }));
    const api = createApiClient({ baseUrl: 'http://pc:8000/', fetchImpl: impl });
    await api.get('/api/products', { query: { category: 'Living Room', limit: 5, skip: undefined, q: null } });
    expect(calls[0].url).toBe('http://pc:8000/api/products?category=Living%20Room&limit=5');
    expect(calls[0].method).toBe('GET');
  });

  it('sends JSON for POST, PUT, PATCH and DELETE bodies and accepts empty replies', async () => {
    const { impl, calls } = fakeFetch((s) => (s.method === 'DELETE' ? new Response(null, { status: 204 }) : json({ echoed: JSON.parse(s.body ?? 'null') })));
    const api = createApiClient({ baseUrl: 'http://pc:8000', fetchImpl: impl });
    expect(await api.post('/a', { x: 1 })).toEqual({ echoed: { x: 1 } });
    expect(await api.put('/a', { y: 2 })).toEqual({ echoed: { y: 2 } });
    expect(await api.patch('/a', { z: 3 })).toEqual({ echoed: { z: 3 } });
    expect(await api.delete('/a')).toBeNull();
    expect(calls.map((c) => c.method)).toEqual(['POST', 'PUT', 'PATCH', 'DELETE']);
    expect(calls[0].headers['Content-Type']).toBe('application/json');
    expect(calls[3].headers['Content-Type']).toBeUndefined();
  });
});

describe('Bearer token', () => {
  it('is attached when there is one, left off for auth:false, and absent when signed out', async () => {
    let token: string | null = 'rfc_secret';
    const { impl, calls } = fakeFetch(() => json({}));
    const api = createApiClient({ baseUrl: 'http://pc', getToken: () => token, fetchImpl: impl });
    await api.get('/x');
    await api.get('/x', { auth: false });
    token = null;
    await api.get('/x');
    expect(calls[0].headers.Authorization).toBe('Bearer rfc_secret');
    expect(calls[1].headers.Authorization).toBeUndefined();
    expect(calls[2].headers.Authorization).toBeUndefined();
  });

  it('can come from an async provider', async () => {
    const { impl, calls } = fakeFetch(() => json({}));
    const api = createApiClient({ baseUrl: 'http://pc', getToken: async () => 'rfc_async', fetchImpl: impl });
    await api.get('/x');
    expect(calls[0].headers.Authorization).toBe('Bearer rfc_async');
  });
});

describe('errors', () => {
  const client = (response: Response | (() => Response)) =>
    createApiClient({ baseUrl: 'http://pc', fetchImpl: fakeFetch(() => (typeof response === 'function' ? response() : response)).impl });

  it("reads the backend's own { error } shape", async () => {
    const err = await failure(client(json({ error: { code: 'not_found', message: 'No such scan.', details: { upload_id: 'x' } } }, 404)).get('/x'));
    expect(err).toBeInstanceOf(ApiError);
    expect(err).toMatchObject({ code: 'not_found', message: 'No such scan.', status: 404, details: { upload_id: 'x' } });
  });

  it('reads FastAPI { detail } text', async () => {
    const err = await failure(client(json({ detail: 'Incorrect e-mail or password.' }, 401)).get('/x'));
    expect(err).toMatchObject({ code: 'request_failed', message: 'Incorrect e-mail or password.', status: 401 });
  });

  it('reads FastAPI validation lists into per-field messages', async () => {
    const body = { detail: [{ loc: ['body', 'email'], msg: 'value is not a valid email address' }, { loc: ['body', 'name'], msg: 'Value error, Enter a name of 1 to 100 characters.' }] };
    const err = await failure(client(json(body, 422)).post('/x', {}));
    expect(err.code).toBe('validation_error');
    expect(err.details.fields).toEqual({ email: 'value is not a valid email address', name: 'Enter a name of 1 to 100 characters.' });
    expect(err.message).toBe('Email: value is not a valid email address · Name: Enter a name of 1 to 100 characters.');
  });

  it('copes with an error body that is not JSON', async () => {
    const err = await failure(client(new Response('<html>Bad gateway</html>', { status: 502 })).get('/x'));
    expect(err).toMatchObject({ code: 'unknown', status: 502 });
    expect(err.message).toContain('502');
  });

  it('refuses a success reply that is not JSON', async () => {
    const err = await failure(client(new Response('not json', { status: 200 })).get('/x'));
    expect(err).toMatchObject({ code: 'invalid_response' });
  });

  it('turns an unreachable server into a connection problem, never a raw fetch error', async () => {
    const api = createApiClient({
      baseUrl: 'http://pc',
      fetchImpl: (async () => {
        throw new TypeError('Network request failed');
      }) as typeof fetch,
    });
    const err = await failure(api.get('/x'));
    expect(isApiError(err) && err.isConnectionProblem).toBe(true);
    expect(err.code).toBe('network_error');
    expect(err.message).not.toContain('Network request failed');
  });

  it('times out and can be cancelled', async () => {
    const never = (async (_: RequestInfo | URL, init?: RequestInit) =>
      new Promise<Response>((_, reject) => {
        const abort = () => reject(new DOMException('aborted', 'AbortError'));
        if (init?.signal?.aborted) abort(); // like a real fetch, which refuses an already-aborted signal
        init?.signal?.addEventListener('abort', abort);
      })) as typeof fetch;
    const api = createApiClient({ baseUrl: 'http://pc', fetchImpl: never });
    const slow = await failure(api.get('/x', { timeoutMs: 20 }));
    expect(slow).toMatchObject({ code: 'timeout' });
    expect(slow.isConnectionProblem).toBe(true);

    const controller = new AbortController();
    const pending = failure(api.get('/x', { signal: controller.signal, timeoutMs: 5000 }));
    controller.abort();
    expect(await pending).toMatchObject({ code: 'aborted' });
  });
});

describe('onUnauthorized', () => {
  it('fires on a 401 to a request that carried the token, and the error is still thrown', async () => {
    const onUnauthorized = vi.fn();
    const api = createApiClient({ baseUrl: 'http://pc', getToken: () => 'rfc_t', onUnauthorized, fetchImpl: fakeFetch(() => json({ detail: 'Please sign in.' }, 401)).impl });
    const err = await failure(api.get('/x'));
    expect(err.status).toBe(401);
    expect(err.isUnauthorized).toBe(true);
    expect(onUnauthorized).toHaveBeenCalledTimes(1);
  });

  it('does not fire without a token (a wrong password is not a dead session), or for other statuses', async () => {
    const onUnauthorized = vi.fn();
    const status = { value: 401 };
    const api = createApiClient({
      baseUrl: 'http://pc',
      getToken: () => 'rfc_t',
      onUnauthorized,
      fetchImpl: fakeFetch(() => json({ detail: 'no' }, status.value)).impl,
    });
    await api.post('/login', {}, { auth: false }).catch(() => undefined);
    status.value = 403;
    await api.get('/x').catch(() => undefined);
    status.value = 500;
    await api.get('/x').catch(() => undefined);
    expect(onUnauthorized).not.toHaveBeenCalled();
  });
});
