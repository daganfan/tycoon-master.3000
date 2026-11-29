import { describe, expect, it } from 'vitest';
import * as THREE from 'three';
import { mergeStatic } from '@/world/roomAssets';

const quad = () => {
  const g = new THREE.PlaneGeometry(1, 1);
  g.setAttribute('uv1', g.attributes.uv!.clone());
  return g;
};

describe('mergeStatic', () => {
  it('bakes parts into one mesh per material, keeping world placement and UV1', () => {
    const a = new THREE.MeshStandardMaterial({ name: 'a' });
    const b = new THREE.MeshStandardMaterial({ name: 'b' });
    const root = new THREE.Group();
    const m1 = new THREE.Mesh(quad(), a);
    const m2 = new THREE.Mesh(quad(), a);
    m2.position.set(5, 0, 0);
    root.add(m1, m2, new THREE.Mesh(quad(), b));
    mergeStatic(root);
    const meshes = root.children as THREE.Mesh[];
    expect(meshes).toHaveLength(2);
    const merged = meshes.find((m) => m.material === a)!;
    expect(merged.geometry.attributes.position!.count).toBe(12);
    expect(merged.geometry.attributes.uv1).toBeDefined();
    merged.geometry.computeBoundingBox();
    expect(merged.geometry.boundingBox!.max.x).toBeCloseTo(5.5);
  });

  it('leaves meshes the caller wants to keep alone', () => {
    const root = new THREE.Group();
    const screen = new THREE.Mesh(quad(), new THREE.MeshStandardMaterial());
    screen.name = 'screen';
    root.add(screen, new THREE.Mesh(quad(), new THREE.MeshStandardMaterial()));
    mergeStatic(root, (m) => m.name === 'screen');
    expect(root.children).toContain(screen);
    expect(root.children).toHaveLength(2);
  });
});
