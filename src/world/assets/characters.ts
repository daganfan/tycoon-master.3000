import * as THREE from 'three';
import { GLTFLoader, type GLTF } from 'three/examples/jsm/loaders/GLTFLoader.js';
import { MeshoptDecoder } from 'three/examples/jsm/libs/meshopt_decoder.module.js';
import { clone as cloneSkinned } from 'three/examples/jsm/utils/SkeletonUtils.js';

/**
 * Rigged, animated characters (public/assets/characters/*.glb, built by tools/blender/build_characters.py):
 * the player avatar (also used for remote players) and the room cat. `preloadCharacters()` starts the download
 * (skipped with `?procedural`); after it resolves, `characterAssets()` is available synchronously and holds
 * null for anything that failed, so callers keep their procedural visuals.
 */

export interface CharacterAssets {
  avatar: GLTF | null;
  cat: GLTF | null;
}

const NONE: CharacterAssets = { avatar: null, cat: null };
let loaded: CharacterAssets = NONE;
let pending: Promise<CharacterAssets> | null = null;
const TIMEOUT_MS = 30_000;

export function preloadCharacters(): Promise<CharacterAssets> {
  if (pending) return pending;
  if (typeof location !== 'undefined' && new URLSearchParams(location.search).has('procedural')) return (pending = Promise.resolve(NONE));
  const loader = new GLTFLoader().setPath(`${import.meta.env.BASE_URL}assets/characters/`).setMeshoptDecoder(MeshoptDecoder);
  const one = (name: string) =>
    new Promise<GLTF | null>((res) => {
      const timer = setTimeout(() => res(null), TIMEOUT_MS);
      loader.load(
        `${name}.glb`,
        (g) => {
          clearTimeout(timer);
          res(g);
        },
        undefined,
        (e) => {
          clearTimeout(timer);
          console.warn(`[characters] ${name}.glb unavailable, using the procedural one:`, e);
          res(null);
        },
      );
    });
  pending = Promise.all([one('avatar'), one('cat')]).then(([avatar, cat]) => (loaded = { avatar, cat }));
  return pending;
}

/** Whatever has loaded so far (all null before preloadCharacters() resolved, or with `?procedural`). */
export function characterAssets(): CharacterAssets {
  return loaded;
}

/** A fresh skinned instance with its own materials (so cosmetics / colours stay per character). */
function instance(g: GLTF): { model: THREE.Object3D; materials: THREE.MeshStandardMaterial[]; bones: Map<string, THREE.Bone> } {
  const model = cloneSkinned(g.scene);
  const materials: THREE.MeshStandardMaterial[] = [];
  const bones = new Map<string, THREE.Bone>();
  const copies = new Map<THREE.Material, THREE.MeshStandardMaterial>();
  model.traverse((o) => {
    if ((o as THREE.Bone).isBone) bones.set(o.name, o as THREE.Bone);
    const m = o as THREE.SkinnedMesh;
    if (!m.isMesh) return;
    m.castShadow = true;
    m.receiveShadow = true;
    m.frustumCulled = false; // the bind-pose bounds do not follow the animation
    const swap = (src: THREE.Material) => {
      let c = copies.get(src);
      if (!c) {
        c = (src as THREE.MeshStandardMaterial).clone();
        for (const t of [c.map, c.normalMap, c.aoMap]) if (t) t.anisotropy = 4;
        copies.set(src, c);
        materials.push(c);
      }
      return c;
    };
    m.material = Array.isArray(m.material) ? m.material.map(swap) : swap(m.material);
  });
  return { model, materials, bones };
}

/** Bone-local axis (0 x, 1 y, 2 z) closest to the model's up axis in the rest pose. */
function upAxis(bone: THREE.Bone, model: THREE.Object3D): 0 | 1 | 2 {
  model.updateMatrixWorld(true);
  const q = bone.getWorldQuaternion(new THREE.Quaternion()).invert();
  const up = new THREE.Vector3(0, 1, 0).applyQuaternion(model.getWorldQuaternion(new THREE.Quaternion())).applyQuaternion(q);
  const a = [Math.abs(up.x), Math.abs(up.y), Math.abs(up.z)];
  return a.indexOf(Math.max(...a)) as 0 | 1 | 2;
}

class Clips {
  readonly mixer: THREE.AnimationMixer;
  readonly actions = new Map<string, THREE.AnimationAction>();
  private readonly target = new Map<string, number>();

