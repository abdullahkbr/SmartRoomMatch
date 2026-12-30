/** backNav.js — one Back control for the whole site.
 *
 * Going back uses the browser's history only when the page that sent the
 * shopper here is another page of this site. Anything else (a direct visit, a
 * link from another site, a new tab, the Safepay return) goes to a fixed,
 * sensible page instead, so Back never leaves RoomFit and never lands on a
 * page that would only bounce the shopper forward again.
 */

/** Pages the shopper is never sent back *to* by history: the payment-result page verifies a payment once and moves on, and the page before it may be Safepay's. */
export const NEVER_RETURN_TO = ["payment-result.html"];

/**
 * Per page: `fallback` is where Back goes without usable history; `avoid`
 * adds pages history must not return to from here; `fixed` always goes to a
 * fixed page and never uses history. Paths are relative to /pages.
 * The home page has no entry: there is nowhere meaningful to go back to.
 */
export const BACK_PAGES = {
  "products.html": { fallback: "../index.html" },
  "product-detail.html": { fallback: "./products.html" },
  "checkout.html": { fallback: "./products.html" },
  "payment-result.html": { fixed: "./products.html", label: "Back to shop" },
  "track-order.html": { fallback: "../index.html", avoid: ["checkout.html"] },
  "receipt.html": { fallback: "./track-order.html", avoid: ["checkout.html"] },
  "scanner.html": { fallback: "../index.html" },
  "room-view.html": { fallback: "./scanner.html" },
  "favorites.html": { fallback: "./products.html" },
  "account.html": { fallback: "../index.html" },
  "about.html": { fallback: "../index.html" },
  "credits.html": { fallback: "../index.html" },
  "admin.html": { fallback: "../index.html" },
};

/** The file a path names ("/pages/cart.html" -> "cart.html"; "/" -> "index.html"). */
export function pageName(pathname) {
  const last = String(pathname || "").split("/").filter(Boolean).pop() || "";
  return last.includes(".") ? last.toLowerCase() : "index.html";
}

/**
 * "history" when the browser's Back is safe, otherwise "fallback".
 * History is used only when the previous page is on the same origin, is not
 * this page again, is not a page we never return to, and there is more than
 * one entry to go back through (a link opened in a new tab has a referrer but
 * no history).
 */
export function chooseBack({ referrer, current, historyLength, avoid = [] }) {
  if (!referrer || !(historyLength > 1)) return "fallback";
  let from;
  let here;
  try {
    from = new URL(referrer);
    here = new URL(current);
  } catch {
    return "fallback";
  }
  if (from.origin !== here.origin) return "fallback";
  if (from.pathname === here.pathname) return "fallback";
  const name = pageName(from.pathname);
  if (NEVER_RETURN_TO.includes(name) || avoid.includes(name)) return "fallback";
  return "history";
}

const ARROW =
  '<svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M15 18l-6-6 6-6"/></svg>';

/** Where the control goes: a [data-back-mount] element, or just above a page's breadcrumb. */
function findMount(doc) {
  const slot = doc.querySelector("[data-back-mount]");
  if (slot) return { parent: slot, before: null };
  const crumb = doc.querySelector(".page-hero__breadcrumb, .pd-breadcrumb .container p");
  if (crumb?.parentElement) return { parent: crumb.parentElement, before: crumb };
  return null;
}

/**
 * Add the Back control to the current page. Returns the link, or null when
 * this page has none (home), has no place for it, or already has one.
 */
export function initBackNav({ doc = document, loc = location, hist = history } = {}) {
  const config = BACK_PAGES[pageName(loc.pathname)];
  if (!config) return null;
  if (doc.querySelector("[data-site-back]")) return null;
  const mount = findMount(doc);
  if (!mount) return null;

  const target = config.fixed || config.fallback;
  const label = config.label || "Back";
  const link = doc.createElement("a");
  link.className = "back-btn";
  link.href = target;
  link.setAttribute("data-site-back", "");
  link.setAttribute(
    "aria-label",
    config.fixed ? label : "Go back to the previous page",
  );
  link.innerHTML = `${ARROW}<span>${label}</span>`;

  // Without script, or for a modified click (new tab, new window), the link
  // simply opens the fallback page. A plain click uses history when it is safe.
  if (!config.fixed) {
    link.addEventListener("click", (event) => {
      if (event.defaultPrevented || event.button !== 0) return;
      if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
      const how = chooseBack({
        referrer: doc.referrer,
        current: loc.href,
        historyLength: hist.length,
        avoid: config.avoid,
      });
      if (how === "history") {
        event.preventDefault();
        hist.back();
      }
    });
  }

  mount.parent.insertBefore(link, mount.before);
  return link;
}
