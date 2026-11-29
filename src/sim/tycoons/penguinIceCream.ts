import { defineTycoon, lvl } from './framework';

export const FLAVORS = ['Herring Swirl', 'Snowball Vanilla', 'Iceberg Mint'] as const;
/** Seconds a flavor stays trending. */
export const TREND_SECONDS = 25;
export const TREND_MULT = 2;

export interface PenguinState {
  stock: number[];
  /** Index of the trending flavor (pays double). */
  trend: number;
  trendT: number;
  sold: number;
  /** Customers who wanted a flavor we had none of. */
  missed: number;
}

export const stockCap = (up: Record<string, number>): number => 30 + 15 * (up.freezer ?? 0);
export const conePrice = (up: Record<string, number>): number => 1.4 * Math.pow(1.2, up.sprinkles ?? 0);
export const customerRate = (up: Record<string, number>): number => 0.8 * Math.pow(1.2, up.igloo ?? 0);
/** Customers go for the trending flavor this share of the time (the rest are spread evenly). */
export const TREND_SHARE = 0.6;

export const penguinIceCream = defineTycoon<PenguinState>({
  id: 'penguin_ice_cream',
  name: 'Penguin Ice Cream Co.',
  tagline: 'One flavor is trending. Stock it or lose the crowd.',
  icon: '🐧',
  color: '#7fd1e8',
  phase: 'lancafe',
  unlockCost: 1_200_000_000,
  unlockAfter: { id: 'spaghetti_logistics', level: 2 },
  currency: 'P$',
  rate: 150,
  upgrades: [
    { id: 'machine', name: 'Soft-Serve Machine', desc: '+0.5 scoops/s, spread over all flavors', baseCost: 20, growth: 1.35, max: 20 },
    { id: 'igloo', name: 'Bigger Igloo', desc: '+20% customers', baseCost: 30, growth: 1.5, max: 12 },
    { id: 'sprinkles', name: 'Sprinkles', desc: '+20% price', baseCost: 50, growth: 1.7, max: 10 },
    { id: 'freezer', name: 'Deep Freezer', desc: 'Each flavor holds 15 more cones', baseCost: 40, growth: 1.6, max: 8 },
    { id: 'forecast', name: 'Penguin Pollster', desc: 'Auto-stocks the trending flavor now and then', baseCost: 200, growth: 2.2, max: 5 },
  ],
  actions: [
    // arg = flavor index; no arg makes the trending flavor.
    { id: 'scoop', label: 'Scoop trending flavor', primary: true, run: (s, rt, ctx, arg) => void (s.stock[Math.floor(arg ?? s.trend)] = Math.min(stockCap(rt.upgrades), (s.stock[Math.floor(arg ?? s.trend)] ?? 0) + 2 * ctx.clickPower)) },
  ],
  init: () => ({ stock: [6, 6, 6], trend: 0, trendT: 0, sold: 0, missed: 0 }),
  tick(s, rt, dt, ctx) {
    const t = dt * ctx.speed;
    s.trendT += dt;
    if (s.trendT >= TREND_SECONDS) {
      s.trendT = 0;
      s.trend = (s.trend + 1 + ctx.rng.int(0, FLAVORS.length - 2)) % FLAVORS.length;
    }
    const cap = stockCap(rt.upgrades);
    const base = (0.5 * lvl(rt, 'machine') * t) / FLAVORS.length;
    const extra = 0.3 * lvl(rt, 'forecast') * t; // the pollster tops up the trending flavor
    s.stock = s.stock.map((v, i) => Math.min(cap, v + base + (i === s.trend ? extra : 0)));
    const n = customerRate(rt.upgrades) * t;
    for (let i = 0; i < FLAVORS.length; i++) {
      const want = n * (i === s.trend ? TREND_SHARE : (1 - TREND_SHARE) / (FLAVORS.length - 1));
      const sold = Math.min(want, s.stock[i]!);
      s.stock[i]! -= sold;
      s.sold += sold;
      s.missed += want - sold;
      ctx.earn(sold * conePrice(rt.upgrades) * (i === s.trend ? TREND_MULT : 1));
    }
  },
  summary: (s) => [`Trending: ${FLAVORS[s.trend]} (x${TREND_MULT})`, `Stock ${s.stock.map((v) => Math.floor(v)).join(' / ')}`, `Missed ${Math.floor(s.missed)}`],
});
