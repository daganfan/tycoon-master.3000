import * as THREE from 'three';
import { GLTFLoader } from 'three/examples/jsm/loaders/GLTFLoader.js';
import { MeshoptDecoder } from 'three/examples/jsm/libs/meshopt_decoder.module.js';
import { mergeStatic } from '../roomAssets';

/**
 * LAN Café assets (public/assets/cafe/*.glb, built by tools/blender/build_cafe.py; see manifest.json there).
 * `preloadCafeAssets` never rejects: on any failure (or with `?procedural`) every getter returns null and the
 * callers keep their procedural visuals. Geometry and materials are shared between clones.
 */
export const CAFE_ASSET_NAMES = [
  'cafe_shell', 'pc_station', 'counter', 'snack_shelf', 'casino_area', 'sign_casino', 'sign_lan', 'sign_garage', 'hatch_pad',
  'furn_sofa', 'furn_table', 'furn_bookshelf', 'furn_rug', 'furn_plant', 'furn_bed', 'furn_arcade', 'furn_lamp',
  'coin', 'bill', 'toy_duck', 'toy_sock', 'toy_remote',
] as const;
export type CafeAssetName = (typeof CAFE_ASSET_NAMES)[number];

const TIMEOUT_MS = 30_000;
const scenes = new Map<string, THREE.Group>();
let pending: Promise<void> | null = null;

function prepare(root: THREE.Object3D): void {
  root.traverse((o) => {
    const m = o as THREE.Mesh;
    if (!m.isMesh) return;
    const g = m.geometry;
    // Float32 attributes only: quantised (meshopt) data cannot be merged or re-based.
    for (const [k, a] of Object.entries(g.attributes)) {
      if ((a as THREE.InterleavedBufferAttribute).isInterleavedBufferAttribute || !(a.array instanceof Float32Array)) {
        const f = new THREE.Float32BufferAttribute(a.count * a.itemSize, a.itemSize);
        for (let i = 0; i < a.count; i++) for (let c = 0; c < a.itemSize; c++) f.array[i * a.itemSize + c] = a.getComponent(i, c);
        g.setAttribute(k, f);
      }
    }
    m.castShadow = true;
    m.receiveShadow = true;
    const mat = m.material as THREE.MeshStandardMaterial;
    for (const t of [mat.map, mat.normalMap, mat.roughnessMap, mat.aoMap, mat.emissiveMap]) if (t) t.anisotropy = 4;
    mat.userData.baseEmissive = mat.emissiveIntensity;
    if (mat.emissiveIntensity > 1 || mat.emissiveMap) mat.userData.noSkin = true;
  });
}

/** Load every café GLB once (call before building the café, cash and toys). Resolves even on failure. */
export function preloadCafeAssets(): Promise<void> {
  if (pending) return pending;
  if (typeof location !== 'undefined' && new URLSearchParams(location.search).has('procedural')) return (pending = Promise.resolve());
  const loader = new GLTFLoader().setPath(`${import.meta.env.BASE_URL}assets/cafe/`).setMeshoptDecoder(MeshoptDecoder);
  const all = Promise.all(CAFE_ASSET_NAMES.map((n) => loader.loadAsync(`${n}.glb`).then((g) => [n, g.scene] as const)));
  let timer: ReturnType<typeof setTimeout> | undefined;
  const late = new Promise<never>((_, rej) => (timer = setTimeout(() => rej(new Error('café assets timed out')), TIMEOUT_MS)));
  pending = Promise.race([all, late])
    .then((loaded) => {
      for (const [n, s] of loaded) {
        prepare(s);
        scenes.set(n, s);
      }
    })
    .catch((e: unknown) => {
      scenes.clear();
      console.warn('[cafe] GLB assets unavailable, using procedural visuals:', e);
    })
    .finally(() => clearTimeout(timer));
  return pending;
}

const merged = new Map<string, THREE.Group>();

/**
 * A fresh instance of a café asset, or null when the GLBs are not loaded.
 * `merge`: bake the asset into one mesh per material once (static props: a few draw calls per clone).
 */
export function cafeAsset(name: CafeAssetName, merge = false): THREE.Group | null {
  const s = scenes.get(name);
  if (!s) return null;
  if (!merge) return s.clone(true);
  let m = merged.get(name);
  if (!m) {
    m = mergeStatic(s.clone(true)) as THREE.Group;
    merged.set(name, m);
  }
  return m.clone(true);
}

/** Single-mesh assets (coin, bill) as a geometry with the node transform baked in, for InstancedMesh. */
export function cafeInstanced(name: 'coin' | 'bill'): { geometry: THREE.BufferGeometry; material: THREE.MeshStandardMaterial } | null {
  const s = scenes.get(name);
  if (!s) return null;
  let mesh: THREE.Mesh | null = null;
  s.updateWorldMatrix(true, true);
  s.traverse((o) => {
    if (!mesh && (o as THREE.Mesh).isMesh) mesh = o as THREE.Mesh;
  });
  if (!mesh) return null;
  const m = mesh as THREE.Mesh;
  const geometry = m.geometry.clone().applyMatrix4(m.matrixWorld);
  geometry.computeBoundingSphere();
  return { geometry, material: m.material as THREE.MeshStandardMaterial };
}

const TOYS: Record<string, CafeAssetName> = { duck: 'toy_duck', sock: 'toy_sock', remote: 'toy_remote' };

/**
 * Visual for an escaped toy (spawnToy kinds: 'duck', 'sock', anything else = TV remote), origin at the collider
 * centre. Null when the GLBs are not loaded (keep the procedural toy).
 */
export function toyModel(kind: string): THREE.Group | null {
  return cafeAsset(TOYS[kind] ?? 'toy_remote');
}
