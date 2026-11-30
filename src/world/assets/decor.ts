import * as THREE from 'three';
import { GLTFLoader } from 'three/examples/jsm/loaders/GLTFLoader.js';
import { MeshoptDecoder } from 'three/examples/jsm/libs/meshopt_decoder.module.js';
import type { Behavior } from '../decor/types';

/**
 * Blender-made visuals for decor recipes (public/assets/decor/*.glb, listed by the manifests below).
 * `swapDecorVisual` keeps the procedural build (and so its collider, behaviours and glowing parts) and swaps
 * only its static look: procedural meshes are dropped, except those under an animated node (`fx[i].node`)
 * or using a material a behaviour drives (pulse / flicker / hue). A GLB node named `fx<i>` replaces the
 * meshes of `fx[i].node` (its parts are authored at rest in the recipe frame and re-parented to that node).
 * Any failure leaves the procedural model untouched; `?procedural` skips the GLBs.
 */

const DIR = 'assets/decor/';
const MANIFESTS = ['manifest_a.json', 'manifest_b.json'];

type Entry = string | { file: string };
let files: Promise<Map<string, string>> | null = null;
const glbs = new Map<string, Promise<THREE.Group | null>>();

const enabled = (): boolean => typeof window !== 'undefined' && typeof fetch === 'function' && !new URLSearchParams(location.search).has('procedural');
const base = (): string => `${import.meta.env.BASE_URL}${DIR}`;

/** Read the manifests (cheap); GLBs load on first use. */
export function preloadDecorAssets(): void {
  if (!enabled() || files) return;
  files = Promise.all(
    MANIFESTS.map((m) =>
      fetch(base() + m)
        .then((r) => (r.ok ? (r.json() as Promise<{ assets?: Record<string, Entry> }>) : {}))
        .catch(() => ({})),
    ),
  ).then((list) => {
    const out = new Map<string, string>();
    for (const m of list) for (const [id, e] of Object.entries((m as { assets?: Record<string, Entry> }).assets ?? {})) out.set(id, typeof e === 'string' ? e : e.file);
    return out;
  });
}

function load(id: string): Promise<THREE.Group | null> {
  let p = glbs.get(id);
  if (!p) {
    preloadDecorAssets();
    p = (files ?? Promise.resolve(new Map<string, string>())).then((m) => {
      const file = m.get(id);
      if (!file) return null;
      return new GLTFLoader()
        .setMeshoptDecoder(MeshoptDecoder)
        .loadAsync(base() + file)
        .then((g) => g.scene)
        .catch((e: unknown) => {
          console.warn(`[decor] ${file} unavailable, keeping the procedural model:`, e);
          return null;
        });
    });
    glbs.set(id, p);
  }
  return p;
}

/** Swap the static look of a built recipe for its GLB once it has loaded (no-op without one). */
export function swapDecorVisual(id: string, group: THREE.Group, fx: Behavior[]): void {
  if (!enabled()) return;
  void load(id)
    .then((src) => {
      if (src) apply(src, group, fx);
    })
    .catch((e: unknown) => console.warn(`[decor] could not apply ${id}.glb, keeping the procedural model:`, e));
}

function apply(src: THREE.Group, group: THREE.Group, fx: Behavior[]): void {
  const inst = src.clone(true);
  const nodes = new Map<THREE.Object3D, number>();
  const mats = new Set<THREE.Material>();
  fx.forEach((f, i) => {
    if ('node' in f && f.node && !nodes.has(f.node)) nodes.set(f.node, i);
    if ('mat' in f && f.mat) mats.add(f.mat);
  });
  const replaced = new Set<THREE.Object3D>();
  for (const [node, i] of nodes) if (inst.getObjectByName(`fx${i}`)) replaced.add(node);
  const drop: THREE.Mesh[] = [];
  group.traverse((o) => {
    const m = o as THREE.Mesh;
    if (!m.isMesh || mats.has(m.material as THREE.Material)) return;
    let p: THREE.Object3D | null = m;
    while (p && p !== group && !nodes.has(p)) p = p.parent;
    if (!p || p === group || replaced.has(p)) drop.push(m);
  });
  for (const m of drop) m.removeFromParent();
  inst.traverse((o) => {
    const m = o as THREE.Mesh;
    if (!m.isMesh) return;
    m.castShadow = m.receiveShadow = true;
    // Own materials per prop: cosmetics recolour materials in place.
    const mat = (m.material as THREE.MeshStandardMaterial).clone();
    if ((mat as THREE.MeshPhysicalMaterial).transmission > 0 || mat.emissiveIntensity * mat.emissive.getHex() > 0) mat.userData.noSkin = true;
    m.material = mat;
  });
  group.add(inst);
  group.updateMatrixWorld(true);
  for (const [node, i] of nodes) {
    const rep = inst.getObjectByName(`fx${i}`);
    if (rep) for (const c of [...rep.children]) node.attach(c);
  }
}
