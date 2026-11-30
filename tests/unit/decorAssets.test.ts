import { describe, expect, it } from 'vitest';
import * as THREE from 'three';
import { readdirSync, readFileSync, existsSync } from 'node:fs';
import { DECOR_RECIPES } from '@/world/decor/recipes';
import { GEAR_RECIPES } from '@/world/decor/gear';
import { buildModel } from '@/world/decor/factory';
import { swapDecorVisual } from '@/world/assets/decor';
import type { Behavior } from '@/world/decor/types';

const DIR = 'public/assets/decor';
const manifests = existsSync(DIR) ? readdirSync(DIR).filter((f) => /^manifest_\w+\.json$/.test(f)) : [];
type Entry = { file: string | string[]; bounds_min: number[]; bounds_max: number[]; triangles: number };
const entries: [string, Entry][] = manifests.flatMap((f) => Object.entries((JSON.parse(readFileSync(`${DIR}/${f}`, 'utf8')) as { assets: Record<string, Entry> }).assets));

describe('decor GLB assets', () => {
  it.each(entries)('%s matches its recipe footprint', (id, e) => {
    const recipe = id.startsWith('gear_') ? GEAR_RECIPES[id.slice(5)] : DECOR_RECIPES[id];
    expect(recipe, id).toBeDefined();
    for (const f of Array.isArray(e.file) ? e.file : [e.file]) expect(existsSync(`${DIR}/${f}`), f).toBe(true);
    const { box } = buildModel(recipe!, 0);
    const size = box.getSize(new THREE.Vector3());
    const axes = ['x', 'y', 'z'] as const;
    axes.forEach((a, i) => {
      // The collider comes from the procedural box: the GLB must fill (about) the same volume.
      const tol = Math.max(0.02, size[a] * 0.12);
      expect(e.bounds_min[i]!, `${id} bounds ordered on ${a}`).toBeLessThanOrEqual(e.bounds_max[i]!);
      expect(Math.abs(e.bounds_min[i]! - box.min[a]), `${id} min.${a}`).toBeLessThan(tol);
      expect(Math.abs(e.bounds_max[i]! - box.max[a]), `${id} max.${a}`).toBeLessThan(tol);
    });
  });
});

describe('swapDecorVisual', () => {
  it('replaces static meshes, re-parents FX parts into the pivots and rebinds FX materials', () => {
    const recipeGroup = new THREE.Group();
    const stat = new THREE.Mesh(new THREE.BoxGeometry(), new THREE.MeshStandardMaterial());
    const pivot = new THREE.Group();
    pivot.position.set(0, 1, 0);
    pivot.add(new THREE.Mesh(new THREE.BoxGeometry(), new THREE.MeshStandardMaterial()));
    const keepPivot = new THREE.Group();
    keepPivot.add(new THREE.Mesh(new THREE.BoxGeometry(), new THREE.MeshStandardMaterial()));
    const glowProc = new THREE.MeshStandardMaterial();
    recipeGroup.add(stat, pivot, keepPivot);
    const fx: Behavior[] = [
      { k: 'spin', node: pivot, axis: 'y', speed: 1 },
      { k: 'pulse', mat: glowProc, base: 1, amp: 0.2, freq: 1 },
      { k: 'sway', node: keepPivot, axis: 'z', amp: 1, freq: 1 },
    ];

    const glb = new THREE.Group();
    const root = new THREE.Group();
    root.name = 'thing';
    glb.add(root);
    const glbStatic = new THREE.Mesh(new THREE.BoxGeometry(), new THREE.MeshStandardMaterial({ name: 'M_wood' }));
    glbStatic.name = 'thing_static';
    const fx0 = new THREE.Group();
    fx0.name = 'FX0';
    const spinning = new THREE.Mesh(new THREE.BoxGeometry(), new THREE.MeshStandardMaterial({ name: 'M_red' }));
    spinning.name = 'FX0_thing';
    fx0.add(spinning);
    const glowMesh = new THREE.Mesh(new THREE.BoxGeometry(), new THREE.MeshStandardMaterial({ name: 'M_gl_FXMAT1' }));
    root.add(glbStatic, fx0, glowMesh);

    swapDecorVisual(recipeGroup, glb, fx);

    expect(stat.parent).toBeNull();
    expect(recipeGroup.children.some((c) => c.name === 'thing_static')).toBe(true);
    expect(pivot.children.map((c) => c.name)).toEqual(['FX0_thing']);
    expect(keepPivot.children).toHaveLength(1); // no FX2 in the GLB: stays procedural
    const pulse = fx[1] as Extract<Behavior, { k: 'pulse' }>;
    expect(pulse.mat.name).toBe('M_gl_FXMAT1');
    expect(pulse.mat).not.toBe(glowMesh.material); // per-instance clone
    expect(glb.children[0]!.children).toHaveLength(3); // the cached GLB scene is untouched
  });
});
