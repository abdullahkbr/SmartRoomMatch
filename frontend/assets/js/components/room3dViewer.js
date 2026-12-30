/** room3dViewer.js — the shopper's room as a textured 3D room at real size. */

import * as THREE from "three";
import { OrbitControls } from "three/addons/controls/OrbitControls.js";
import {
  CSS2DRenderer,
  CSS2DObject,
} from "three/addons/renderers/CSS2DRenderer.js";
import {
  WALL_T,
  cutaway,
  formatLength,
  gridLines,
  gridSpec,
  orthoHalfExtents,
  outsidePose,
  presetPose,
} from "../utils/roomViewMath.js";

/** Eye height for the inside view, metres. */
export const EYE_HEIGHT_M = 1.6;

/** Every camera preset; unknown names fall back to "orbit". */
export const VIEWS = ["orbit", "inside", "top", "front", "side"];
/** Views framed from outside the room, re-framed on resize until the shopper moves. */
const EXTERIOR = new Set(["orbit", "front", "side"]);

const OPENING_COLOURS = { door: 0xb5543c, window: 0x4f8fb0 };
/** Existing objects: a solid proxy where one is confirmed, an outline where it is only a possibility. */
const OBJECT_COLOURS = { physical: 0x6f6458, uncertain: 0xc08a2e };
const SHELL_COLOUR = 0xf3f0ea;
const BACKGROUND = 0xeceae4;
const OUTSIDE_FOV = 40;
/** Floor grid height: above the shadow catcher (2 mm), below the zones (6 mm),
 *  so the three never share a depth and cannot z-fight. */
const GRID_LIFT = 0.004;
/** Arrow-key step for turning the view, radians. */
const KEY_TURN = (8 * Math.PI) / 180;
/** Inside, the shopper may look up to this far above the horizon (the
 *  outside views stop just above the floor instead). */
const INSIDE_MAX_POLAR = Math.PI * 0.72;
const OUTSIDE_MAX_POLAR = Math.PI * 0.495;
/** Gap kept between a measurement label and the viewer's edge, CSS px. */
const DIM_EDGE_PX = 4;
/** Two labels collide when they overlap by more than this, CSS px (touching is fine). */
const LABEL_GAP_PX = 2;

