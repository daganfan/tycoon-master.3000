import * as THREE from 'three';
import { GLTFLoader } from 'three/examples/jsm/loaders/GLTFLoader.js';
import { MeshoptDecoder } from 'three/examples/jsm/libs/meshopt_decoder.module.js';
import { mergeGeometries } from 'three/examples/jsm/utils/BufferGeometryUtils.js';

/**
 * Realistic room assets (public/assets/room/*.glb, built by tools/blender, see manifest.json there):
 * EXT_meshopt_compression + WebP textures, baked AO in UV1 (`occlusionTexture`, texCoord 1).
 * `loadRoomAssets` returns null on any failure so the caller falls back to the procedural room.
 */

export const ROOM_ASSET_NAMES = [
  'room_shell', 'desk', 'monitor_ultrawide', 'desk_chair', 'rug', 'wall_shelf', 'plant_monstera', 'desk_lamp', 'posters',
  'neon_sign', 'string_lights', 'mug_cream', 'mug_red', 'duck', 'keyboard', 'mouse', 'deskmat',
] as const;
export type RoomAssetName = (typeof ROOM_ASSET_NAMES)[number];

/** Give up (and use the procedural room) if the files have not arrived by then. */
const TIMEOUT_MS = 30_000;

export class RoomAssets {
  constructor(private readonly scenes: Map<string, THREE.Group>) {}

  /** A fresh instance (geometry and materials are shared with the loaded asset). */
  clone(name: RoomAssetName): THREE.Group {
    const s = this.scenes.get(name);
    if (!s) throw new Error(`room asset missing: ${name}`);
    return s.clone(true);
  }
}

const base = (): string => `${import.meta.env.BASE_URL}assets/room/`;

export async function loadRoomAssets(onProgress: (p: number) => void = () => {}): Promise<RoomAssets | null> {
  const loader = new GLTFLoader().setPath(base()).setMeshoptDecoder(MeshoptDecoder);
  const frac = new Map<string, number>();
  const report = () => onProgress(Math.min(1, [...frac.values()].reduce((a, b) => a + b, 0) / ROOM_ASSET_NAMES.length));
  const one = (name: string) =>
    new Promise<[string, THREE.Group]>((res, rej) =>
      loader.load(
        `${name}.glb`,
        (g) => {
          frac.set(name, 1);
          report();
          res([name, g.scene]);
        },
        (e) => {
          if (e.lengthComputable && e.total > 0) {
            frac.set(name, Math.min(0.99, e.loaded / e.total));
            report();
          }
        },
        (e) => rej(e instanceof Error ? e : new Error(`failed to load ${name}.glb`)),
      ),
    );
  try {
    const all = Promise.all(ROOM_ASSET_NAMES.map(one));
    let timer: ReturnType<typeof setTimeout> | undefined;
    const late = new Promise<never>((_, rej) => (timer = setTimeout(() => rej(new Error('room assets timed out')), TIMEOUT_MS)));
    const loaded = await Promise.race([all, late]).finally(() => clearTimeout(timer));
    const scenes = new Map(loaded);
    for (const s of scenes.values()) prepare(s);
    return new RoomAssets(scenes);
  } catch (e) {
    console.warn('[room] GLB assets unavailable, using the procedural room:', e);
    return null;
  }
}

/** Float32 attributes only (quantised data cannot be baked into a merged buffer), light textures, AO on UV1. */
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
    const mat = m.material as THREE.MeshStandardMaterial;
    for (const t of [mat.map, mat.normalMap, mat.roughnessMap, mat.aoMap, mat.emissiveMap]) if (t) t.anisotropy = 4;
    // The glTF emissive strength (KHR_materials_emissive_strength) is the "on" level the night mood scales.
    mat.userData.baseEmissive = mat.emissiveIntensity;
    // Lamps, neon and screens keep their light when a cosmetic skin recolours the furniture.
    if (mat.emissiveIntensity > 1 || mat.emissiveMap) mat.userData.noSkin = true;
  });
}

const KEEP = ['position', 'normal', 'uv', 'uv1', 'color'];

/**
 * Bake every mesh under `root` (relative to `root`) into one mesh per material: a static piece of
 * architecture or a rigid prop becomes a handful of draw calls. Meshes passing `keep` stay as they are.
 */
export function mergeStatic(root: THREE.Object3D, keep: (m: THREE.Mesh) => boolean = () => false): THREE.Object3D {
  root.updateWorldMatrix(true, true);
  const inv = new THREE.Matrix4().copy(root.matrixWorld).invert();
  const groups = new Map<THREE.Material, THREE.BufferGeometry[]>();
  const drop: THREE.Object3D[] = [];
  root.traverse((o) => {
    const m = o as THREE.Mesh;
    if (!m.isMesh || keep(m)) return;
    drop.push(m);
    const g = m.geometry.clone();
    g.applyMatrix4(new THREE.Matrix4().multiplyMatrices(inv, m.matrixWorld));
    for (const k of Object.keys(g.attributes)) if (!KEEP.includes(k)) g.deleteAttribute(k);
    const list = groups.get(m.material as THREE.Material) ?? [];
    list.push(g);
    groups.set(m.material as THREE.Material, list);
  });
  for (const o of drop) o.removeFromParent();
  for (const [material, geos] of groups) {
    // Only attributes every part has (a missing UV1 must not break the whole group).
    const common = KEEP.filter((k) => geos.every((g) => g.attributes[k]));
    for (const g of geos) for (const k of Object.keys(g.attributes)) if (!common.includes(k)) g.deleteAttribute(k);
    const merged = mergeGeometries(geos.map((g) => (g.index ? g.toNonIndexed() : g)), false);
    if (!merged) continue;
    const mesh = new THREE.Mesh(merged, material);
    mesh.name = material.name || 'merged';
    mesh.castShadow = true;
    mesh.receiveShadow = true;
    root.add(mesh);
  }
  return root;
}

/** Materials of a loaded asset by glTF name. */
export function findMaterial(root: THREE.Object3D, name: string): THREE.MeshStandardMaterial | null {
  let found: THREE.MeshStandardMaterial | null = null;
  root.traverse((o) => {
    const m = (o as THREE.Mesh).material as THREE.MeshStandardMaterial | undefined;
    if (!found && m?.name === name) found = m;
  });
  return found;
}

/** First mesh with this node name. */
export function findMesh(root: THREE.Object3D, name: string): THREE.Mesh | null {
  let found: THREE.Mesh | null = null;
  root.traverse((o) => {
    if (!found && o.name === name && (o as THREE.Mesh).isMesh) found = o as THREE.Mesh;
  });
  return found;
}
