import * as THREE from 'three';
import { GLTFLoader } from 'three/examples/jsm/loaders/GLTFLoader.js';
import { MeshoptDecoder } from 'three/examples/jsm/libs/meshopt_decoder.module.js';
import type { Behavior } from '../decor/types';

/**
 * Blender GLB visuals for decor recipes (public/assets/decor/<id>.glb, listed in manifest_<group>.json, built by
 * tools/blender/build_decor_<group>.py). Generic and shared by every decor group: the recipe still builds the
 * procedural model (collider, footprint and behaviours come from it), then the GLB replaces its visual once loaded.
 *
 * GLB conventions (game axes, origin at the base centre, facing +Z):
 * - root children are the static visual;
 * - a node `FX<i>` holds the parts animated by behaviour `fx[i]`: its children (in that pivot's local space) replace
 *   the procedural pivot's meshes (`FX<i>_mouth` likewise for a singing mouth); a pivot with no `FX<i>` stays procedural;
 * - a material whose name contains `FXMAT<i>` becomes `fx[i].mat` (pulse / flicker / hue). Without one, the procedural
 *   meshes using that material are kept (e.g. canvas-texture labels).
 * Any failure leaves the procedural visual. `?procedural` skips the GLBs.
 */

const GROUPS = ['a', 'b'];
type Entry = { file: string | string[]; group: string };
const base = (): string => `${import.meta.env.BASE_URL}assets/decor/`;
let manifest: Promise<Map<string, Entry>> | null = null;
const files = new Map<string, Promise<THREE.Group | null>>();

/** Fetch the decor manifests (cheap); GLBs load on first use. */
export function preloadDecorAssets(): Promise<Map<string, Entry>> {
  manifest ??= (async () => {
    const map = new Map<string, Entry>();
    if (typeof location === 'undefined' || new URLSearchParams(location.search).has('procedural')) return map;
    await Promise.all(
      GROUPS.map(async (g) => {
        try {
          const r = await fetch(`${base()}manifest_${g}.json`);
          if (!r.ok) return;
          const j = (await r.json()) as { assets?: Record<string, { file?: string | string[] }> };
          for (const [id, e] of Object.entries(j.assets ?? {})) if (e.file) map.set(id, { file: e.file, group: g });
        } catch {
          /* no manifest: procedural decor */
        }
      }),
    );
    return map;
  })();
  return manifest;
}

function load(file: string): Promise<THREE.Group | null> {
  let p = files.get(file);
  if (!p) {
    const loader = new GLTFLoader().setPath(base()).setMeshoptDecoder(MeshoptDecoder);
    p = loader.loadAsync(file).then(
      (g) => g.scene,
      (e) => {
        console.warn(`[decor] ${file} unavailable, keeping the procedural model:`, e);
        return null;
      },
    );
    files.set(file, p);
  }
  return p;
}

/** Swap the visual of a built decor prop for its GLB (async; no-op when there is none). */
export function applyDecorAsset(id: string, group: THREE.Object3D, fx: Behavior[], variant = 0): void {
  void preloadDecorAssets()
    .then((m) => {
      const e = m.get(id);
      if (!e) return null;
      const list = Array.isArray(e.file) ? e.file : [e.file];
      return load(list[variant % list.length]!).then((scene) => {
        if (!scene) return;
        // Group b was authored with its own convention (fx<i> parts in the recipe frame).
        if (e.group === 'b') applyGroupB(scene, group, fx);
        else swapDecorVisual(group, scene, fx);
      });
    })
    .catch((err) => console.warn(`[decor] ${id}: GLB swap failed`, err));
}

type Mat = THREE.MeshStandardMaterial;

