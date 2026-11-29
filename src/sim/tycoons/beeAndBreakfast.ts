import { defineTycoon, lvl } from './framework';

export interface BeeState {
  honey: number;
  /** Seconds into the flower cycle. */
  t: number;
  /** Seconds since the last auto-harvest. */
  auto: number;
  sold: number;
}

export const BLOOM_PERIOD = 120;
/** Flower supply: swings around 1 with the season; planting flowers lifts the dry spells. */
export const bloom = (t: number, flowers: number): number => Math.max(0.15 + 0.1 * flowers, 1 + 0.6 * Math.sin((2 * Math.PI * t) / BLOOM_PERIOD));
export const combCapacity = (up: Record<string, number>): number => 20 * (1 + (up.frames ?? 0));
export const honeyPrice = (up: Record<string, number>): number => 1.5 * Math.pow(1.18, up.jars ?? 0);

export const beeAndBreakfast = defineTycoon<BeeState>({
  id: 'bee_and_breakfast',
  name: 'Bee & Breakfast',
  tagline: 'Honey backs up when the combs are full. Harvest before the bees stop.',
  icon: '🐝',
  color: '#f2b705',
  phase: 'garage',
  unlockCost: 15_000_000,
  unlockAfter: { id: 'robo_car_wash', level: 2 },
  currency: 'B$',
  rate: 12,
  upgrades: [
    { id: 'hive', name: 'Extra Hive', desc: '+0.5 honey/s (in full bloom)', baseCost: 8, growth: 1.35, max: 20 },
    { id: 'frames', name: 'Bigger Frames', desc: 'Combs hold 20 more honey', baseCost: 15, growth: 1.6, max: 10 },
    { id: 'jars', name: 'Fancy Jars', desc: '+18% honey price', baseCost: 40, growth: 1.7, max: 10 },
    { id: 'flowers', name: 'Flower Beds', desc: 'Dry spells are less dry', baseCost: 30, growth: 1.8, max: 8 },
    { id: 'beekeeper', name: 'Hired Beekeeper', desc: 'Harvests for you, faster with each level', baseCost: 90, growth: 2, max: 6 },
  ],
  actions: [
    {
      id: 'harvest',
      label: 'Harvest!',
      primary: true,
      run: (s, rt, ctx) => {
        const n = s.honey + ctx.clickPower;
        s.sold += n;
        ctx.earn(n * honeyPrice(rt.upgrades));
        s.honey = 0;
      },
    },
  ],
  init: () => ({ honey: 0, t: 0, auto: 0, sold: 0 }),
  tick(s, rt, dt, ctx) {
    const t = dt * ctx.speed;
    s.t += t;
    s.honey = Math.min(combCapacity(rt.upgrades), s.honey + lvl(rt, 'hive') * 0.5 * bloom(s.t, lvl(rt, 'flowers')) * t);
    const keeper = lvl(rt, 'beekeeper');
    if (keeper > 0) {
      s.auto += t;
      if (s.auto >= 14 / keeper) {
        s.auto = 0;
        s.sold += s.honey;
        ctx.earn(s.honey * honeyPrice(rt.upgrades));
        s.honey = 0;
      }
    }
  },
  summary: (s, rt) => [
    `Combs ${Math.floor(s.honey)}/${combCapacity(rt.upgrades)}${s.honey >= combCapacity(rt.upgrades) ? ' FULL, bees idle!' : ''}`,
    `Flowers ${Math.round(bloom(s.t, rt.upgrades.flowers ?? 0) * 100)}%`,
  ],
});
