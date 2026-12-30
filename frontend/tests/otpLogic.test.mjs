import { test } from "node:test";
import assert from "node:assert/strict";

import {
  CODE_LENGTH,
  clearedOtp,
  cleanCode,
  isCode,
  phoneDigits,
  phoneStepDone,
  secondsLeft,
} from "../assets/js/utils/otpLogic.js";

test("phone digits drop everything but digits", () => {
  assert.equal(phoneDigits("0300-123 4567"), "03001234567");
  assert.equal(phoneDigits(null), "");
});

test("a code is exactly six digits; spaces are ignored", () => {
  assert.equal(CODE_LENGTH, 6);
  assert.ok(isCode("123456"));
  assert.ok(isCode(" 123 456 "));
  assert.equal(cleanCode(" 123 456 "), "123456");
  for (const bad of ["", "12345", "1234567", "abcdef", "12-456", null, undefined]) {
    assert.equal(isCode(bad), false, String(bad));
  }
});

test("the resend countdown rounds up and stops at zero", () => {
  assert.equal(secondsLeft(10_500, 10_000), 1);
  assert.equal(secondsLeft(70_000, 10_000), 60);
  assert.equal(secondsLeft(5_000, 10_000), 0);
});

test("when verification is not required the step never blocks an order", () => {
  assert.equal(phoneStepDone({ required: false, token: "", verifiedPhone: "" }, "03001234567"), true);
});

test("when required, the order needs a token earned for this very phone", () => {
  const otp = { required: true, token: "t", verifiedPhone: "03001234567" };
  assert.equal(phoneStepDone(otp, "0300 1234567"), true);
  assert.equal(phoneStepDone(otp, "03337654321"), false); // phone changed after verifying
  assert.equal(phoneStepDone({ ...otp, token: "" }, "03001234567"), false);
  assert.equal(phoneStepDone({ required: true, token: "", verifiedPhone: "" }, "03001234567"), false);
});

test("clearing keeps the setting but drops the proof", () => {
  const cleared = clearedOtp({ required: true, available: true, token: "t", verifiedPhone: "0300", stage: "verified", resendAt: 5 });
  assert.deepEqual(cleared, { required: true, available: true, token: "", verifiedPhone: "", stage: "idle", resendAt: 0 });
});
