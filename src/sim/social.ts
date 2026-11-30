import { cosmeticById } from '@/content/cosmetics';
import type { GameState, Rarity, TokenId } from './types';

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

/** Swap one cosmetic for another in one save. Returns false (and changes nothing) if not allowed. Lopsided "blocked" trades need `confirmed` (both sides said so). */
export function applyTrade(state: GameState, give: string, get: string, confirmed = false): boolean {
  if (!canTrade(state, give, get) || !tradeAllowed(give, get, confirmed)) return false;
  state.cosmetics.owned = state.cosmetics.owned.filter((id) => id !== give).concat(get);
  state.social.trades++;
  return true;
}

/** A visitor liked the room. */
export function addLike(state: GameState): number {
  return ++state.social.likes;
}

/** What one token is worth when judging a trade (rarer tokens are worth more). */
const TOKEN_VALUE: Record<TokenId, number> = { grind: 1, mogul: 2, chaos: 2, pixel: 3, golden: 6 };
/** Floor value per rarity, so a cheap-to-buy epic still counts as an epic. */
const RARITY_VALUE: Record<Rarity, number> = { common: 3, rare: 6, epic: 12, legendary: 20, glitched: 24 };

/** A cosmetic's trade value: its token price, or at least its rarity floor. 0 for unknown ids. */
export function tradeValue(id: string): number {
  const c = cosmeticById(id);
  if (!c) return 0;
  const price = Object.entries(c.cost).reduce((n, [t, v]) => n + TOKEN_VALUE[t as TokenId] * (v ?? 0), 0);
  return Math.max(price, RARITY_VALUE[c.rarity]);
}

/** Above this ratio a trade is "lopsided"; above BLOCK_RATIO it needs both sides to confirm explicitly. */
export const FAIR_RATIO = 1.5;
export const BLOCK_RATIO = 2;

export interface TradeVerdict {
  give: number;
  get: number;
  /** Bigger side / smaller side. */
  ratio: number;
  verdict: 'fair' | 'lopsided' | 'blocked';
}

export function assessTrade(give: string, get: string): TradeVerdict {
  const a = tradeValue(give);
  const b = tradeValue(get);
  const ratio = Math.max(a, b) / Math.max(1, Math.min(a, b));
  return { give: a, get: b, ratio, verdict: ratio <= FAIR_RATIO ? 'fair' : ratio <= BLOCK_RATIO ? 'lopsided' : 'blocked' };
}

/** A blocked trade only goes through when both sides said so explicitly. */
export const tradeAllowed = (give: string, get: string, bothConfirmed: boolean): boolean => assessTrade(give, get).verdict !== 'blocked' || bothConfirmed;

/**
 * Host-side bookkeeping of what each visitor claimed to own, plus replay protection.
 * Honest limit: this is peer-to-peer with no server, so a claim cannot be cryptographically
 * proven; the host pins what the visitor reported on join, only lets those items move once,
 * and the visitor's own client re-checks against its real save before applying.
 */
export class TradeLedger {
  private owned = new Map<string, Set<string>>();
  private lastNonce = new Map<string, number>();

  /** Record the visitor's claim (known cosmetics only, at most 300). */
  join(guest: string, claimed: string[]): void {
    this.owned.set(guest, new Set(claimed.filter((id) => !!cosmeticById(id)).slice(0, 300)));
    // The nonce deliberately survives re-joins and leaves: resetting it would let old offers replay.
  }

  leave(guest: string): void {
    this.owned.delete(guest);
  }

  owns(guest: string, id: string): boolean {
    return this.owned.get(guest)?.has(id) ?? false;
  }

  /** Accept an offer's nonce only if it is newer than every earlier one (stops replays and duplicates). */
  fresh(guest: string, nonce: number): boolean {
    if (!(nonce > (this.lastNonce.get(guest) ?? 0))) return false;
    this.lastNonce.set(guest, nonce);
    return true;
  }

  /** A completed trade moves the skins in the ledger, so the same skin cannot be offered twice. */
  settle(guest: string, gave: string, got: string): void {
    const set = this.owned.get(guest);
    if (!set) return;
    set.delete(gave);
    set.add(got);
  }
}
