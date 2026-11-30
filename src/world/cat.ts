import * as THREE from 'three';
import type { Game } from '@/sim/game';
import type { CatAnchor } from '@/sim/extras/cat';
import type { PhysObj } from './physics';
import { DESK } from './furniture';
import { FURNITURE_HOME, ROOM } from './room';
import { CatView, characterAssets, type CatClip } from './assets/characters';

/**
 * Room cat: the rigged Blender cat (walk / sit / sleep / eat clips), or a few low-poly boxes when the
 * GLB is unavailable. It walks, sits, sleeps and jumps on the desk. It is purely visual (NO physics body), so it can never push a prop;
 * the sim only lets it use the desk spot while nothing rests near it.
 */

const D = FURNITURE_HOME.desk;
/** Where each named anchor is in the room (x, y, z). Floor spots are open floor; the desk spot is the desk's left end. */
const SPOTS: Record<CatAnchor, [number, number, number]> = {
  bowl: [ROOM.x1 - 0.7, 0, ROOM.z1 - 0.7],
  rug: [1.6, 0, -2.0],
  window: [ROOM.x1 - 0.5, 0, -1.0],
  bed: [ROOM.x0 + 0.6, 0.5, 1.3],
  desk: [D.x - DESK.w / 2 + 0.3, DESK.top + 0.023, D.z + 0.12],
};
/** Radius around the desk spot that has to be free of props. */
const DESK_CLEAR_R = 0.4;
const SPEED = 0.8;

const box = (w: number, h: number, d: number, mat: THREE.Material, x = 0, y = 0, z = 0): THREE.Mesh => {
  const m = new THREE.Mesh(new THREE.BoxGeometry(w, h, d), mat);
  m.position.set(x, y, z);
  m.castShadow = true;
  return m;
};

export class RoomCat {
  readonly group = new THREE.Group();
  private readonly body = new THREE.Group();
  private readonly tail: THREE.Mesh;
  private readonly legs: THREE.Mesh[] = [];
  private t = 0;
  private readonly view: CatView | null = null;

  constructor(scene: THREE.Scene, private readonly game: Game) {
    const glb = characterAssets().cat;
    if (glb) this.view = new CatView(glb);
    const fur = new THREE.MeshStandardMaterial({ color: '#d9822b', roughness: 0.9 });
    const light = new THREE.MeshStandardMaterial({ color: '#f3e3c8', roughness: 0.9 });
    this.body.add(box(0.16, 0.14, 0.34, fur, 0, 0.17, 0), box(0.14, 0.13, 0.13, fur, 0, 0.25, 0.2), box(0.05, 0.05, 0.02, light, 0, 0.23, 0.27));
    for (const sx of [-0.05, 0.05]) this.body.add(box(0.035, 0.05, 0.03, fur, sx, 0.33, 0.2));
    this.tail = box(0.035, 0.035, 0.26, fur, 0, 0.24, -0.27);
    for (const [x, z] of [[-0.05, 0.12], [0.05, 0.12], [-0.05, -0.12], [0.05, -0.12]] as const) this.legs.push(box(0.04, 0.1, 0.04, light, x, 0.05, z));
    if (this.view) this.body.clear().add(this.view.root);
    else this.body.add(this.tail, ...this.legs);
    this.group.add(this.body);
    this.group.visible = false;
    const [x, y, z] = SPOTS.rug;
    this.group.position.set(x, y, z);
    scene.add(this.group);
  }

  /** The desk spot is free: no prop (or anything else but the desk itself) within reach of it. */
  private deskClear(objs: PhysObj[]): boolean {
    const [sx, , sz] = SPOTS.desk;
    return !objs.some((o) => {
      if (o.kind === 'avatar' || o.id === 'desk') return false;
      const p = o.body.translation();
      return p.y > DESK.top - 0.05 && p.y < DESK.top + 1 && Math.hypot(p.x - sx, p.z - sz) < DESK_CLEAR_R;
    });
  }

  update(dt: number, objs: PhysObj[]): void {
    const cat = this.game.cat;
    this.group.visible = cat.adopted;
    if (!cat.adopted) return;
    cat.deskClear = this.deskClear(objs);
    this.t += dt;
    const [tx, ty, tz] = SPOTS[cat.anchor];
    const p = this.group.position;
    const dx = tx - p.x;
    const dz = tz - p.z;
    const dist = Math.hypot(dx, dz);
    const moving = dist > 0.05;
    if (moving) {
      const step = Math.min(dist, SPEED * dt * (cat.mode === 'walk' ? 1 : 1.6));
      p.x += (dx / dist) * step;
      p.z += (dz / dist) * step;
      this.group.rotation.y = Math.atan2(dx, dz);
    }
    // Jumps up/down: height eases toward the spot, with a small hop while far from it.
    p.y += (ty + (moving && dist < 0.8 && ty > 0 ? 0.15 : 0) - p.y) * Math.min(1, dt * 6);
    const sleeping = !moving && cat.mode === 'sleep';
    const sitting = !moving && (cat.mode === 'sit' || cat.mode === 'eat' || cat.mode === 'desk');
    if (this.view) {
      const clip: CatClip = moving ? 'Walk' : sleeping ? 'Sleep' : cat.mode === 'eat' ? 'Eat' : sitting ? 'Sit' : 'Idle';
      this.view.update(dt, clip, moving ? SPEED * (cat.mode === 'walk' ? 1 : 1.6) : 0, cat.hungry() ? 2.2 : 1);
      return;
    }
    this.body.scale.set(1, sleeping ? 0.6 : sitting ? 0.88 : 1, sleeping ? 1 : sitting ? 0.85 : 1);
    this.tail.rotation.y = Math.sin(this.t * (cat.hungry() ? 6 : 2.5)) * 0.5;
    this.legs.forEach((l, i) => (l.position.z = (i < 2 ? 0.12 : -0.12) + (moving ? Math.sin(this.t * 10 + (i % 2) * Math.PI) * 0.04 : 0)));
  }
}
