/** scanProgress.js — the scanner's progress panel. */

import { STEPS, describe } from "../utils/scanStages.js";

const CHECK =
  '<svg viewBox="0 0 24 24" width="12" height="12" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="3" stroke-linecap="round" stroke-linejoin="round"><path d="M5 12.5l4.5 4.5L19 7.5"/></svg>';

export function createScanProgress(root, { onCancel, onRetry } = {}) {
  let started = 0;
  let timer = 0;
  let lastAnnounced = "";
  let state = null;

  root.innerHTML = `
    <div class="scan-progress" data-status="running">
      <div class="scan-progress__head">
        <p class="scan-progress__label" id="scan-progress-label"></p>
        <span class="scan-progress__pct" aria-hidden="true"></span>
      </div>
      <div class="scan-progress__bar" role="progressbar" aria-valuemin="0" aria-valuemax="100"
           aria-labelledby="scan-progress-label">
        <span class="scan-progress__fill"></span>
        <span class="scan-progress__live"></span>
      </div>
      <p class="scan-progress__detail"><span class="scan-progress__text"></span> <span class="scan-progress__time"></span></p>
      <ol class="scan-progress__steps">${STEPS.map(
        (s, i) => `
        <li data-i="${i}"><span class="scan-progress__dot" aria-hidden="true">${i + 1}</span><span class="scan-progress__name">${s.label}</span></li>`,
      ).join("")}
      </ol>
      <p class="scan-progress__sr" role="status" aria-live="polite"></p>
      <div class="scan-progress__actions">
        <button type="button" class="btn btn--outline btn--sm" data-act="cancel">Cancel</button>
        <button type="button" class="btn btn--primary btn--sm" data-act="retry">Try again</button>
      </div>
    </div>`;
  const el = {
    box: root.firstElementChild,
    label: root.querySelector(".scan-progress__label"),
    pct: root.querySelector(".scan-progress__pct"),
    bar: root.querySelector(".scan-progress__bar"),
    fill: root.querySelector(".scan-progress__fill"),
    live: root.querySelector(".scan-progress__live"),
    text: root.querySelector(".scan-progress__text"),
    time: root.querySelector(".scan-progress__time"),
    steps: [...root.querySelectorAll(".scan-progress__steps li")],
    sr: root.querySelector(".scan-progress__sr"),
    cancel: root.querySelector('[data-act="cancel"]'),
    retry: root.querySelector('[data-act="retry"]'),
  };
  el.cancel.addEventListener("click", () => onCancel?.());
  el.retry.addEventListener("click", () => onRetry?.());

  function tick() {
    if (!state || state.status !== "running") return;
    const s = Math.round((performance.now() - started) / 1000);
    el.time.textContent = s >= 3 ? `· ${s} s` : "";
  }

  function render(next, message = "") {
    state = next;
    const d = describe(state);
    const status = state.status;
    el.box.dataset.status = status;
    el.pct.textContent = `${d.percent}%`;
    el.fill.style.width = `${d.percent}%`;
    // The current step's share of the bar, animated: work is happening
    // there, without claiming how far through it is.
    const share = 100 / d.total;
    el.live.style.left = `${d.percent}%`;
    el.live.style.width =
      status === "running"
        ? `${Math.max(0, Math.min(share, 100 - d.percent))}%`
        : "0";
    el.bar.setAttribute("aria-valuenow", String(d.percent));
    const where = `Step ${d.stepNumber} of ${d.total}: ${d.label}`;
    el.bar.setAttribute("aria-valuetext", `${d.percent}% · ${where}`);

    if (status === "running") {
      el.label.textContent = `Step ${d.stepNumber} of ${d.total} · ${d.label}`;
      el.text.textContent = d.detail;
    } else if (status === "done") {
      el.label.textContent = d.label;
      el.text.textContent = message || d.detail;
      el.time.textContent = `· ${Math.round((performance.now() - started) / 1000)} s`;
    } else if (status === "failed") {
      el.label.textContent = `Stopped at step ${d.stepNumber} of ${d.total} · ${d.label}`;
      el.text.textContent = message || "The analysis could not be completed.";
      el.time.textContent = "";
    } else {
      el.label.textContent = "Scan cancelled";
      el.text.textContent =
        message ||
        "Nothing was changed. You can start again when you are ready.";
      el.time.textContent = "";
    }
    el.steps.forEach((li, i) => {
      const doneStep = status === "done" || i < state.step;
      const current = !doneStep && i === Math.min(state.step, d.total - 1);
      li.classList.toggle("is-done", doneStep);
      li.classList.toggle("is-current", current);
      li.classList.toggle("is-failed", current && status === "failed");
      if (current) li.setAttribute("aria-current", "step");
      else li.removeAttribute("aria-current");
      li.querySelector(".scan-progress__dot").innerHTML = doneStep
        ? CHECK
        : String(i + 1);
    });
    el.cancel.hidden = status !== "running" || !onCancel;
    el.retry.hidden =
      !(status === "failed" || status === "cancelled") || !onRetry;

    // Announce changes of step or outcome, not every percent.
    const say =
      status === "running"
        ? where
        : `${el.label.textContent}. ${el.text.textContent}`;
    if (say !== lastAnnounced) {
      el.sr.textContent = say;
      lastAnnounced = say;
    }
    if (status !== "running") clearInterval(timer);
  }

  return {
    /** Show the panel for a new scan. */
    start(initial) {
      started = performance.now();
      lastAnnounced = "";
      clearInterval(timer);
      timer = setInterval(tick, 1000);
      root.hidden = false;
      render(initial);
    },
    /** Redraw for a new state; `message` overrides the detail line at the end. */
    update: render,
    hide() {
      clearInterval(timer);
      root.hidden = true;
    },
    destroy() {
      clearInterval(timer);
      root.innerHTML = "";
    },
  };
}
