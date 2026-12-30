import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

import {
  PASSWORD_MAX,
  PASSWORD_MIN,
  defaultDesignName,
  designUrl,
  looksLikeEmail,
  parseSession,
  passwordProblem,
  roomText,
  sessionFromReply,
} from "../assets/js/utils/accountLogic.js";

const TOKEN = "rfc_" + "A".repeat(43);
const NOW = Date.parse("2026-12-28T12:00:00Z");
const stored = (over = {}) =>
  JSON.stringify({ token: TOKEN, expires_at: NOW + 60_000, name: "Ayesha", email: "a@example.com", ...over });

test("a good stored session is read back", () => {
  assert.deepEqual(parseSession(stored(), NOW), {
    token: TOKEN, expires_at: NOW + 60_000, name: "Ayesha", email: "a@example.com",
  });
});

test("a missing, expired, malformed or foreign session is no session", () => {
  assert.equal(parseSession(null, NOW), null);
  assert.equal(parseSession("", NOW), null);
  assert.equal(parseSession("{not json", NOW), null);
  assert.equal(parseSession("123", NOW), null);
  assert.equal(parseSession(stored({ expires_at: NOW }), NOW), null); // the very second it ends
  assert.equal(parseSession(stored({ expires_at: NOW - 1 }), NOW), null);
  assert.equal(parseSession(stored({ expires_at: "soon" }), NOW), null);
  assert.equal(parseSession(stored({ token: "abc.def" }), NOW), null); // an admin-style token is not a customer's
  assert.equal(parseSession(stored({ token: "rfc_short" }), NOW), null);
  assert.equal(parseSession(stored({ token: undefined }), NOW), null);
});

test("name and email are optional in what is stored", () => {
  const s = parseSession(JSON.stringify({ token: TOKEN, expires_at: NOW + 1000 }), NOW);
  assert.equal(s.name, "");
  assert.equal(s.email, "");
});

test("the server's reply is stored with a numeric expiry", () => {
  const raw = sessionFromReply({
    token: TOKEN, expires_at: "2026-12-29T12:00:00Z", customer: { name: "Ayesha", email: "a@example.com" },
  });
  const s = parseSession(raw, NOW);
  assert.equal(s.expires_at, Date.parse("2026-12-29T12:00:00Z"));
  assert.equal(s.token, TOKEN);
  assert.equal(parseSession(sessionFromReply({ token: TOKEN, expires_at: "garbage" }), NOW), null);
});

test("password checks mirror the server's rules", () => {
  assert.equal(PASSWORD_MIN, 8);
  assert.equal(PASSWORD_MAX, 128);
  assert.notEqual(passwordProblem("short"), "");
  assert.notEqual(passwordProblem("x".repeat(129)), "");
  assert.notEqual(passwordProblem("User@Example.com", "user@example.com"), "");
  assert.equal(passwordProblem("correct horse battery", "u@example.com"), "");
  assert.equal(passwordProblem("alllowercaseletters"), ""); // length matters, not mixed characters
});

test("e-mail check is loose on purpose; the server decides", () => {
  assert.ok(looksLikeEmail("a@b.co"));
  assert.ok(looksLikeEmail("  a@b.co "));
  for (const bad of ["", "a", "a@b", "a b@c.de", "@b.co"]) assert.equal(looksLikeEmail(bad), false, bad);
});

test("Open goes to the room view for that scan and design, and nowhere else", () => {
  const id = "0123456789abcdef0123456789abcdef";
  assert.equal(designUrl({ id: 7, upload_id: id }), `./room-view.html?upload_id=${id}&design=7`);
  for (const bad of [
    { id: 7, upload_id: "../../etc/passwd" },
    { id: 7, upload_id: id.toUpperCase() },
    { id: 7, upload_id: id + "x" },
    { id: 0, upload_id: id },
    { id: "7; drop", upload_id: id },
    { upload_id: id },
    null,
  ]) {
    assert.equal(designUrl(bad), null, JSON.stringify(bad));
  }
});

test("room size text", () => {
  assert.equal(roomText({ width: 4.2, length: 5.1, height: 2.7 }), "4.2 × 5.1 m");
  assert.equal(roomText({}), "");
  assert.equal(roomText(null), "");
});

test("a default design name carries the year", () => {
  assert.match(defaultDesignName(new Date("2026-12-28T12:00:00Z")), /^Room design, \d{1,2} \w+ 2026$/);
});

// ── Guests are left alone (checked in the source, where a browser is needed to run it) ──

const read = (p) => readFileSync(new URL(p, import.meta.url), "utf8");

test("account favourites use their own storage key and nothing deletes the guest list", () => {
  const src = read("../assets/js/components/favorites.js");
  assert.match(src, /GUEST_KEY = "srm_favorites"/);
  assert.match(src, /ACCOUNT_KEY = "srm_favorites_account"/);
  assert.doesNotMatch(src, /removeItem|\.clear\(/);
  // The account copy is only ever written under ACCOUNT_KEY by the sync; every other write uses the key in use.
  assert.doesNotMatch(src, /setItem\(GUEST_KEY/);
});

test("the account page never copies guest favourites into the account", () => {
  const src = read("../assets/js/pages/accountPage.js");
  assert.doesNotMatch(src, /addFavorite|favorites\.add|merge/i);
  assert.match(src, /kept separately/);
});

test("checkout does not depend on an account", () => {
  const src = read("../assets/js/pages/checkoutPage.js");
  assert.doesNotMatch(src, /accountApi|getSession|rf_customer_session/);
});
