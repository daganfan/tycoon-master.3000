import { cosmeticById } from '@/content/cosmetics';
import type { GameState } from './types';

/** Saved friend stuff (GameState.social). */
export interface SocialState {
  /** Likes visitors left on your room. */
  likes: number;
  /** Trades completed. */
  trades: number;
}

export const createSocialState = (): SocialState => ({ likes: 0, trades: 0 });

/** Cosmetics a player can give away: owned, real, and not currently worn. */
export function tradable(state: GameState): string[] {
  const worn = new Set(Object.values(state.cosmetics.equipped).flatMap((e) => (e ? [e.skin, ...e.mods] : [])));
  return state.cosmetics.owned.filter((id) => cosmeticById(id) && !worn.has(id));
}

/** Can this player swap `give` (theirs) for `get` (someone else's)? */
export function canTrade(state: GameState, give: string, get: string): boolean {
  return give !== get && !!cosmeticById(get) && tradable(state).includes(give) && !state.cosmetics.owned.includes(get);
}

/** Swap one cosmetic for another in one save. Returns false (and changes nothing) if not allowed. */
export function applyTrade(state: GameState, give: string, get: string): boolean {
  if (!canTrade(state, give, get)) return false;
  state.cosmetics.owned = state.cosmetics.owned.filter((id) => id !== give).concat(get);
  state.social.trades++;
  return true;
}

/** A visitor liked the room. */
export function addLike(state: GameState): number {
  return ++state.social.likes;
}
