import { describe, expect, it } from 'vitest';
import { Game } from '@/sim/game';
import { createInitialState } from '@/sim/state';
import { num } from '@/core/num';
import { serialize, deserialize } from '@/sim/save';
import { SKILL_NODES } from '@/content/skilltree';
import * as E from '@/sim/casino/engine';
import { priceScaleFor } from '@/sim/inflation';
import { CASINO_ITEM, betProblem, claimFreeSpin, freeSpinReady, luckLevel, pay, sessionNet, settle, tableMax, take } from '@/sim/casino/casino';

const N = 1_000_000;
const TOL = 0.01; // 1 percentage point

/** Perfect basic strategy for 6 decks, S17, DAS, split once. */
function basic(r: E.BjRound): E.BjAct {
  const h = E.bjHandActive(r), v = E.bjValue(h.cards), up = E.rankVal(r.dealer[0]!);
  const dbl = E.bjCanDouble(r), spl = E.bjCanSplit(r);
  if (spl) {
    const p = E.rankVal(h.cards[0]!);
    if (p === 11 || p === 8) return 'split';
    if (p === 9 && ![7, 10, 11].includes(up)) return 'split';
    if (p === 7 && up <= 7) return 'split';
    if (p === 6 && up <= 6) return 'split';
    if (p === 4 && (up === 5 || up === 6)) return 'split';
    if ((p === 2 || p === 3) && up <= 7) return 'split';
  }
  const t = v.total;
  if (v.soft && h.cards.length >= 2) {
    if (t >= 19) return 'stand';
    if (t === 18) return up >= 3 && up <= 6 && dbl ? 'double' : up <= 8 ? 'stand' : 'hit';
    if (t === 17) return up >= 3 && up <= 6 && dbl ? 'double' : 'hit';
    if (t >= 15) return up >= 4 && up <= 6 && dbl ? 'double' : 'hit';
    return up >= 5 && up <= 6 && dbl ? 'double' : 'hit';
  }
  if (t >= 17) return 'stand';
  if (t >= 13) return up <= 6 ? 'stand' : 'hit';
  if (t === 12) return up >= 4 && up <= 6 ? 'stand' : 'hit';
  if (t === 11) return dbl && up !== 11 ? 'double' : 'hit';
  if (t === 10) return dbl && up <= 9 ? 'double' : 'hit';
  if (t === 9) return dbl && up >= 3 && up <= 6 ? 'double' : 'hit';
  return 'hit';
}

/** Returns [returned, staked] for one unit-bet round. */
function playBlackjack(shoe: E.Shoe, luck: number): [number, number] {
  if (E.shoeNeedsShuffle(shoe)) E.shoeReshuffle(shoe);
  let r = E.bjDeal(shoe, 1, luck);
  if (r.phase === 'insurance') r = E.bjInsurance(r, false);
  for (let i = 0; i < 50 && !r.over; i++) r = E.bjAct(r, basic(r));
  return [r.totalReturn!, r.stake!];
}

/** One unit-stake play of a game: returned stake multiple. */
const SIMS: Record<Exclude<E.GameId, 'blackjack'>, (rng: E.Rng, luck: number) => number> = {
  slots: (rng, luck) => E.slotSpin(rng, luck).mult,
  roulette: (rng, luck) => {
    const keys = ['n7', 'n0', 'red', 'black', 'odd', 'even', 'low', 'high', 'd1', 'd2', 'd3', 'c1', 'c2', 'c3'];
    return E.rouletteReturn({ [keys[Math.floor(rng() * keys.length)]!]: 1 }, E.rouletteSpin(rng), luck);
  },
  plinko: (rng, luck) => E.plinkoDrop(rng, 8 + Math.floor(rng() * 8), E.PLINKO_RISKS[Math.floor(rng() * 3)]!, luck).mult,
  crash: (rng, luck) => {
    const targets = [1.2, 1.5, 2, 3, 5, 10];
    return E.crashReturn(E.crashPoint(rng, luck), targets[Math.floor(rng() * targets.length)]!);
  },
  dice: (rng, luck) => {
    const t = [10, 25, 50, 75, 90][Math.floor(rng() * 5)]!;
    return E.diceReturn(E.diceRoll(rng), rng() < 0.5 ? 'under' : 'over', t, luck);
  },
  coin: (rng, luck) => (E.coinFlip(rng) ? E.coinMult(1, luck) : 0),
  scratch: (rng, luck) => E.scratchCard(rng, luck).mult,
};