  constructor(root: THREE.Object3D, clips: THREE.AnimationClip[], once: string[] = []) {
    this.mixer = new THREE.AnimationMixer(root);
    for (const c of clips) {
      const a = this.mixer.clipAction(c);
      if (once.includes(c.name)) {
        a.setLoop(THREE.LoopOnce, 1);
        a.clampWhenFinished = true;
      }
      a.setEffectiveWeight(c.name === 'Idle' ? 1 : 0);
      a.play();
      this.actions.set(c.name, a);
    }
  }

  /** Ease every clip toward the wanted weights (normalised so the bind pose never shows through). */
  blend(want: Record<string, number>, dt: number, rate = 10): void {
    let sum = 0;
    for (const v of Object.values(want)) sum += v;
    const k = 1 - Math.exp(-rate * dt);
    let total = 0;
    for (const [n] of this.actions) {
      const goal = sum > 0 ? (want[n] ?? 0) / sum : n === 'Idle' ? 1 : 0;
      const cur = this.target.get(n) ?? (n === 'Idle' ? 1 : 0);
      const w = cur + (goal - cur) * k;
      this.target.set(n, w);
      total += w;
    }
    for (const [n, a] of this.actions) a.setEffectiveWeight((this.target.get(n) ?? 0) / Math.max(1e-4, total));
  }

  restart(name: string): void {
    const a = this.actions.get(name);
    if (a) {
      a.reset();
      a.play();
    }
  }
}

export interface AvatarState {
  /** Horizontal speed, m/s. */
  speed: number;
  airborne: boolean;
  ragdoll: boolean;
  typing?: boolean;
  sitting?: boolean;
  /** 0 none, 1 wave, 2 dance, 3 dizzy (flop). */
  emote?: number;
}

const WALK_SPEED = 1.4;
const RUN_SPEED = 3.6;
const HEAD_HIDDEN = new THREE.Vector3(1e-3, 1e-3, 1e-3);

/**
 * The Blender avatar. `root` is in the Avatar group's frame (origin = physics capsule centre, face looks
 * down -Z), the GLB inside it stands on y = -0.65 and is turned to face -Z. Material `M_hoodie` is the
 * cosmetic slot; every other material is flagged `noSkin`.
 */
export class AvatarView {
  readonly root = new THREE.Group();
  readonly materials: THREE.MeshStandardMaterial[];
  readonly hoodie: THREE.MeshStandardMaterial | null;
  readonly bones: Map<string, THREE.Bone>;
  /** Attach points for hats / held items (bones of the rig). */
  readonly attach: { head?: THREE.Bone; chest?: THREE.Bone; handL?: THREE.Bone; handR?: THREE.Bone };
  private readonly model: THREE.Object3D;
  private readonly clips: Clips;
  private readonly eyes: { bone: THREE.Bone; axis: 0 | 1 | 2 }[] = [];
  private wasAir = false;
  private headVisible = true;
  private readonly tmpQ = new THREE.Quaternion();
  private readonly tmpQ2 = new THREE.Quaternion();
  private readonly tmpE = new THREE.Euler();

  constructor(g: GLTF) {
    const inst = instance(g);
    this.model = inst.model;
    this.materials = inst.materials;
    this.bones = inst.bones;
    this.hoodie = inst.materials.find((m) => m.name === 'M_hoodie') ?? null;
    for (const m of inst.materials) if (m !== this.hoodie) m.userData.noSkin = true;
    this.model.position.y = -0.65;
    this.model.rotation.y = Math.PI;
    this.root.add(this.model);
    const b = (n: string) => inst.bones.get(n);
    this.attach = { head: b('Head'), chest: b('Chest'), handL: b('HandL'), handR: b('HandR') };
    for (const n of ['EyeL', 'EyeR']) {
      const e = b(n);
      if (e) this.eyes.push({ bone: e, axis: upAxis(e, this.model) });
    }
    this.clips = new Clips(this.model, g.animations, ['Jump']);
  }

