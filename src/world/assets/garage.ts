import * as THREE from 'three';
import { GLTFLoader } from 'three/examples/jsm/loaders/GLTFLoader.js';
import { MeshoptDecoder } from 'three/examples/jsm/libs/meshopt_decoder.module.js';
import { mergeGeometries } from 'three/examples/jsm/utils/BufferGeometryUtils.js';
import { mergeStatic } from '../roomAssets';

/**
 * Realistic garage assets (public/assets/garage/*.glb, built by tools/blender/build_garage.py, see the manifest there).
 * Each file holds several items as top-level nodes. `preloadGarageAssets` is awaited before the garage is built;
 * `garageAsset(name)` then hands out a fresh clone, or null (missing file, `?procedural`, load error) so the caller
 * falls back to its procedural visual. Only the visual is replaced: colliders and gameplay stay in the callers.
 */

const FILES = ['garage_factory', 'garage_props', 'garage_shell', 'garage_scrap'] as const;
const TIMEOUT_MS = 30_000;

const items = new Map<string, THREE.Object3D>();
let ready: Promise<void> | null = null;

const base = (): string => `${import.meta.env.BASE_URL}assets/garage/`;

/** Animated pivots (`item__Name` empties) and nodes the game looks up stay unmerged. */
const isPivot = (o: THREE.Object3D): boolean => o.name.includes('__') && !(o as THREE.Mesh).isMesh && o.children.length > 0;
const KEEP_SUFFIX = ['__rec', '__NorthWall'];

function keepMesh(root: THREE.Object3D, m: THREE.Mesh): boolean {
  for (let n: THREE.Object3D | null = m; n && n !== root; n = n.parent) {
    if (n !== m && isPivot(n)) return true;
    if (KEEP_SUFFIX.some((s) => n!.name.endsWith(s))) return true;
  }
  return false;
}

/** Float32 attributes (merging and Rapier-free CPU work need plain arrays), shadows on, light texture filtering. */
function prepare(root: THREE.Object3D): void {
  root.traverse((o) => {
    const m = o as THREE.Mesh;
    if (!m.isMesh) return;
    const g = m.geometry;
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
  });
}

function loadFile(loader: GLTFLoader, name: string): Promise<void> {
  return new Promise<void>((res, rej) =>
    loader.load(
      `${name}.glb`,
      (g) => {
        const root = g.scene.children[0] ?? g.scene;
        for (const item of [...root.children]) {
          prepare(item);
          if (name !== 'garage_scrap') mergeStatic(item, (m) => keepMesh(item, m));
          items.set(item.name, item);
        }
        res();
      },
      undefined,
      (e) => rej(e instanceof Error ? e : new Error(`failed to load ${name}.glb`)),
    ),
  ).catch((e: unknown) => console.warn(`[garage] ${name}.glb unavailable, using the procedural garage visuals:`, e));
}

/** Load every garage GLB (never rejects; missing pieces fall back to procedural). Skipped with `?procedural`. */
export function preloadGarageAssets(): Promise<void> {
  if (ready) return ready;
  if (typeof location !== 'undefined' && new URLSearchParams(location.search).has('procedural')) return (ready = Promise.resolve());
  const loader = new GLTFLoader().setPath(base()).setMeshoptDecoder(MeshoptDecoder);
  let timer: ReturnType<typeof setTimeout> | undefined;
  const late = new Promise<void>((res) => (timer = setTimeout(() => {
    console.warn('[garage] GLB assets timed out, using the procedural garage visuals');
    res();
  }, TIMEOUT_MS)));
  ready = Promise.race([Promise.all(FILES.map((f) => loadFile(loader, f))).then(() => undefined), late]).finally(() => clearTimeout(timer));
  return ready;
}

export function hasGarageAsset(name: string): boolean {
  return items.has(name);
}

/** A fresh instance of an item (geometry and materials shared), origin at the item origin, or null. */
export function garageAsset(name: string): THREE.Group | null {
  const src = items.get(name);
  if (!src) return null;
  const g = new THREE.Group();
  g.name = `glb:${name}`;
  for (const c of src.children) g.add(c.clone(true));
  return g;
}

/** Give every mesh using a material called `name` (or `name_ao`) its own copy, and return it. */
export function ownMaterial(root: THREE.Object3D, name: string): THREE.MeshStandardMaterial | null {
  let copy: THREE.MeshStandardMaterial | null = null;
  root.traverse((o) => {
    const m = o as THREE.Mesh;
    if (!m.isMesh) return;
    const mat = m.material as THREE.MeshStandardMaterial;
    if (mat.name !== name && mat.name !== `${name}_ao`) return;
    copy ??= mat.clone();
    m.material = copy;
  });
  return copy;
}

/** Replace every material called `name` (or `name_ao`) under root. */
export function swapMaterial(root: THREE.Object3D, name: string, to: THREE.Material): void {
  root.traverse((o) => {
    const m = o as THREE.Mesh;
    if (m.isMesh && ((m.material as THREE.Material).name === name || (m.material as THREE.Material).name === `${name}_ao`)) m.material = to;
  });
}

/** One merged geometry (position, normal, colour as vec3) of a whole item, for instancing (scrap). */
export function garageGeometry(name: string): THREE.BufferGeometry | null {
  const src = items.get(name);
  if (!src) return null;
  src.updateMatrixWorld(true);
  const inv = new THREE.Matrix4().copy(src.matrixWorld).invert();
  const parts: THREE.BufferGeometry[] = [];
  src.traverse((o) => {
    const m = o as THREE.Mesh;
    if (!m.isMesh) return;
    const g = (m.geometry.index ? m.geometry.toNonIndexed() : m.geometry.clone()) as THREE.BufferGeometry;
    g.applyMatrix4(new THREE.Matrix4().multiplyMatrices(inv, m.matrixWorld));
    const n = g.attributes.position!.count;
    const col = new Float32Array(n * 3).fill(1);
    const c = g.attributes.color;
    const tint = (m.material as THREE.MeshStandardMaterial).color;
    for (let i = 0; i < n; i++) {
      col[i * 3] = (c ? c.getX(i) : 1) * tint.r;
      col[i * 3 + 1] = (c ? c.getY(i) : 1) * tint.g;
      col[i * 3 + 2] = (c ? c.getZ(i) : 1) * tint.b;
    }
    for (const k of Object.keys(g.attributes)) if (k !== 'position' && k !== 'normal') g.deleteAttribute(k);
    g.setAttribute('color', new THREE.BufferAttribute(col, 3));
    parts.push(g);
  });
  return parts.length ? mergeGeometries(parts, false) : null;
}

/** Test hook: forget loaded assets. */
export function resetGarageAssets(): void {
  items.clear();
  ready = null;
}

export const GARAGE_ASSET_FILES = FILES;
