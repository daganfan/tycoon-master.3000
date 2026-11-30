import * as THREE from 'three';
import type RAPIER from '@dimforge/rapier3d-compat';
import { CAFE, CAFE_ENTRY, CAFE_HATCH, CAFE_PLOT, CASINO_ROOM } from '@/content/cafe';
import { furnitureById } from '@/content/furniture';
import { GARAGE } from '@/content/garage';
import { GRID } from '@/sim/build';
import type { Game } from '@/sim/game';
import type { Avatar } from '../avatar';
import type { Physics } from '../physics';
import { labelTex } from '../textures';
import { cafeAsset, type CafeAssetName } from '../assets/cafe';

export interface CafeHost {
  readonly game: Game;
  readonly scene: THREE.Scene;
  readonly phys: Physics;
  readonly avatar: Avatar;
}

const std = (color: string, extra: Partial<THREE.MeshStandardMaterialParameters> = {}) => new THREE.MeshStandardMaterial({ color, roughness: 0.8, ...extra });
const box = (w: number, h: number, d: number, m: THREE.Material, x: number, y: number, z: number): THREE.Mesh => {
  const mesh = new THREE.Mesh(new THREE.BoxGeometry(w, h, d), m);
  mesh.position.set(x, y, z);
  return mesh;
};

/** Where the avatar lands coming back into the garage (just in front of the hatch). */
const GARAGE_LANDING = { x: CAFE_HATCH.x, z: CAFE_HATCH.z - 1.0 };
const HATCH_R = 0.55;

/** A merged clone of a café GLB placed at (x, y, z) with yaw `ry`, or null (procedural fallback). */
const glb = (name: CafeAssetName, x: number, y: number, z: number, ry = 0): THREE.Object3D | null => {
  const o = cafeAsset(name, true);
  if (!o) return null;
  o.position.set(x, y, z);
  o.rotation.y = ry;
  return o;
};

/**
 * Phase 3 in the 3D world (a new file: nothing here touches the bedroom or garage shells).
 * A walled café room south of the garage with rentable machines, a counter, a roped-off
 * placeholder for the casino room, and the build-mode plot where placed furniture appears.
 * It is reached through a glowing service hatch in the garage's south wall.
 */
export class CafeWorld {
  readonly root = new THREE.Group();
  private stations = new THREE.Group();
  private pieces = new THREE.Group();
  private pieceColliders: RAPIER.Collider[] = [];
  private placedKey = '';
  private seatsShown = -1;
  private cooldown = 0;
  private acc = 0;
  private hatchPad: THREE.Object3D;
  private backPad: THREE.Object3D;

