import { num, formatCash, type Num } from '@/core/num';
import type { Rng } from '@/core/rng';
import type { Game } from '../game';

/**
 * Random events and rent. Rare, short, always skippable (they time out on
 * their own) and none of them touches progress: cash is the only thing the
 * landlord can take, capped at 10% of the wallet.
 */
export interface EventsState {
  /** Game time of the next random event (0 = not scheduled yet). */
  next: number;
  /** Breaker flips still needed (0 = power is fine) and when it fixes itself. */
  outage: number;
  outageEnds: number;
  /** Infected files left to clean (0 = clean) and when it clears by itself. */
  virus: number;
  virusEnds: number;
  /** Neighbour annoyance: grows with mayhem, decays with time. */
  noise: number;
  complaintReady: number;
  /** Game time the next rent notice is issued; the amount ('' = none due) and its deadline. */
  rentAt: number;
  rentDue: string;
  rentDeadline: number;
  rentWarned: number;
  rentsPaid: number;
}

export const createEvents = (): EventsState => ({
  next: 0, outage: 0, outageEnds: 0, virus: 0, virusEnds: 0, noise: 0, complaintReady: 0,
  rentAt: 0, rentDue: '', rentDeadline: 0, rentWarned: 0, rentsPaid: 0,
});

export const OUTAGE_CLICKS = 5;
export const VIRUS_CLICKS = 4;
const OUTAGE_TTL = 90;
const VIRUS_TTL = 120;
/** Seconds between random events: [min, max]. */
const GAP: [number, number] = [600, 1200];
const FIRST_EVENT = 480;
const NOISE_LIMIT = 6;
const COMPLAINT_COOLDOWN = 300;
export const RENT_PERIOD = 1500;
export const RENT_WINDOW = 180;
export const RENT_RATE = 0.05;
/** Under this much cash the landlord lets it slide. */
export const RENT_MIN_CASH = 40;
/** Most the landlord can take when rent is ignored, as a share of the wallet. */
export const RENT_LATE_CAP = 0.1;

export class RandomEvents {
  constructor(private readonly g: Game, private readonly rng: Rng) {
    // Transient events never survive a reload (no stuck dark screens).
    const s = this.s;
    s.outage = s.virus = 0;
    g.bus.on('chaos', (e) => this.addNoise(e.points / 10));
    g.bus.on('world', (e) => {
      if (e.kind === 'yeet') this.addNoise(1);
      if (e.kind === 'windowBroken') this.addNoise(NOISE_LIMIT);
    });
  }

  private get s(): EventsState {
    return this.g.state.extras.events;
  }

  /** Screens are dimmed. */
  outage(): boolean {
    return this.s.outage > 0;
  }

  virus(): boolean {
    return this.s.virus > 0;
  }

  /** Seconds left to pay, or null when no rent is due. */
  rentLeft(): number | null {
    return this.s.rentDue ? Math.max(0, this.s.rentDeadline - this.g.state.time) : null;
  }

  rentAmount(): Num {
    return num(this.s.rentDue || 0);
  }

  addNoise(n: number): void {
    this.s.noise += n;
  }

  /* ---- player actions ---- */

  /** One click of the breaker minigame. */
  fixOutage(): boolean {
    const s = this.s;
    if (s.outage <= 0) return false;
    if (--s.outage === 0) {
      this.g.bus.emit('notify', { text: '💡 Power is back! Nice flipping.', tone: 'good' });
      this.g.courier.addPoints(1);
    }
    return true;
  }

  /** One click of the antivirus minigame. */
  cleanVirus(): boolean {
    const s = this.s;
    if (s.virus <= 0) return false;
    if (--s.virus === 0) {
      this.g.bus.emit('notify', { text: '🛡️ Virus cleaned. Never open "free_cash.exe" again.', tone: 'good' });
      this.g.courier.addPoints(1);
    }
    return true;
  }

