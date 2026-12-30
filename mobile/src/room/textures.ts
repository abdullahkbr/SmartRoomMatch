/**
 * Pictures and models for three.js on the phone. There is no browser here, so three's own image
 * and model loaders (which need the DOM) are replaced:
 *  - a picture is downloaded to a file by expo-asset and handed to expo-gl as { localUri }, which
 *    expo-gl's texImage2D reads directly (this is how expo-three loads textures);
 *  - a GLB is fetched as bytes and parsed by three's GLTFLoader, after a size check, because the
 *    catalogue's models are large. Anything that fails gives null and the caller shows a size box.
 */
import { Asset } from 'expo-asset';
import { Image } from 'react-native';
import * as THREE from 'three';
import { GLTFLoader } from 'three/examples/jsm/loaders/GLTFLoader.js';

/** A texture from an image address, or throws (the caller keeps a plain colour). */
export async function loadTexture(url: string): Promise<THREE.Texture> {
  const asset = await Asset.fromURI(url).downloadAsync();
  const uri = asset.localUri ?? asset.uri;
  const { width, height } = await new Promise<{ width: number; height: number }>((resolve, reject) => Image.getSize(uri, (w, h) => resolve({ width: w, height: h }), reject));
  const texture = new THREE.Texture();
  // Passed to gl.texImage2D() as it is: expo-gl decodes the file itself.
  texture.image = { data: { localUri: uri, uri, width, height }, width, height };
  (texture as unknown as { isDataTexture: boolean }).isDataTexture = true;
  texture.colorSpace = THREE.SRGBColorSpace;
  texture.minFilter = THREE.LinearFilter;
  texture.magFilter = THREE.LinearFilter;
  texture.generateMipmaps = false;
  texture.needsUpdate = true;
  return texture;
}

/** The largest model the app will download and parse, bytes. A phone parsing a 30 MB textured model is likely to run out of memory. */
export const MAX_MODEL_BYTES = 12 * 1024 * 1024;

export type ModelResult = { kind: 'model'; scene: THREE.Object3D } | { kind: 'too_large'; bytes: number } | { kind: 'failed' };

/** One download per address at a time, remembered for the life of the scene. */
export function createModelCache() {
  const loads = new Map<string, Promise<ModelResult>>();
  const loader = new GLTFLoader();

  async function fetchModel(url: string): Promise<ModelResult> {
    try {
      const head = await fetch(url, { method: 'HEAD' });
      if (!head.ok) return { kind: 'failed' };
      const length = Number(head.headers.get('content-length'));
      if (Number.isFinite(length) && length > MAX_MODEL_BYTES) return { kind: 'too_large', bytes: length };
      const response = await fetch(url);
      if (!response.ok) return { kind: 'failed' };
      const buffer = await response.arrayBuffer();
      if (buffer.byteLength > MAX_MODEL_BYTES) return { kind: 'too_large', bytes: buffer.byteLength };
      const gltf = await new Promise<{ scene: THREE.Object3D }>((resolve, reject) => loader.parse(buffer, '', resolve, reject));
      return { kind: 'model', scene: gltf.scene };
    } catch {
      return { kind: 'failed' };
    }
  }

  return {
    load(url: string): Promise<ModelResult> {
      let p = loads.get(url);
      if (!p) {
        p = fetchModel(url);
        loads.set(url, p);
      }
      return p;
    },
    /** Free every model that was loaded. */
    async dispose(): Promise<void> {
      for (const p of loads.values()) {
        const r = await p;
        if (r.kind === 'model') disposeObject(r.scene);
      }
      loads.clear();
    },
  };
}

export type ModelCache = ReturnType<typeof createModelCache>;

/** Free the geometries, materials and textures under `root`. */
export function disposeObject(root: THREE.Object3D): void {
  root.traverse((o) => {
    const mesh = o as THREE.Mesh;
    mesh.geometry?.dispose?.();
    const mat = mesh.material as THREE.Material | THREE.Material[] | undefined;
    for (const m of Array.isArray(mat) ? mat : mat ? [mat] : []) {
      for (const value of Object.values(m)) if (value && (value as THREE.Texture).isTexture) (value as THREE.Texture).dispose();
      m.dispose();
    }
  });
}

/** Scale that fits a model's size inside the catalogue size without distorting it (as the website's uniformModelScale). */
export function uniformScale(model: [number, number, number], target: [number, number, number]): number {
  if (!(model[0] > 0 && model[1] > 0 && model[2] > 0)) return 0;
  return Math.min(target[0] / model[0], target[1] / model[1], target[2] / model[2]);
}