  constructor(private readonly w: CafeHost) {
    const { x0, x1, z0, z1, h } = CAFE;
    const cx = (x0 + x1) / 2;
    const cz = (z0 + z1) / 2;
    const W = x1 - x0;
    const D = z1 - z0;
    // Blender models (public/assets/cafe) replace the visuals when loaded; the procedural boxes are the fallback.
    const shell = glb('cafe_shell', 0, 0, 0);
    if (shell) this.root.add(shell);
    else {
      const floor = box(W, 0.1, D, std('#4a4458', { roughness: 0.6 }), cx, -0.05, cz);
      const wallM = std('#2d3142');
      this.root.add(floor, box(W, h, 0.2, wallM, cx, h / 2, z0), box(W, h, 0.2, wallM, cx, h / 2, z1), box(0.2, h, D, wallM, x0, h / 2, cz), box(0.2, h, D, wallM, x1, h / 2, cz), box(W, 0.1, D, std('#1c1e2b'), cx, h + 0.05, cz));
    }
    const P = w.phys;
    P.staticBox({ x: W / 2, y: 0.5, z: D / 2 }, { x: cx, y: -0.5, z: cz });
    P.staticBox({ x: W / 2, y: h / 2, z: 0.1 }, { x: cx, y: h / 2, z: z0 });
    P.staticBox({ x: W / 2, y: h / 2, z: 0.1 }, { x: cx, y: h / 2, z: z1 });
    P.staticBox({ x: 0.1, y: h / 2, z: D / 2 }, { x: x0, y: h / 2, z: cz });
    P.staticBox({ x: 0.1, y: h / 2, z: D / 2 }, { x: x1, y: h / 2, z: cz });

    // Glowing ceiling strips instead of real lights (real lights would recompile every shader).
    if (!shell) for (let i = 0; i < 4; i++) this.root.add(box(W - 1, 0.04, 0.2, new THREE.MeshBasicMaterial({ color: '#cfe8ff' }), cx, h - 0.02, z0 + 1.5 + i * 2.4));
    this.root.add(glb('sign_lan', cx, 2.5, z1 - 0.1, Math.PI) ?? this.sign('LAN CAFÉ', cx, 2.5, z1 - 0.12, Math.PI, 2.4, 0.6));

    // Counter with the till.
    P.staticBox({ x: 1.2, y: 0.5, z: 0.35 }, { x: x1 - 2.0, y: 0.5, z: z1 - 1.2 });
    const counter = glb('counter', x1 - 2.0, 0, z1 - 1.2, Math.PI);
    if (counter) this.root.add(counter);
    else this.root.add(box(2.4, 1.0, 0.7, std('#8a5a2b'), x1 - 2.0, 0.5, z1 - 1.2), box(0.5, 0.3, 0.4, std('#222', { emissive: '#2a8a4a' }), x1 - 2.6, 1.15, z1 - 1.2));
    // Snack shelf against the east wall (GLB only).
    const shelf = glb('snack_shelf', x1 - 0.1 - 0.235, 0, z1 - 3.4, -Math.PI / 2);
    if (shelf) {
      this.root.add(shelf);
      P.staticBox({ x: 0.23, y: 0.9, z: 0.6 }, { x: x1 - 0.1 - 0.235, y: 0.9, z: z1 - 3.4 });
    }

    // Casino room placeholder: dark floor patch, rope posts, sign. Another agent fills it later.
    const c = CASINO_ROOM;
    const ccx = (c.x0 + c.x1) / 2;
    const ccz = (c.z0 + c.z1) / 2;
    const casino = glb('casino_area', 0, 0, 0);
    if (casino) this.root.add(casino);
    else {
      this.root.add(box(c.x1 - c.x0, 0.02, c.z1 - c.z0, std('#5a0f1f', { emissive: '#2a0008' }), ccx, 0.01, ccz));
      const post = std('#d4af37', { metalness: 0.8, roughness: 0.3 });
      for (const [px, pz] of [[c.x0, c.z0], [c.x1, c.z0], [c.x0, c.z1], [c.x1, c.z1]] as const) this.root.add(box(0.08, 0.9, 0.08, post, px, 0.45, pz));
      const rope = std('#a01030');
      this.root.add(box(c.x1 - c.x0, 0.04, 0.04, rope, ccx, 0.8, c.z1), box(0.04, 0.04, c.z1 - c.z0, rope, c.x0, 0.8, ccz));
    }
    this.root.add(glb('sign_casino', ccx, 0, c.z0 + 0.15) ?? this.sign('CASINO\nCOMING SOON', ccx, 1.9, c.z0 + 0.15, 0, 1.6, 0.8));
    // Keeps the floor free for later (the roped area is not walkable until the casino exists).
    P.staticBox({ x: (c.x1 - c.x0) / 2, y: 0.5, z: 0.04 }, { x: ccx, y: 0.5, z: c.z1 });
    P.staticBox({ x: 0.04, y: 0.5, z: (c.z1 - c.z0) / 2 }, { x: c.x0, y: 0.5, z: ccz });

    // Build plot outline.
    const grid = new THREE.GridHelper(GRID.cols * GRID.cell, GRID.cols, '#ffffff', '#ffffff');
    (grid.material as THREE.Material).opacity = 0.12;
    (grid.material as THREE.Material).transparent = true;
    grid.scale.z = GRID.rows / GRID.cols;
    grid.position.set(CAFE_PLOT.x + (GRID.cols * GRID.cell) / 2, 0.015, CAFE_PLOT.z + (GRID.rows * GRID.cell) / 2);
    this.root.add(grid, this.stations, this.pieces);

    // Service hatch (garage side) and the way back (café side).
    const padM = new THREE.MeshBasicMaterial({ color: '#29f0ff', transparent: true, opacity: 0.75 });
    const pad = (x: number, z: number) => glb('hatch_pad', x, 0.008, z) ?? new THREE.Mesh(new THREE.CylinderGeometry(HATCH_R, HATCH_R, 0.04, 24), padM).translateX(x).translateY(0.03).translateZ(z);
    this.hatchPad = pad(CAFE_HATCH.x, CAFE_HATCH.z);
    this.backPad = pad(CAFE_ENTRY.x, CAFE.z0 + 0.8);
    this.root.add(this.hatchPad, this.backPad, glb('sign_garage', CAFE_ENTRY.x, 2.0, CAFE.z0 + 0.1) ?? this.sign('→ GARAGE', CAFE_ENTRY.x, 2.0, CAFE.z0 + 0.12, 0, 1.4, 0.4));
    this.hatchPad.visible = false;

    w.scene.add(this.root);
    this.root.visible = w.game.phaseOpen('lancafe');
    this.hatchPad.visible = this.root.visible;
    w.game.bus.on('itemBought', (e) => {
      if (e.id === 'lan_lease') this.root.visible = this.hatchPad.visible = true;
    });
  }

