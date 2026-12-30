/**
 * The 3D room as a three.js scene on an expo-gl context. Builds the room at its real size (the
 * textured floor and the three back walls; the front wall and ceiling are left out so the room is
 * open to look into), the doors and windows, existing objects, empty zones and the furniture, and
 * answers "which piece is under this finger" and "where on the floor is this finger".
 *
 * Nothing in here knows about React. It renders on demand and frees everything in dispose().
 */
import type { ExpoWebGLRenderingContext } from 'expo-gl';
import * as THREE from 'three';

import { cameraPosition, FOV_DEG, type OrbitView } from './camera';
import { footprint } from './geometry';
import { createModelCache, loadTexture, uniformScale } from './textures';
import type { BuiltRoom, Placement, Zone } from './types';

const BACKGROUND = 0xeceae4;
const OPENING_COLOURS = { door: 0xb5543c, window: 0x4f8fb0 } as const;
const OUTLINE = { selected: 0x5e664f, valid: 0x5e7f4a, invalid: 0xb5543c } as const;
const PALETTE = [0xc9b79c, 0xa3b18a, 0x9fb3c8, 0xd4a5a5, 0xc7c2a1, 0xb5a7c9, 0xe0c097, 0x9ec5bd];
const colourFor = (subcategory: string): number => {
  let h = 0;
  for (const ch of subcategory) h = (h * 31 + ch.charCodeAt(0)) >>> 0;
  return PALETTE[h % PALETTE.length];
};

export interface PreviewState {
  id: string;
  x: number;
  z: number;
  rotation_deg: number;
  valid: boolean;
}

export interface SceneOptions {
  gl: ExpoWebGLRenderingContext;
  room: BuiltRoom;
  /** Turns a backend path ("/uploads/...", "./assets/...") into a full address. */
  resolveBackend: (path: string) => string;
  resolveModel: (path: string) => string | null;
  onWarning: (message: string) => void;
  /** A piece's model finished (or failed) loading: its state is shown in the panel. */
  onModelStatus: (placementId: string, status: ModelStatus) => void;
}

export type ModelStatus = 'loading' | 'model' | 'box' | 'too_large';

interface Entry {
  group: THREE.Group;
  box: THREE.Mesh;
  edges: THREE.LineSegments;
  outline: THREE.LineSegments;
  front: THREE.Mesh;
  productId: number;
  modelUrl: string | null;
  size: [number, number, number];
  status: ModelStatus;
  disposed: boolean;
}

