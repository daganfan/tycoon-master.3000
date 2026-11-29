import { defineTycoon, lvl } from './framework';

export interface PastaState {
  /** Noodles loaded on the waiting truck. */
  load: number;
  trips: number;
  early: number;
}

export const truckCapacity = (up: Record<string, number>): number => 20 + 10 * (up.trucks ?? 0);
export const noodlePrice = (up: Record<string, number>): number => 1.2 * Math.pow(1.17, up.sauce ?? 0);
/** A full truck gets a rush bonus; sending it half empty pays a penalty. */
export const FULL_BONUS = 1.5;
export const EARLY_PENALTY = 0.6;

function dispatch(s: PastaState, up: Record<string, number>, earn: (n: number) => void): void {
  if (s.load <= 0) return;
  const full = s.load >= truckCapacity(up);
  earn(s.load * noodlePrice(up) * (full ? FULL_BONUS : EARLY_PENALTY));
  s.trips++;
  if (!full) s.early++;
  s.load = 0;
}

export const spaghettiLogistics = defineTycoon<PastaState>({
  id: 'spaghetti_logistics',
  name: 'Spaghetti Logistics',
  tagline: 'Fill the truck before you send it. Early trips pay less.',
  icon: '🍝',
  color: '#e0a23a',
  phase: 'lancafe',
  unlockCost: 600_000_000,
  unlockAfter: { id: 'haunted_hotel', level: 2 },
  currency: 'S$',
  rate: 100,
  upgrades: [
    { id: 'press', name: 'Noodle Press', desc: '+1.5 noodles/s', baseCost: 15, growth: 1.35, max: 20 },
    { id: 'trucks', name: 'Bigger Truck', desc: '+10 noodle capacity', baseCost: 25, growth: 1.6, max: 10 },
    { id: 'sauce', name: 'Secret Sauce', desc: '+17% price', baseCost: 45, growth: 1.7, max: 10 },
    { id: 'depot', name: 'Second Depot', desc: 'Noodle presses run 25% faster per level', baseCost: 120, growth: 2, max: 5 },
  ],
  actions: [
    { id: 'pack', label: 'Pack noodles', primary: true, run: (s, rt, ctx) => void (s.load = Math.min(truckCapacity(rt.upgrades), s.load + 3 * ctx.clickPower)) },
    { id: 'send', label: 'Send truck now', grind: false, run: (s, rt, ctx) => dispatch(s, rt.upgrades, ctx.earn) },
  ],
  init: () => ({ load: 0, trips: 0, early: 0 }),
  tick(s, rt, dt, ctx) {
    s.load = Math.min(truckCapacity(rt.upgrades), s.load + lvl(rt, 'press') * 1.5 * (1 + 0.25 * lvl(rt, 'depot')) * dt * ctx.speed);
    // A full truck leaves by itself.
    if (s.load >= truckCapacity(rt.upgrades)) dispatch(s, rt.upgrades, ctx.earn);
  },
  summary: (s, rt) => [`Truck ${Math.floor(s.load)}/${truckCapacity(rt.upgrades)}`, `Trips ${s.trips} (${s.early} early)`],
});