  payRent(): boolean {
    const s = this.s;
    if (!s.rentDue) return false;
    const amount = this.rentAmount();
    if (this.g.state.cash.lt(amount)) return false;
    this.g.state.cash = this.g.state.cash.sub(amount);
    s.rentDue = '';
    s.rentsPaid++;
    this.g.bus.emit('notify', { text: `🏠 Rent paid (${formatCash(amount)}). The landlord is pleased.`, tone: 'good' });
    return true;
  }

  /* ---- sim ---- */

  tick(dt: number): void {
    const s = this.s;
    const t = this.g.state.time;
    if (!this.g.state.flags.includes('booted')) return;
    s.noise = Math.max(0, s.noise - dt * 0.05);
    if (s.outage > 0 && t >= s.outageEnds) {
      s.outage = 0;
      this.g.bus.emit('notify', { text: '💡 The power came back on its own.', tone: 'info' });
    }
    if (s.virus > 0 && t >= s.virusEnds) {
      s.virus = 0;
      this.g.bus.emit('notify', { text: '🛡️ The virus got bored and left.', tone: 'info' });
    }
    this.tickRent(t);
    if (s.noise >= NOISE_LIMIT && t >= s.complaintReady) this.complain(t);
    if (!s.next) s.next = t + FIRST_EVENT;
    if (t >= s.next && !s.outage && !s.virus && !s.rentDue) {
      s.next = t + this.rng.range(...GAP);
      if (this.rng.chance(0.5)) this.startOutage(t);
      else this.startVirus(t);
    }
  }

  private startOutage(t: number): void {
    this.s.outage = OUTAGE_CLICKS;
    this.s.outageEnds = t + OUTAGE_TTL;
    this.g.bus.emit('notify', { text: '⚡ Power outage! Click the breaker on your screen to fix it (or wait it out).', tone: 'warn' });
  }

  private startVirus(t: number): void {
    this.s.virus = VIRUS_CLICKS;
    this.s.virusEnds = t + VIRUS_TTL;
    this.g.bus.emit('notify', { text: '🦠 Computer virus! Click the infected files to clean them (or ignore it, it is harmless).', tone: 'warn' });
  }

  private complain(t: number): void {
    this.s.noise = 0;
    this.s.complaintReady = t + COMPLAINT_COOLDOWN;
    this.g.state.counters.complaints = (this.g.state.counters.complaints ?? 0) + 1;
    this.g.bus.emit('notify', { text: '🗣️ The neighbour is banging on the wall: "KEEP IT DOWN!"', tone: 'warn' });
  }

  private tickRent(t: number): void {
    const s = this.s;
    if (!s.rentAt) s.rentAt = t + RENT_PERIOD;
    if (!s.rentDue) {
      if (t < s.rentAt) return;
      s.rentAt = t + RENT_PERIOD;
      const cash = this.g.state.cash;
      if (cash.lt(RENT_MIN_CASH)) return;
      s.rentDue = cash.mul(RENT_RATE).floor().toString();
      s.rentDeadline = t + RENT_WINDOW;
      s.rentWarned = 0;
      this.g.bus.emit('notify', { text: `🏠 Landlord: rent is due! ${formatCash(s.rentDue)} within ${RENT_WINDOW / 60} minutes. Pay it on the screen.`, tone: 'warn' });
      return;
    }
    const left = s.rentDeadline - t;
    if (left <= 60 && s.rentWarned < 1) {
      s.rentWarned = 1;
      this.g.bus.emit('notify', { text: `🏠 Landlord: 1 minute left to pay ${formatCash(s.rentDue)}!`, tone: 'warn' });
    } else if (left <= 20 && s.rentWarned < 2) {
      s.rentWarned = 2;
      this.g.bus.emit('notify', { text: '🏠 Landlord: 20 seconds. Pay up or I take it myself!', tone: 'warn' });
    }
    if (left > 0) return;
    const owed = this.rentAmount();
    const cap = this.g.state.cash.mul(RENT_LATE_CAP);
    const taken = owed.gt(cap) ? cap.floor() : owed;
    this.g.state.cash = this.g.state.cash.sub(taken);
    s.rentDue = '';
    this.g.bus.emit('notify', { text: `🏠 The landlord let himself in and took ${formatCash(taken)} (at most 10% of your wallet).`, tone: 'warn' });
  }
}
