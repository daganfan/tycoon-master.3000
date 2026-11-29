import { defineTycoon, lvl } from './framework';

export interface GnomeState {
  gnomes: number;
  /** 0..1: gnomes sulk when ignored and sell for less. */
  mood: number;
  sold: number;
}

export const moodPrice = (mood: number, up: Record<string, number>): number => 2 * (0.4 + 1.2 * mood) * Math.pow(1.2, up.hats ?? 0);

export const gardenGnomeEmpire = defineTycoon<GnomeState>({
  id: 'garden_gnome_empire',
  name: 'Garden Gnome Empire',
  tagline: 'Sulky gnomes sell cheap. Keep them polished.',
  icon: '🧙',
  color: '#5aa84b',
  phase: 'garage',
  unlockCost: 40_000_000,
  unlockAfter: { id: 'bee_and_breakfast', level: 2 },
  currency: 'G$',
  rate: 20,
  upgrades: [
    { id: 'kiln', name: 'Clay Kiln', desc: '+0.4 gnomes/s', baseCost: 10, growth: 1.35, max: 20 },
    { id: 'stall', name: 'Lawn Stall', desc: '+0.5 gnomes sold/s', baseCost: 12, growth: 1.4, max: 20 },
    { id: 'hats', name: 'Pointier Hats', desc: '+20% price', baseCost: 40, growth: 1.7, max: 10 },
    { id: 'wax', name: 'Polish Wax', desc: 'Mood fades 15% slower', baseCost: 30, growth: 1.8, max: 6 },
    { id: 'valet', name: 'Gnome Valet', desc: 'Keeps polishing the gnomes by himself', baseCost: 120, growth: 2.2, max: 5 },
  ],
  actions: [
    { id: 'sculpt', label: 'Sculpt!', primary: true, run: (s, _rt, ctx) => void (s.gnomes += ctx.clickPower) },
    { id: 'polish', label: 'Polish', run: (s) => void (s.mood = Math.min(1, s.mood + 0.3)) },
  ],
  init: () => ({ gnomes: 5, mood: 0.7, sold: 0 }),
  tick(s, rt, dt, ctx) {
    const t = dt * ctx.speed;
    s.gnomes += lvl(rt, 'kiln') * 0.4 * t;
    const fade = 0.012 / (1 + 0.15 * lvl(rt, 'wax'));
    s.mood = Math.min(1, Math.max(0, s.mood + (0.01 * lvl(rt, 'valet') - fade) * t));
    const sell = Math.min(s.gnomes, lvl(rt, 'stall') * 0.5 * t);
    s.gnomes -= sell;
    s.sold += sell;
    ctx.earn(sell * moodPrice(s.mood, rt.upgrades));
  },
  summary: (s) => [`Gnomes ${Math.floor(s.gnomes)}`, `Mood ${Math.round(s.mood * 100)}%${s.mood < 0.25 ? ' (sulking!)' : ''}`],
});