  private sign(text: string, x: number, y: number, z: number, ry: number, sw: number, sh: number): THREE.Mesh {
    const m = new THREE.Mesh(new THREE.PlaneGeometry(sw, sh), new THREE.MeshBasicMaterial({ map: labelTex(text, '#14161f', '#ffd24a', 512, Math.round(512 * (sh / sw)), 56) }));
    m.position.set(x, y, z);
    m.rotation.y = ry;
    return m;
  }

  /** One rentable machine per Café Gaming PC owned, laid out along the west wall then the north wall. */
  private rebuildStations(seats: number): void {
    this.seatsShown = seats;
    this.stations.clear();
    for (let i = 0; i < seats; i++) {
      const col = i % 6;
      const row = Math.floor(i / 6);
      const x = CAFE.x0 + 1.0 + row * 1.6;
      const z = CAFE.z0 + 1.6 + col * 1.0;
      // GLB station: monitor toward the west wall, chair (local +Z) toward +X.
      const st = glb('pc_station', x, 0, z, Math.PI / 2);
      if (st) {
        this.stations.add(st);
        continue;
      }
      const desk = box(0.9, 0.7, 0.6, std('#3a3f55'), x, 0.35, z);
      const mon = box(0.6, 0.4, 0.05, std('#111', { emissive: '#1b6bd0', emissiveIntensity: 0.9 }), x, 0.95, z - 0.15);
      const tower = box(0.18, 0.4, 0.3, std('#222', { emissive: '#7a1fd0', emissiveIntensity: 0.4 }), x + 0.35, 0.9, z + 0.1);
      this.stations.add(desk, mon, tower);
    }
  }

  /** Placed build-mode furniture as boxes (with colliders for anything above rug height). */
  private rebuildPieces(): void {
    this.pieces.clear();
    for (const c of this.pieceColliders) this.w.phys.world.removeCollider(c, false);
    this.pieceColliders = [];
    const half = GRID.cell / 2;
    for (const p of this.w.game.state.build.placed) {
      const f = furnitureById(p.id);
      if (!f) continue;
      const fw = (p.r ? f.d : f.w) * GRID.cell;
      const fd = (p.r ? f.w : f.d) * GRID.cell;
      const x = CAFE_PLOT.x + p.x * GRID.cell + fw / 2;
      const z = CAFE_PLOT.z + p.z * GRID.cell + fd / 2;
      this.pieces.add(glb(`furn_${f.id}` as CafeAssetName, x, 0, z, p.r ? Math.PI / 2 : 0) ?? box(fw - 0.04, f.h, fd - 0.04, std(f.color), x, f.h / 2, z));
      if (f.h > 0.1) this.pieceColliders.push(this.w.phys.staticBox({ x: fw / 2 - half * 0.1, y: f.h / 2, z: fd / 2 - half * 0.1 }, { x, y: f.h / 2, z }));
    }
  }

  update(dt: number): void {
    if (!this.root.visible) return;
    const g = this.w.game;
    this.acc += dt;
    if (g.cafe.seats() !== this.seatsShown) this.rebuildStations(g.cafe.seats());
    if (this.acc >= 0.5) {
      this.acc = 0;
      const key = JSON.stringify(g.state.build.placed);
      if (key !== this.placedKey) {
        this.placedKey = key;
        this.rebuildPieces();
      }
    }
    this.hatchPad.scale.setScalar(1 + 0.05 * Math.sin(performance.now() / 300));
    // Hatches: step on one to go through. A short cooldown stops ping-pong.
    this.cooldown -= dt;
    if (this.cooldown > 0) return;
    const p = this.w.avatar.position;
    const body = this.w.avatar.body;
    if (Math.hypot(p.x - CAFE_HATCH.x, p.z - CAFE_HATCH.z) < HATCH_R) {
      body.setTranslation({ x: CAFE_ENTRY.x, y: 1, z: CAFE_ENTRY.z }, true);
      this.cooldown = 1.5;
    } else if (Math.hypot(p.x - this.backPad.position.x, p.z - this.backPad.position.z) < HATCH_R) {
      body.setTranslation({ x: GARAGE_LANDING.x, y: 1, z: Math.min(GARAGE_LANDING.z, GARAGE.z1 - 0.5) }, true);
      this.cooldown = 1.5;
    }
  }
}
