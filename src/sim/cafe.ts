import { num, type Num } from '@/core/num';
import type { Game } from './game';

/** Saved LAN Café progress (GameState.cafe). */
export interface CafeState {
  /** Fees waiting in the till. */
  till: number;
  /** Lifetime fees earned. */
  lifetime: number;
  /** Customer sessions served. */
  served: number;
}

export const createCafeState = (): CafeState => ({ till: 0, lifetime: 0, served: 0 });

/** Seconds one customer occupies a machine. */
export const SESSION_S = 45;
/** Fee per session before upgrades. */
export const BASE_FEE = 1_500_000;
/** Walk-in customers per second before signs, vibe and upgrades. */
export const BASE_ARRIVALS = 0.15;
/** The till is full after this many seconds of income (so it must be emptied now and then). */
export const TILL_CAP_S = 1800;

/**
 * The LAN Café economy: customers pay to use your machines. Modelled
 * analytically (like the garage) so tests and offline earnings need no 3D world.
 */
export class CafeSim {
  constructor(private readonly g: Game) {}

  get s(): CafeState {
    return this.g.state.cafe;
  }

  unlocked(): boolean {
    return (this.g.state.items.lan_lease ?? 0) > 0;
  }

  seats(): number {
    return this.g.state.items.cafe_pc ?? 0;
  }

  /** Customers per second walking in (vibe and signs bring more). */
  arrivals(): number {
    return BASE_ARRIVALS * (1 + 0.04 * this.g.stat('vibe')) * this.g.stat('cafe.demand');
  }

  /** Fee per session. */
  fee(): number {
    return BASE_FEE * this.g.stat('cafe.fee');
  }

  /** Sessions per second: limited by walk-ins AND by how many machines are free. */
  served(): number {
    return Math.min(this.arrivals(), this.seats() / SESSION_S);
  }

  /** Income in $/s. */
  rate(): number {
    return this.unlocked() ? this.served() * this.fee() : 0;
  }

  tick(dt: number): void {
    if (!this.unlocked() || !(dt > 0)) return;
    const cap = this.rate() * TILL_CAP_S;
    const gain = Math.max(0, Math.min(this.rate() * dt, cap - this.s.till));
    this.s.till += gain;
    this.s.lifetime += gain;
    this.s.served += this.served() * dt;
  }

  /** Empty the till into your wallet. */
  collect(): Num {
    const amount = num(Math.floor(this.s.till * 100) / 100);
    if (amount.lte(0)) return num(0);
    this.s.till = 0;
    this.g.addCash(amount);
    return amount;
  }
}
