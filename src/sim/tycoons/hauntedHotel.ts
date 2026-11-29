import { defineTycoon, lvl } from './framework';

export interface HotelState {
  /** Scare dial 0..10. */
  scare: number;
  guests: number;
  fled: number;
}

/** Guests who stay instead of fleeing: scarier is pricier, but past their nerve they run. */
export const stayChance = (scare: number, up: Record<string, number>): number => {
  const nerve = 5 + 0.5 * (up.bravery ?? 0);
  return 1 / (1 + Math.pow(scare / nerve, 6));
};
export const stayPrice = (scare: number, up: Record<string, number>): number => 4 * (1 + 0.3 * scare) * Math.pow(1.18, up.suites ?? 0);
/** Expected income per guest at this dial setting. */
export const guestValue = (scare: number, up: Record<string, number>): number => stayChance(scare, up) * stayPrice(scare, up);
export const guestRate = (up: Record<string, number>): number => 0.4 * Math.pow(1.2, up.ads ?? 0) + 0.2 * (up.rooms ?? 0);

export const hauntedHotel = defineTycoon<HotelState>({
  id: 'haunted_hotel',
  name: 'Haunted Hotel Inc.',
  tagline: 'Scarier pays more, until guests run screaming. Find the sweet spot.',
  icon: '👻',
  color: '#8a63d2',
  phase: 'lancafe',
  unlockCost: 300_000_000,
  unlockAfter: { id: 'cloud_farm', level: 2 },
  currency: 'H$',
  rate: 70,
  upgrades: [
    { id: 'rooms', name: 'Haunted Wing', desc: '+0.2 guests/s', baseCost: 15, growth: 1.4, max: 20 },
    { id: 'ads', name: 'Spooky Ads', desc: '+20% guests', baseCost: 25, growth: 1.5, max: 12 },
    { id: 'suites', name: 'Cursed Suites', desc: '+18% price', baseCost: 50, growth: 1.7, max: 10 },
    { id: 'bravery', name: 'Thrill-Seekers Club', desc: 'Guests tolerate +0.5 more scare', baseCost: 80, growth: 1.9, max: 8 },
    { id: 'butler', name: 'Ghost Butler', desc: 'Sets the dial to the best value for you', baseCost: 250, growth: 1, max: 1 },
  ],
  actions: [
    { id: 'checkin', label: 'Check in a guest', primary: true, run: (s, rt, ctx) => void ctx.earn(ctx.clickPower * guestValue(s.scare, rt.upgrades)) },
    // arg > 0 turns the dial up, arg < 0 down.
    { id: 'dial', label: 'Scare dial', grind: false, run: (s, _rt, _ctx, arg) => void (s.scare = Math.max(0, Math.min(10, s.scare + (arg ?? 1) / Math.max(1, Math.abs(arg ?? 1))))) },
  ],
  init: () => ({ scare: 2, guests: 0, fled: 0 }),
  tick(s, rt, dt, ctx) {
    const t = dt * ctx.speed;
    if (lvl(rt, 'butler')) {
      let best = s.scare;
      for (let d = 0; d <= 10; d += 0.5) if (guestValue(d, rt.upgrades) > guestValue(best, rt.upgrades)) best = d;
      s.scare = best;
    }
    const n = guestRate(rt.upgrades) * t;
    const stay = stayChance(s.scare, rt.upgrades);
    s.guests += n * stay;
    s.fled += n * (1 - stay);
    ctx.earn(n * guestValue(s.scare, rt.upgrades));
  },
  summary: (s, rt) => [`Scare ${s.scare.toFixed(1)}/10 · ${Math.round(stayChance(s.scare, rt.upgrades) * 100)}% stay`, `Fled ${Math.floor(s.fled)}`],
});