export function createRoom3dViewer(
  container,
  { room, apiBase, unit, onError = () => {} },
) {
  const { width: W, length: L, height: H } = room.dimensions_m;
  let displayUnit = unit || room.input?.unit || "m";

  const renderer = new THREE.WebGLRenderer({ antialias: true });
  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
  renderer.outputColorSpace = THREE.SRGBColorSpace;
  renderer.shadowMap.enabled = true;
  renderer.shadowMap.type = THREE.PCFSoftShadowMap;
  renderer.domElement.className = "room3d__canvas";
  container.appendChild(renderer.domElement);

  const labels = new CSS2DRenderer();
  labels.domElement.className = "room3d__labels";
  container.appendChild(labels.domElement);

  const scene = new THREE.Scene();
  scene.background = new THREE.Color(BACKGROUND);

  const perspective = new THREE.PerspectiveCamera(OUTSIDE_FOV, 1, 0.05, 200);
  const ortho = new THREE.OrthographicCamera(-1, 1, 1, -1, 0.05, 100);
  let camera = perspective;

  const controls = new OrbitControls(camera, renderer.domElement);
  controls.enableDamping = true;
  controls.dampingFactor = 0.08;
  controls.screenSpacePanning = true;
  controls.maxPolarAngle = OUTSIDE_MAX_POLAR; // never under the floor
  // A user who has moved the camera keeps their framing on resize.
  let userMoved = false;
  controls.addEventListener("start", () => {
    userMoved = true;
  });

  // Restrained light for furniture and the wall shells; the photo surfaces
  // are unlit, so lighting cannot double-shade them or hide their geometry.
  scene.add(new THREE.HemisphereLight(0xfffaf2, 0x8a7f72, 1.25));
  const sun = new THREE.DirectionalLight(0xffffff, 1.1);
  sun.position.set(W * 0.35, H * 2.4, L * 0.9);
  sun.target.position.set(W / 2, 0, L / 2);
  sun.castShadow = true;
  sun.shadow.mapSize.set(1024, 1024);
  const reach = Math.max(W, L) * 0.75;
  Object.assign(sun.shadow.camera, {
    left: -reach,
    right: reach,
    top: reach,
    bottom: -reach,
    near: 0.5,
    far: 40,
  });
  sun.shadow.bias = -0.0005;
  sun.shadow.radius = 5;
  scene.add(sun, sun.target);

  // Frames still to draw (on-demand rendering, see the loop below). Declared
  // before anything that can ask for a redraw.
  let pending = 2;
  const invalidate = (frames = 2) => {
    pending = Math.max(pending, frames);
  };

  const roomGroup = new THREE.Group();
  const zonesGroup = new THREE.Group();
  const furnitureGroup = new THREE.Group();
  const openingsGroup = new THREE.Group();
  const objectsGroup = new THREE.Group();
  const dimsGroup = new THREE.Group();
  const gridGroup = new THREE.Group();
  scene.add(
    roomGroup,
    openingsGroup,
    objectsGroup,
    gridGroup,
    zonesGroup,
    furnitureGroup,
    dimsGroup,
  );

  /** Display layers: what is shown, never what exists. See setLayer(). */
  const layers = {
    grid: false,
    zones: true,
    furniture: true,
    measurements: true,
    clean: false,
  };
  const listeners = new Set();
  /** Grid lines go dark on a light floor photo and light on a dark one. */
  let floorIsLight = true;

  const disposables = [];
  const walls = {}; // name -> Group (photo face + shell)
  let ceiling = null;
  buildRoom();
  buildOpenings();
  buildObjects();
  buildDimensions();
  buildGrid();
  applyLayers();

  const floorPlane = new THREE.Plane(new THREE.Vector3(0, 1, 0), 0);
  const raycaster = new THREE.Raycaster();
  const ndc = new THREE.Vector2();

  let view = "orbit";
  let aspect = 1;
  const resizeObserver = new ResizeObserver(resize);
  resizeObserver.observe(container);
  resize();
  setView("orbit");

  const overlay = buildOverlay();

  const frameHooks = new Set();
  controls.addEventListener("change", () => invalidate());
  for (const type of [
    "pointerdown",
    "pointermove",
    "pointerup",
    "wheel",
    "keydown",
  ]) {
    renderer.domElement.addEventListener(type, () => invalidate(), {
      passive: true,
    });
  }
  window.addEventListener("keydown", onKeyInvalidate);
  function onKeyInvalidate() {
    invalidate();
  }
  renderer.setAnimationLoop(() => {
    if (controls.update()) invalidate();
    if (frameHooks.size) invalidate();
    if (pending <= 0) return;
    pending -= 1;
    applyCutaway();
    for (const fn of frameHooks) fn();
    renderer.render(scene, camera);
    labels.render(scene, camera);
    keepDimsOnScreen();
    declutterLabels();
  });

  // ── Room ──────────────────────────────────────────────────────────────

  function buildRoom() {
    const loader = new THREE.TextureLoader();
    const fallback = new THREE.Color(
      room.textures.fallback_wall_color || "#d8d2c8",
    );
    let failed = 0;

    function photoMaterial(key) {
      const url = room.textures[key];
      const mat = new THREE.MeshBasicMaterial({
        color: url ? 0xffffff : fallback,
      });
      track(mat);
      if (url) {
        loader.load(
          apiBase + url,
          (tex) => {
            tex.colorSpace = THREE.SRGBColorSpace;
            tex.anisotropy = Math.min(
              8,
              renderer.capabilities.getMaxAnisotropy(),
            );
            tex.generateMipmaps = true;
            tex.minFilter = THREE.LinearMipmapLinearFilter;
            track(tex);
            mat.map = tex;
            mat.needsUpdate = true;
            if (key === "floor") {
              const luma = averageLuma(tex.image);
              if (luma != null) {
                floorIsLight = luma > 0.45;
                buildGrid();
              }
            }
            invalidate();
          },
          undefined,
          () => {
            mat.color = fallback;
            mat.needsUpdate = true;
            if (++failed === 1)
              onError(
                "Some room textures could not be loaded; plain colours are shown instead.",
              );
          },
        );
      }
      return mat;
    }
    const shellMat = track(
      new THREE.MeshStandardMaterial({ color: SHELL_COLOUR, roughness: 0.95 }),
    );

    // Floor, facing up. After rotateX(-90deg) the plane's top edge (v = 1)
    // lies at the back, matching the texture's first row (z = 0).
    const floor = new THREE.Mesh(
      track(new THREE.PlaneGeometry(W, L).rotateX(-Math.PI / 2)),
      photoMaterial("floor"),
    );
    floor.position.set(W / 2, 0, L / 2);
    floor.name = "floor";
    // Shadows land on a transparent catcher just above the photo floor.
    const catcher = new THREE.Mesh(
      track(new THREE.PlaneGeometry(W, L).rotateX(-Math.PI / 2)),
      track(new THREE.ShadowMaterial({ opacity: 0.16 })),
    );
    catcher.position.set(W / 2, 0.002, L / 2);
    catcher.receiveShadow = true;
    // Floor slab under the walls, so the cut edge has a base.
    const slab = new THREE.Mesh(
      track(new THREE.BoxGeometry(W + 2 * WALL_T, 0.06, L + 2 * WALL_T)),
      shellMat,
    );
    slab.position.set(W / 2, -0.03 - 0.001, L / 2);
    slab.receiveShadow = true;

    // Ceiling, facing down. rotateX(+90deg) puts v = 1 at the front, so V
    // is flipped to keep the first texture row at the back.
    ceiling = new THREE.Mesh(
      track(
        flipUV(new THREE.PlaneGeometry(W, L).rotateX(Math.PI / 2), false, true),
      ),
      photoMaterial("ceiling"),
    );
    ceiling.position.set(W / 2, H, L / 2);

    const GAP = 0.003;
    const T = WALL_T - GAP;
    const fullW = W + 2 * WALL_T;
    walls.back = wall(
      new THREE.PlaneGeometry(W, H),
      photoMaterial("back"),
      [W / 2, H / 2, 0],
      [fullW, H, T],
      [W / 2, H / 2, -GAP - T / 2],
    );
    // Left wall (x = 0), facing +x. rotateY(+90deg) runs u toward -z, so U
    // is flipped: the texture's columns run back -> front (+z).
    walls.left = wall(
      flipUV(new THREE.PlaneGeometry(L, H).rotateY(Math.PI / 2), true, false),
      photoMaterial("left"),
      [0, H / 2, L / 2],
      [T, H, L],
      [-GAP - T / 2, H / 2, L / 2],
    );
    // Right wall (x = W), facing -x. rotateY(-90deg) runs u toward +z already.
    walls.right = wall(
      new THREE.PlaneGeometry(L, H).rotateY(-Math.PI / 2),
      photoMaterial("right"),
      [W, H / 2, L / 2],
      [T, H, L],
      [W + GAP + T / 2, H / 2, L / 2],
    );
    // Front wall (z = L), behind the camera: never photographed.
    walls.front = wall(
      new THREE.PlaneGeometry(W, H).rotateY(Math.PI),
      track(new THREE.MeshBasicMaterial({ color: fallback })),
      [W / 2, H / 2, L],
      [fullW, H, T],
      [W / 2, H / 2, L + GAP + T / 2],
    );

    roomGroup.add(floor, catcher, slab, ceiling, ...Object.values(walls));

    function wall(faceGeo, faceMat, facePos, shellSize, shellPos) {
      const group = new THREE.Group();
      const face = new THREE.Mesh(track(faceGeo), faceMat);
      face.position.set(...facePos);
      const shell = new THREE.Mesh(
        track(new THREE.BoxGeometry(...shellSize)),
        shellMat,
      );
      shell.position.set(...shellPos);
      shell.castShadow = false;
      shell.receiveShadow = true;
      group.add(face, shell);
      return group;
    }
  }

  function buildOpenings() {
    for (const op of room.openings || []) {
      const colour = OPENING_COLOURS[op.type] ?? 0x888888;
      const pts = openingCorners(op).map((p) => new THREE.Vector3(...p));
      const line = new THREE.LineLoop(
        track(new THREE.BufferGeometry().setFromPoints(pts)),
        track(new THREE.LineBasicMaterial({ color: colour })),
      );
      openingsGroup.add(line);
      const label = makeLabel(
        op.type === "door" ? "Door" : "Window",
        "room3d__tag room3d__tag--opening room3d__tag--" + op.type,
      );
      const c = pts
        .reduce((a, p) => a.add(p), new THREE.Vector3())
        .multiplyScalar(0.25);
      label.position.copy(c);
      openingsGroup.add(label);
      openingsGroup.userData[op.wall] = (
        openingsGroup.userData[op.wall] || []
      ).concat(line, label);
    }
  }

  /** Existing objects from the photo. */
  function buildObjects() {
    for (const ob of room.objects || []) {
      if (ob.x == null || ob.z == null || !(ob.width_m > 0) || !(ob.depth_m > 0)) continue;
      if (ob.kind !== "physical" && ob.kind !== "uncertain") continue;
      const solid = ob.kind === "physical";
      const colour = OBJECT_COLOURS[ob.kind];
      const w = ob.width_m,
        d = ob.depth_m,
        h = Math.max(ob.height_m || 0.5, 0.1);
      const box = track(new THREE.BoxGeometry(w, h, d));
      const mesh = new THREE.Mesh(
        box,
        track(
          new THREE.MeshStandardMaterial({
            color: colour,
            transparent: true,
            opacity: solid ? 0.42 : 0.12,
            roughness: 0.9,
            depthWrite: false,
          }),
        ),
      );
      mesh.position.set(ob.x + w / 2, h / 2, ob.z + d / 2);
      const edges = new THREE.LineSegments(
        track(new THREE.EdgesGeometry(box)),
        track(
          solid
            ? new THREE.LineBasicMaterial({ color: colour })
            : new THREE.LineDashedMaterial({ color: colour, dashSize: 0.07, gapSize: 0.05 }),
        ),
      );
      edges.position.copy(mesh.position);
      if (!solid) edges.computeLineDistances();
      objectsGroup.add(mesh, edges);

      const c = solid ? Math.max(0, ob.clearance_m || 0) : 0;
      if (c > 0) {
        const cw = Math.min(w + 2 * c, W - Math.max(ob.x - c, 0)),
          cd = Math.min(d + 2 * c, L - Math.max(ob.z - c, 0));
        const x0 = Math.max(ob.x - c, 0),
          z0 = Math.max(ob.z - c, 0);
        const band = new THREE.Mesh(
          track(new THREE.PlaneGeometry(cw, cd)),
          track(
            new THREE.MeshBasicMaterial({
              color: 0xd9a441,
              transparent: true,
              opacity: 0.16,
              depthWrite: false,
              side: THREE.DoubleSide,
            }),
          ),
        );
        band.rotation.x = -Math.PI / 2;
        band.position.set(x0 + cw / 2, 0.012, z0 + cd / 2);
        objectsGroup.add(band);
      }

      const name = String(ob.label || "object");
      const cap = name.charAt(0).toUpperCase() + name.slice(1);
      const label = makeLabel(
        solid ? `${cap} · estimated` : `${cap}? · please check`,
        "room3d__tag room3d__tag--object" + (solid ? "" : " room3d__tag--object-unsure"),
      );
      label.position.set(ob.x + w / 2, h + 0.12, ob.z + d / 2);
      objectsGroup.add(label);
    }
  }

  /** An opening's four corners in room space, a hair off its wall. */
  function openingCorners({ wall, x, y, w, h }) {
    const e = 0.006;
    if (wall === "back")
      return [
        [x, y, e],
        [x + w, y, e],
        [x + w, y + h, e],
        [x, y + h, e],
      ];
    if (wall === "left")
      return [
        [e, y, x],
        [e, y, x + w],
        [e, y + h, x + w],
        [e, y + h, x],
      ];
    return [
      [W - e, y, x],
      [W - e, y, x + w],
      [W - e, y + h, x + w],
      [W - e, y + h, x],
    ];
  }

  /** Width, length and ceiling-height annotations, outside the room. */
  function buildDimensions() {
    const off = WALL_T + 0.22;
    const sx = outsideSide(room) > 0 ? W + off : -off; // camera's side
    const hx = sx;
    const mat = track(new THREE.LineBasicMaterial({ color: 0x5e664f }));
    const tick = 0.08;
    const segs = [
      // width: along the front edge
      [
        [0, 0, L + off],
        [W, 0, L + off],
      ],
      [
        [0, 0, L + off - tick],
        [0, 0, L + off + tick],
      ],
      [
        [W, 0, L + off - tick],
        [W, 0, L + off + tick],
      ],
      // length: along the camera's side
      [
        [sx, 0, 0],
        [sx, 0, L],
      ],
      [
        [sx - tick, 0, 0],
        [sx + tick, 0, 0],
      ],
      [
        [sx - tick, 0, L],
        [sx + tick, 0, L],
      ],
      // height: up the back corner on the camera's side, fully in view
      [
        [hx, 0, -WALL_T],
        [hx, H, -WALL_T],
      ],
      [
        [hx - tick, 0, -WALL_T],
        [hx + tick, 0, -WALL_T],
      ],
      [
        [hx - tick, H, -WALL_T],
        [hx + tick, H, -WALL_T],
      ],
    ];
    const pts = segs.flat().map((p) => new THREE.Vector3(...p));
    dimsGroup.add(
      new THREE.LineSegments(
        track(new THREE.BufferGeometry().setFromPoints(pts)),
        mat,
      ),
    );
    dimsGroup.userData.labels = {
      width: placeDim([W / 2, 0, L + off + 0.18]),
      length: placeDim([sx + Math.sign(sx - W / 2) * 0.18, 0, L / 2]),
      height: placeDim([hx + Math.sign(hx - W / 2) * 0.12, H / 2, -WALL_T]),
    };
    updateDimensionText();
  }

  function placeDim(pos) {
    const label = makeLabel("", "room3d__dim");
    label.position.set(...pos);
    dimsGroup.add(label);
    return label;
  }

  function updateDimensionText() {
    const l = dimsGroup.userData.labels;
    l.width.element.textContent = `Width ${formatLength(W, displayUnit)}`;
    l.length.element.textContent = `Length ${formatLength(L, displayUnit)}`;
    l.height.element.textContent = `Ceiling ${formatLength(H, displayUnit)}`;
  }

  /** Floor grid in the shopper's unit, aligned with the room's own origin (back-left corner) and clipped to the floor. */
  function buildGrid() {
    for (const child of [...gridGroup.children]) {
      gridGroup.remove(child);
      child.geometry.dispose();
      child.material.dispose();
    }
    const { step, majorEvery } = gridSpec(displayUnit);
    const { minor, major } = gridLines(W, L, step, majorEvery);
    const colour = floorIsLight ? 0x2a2420 : 0xf6f1e7;
    const lines = (segs, opacity) => {
      const pts = segs.flatMap(([x0, z0, x1, z1]) => [
        new THREE.Vector3(x0, 0, z0),
        new THREE.Vector3(x1, 0, z1),
      ]);
      const obj = new THREE.LineSegments(
        new THREE.BufferGeometry().setFromPoints(pts),
        // No depth writes: the grid never hides the zones or furniture
        // drawn just above it, and drawing it cannot change the floor.
        new THREE.LineBasicMaterial({
          color: colour,
          transparent: true,
          opacity,
          depthWrite: false,
        }),
      );
      obj.position.y = GRID_LIFT;
      return obj;
    };
    gridGroup.add(lines(minor, 0.28), lines(major, 0.6));
    invalidate();
  }

  /** Show or hide the overlays. */
  function applyLayers() {
    const clean = layers.clean;
    gridGroup.visible = layers.grid && !clean;
    zonesGroup.visible = layers.zones && !clean;
    furnitureGroup.visible = layers.furniture;
    const cls = labels.domElement.classList;
    cls.toggle("is-hide-zones", !zonesGroup.visible);
    cls.toggle("is-hide-items", !layers.furniture);
    cls.toggle("is-hide-openings", clean);
    objectsGroup.visible = !clean;
    cls.toggle("is-hide-objects", clean);
    invalidate();
  }

  /** Slide a width / length / ceiling label back inside the viewer when it would be cut off by an edge. */
  const dimProbe = new THREE.Vector3();
  function keepDimsOnScreen() {
    if (!dimsGroup.visible) return;
    const w = container.clientWidth,
      h = container.clientHeight;
    for (const label of Object.values(dimsGroup.userData.labels)) {
      if (!label.visible) continue;
      const el = label.element;
      const halfW = el.offsetWidth / 2 + DIM_EDGE_PX;
      const halfH = el.offsetHeight / 2 + DIM_EDGE_PX;
      if (!el.offsetWidth || halfW * 2 > w || halfH * 2 > h) continue;
      dimProbe.setFromMatrixPosition(label.matrixWorld).project(camera);
      if (dimProbe.z < -1 || dimProbe.z > 1) continue; // behind the camera: CSS2DRenderer hides it
      const x = (dimProbe.x * 0.5 + 0.5) * w;
      const y = (-dimProbe.y * 0.5 + 0.5) * h;
      const cx = clamp(x, halfW, w - halfW);
      const cy = clamp(y, halfH, h - halfH);
      // Same transform CSS2DRenderer writes (centre anchor), nudged inside.
      if (cx !== x || cy !== y)
        el.style.transform = `translate(-50%,-50%) translate(${cx}px,${cy}px)`;
    }
  }

  /** Keep labels from covering one another (mostly a narrow-screen problem). */
  function declutterLabels() {
    const box = labels.domElement.getBoundingClientRect();
    const all = [...labels.domElement.children];
    for (const el of all) el.classList.remove("is-compact", "is-crowded");
    const items = all
      .map((el, i) => ({ el, i, rank: labelRank(el) }))
      .filter(
        (l) =>
          l.rank != null &&
          l.el.offsetWidth > 0 &&
          getComputedStyle(l.el).display !== "none",
      )
      .sort((a, b) => a.rank - b.rank || a.i - b.i);
    const placed = [];
    const rectOf = (el) => {
      const r = el.getBoundingClientRect();
      return {
        l: r.left - box.left,
        t: r.top - box.top,
        r: r.right - box.left,
        b: r.bottom - box.top,
      };
    };
    const hit = (a) =>
      placed.find(
        (p) =>
          Math.min(a.r, p.r) - Math.max(a.l, p.l) > LABEL_GAP_PX &&
          Math.min(a.b, p.b) - Math.max(a.t, p.t) > LABEL_GAP_PX,
      );
    for (const { el } of items) {
      let r = rectOf(el);
      const anchor = /translate\(([-\d.e]+)px,\s*([-\d.e]+)px\)/.exec(
        el.style.transform,
      );
      const onScreen =
        anchor &&
        +anchor[1] >= 0 &&
        +anchor[1] <= box.width &&
        +anchor[2] >= 0 &&
        +anchor[2] <= box.height;
      const cut = r.l < 0 || r.t < 0 || r.r > box.width || r.b > box.height;
      if (anchor && !onScreen && cut) {
        el.classList.add("is-crowded");
        continue;
      }
      if (onScreen) {
        const dx = r.l < 0 ? -r.l : r.r > box.width ? box.width - r.r : 0;
        const dy = r.t < 0 ? -r.t : r.b > box.height ? box.height - r.b : 0;
        if (dx || dy) {
          el.style.transform += ` translate(${dx}px,${dy}px)`;
          r = { l: r.l + dx, r: r.r + dx, t: r.t + dy, b: r.b + dy };
        }
      }
      if (hit(r) && el.classList.contains("room3d__tag--zone")) {
        el.classList.add("is-compact");
        r = rectOf(el);
      }
      let other = hit(r);
      if (other) {
        const h = r.b - r.t;
        const options = placed
          .flatMap((p) => [p.t - r.b - 2, p.b - r.t + 2])
          .filter(
            (dy) =>
              Math.abs(dy) <= 2 * h && r.t + dy >= 0 && r.b + dy <= box.height,
          )
          .sort((a, b) => Math.abs(a) - Math.abs(b));
        const dy = options.find((d) => !hit({ ...r, t: r.t + d, b: r.b + d }));
        if (dy != null) {
          el.style.transform += ` translate(0px,${dy}px)`;
          r = { ...r, t: r.t + dy, b: r.b + dy };
          other = null;
        }
      }
      if (other) {
        el.classList.add("is-crowded");
        continue;
      }
      placed.push(r);
    }
  }

  /** Label priority for declutterLabels (lower wins); null = not managed. */
  function labelRank(el) {
    const c = el.classList;
    if (c.contains("room3d__tag--item")) {
      return c.contains("is-selected")
        ? 0
        : c.contains("is-hover")
          ? 2
          : c.contains("is-invalid")
            ? 3
            : null;
    }
    if (c.contains("room3d__tag--zone"))
      return c.contains("is-selected") ? 1 : 6;
    if (c.contains("room3d__dim")) return 4;
    if (c.contains("room3d__tag--opening")) return 5;
    return null;
  }

  /** Hide walls the camera is outside of; ceiling only from inside. */
  function applyCutaway() {
    const hidden = cutaway(
      camera.position.toArray(),
      { width: W, length: L },
      view === "inside",
    );
    for (const [name, group] of Object.entries(walls)) {
      const visible = view === "top" ? true : !hidden[name];
      group.visible = visible;
      for (const o of openingsGroup.userData[name] || []) o.visible = visible;
    }
    // From above, wall faces would hide the floor's edge: show shells only.
    for (const group of Object.values(walls))
      group.children[0].visible = view !== "top";
    ceiling.visible = view === "inside";
    const measure = layers.measurements && !layers.clean;
    dimsGroup.visible = view !== "inside" && measure;
    // CSS2DRenderer checks each label's own flag, not its parents'.
    const dims = dimsGroup.userData.labels;
    dims.width.visible = dims.length.visible = view !== "inside" && measure;
    dims.height.visible = EXTERIOR.has(view) && measure;
  }

  // ── Views ─────────────────────────────────────────────────────────────

  /** "orbit" (outside, doll's house — the starting view), "front", "side", "inside" (eye height), or "top" (plan). */
  function setView(next) {
    if (!VIEWS.includes(next)) next = "orbit";
    // Spend any glide left over from a drag (damping) now, on the old pose;
    // otherwise it carries on after the preset is set and nudges it off.
    controls.enableDamping = false;
    controls.update();
    controls.enableDamping = true;
    view = next;
    userMoved = false;
    const top = next === "top";
    camera = top ? ortho : perspective;
    controls.object = camera;
    controls.enableZoom = true;
    controls.enablePan = true;
    controls.enableRotate = !top;
    controls.minDistance = 0.5;
    controls.maxDistance = 60;
    controls.minZoom = 0.5;
    controls.maxZoom = 6;
    // Inside, the eye may look up at the walls; outside, never under the floor.
    controls.maxPolarAngle =
      next === "inside" ? INSIDE_MAX_POLAR : OUTSIDE_MAX_POLAR;
    if (next === "inside") {
      const cam = room.camera || {};
      const x = clamp(cam.x ?? W / 2, 0.3, W - 0.3);
      const z = clamp(cam.z ?? L - 0.3, 0.3, L - 0.3);
      perspective.fov = 70;
      perspective.position.set(x, EYE_HEIGHT_M, z);
      // Orbiting about a point just ahead of the eye is looking around.
      controls.target.set(x, EYE_HEIGHT_M, z - 0.05);
      controls.minDistance = controls.maxDistance = 0.05;
      controls.enableZoom = false;
      controls.enablePan = false;
    } else if (top) {
      ortho.zoom = 1;
      ortho.position.set(W / 2, H + 20, L / 2);
      ortho.up.set(0, 0, -1); // back wall at the top of the screen
      controls.target.set(W / 2, 0, L / 2);
      ortho.lookAt(W / 2, 0, L / 2);
    } else {
      perspective.fov = OUTSIDE_FOV;
      frameExterior();
    }
    updateProjection();
    controls.update();
    invalidate();
    notify();
  }

  /** Position the perspective camera for the current outside view. */
  function frameExterior() {
    const size = { width: W, length: L, height: H };
    const side = outsideSide(room);
    const pose =
      view === "front"
        ? presetPose(size, perspective.fov, aspect, { azimuthDeg: 0 })
        : // The same side as the starting view: that side wall is cut away and
          // the wall the photo shows more of faces the viewer.
          view === "side"
          ? presetPose(size, perspective.fov, aspect, { azimuthDeg: 90 * side })
          : outsidePose(size, perspective.fov, aspect, side);
    perspective.position.set(...pose.position);
    controls.target.set(...pose.target);
  }

  function updateProjection() {
    perspective.aspect = aspect;
    perspective.updateProjectionMatrix();
    const { halfW, halfH } = orthoHalfExtents({ width: W, length: L }, aspect);
    Object.assign(ortho, {
      left: -halfW,
      right: halfW,
      top: halfH,
      bottom: -halfH,
    });
    ortho.updateProjectionMatrix();
  }

  function resize() {
    const w = Math.max(1, container.clientWidth);
    const h = Math.max(1, container.clientHeight);
    renderer.setSize(w, h, false);
    renderer.domElement.style.width = `${w}px`;
    renderer.domElement.style.height = `${h}px`;
    labels.setSize(w, h);
    aspect = w / h;
    // Keep the room filling the view as the page resizes, unless the shopper
    // has framed it themselves.
    if (EXTERIOR.has(view) && !userMoved) frameExterior();
    updateProjection();
    invalidate();
  }

  /** Zoom by a factor (>1 closer) for the on-screen +/- buttons. */
  function zoomBy(factor) {
    if (view === "inside") {
      perspective.fov = clamp(perspective.fov / factor, 35, 85);
      perspective.updateProjectionMatrix();
      return;
    }
    if (camera.isOrthographicCamera) {
      ortho.zoom = clamp(
        ortho.zoom * factor,
        controls.minZoom,
        controls.maxZoom,
      );
      ortho.updateProjectionMatrix();
    } else {
      const offset = perspective.position.clone().sub(controls.target);
      const len = clamp(
        offset.length() / factor,
        controls.minDistance,
        controls.maxDistance,
      );
      perspective.position.copy(controls.target).add(offset.setLength(len));
    }
    userMoved = true;
    invalidate();
  }

  /** Turn the view by angles (radians) around the controls' target, within the same limits a drag has. */
  function turnBy(dTheta, dPhi) {
    if (!controls.enableRotate) return;
    const offset = camera.position.clone().sub(controls.target);
    const s = new THREE.Spherical().setFromVector3(offset);
    s.theta += dTheta;
    s.phi = clamp(
      s.phi + dPhi,
      Math.max(0.05, controls.minPolarAngle),
      controls.maxPolarAngle,
    );
    camera.position
      .copy(controls.target)
      .add(new THREE.Vector3().setFromSpherical(s));
    camera.lookAt(controls.target);
    userMoved = true;
    controls.update();
    invalidate();
  }

  /** Keyboard, while the 3D view has focus: arrows turn and tilt, + / − zoom, 0 or Home resets the view. */
  function onViewKey(evt) {
    if (evt.altKey || evt.ctrlKey || evt.metaKey) return;
    if (evt.target !== container && evt.target !== renderer.domElement) return;
    const inside = view === "inside";
    // Inside, "up" looks up; outside, it raises the camera to look down more.
    const tilt = inside ? KEY_TURN : -KEY_TURN;
    const actions = {
      ArrowLeft: () => turnBy(KEY_TURN, 0),
      ArrowRight: () => turnBy(-KEY_TURN, 0),
      ArrowUp: () => turnBy(0, tilt),
      ArrowDown: () => turnBy(0, -tilt),
      "+": () => zoomBy(1.2),
      "=": () => zoomBy(1.2),
      "-": () => zoomBy(1 / 1.2),
      _: () => zoomBy(1 / 1.2),
      0: () => setView(view),
      Home: () => setView(view),
    };
    const act = actions[evt.key];
    if (!act) return;
    evt.preventDefault(); // no page scroll while steering the view
    act();
  }
  if (!container.hasAttribute("tabindex")) container.tabIndex = 0;
  container.addEventListener("keydown", onViewKey);

  function notify() {
    const snapshot = { view, layers: { ...layers } };
    for (const fn of listeners) fn(snapshot);
  }

  function buildOverlay() {
    const el = document.createElement("div");
    el.className = "room3d__zoom";
    el.innerHTML = `
      <button type="button" data-zoom="in" aria-label="Zoom in" title="Zoom in">+</button>
      <button type="button" data-zoom="out" aria-label="Zoom out" title="Zoom out">−</button>
      <button type="button" data-zoom="reset" aria-label="Reset camera" title="Reset camera">⟲</button>`;
    el.addEventListener("click", (e) => {
      const b = e.target.closest("[data-zoom]");
      if (!b) return;
      if (b.dataset.zoom === "in") zoomBy(1.2);
      else if (b.dataset.zoom === "out") zoomBy(1 / 1.2);
      else setView(view);
    });
    // Keep presses on the buttons from starting an orbit or a drag.
    el.addEventListener("pointerdown", (e) => e.stopPropagation());
    container.appendChild(el);
    return el;
  }

  // ── Picking ───────────────────────────────────────────────────────────

  function setPointer(evt) {
    const r = renderer.domElement.getBoundingClientRect();
    ndc.set(
      ((evt.clientX - r.left) / r.width) * 2 - 1,
      -((evt.clientY - r.top) / r.height) * 2 + 1,
    );
    raycaster.setFromCamera(ndc, camera);
  }

  /** Pointer -> floor point {x, z} in metres (unclamped), or null. */
  function floorPoint(evt) {
    setPointer(evt);
    const hit = new THREE.Vector3();
    return raycaster.ray.intersectPlane(floorPlane, hit)
      ? { x: hit.x, z: hit.z }
      : null;
  }

  /** Nearest intersected object among `objects` (recursive), or null. */
  function pick(evt, objects) {
    setPointer(evt);
    const hits = raycaster.intersectObjects(objects, true);
    return hits.length ? hits[0] : null;
  }

  function track(resource) {
    disposables.push(resource);
    return resource;
  }

  return {
    THREE,
    scene,
    controls,
    renderer,
    /** The active camera: perspective for outside/inside, orthographic for top. */
    get camera() {
      return camera;
    },
    zonesGroup,
    furnitureGroup,
    room: { width: W, length: L, height: H },
    get view() {
      return view;
    },
    setView,
    resetCamera: () => setView(view),
    zoomBy,
    turnBy,
    get unit() {
      return displayUnit;
    },
    setUnit(next) {
      displayUnit = next;
      updateDimensionText();
      buildGrid();
      invalidate();
      notify();
    },
    /** Show or hide a display layer: "grid", "zones", "furniture", "measurements" or "clean" (every overlay off at once. */
    setLayer(name, on) {
      if (!(name in layers)) return;
      layers[name] = Boolean(on);
      applyLayers();
      notify();
    },
    get layers() {
      return { ...layers };
    },
    /** Whether the editors' objects are on screen (hidden ones are not pickable). */
    isShown(name) {
      if (name === "zones") return layers.zones && !layers.clean;
      if (name === "furniture") return layers.furniture;
      return Boolean(layers[name]);
    },
    /** fn({view, layers}) after every view or layer change; returns an unsubscribe. */
    subscribe(fn) {
      listeners.add(fn);
      return () => listeners.delete(fn);
    },
    /** The overlay host: the positioned element the canvas fills. */
    container,
    /** Ask for a redraw after changing anything in the scene. */
    invalidate,
    floorPoint,
    pick,
    makeLabel,
    setControlsEnabled(on) {
      controls.enabled = on;
    },
    onFrame(fn) {
      frameHooks.add(fn);
      return () => frameHooks.delete(fn);
    },
    destroy() {
      renderer.setAnimationLoop(null);
      window.removeEventListener("keydown", onKeyInvalidate);
      container.removeEventListener("keydown", onViewKey);
      listeners.clear();
      resizeObserver.disconnect();
      controls.dispose();
      for (const r of disposables) r.dispose?.();
      for (const child of gridGroup.children) {
        child.geometry.dispose();
        child.material.dispose();
      }
      renderer.dispose();
      // Free the GL context now rather than at garbage collection: browsers
      // cap live contexts (~16), and every new scan builds a new viewer.
      renderer.forceContextLoss();
      overlay.remove();
      container.innerHTML = "";
    },
  };
}