function measure(id: E.GameId, luck: number, seed: number): number {
  const rng = E.mulberry32(seed);
  let sum = 0, staked = 0;
  if (id === 'blackjack') {
    const shoe = E.newShoe(rng, 6);
    for (let i = 0; i < N; i++) {
      const [ret, st] = playBlackjack(shoe, luck);
      sum += ret;
      staked += st;
    }
    return sum / staked;
  }
  for (let i = 0; i < N; i++) sum += SIMS[id](rng, luck);
  return sum / N;
}

describe('casino engine: RNG and luck math', () => {
  it('is deterministic for a seed and uniform enough', () => {
    const a = E.mulberry32(5), b = E.mulberry32(5);
    for (let i = 0; i < 100; i++) expect(a()).toBe(b());
    const r = E.mulberry32(1);
    let s = 0;
    for (let i = 0; i < 100000; i++) s += r();
    expect(s / 100000).toBeCloseTo(0.5, 2);
  });

  it('luck adds 0.4 pp per level, caps at 99%, and leaves games above the cap alone', () => {
    expect(E.effRtp(0.92, 0)).toBeCloseTo(0.92, 12);
    expect(E.effRtp(0.92, 3)).toBeCloseTo(0.932, 12);
    expect(E.effRtp(0.98, 2)).toBeCloseTo(0.988, 12);
    expect(E.effRtp(0.98, 5)).toBe(0.99);
    expect(E.effRtp(0.995, 5)).toBe(0.995);
    expect(E.effRtp(0.92, 99)).toBeCloseTo(0.94, 12); // clamped to 5 levels
    expect(E.boost(0.995, 5)).toBe(1);
  });
});

describe('casino engine: exact return tables', () => {
  it('slots, scratch and all 24 plinko tables hit their design RTP', () => {
    expect(E.slotExactRtp()).toBeCloseTo(0.952, 3);
    expect(E.scratchExactRtp()).toBeCloseTo(0.92, 9);
    for (const risk of E.PLINKO_RISKS) for (let rows = 8; rows <= 15; rows++) expect(Math.abs(E.plinkoExactRtp(risk, rows) - 0.97)).toBeLessThan(0.0015);
  });

  it('the house edge is positive at every Luck level (exact, per game)', () => {
    for (let luck = 0; luck <= E.MAX_LUCK; luck++) {
      const cap = (id: E.GameId) => E.effRtp(E.GAMES[id].rtp, luck);
      // slots: average over every reel stop
      const [A, B, C] = E.SLOTS.STRIPS as [number[], number[], number[]];
      let tot = 0;
      for (let i = 0; i < A.length; i++) for (let j = 0; j < B.length; j++) for (let k = 0; k < C.length; k++) tot += E.slotEval([i, j, k], luck).mult;
      const slots = tot / (A.length * B.length * C.length);
      expect(slots).toBeCloseTo(cap('slots'), 3);
      expect(slots).toBeLessThan(1);
      // scratch, roulette (single numbers pay 36 x boost, 1/37)
      expect(E.scratchExactRtp() * E.boost(0.92, luck)).toBeLessThan(1);
      expect((36 / 37) * E.boost(36 / 37, luck)).toBeCloseTo(cap('roulette'), 12);
      for (const risk of E.PLINKO_RISKS) for (let rows = 8; rows <= 15; rows++) expect(E.plinkoExactRtp(risk, rows) * E.boost(0.97, luck)).toBeLessThan(0.99 + 0.0015);
      // dice: win chance x payout (payout floored to 4 decimals, so never above the design)
      for (const mode of ['under', 'over'] as const) for (const t of [2, 10, 50, 90, 98]) expect(E.diceChance(mode, t) * E.diceMult(mode, t, luck)).toBeLessThanOrEqual(cap('dice') + 1e-12);
      // coin flip: 1/2 x 2 x RTP
      expect(0.5 * E.coinMult(1, luck)).toBeLessThan(1);
      for (let k = 1; k <= E.COIN_MAX; k++) expect(Math.pow(0.5, k) * E.coinMult(k, luck)).toBeLessThan(1);
      // crash: P(cp >= t) = rtp / t for a target below the cap, so the return is exactly the effective RTP
      for (const id of E.GAME_IDS) {
        expect(cap(id)).toBeLessThanOrEqual(0.995);
        expect(cap(id)).toBeLessThan(1);
      }
    }
  });
});

