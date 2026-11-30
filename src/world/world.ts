import * as THREE from 'three';
import type { Game } from '@/sim/game';
import { itemById } from '@/content/items';
import { cosmeticById } from '@/content/cosmetics';
import type { CosmeticTarget, PhysicsPatch } from '@/sim/types';
import { TycoonOS, isPhone, type OsHost } from '@/os/os';
import { initRapier, Physics, type PhysObj } from './physics';
import { buildRoom, FURNITURE_HOME, ROOM, SPAWN, type RoomRefs } from './room';
import { Fixtures } from './fixtures';
import { WindowGlass } from './windowGlass';
import { RoomCat } from './cat';
import { Graphics, type Quality } from './render';
import { Lighting } from './lighting';
import { Cash } from './cash';
import { showBanner } from './fx2d';
import { Avatar } from './avatar';
import { createProp, spawnToy } from './props';
import { Sfx } from './audio';
import { Interact } from './interact';
import { ChaosDetector } from './chaos';
import { CosmeticFx } from './cosmeticFx';
import type { NetHooks } from './remote';
import { Garage } from './garage/garage';
import { CafeWorld } from './cafe/cafe';
import { CameraRig, facingForYaw, lookDir, nextMode, type CamMode } from './camera';
import { Controls, GRAB_REACH, aimAt, type AimHit } from './controls';
import { areaAt, insideAny } from './garage/areas';
import { MotionProbe } from './perf';
import { ScreenScheduler } from './screens';
import { setPerfProvider } from './perfOverlay';
import { loadRoomAssets } from './roomAssets';
import { preloadBedroomAssets } from './assets/bedroom';
import { preloadCharacters } from './assets/characters';
import { preloadCafeAssets, preloadCafeCoreAssets } from './assets/cafe';
import { preloadGarageAssets } from './assets/garage';
import { preloadDecorAssets } from './assets/decor';

interface ScreenEntry {
  os: TycoonOS;
  mesh: THREE.Mesh;
  tex: THREE.CanvasTexture;
  obj: PhysObj;
  w: number;
  h: number;
  redraw: number;
  acc: number;
}

const FOV = 60;
/** Things that escape from mini-games (jammed ducks…): capped, short-lived, swept by Tidy Up. */
const TOYS = new Set(['duck', 'sock', 'remote']);
const MAX_TOYS = 10;
const TOY_LIFETIME = 90;

/** The 3D bedroom: rendering, physics, camera, input and screens. */
export class World {
  readonly renderer: THREE.WebGLRenderer;
  readonly scene = new THREE.Scene();
  readonly camera = new THREE.PerspectiveCamera(FOV, 1, 0.03, 60);
  readonly sfx = new Sfx();
  readonly screens: ScreenEntry[] = [];
  readonly props: PhysObj[] = [];
  hint = '';
  /** Context hint next to the crosshair ('' = nothing interactable in view). */
  aimHint = '';
  /** What the crosshair is on this frame. */
  aim: AimHit | null = null;
  gfx!: Graphics;
  lighting: Lighting | null = null;
  focus: ScreenEntry | null = null;
  onFocusChange: (focused: boolean) => void = () => {};
  /** Multiplayer session hooks (src/net); null when playing alone. */
  netHooks: NetHooks | null = null;
  /** First / third-person camera (src/world/camera.ts). */
  readonly rig: CameraRig;
  /** Keyboard, mouse and pointer lock (src/world/controls.ts). */
  controls!: Controls;
  private raycaster = new THREE.Raycaster();
  private time = 0;
  readonly interact: Interact;
  readonly chaos: ChaosDetector;
  private spinners: THREE.Object3D[] = [];
  private fx?: CosmeticFx;
  /** Phase 2: the garage behind the bedroom door. */
  garage?: Garage;
  /** Phase 3: the LAN Café behind the garage. */
  cafe?: CafeWorld;
  /** Light switch, door, drawers, curtains, PC power button. */
  fixtures?: Fixtures;
  /** The breakable bedroom window. */
  glass?: WindowGlass;
  /** The room cat (visual only, no physics body). */
  cat?: RoomCat;
  /** Perf: screen redraw/upload scheduling + shadow motion probe. */
  private screenSched!: ScreenScheduler;
  private motionProbe = new MotionProbe();
  private motionObjs: THREE.Object3D[] = [];
  private cosmeticsQueued = false;

