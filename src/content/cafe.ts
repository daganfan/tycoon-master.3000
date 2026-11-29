import type { ItemDef } from '@/sim/types';

/**
 * Phase 3 — the LAN Café, behind the garage's roll-up door (z > 11). Pure data
 * shared by the sim and the world. The café floor is also the build-mode plot.
 */
export const CAFE = { x0: -3.4, x1: 6.6, z0: 11.4, z1: 20.4, h: 3.2 } as const;
/** The grid plot for build mode: top-left corner of cell (0,0) in world metres. */
export const CAFE_PLOT = { x: -3.0, z: 14.2 } as const;
/** Where the casino room goes later (another agent builds its content). A roped-off placeholder lives here now. */
export const CASINO_ROOM = { x0: 2.2, x1: 6.2, z0: 11.8, z1: 14.0 } as const;
/** Step on this pad in the garage to walk through the service hatch into the café, and on CAFE_RETURN to come back. */
export const CAFE_HATCH = { x: 0.2, z: 10.0 } as const;
export const CAFE_ENTRY = { x: 0.2, z: 12.6 } as const;

export const CAFE_ITEMS: ItemDef[] = [
  { id: 'lan_lease', name: 'LAN Café Lease', desc: 'Opens the LAN Café behind the garage: customers pay to use your machines. Also a lounge to build in and a casino room (soon).', icon: '🏪', category: 'key',
    baseCost: 800_000_000, growth: 1, max: 1, mods: [{ stat: 'exchange.rate', op: 'mult', value: 1.8 }], phase: 'garage' },
  { id: 'cafe_pc', name: 'Café Gaming PC', desc: 'One more machine customers can rent (45 s sessions). Collect the till in the Café app.', icon: '🖥️', category: 'hardware',
    baseCost: 150_000_000, growth: 1.45, max: 12, mods: [], phase: 'lancafe', inflates: true },
  { id: 'cafe_sign', name: 'Neon Café Sign', desc: '+30% walk-in customers.', icon: '🪧', category: 'decor',
    baseCost: 250_000_000, growth: 2.2, max: 4, mods: [{ stat: 'cafe.demand', op: 'mult', value: 1.3 }], phase: 'lancafe', inflates: true },
  { id: 'cafe_snacks', name: 'Snack Fridge', desc: '+20% fee per session. Chips are a luxury.', icon: '🥤', category: 'furniture',
    baseCost: 350_000_000, growth: 2.4, max: 4, mods: [{ stat: 'cafe.fee', op: 'mult', value: 1.2 }], phase: 'lancafe', inflates: true },
  { id: 'cafe_gpu', name: 'RGB Graphics Cards', desc: '+35% fee per session. More frames, more money.', icon: '🌈', category: 'hardware',
    baseCost: 800_000_000, growth: 3, max: 3, mods: [{ stat: 'cafe.fee', op: 'mult', value: 1.35 }], phase: 'lancafe', inflates: true },
];
