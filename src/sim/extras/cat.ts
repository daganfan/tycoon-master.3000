import { num } from '@/core/num';
import type { Rng } from '@/core/rng';
import { priceScale, scaled } from '../inflation';
import type { Game } from '../game';

export interface CatState {
  adopted: boolean;
  /** Seconds of "fed" left; the bonus runs while this is above zero. */
  fed: number;
  /** Times fed (grows the bonus a little). */
  bond: number;
}

export const createCat = (): CatState => ({ adopted: false, fed: 0, bond: 0 });

/** Base price of one feeding (scaled by sim/inflation.ts via `feedCost`). */
export const FEED_COST = 5;
export const FEED_SECONDS = 600;
export const FED_MAX = 1800;
/** Lifetime cash before a stray shows up at the window. */
export const ADOPT_AT = 150;

export type CatMode = 'sleep' | 'sit' | 'walk' | 'eat' | 'desk';
/** Named spots the world maps to positions. `desk` is only used by the 'desk' mode. */
export const CAT_ANCHORS = ['bowl', 'rug', 'window', 'bed', 'desk'] as const;
export type CatAnchor = (typeof CAT_ANCHORS)[number];

/**
 * The room cat: a passive bonus pet. While fed it adds Vibe (more with bond).
 * Behaviour is a tiny state machine; the world draws it (src/world/cat.ts) and
 * only tells the sim whether the spot on the desk is clear. The cat is visual
 * only: it never has a physics body, so props never move because of it.
 */
export class Cat {
  mode: CatMode = 'sit';
  anchor: CatAnchor = 'rug';
  private timer = 3;
  /** Set by the world each frame: nothing rests on the cat's desk spot. */
  deskClear = false;

  constructor(private readonly g: Game, private readonly rng: Rng) {}

  private get s(): CatState {
    return this.g.state.extras.cat;
  }

  get adopted(): boolean {
    return this.s.adopted;
  }

  hungry(): boolean {
    return this.s.adopted && this.s.fed <= 0;
  }

  /** Vibe bonus right now (0 when hungry). */
  bonus(): number {
    return this.s.adopted && this.s.fed > 0 ? 1 + Math.min(2, Math.floor(this.s.bond / 10)) : 0;
  }

  canAdopt(): boolean {
    return !this.s.adopted && this.g.state.lifetimeCash.gte(ADOPT_AT);
  }

  adopt(): boolean {
    if (!this.canAdopt()) return false;
    this.s.adopted = true;
    this.s.fed = FEED_SECONDS;
    this.g.bus.emit('notify', { text: '🐱 A stray cat moved in. Feed it to keep its good vibes.', tone: 'good' });
    this.applyStats();
    return true;
  }

  feedCost(): number {
    return scaled(FEED_COST, priceScale(this.g.state));
  }

  canFeed(): boolean {
    return this.s.adopted && this.s.fed < FED_MAX && this.g.state.cash.gte(this.feedCost());
  }

  feed(): boolean {
    if (!this.canFeed()) return false;
    const was = this.bonus();
    this.g.state.cash = this.g.state.cash.sub(num(this.feedCost()));
    this.s.fed = Math.min(FED_MAX, this.s.fed + FEED_SECONDS);
    this.s.bond++;
    this.mode = 'eat';
    this.anchor = 'bowl';
    this.timer = 6;
    if (was !== this.bonus()) this.applyStats();
    return true;
  }

  applyStats(): void {
    const b = this.bonus();
    this.g.stats.setSource('cat', b ? [{ stat: 'vibe', op: 'add', value: b }] : []);
  }

  tick(dt: number): void {
    const s = this.s;
    if (!s.adopted) {
      if (this.canAdopt() && !this.g.state.flags.includes('cat:seen')) {
        this.g.setFlag('cat:seen');
        this.g.bus.emit('notify', { text: '🐱 A stray cat is meowing at the window. Open the Pet app to adopt it.', tone: 'info' });
      }
      return;
    }
    if (s.fed > 0) {
      s.fed = Math.max(0, s.fed - dt);
      if (s.fed === 0) {
        this.applyStats();
        this.g.bus.emit('notify', { text: '🐱 The cat is hungry! Its good vibes wore off.', tone: 'warn' });
      }
    }
    this.step(dt);
  }

  /** Behaviour state machine. */
  step(dt: number): void {
    // Never stay on the desk if something was put on its spot meanwhile.
    if (this.mode === 'desk' && !this.deskClear) this.go('walk', 'rug', 4);
    this.timer -= dt;
    if (this.timer > 0) return;
    if (this.hungry()) return this.go(this.mode === 'sit' && this.anchor === 'bowl' ? 'sit' : 'walk', 'bowl', 10);
    const r = this.rng.next();
    if (this.mode === 'desk') return this.go('walk', 'rug', 5);
    if (r < 0.3) this.go('sleep', this.rng.pick(['bed', 'window'] as const), this.rng.range(25, 60));
    else if (r < 0.55) this.go('sit', this.rng.pick(['rug', 'window', 'bowl'] as const), this.rng.range(8, 20));
    else if (r < 0.8 && this.deskClear) this.go('desk', 'desk', this.rng.range(15, 30));
    else this.go('walk', this.rng.pick(['rug', 'window', 'bed', 'bowl'] as const), this.rng.range(5, 10));
  }

  private go(mode: CatMode, anchor: CatAnchor, secs: number): void {
    this.mode = mode;
    this.anchor = anchor;
    this.timer = secs;
  }
}
