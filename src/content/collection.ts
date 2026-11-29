import type { StatModifier } from '@/core/stats';
import type { Rarity } from '@/sim/types';

/** Collectible album pages: ducks, rare coins and junk. Found in courier boxes and by playing. */
export type AlbumSetId = 'ducks' | 'coins' | 'junk';

export interface CollectibleDef {
  id: string;
  name: string;
  icon: string;
  set: AlbumSetId;
  rarity: Rarity;
}

export interface AlbumSetDef {
  id: AlbumSetId;
  name: string;
  icon: string;
  bonusText: string;
  bonus: StatModifier[];
}

export const ALBUM_SETS: AlbumSetDef[] = [
  { id: 'ducks', name: 'Duck Pond', icon: '🦆', bonusText: 'Vibe +1', bonus: [{ stat: 'vibe', op: 'add', value: 1 }] },
  { id: 'coins', name: 'Coin Vault', icon: '🪙', bonusText: 'Exchange rate +5%', bonus: [{ stat: 'exchange.rate', op: 'mult', value: 1.05 }] },
  { id: 'junk', name: 'Junk Drawer', icon: '🧦', bonusText: 'Shop prices -3%', bonus: [{ stat: 'shop.discount', op: 'mult', value: 0.97 }] },
];

const c = (id: string, name: string, icon: string, set: AlbumSetId, rarity: Rarity): CollectibleDef => ({ id, name, icon, set, rarity });

export const COLLECTIBLES: CollectibleDef[] = [
  c('duck_classic', 'Classic Duck', '🦆', 'ducks', 'common'),
  c('duck_pirate', 'Pirate Duck', '🏴‍☠️', 'ducks', 'common'),
  c('duck_ninja', 'Ninja Duck', '🥷', 'ducks', 'common'),
  c('duck_disco', 'Disco Duck', '🪩', 'ducks', 'rare'),
  c('duck_chef', 'Chef Duck', '🧑‍🍳', 'ducks', 'rare'),
  c('duck_wizard', 'Wizard Duck', '🧙', 'ducks', 'epic'),
  c('duck_golden', 'Golden Duck', '👑', 'ducks', 'legendary'),
  c('duck_glitch', 'Glitch Duck', '👾', 'ducks', 'glitched'),
  c('coin_penny', 'Lucky Penny', '🪙', 'coins', 'common'),
  c('coin_wooden', 'Wooden Nickel', '🪵', 'coins', 'common'),
  c('coin_doubloon', 'Doubloon', '🏴‍☠️', 'coins', 'rare'),
  c('coin_error', 'Error Coin', '❌', 'coins', 'rare'),
  c('coin_ancient', 'Ancient Obol', '🏺', 'coins', 'epic'),
  c('coin_moon', 'Moon Dollar', '🌙', 'coins', 'legendary'),
  c('junk_sock', 'Lone Sock', '🧦', 'junk', 'common'),
  c('junk_remote', 'Remote (no batteries)', '📺', 'junk', 'common'),
  c('junk_spork', 'Spork', '🥄', 'junk', 'common'),
  c('junk_floppy', 'Floppy Disk', '💾', 'junk', 'rare'),
  c('junk_cable', 'Mystery Cable', '🔌', 'junk', 'rare'),
  c('junk_tamagotchi', 'Dead Tamagotchi', '🥚', 'junk', 'epic'),
];

export const collectibleById = (id: string): CollectibleDef | undefined => COLLECTIBLES.find((x) => x.id === id);
export const setItems = (set: AlbumSetId): CollectibleDef[] => COLLECTIBLES.filter((x) => x.set === set);

/** Relative drop weights per rarity (courier boxes and album drops share this table). */
export const RARITY_WEIGHT: Record<Rarity, number> = { common: 60, rare: 28, epic: 9, legendary: 2.5, glitched: 0.5 };
export const RARITY_ORDER: Rarity[] = ['common', 'rare', 'epic', 'legendary', 'glitched'];
