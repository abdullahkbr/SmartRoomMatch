/** accountPage.js — pages/account.html: sign in or create an account, then see favourites and saved room designs. */

import {
  ACCOUNT_CHANGED,
  changePassword,
  deleteDesign,
  fetchMe,
  getSession,
  listDesigns,
  login,
  logout,
  register,
  updateDesign,
  updateName,
} from "../api/accountApi.js?v=1";
import { favorites } from "../components/favorites.js";
import { toastError, toastSuccess } from "../components/toast.js";
import { normalize } from "../utils/favoritesLogic.js";
import { designUrl, looksLikeEmail, passwordProblem, roomText } from "../utils/accountLogic.js?v=1";

function esc(s) {
  const d = document.createElement("div");
  d.textContent = String(s ?? "");
  return d.innerHTML;
}

let root = null;
let tab = "login";

export function initAccountPage(rootId = "account-root") {
  root = document.getElementById(rootId);
  if (!root) return;
  render();
  // Signing in or out here (or in another tab) redraws the page.
  document.addEventListener(ACCOUNT_CHANGED, render);
}

function render() {
  if (!root) return;
  if (getSession()) renderDashboard();
  else renderAuth();
}

// ── Signed out ─────────────────────────────────────────────────────────────

function renderAuth() {
  const isLogin = tab === "login";
  root.innerHTML = `
    <div class="acct-card">
      <div class="acct-tabs" role="group" aria-label="Sign in or create an account">
        <button type="button" class="acct-tab${isLogin ? " is-active" : ""}" data-tab="login" aria-pressed="${isLogin}">Sign in</button>
        <button type="button" class="acct-tab${isLogin ? "" : " is-active"}" data-tab="register" aria-pressed="${!isLogin}">Create account</button>
      </div>
      <p class="acct-lead">An account is optional. It keeps your favourites and saved room designs for you on any device. You can still browse, scan and check out without one.</p>
      <form id="acct-form" novalidate>
        ${isLogin ? "" : `<div class="form-group"><label for="acct-name">Your name</label>
          <input id="acct-name" name="name" type="text" autocomplete="name" maxlength="100" required /></div>`}
        <div class="form-group"><label for="acct-email">E-mail</label>
          <input id="acct-email" name="email" type="email" autocomplete="email" maxlength="254" required /></div>
        <div class="form-group"><label for="acct-password">Password</label>
          <input id="acct-password" name="password" type="password" autocomplete="${isLogin ? "current-password" : "new-password"}" maxlength="128" required />
          ${isLogin ? "" : `<small class="acct-hint">At least 8 characters. A few random words work well.</small>`}</div>
        <p class="acct-error" id="acct-error" role="alert"></p>
        <button type="submit" class="btn btn--primary btn--lg" id="acct-submit">${isLogin ? "Sign in" : "Create account"}</button>
      </form>
    </div>`;
  root.querySelectorAll("[data-tab]").forEach((b) =>
    b.addEventListener("click", () => {
      tab = b.dataset.tab;
      renderAuth();
    }),
  );
  root.querySelector("#acct-form").addEventListener("submit", onAuthSubmit);
}

async function onAuthSubmit(e) {
  e.preventDefault();
  const f = e.currentTarget;
  const err = root.querySelector("#acct-error");
  const btn = root.querySelector("#acct-submit");
  const email = f.elements.email.value.trim();
  const password = f.elements.password.value;
  const name = f.elements.name?.value.trim() ?? "";
  const problem =
    tab === "register" && name.length < 1
      ? "Please enter your name."
      : !looksLikeEmail(email)
        ? "Enter a valid e-mail address."
        : tab === "register"
          ? passwordProblem(password, email)
          : password
            ? ""
            : "Enter your password.";
  if (problem) {
    err.textContent = problem;
    return;
  }
  err.textContent = "";
  btn.disabled = true;
  try {
    if (tab === "register") await register({ name, email, password });
    else await login({ email, password });
    // The sign-in event redraws the page as the dashboard.
  } catch (ex) {
    err.textContent = ex?.message || "Something went wrong. Please try again.";
    btn.disabled = false;
  }
}

// ── Signed in ──────────────────────────────────────────────────────────────

async function renderDashboard() {
  const session = getSession();
  root.innerHTML = `
    <div class="acct-grid">
      <section class="acct-card" aria-labelledby="acct-hello">
        <h2 id="acct-hello">Hello, ${esc(session.name || "there")}</h2>
        <p class="acct-muted">${esc(session.email)}</p>
        <div class="acct-actions"><button type="button" class="btn btn--outline btn--sm" id="acct-logout">Sign out</button></div>
        <h3>Profile</h3>
        <form id="acct-name-form" class="acct-inline" novalidate>
          <label for="acct-newname">Name</label>
          <input id="acct-newname" type="text" maxlength="100" value="${esc(session.name)}" />
          <button type="submit" class="btn btn--outline btn--sm">Save</button>
        </form>
        <h3>Change password</h3>
        <form id="acct-pw-form" novalidate>
          <div class="form-group"><label for="acct-oldpw">Current password</label>
            <input id="acct-oldpw" type="password" autocomplete="current-password" maxlength="128" /></div>
          <div class="form-group"><label for="acct-newpw">New password</label>
            <input id="acct-newpw" type="password" autocomplete="new-password" maxlength="128" /></div>
          <p class="acct-error" id="acct-pw-error" role="alert"></p>
          <button type="submit" class="btn btn--outline btn--sm">Change password</button>
          <p class="acct-muted">Other browsers where you are signed in will be signed out.</p>
        </form>
      </section>

      <div>
        <section class="acct-card" aria-labelledby="acct-fav-title">
          <h2 id="acct-fav-title">Favourites</h2>
          <p id="acct-fav-text" class="acct-muted">Loading…</p>
          <p id="acct-guest-note" class="acct-muted" hidden></p>
          <a class="btn btn--outline btn--sm" href="./favorites.html">View favourites</a>
        </section>
        <section class="acct-card" aria-labelledby="acct-designs-title">
          <h2 id="acct-designs-title">Saved room designs</h2>
          <div id="acct-designs" aria-live="polite"><p class="acct-muted">Loading…</p></div>
        </section>
      </div>
    </div>`;

  root.querySelector("#acct-logout").addEventListener("click", async () => {
    await logout();
    toastSuccess("Signed out.");
  });
  root.querySelector("#acct-name-form").addEventListener("submit", onRename);
  root.querySelector("#acct-pw-form").addEventListener("submit", onChangePassword);

  try {
    await fetchMe(); // a session the server no longer knows ends here and redraws as signed out
  } catch (ex) {
    if (ex?.status === 401) return;
  }
  if (!getSession()) return;
  loadFavorites();
  loadDesigns();
}

