/**
 * Checkout form checks, mirroring the backend's order rules
 * (backend/app/api/orders.py OrderCreate): name 2+ characters, a valid e-mail,
 * a phone of at least 10 digits, an address of at least 10 characters. The phone
 * is also capped at 15 digits because phone verification (when on) refuses more.
 * The server checks again and has the last word. Pure.
 */
import { validateEmail } from '../auth/validation';

export interface CheckoutValues {
  name: string;
  email: string;
  phone: string;
  address: string;
}

export type CheckoutField = keyof CheckoutValues;
export type CheckoutErrors = Partial<Record<CheckoutField, string>>;

export const NAME_MIN = 2;
export const NAME_MAX = 100;
export const ADDRESS_MIN = 10;
export const ADDRESS_MAX = 500;
export const PHONE_MIN_DIGITS = 10;
export const PHONE_MAX_DIGITS = 15;

/** The phone as digits only, the form the server stores and checks verification against. */
export const phoneDigits = (phone: string): string => phone.replace(/\D/g, '');

export function validateFullName(value: string): string | null {
  const name = value.split(/\s+/).filter(Boolean).join(' ');
  if (name.length < NAME_MIN) return 'Enter your full name.';
  if (name.length > NAME_MAX) return `Use at most ${NAME_MAX} characters.`;
  return null;
}

export function validatePhone(value: string): string | null {
  if (/[A-Za-z]/.test(value)) return 'Use digits only (you may add + or spaces).';
  const n = phoneDigits(value).length;
  if (n < PHONE_MIN_DIGITS) return `Enter at least ${PHONE_MIN_DIGITS} digits. You will track the order with this number.`;
  if (n > PHONE_MAX_DIGITS) return `Enter at most ${PHONE_MAX_DIGITS} digits.`;
  return null;
}

export function validateAddress(value: string): string | null {
  const a = value.trim();
  if (a.length < ADDRESS_MIN) return 'Enter the full delivery address, including the city.';
  if (a.length > ADDRESS_MAX) return `Use at most ${ADDRESS_MAX} characters.`;
  return null;
}

export function validateCheckout(values: CheckoutValues): CheckoutErrors {
  const errors: CheckoutErrors = {};
  const name = validateFullName(values.name);
  const email = validateEmail(values.email);
  const phone = validatePhone(values.phone);
  const address = validateAddress(values.address);
  if (name) errors.name = name;
  if (email) errors.email = email;
  if (phone) errors.phone = phone;
  if (address) errors.address = address;
  return errors;
}

export const isValid = (errors: CheckoutErrors): boolean => Object.keys(errors).length === 0;