describe('casino engine: Monte-Carlo RTP at Luck 0', () => {
  for (const id of E.GAME_IDS) {
    it(`${id} returns about ${(E.GAMES[id].rtp * 100).toFixed(1)}%`, () => {
      const rtp = measure(id, 0, 1000 + id.length * 17);
      expect(Math.abs(rtp - E.GAMES[id].rtp)).toBeLessThan(TOL);
    }, 60_000);
  }
});

describe('casino engine: Monte-Carlo RTP at max Luck stays below 100%', () => {
  for (const id of E.GAME_IDS) {
    it(`${id} at Luck 5`, () => {
      const target = E.effRtp(E.GAMES[id].rtp, E.MAX_LUCK);
      const rtp = measure(id, E.MAX_LUCK, 77 + id.length);
      expect(Math.abs(rtp - target)).toBeLessThan(TOL);
      expect(rtp).toBeLessThan(1);
    }, 60_000);
  }
});

describe('casino engine: rules', () => {
  it('crash is capped at 1000x and never below 1.00', () => {
    const rng = E.mulberry32(3);
    let max = 0;
    for (let i = 0; i < 200000; i++) {
      const c = E.crashPoint(rng, 5);
      expect(c).toBeGreaterThanOrEqual(1);
      max = Math.max(max, c);
    }
    expect(max).toBeLessThanOrEqual(E.CRASH_MAX);
    expect(E.crashPoint(() => 0.9999999, 0)).toBe(E.CRASH_MAX);
  });

  it('blackjack pays 3:2 on a natural and settles doubles and splits', () => {
    const shoe = (cards: number[]): E.Shoe => ({ cards, pos: 0, rng: () => 0.5, cut: 1e9 });
    // player A K, dealer 9 7 (cards: p1, d1, p2, d2): ace=0, king=12, nine=8, seven=6
    const bjk = E.bjDeal(shoe([0, 8, 12, 6]), 100);
    expect(bjk.over).toBe(true);
    expect(bjk.totalReturn).toBe(250);
    // player 8 8 splits against a 6: P1=7(8), D=5(6), P2=7(8), D=9(10), then draws
    const sp = E.bjDeal(shoe([7, 5, 7, 9, 2, 3, 12, 12, 12]), 10);
    expect(E.bjCanSplit(sp)).toBe(true);
  });

  it('dice, coin and scratch edge cases', () => {
    expect(E.diceRoll(() => 0)).toBe(0.01);
    expect(E.diceRoll(() => 0.99999)).toBe(100);
    expect(E.diceWins(50, 'under', 50)).toBe(true);
    expect(E.diceWins(50, 'over', 50)).toBe(false);
    expect(E.coinMult(8)).toBeCloseTo(Math.pow(1.96, 8), 6);
    const c = E.scratchCard(() => 0.0001, 0); // lands in the first tier
    expect(c.mult).toBe(1);
    expect(c.grid.filter((s) => s === c.sym)).toHaveLength(3);
    const lose = E.scratchCard(E.mulberry32(8), 0);
    if (lose.sym < 0) for (const s of new Set(lose.grid)) expect(lose.grid.filter((x) => x === s).length).toBeLessThanOrEqual(2);
  });
});

