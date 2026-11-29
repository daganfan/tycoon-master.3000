import { defineTycoon, lvl } from './framework';

export interface CloudState {
  /** 0..1.2: at 1 or more the racks throttle. */
  heat: number;
  made: number;
}

export const THROTTLE = 0.2;
export const coolRate = (up: Record<string, number>): number => 0.02 * (up.fans ?? 0) + 0.03 * (up.chiller ?? 0);
export const computePrice = (up: Record<string, number>): number => 0.8 * Math.pow(1.2, up.gpu ?? 0);
const speedFor = (heat: number, up: Record<string, number>): number => (heat >= 1 ? (up.region ? 0.4 : THROTTLE) : 1);

export const cloudFarm = defineTycoon<CloudState>({
  id: 'cloud_farm',
  name: 'Cloud Farm',
  tagline: 'Rent out rain. Mind the heat, or the racks throttle.',
  icon: '☁️',
  color: '#6fb7e8',
  phase: 'lancafe',
  unlockCost: 150_000_000,
  unlockAfter: { id: 'yard_sale_kingpin', level: 2 },
  currency: 'C$',
  rate: 45,
  upgrades: [
    { id: 'rack', name: 'Server Rack', desc: '+1 compute/s (and +0.015 heat/s)', baseCost: 12, growth: 1.35, max: 20 },
    { id: 'gpu', name: 'GPU Cluster', desc: '+20% compute price', baseCost: 40, growth: 1.7, max: 10 },
    { id: 'fans', name: 'Big Fans', desc: 'Cooling +0.02/s', baseCost: 20, growth: 1.5, max: 10 },
    { id: 'chiller', name: 'Water Chiller', desc: 'Cooling +0.03/s', baseCost: 80, growth: 1.9, max: 8 },
    { id: 'region', name: 'New Region', desc: 'Overheated racks still run at 40% instead of 20%', baseCost: 200, growth: 1, max: 1 },
  ],
  actions: [
    { id: 'compute', label: 'Run a job', primary: true, run: (s, rt, ctx) => void ctx.earn(ctx.clickPower * 2 * computePrice(rt.upgrades) * speedFor(s.heat, rt.upgrades)) },
    { id: 'vent', label: 'Vent the heat', grind: false, run: (s) => void (s.heat = Math.max(0, s.heat - 0.35)) },
  ],
  init: () => ({ heat: 0, made: 0 }),
  tick(s, rt, dt, ctx) {
    const t = dt * ctx.speed;
    const racks = lvl(rt, 'rack');
    const made = racks * speedFor(s.heat, rt.upgrades) * t;
    s.made += made;
    ctx.earn(made * computePrice(rt.upgrades));
    s.heat = Math.min(1.2, Math.max(0, s.heat + (racks * 0.015 - coolRate(rt.upgrades) - 0.004) * t));
  },
  summary: (s) => [`Heat ${Math.round(s.heat * 100)}%${s.heat >= 1 ? ' THROTTLED' : ''}`, `Jobs run ${Math.floor(s.made)}`],
});
