import type { Rng } from '@/core/rng';
import { ALBUM_SETS, COLLECTIBLES, collectibleById, setItems, type AlbumSetId, type CollectibleDef } from '@/content/collection';
import type { Game } from '../game';
import { rarityIndex, rollRarity } from './roll';
import type { Rarity } from '../types';

/** Collected counts per collectible id (copies beyond the first are duplicates). */
export type AlbumState = Record<string, number>;

/** Chance per event that something drops while playing (courier boxes are the main source). */
const DROP = { coin: 0.015, junk: 0.06, duck: 0.12 };

export class Album {
  constructor(private readonly g: Game, private readonly rng: Rng) {
    const bus = g.bus;
    bus.on('collected', () => this.maybeDrop('coins', DROP.coin));
    bus.on('spawn', (e) => e.kind === 'duck' && this.maybeDrop('ducks', DROP.duck));
    bus.on('world', (e) => (e.kind === 'tidy' || e.kind === 'drawer') && this.maybeDrop('junk', DROP.junk));
  }

  private get s(): AlbumState {
    return this.g.state.extras.album;
  }

  count(id: string): number {
    return this.s[id] ?? 0;
  }

  progress(set: AlbumSetId): { have: number; total: number } {
    const items = setItems(set);
    return { have: items.filter((i) => this.count(i.id) > 0).length, total: items.length };
  }

  setDone(set: AlbumSetId): boolean {
    const p = this.progress(set);
    return p.have === p.total;
  }

  /** Adds one copy; returns whether it was new to the album. */
  add(id: string): { def: CollectibleDef; isNew: boolean } | null {
    const def = collectibleById(id);
    if (!def) return null;
    const isNew = this.count(id) === 0;
    this.s[id] = this.count(id) + 1;
    if (isNew && this.setDone(def.set)) {
      const set = ALBUM_SETS.find((x) => x.id === def.set)!;
      this.applyStats();
      this.g.bus.emit('notify', { text: `${set.icon} Set complete: ${set.name}! ${set.bonusText}`, tone: 'token' });
      this.g.courier.addPoints(2);
    }
    return { def, isNew };
  }

  /** A random collectible of at least `min` rarity; prefers ones the player does not have yet. */
  roll(min: Rarity = 'common', set?: AlbumSetId): CollectibleDef {
    const rarity = rollRarity(this.rng, min);
    const pool = COLLECTIBLES.filter((c) => (!set || c.set === set));
    // Walk down from the rolled rarity if that tier is exhausted, then fall back to duplicates.
    const tiers = pool.filter((c) => rarityIndex(c.rarity) === rarityIndex(rarity));
    const fresh = tiers.filter((c) => this.count(c.id) === 0);
    const pick = fresh.length ? fresh : tiers.length ? tiers : pool;
    return this.rng.pick(pick);
  }

  private maybeDrop(set: AlbumSetId, chance: number): void {
    if (!this.g.state.flags.includes('booted') || !this.rng.chance(chance)) return;
    const def = this.roll('common', set);
    const r = this.add(def.id);
    if (r) this.g.bus.emit('notify', { text: `${def.icon} Found ${def.name}${r.isNew ? ' (new!)' : ''} · see Album`, tone: 'good' });
  }

  /** Set-completion bonuses as one stat source (re-applied after every rebuildStats). */
  applyStats(): void {
    this.g.stats.setSource('album', ALBUM_SETS.filter((x) => this.setDone(x.id)).flatMap((x) => x.bonus));
  }
}