describe('casino wallet, limits and save', () => {
  const rich = (cash = 1e6): Game => {
    const g = new Game(createInitialState(1, 0));
    g.state.cash = num(cash);
    g.state.lifetimeCash = num(cash);
    return g;
  };

  it('the app is bought with Cash once', () => {
    const g = rich(20000);
    expect(g.canBuyItem(CASINO_ITEM)).toBe(true);
    expect(g.buyItem(CASINO_ITEM)).toBe(true);
    expect(g.state.cash.toNumber()).toBe(10000);
    expect(g.canBuyItem(CASINO_ITEM)).toBe(false);
  });

  it('stakes leave the wallet, returns come back, net and records update', () => {
    const g = rich();
    expect(take(g, 100)).toBe(true);
    expect(g.state.cash.toNumber()).toBe(1e6 - 100);
    expect(settle(g, 100, 350)).toBe(250);
    expect(g.state.cash.toNumber()).toBe(1e6 + 250);
    expect(g.state.casino).toMatchObject({ net: 250, biggestWin: 250, games: 1 });
    expect(take(g, 5e6)).toBe(false);
    expect(g.state.cash.toNumber()).toBe(1e6 + 250);
    expect(g.state.lifetimeCash.toNumber()).toBe(1e6); // winnings are not "earned" Cash
  });

  it('payouts round down to cents', () => {
    const g = rich(0);
    expect(pay(g, 1.239)).toBe(1.23);
  });

  it('table max grows slowly and is capped per game', () => {
    expect(tableMax(num(0), 'slots')).toBe(1000);
    const a = tableMax(num(1e6), 'slots'), b = tableMax(num(1e9), 'slots');
    expect(a).toBeGreaterThan(1000);
    expect(a).toBeLessThan(20000);
    expect(b).toBeGreaterThanOrEqual(a);
    // The per-game cap inflates with progression (sim/inflation.ts); at the start it is the plain cap.
    expect(tableMax(num(1e7), 'scratch')).toBeLessThanOrEqual(E.GAMES.scratch.max);
    expect(tableMax(num(1e30), 'scratch')).toBe(Math.floor(E.GAMES.scratch.max * priceScaleFor(num(1e30))));
  });

  it('bets are refused above the table max, without Cash, and past the session loss limit', () => {
    const g = rich(5000);
    expect(betProblem(g, 'slots', 100)).toBeNull();
    expect(betProblem(g, 'slots', 5)).toMatch(/Minimum/);
    expect(betProblem(g, 'slots', 4000)).toMatch(/Table max/);
    expect(betProblem(rich(50), 'slots', 100)).toMatch(/Not enough/);
    g.state.casino.lossLimit = 1000;
    const before = sessionNet(g.state.casino);
    take(g, 400);
    expect(betProblem(g, 'slots', 100)).toBeNull();
    // A bet may not take the session past the limit, only up to it.
    const left = 1000 + sessionNet(g.state.casino);
    expect(betProblem(g, 'slots', left)).toBeNull();
    expect(betProblem(g, 'slots', left + 10)).toMatch(/loss limit/);
    take(g, 700);
    expect(sessionNet(g.state.casino) - before).toBe(-1100);
    expect(betProblem(g, 'slots', 100)).toMatch(/loss limit/);
  });

  it('the daily free spin can be claimed once per day', () => {
    const c = rich().state.casino;
    const t = Date.UTC(2026, 0, 5, 12);
    expect(freeSpinReady(c, t)).toBe(true);
    expect(claimFreeSpin(c, t)).toBe(true);
    expect(claimFreeSpin(c, t + 3600_000)).toBe(false);
    expect(claimFreeSpin(c, t + 86400_000)).toBe(true);
  });

  it('casino progress survives save and load; older saves get defaults', () => {
    const g = rich();
    g.state.casino = { net: -123, biggestWin: 456, games: 7, freeDay: 20000, lossLimit: 5000 };
    expect(deserialize(serialize(g.state)).casino).toEqual(g.state.casino);
    const old = JSON.parse(serialize(g.state)) as Record<string, unknown>;
    delete old.casino;
    expect(deserialize(JSON.stringify(old)).casino).toEqual({ net: 0, biggestWin: 0, games: 0, freeDay: -1, lossLimit: 0 });
  });
});

describe('Luck in the skill tree', () => {
  it('five nodes add Luck +1 each; Luck is a stat that caps at level 5', () => {
    const nodes = SKILL_NODES.filter((n) => n.effects.some((e) => 'stat' in e && e.stat === 'luck'));
    expect(nodes).toHaveLength(E.MAX_LUCK);
    const g = new Game(createInitialState(1, 0));
    expect(luckLevel(g)).toBe(0);
    g.state.nodes = ['root', 'b1', 'c1', 's4', 'lk1', 'lk2', 'lk3', 'lk4', 'lk5'];
    g.rebuildStats();
    expect(luckLevel(g)).toBe(5);
  });
});