/** Which side the outside camera stands on: +1 right, -1 left. */
export function outsideSide(room) {
  const cov = room.coverage || {};
  const openings = (wall) =>
    (room.openings || []).filter((o) => o.wall === wall).length;
  const left = (cov.left ?? 0) + 0.3 * openings("left");
  const right = (cov.right ?? 0) + 0.3 * openings("right");
  return right > left ? -1 : 1;
}

/** A floating HTML label positioned in 3D. */
export function makeLabel(text, className = "room3d__tag") {
  const el = document.createElement("div");
  el.className = className;
  el.textContent = text;
  return new CSS2DObject(el);
}

/** Mean brightness (0..1) of an image, from a tiny copy; null when it cannot be read. */
function averageLuma(image) {
  try {
    const c = document.createElement("canvas");
    c.width = c.height = 16;
    const g = c.getContext("2d", { willReadFrequently: true });
    g.drawImage(image, 0, 0, 16, 16);
    const px = g.getImageData(0, 0, 16, 16).data;
    let sum = 0;
    for (let i = 0; i < px.length; i += 4)
      sum += 0.2126 * px[i] + 0.7152 * px[i + 1] + 0.0722 * px[i + 2];
    return sum / (px.length / 4) / 255;
  } catch {
    return null;
  }
}

function flipUV(geometry, flipU, flipV) {
  const uv = geometry.attributes.uv;
  for (let i = 0; i < uv.count; i++) {
    uv.setXY(
      i,
      flipU ? 1 - uv.getX(i) : uv.getX(i),
      flipV ? 1 - uv.getY(i) : uv.getY(i),
    );
  }
  uv.needsUpdate = true;
  return geometry;
}

const clamp = (v, lo, hi) => Math.min(hi, Math.max(lo, v));