  private constructor(
    readonly canvas: HTMLCanvasElement,
    readonly game: Game,
    readonly host: OsHost,
    readonly phys: Physics,
    readonly room: RoomRefs,
    readonly cash: Cash,
    readonly avatar: Avatar,
    renderer: THREE.WebGLRenderer,
  ) {
    this.renderer = renderer;
    this.rig = new CameraRig({
      camera: this.camera,
      avatar,
      phys,
      settings: () => game.state.settings,
      heldBody: () => this.interact.held?.obj.body ?? null,
    });
    this.rig.mode = game.state.settings.camMode === 'first' ? 'first' : 'third';
    this.interact = new Interact(this);
    this.chaos = new ChaosDetector(game, avatar, (o) => this.interact.busy(o), () => this.sfx.thud());
    for (const id of ['desk', 'pc', 'monitor', 'chair'] as const) this.interact.register(room[id], id);
    for (const [id, o] of Object.entries(room.furniture)) this.interact.register(o, id);
    this.interact.onPlaced = (o, moved) => game.bus.emit('world', { kind: 'placed', object: o.id, value: moved });
  }

  /** Camera yaw (used by grab/carry to know what's "in front"). */
  get yaw(): number {
    return this.rig.look.yaw;
  }

  get camMode(): CamMode {
    return this.rig.mode;
  }

  /** Switch first / third person (V, Settings). Remembered in the save. */
  setCamMode(m: CamMode): void {
    this.game.state.settings.camMode = m;
    this.rig.setMode(m);
  }

  toggleCamMode(): void {
    this.setCamMode(nextMode(this.rig.mode));
  }

  /** Crosshair targeting for grab/carry. */
  aimProp(): { obj: PhysObj; point: THREE.Vector3 } | null {
    const a = this.aim;
    return a && a.kind !== 'door' && a.obj.kind !== 'avatar' && (a.obj.body.isDynamic() || !!a.obj.frozen) && a.dist <= GRAB_REACH ? { obj: a.obj, point: a.point } : null;
  }

  /** First person: carried things float in front of your eyes, following the view pitch. */
  holdPoint(dist: number): THREE.Vector3 | null {
    if (this.rig.mode !== 'first') return null;
    const d = lookDir(this.rig.look.yaw, Math.max(-0.9, Math.min(1.1, this.rig.look.pitch)));
    return this.rig.eye().addScaledVector(d, dist).add(new THREE.Vector3(0, -0.12, 0));
  }

  screenMeshes(): THREE.Object3D[] {
    return this.screens.map((s) => s.mesh);
  }

  /** Put every piece of furniture and decor back where it belongs. */
  /** Tidy Up: sweep away escaped toys (ducks, socks…), then fly furniture home. */
  tidyAll(): number {
    if (this.interact.tidyState() !== 'idle') return -1;
    for (const t of this.props.filter((p) => TOYS.has(p.kind))) this.removeToy(t);
    return this.interact.tidyAll();
  }

  private removeToy(t: PhysObj): void {
    const i = this.props.indexOf(t);
    if (i >= 0) this.props.splice(i, 1);
    this.phys.remove(t);
    // Toys own their geometry (materials/textures are shared caches), so free it or the GPU buffers leak.
    t.mesh.traverse((o) => (o as THREE.Mesh).geometry?.dispose());
  }

  /** Escaped toys fade out of existence after a while so they never pile up. */
  private expireToys(): void {
    for (const t of this.props) {
      if (!TOYS.has(t.kind)) continue;
      const born = (t.mesh.userData.born as number | undefined) ?? (t.mesh.userData.born = this.time);
      if (this.time - born > TOY_LIFETIME && !this.interact.held) {
        this.removeToy(t);
        return; // one per frame keeps it cheap
      }
    }
  }

