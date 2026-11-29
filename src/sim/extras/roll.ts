import type { Rng } from '@/core/rng';
import type { Rarity } from '../types';
import { RARITY_ORDER, RARITY_WEIGHT } from '@/content/collection';

export const rarityIndex = (r: Rarity): number => RARITY_ORDER.indexOf(r);

/** Weighted rarity roll; `min` lifts everything below it (pity). */
export function rollRarity(rng: Rng, min: Rarity = 'common'): Rarity {
  const pool = RARITY_ORDER.filter((r) => rarityIndex(r) >= rarityIndex(min));
  let t = rng.next() * pool.reduce((a, r) => a + RARITY_WEIGHT[r], 0);
  for (const r of pool) if ((t -= RARITY_WEIGHT[r]) < 0) return r;
  return pool[pool.length - 1]!;
}
