import type { Rng } from '@/core/rng';
import { COSMETICS } from '@/content/cosmetics';
import { RARITY_ORDER } from '@/content/collection';
import type { Game } from '../game';
import type { Rarity, TokenCost, TokenId } from '../types';
import { rarityIndex, rollRarity } from './roll';

export interface CourierState {
  /** Progress towards the next package (fractional: play time trickles in too). */
  points: number;
  /** Delivered, not yet opened. */
  boxes: number;
  /** Boxes opened since the last rare+ / epic+ drop (pity timers). */
  pity: number;
  pityEpic: number;
  opened: number;
}

export const POINTS_PER_BOX = 6;
/** Seconds of play that count as one point. */
export const SECONDS_PER_POINT = 600;
/** The Nth box without a rare (epic) is guaranteed to be one. */
export const PITY_RARE = 6;
export const PITY_EPIC = 16;
/** Duplicates turn into tokens, by rarity. */
export const DUPE_REFUND: Record<Rarity, TokenCost> = {
  common: { grind: 1 },
  rare: { grind: 2 },
  epic: { mogul: 1 },
  legendary: { golden: 1 },
  glitched: { golden: 1, chaos: 2 },
};

export interface BoxResult {
  cosmetic: { id: string; rarity: Rarity; dupe: boolean; refund?: TokenCost };
  collectible?: { id: string; isNew: boolean };
}

export const createCourier = (): CourierState => ({ points: 0, boxes: 0, pity: 0, pityEpic: 0, opened: 0 });

/** Package deliveries: earned by playing (never bought with money), opened for skins, modifiers and collectibles. */
export class Courier {
  constructor(private readonly g: Game, private readonly rng: Rng) {
    g.bus.on('achievement', () => this.addPoints(3));
    g.bus.on('questDone', () => this.addPoints(1));
    g.bus.on('levelUp', (e) => e.level % 5 === 0 && this.addPoints(1));
  }

  private get s(): CourierState {
    return this.g.state.extras.courier;
  }

  get boxes(): number {
    return this.s.boxes;
  }

  tick(dt: number): void {
    if (this.g.state.flags.includes('booted')) this.addPoints(dt / SECONDS_PER_POINT);
  }

  addPoints(n: number): void {
    this.s.points += n;
    while (this.s.points >= POINTS_PER_BOX) {
      this.s.points -= POINTS_PER_BOX;
      this.s.boxes++;
      this.g.bus.emit('notify', { text: '📦 The courier left a package at the door! Open it in Packages.', tone: 'good' });
    }
  }

  /** Lowest rarity the next box may roll, from the pity timers. */
  guaranteed(): Rarity {
    if (this.s.pityEpic >= PITY_EPIC - 1) return 'epic';
    if (this.s.pity >= PITY_RARE - 1) return 'rare';
    return 'common';
  }

  open(): BoxResult | null {
    const s = this.s;
    if (s.boxes <= 0) return null;
    s.boxes--;
    s.opened++;
    const owned = this.g.state.cosmetics.owned;
    const rarity = rollRarity(this.rng, this.guaranteed());
    // Prefer something new of the rolled rarity, else anything new at that tier or above, else a duplicate.
    const at = (r: Rarity) => COSMETICS.filter((c) => c.rarity === r);
    let def: (typeof COSMETICS)[number] | undefined;
    for (const r of RARITY_ORDER.slice(rarityIndex(rarity))) {
      const fresh = at(r).filter((c) => !owned.includes(c.id));
      if (fresh.length) {
        def = this.rng.pick(fresh);
        break;
      }
    }
    def ??= this.rng.pick(at(rarity));
    const dupe = owned.includes(def.id);
    const got = def.rarity;
    s.pity = rarityIndex(got) >= 1 ? 0 : s.pity + 1;
    s.pityEpic = rarityIndex(got) >= 2 ? 0 : s.pityEpic + 1;
    const out: BoxResult = { cosmetic: { id: def.id, rarity: got, dupe } };
    if (dupe) {
      out.cosmetic.refund = DUPE_REFUND[got];
      for (const [t, v] of Object.entries(DUPE_REFUND[got])) this.g.addTokens(t as TokenId, v, 'duplicate from package');
    } else {
      owned.push(def.id);
    }
    if (this.rng.chance(0.6)) {
      const c = this.g.album.roll();
      const r = this.g.album.add(c.id);
      if (r) out.collectible = { id: c.id, isNew: r.isNew };
    }
    return out;
  }
}