  /** Tidy hook: the player is standing where furniture lands, so they step aside. */
  clearLanding(boxes: THREE.Box3[]): void {
    const a = this.avatar.body.translation();
    const ab = new THREE.Box3(new THREE.Vector3(a.x - 0.25, a.y - 0.75, a.z - 0.25), new THREE.Vector3(a.x + 0.25, a.y + 0.75, a.z + 0.25));
    const hit = boxes.find((x) => x.intersectsBox(ab));
    if (!hit) return;
    // Step out to the nearest spot around the furniture where the player's capsule
    // touches nothing (not into the chair, a wall or another prop).
    const R = this.phys.R;
    const shape = new R.Capsule(0.45, 0.27);
    const rot = { x: 0, y: 0, z: 0, w: 1 };
    const free = (x: number, z: number): boolean => {
      let blocked = false;
      // Only walls/static stuff and heavy furniture block a spot; coins, ducks and
      // small props just get nudged by the player and must not make every spot "taken".
      this.phys.world.intersectionsWithShape({ x, y: a.y + 0.12, z }, rot, shape, () => ((blocked = true), false), undefined, undefined, undefined, this.avatar.body,
        (col) => { const b = col.parent(); return !b || !b.isDynamic() || b.mass() > 12; });
      return !blocked;
    };
    const c = hit.getCenter(new THREE.Vector3());
    const candidates: { x: number; z: number }[] = [];
    for (const pad of [0.35, 0.7, 1.1, 1.6]) {
      candidates.push(
        { x: a.x, z: hit.max.z + pad }, { x: a.x, z: hit.min.z - pad },
        { x: hit.max.x + pad, z: a.z }, { x: hit.min.x - pad, z: a.z },
        { x: c.x, z: hit.max.z + pad }, { x: hit.max.x + pad, z: hit.max.z + pad }, { x: hit.min.x - pad, z: hit.max.z + pad },
      );
    }
    candidates.sort((p, q) => Math.hypot(p.x - a.x, p.z - a.z) - Math.hypot(q.x - a.x, q.z - a.z));
    const spot = candidates.find(
      (p) => insideAny({ x: p.x, y: 1, z: p.z }, -0.35) && !boxes.some((b) => b.containsPoint(new THREE.Vector3(p.x, b.min.y + 0.1, p.z))) && free(p.x, p.z),
    );
    // Never leave the player inside landing furniture: fall back to the nearest spot in the room.
    const target = spot ?? candidates.find((p) => insideAny({ x: p.x, y: 1, z: p.z }, -0.35) && !boxes.some((b) => b.containsPoint(new THREE.Vector3(p.x, b.min.y + 0.1, p.z))));
    if (!target) return;
    this.avatar.body.setTranslation({ x: target.x, y: a.y, z: target.z }, true);
    this.avatar.body.setLinvel({ x: 0, y: 0, z: 0 }, true);
  }

  /**
   * `onProgress` (0..1) reports the room-asset download for the loading screen. The GLB room is skipped
   * with `?procedural`, and replaced by the procedural one if the files fail to load.
   */
  static async create(canvas: HTMLCanvasElement, game: Game, host: OsHost, onProgress: (p: number) => void = () => {}): Promise<World> {
    void preloadCharacters();
    void preloadDecorAssets();
    const R = await initRapier();
    const assets = new URLSearchParams(location.search).has('procedural') ? null : await loadRoomAssets(onProgress);
    await preloadBedroomAssets();
    await preloadCafeCoreAssets();
    onProgress(1);
    const gfx = new Graphics(canvas, game.state.settings.quality ?? 'auto');
    const renderer = gfx.renderer;
    const phys = new Physics(R);
    const scene = new THREE.Scene();
    const room = buildRoom(scene, phys, assets);
    const cash = new Cash(phys, scene);
    await preloadCharacters();
    const avatar = new Avatar(phys, scene, new THREE.Vector3(SPAWN.x, SPAWN.y, SPAWN.z));
    const w = new World(canvas, game, host, phys, room, cash, avatar, renderer);
    w.fx = new CosmeticFx({ game, phys, cash, roots: (t) => w.targetObjects(t), bodies: (t) => w.targetBodies(t) });
    w.gfx = gfx;
    w.screenSched = new ScreenScheduler(renderer);
    // move built content into the world's scene
    while (scene.children.length) w.scene.add(scene.children[0]!);
    w.setupLights();
    w.setupFixtures();
    w.setupScreens();
    w.restoreItems();
    w.applyCosmetics();
    w.bindGame();
    w.bindInput();
    w.resize();
    cash.restorePile(game.state.floorCash, new THREE.Vector3(FURNITURE_HOME.desk.x + 1.25, 0, ROOM.z0 + 1.1));
    w.setupPerf();
    // Compile every shader behind the loading screen instead of hitching in play.
    await gfx.precompile();
    return w;
  }

  /**
   * Load the garage and café GLBs in the background, then build both areas (physics and visuals together, so
   * gameplay is identical, just a moment later). Call once the game is ready. With `?procedural` or on a load
   * failure the packs resolve empty and the areas use their procedural visuals.
   */
  async loadAreas(): Promise<void> {
    await Promise.all([preloadGarageAssets(), preloadCafeAssets()]);
    if (this.garage) return;
    this.garage = new Garage(this);
    this.cafe = new CafeWorld(this);
  }

  /* ------------------------------------------------------------ setup */