export function createRoomScene(options: SceneOptions) {
  const { gl, room } = options;
  const { width: W, length: L, height: H } = room.dimensions;
  const width = gl.drawingBufferWidth;
  const height = gl.drawingBufferHeight;

  const canvasShim = { width, height, style: {}, clientWidth: width, clientHeight: height, addEventListener() {}, removeEventListener() {}, getContext: () => gl } as unknown as HTMLCanvasElement;
  const renderer = new THREE.WebGLRenderer({ canvas: canvasShim, context: gl as unknown as WebGLRenderingContext, antialias: false });
  renderer.setPixelRatio(1);
  renderer.setSize(width, height, false);
  renderer.outputColorSpace = THREE.SRGBColorSpace;
  renderer.setClearColor(BACKGROUND, 1);

  const scene = new THREE.Scene();
  scene.background = new THREE.Color(BACKGROUND);
  scene.add(new THREE.HemisphereLight(0xfffaf2, 0x8a7f72, 1.6));
  const sun = new THREE.DirectionalLight(0xffffff, 1.0);
  sun.position.set(W * 0.35, H * 2.4, L * 0.9);
  sun.target.position.set(W / 2, 0, L / 2);
  scene.add(sun, sun.target);

  const camera = new THREE.PerspectiveCamera(FOV_DEG, width / height, 0.05, 200);
  const roomGroup = new THREE.Group();
  const zonesGroup = new THREE.Group();
  const furnitureGroup = new THREE.Group();
  scene.add(roomGroup, zonesGroup, furnitureGroup);

  const owned: { dispose(): void }[] = [];
  const track = <T extends { dispose(): void }>(x: T): T => (owned.push(x), x);
  const models = createModelCache();
  const entries = new Map<string, Entry>();
  let disposed = false;
  let paused = false;
  let frames = 2;
  let raf = 0;
  let warned = false;

  // ── Rendering on demand ────────────────────────────────────────────────

  function tick() {
    raf = 0;
    if (disposed || paused) return;
    if (frames > 0) {
      frames -= 1;
      renderer.render(scene, camera);
      gl.endFrameEXP();
    }
    if (frames > 0) schedule();
  }
  function schedule() {
    if (!raf && !disposed && !paused) raf = requestAnimationFrame(tick);
  }
  function invalidate(n = 2) {
    frames = Math.max(frames, n);
    schedule();
  }

  // ── The room ───────────────────────────────────────────────────────────

  const fallback = new THREE.Color(room.textures.fallbackWallColor);

  function surface(key: 'floor' | 'back' | 'left' | 'right'): THREE.MeshBasicMaterial {
    const mat = track(new THREE.MeshBasicMaterial({ color: fallback, side: THREE.FrontSide }));
    const path = room.textures[key];
    if (path) {
      loadTexture(options.resolveBackend(path))
        .then((tex) => {
          if (disposed) return tex.dispose();
          track(tex);
          mat.map = tex;
          mat.color.set(0xffffff);
          mat.needsUpdate = true;
          invalidate();
        })
        .catch(() => {
          if (!warned) {
            warned = true;
            options.onWarning('Some room pictures could not be loaded, so plain colours are shown instead.');
          }
        });
    }
    return mat;
  }

  /** u -> 1 - u: the left wall's texture columns run back to front. */
  function flipU(geo: THREE.BufferGeometry): THREE.BufferGeometry {
    const uv = geo.getAttribute('uv') as THREE.BufferAttribute;
    for (let i = 0; i < uv.count; i++) uv.setX(i, 1 - uv.getX(i));
    uv.needsUpdate = true;
    return geo;
  }

  const floor = new THREE.Mesh(track(new THREE.PlaneGeometry(W, L).rotateX(-Math.PI / 2)), surface('floor'));
  floor.position.set(W / 2, 0, L / 2);
  const back = new THREE.Mesh(track(new THREE.PlaneGeometry(W, H)), surface('back'));
  back.position.set(W / 2, H / 2, 0);
  const left = new THREE.Mesh(track(flipU(new THREE.PlaneGeometry(L, H).rotateY(Math.PI / 2))), surface('left'));
  left.position.set(0, H / 2, L / 2);
  const right = new THREE.Mesh(track(new THREE.PlaneGeometry(L, H).rotateY(-Math.PI / 2)), surface('right'));
  right.position.set(W, H / 2, L / 2);
  roomGroup.add(floor, back, left, right);

  // Floor edge line, so the room's footprint reads even when the floor photo is plain.
  const edge = new THREE.LineSegments(track(new THREE.EdgesGeometry(new THREE.BoxGeometry(W, H, L))), track(new THREE.LineBasicMaterial({ color: 0x9a9a93 })));
  edge.position.set(W / 2, H / 2, L / 2);
  roomGroup.add(edge);

  // Doors and windows: thin coloured panels just in front of the wall they are in.
  for (const op of room.openings) {
    const mat = track(new THREE.MeshBasicMaterial({ color: OPENING_COLOURS[op.type], transparent: true, opacity: 0.55, side: THREE.DoubleSide }));
    const panel = new THREE.Mesh(track(new THREE.PlaneGeometry(op.w, op.h)), mat);
    const cy = op.y + op.h / 2;
    if (op.wall === 'back') panel.position.set(op.x + op.w / 2, cy, 0.01);
    else if (op.wall === 'left') (panel.rotation.y = Math.PI / 2), panel.position.set(0.01, cy, op.x + op.w / 2);
    else (panel.rotation.y = -Math.PI / 2), panel.position.set(W - 0.01, cy, op.x + op.w / 2);
    roomGroup.add(panel);
  }

  // Existing objects that keep furniture away: a flat grey proxy of the floor they take.
  for (const ob of room.objects) {
    if (!ob.blocks || ob.x == null || ob.z == null || !ob.width_m || !ob.depth_m) continue;
    const mesh = new THREE.Mesh(track(new THREE.BoxGeometry(ob.width_m, 0.4, ob.depth_m)), track(new THREE.MeshStandardMaterial({ color: 0x6f6458, transparent: true, opacity: 0.55 })));
    mesh.position.set(ob.x + ob.width_m / 2, 0.2, ob.z + ob.depth_m / 2);
    roomGroup.add(mesh);
  }

  // ── Zones ──────────────────────────────────────────────────────────────

  const zoneMat = track(new THREE.MeshBasicMaterial({ color: 0x5e7f4a, transparent: true, opacity: 0.22, side: THREE.DoubleSide, depthWrite: false }));
  function setZones(zones: readonly Zone[]) {
    for (const child of [...zonesGroup.children]) {
      zonesGroup.remove(child);
      (child as THREE.Mesh).geometry.dispose();
    }
    for (const z of zones) {
      const m = new THREE.Mesh(new THREE.PlaneGeometry(z.width_m, z.depth_m).rotateX(-Math.PI / 2), zoneMat);
      m.position.set(z.x + z.width_m / 2, 0.006, z.z + z.depth_m / 2);
      zonesGroup.add(m);
    }
    invalidate();
  }
  function setZonesVisible(visible: boolean) {
    zonesGroup.visible = visible;
    invalidate();
  }
  setZones(room.zones);

  // ── Furniture ──────────────────────────────────────────────────────────

  function createEntry(p: Placement): Entry {
    const w = p.width_m, h = p.height_m, d = p.depth_m;
    const group = new THREE.Group();
    const box = new THREE.Mesh(new THREE.BoxGeometry(w, h, d), new THREE.MeshStandardMaterial({ color: colourFor(p.subcategory), roughness: 0.9, transparent: true, opacity: 0.55, depthWrite: false }));
    box.position.y = h / 2; // base on the floor
    box.userData.placementId = p.placement_id;
    const edges = new THREE.LineSegments(new THREE.EdgesGeometry(new THREE.BoxGeometry(w, h, d)), new THREE.LineBasicMaterial({ color: 0x5b4636 }));
    edges.position.y = h / 2;
    const outline = new THREE.LineSegments(new THREE.EdgesGeometry(new THREE.BoxGeometry(w + 0.03, h + 0.03, d + 0.03)), new THREE.LineBasicMaterial({ color: OUTLINE.selected, depthTest: false }));
    outline.position.y = h / 2;
    outline.renderOrder = 10;
    outline.visible = false;
    // A wedge on the floor marks the front, so a turn can be read on a plain box.
    const m = Math.min(w, d);
    const front = new THREE.Mesh(new THREE.ConeGeometry(m * 0.12, m * 0.2, 3).rotateX(Math.PI / 2), new THREE.MeshBasicMaterial({ color: 0xffffff, transparent: true, opacity: 0.7 }));
    front.position.set(0, 0.02, d / 2 + m * 0.12);
    group.add(box, edges, outline, front);
    furnitureGroup.add(group);
    return { group, box, edges, outline, front, productId: p.product_id, modelUrl: p.model_url, size: [w, h, d], status: 'box', disposed: false };
  }

  function disposeEntry(e: Entry) {
    furnitureGroup.remove(e.group);
    e.group.traverse((o) => {
      if ((o.userData as { sharedModel?: boolean }).sharedModel) return;
      const mesh = o as THREE.Mesh;
      mesh.geometry?.dispose?.();
      const mat = mesh.material as THREE.Material | THREE.Material[] | undefined;
      for (const mm of Array.isArray(mat) ? mat : mat ? [mat] : []) mm.dispose();
    });
    e.disposed = true;
  }

  /** Replace the size box with the product's model at its true size, when a model can be had. Only for pieces actually in the room. */
  function attachModel(id: string, e: Entry) {
    const url = e.modelUrl ? options.resolveModel(e.modelUrl) : null;
    if (!url) return;
    e.status = 'loading';
    options.onModelStatus(id, 'loading');
    void models.load(url).then((result) => {
      if (e.disposed || disposed) return;
      if (result.kind !== 'model') {
        e.status = result.kind === 'too_large' ? 'too_large' : 'box';
        options.onModelStatus(id, e.status);
        return;
      }
      const model = result.scene.clone(true);
      model.traverse((o) => {
        (o.userData as { sharedModel?: boolean }).sharedModel = true; // geometry and materials belong to the cache
      });
      const size = new THREE.Box3().setFromObject(model).getSize(new THREE.Vector3());
      const scale = uniformScale([size.x, size.y, size.z], [e.size[0], e.size[1], e.size[2]]);
      if (!(scale > 0)) {
        e.status = 'box';
        options.onModelStatus(id, 'box');
        return;
      }
      model.scale.setScalar(scale);
      const scaled = new THREE.Box3().setFromObject(model);
      const centre = scaled.getCenter(new THREE.Vector3());
      model.position.set(-centre.x, -scaled.min.y, -centre.z);
      (e.box.material as THREE.Material).opacity = 0; // kept as an invisible touch target
      e.edges.visible = false;
      e.front.visible = false;
      e.group.add(model);
      e.status = 'model';
      options.onModelStatus(id, 'model');
      invalidate();
    });
  }

  /** Bring the scene's furniture in line with the editor's: add, move, turn and remove pieces. */
  function syncFurniture(placements: readonly Placement[], selectedId: string | null, invalid: ReadonlySet<string>, preview: PreviewState | null) {
    const ids = new Set(placements.map((p) => p.placement_id));
    for (const [id, e] of entries) {
      if (!ids.has(id)) {
        disposeEntry(e);
        entries.delete(id);
      }
    }
    for (const p of placements) {
      let e = entries.get(p.placement_id);
      if (!e || e.productId !== p.product_id || e.size[0] !== p.width_m || e.size[1] !== p.height_m || e.size[2] !== p.depth_m) {
        if (e) disposeEntry(e);
        e = createEntry(p);
        entries.set(p.placement_id, e);
        attachModel(p.placement_id, e);
      }
      const at = preview && preview.id === p.placement_id ? preview : p;
      e.group.position.set(at.x, 0, at.z);
      e.group.rotation.y = (at.rotation_deg * Math.PI) / 180;
      const kind = preview && preview.id === p.placement_id ? (preview.valid ? 'valid' : 'invalid') : p.placement_id === selectedId ? (invalid.has(p.placement_id) ? 'invalid' : 'selected') : invalid.has(p.placement_id) ? 'invalid' : null;
      e.outline.visible = kind !== null;
      if (kind) (e.outline.material as THREE.LineBasicMaterial).color.setHex(OUTLINE[kind]);
    }
    invalidate();
  }

  // ── Camera and picking ─────────────────────────────────────────────────

  function setView(view: OrbitView) {
    const [px, py, pz] = cameraPosition(view);
    camera.position.set(px, py, pz);
    camera.lookAt(view.target[0], view.target[1], view.target[2]);
    camera.updateMatrixWorld();
    invalidate();
  }

  const raycaster = new THREE.Raycaster();
  const ndc = new THREE.Vector2();
  const floorPlane = new THREE.Plane(new THREE.Vector3(0, 1, 0), 0);
  const hit = new THREE.Vector3();

  function aim(px: number, py: number, viewW: number, viewH: number) {
    ndc.set((px / viewW) * 2 - 1, -((py / viewH) * 2 - 1));
    raycaster.setFromCamera(ndc, camera);
  }

  /** The piece under a touch at (px, py) in a view of viewW x viewH points, or null. */
  function pick(px: number, py: number, viewW: number, viewH: number): string | null {
    aim(px, py, viewW, viewH);
    const hits = raycaster.intersectObjects([...entries.values()].map((e) => e.box), false);
    return hits.length ? (hits[0].object.userData.placementId as string) : null;
  }

  /** The point on the floor under a touch, or null (the touch is above the horizon). */
  function floorPoint(px: number, py: number, viewW: number, viewH: number): { x: number; z: number } | null {
    aim(px, py, viewW, viewH);
    return raycaster.ray.intersectPlane(floorPlane, hit) ? { x: hit.x, z: hit.z } : null;
  }

  function setAspect(aspect: number) {
    camera.aspect = aspect;
    camera.updateProjectionMatrix();
    invalidate();
  }

  return {
    setView,
    setAspect,
    setZones,
    setZonesVisible,
    syncFurniture,
    pick,
    floorPoint,
    invalidate,
    /** Stop drawing (app in the background, screen not in front). */
    pause() {
      paused = true;
      if (raf) cancelAnimationFrame(raf);
      raf = 0;
    },
    resume() {
      paused = false;
      invalidate();
    },
    footprintOf: footprint,
    /** Free every geometry, material, texture and model, and the renderer. Safe to call twice. */
    dispose() {
      if (disposed) return;
      disposed = true;
      if (raf) cancelAnimationFrame(raf);
      for (const e of entries.values()) disposeEntry(e);
      entries.clear();
      for (const child of [...zonesGroup.children]) (child as THREE.Mesh).geometry.dispose();
      for (const o of owned) o.dispose();
      owned.length = 0;
      void models.dispose();
      renderer.dispose();
    },
  };
}

export type RoomScene = ReturnType<typeof createRoomScene>;
