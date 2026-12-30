import { describe, expect, it } from 'vitest';

import { ApiError } from '../../api/errors';
import { AuthStorageError, describeAuthError } from '../messages';

describe('describeAuthError', () => {
  it("uses the backend's own wording", () => {
    expect(describeAuthError(new ApiError('request_failed', 'Incorrect e-mail or password.', 401))).toBe('Incorrect e-mail or password.');
    expect(describeAuthError(new ApiError('request_failed', 'An account with this e-mail already exists. Sign in instead.', 409))).toMatch(/already exists/);
    expect(describeAuthError(new ApiError('request_failed', 'Too many failed attempts. Try again in 15 minutes.', 429))).toMatch(/15 minutes/);
  });
  it('passes validation messages through', () => {
    expect(describeAuthError(new ApiError('validation_error', 'Email: value is not a valid email address', 422))).toMatch(/email/i);
  });
  it('explains a connection problem in plain words', () => {
    const msg = describeAuthError(new ApiError('network_error', 'Cannot reach the RoomFit server. Check that your phone and PC are on the same Wi-Fi and that the server is running.'));
    expect(msg).toMatch(/same Wi-Fi/);
  });
  it('falls back sensibly', () => {
    expect(describeAuthError(new ApiError('unknown', '', 500))).toMatch(/HTTP 500/);
    expect(describeAuthError(new AuthStorageError())).toMatch(/securely/);
    expect(describeAuthError('boom')).toBe('Something went wrong. Please try again.');
    expect(describeAuthError(undefined)).toBe('Something went wrong. Please try again.');
  });
});