  private setupLights(): void {
    this.lighting = new Lighting(this.scene, this.gfx, this.room, () => (this.screenSched.glowKnown ? this.screenSched.glow : null));
    this.gfx.setQuality(this.game.state.settings.quality ?? 'auto');
    this.gfx.attach(this.scene, this.camera);
    this.avatar.lookTarget = this.camera.position;
  }

  private setupFixtures(): void {
    this.fixtures = new Fixtures({
      game: this.game,
      avatar: this.avatar,
      camera: this.camera,
      scene: this.scene,
      room: this.room,
      sfx: this.sfx,
      yaw: () => this.yaw,
      ceilingLamp: () => this.lighting?.lamp ?? null,
      toggleDoor: () => this.garage?.toggleDoor() ?? 'locked',
      pcPower: () => this.screens[0]?.os.boot(),
      nearestScreenDist: () => {
        const s = this.nearestScreen();
        return s ? s.mesh.getWorldPosition(new THREE.Vector3()).distanceTo(this.avatar.position) : Infinity;
      },
      held: () => this.interact.held?.obj ?? null,
    });
    this.glass = new WindowGlass(this.game, this.phys, this.scene, this.room, this.sfx);
    this.cat = new RoomCat(this.scene, this.game);
    this.game.bus.on('world', (e) => e.kind === 'windowBroken' && this.fixtures?.gust());
    this.game.bus.on('achievement', () => this.sfx.fanfare());
  }

  /** Perf hooks: shadow-update motion probe and the F3 overlay. */
  private setupPerf(): void {
    this.gfx.motion = () => {
      const objs = this.motionObjs;
      objs.length = 0;
      for (const o of this.phys.objs) objs.push(o.mesh);
      objs.push(this.room.door);
      return this.motionProbe.moving(objs, this.cash.awake > 0 || areaAt(this.avatar.obj.mesh.position).id === 'garage');
    };
    this.gfx.extraStats = () => `\nscreens ${this.screenSched.redrawsPerSec.toFixed(1)} redraws/s (${this.screens.length})`;
    setPerfProvider(() => this.gfx.stats());
  }

  /** `screenId` ties the OS to the game's desk (which windows are open decides which games run). */
  private addScreen(mesh: THREE.Mesh, obj: PhysObj, w: number, h: number, label: string, screenId: string): ScreenEntry {
    const res = label === 'main' ? 1 : 0.75;
    const os = new TycoonOS(this.game, this.host, Math.round(1280 * res), Math.round(1280 * res * (h / w)), label, screenId);
    const tex = new THREE.CanvasTexture(os.canvas);
    tex.colorSpace = THREE.SRGBColorSpace;
    tex.anisotropy = 8;
    const sm = mesh.material as THREE.MeshBasicMaterial & THREE.MeshStandardMaterial;
    // GLB monitor: the canvas drives the panel's emissiveMap; procedural/prop screens are unlit basic materials.
    if (sm.isMeshStandardMaterial) sm.emissiveMap = tex;
    else sm.map = tex;
    sm.needsUpdate = true;
    const e: ScreenEntry = { os, mesh, tex, obj, w, h, redraw: 0, acc: 0 };
    this.screens.push(e);
    // Extra screens are always on; what they show comes from the game's desk.
    if (label !== 'main') os.boot(true);
    return e;
  }

  private setupScreens(): void {
    const s = this.room.screen;
    this.addScreen(s.mesh, s.obj, s.w, s.h, 'main', 'main');
    if (this.game.state.flags.includes('booted')) this.screens[0]!.os.boot(true);
  }

  private restoreItems(): void {
    for (const [id, count] of Object.entries(this.game.state.items)) for (let i = 0; i < count; i++) this.spawnItem(id, i);
  }

  private spawnItem(id: string, index: number): void {
    const def = itemById(id);
    if (!def?.prop) return;
    const before = this.phys.objs.length;
    const res = createProp(def.prop, index, this.scene, this.phys, this.room.deskTopY);
    // Stable ids for persistence: the main object is `${id}#${index}`, extras (e.g. a side table) get a suffix.
    const created = this.phys.objs.slice(before);
    const main = res.obj ?? created[0];
    let extra = 0;
    for (const o of created) this.interact.register(o, o === main ? `${id}#${index}` : `${id}#${index}/${++extra}`);
    for (const o of created) this.gfx.adopt(o.mesh);
    if (res.obj) {
      this.props.push(res.obj);
      res.obj.mesh.traverse((o) => o.name === 'spin' && this.spinners.push(o));
    }
    if (res.screen) this.addScreen(res.screen.mesh, res.screen.obj, res.screen.w, res.screen.h, def.prop === 'pc' ? 'pc' : 'aux', `${id}#${index}`);
  }

