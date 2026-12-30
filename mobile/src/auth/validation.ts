/**
 * Form checks for sign-in and registration. They mirror the backend's rules
 * (backend/app/api/account.py and backend/app/security/passwords.py) so the
 * shopper hears about a problem before the request; the server checks again
 * and has the last word.
 *
 * Each function returns a message for the first problem, or null when fine.
 */

export const PASSWORD_MIN = 8;
export const PASSWORD_MAX = 128;
export const NAME_MAX = 100;
const EMAIL_MAX = 254;

const EMAIL = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;
// eslint-disable-next-line no-control-regex
const CONTROL = /[\x00-\x1f\x7f]/;

/** Spaces collapsed to one and trimmed: how the backend stores a name. */
export function normalizeName(value: string): string {
  return value.split(/\s+/).filter(Boolean).join(' ');
}

export function validateEmail(value: string): string | null {
  const email = value.trim();
  if (!email) return 'Enter your e-mail address.';
  if (email.length > EMAIL_MAX || !EMAIL.test(email)) return 'Enter a valid e-mail address.';
  return null;
}

/** On sign-in the password is only required: its rules applied when it was chosen, not now. */
export function validateLoginPassword(value: string): string | null {
  return value ? null : 'Enter your password.';
}

export function validateName(value: string): string | null {
  const name = normalizeName(value);
  if (!name) return 'Enter your name.';
  if (name.length > NAME_MAX || CONTROL.test(name)) return `Enter a name of 1 to ${NAME_MAX} characters.`;
  return null;
}

/** The backend's rules for a new password. Length matters; composition rules do not. */
export function validateNewPassword(password: string, email = ''): string | null {
  if (!password) return 'Choose a password.';
  if (password.length < PASSWORD_MIN) return `Use at least ${PASSWORD_MIN} characters.`;
  if (password.length > PASSWORD_MAX) return `Use at most ${PASSWORD_MAX} characters.`;
  if (email && password.trim().toLowerCase() === email.trim().toLowerCase()) return 'The password must not be your e-mail address.';
  if (new Set(password).size < 3) return 'Choose a less repetitive password.';
  return null;
}

export function validateConfirm(password: string, confirm: string): string | null {
  if (!confirm) return 'Type the password again.';
  return password === confirm ? null : 'The two passwords do not match.';
}
