/** cornerPicker.js — mark the far wall's four corners on the room photo. */

const HANDLE_R = 9; // drawn radius, CSS px
const HIT_R_MOUSE = 16; // grab distance, CSS px
const HIT_R_TOUCH = 28;
const LABELS = ["TL", "TR", "BR", "BL"];
/** Room around the photo for off-frame corners, as a share of its size.
 *  Matches the backend's CORNER_MARGIN_FRAC closely enough to stay valid. */
const MARGIN_FRAC = 0.35;

export function createCornerPicker(
  container,
  { imageUrl, imageSize, corners, vanishingPoint, onChange = () => {} },
) {
  const [imgW, imgH] = imageSize;
  const padX = imgW * MARGIN_FRAC;
  const padY = imgH * MARGIN_FRAC;
  const fullW = imgW + 2 * padX;
  const fullH = imgH + 2 * padY;
  const canvas = document.createElement("canvas");
  canvas.className = "corner-picker__canvas";
  canvas.setAttribute("role", "img");
  canvas.setAttribute("aria-label", "Room photo with draggable corner handles");
  container.innerHTML = "";
  container.appendChild(canvas);
  const ctx = canvas.getContext("2d");

  const initial = {
    corners: corners.map((p) => [...p]),
    vp: [...vanishingPoint],
  };
  let points = initial.corners.map((p) => [...p]);
  let vp = [...initial.vp];
  let dragging = null; // index 0..3, "vp", or null
  let image = null;
  let scale = 1; // CSS px per image px
  let destroyed = false;

  // No crossOrigin: pixels are only drawn, never read back, so a tainted
  // canvas is fine and the photo loads even without CORS headers.
  const img = new Image();
  img.onload = () => {
    image = img;
    layout();
  };
  img.onerror = () => {
    container.insertAdjacentHTML(
      "beforeend",
      `<p class="corner-picker__error">The photo could not be loaded.</p>`,
    );
  };
  img.src = imageUrl;

  function layout() {
    if (destroyed) return;
    const maxW = container.clientWidth || fullW;
    const maxH = Math.min(window.innerHeight * 0.75, 820);
    scale = Math.min(maxW / fullW, maxH / fullH);
    const cssW = Math.round(fullW * scale);
    const cssH = Math.round(fullH * scale);
    const dpr = window.devicePixelRatio || 1;
    canvas.style.width = `${cssW}px`;
    canvas.style.height = `${cssH}px`;
    canvas.width = Math.round(cssW * dpr);
    canvas.height = Math.round(cssH * dpr);
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    draw();
  }

  function draw() {
    if (!image) return;
    const w = fullW * scale,
      h = fullH * scale;
    ctx.clearRect(0, 0, w, h);
    // The margin is a checker-free flat grey with the photo's frame outlined,
    // so it reads as "outside the photo", not as part of the room.
    ctx.fillStyle = "#2a231d";
    ctx.fillRect(0, 0, w, h);
    ctx.drawImage(
      image,
      padX * scale,
      padY * scale,
      imgW * scale,
      imgH * scale,
    );
    ctx.save();
    ctx.strokeStyle = "rgba(255,255,255,.35)";
    ctx.setLineDash([4, 4]);
    ctx.strokeRect(padX * scale, padY * scale, imgW * scale, imgH * scale);
    ctx.restore();

    // Dim everything but the far wall so the quad reads at a glance.
    const quad = points.map(toCanvas);
    ctx.save();
    ctx.fillStyle = "rgba(0,0,0,.35)";
    ctx.beginPath();
    ctx.rect(0, 0, w, h);
    ctx.moveTo(...quad[0]);
    for (let i = 3; i >= 0; i--) ctx.lineTo(...quad[i]);
    ctx.closePath();
    ctx.fill("evenodd");
    ctx.restore();

    // Depth lines: from the vanishing point out through each corner.
    const v = toCanvas(vp);
    ctx.save();
    ctx.setLineDash([6, 6]);
    ctx.strokeStyle = "rgba(255,255,255,.75)";
    ctx.lineWidth = 1.25;
    for (const c of quad) {
      const dx = c[0] - v[0],
        dy = c[1] - v[1];
      const t = (4 * Math.max(w, h)) / Math.max(Math.hypot(dx, dy), 1);
      ctx.beginPath();
      ctx.moveTo(...c);
      ctx.lineTo(v[0] + dx * t, v[1] + dy * t);
      ctx.stroke();
    }
    ctx.restore();

    // The far wall outline.
    ctx.save();
    ctx.strokeStyle = "#E3C68F";
    ctx.lineWidth = 2.5;
    ctx.beginPath();
    ctx.moveTo(...quad[0]);
    for (let i = 1; i < 4; i++) ctx.lineTo(...quad[i]);
    ctx.closePath();
    ctx.stroke();
    ctx.restore();

    quad.forEach((p, i) => handle(p, "#C9A96E", LABELS[i], dragging === i));
    handle(v, "#86B073", "VP", dragging === "vp", true);
  }

  function handle([x, y], colour, label, active, ring = false) {
    ctx.save();
    ctx.beginPath();
    ctx.arc(x, y, HANDLE_R + (active ? 3 : 0), 0, Math.PI * 2);
    ctx.fillStyle = ring ? "rgba(0,0,0,.35)" : colour;
    ctx.fill();
    ctx.lineWidth = ring ? 3 : 2;
    ctx.strokeStyle = ring ? colour : "#16120F";
    ctx.stroke();
    ctx.font = "600 11px system-ui, sans-serif";
    ctx.fillStyle = "#fff";
    ctx.strokeStyle = "rgba(0,0,0,.7)";
    ctx.lineWidth = 3;
    ctx.strokeText(label, x + 13, y - 11);
    ctx.fillText(label, x + 13, y - 11);
    ctx.restore();
  }

  function toCanvas([x, y]) {
    return [(x + padX) * scale, (y + padY) * scale];
  }

  function toImage(evt) {
    const r = canvas.getBoundingClientRect();
    return [
      clamp((evt.clientX - r.left) / scale - padX, -padX, imgW + padX),
      clamp((evt.clientY - r.top) / scale - padY, -padY, imgH + padY),
    ];
  }

  function hit(evt) {
    const [x, y] = toImage(evt);
    const reach =
      (evt.pointerType === "touch" ? HIT_R_TOUCH : HIT_R_MOUSE) / scale;
    let best = null,
      bestD = reach;
    points.forEach(([px, py], i) => {
      const d = Math.hypot(px - x, py - y);
      if (d < bestD) {
        best = i;
        bestD = d;
      }
    });
    const dv = Math.hypot(vp[0] - x, vp[1] - y);
    if (dv < bestD) best = "vp";
    return best;
  }

  function onDown(evt) {
    const target = hit(evt);
    if (target === null) return;
    dragging = target;
    canvas.setPointerCapture?.(evt.pointerId);
    evt.preventDefault();
    draw();
  }
  function onMove(evt) {
    if (dragging === null) {
      canvas.style.cursor = hit(evt) !== null ? "grab" : "default";
      return;
    }
    const p = toImage(evt);
    if (dragging === "vp") vp = p;
    else points[dragging] = p;
    evt.preventDefault();
    draw();
  }
  function onUp(evt) {
    if (dragging === null) return;
    dragging = null;
    canvas.releasePointerCapture?.(evt.pointerId);
    draw();
    onChange();
  }

  canvas.addEventListener("pointerdown", onDown);
  canvas.addEventListener("pointermove", onMove);
  canvas.addEventListener("pointerup", onUp);
  canvas.addEventListener("pointercancel", onUp);
  // Touch drags on the handles must not scroll the page.
  canvas.style.touchAction = "none";
  const onResize = () => layout();
  window.addEventListener("resize", onResize);

  return {
    /** TL, TR, BR, BL in image pixels, rounded to 0.1 px. */
    getCorners: () => points.map(([x, y]) => [round1(x), round1(y)]),
    getVanishingPoint: () => [round1(vp[0]), round1(vp[1])],
    reset() {
      points = initial.corners.map((p) => [...p]);
      vp = [...initial.vp];
      draw();
      onChange();
    },
    /** Put the vanishing point back between the corners, at eye height. */
    recentreVanishingPoint() {
      const xs = points.map((p) => p[0]);
      const top = (points[0][1] + points[1][1]) / 2;
      const bottom = (points[2][1] + points[3][1]) / 2;
      vp = [xs.reduce((a, b) => a + b, 0) / 4, bottom - 0.53 * (bottom - top)];
      draw();
      onChange();
    },
    relayout: layout,
    destroy() {
      destroyed = true;
      window.removeEventListener("resize", onResize);
      container.innerHTML = "";
    },
  };
}

const clamp = (v, lo, hi) => Math.min(hi, Math.max(lo, v));
const round1 = (v) => Math.round(v * 10) / 10;