  /** Project a world point to CSS pixels (screen centre when it is behind the camera). */
  private worldToScreen(p: THREE.Vector3): { x: number; y: number } {
    const v = p.clone().project(this.camera);
    const k = v.z > 1 ? 0 : 1;
    return { x: (k * v.x * 0.5 + 0.5) * window.innerWidth, y: (-k * v.y * 0.5 + 0.5) * window.innerHeight };
  }

  private bindGame(): void {
    const g = this.game;
    g.bus.on('payout', (e) => {
      const tower = this.room.pc.mesh;
      const origin = new THREE.Vector3(0, 0.3, 0.26).applyMatrix4(tower.matrixWorld);
      const dir = new THREE.Vector3(0, 0, 1).applyQuaternion(tower.quaternion).normalize();
      if (e.physical) this.cash.payout(e.amount, origin, dir);
      this.sfx.payout();
    });
    g.bus.on('collected', () => this.sfx.clink());
    g.bus.on('token', () => this.sfx.token());
    g.bus.on('itemBought', (e) => {
      this.spawnItem(e.id, e.count - 1);
      this.applyCosmetics();
    });
    g.bus.on('cosmeticsChanged', () => this.applyCosmetics());
    g.bus.on('nodeBought', () => (this.cash.bounce = g.stat('coin.bounce')));
    g.bus.on('respec', () => (this.cash.bounce = g.stat('coin.bounce')));
    g.bus.on('spawn', (e) => {
      if (e.kind === 'jam') {
        showBanner('BELT JAMMED', this.game.state.settings.reducedMotion);
        this.sfx.quack();
        return;
      }
      const scr = this.screens.find((s) => s.os.windows.includes(e.tycoonId)) ?? this.screens[0]!;
      const center = scr.mesh.getWorldPosition(new THREE.Vector3());
      const normal = new THREE.Vector3(0, 0, 1).applyQuaternion(scr.mesh.getWorldQuaternion(new THREE.Quaternion()));
      const toy = spawnToy(e.kind, center.add(normal.clone().multiplyScalar(0.12)), normal, this.scene, this.phys);
      this.props.push(toy);
      this.gfx.adopt(toy.mesh);
      toy.mesh.userData.born = this.time;
      if (this.props.filter((p) => p.kind === e.kind).length > MAX_TOYS) {
        const old = this.props.find((p) => p.kind === e.kind)!;
        this.props.splice(this.props.indexOf(old), 1);
        this.removeToy(old);
      }
      // Toys can spawn in bursts: re-apply cosmetics once per frame, not per toy.
      this.cosmeticsQueued = true;
      if (e.kind === 'duck') this.sfx.quack();
    });
    this.cash.bounce = g.stat('coin.bounce');
  }

  /* ------------------------------------------------------------ cosmetics */

  private targetObjects(t: CosmeticTarget): THREE.Object3D[] {
    switch (t) {
      case 'avatar':
        return [this.avatar.group];
      case 'pc':
        return [this.room.pc.mesh, ...this.screens.map((s) => s.obj.mesh)];
      case 'desk':
        return [this.room.desk.mesh, ...this.props.filter((p) => p.target === 'desk').map((p) => p.mesh)];
      case 'props':
        return [this.room.chair.mesh, ...this.props.filter((p) => p.target === 'props').map((p) => p.mesh)];
      default:
        return [];
    }
  }

  private targetBodies(t: CosmeticTarget): PhysObj[] {
    const all = [this.room.desk, this.room.pc, this.room.chair, this.avatar.obj, ...this.screens.map((s) => s.obj), ...this.props];
    return all.filter((o) => o.target === t);
  }

