import type { CosmeticDef } from '@/sim/types';

/** Date-driven seasonal events. Each one sells its own limited skins only while it is on. */
export interface SeasonDef {
  id: string;
  name: string;
  icon: string;
  /** Is it on at this date? (local time) */
  active(d: Date): boolean;
}

const md = (d: Date): number => (d.getMonth() + 1) * 100 + d.getDate();
const between = (d: Date, from: number, to: number): boolean => md(d) >= from && md(d) <= to;

/** Hebrew-calendar month/day of a date (Intl knows the calendar, so Hanukkah moves correctly each year). */
export function hebrewDate(d: Date): { month: string; day: number } {
  const parts = new Intl.DateTimeFormat('en-u-ca-hebrew', { month: 'long', day: 'numeric' }).formatToParts(d);
  return {
    month: parts.find((p) => p.type === 'month')?.value.toLowerCase() ?? '',
    day: Number(parts.find((p) => p.type === 'day')?.value ?? 0),
  };
}

/** Hanukkah: 25 Kislev through 2–3 Tevet (we include the 24th so the evening before counts). */
export function isHanukkah(d: Date): boolean {
  const { month, day } = hebrewDate(d);
  return (month.startsWith('kislev') && day >= 24) || (month.startsWith('tevet') && day <= 3);
}

export const SEASONS: SeasonDef[] = [
  { id: 'halloween', name: 'Halloween', icon: '🎃', active: (d) => between(d, 1015, 1102) },
  { id: 'hanukkah', name: 'Hanukkah', icon: '🕎', active: isHanukkah },
  { id: 'winter', name: 'Winter Holidays', icon: '🎄', active: (d) => between(d, 1220, 1231) },
  { id: 'valentine', name: "Valentine's", icon: '💝', active: (d) => between(d, 207, 214) },
  { id: 'summer', name: 'Summer Splash', icon: '🏖️', active: (d) => between(d, 701, 815) },
];

export const seasonById = (id: string): SeasonDef | undefined => SEASONS.find((s) => s.id === id);
export const activeSeasons = (d: Date): SeasonDef[] => SEASONS.filter((s) => s.active(d));

/** Limited skins: two per season. Buying is only possible while the season is on; owning is forever. */
export const SEASON_SKINS: CosmeticDef[] = [
  { id: 'skin_halloween_pumpkin', name: 'Jack-o-Lantern PC', desc: 'Glows orange. Hums spookily.', kind: 'skin', targets: ['pc'], rarity: 'epic', season: 'halloween',
    cost: { golden: 1, chaos: 3 }, visual: { color: '#d96a00', emissive: '#ff8a1f' } },
  { id: 'skin_halloween_ghost', name: 'Ghost Coins', desc: 'Pale, see-through, slightly judgmental.', kind: 'skin', targets: ['coins'], rarity: 'rare', season: 'halloween',
    cost: { chaos: 4 }, visual: { color: '#e9f2ff', emissive: '#9fb8ff' } },
  { id: 'skin_hanukkah_menorah', name: 'Menorah Glow Desk', desc: 'Nine warm lights, one very bright desk.', kind: 'skin', targets: ['desk'], rarity: 'epic', season: 'hanukkah',
    cost: { golden: 1, mogul: 3 }, visual: { color: '#2a4fa8', emissive: '#ffd24a' } },
  { id: 'skin_hanukkah_gelt', name: 'Gelt Coins', desc: 'Chocolate coins in blue and silver foil.', kind: 'skin', targets: ['coins'], rarity: 'rare', season: 'hanukkah',
    cost: { mogul: 4 }, visual: { color: '#6aa3ff', metalness: 1, roughness: 0.2 } },
  { id: 'skin_winter_tree', name: 'Tinsel Avatar', desc: 'Festive, sparkly, shedding.', kind: 'skin', targets: ['avatar'], rarity: 'epic', season: 'winter',
    cost: { golden: 1, grind: 6 }, visual: { color: '#1f6b3a', emissive: '#ff4d4d' } },
  { id: 'skin_winter_snow', name: 'Snow Globe Screen', desc: 'A calm blue desktop with drifting flakes.', kind: 'skin', targets: ['screen'], rarity: 'rare', season: 'winter',
    cost: { grind: 8 }, visual: { theme: 'vaporwave', color: '#cfe8ff' } },
  { id: 'skin_valentine_heart', name: 'Heart Throb PC', desc: 'Pink case, beating fan.', kind: 'skin', targets: ['pc'], rarity: 'rare', season: 'valentine',
    cost: { mogul: 4 }, visual: { color: '#ff6b9a', emissive: '#ff2d6f' } },
  { id: 'skin_valentine_rose', name: 'Rose Gold Coins', desc: 'Love is a rounding error.', kind: 'skin', targets: ['coins'], rarity: 'epic', season: 'valentine',
    cost: { golden: 1, mogul: 2 }, visual: { color: '#e8a0a0', metalness: 1, roughness: 0.18 } },
  { id: 'skin_summer_sunny', name: 'Beach Towel Desk', desc: 'Sand not included.', kind: 'skin', targets: ['desk'], rarity: 'rare', season: 'summer',
    cost: { grind: 6 }, visual: { color: '#ffb347', roughness: 0.9 } },
  { id: 'skin_summer_ice', name: 'Popsicle Props', desc: 'Everything melts a little.', kind: 'skin', targets: ['props'], rarity: 'epic', season: 'summer',
    cost: { golden: 1, chaos: 2 }, visual: { color: '#5fd4ff', emissive: '#2aa7ff' } },
];