async function loadFavorites() {
  await favorites.sync();
  const n = favorites.count;
  const text = root?.querySelector("#acct-fav-text");
  if (text) {
    text.textContent = n
      ? `${n} saved in your account. They are here on any device you sign in on.`
      : "Nothing saved yet. Tap the heart on a product to keep it here.";
  }
  // Guest favourites are a separate list, kept untouched. Say so, and never fold them into the account unasked.
  let guest = 0;
  try {
    guest = normalize(JSON.parse(localStorage.getItem("srm_favorites"))).length;
  } catch {
    guest = 0;
  }
  const note = root?.querySelector("#acct-guest-note");
  if (note && guest) {
    note.hidden = false;
    note.textContent = `${guest} favourite${guest === 1 ? "" : "s"} you saved as a guest on this device ${guest === 1 ? "is" : "are"} kept separately and not deleted. They show again when you sign out.`;
  }
}

async function loadDesigns() {
  const box = root?.querySelector("#acct-designs");
  if (!box) return;
  let designs;
  try {
    designs = await listDesigns();
  } catch (ex) {
    if (ex?.status !== 401) box.innerHTML = `<p class="acct-error">Could not load your designs. ${esc(ex?.message || "")}</p>`;
    return;
  }
  if (!designs.length) {
    box.innerHTML = `<p class="acct-muted">No saved designs yet. Scan a room, arrange furniture in 3D, then choose “Save to my account”.</p>
      <a class="btn btn--primary btn--sm" href="./scanner.html">Scan a room</a>`;
    return;
  }
  box.innerHTML = `<ul class="acct-designs">${designs
    .map((d) => {
      const url = designUrl(d);
      const when = d.updated_at ? new Date(d.updated_at).toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" }) : "";
      const meta = [roomText(d.room), `${d.pieces} piece${d.pieces === 1 ? "" : "s"}`, when && `saved ${when}`].filter(Boolean).join(" · ");
      return `<li>
        <div><strong>${esc(d.name)}</strong><small>${esc(meta)}</small></div>
        <div class="acct-actions">
          ${url ? `<a class="btn btn--primary btn--sm" href="${esc(url)}">Open</a>` : ""}
          <button type="button" class="btn btn--outline btn--sm" data-rename="${d.id}" data-name="${esc(d.name)}">Rename</button>
          <button type="button" class="btn btn--outline btn--sm" data-delete="${d.id}" data-name="${esc(d.name)}">Delete</button>
        </div></li>`;
    })
    .join("")}</ul>`;
  box.querySelectorAll("[data-rename]").forEach((b) =>
    b.addEventListener("click", async () => {
      const name = window.prompt("New name for this design", b.dataset.name);
      if (name === null || !name.trim()) return;
      try {
        await updateDesign(b.dataset.rename, { name: name.trim() });
        loadDesigns();
      } catch (ex) {
        toastError(ex?.message || "Could not rename the design.");
      }
    }),
  );
  box.querySelectorAll("[data-delete]").forEach((b) =>
    b.addEventListener("click", async () => {
      if (!window.confirm(`Delete “${b.dataset.name}”? This cannot be undone.`)) return;
      try {
        await deleteDesign(b.dataset.delete);
        toastSuccess("Design deleted.");
        loadDesigns();
      } catch (ex) {
        toastError(ex?.message || "Could not delete the design.");
      }
    }),
  );
}

async function onRename(e) {
  e.preventDefault();
  const name = root.querySelector("#acct-newname").value.trim();
  if (!name) {
    toastError("Please enter a name.");
    return;
  }
  try {
    const me = await updateName(name);
    // Keep the stored copy (used for the greeting) in step.
    const raw = JSON.parse(localStorage.getItem("rf_customer_session") || "null");
    if (raw) localStorage.setItem("rf_customer_session", JSON.stringify({ ...raw, name: me.name }));
    toastSuccess("Name saved.");
    document.dispatchEvent(new CustomEvent(ACCOUNT_CHANGED));
  } catch (ex) {
    toastError(ex?.message || "Could not save the name.");
  }
}

async function onChangePassword(e) {
  e.preventDefault();
  const err = root.querySelector("#acct-pw-error");
  const oldPw = root.querySelector("#acct-oldpw").value;
  const newPw = root.querySelector("#acct-newpw").value;
  const problem = !oldPw ? "Enter your current password." : passwordProblem(newPw, getSession()?.email || "");
  err.textContent = problem;
  if (problem) return;
  try {
    await changePassword(oldPw, newPw);
    root.querySelector("#acct-pw-form").reset();
    toastSuccess("Password changed.");
  } catch (ex) {
    err.textContent = ex?.message || "Could not change the password.";
  }
}
