import type { Num } from '@/core/num';
import type { GameState } from './types';

/**
 * Inflation: late-game prices rise with progression so Cash keeps meaning something.
 *
 *   scale = 1                                          while lifetime Cash <= INFLATION_START
 *   scale = 1 + INFLATION_SLOPE * log10(lifetime / INFLATION_START)   beyond that
 *
 * Properties (tested): exactly 1 for the whole early game, continuous at the knee,
 * monotonic non-decreasing, and it grows with the LOGARITHM of lifetime Cash, so a
 * player's income (which grows far faster) always outpaces it: 1e9 lifetime = x1.5,
 * 1e12 = x2.25, 1e18 = x3.75.
 *
 * Applies to: Café items, the eight gradual mini-tycoon unlock costs, build-mode
 * furniture, seasonal skin token costs (square root of the scale), cat food, stream
 * income and the casino table-max cap. It never touches odds, RTP or house edge.
 */
export const INFLATION_START = 1e7;
export const INFLATION_SLOPE = 0.25;

export function priceScaleFor(lifetime: Num): number {
  if (lifetime.lte(INFLATION_START)) return 1;
  return 1 + INFLATION_SLOPE * lifetime.div(INFLATION_START).log10().toNumber();
}

export const priceScale = (state: Pick<GameState, 'lifetimeCash'>): number => priceScaleFor(state.lifetimeCash);

/** Scale a base price, rounded up to a whole Cash. */
export const scaled = (base: number, scale: number): number => Math.ceil(base * scale);