  update(dt: number, s: AvatarState): void {
    const c = this.clips;
    const w: Record<string, number> = {};
    const v = s.speed;
    if (s.ragdoll || s.emote === 3) w.Flop = 1;
    else if (s.airborne) {
      if (!this.wasAir) c.restart('Jump');
      w.Jump = 1;
    } else if (v > 0.15) {
      const run = THREE.MathUtils.smoothstep(v, 2.2, 3.4);
      w.Walk = 1 - run;
      w.Run = run;
      w.Idle = Math.max(0, 1 - v / 0.6) * 0.5;
    } else if (s.emote === 1) w.Wave = 1;
    else if (s.emote === 2) w.Dance = 1;
    else if (s.sitting) w[s.typing ? 'Type' : 'Sit'] = 1;
    else if (s.typing) w.Type = 1;
    else w.Idle = 1;
    this.wasAir = s.airborne && !s.ragdoll;
    // Walk and run play at the ground speed and share their phase, so a blend between them never stutters.
    const walk = c.actions.get('Walk');
    const run = c.actions.get('Run');
    if (walk && run) {
      walk.timeScale = THREE.MathUtils.clamp(v / WALK_SPEED, 0.5, 2.0);
      run.timeScale = THREE.MathUtils.clamp(v / RUN_SPEED, 0.6, 1.4);
      const lead = (w.Run ?? 0) > (w.Walk ?? 0) ? run : walk;
      const other = lead === run ? walk : run;
      other.time = (lead.time / lead.getClip().duration) * other.getClip().duration;
    }
    c.blend(w, dt, s.ragdoll ? 14 : 10);
    c.mixer.update(dt);
    if (!this.headVisible) this.bones.get('Head')?.scale.copy(HEAD_HIDDEN);
  }

  /** Turn the head (radians, Avatar group frame: yaw about +Y, pitch up positive) on top of the clip pose. */
  look(yaw: number, pitch: number): void {
    const head = this.bones.get('Head');
    const parent = head?.parent;
    if (!head || !parent || (!yaw && !pitch)) return;
    this.root.updateWorldMatrix(true, false);
    parent.updateWorldMatrix(true, false);
    // delta in the root frame -> the head's parent frame
    const toParent = parent.getWorldQuaternion(this.tmpQ).invert().multiply(this.root.getWorldQuaternion(this.tmpQ2));
    const d = new THREE.Quaternion().setFromEuler(this.tmpE.set(pitch, yaw, 0, 'YXZ'));
    const local = toParent.clone().multiply(d).multiply(toParent.clone().invert());
    head.quaternion.premultiply(local);
  }

  /** 1 = open, ~0.1 = closed. */
  blink(lid: number): void {
    for (const e of this.eyes) {
      e.bone.scale.set(1, 1, 1);
      e.bone.scale.setComponent(e.axis, lid);
    }
  }

  setHeadVisible(on: boolean): void {
    this.headVisible = on;
    if (on) this.bones.get('Head')?.scale.set(1, 1, 1);
  }

  dispose(): void {
    this.clips.mixer.stopAllAction();
    for (const m of this.materials) m.dispose();
  }
}

export type CatClip = 'Idle' | 'Walk' | 'Sit' | 'Sleep' | 'Eat';

/** The Blender cat: origin at the feet, faces +Z (same frame as RoomCat.group). */
export class CatView {
  readonly root = new THREE.Group();
  private readonly clips: Clips;
  private readonly eye: THREE.MeshStandardMaterial | null;
  private readonly eyeBase: { color: THREE.Color; emissive: number } | null;
  private readonly lid = new THREE.Color('#9a5a24');

  constructor(g: GLTF) {
    const inst = instance(g);
    this.root.add(inst.model);
    this.clips = new Clips(inst.model, g.animations);
    this.eye = inst.materials.find((m) => m.name === 'M_cat_eye') ?? null;
    this.eyeBase = this.eye ? { color: this.eye.color.clone(), emissive: this.eye.emissiveIntensity } : null;
  }

  /** speed in m/s (walk playback follows it), tail = playback rate for the idle clip (faster when hungry). */
  update(dt: number, clip: CatClip, speed: number, tail = 1): void {
    const a = this.clips.actions;
    const walk = a.get('Walk');
    if (walk) walk.timeScale = THREE.MathUtils.clamp(speed / 0.8, 0.6, 2.2);
    const idle = a.get('Idle');
    if (idle) idle.timeScale = tail;
    this.clips.blend({ [clip]: 1 }, dt, 6);
    this.clips.mixer.update(dt);
    // eyes shut while asleep
    if (this.eye && this.eyeBase) {
      const sleeping = clip === 'Sleep';
      this.eye.color.copy(sleeping ? this.lid : this.eyeBase.color);
      this.eye.emissiveIntensity = sleeping ? 0 : this.eyeBase.emissive;
    }
  }
}
