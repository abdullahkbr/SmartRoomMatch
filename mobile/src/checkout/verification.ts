/**
 * Optional phone verification at checkout, using the backend's existing routes
 * (backend/app/api/verification.py). Nothing here is mandatory: when the server
 * says verification is not required, the order is placed without it.
 */
import { ApiError } from '../api/errors';
import { routes } from '../api/routes';
import { phoneDigits } from './validation';
import type { CheckoutApi } from './quote';

export const CODE_LENGTH = 6;

export interface VerificationStatus {
  /** Orders need a verified phone. */
  required: boolean;
  /** A text message can actually be sent right now. */
  available: boolean;
  codeLength: number;
}

const isObject = (v: unknown): v is Record<string, unknown> => typeof v === 'object' && v !== null && !Array.isArray(v);

/** What the server asks for, or null when it cannot be told (the server still enforces its own rule). */
export async function fetchVerificationStatus(api: CheckoutApi): Promise<VerificationStatus | null> {
  try {
    const raw = await api.get<unknown>(routes.verificationStatus, { auth: false });
    if (!isObject(raw) || typeof raw.required !== 'boolean') return null;
    return { required: raw.required, available: raw.available === true, codeLength: typeof raw.code_length === 'number' ? raw.code_length : CODE_LENGTH };
  } catch {
    return null;
  }
}

export async function sendCode(api: CheckoutApi, phone: string): Promise<{ expiresIn: number; resendIn: number }> {
  const raw = await api.post<unknown>(routes.verificationSend, { phone }, { auth: false });
  if (!isObject(raw) || raw.sent !== true) throw new ApiError('invalid_response', 'The server sent a reply the app could not read.');
  return { expiresIn: Number(raw.expires_in) || 0, resendIn: Number(raw.resend_in) || 0 };
}

export async function verifyCode(api: CheckoutApi, phone: string, code: string): Promise<{ token: string; expiresIn: number }> {
  const raw = await api.post<unknown>(routes.verificationVerify, { phone, code: cleanCode(code) }, { auth: false });
  if (!isObject(raw) || typeof raw.token !== 'string' || !raw.token) throw new ApiError('invalid_response', 'The server sent a reply the app could not read.');
  return { token: raw.token, expiresIn: Number(raw.expires_in) || 0 };
}

export const cleanCode = (value: string): string => value.replace(/\s/g, '');
export const isCode = (value: string, length = CODE_LENGTH): boolean => new RegExp(`^\\d{${length}}$`).test(cleanCode(value));

export interface OtpState {
  /** The server's requirement; false until it says otherwise. */
  required: boolean;
  available: boolean;
  /** The proof from /phone/verify, single-use. */
  token: string;
  /** The phone (digits) the token was earned for. */
  verifiedPhone: string;
}

export const initialOtp: OtpState = { required: false, available: false, token: '', verifiedPhone: '' };

/**
 * Whether the phone step is satisfied. Not required: never blocks. Required: the
 * token must be for the phone that is on the order now, so changing the number
 * after verifying means verifying again.
 */
export function phoneStepDone(otp: OtpState, phone: string): boolean {
  if (!otp.required) return true;
  return otp.token !== '' && otp.verifiedPhone === phoneDigits(phone);
}

/** Forget the proof (the server refused it, or it was used). */
export const clearedOtp = (otp: OtpState): OtpState => ({ ...otp, token: '', verifiedPhone: '' });

/** The token to send with the order: only when it was earned for this phone. */
export function tokenFor(otp: OtpState, phone: string): string | null {
  return otp.token && otp.verifiedPhone === phoneDigits(phone) ? otp.token : null;
}
