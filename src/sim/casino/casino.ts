import { num, type Num } from '@/core/num';
import type { Game } from '@/sim/game';
import { priceScaleFor } from '@/sim/inflation';
import { GAMES, MAX_LUCK, type GameId } from './engine';

/** Persisted casino progress (Cash only; there is no real money anywhere). */
export interface CasinoState {
  /** Total Cash won minus Cash staked, ever. Negative = down. */
  net: number;
  biggestWin: number;
  games: number;
  /** Day number (UTC) of the last claimed free spin. */
  freeDay: number;
  /** Player-set session loss limit in Cash; 0 = off. */
  lossLimit: number;
}

export const createCasino = (): CasinoState => ({ net: 0, biggestWin: 0, games: 0, freeDay: -1, lossLimit: 0 });

export const CASINO_ITEM = 'casino_app';
export const MIN_BET = 10;
export const CHIPS = [10, 50, 100, 500, 1000, 5000, 25000];

export const luckLevel = (game: Game): number => Math.max(0, Math.min(MAX_LUCK, Math.round(game.stat('luck'))));
export const hasCasino = (game: Game): boolean => (game.state.items[CASINO_ITEM] ?? 0) > 0;

/** Highest bet at a table: grows slowly with lifetime Cash (1K at 1K lifetime, ~16K at 1M), capped per game. */
export function tableMax(lifetime: Num, id: GameId): number {
  const grown = lifetime.lt(1000) ? 1000 : 1000 * Math.pow(10, 0.4 * lifetime.div(1000).log10().toNumber());
  // The per-game cap inflates with progression (the odds / RTP are untouched).
  return Math.max(MIN_BET, Math.min(Math.floor(GAMES[id].max * priceScaleFor(lifetime)), Math.floor(grown / 10) * 10));
}

/** Session = since this save was loaded (first look at its casino state); the loss limit counts losses against it. */
const sessionBase = new WeakMap<CasinoState, number>();
export function sessionNet(c: CasinoState): number {
  if (!sessionBase.has(c)) sessionBase.set(c, c.net);
  return c.net - sessionBase.get(c)!;
}


/** Why a bet cannot be placed right now, or null. */
export function betProblem(game: Game, id: GameId, amount: number): string | null {
  const c = game.state.casino;
  if (!(amount >= MIN_BET)) return `Minimum bet is ${MIN_BET}`;
  const max = tableMax(game.state.lifetimeCash, id);
  if (amount > max) return `Table max is ${max}`;
  if (game.state.cash.lt(amount)) return 'Not enough Cash';
  if (c.lossLimit > 0 && -sessionNet(c) >= c.lossLimit) return 'Session loss limit reached';
  if (!withinLossLimit(game, amount)) return 'That bet would pass your loss limit';
  return null;
}

/** True when losing `amount` more keeps the session inside the loss limit (or there is none). */
export function withinLossLimit(game: Game, amount: number): boolean {
  const c = game.state.casino;
  return !(c.lossLimit > 0) || -sessionNet(c) + amount <= c.lossLimit;
}

/** Take a stake out of the wallet. */
export function take(game: Game, amount: number): boolean {
  if (game.state.cash.lt(amount)) return false;
  game.state.cash = game.state.cash.sub(amount);
  game.state.casino.net -= amount;
  return true;
}

/** Pay a return into the wallet (does not count as earned for lifetime stats) and update the board. */
export function pay(game: Game, amount: number): number {
  const c = game.state.casino;
  const won = Math.floor(amount * 100) / 100; // never rounds in the player's favour
  if (won > 0) game.state.cash = game.state.cash.add(num(won));
  c.net += won;
  return won;
}

/** Close a round: `staked` was already taken via take(); `returned` is what comes back. */
export function settle(game: Game, staked: number, returned: number): number {
  const c = game.state.casino;
  const won = pay(game, returned);
  c.games++;
  c.biggestWin = Math.max(c.biggestWin, won - staked);
  return won - staked;
}

const day = (now: number): number => Math.floor(now / 86400000);
export const freeSpinReady = (c: CasinoState, now = Date.now()): boolean => c.freeDay !== day(now);
/** The free spin is a slots spin at a tenth of the table max (house money). */
export const freeSpinBet = (game: Game): number => Math.max(MIN_BET, Math.floor(tableMax(game.state.lifetimeCash, 'slots') / 100) * 10);
export function claimFreeSpin(c: CasinoState, now = Date.now()): boolean {
  if (!freeSpinReady(c, now)) return false;
  c.freeDay = day(now);
  return true;
}
