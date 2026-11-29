import { defineTycoon, lvl } from './framework';

export interface DinoState {
  /** Each dino's growth in seconds of care (0 = just hatched). */
  dinos: number[];
  /** 0..1: at 1 a hungry dino eats the staff lunch (and itself leaves, no fee). */
  hunger: number;
  graduated: number;
  escaped: number;
  timer: number;
}

export const GROW_SECONDS = 30;
export const capacity = (up: Record<string, number>): number => 3 + 2 * (up.nursery ?? 0);
export const feePerDino = (up: Record<string, number>): number => 30 * Math.pow(1.2, up.toys ?? 0);

export const dinoDaycare = defineTycoon<DinoState>({
  id: 'dino_daycare',
  name: 'Dino Daycare',
  tagline: 'Hatch, feed, graduate. A hungry herd is a short-lived herd.',
  icon: '🦖',
  color: '#68b34a',
  phase: 'lancafe',
  unlockCost: 2_400_000_000,
  unlockAfter: { id: 'penguin_ice_cream', level: 2 },
  currency: 'D$',
  rate: 220,
  upgrades: [
    { id: 'nursery', name: 'Bigger Nursery', desc: '+2 dino spots', baseCost: 20, growth: 1.6, max: 12 },
    { id: 'incubator', name: 'Incubator', desc: 'Eggs hatch faster', baseCost: 25, growth: 1.5, max: 10 },
    { id: 'toys', name: 'Chew Toys', desc: '+20% graduation fee', baseCost: 45, growth: 1.7, max: 10 },
    { id: 'tutor', name: 'Dino Tutor', desc: 'Dinos grow 20% faster', baseCost: 70, growth: 1.8, max: 8 },
    { id: 'feeder', name: 'Auto-Feeder', desc: 'Keeps hunger down by itself', baseCost: 150, growth: 2, max: 6 },
  ],
  actions: [
    { id: 'feed', label: 'Feed the herd', primary: true, run: (s, _rt, ctx) => void (s.hunger = Math.max(0, s.hunger - 0.12 * ctx.clickPower)) },
  ],
  init: () => ({ dinos: [0], hunger: 0, graduated: 0, escaped: 0, timer: 0 }),
  tick(s, rt, dt, ctx) {
    const t = dt * ctx.speed;
    const up = rt.upgrades;
    s.timer += t;
    if (s.timer >= 10 / (1 + 0.3 * lvl(rt, 'incubator'))) {
      s.timer = 0;
      if (s.dinos.length < capacity(up)) s.dinos.push(0);
    }
    s.hunger = Math.min(1, Math.max(0, s.hunger + (s.dinos.length * 0.006 - 0.02 * lvl(rt, 'feeder')) * t));
    const grow = t * (1 + 0.2 * lvl(rt, 'tutor'));
    const kept: number[] = [];
    for (const d of s.dinos) {
      if (d + grow >= GROW_SECONDS) {
        s.graduated++;
        ctx.earn(feePerDino(up));
      } else kept.push(d + grow);
    }
    s.dinos = kept;
    if (s.hunger >= 1 && s.dinos.length) {
      s.dinos.pop();
      s.escaped++;
      s.hunger = 0.5;
      ctx.notify('🦖 A hungry dino ate the staff lunch and ran off!');
    }
  },
  summary: (s, rt) => [`Dinos ${s.dinos.length}/${capacity(rt.upgrades)}`, `Hunger ${Math.round(s.hunger * 100)}%${s.hunger > 0.8 ? ' (feed them!)' : ''}`, `Graduated ${s.graduated} · escaped ${s.escaped}`],
});
