import { num } from '@/core/num';
import { itemById } from '@/content/items';
import { priceScale } from '../inflation';
import type { Game } from '../game';

export interface StreamState {
  live: boolean;
  /** Fractional, shown rounded down. */
  followers: number;
  /** Seconds streamed in total. */
  seconds: number;
  /** Cash earned from streaming in total (a plain number: it is tiny next to the main economy). */
  earned: number;
}

export const createStream = (): StreamState => ({ live: false, followers: 0, seconds: 0, earned: 0 });

/** Cash per viewer per second, before the vibe multiplier. */
export const CASH_PER_VIEWER = 0.04;
/** Share of viewers that follow, per second. */
export const FOLLOW_RATE = 0.004;

/**
 * Streaming: go live in the Stream app and earn from viewers. More decorated
 * room (Junk Mart / decor items) means more viewers. Only streams while the
 * Stream app is open in a window on some screen, like the games.
 */
export class Stream {
  constructor(private readonly g: Game) {}

  private get s(): StreamState {
    return this.g.state.extras.stream;
  }

  /** How decorated the room is: owned decor items, vibe-weighted. */
  decorScore(): number {
    let n = 0;
    for (const [id, c] of Object.entries(this.g.state.items)) if (itemById(id)?.category === 'decor') n += c;
    return n;
  }

  viewers(): number {
    const s = this.s;
    return Math.floor(1 + Math.sqrt(s.followers) * 2 + this.decorScore() * 1.5);
  }

  followers(): number {
    return Math.floor(this.s.followers);
  }

  /** The stream window is open somewhere. */
  appOpen(): boolean {
    return Object.values(this.g.state.desk.screens).some((w) => w.includes('stream'));
  }

  /** Streaming right now: live and the app is open and the PC is on. */
  active(): boolean {
    return this.s.live && this.appOpen() && this.g.state.flags.includes('booted');
  }

  incomePerSec(): number {
    return this.active() ? this.viewers() * CASH_PER_VIEWER * (1 + 0.03 * this.g.stat('vibe')) * priceScale(this.g.state) : 0;
  }

  setLive(on: boolean): void {
    this.s.live = on;
  }

  tick(dt: number): void {
    if (!this.active()) return;
    const s = this.s;
    const v = this.viewers();
    const income = this.incomePerSec() * dt;
    s.seconds += dt;
    s.earned += income;
    s.followers += v * FOLLOW_RATE * dt;
    this.g.addCash(num(income));
  }
}
