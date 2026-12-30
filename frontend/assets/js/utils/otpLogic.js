/** Phone verification at checkout: the small decisions, kept apart from the page so they can be tested. */

export const CODE_LENGTH = 6;

/** The phone as digits only: the form the server stores and checks against. */
export const phoneDigits = (phone) => String(phone ?? "").replace(/\D/g, "");

/** Whether what was typed can be a code (exactly six digits, spaces ignored). */
export const cleanCode = (value) => String(value ?? "").replace(/\s/g, "");
export const isCode = (value) => new RegExp(`^\\d{${CODE_LENGTH}}$`).test(cleanCode(value));

/** Whole seconds until ``resendAt`` (a ms timestamp); 0 when it has passed. */
export const secondsLeft = (resendAt, now = Date.now()) =>
  Math.max(0, Math.ceil((resendAt - now) / 1000));

/**
 * Whether the phone step is satisfied. ``otp`` is {required, token, verifiedPhone}.
 * When verification is not required, the step never blocks an order. When it is,
 * the token must have been earned for the phone that is on the order NOW, so
 * changing the number after verifying means verifying again.
 */
export function phoneStepDone(otp, phone) {
  if (!otp.required) return true;
  return Boolean(otp.token) && otp.verifiedPhone === phoneDigits(phone);
}

/** The state to go back to when the server says the verification is no longer usable. */
export const clearedOtp = (otp) => ({
  ...otp,
  token: "",
  verifiedPhone: "",
  stage: "idle",
  resendAt: 0,
});
