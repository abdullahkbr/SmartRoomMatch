/** floorFrame.js — floor-plane maths for moving furniture in the 3D preview. */

export function createFloorFrame(placement) {
  const H = placement?.homography;
  const grid = placement?.grid;
  if (!isMatrix3(H) || !grid || !Array.isArray(placement.camera_xyz)) return null;

  const Hinv = invert3(H);
  if (!Hinv) return null;

  const [imageW, imageH] = placement.image_size || [0, 0];
  const [camX, camY, camZ] = placement.camera_xyz.map(Number);
  const free = decodeBits(grid.free_bits, grid.rows * grid.cols);
  const view = viewTransform(placement.view_to_floor);
  if (!view) return null;
  // Cell centres are the grid's sample points, so a footprint is tested
  // against exactly the cells the server measured.
  const marginM = Math.max(0, Number(placement.margin_m) - grid.cell_m / 2);

  /** Image pixel -> floor point {x, z} in metres; null at or above the horizon. */
  function toFloor(px, py) {
    const [x, z, w] = apply(Hinv, px, py);
    if (!isNonZero(w)) return null;
    const point = { x: x / w, z: z / w };
    if (!Number.isFinite(point.x) || !Number.isFinite(point.z)) return null;
    // A pixel above the horizon back-projects behind the camera.
    return toPixel(point.x, point.z) ? point : null;
  }

  /** Floor point -> image pixel {px, py}; null when it has no image position. */
  function toPixel(x, z) {
    const [u, v, w] = apply(H, x, z);
    if (!(isNonZero(w) && w > 0)) return null;
    return { px: u / w, py: v / w };
  }

  /** Camera orbit around floor point (x, z), in model-viewer's convention. */
  function orbitTo(x, z) {
    const ox = camX - x;
    const oy = camY;
    const oz = camZ - z;
    const radiusM = Math.hypot(ox, oy, oz);
    return {
      thetaDeg: toDeg(Math.atan2(ox, oz)),
      phiDeg: toDeg(Math.acos(clamp(oy / radiusM, -1, 1))),
      radiusM,
    };
  }

  function isFreeCell(row, col) {
    if (row < 0 || col < 0 || row >= grid.rows || col >= grid.cols) return false;
    return free[row * grid.cols + col] === 1;
  }

  const handedness = frameHandedness();

  function frameHandedness() {
    const centre = toFloor(imageW / 2, imageH * 0.85);
    if (!centre) return 1;
    const o = toPixel(centre.x, centre.z);
    const ax = toPixel(centre.x + 0.1, centre.z);
    const az = toPixel(centre.x, centre.z + 0.1);
    if (!o || !ax || !az) return 1;
    // Seen from above, a right-handed Y-up frame turns X towards Z clockwise,
    // which in image coordinates (y down) is a positive cross product.
    const cross = (ax.px - o.px) * (az.py - o.py) - (ax.py - o.py) * (az.px - o.px);
    return cross < 0 ? -1 : 1;
  }

  /** Whether a footprint standing at (x, z), turned by `yawDeg`, lies wholly on free floor with the margin kept. */
  function footprintIsFree(x, z, widthM, depthM, yawDeg) {
    const halfW = widthM / 2 + marginM;
    const halfD = depthM / 2 + marginM;
    const a = toRad(handedness * yawDeg);
    const cos = Math.cos(a);
    const sin = Math.sin(a);

    // The footprint's corners on the floor, then in grid cells. The grid is
    // in the camera's view frame, which need not share the floor frame's axes.
    let colMin = Infinity, colMax = -Infinity, rowMin = Infinity, rowMax = -Infinity;
    for (const [lx, lz] of [[-halfW, -halfD], [halfW, -halfD], [halfW, halfD], [-halfW, halfD]]) {
      const g = view.fromFloor(x + lx * cos - lz * sin, z + lx * sin + lz * cos);
      const col = (g.x - grid.origin_x) / grid.cell_m;
      const row = (g.z - grid.origin_z) / grid.cell_m;
      colMin = Math.min(colMin, col); colMax = Math.max(colMax, col);
      rowMin = Math.min(rowMin, row); rowMax = Math.max(rowMax, row);
    }

    for (let row = Math.floor(rowMin); row <= Math.ceil(rowMax); row++) {
      for (let col = Math.floor(colMin); col <= Math.ceil(colMax); col++) {
        const cell = view.toFloor(grid.origin_x + col * grid.cell_m, grid.origin_z + row * grid.cell_m);
        const dx = cell.x - x;
        const dz = cell.z - z;
        // Into the piece's own axes: undo its turn.
        const along = dx * cos + dz * sin;
        const across = -dx * sin + dz * cos;
        const inside = Math.abs(along) <= halfW && Math.abs(across) <= halfD;
        if (inside && !isFreeCell(row, col)) return false;
      }
    }
    return true;
  }

  return {
    imageSize: { width: imageW, height: imageH },
    handedness,
    toFloor,
    toPixel,
    orbitTo,
    footprintIsFree,
  };
}

// ── helpers ────────────────────────────────────────────────────────────────

function isMatrix3(m) {
  return Array.isArray(m) && m.length === 3 &&
    m.every((row) => Array.isArray(row) && row.length === 3 && row.every(Number.isFinite));
}

function apply(m, a, b) {
  return [
    m[0][0] * a + m[0][1] * b + m[0][2],
    m[1][0] * a + m[1][1] * b + m[1][2],
    m[2][0] * a + m[2][1] * b + m[2][2],
  ];
}

/** Inverse of a 3x3 matrix by cofactors; null when singular. */
function invert3(m) {
  const [[a, b, c], [d, e, f], [g, h, i]] = m;
  const A = e * i - f * h;
  const B = -(d * i - f * g);
  const C = d * h - e * g;
  const det = a * A + b * B + c * C;
  if (!isNonZero(det)) return null;
  const k = 1 / det;
  return [
    [A * k, -(b * i - c * h) * k, (b * f - c * e) * k],
    [B * k, (a * i - c * g) * k, -(a * f - c * d) * k],
    [C * k, -(a * h - b * g) * k, (a * e - b * d) * k],
  ];
}

/** The grid's view frame (X across the picture, Z ahead, from the camera) to and from the homography's floor frame. */
function viewTransform(affine) {
  const m = Array.isArray(affine) ? affine : [[1, 0, 0], [0, 1, 0]];
  const [[a, b, tx], [c, d, tz]] = m;
  const det = a * d - b * c;
  if (![a, b, c, d, tx, tz].every(Number.isFinite) || !isNonZero(det)) return null;
  return {
    toFloor: (gx, gz) => ({ x: a * gx + b * gz + tx, z: c * gx + d * gz + tz }),
    fromFloor: (x, z) => {
      const ux = x - tx;
      const uz = z - tz;
      return { x: (d * ux - b * uz) / det, z: (-c * ux + a * uz) / det };
    },
  };
}

/** Base64 bit-packed grid (most significant bit first) -> one 0/1 per cell. */
function decodeBits(base64, count) {
  const bytes = atob(base64 || "");
  const out = new Uint8Array(count);
  for (let i = 0; i < count; i++) {
    const byte = bytes.charCodeAt(i >> 3);
    out[i] = (byte >> (7 - (i & 7))) & 1;
  }
  return out;
}

/** False for zero, near-zero and NaN alike — NaN fails every comparison. */
const isNonZero = (v) => Math.abs(v) > 1e-12;
const toDeg = (r) => (r * 180) / Math.PI;
const toRad = (d) => (d * Math.PI) / 180;
const clamp = (v, lo, hi) => Math.min(hi, Math.max(lo, v));
