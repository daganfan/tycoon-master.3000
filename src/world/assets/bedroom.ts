import * as THREE from 'three';
import { GLTFLoader } from 'three/examples/jsm/loaders/GLTFLoader.js';
import { MeshoptDecoder } from 'three/examples/jsm/libs/meshopt_decoder.module.js';
import { findMesh, mergeStatic } from '../roomAssets';

/**
 * Bedroom furniture, fixtures and props (public/assets/bedroom/*.glb, built by tools/blender/build_bedroom.py,
 * see manifest.json there). Preloaded once before the room is built; every getter returns null when the file
 * is missing, failed or `?procedural` is set, so callers keep their procedural visual.
 */

export const BEDROOM_ASSETS = [
  'desk_riser',
  'bed',
  'nightstand',
  'craft_table',
  'bookcase',
  'dresser',
  'pc_tower',
  'monitor_flat',
  'radiator',
  'door',
  'ceiling_lamp',
  'curtains',
  'sill_plant',
  'beanbag',
  'box',
  'fan',
  'lava_lamp',
  'piggy',
  'plant_snake',
  'side_table',
] as const;
/** Assets of the room group reused by bedroom props. */
const SHARED = { keyboard: 'room/keyboard.glb' } as const;
export type BedroomAsset = (typeof BEDROOM_ASSETS)[number] | keyof typeof SHARED;

const TIMEOUT_MS = 30_000;
const scenes = new Map<string, THREE.Group>();
let pending: Promise<void> | null = null;

const disabled = (): boolean =>
  typeof location !== 'undefined' && new URLSearchParams(location.search).has('procedural');

/** Load every bedroom GLB (once). Never rejects: whatever fails just stays procedural. */
export function preloadBedroomAssets(): Promise<void> {
  if (pending) return pending;
  if (disabled()) return (pending = Promise.resolve());
  const loader = new GLTFLoader()
    .setPath(`${import.meta.env.BASE_URL}assets/`)
    .setMeshoptDecoder(MeshoptDecoder);
  const files: [string, string][] = [
    ...BEDROOM_ASSETS.map((n) => [n, `bedroom/${n}.glb`] as [string, string]),
    ...Object.entries(SHARED),
  ];
  const all = Promise.allSettled(
    files.map(([name, file]) =>
      loader.loadAsync(file).then((g) => {
        prepare(g.scene);
        scenes.set(name, g.scene);
      }),
    ),
  ).then((res) => {
    const bad = res.filter((r) => r.status === 'rejected');
    if (bad.length)
      console.warn(
        `[bedroom] ${bad.length} GLB asset(s) unavailable, using procedural visuals for them`,
        (bad[0] as PromiseRejectedResult).reason,
      );
  });
  let timer: ReturnType<typeof setTimeout> | undefined;
  const late = new Promise<void>((res) => (timer = setTimeout(res, TIMEOUT_MS)));
  pending = Promise.race([all, late]).finally(() => clearTimeout(timer));
  return pending;
}

/** A fresh instance (geometry and materials shared with the loaded asset), or null. */
export function bedroomAsset(name: BedroomAsset): THREE.Group | null {
  const s = scenes.get(name);
  return s ? s.clone(true) : null;
}

/** A fresh instance merged into one mesh per material (rigid props), or null. */
export function bedroomStatic(name: BedroomAsset): THREE.Object3D | null {
  const s = bedroomAsset(name);
  return s ? mergeStatic(s) : null;
}

/**
 * Pull named meshes out of an asset into their own group placed at the first node's pivot (drawers, buttons):
 * the meshes keep their offsets relative to that pivot. Call before mergeStatic on the rest.
 */
export function takeNodes(root: THREE.Object3D, names: string[]): THREE.Group {
  const g = new THREE.Group();
  root.updateMatrixWorld(true);
  const meshes = names.map((n) => findMesh(root, n)).filter((m): m is THREE.Mesh => !!m);
  if (meshes[0]) g.position.copy(meshes[0].position);
  for (const m of meshes) {
    m.position.sub(g.position);
    g.add(m);
  }
  return g;
}

/** Float32 attributes (mergeStatic needs them), light texture filtering, emissive bits immune to furniture skins. */
function prepare(root: THREE.Object3D): void {
  root.traverse((o) => {
    const m = o as THREE.Mesh;
    if (!m.isMesh) return;
    const g = m.geometry;
    for (const [k, a] of Object.entries(g.attributes)) {
      if (
        (a as THREE.InterleavedBufferAttribute).isInterleavedBufferAttribute ||
        !(a.array instanceof Float32Array)
      ) {
        const f = new THREE.Float32BufferAttribute(a.count * a.itemSize, a.itemSize);
        for (let i = 0; i < a.count; i++)
          for (let c = 0; c < a.itemSize; c++) f.array[i * a.itemSize + c] = a.getComponent(i, c);
        g.setAttribute(k, f);
      }
    }
    m.castShadow = true;
    m.receiveShadow = true;
    const mat = m.material as THREE.MeshStandardMaterial;
    for (const t of [mat.map, mat.normalMap, mat.roughnessMap, mat.aoMap]) if (t) t.anisotropy = 4;
    mat.userData.baseEmissive = mat.emissiveIntensity;
    if (mat.emissiveIntensity > 1 || mat.emissiveMap) mat.userData.noSkin = true;
  });
}