  applyCosmetics(): void {
    const eq = this.game.state.cosmetics.equipped;
    const targets: CosmeticTarget[] = ['avatar', 'pc', 'desk', 'props', 'coins'];
    for (const t of targets) {
      const e = eq[t];
      const defs = [e?.skin, ...(e?.mods ?? [])].map((id) => (id ? cosmeticById(id) : undefined)).filter((d) => !!d);
      const patches: PhysicsPatch[] = defs.map((d) => d.physics).filter((p): p is PhysicsPatch => !!p);
      const jelly = defs.some((d) => d.visual.wobble);
      const mats = new Set<THREE.MeshStandardMaterial>();
      if (t === 'coins') this.cash.materials.forEach((m) => mats.add(m));
      else
        for (const root of this.targetObjects(t))
          root.traverse((o) => {
            const m = (o as THREE.Mesh).material as THREE.MeshStandardMaterial | undefined;
            if (m?.isMeshStandardMaterial && !m.userData.noSkin) mats.add(m);
          });
      for (const m of mats) {
        const base = (m.userData.base ??= { color: m.color.getHex(), roughness: m.roughness, metalness: m.metalness, emissive: m.emissive.getHex(), map: m.map });
        m.color.setHex(base.color);
        m.roughness = base.roughness;
        m.metalness = base.metalness;
        m.emissive.setHex(base.emissive);
        m.map = base.map;
        for (const d of defs) {
          if (d.visual.color) {
            m.color.set(d.visual.color);
            if (t !== 'avatar') m.map = null;
          }
          if (d.visual.roughness !== undefined) m.roughness = d.visual.roughness;
          if (d.visual.metalness !== undefined) m.metalness = d.visual.metalness;
          if (d.visual.emissive) {
            m.emissive.set(d.visual.emissive);
            m.emissiveIntensity = 0.6;
          }
        }
        m.needsUpdate = true;
      }
      if (t === 'coins') this.cash.setPatches(patches);
      else
        for (const o of this.targetBodies(t)) {
          this.phys.applyPatch(o, patches);
          o.mesh.userData.jelly = jelly;
          if (!jelly) o.mesh.scale.set(1, 1, 1);
        }
    }
    this.fx?.apply();
  }

  /* ------------------------------------------------------------ input */

  private bindInput(): void {
    window.addEventListener('resize', () => this.resize());
    this.controls = new Controls({
      canvas: this.canvas,
      focused: () => !!this.focus,
      look: (dx, dy) => this.rig.turn(dx, dy),
      key: (code) => this.onKey(code),
      worldDown: (e, crosshair) => {
        if (crosshair && e.button === 0 && !this.interact.held && this.aim?.kind === 'screen') {
          this.setFocus(this.screens[this.aim.index] ?? null);
          return true;
        }
        // Clicking a fixture (switch, drawer, curtain…) uses it instead of grabbing.
        if (e.button === 0 && !this.interact.held && this.fixtures?.click(crosshair ? new THREE.Vector2(0, 0) : this.ndc(e))) return true;
        return this.interact.pointerDown(e, crosshair);
      },
      worldUp: (e) => this.interact.pointerUp(e),
      worldClick: (e, crosshair) => {
        if (crosshair) {
          if (this.aim?.kind === 'screen') this.setFocus(this.screens[this.aim.index] ?? null);
          return;
        }
        // Click a nearby screen to use it.
        const hit = this.pickScreen(e);
        if (hit && hit.dist < 2.6) this.setFocus(hit.screen);
      },
      screenMove: (e) => {
        if (!this.focus) return;
        const uv = this.screenUv(e, this.focus);
        if (uv && !this.netScreen('move', uv)) this.focus.os.pointerMove(uv.x, uv.y);
        this.canvas.style.cursor = this.focus.os.ui.hovering ? 'pointer' : 'default';
      },
      screenClick: (e) => {
        if (!this.focus) return;
        const uv = this.screenUv(e, this.focus);
        if (uv) {
          if (!this.netScreen('click', uv)) this.focus.os.click(uv.x, uv.y);
          this.sfx.click();
        } else if (e.button === 0) this.setFocus(null);
      },
      wheel: (dy) => {
        if (this.focus) {
          if (!this.netScreen('wheel', { x: 0, y: dy })) this.focus.os.wheel(dy);
        } else if (!this.interact.wheel(dy) && this.rig.mode === 'third') this.rig.zoom(dy);
      },
    });
  }

  private onKey(code: string): void {
    // E: use a fixture (light switch, door, drawer, PC power…) first, else a screen.
    if (code === 'KeyE' && (this.focus || !this.fixtures?.useNearest())) this.toggleFocus();
    if (code === 'Escape' && this.focus) this.setFocus(null, false);
    if (this.focus) return;
    if (code === 'KeyH') this.interact.setHomeHere();
    if (code === 'KeyX') this.tidyAll();
    if (code === 'KeyV') this.toggleCamMode();
    if (code === 'KeyF') this.chaos.tryFlop();
    if (code === 'KeyG') this.interact.toggleGrab();
    if (code === 'KeyR') this.interact.uprightNearest();
  }

  /** Multiplayer: let the net session take screen input (visitors forward it to the host). */
  private netScreen(kind: 'move' | 'click' | 'wheel', p: { x: number; y: number }): boolean {
    return !!this.focus && !!this.netHooks?.screenInput(this.screens.indexOf(this.focus), kind, p.x, p.y);
  }