/** Exported for tests. */
export function swapDecorVisual(group: THREE.Object3D, scene: THREE.Object3D, fx: Behavior[]): void {
  let src = scene.clone(true);
  // Blender exports wrap everything in one root empty (identity transform): step into it.
  while (src.children.length === 1 && !(src.children[0] as THREE.Mesh).isMesh && !/^FX\d/.test(src.children[0]!.name)) src = src.children[0]!;
  // Materials per instance: behaviours and cosmetic skins mutate them.
  const mats = new Map<THREE.Material, Mat>();
  src.traverse((o) => {
    const m = o as THREE.Mesh;
    if (!m.isMesh) return;
    const old = m.material as Mat;
    if (!mats.has(old)) {
      const c = old.clone();
      if (c.emissiveIntensity > 1 || c.emissiveMap || /FXMAT/.test(c.name)) c.userData.noSkin = true;
      mats.set(old, c);
    }
    m.material = mats.get(old)!;
    m.castShadow = m.receiveShadow = true;
  });
  const byName = (n: string) => src.children.find((c) => c.name === n);

  // Procedural parts that stay: pivots without a GLB replacement, and meshes of unmapped material behaviours.
  const keepNodes = new Set<THREE.Object3D>();
  const keepMats = new Set<THREE.Material>();
  const fxNodes: [THREE.Object3D, THREE.Object3D][] = [];
  fx.forEach((f, i) => {
    for (const [key, suffix] of [['node', ''], ['mouth', '_mouth']] as const) {
      const node = (f as { [k: string]: unknown })[key] as THREE.Object3D | undefined;
      if (!node?.isObject3D) continue;
      const glb = byName(`FX${i}${suffix}`);
      if (glb) fxNodes.push([node, glb]);
      else keepNodes.add(node);
    }
    if ('mat' in f && f.mat) {
      const glbMat = [...mats.values()].find((m) => new RegExp(`FXMAT${i}(?!\\d)`).test(m.name));
      if (glbMat) (f as { mat: Mat }).mat = glbMat;
      else keepMats.add(f.mat);
    }
  });
  const kept = (o: THREE.Object3D): boolean => {
    for (let p: THREE.Object3D | null = o; p && p !== group; p = p.parent) if (keepNodes.has(p)) return true;
    return keepMats.has((o as THREE.Mesh).material as THREE.Material);
  };

  const removed: Mat[] = [];
  const drop: THREE.Mesh[] = [];
  group.traverse((o) => {
    const m = o as THREE.Mesh;
    if (m.isMesh && !kept(m)) drop.push(m);
  });
  const empty = new THREE.BufferGeometry();
  for (const m of drop) {
    removed.push(m.material as Mat);
    // A mesh that is itself an animated pivot (or parents one) keeps its transform but loses its geometry.
    if (m.children.length || fxNodes.some(([n]) => n === m)) m.geometry = empty;
    else m.removeFromParent();
  }
  for (const [node, glb] of fxNodes) for (const c of [...glb.children]) node.add(c);
  for (const c of [...src.children]) if (!/^FX\d/.test(c.name)) group.add(c);
  carrySkin(removed, [...mats.values()]);
}

/** A cosmetic skin applied before the GLB arrived: carry its overrides over to the new materials. */
function carrySkin(removed: Mat[], added: Mat[]): void {
  const skinned = removed.find((m) => m.userData.base && !m.userData.noSkin);
  if (!skinned) return;
  const b = skinned.userData.base as { color: number; roughness: number; metalness: number; emissive: number };
  for (const m of added) {
    if (m.userData.noSkin || !m.isMeshStandardMaterial) continue;
    m.userData.base = { color: m.color.getHex(), roughness: m.roughness, metalness: m.metalness, emissive: m.emissive.getHex(), map: m.map };
    if (skinned.color.getHex() !== b.color) {
      m.color.copy(skinned.color);
      m.map = skinned.map;
    }
    if (skinned.roughness !== b.roughness) m.roughness = skinned.roughness;
    if (skinned.metalness !== b.metalness) m.metalness = skinned.metalness;
    if (skinned.emissive.getHex() !== b.emissive) {
      m.emissive.copy(skinned.emissive);
      m.emissiveIntensity = skinned.emissiveIntensity;
    }
    m.needsUpdate = true;
  }
}

/** Decor group b: drop procedural static meshes, add the GLB, re-parent `fx<i>` parts onto their animated nodes. */
function applyGroupB(src: THREE.Object3D, group: THREE.Object3D, fx: Behavior[]): void {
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
