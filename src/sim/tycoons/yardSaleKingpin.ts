import { defineTycoon, lvl } from './framework';

export interface YardState {
  /** Values of the items on the table. */
  table: number[];
  timer: number;
  sold: number;
  /** Treasures that walked off for pocket change. */
  stolen: number;
}

export const TREASURE = 60;
export const tableSize = (up: Record<string, number>): number => 6 + 2 * (up.tables ?? 0);

export const yardSaleKingpin = defineTycoon<YardState>({
  id: 'yard_sale_kingpin',
  name: 'Yard Sale Kingpin',
  tagline: 'Browsers grab the bargains first. Haggle off the treasures yourself.',
  icon: '🏷️',
  color: '#c0773a',
  phase: 'garage',
  unlockCost: 90_000_000,
  unlockAfter: { id: 'garden_gnome_empire', level: 2 },
  currency: 'Y$',
  rate: 28,
  upgrades: [
    { id: 'attic', name: 'Attic Raids', desc: 'New stuff arrives faster', baseCost: 10, growth: 1.4, max: 15 },
    { id: 'tables', name: 'Folding Tables', desc: '+2 items fit on the table', baseCost: 25, growth: 1.7, max: 6 },
    { id: 'sign', name: 'Arrow Signs', desc: '+25% browsers', baseCost: 20, growth: 1.5, max: 12 },
    { id: 'tongue', name: 'Silver Tongue', desc: 'Haggling pays +15%', baseCost: 50, growth: 1.8, max: 8 },
    { id: 'magnifier', name: 'Magnifying Glass', desc: 'More of the attic stuff turns out to be treasure', baseCost: 150, growth: 2.3, max: 3 },
  ],
  actions: [
    {
      id: 'haggle',
      label: 'Haggle the best item',
      primary: true,
      run: (s, rt, ctx) => {
        if (!s.table.length) return;
        const v = s.table.splice(s.table.indexOf(Math.max(...s.table)), 1)[0]!;
        s.sold++;
        ctx.earn(v * (1 + 0.15 * lvl(rt, 'tongue')) * ctx.clickPower);
      },
    },
  ],
  init: () => ({ table: [2, 1, 5], timer: 0, sold: 0, stolen: 0 }),
  tick(s, rt, dt, ctx) {
    const t = dt * ctx.speed;
    s.timer += t;
    const every = 3 / (1 + 0.3 * lvl(rt, 'attic'));
    while (s.timer >= every) {
      s.timer -= every;
      if (s.table.length >= tableSize(rt.upgrades)) continue;
      const lucky = ctx.rng.chance(0.06 + 0.04 * lvl(rt, 'magnifier'));
      s.table.push(lucky ? TREASURE : ctx.rng.chance(0.35) ? 5 : ctx.rng.int(1, 2));
    }
    // Browsers snap up the CHEAPEST thing for pocket change: a treasure only goes if nothing else is left.
    const want = 0.3 * Math.pow(1.25, lvl(rt, 'sign')) * t;
    const n = Math.floor(want) + (ctx.rng.chance(want % 1) ? 1 : 0);
    for (let i = 0; i < n && s.table.length; i++) {
      const v = s.table.splice(s.table.indexOf(Math.min(...s.table)), 1)[0]!;
      s.sold++;
      if (v === TREASURE) s.stolen++;
      ctx.earn(v * 0.5);
    }
  },
  summary: (s, rt) => [`Table ${s.table.length}/${tableSize(rt.upgrades)}`, `Treasures on table ${s.table.filter((v) => v === TREASURE).length} · lost ${s.stolen}`],
});