  private ndc(e: PointerEvent | MouseEvent): THREE.Vector2 {
    const r = this.canvas.getBoundingClientRect();
    return new THREE.Vector2(((e.clientX - r.left) / r.width) * 2 - 1, -((e.clientY - r.top) / r.height) * 2 + 1);
  }

  private screenUv(e: PointerEvent | MouseEvent, s: ScreenEntry): { x: number; y: number } | null {
    this.raycaster.setFromCamera(this.ndc(e), this.camera);
    const hit = this.raycaster.intersectObject(s.mesh, false)[0];
    if (!hit?.uv) return null;
    return { x: hit.uv.x * s.os.width, y: (1 - hit.uv.y) * s.os.height };
  }

  private pickScreen(e: PointerEvent): { screen: ScreenEntry; dist: number } | null {
    this.raycaster.setFromCamera(this.ndc(e), this.camera);
    const hits = this.raycaster.intersectObjects(this.screens.map((s) => s.mesh), false);
    const h = hits[0];
    if (!h) return null;
    const screen = this.screens.find((s) => s.mesh === h.object)!;
    return { screen, dist: h.point.distanceTo(this.avatar.position) };
  }

  private nearestScreen(): ScreenEntry | null {
    const p = this.avatar.position;
    let best: ScreenEntry | null = null;
    let bd = 1.8;
    for (const s of this.screens) {
      const d = s.mesh.getWorldPosition(new THREE.Vector3()).distanceTo(p);
      if (d < bd) {
        bd = d;
        best = s;
      }
    }
    return best;
  }

  private toggleFocus(): void {
    if (this.focus) return this.setFocus(null);
    const aimed = this.aim?.kind === 'screen' ? this.screens[this.aim.index] : undefined;
    const s = aimed ?? this.nearestScreen();
    if (s) this.setFocus(s);
  }

  /**
   * Zoom onto a screen (null = step back). Focusing frees the mouse for TycoonOS;
   * stepping back re-captures it when the browser allows (click / key), otherwise
   * the "Click to play" overlay asks for a click.
   */
  setFocus(s: ScreenEntry | null, recapture = true): void {
    if (s && s.os.screen === 'off') s.os.boot();
    this.focus?.os.detachPhone();
    this.focus = s;
    if (s && isPhone()) s.os.attachPhone(() => this.setFocus(null));
    if (s) {
      this.lastFocusEntry = s;
      this.controls?.release();
    } else if (recapture) this.controls?.capture();
    this.controls?.reset();
    this.canvas.style.cursor = 'default';
    this.onFocusChange(!!s);
  }

  /** Open the main PC (used by the HUD and tests). */
  focusMain(): void {
    this.setFocus(this.screens[0]!);
  }

  /** Render API for UI code: show hour 0..24 (eased), or null for the real clock. */
  setTimeOfDay(hour: number | null, instant = false): void {
    this.lighting?.setTimeOfDay(hour, instant);
  }

  /** Render API for UI code: pick a graphics tier ('auto' adapts); stored in settings.quality, applied next frame. */
  setQuality(q: Quality): void {
    this.game.state.settings.quality = q;
  }

  resize(): void {
    const w = this.canvas.clientWidth || window.innerWidth;
    const h = this.canvas.clientHeight || window.innerHeight;
    this.gfx.resize(w, h);
    this.camera.aspect = w / h;
    this.camera.updateProjectionMatrix();
  }

  /* ------------------------------------------------------------ frame */

