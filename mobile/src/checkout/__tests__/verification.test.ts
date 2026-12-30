import { describe, expect, it } from 'vitest';

import { clearedOtp, fetchVerificationStatus, initialOtp, isCode, phoneStepDone, sendCode, tokenFor, verifyCode } from '../verification';
import { apiError, fakeApi } from './helpers';

describe('verification status', () => {
  it('reads what the server requires', async () => {
    const { api, calls } = fakeApi({ '/api/verification/status': { required: true, available: false, code_length: 6 } });
    expect(await fetchVerificationStatus(api)).toEqual({ required: true, available: false, codeLength: 6 });
    expect(calls[0].options).toMatchObject({ auth: false });
  });
  it('is unknown (null) when it cannot be read, so checkout is not blocked by the app', async () => {
    expect(await fetchVerificationStatus(fakeApi({ '/api/verification/status': apiError(0, 'x', 'network_error') }).api)).toBeNull();
    expect(await fetchVerificationStatus(fakeApi({ '/api/verification/status': { nope: 1 } }).api)).toBeNull();
  });
});

describe('sending and checking a code', () => {
  it('sends the phone, and returns the wait before another code', async () => {
    const { api, calls } = fakeApi({ '/api/verification/phone/send': { sent: true, expires_in: 300, resend_in: 60 } });
    expect(await sendCode(api, '0300 1234567')).toEqual({ expiresIn: 300, resendIn: 60 });
    expect(calls[0].body).toEqual({ phone: '0300 1234567' });
  });
  it('verifies a code and returns the single-use token', async () => {
    const { api, calls } = fakeApi({ '/api/verification/phone/verify': { verified: true, token: 'tok_1', expires_in: 600 } });
    expect(await verifyCode(api, '0300 1234567', '123 456')).toEqual({ token: 'tok_1', expiresIn: 600 });
    expect(calls[0].body).toEqual({ phone: '0300 1234567', code: '123456' });
  });
  it('passes the server\'s message for a wrong code, and rejects an unreadable reply', async () => {
    await expect(verifyCode(fakeApi({ '/api/verification/phone/verify': apiError(400, 'That code is not right or has expired.') }).api, '0300', '111111')).rejects.toMatchObject({ message: 'That code is not right or has expired.' });
    await expect(verifyCode(fakeApi({ '/api/verification/phone/verify': { verified: true } }).api, '0300', '111111')).rejects.toMatchObject({ code: 'invalid_response' });
    await expect(sendCode(fakeApi({ '/api/verification/phone/send': {} }).api, '0300')).rejects.toMatchObject({ code: 'invalid_response' });
  });
  it('accepts exactly six digits', () => {
    expect(isCode('123456')).toBe(true);
    expect(isCode('123 456')).toBe(true);
    expect(isCode('12345')).toBe(false);
    expect(isCode('12345a')).toBe(false);
  });
});

describe('phone step', () => {
  const verified = { required: true, available: true, token: 't', verifiedPhone: '03001234567' };
  it('never blocks when not required', () => expect(phoneStepDone(initialOtp, '1')).toBe(true));
  it('needs a token for the current phone when required', () => {
    expect(phoneStepDone({ ...verified, token: '' }, '0300 1234567')).toBe(false);
    expect(phoneStepDone(verified, '0300 1234567')).toBe(true);
    expect(phoneStepDone(verified, '0300 7654321')).toBe(false);
  });
  it('a cleared proof is no longer usable', () => {
    expect(phoneStepDone(clearedOtp(verified), '0300 1234567')).toBe(false);
    expect(tokenFor(clearedOtp(verified), '03001234567')).toBeNull();
    expect(tokenFor(verified, '03001234567')).toBe('t');
  });
});