  update(dt: number): void {
    const cpu0 = performance.now();
    this.time += dt;
    if (this.cosmeticsQueued) {
      this.cosmeticsQueued = false;
      this.applyCosmetics();
    }
    this.sfx.volume = this.game.state.settings.volume;
    const comfort = this.game.state.settings.comfort;

    // Movement relative to the camera
    const ctl = this.controls;
    const mode = this.game.state.settings.camMode === 'first' ? 'first' : 'third';
    if (mode !== this.rig.mode) this.rig.setMode(mode);
    const { f, r } = ctl.axes();
    const yaw = this.rig.look.yaw;
    const fwd = new THREE.Vector3(-Math.sin(yaw), 0, -Math.cos(yaw));
    const right = new THREE.Vector3(-fwd.z, 0, fwd.x);
    const move = fwd.multiplyScalar(f).add(right.multiplyScalar(r));
    if (move.lengthSq() > 1) move.normalize();
    // First person (and while carrying) the body turns with the view; otherwise it faces where it walks.
    const face = !this.focus && (mode === 'first' || this.interact.held) ? facingForYaw(yaw) : undefined;
    this.avatar.update(dt, move, ctl.sprint, ctl.jump, !this.focus, face);
    this.interact.update(dt);
    this.garage?.update(dt);
    this.cafe?.update(dt);

    this.netHooks?.prePhysics(dt);
    this.phys.setComfort(comfort);
    this.glass?.update(dt, this.phys.objs, this.interact.held?.obj ?? null);
    this.phys.update(dt);
    this.cat?.update(dt, this.phys.objs);
    this.fixtures?.update(dt, this.phys.objs);
    this.avatar.postSync();

    // Cash magnet / pickup
    const fast = this.cash.update(dt, this.avatar.position, this.game.stat('magnet.radius'), this.game.flag('coins.seekPlayer'), (v, coins) =>
      this.game.collect(v, coins),
    );
    this.netHooks?.postPhysics(dt);
    this.chaos.update(dt, this.phys.objs, fast);
    this.jelly(dt, comfort);
    this.fx?.update(dt, this.time);
    this.expireToys();
    for (const s of this.spinners) s.rotation.y += dt * 25;

    // Screens
    const focusedTycoon = this.focus?.os.focusedTycoon() ?? null;
    this.game.focused = focusedTycoon;
    this.screenSched.update(dt, this.screens, this.focus, this.camera, this.gfx.frames.avg(1));

    this.rig.update(dt, this.focus, this.lastFocusEntry);
    this.avatar.setView(this.rig.avatarView());
    this.avatar.lookTarget = this.rig.mode === 'first' ? null : this.camera.position;
    this.updateAim();

    // Hint text
    const near = this.nearestScreen();
    const extra = this.focus ? '' : this.garage?.hint() || this.interact.hint() || this.fixtures?.hint() || this.chaos.hint();
    this.hint = this.focus
      ? 'Click the screen to play · Esc / E to step back'
      : extra
        ? extra
        : near
        ? near.os.screen === 'off'
          ? 'E — power on the crusty PC'
          : 'E — use this screen'
        : 'WASD move · Mouse look · V camera · Shift sprint · Space jump · F flop · G grab · X tidy · T skills';

    this.gfx.setQuality((this.game.state.settings.quality ?? 'auto') as Quality);
    this.gfx.setFocus(this.rig.focusBlend);
    this.gfx.focusPoint.copy(this.avatar.obj.mesh.position);
    this.gfx.cpuMs = this.gfx.cpuMs * 0.9 + (performance.now() - cpu0) * 0.1;
    this.gfx.render(dt);
    this.screenSched.afterRender(this.screens[0]);
  }

  private jelly(dt: number, comfort: number): void {
    const v = new THREE.Vector3();
    for (const o of [...this.props, this.room.desk, this.room.pc, this.room.chair, this.avatar.obj, ...this.screens.map((s) => s.obj)]) {
      if (!o.mesh.userData.jelly) continue;
      const lv = o.body.linvel();
      v.set(lv.x, lv.y, lv.z);
      const dv = v.distanceTo(o.lastVel);
      o.lastVel.copy(v);
      o.wobble = Math.min(0.3, o.wobble * Math.pow(0.04, dt) + dv * 0.04 * comfort);
      const s = Math.sin(this.time * 28) * o.wobble;
      o.mesh.scale.set(1 + s, 1 - s, 1 + s);
    }
  }

  /** Centre-of-view target and its crosshair hint. */
  private updateAim(): void {
    if (this.focus || this.rig.focusBlend > 0.05) {
      this.aim = null;
      this.aimHint = '';
      return;
    }
    const a = (this.aim = aimAt({
      camera: this.camera,
      phys: this.phys,
      avatar: this.avatar,
      screenObjs: () => this.screens.map((s) => s.obj),
      heldObj: () => this.interact.held?.obj ?? null,
    }));
    if (!a || this.interact.held) {
      this.aimHint = '';
      return;
    }
    if (a.kind === 'screen') {
      this.aimHint = this.screens[a.index]?.os.screen === 'off' ? 'E — power on the PC' : 'E — use screen';
    } else if (a.kind === 'prop') {
      const toppled = new THREE.Vector3(0, 1, 0).applyQuaternion(a.obj.mesh.quaternion).y <= 0.9;
      this.aimHint = this.interact.isHeavy(a.obj) ? 'G — shove' : toppled ? 'R — stand up · G — grab' : 'G — grab';
    } else this.aimHint = this.game.garage.unlocked() ? '' : '🔒 Locked door — buy the Garage Key in eBuy';
  }

  private lastFocusEntry: ScreenEntry | null = null;
  private lastFocus(): ScreenEntry | null {
    return this.lastFocusEntry;
  }
}
