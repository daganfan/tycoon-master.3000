/**
 * Casino engine: pure, seeded and injectable. Game currency only.
 *
 * LUCK (0..5): each level adds +0.4 percentage points of RTP, capped at 99%; a game whose
 * base RTP is already above the cap is left unchanged. The boost scales PAYOUTS (or the
 * payout formula), never a single outcome, and win probabilities are untouched, so the
 * house edge stays positive at every level.
 */
export type Rng = () => number;

export const CAP = 0.99;
export const LUCK_STEP = 0.004;
export const MAX_LUCK = 5;

export function mulberry32(seed: number): Rng {
  let a = seed | 0;
  return () => {
    a = (a + 0x6d2b79f5) | 0;
    let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

export const clampLuck = (l: number): number => Math.max(0, Math.min(MAX_LUCK, Math.round(+l || 0)));
export const effRtp = (base: number, luck: number): number => (base >= CAP ? base : Math.min(CAP, base + LUCK_STEP * clampLuck(luck)));
export const boost = (base: number, luck: number): number => effRtp(base, luck) / base;
const pick = (rng: Rng, n: number): number => Math.floor(rng() * n);

export function shuffle<T>(a: T[], rng: Rng): T[] {
  for (let i = a.length - 1; i > 0; i--) {
    const j = pick(rng, i + 1);
    [a[i], a[j]] = [a[j]!, a[i]!];
  }
  return a;
}

export type GameId = 'slots' | 'roulette' | 'blackjack' | 'plinko' | 'crash' | 'dice' | 'coin' | 'scratch';
export const GAMES: Record<GameId, { name: string; icon: string; rtp: number; max: number }> = {
  slots: { name: 'Slots', icon: '🎰', rtp: 0.952, max: 50000 },
  roulette: { name: 'Roulette', icon: '🎡', rtp: 36 / 37, max: 50000 },
  blackjack: { name: 'Blackjack', icon: '🃏', rtp: 0.995, max: 50000 },
  plinko: { name: 'Plinko', icon: '🔻', rtp: 0.97, max: 25000 },
  crash: { name: 'Crash', icon: '🚀', rtp: 0.97, max: 50000 },
  dice: { name: 'Dice', icon: '🎲', rtp: 0.98, max: 50000 },
  coin: { name: 'Coin Flip', icon: '🪙', rtp: 0.98, max: 25000 },
  scratch: { name: 'Scratch Card', icon: '🎟️', rtp: 0.92, max: 10000 },
};
export const GAME_IDS = Object.keys(GAMES) as GameId[];

/* ---------- slots: 3 reels x 3 rows, 5 paylines, 5 symbols + wild ---------- */
export const SLOTS = {
  SYMS: ['🍒', '▬', '🪙', '🦆', '7️⃣', '⭐'],
  STRIPS: [
    [0, 0, 4, 5, 1, 0, 0, 0, 4, 1, 2, 3, 0, 1, 2, 2, 3, 3, 3, 0, 0, 2, 1, 1],
    [4, 0, 0, 2, 3, 1, 3, 1, 3, 2, 2, 0, 2, 5, 5, 0, 0, 3, 0, 1, 0, 0, 0, 0],
    [3, 2, 2, 0, 0, 0, 5, 0, 0, 1, 4, 0, 4, 0, 0, 3, 0, 1, 3, 0, 0, 0, 1, 1],
  ],
  /** Three of a kind, x line bet (cherry, bar, coin, duck, seven). */
  PAY: [3, 8, 12, 25, 100],
  WILD3: 50,
  CHERRY2: 1,
  /** Row index per reel: top, middle, bottom, two diagonals. */
  LINES: [[0, 0, 0], [1, 1, 1], [2, 2, 2], [0, 1, 2], [2, 1, 0]],
};

export interface SlotWin { line: number; pay: number; sym: number }
export interface SlotResult { stops: number[]; grid: number[][]; wins: SlotWin[]; mult: number }

function slotLine(a: number, b: number, c: number): { pay: number; sym: number } | null {
  const s = [a, b, c];
  const t = s.find((x) => x !== 5);
  if (t === undefined) return { pay: SLOTS.WILD3, sym: 5 };
  if (s.every((x) => x === t || x === 5)) return { pay: SLOTS.PAY[t]!, sym: t };
  if ((a === 0 || a === 5) && (b === 0 || b === 5)) return { pay: SLOTS.CHERRY2, sym: 0 };
  return null;
}

/** `luck` undefined = the raw design table (used for the exact-RTP check). */
export function slotEval(stops: number[], luck?: number): SlotResult {
  const grid = stops.map((p, r) => {
    const S = SLOTS.STRIPS[r]!;
    return [0, 1, 2].map((row) => S[(p + row - 1 + S.length) % S.length]!);
  });
  const wins: SlotWin[] = [];
  let total = 0;
  SLOTS.LINES.forEach((ln, i) => {
    const w = slotLine(grid[0]![ln[0]!]!, grid[1]![ln[1]!]!, grid[2]![ln[2]!]!);
    if (w) {
      wins.push({ line: i, ...w });
      total += w.pay;
    }
  });
  return { stops, grid, wins, mult: (total / SLOTS.LINES.length) * (luck === undefined ? 1 : boost(GAMES.slots.rtp, luck)) };
}
export const slotSpin = (rng: Rng, luck = 0): SlotResult => slotEval(SLOTS.STRIPS.map((s) => pick(rng, s.length)), luck);
export function slotExactRtp(): number {
  const [A, B, C] = SLOTS.STRIPS as [number[], number[], number[]];
  let tot = 0;
  for (let i = 0; i < A.length; i++) for (let j = 0; j < B.length; j++) for (let k = 0; k < C.length; k++) tot += slotEval([i, j, k]).mult;
  return tot / (A.length * B.length * C.length);
}

/* ---------- roulette: European single zero ---------- */
const RED = new Set([1, 3, 5, 7, 9, 12, 14, 16, 18, 19, 21, 23, 25, 27, 30, 32, 34, 36]);
export const WHEEL = [0, 32, 15, 19, 4, 21, 2, 25, 17, 34, 6, 27, 13, 36, 11, 30, 8, 23, 10, 5, 24, 16, 33, 1, 20, 14, 31, 9, 22, 18, 29, 7, 28, 12, 35, 3, 26];
export const rouletteColor = (n: number): 'green' | 'red' | 'black' => (n === 0 ? 'green' : RED.has(n) ? 'red' : 'black');
const ROUL_TESTS: Record<string, (n: number) => boolean> = {
  red: (n) => n > 0 && RED.has(n), black: (n) => n > 0 && !RED.has(n),
  odd: (n) => n > 0 && n % 2 === 1, even: (n) => n > 0 && n % 2 === 0,
  low: (n) => n >= 1 && n <= 18, high: (n) => n >= 19,
  d1: (n) => n >= 1 && n <= 12, d2: (n) => n >= 13 && n <= 24, d3: (n) => n >= 25,
  c1: (n) => n > 0 && n % 3 === 1, c2: (n) => n > 0 && n % 3 === 2, c3: (n) => n > 0 && n % 3 === 0,
};
/** Total return multiple (stake included) of one spot: 36 straight, 3 dozen/column, 2 even money. */
export function rouletteSpot(key: string): { mult: number; win: (n: number) => boolean } {
  if (key[0] === 'n') {
    const v = +key.slice(1);
    return { mult: 36, win: (n) => n === v };
  }
  return { mult: /^[dc]/.test(key) ? 3 : 2, win: ROUL_TESTS[key]! };
}
export const rouletteSpin = (rng: Rng): number => pick(rng, 37);
export function rouletteReturn(bets: Record<string, number>, n: number, luck = 0): number {
  const f = boost(GAMES.roulette.rtp, luck);
  let ret = 0;
  for (const key in bets) {
    const s = rouletteSpot(key);
    if (s.win(n)) ret += bets[key]! * s.mult * f;
  }
  return ret;
}

/* ---------- blackjack: 6 decks, dealer stands on all 17, 3:2, DAS, split once ---------- */
export const rankVal = (c: number): number => { const r = c % 13; return r === 0 ? 11 : r >= 9 ? 10 : r + 1; };
export function bjValue(cards: number[]): { total: number; soft: boolean } {
  let t = 0, aces = 0;
  for (const c of cards) { t += rankVal(c); if (c % 13 === 0) aces++; }
  while (t > 21 && aces) { t -= 10; aces--; }
  return { total: t, soft: aces > 0 };
}
export const isBJ = (cards: number[]): boolean => cards.length === 2 && bjValue(cards).total === 21;

export interface Shoe { cards: number[]; pos: number; rng: Rng; cut: number }
export function newShoe(rng: Rng, decks = 6): Shoe {
  const cards: number[] = [];
  for (let i = 0; i < decks; i++) for (let c = 0; c < 52; c++) cards.push(c);
  shuffle(cards, rng);
  return { cards, pos: 0, rng, cut: Math.floor(cards.length * 0.75) };
}
export function shoeDraw(shoe: Shoe): number {
  if (shoe.pos >= shoe.cards.length) { shuffle(shoe.cards, shoe.rng); shoe.pos = 0; }
  return shoe.cards[shoe.pos++]!;
}
export const shoeNeedsShuffle = (s: Shoe): boolean => s.pos >= s.cut;
export function shoeReshuffle(s: Shoe): void { shuffle(s.cards, s.rng); s.pos = 0; }

export interface BjHand { cards: number[]; bet: number; done: boolean; doubled: boolean; split: boolean; aces?: boolean; waiting?: boolean; result?: string; ret?: number }
export interface BjRound {
  shoe: Shoe; luck: number; hands: BjHand[]; active: number; dealer: number[];
  phase: 'player' | 'insurance' | 'done'; insurance: number; over: boolean;
  insRet?: number; dealerTotal?: number; stake?: number; totalReturn?: number;
}

export function bjDeal(shoe: Shoe, bet: number, luck = 0): BjRound {
  const hand: BjHand = { cards: [], bet, done: false, doubled: false, split: false };
  const r: BjRound = { shoe, luck, hands: [hand], active: 0, dealer: [], phase: 'player', insurance: 0, over: false };
  hand.cards.push(shoeDraw(shoe)); r.dealer.push(shoeDraw(shoe));
  hand.cards.push(shoeDraw(shoe)); r.dealer.push(shoeDraw(shoe));
  if (r.dealer[0]! % 13 === 0) { r.phase = 'insurance'; return r; }
  return bjPeek(r);
}
function bjPeek(r: BjRound): BjRound {
  if (isBJ(r.dealer) || isBJ(r.hands[0]!.cards)) { r.hands[0]!.done = true; return bjFinish(r); }
  r.phase = 'player';
  return r;
}
export function bjInsurance(r: BjRound, take: boolean): BjRound {
  if (r.phase !== 'insurance') return r;
  if (take) r.insurance = r.hands[0]!.bet / 2;
  return bjPeek(r);
}
export const bjHandActive = (r: BjRound): BjHand => r.hands[r.active]!;
export function bjCanDouble(r: BjRound): boolean {
  const h = bjHandActive(r);
  return r.phase === 'player' && !h.done && h.cards.length === 2 && !h.aces;
}
export function bjCanSplit(r: BjRound): boolean {
  const h = bjHandActive(r);
  return r.phase === 'player' && r.hands.length === 1 && !h.done && h.cards.length === 2 && rankVal(h.cards[0]!) === rankVal(h.cards[1]!);
}
export type BjAct = 'hit' | 'stand' | 'double' | 'split';
export function bjAct(r: BjRound, act: BjAct): BjRound {
  const h = bjHandActive(r);
  if (r.phase !== 'player' || h.done) return r;
  if (act === 'hit') {
    h.cards.push(shoeDraw(r.shoe));
    if (bjValue(h.cards).total >= 21) h.done = true;
  } else if (act === 'stand') {
    h.done = true;
  } else if (act === 'double' && bjCanDouble(r)) {
    h.bet *= 2; h.doubled = true; h.cards.push(shoeDraw(r.shoe)); h.done = true;
  } else if (act === 'split' && bjCanSplit(r)) {
    const aces = h.cards[0]! % 13 === 0;
    const second = h.cards.pop()!;
    h.split = true; h.aces = aces; h.cards.push(shoeDraw(r.shoe));
    r.hands.push({ cards: [second], bet: h.bet, done: false, doubled: false, split: true, aces, waiting: true });
    if (aces || bjValue(h.cards).total === 21) h.done = true;
  }
  return bjAdvance(r);
}
function bjAdvance(r: BjRound): BjRound {
  while (r.active < r.hands.length) {
    const h = r.hands[r.active]!;
    if (h.waiting) {
      h.waiting = false;
      h.cards.push(shoeDraw(r.shoe));
      if (h.aces || bjValue(h.cards).total === 21) h.done = true;
    }
    if (!h.done) return r;
    r.active++;
  }
  r.active = r.hands.length - 1;
  return bjFinish(r);
}
function bjFinish(r: BjRound): BjRound {
  const dBJ = isBJ(r.dealer);
  const f = boost(GAMES.blackjack.rtp, r.luck);
  if (r.hands.some((h) => bjValue(h.cards).total <= 21 && (h.split || !isBJ(h.cards)))) {
    while (bjValue(r.dealer).total < 17) r.dealer.push(shoeDraw(r.shoe));
  }
  const dT = bjValue(r.dealer).total;
  let total = 0, stake = r.insurance;
  for (const h of r.hands) {
    const t = bjValue(h.cards).total;
    let ret = 0, res: string;
    stake += h.bet;
    if (!h.split && isBJ(h.cards)) { if (dBJ) { ret = h.bet; res = 'push'; } else { ret = h.bet * 2.5; res = 'blackjack'; } }
    else if (t > 21) res = 'bust';
    else if (dBJ) res = 'lose';
    else if (dT > 21 || t > dT) { ret = h.bet * 2; res = 'win'; }
    else if (t === dT) { ret = h.bet; res = 'push'; }
    else res = 'lose';
    if (ret > h.bet) ret = h.bet + (ret - h.bet) * f;
    h.result = res; h.ret = ret; total += ret;
  }
  r.insRet = dBJ && r.insurance ? r.insurance * 3 : 0;
  total += r.insRet;
  r.dealerTotal = dT; r.stake = stake; r.totalReturn = total; r.phase = 'done'; r.over = true;
  return r;
}

/* ---------- plinko: 8..15 rows (9..16 slots), published multiplier tables ---------- */
export type PlinkoRisk = 'low' | 'med' | 'high';
export const PLINKO_RISKS: PlinkoRisk[] = ['low', 'med', 'high'];
export const PLINKO_TABLES: Record<PlinkoRisk, Record<number, number[]>> = {
  low: { 8: [7.46, 3.72, 1.54, 0.55, 0.37, 0.55, 1.54, 3.72, 7.46], 9: [8.37, 4.54, 2.12, 0.83, 0.42, 0.42, 0.83, 2.12, 4.54, 8.37], 10: [9.24, 5.35, 2.74, 1.23, 0.53, 0.41, 0.53, 1.23, 2.74, 5.35, 9.24], 11: [10.1, 6.17, 3.41, 1.67, 0.74, 0.45, 0.45, 0.74, 1.67, 3.41, 6.17, 10.1], 12: [11, 6.98, 4.1, 2.17, 1.03, 0.55, 0.43, 0.55, 1.03, 2.17, 4.1, 6.98, 11], 13: [11.8, 7.8, 4.81, 2.72, 1.4, 0.7, 0.47, 0.47, 0.7, 1.4, 2.72, 4.81, 7.8, 11.8], 14: [12.6, 8.6, 5.53, 3.3, 1.81, 0.94, 0.53, 0.48, 0.53, 0.94, 1.81, 3.3, 5.53, 8.6, 12.6], 15: [13.4, 9.4, 6.26, 3.91, 2.26, 1.22, 0.68, 0.49, 0.49, 0.68, 1.22, 2.26, 3.91, 6.26, 9.4, 13.4] },
  med: { 8: [14, 5.65, 1.64, 0.27, 0.11, 0.27, 1.64, 5.65, 14], 9: [16.6, 7.5, 2.64, 0.63, 0.13, 0.13, 0.63, 2.64, 7.5, 16.6], 10: [19.3, 9.5, 3.87, 1.16, 0.25, 0.13, 0.25, 1.16, 3.87, 9.5, 19.3], 11: [22, 11.7, 5.3, 1.91, 0.49, 0.16, 0.16, 0.49, 1.91, 5.3, 11.7, 22], 12: [24.9, 14, 6.91, 2.85, 0.9, 0.24, 0.16, 0.24, 0.9, 2.85, 6.91, 14, 24.9], 13: [27.8, 16.4, 8.69, 3.99, 1.47, 0.43, 0.18, 0.18, 0.43, 1.47, 3.99, 8.69, 16.4, 27.8], 14: [30.8, 18.9, 10.6, 5.29, 2.22, 0.74, 0.25, 0.18, 0.25, 0.74, 2.22, 5.29, 10.6, 18.9, 30.8], 15: [33.8, 21.5, 12.7, 6.75, 3.13, 1.2, 0.38, 0.21, 0.21, 0.38, 1.2, 3.13, 6.75, 12.7, 21.5, 33.8] },
  high: { 8: [23.7, 7.09, 1.21, 0.1, 0.12, 0.1, 1.21, 7.09, 23.7], 9: [29.8, 10.4, 2.56, 0.33, 0.04, 0.04, 0.33, 2.56, 10.4, 29.8], 10: [36.5, 14.3, 4.27, 0.76, 0.1, 0.1, 0.1, 0.76, 4.27, 14.3, 36.5], 11: [44, 19, 6.6, 1.61, 0.2, 0.1, 0.1, 0.2, 1.61, 6.6, 19, 44], 12: [52.1, 24.2, 9.53, 2.85, 0.53, 0.1, 0.1, 0.1, 0.53, 2.85, 9.53, 24.2, 52.1], 13: [60.8, 30.2, 13, 4.58, 1.16, 0.19, 0.07, 0.07, 0.19, 1.16, 4.58, 13, 30.2, 60.8], 14: [70.1, 36.7, 17.1, 6.73, 2.06, 0.41, 0.1, 0.1, 0.1, 0.41, 2.06, 6.73, 17.1, 36.7, 70.1], 15: [80.1, 43.9, 21.8, 9.44, 3.33, 0.86, 0.16, 0.1, 0.1, 0.16, 0.86, 3.33, 9.44, 21.8, 43.9, 80.1] },
};
export const plinkoTable = (risk: PlinkoRisk, rows: number, luck = 0): number[] => {
  const f = boost(GAMES.plinko.rtp, luck);
  return PLINKO_TABLES[risk][rows]!.map((m) => m * f);
};
export function plinkoDrop(rng: Rng, rows: number, risk: PlinkoRisk, luck = 0): { path: number[]; slot: number; mult: number } {
  const path: number[] = [];
  let slot = 0;
  for (let i = 0; i < rows; i++) { const right = rng() < 0.5 ? 0 : 1; path.push(right); slot += right; }
  return { path, slot, mult: plinkoTable(risk, rows, luck)[slot]! };
}
export function plinkoExactRtp(risk: PlinkoRisk, rows: number): number {
  const P = [1];
  for (let i = 0; i < rows; i++) for (let k = i + 1; k > 0; k--) P[k] = (P[k] ?? 0) + P[k - 1]!;
  return PLINKO_TABLES[risk][rows]!.reduce((a, m, k) => a + (m * P[k]!) / Math.pow(2, rows), 0);
}

/* ---------- crash: multiplier = e^(0.18 t), capped at 1000x ---------- */
export const CRASH_RATE = 0.18;
export const CRASH_MIN_TARGET = 1.01;
export const CRASH_MAX = 1000;
export function crashPoint(rng: Rng, luck = 0): number {
  const x = Math.floor((100 * effRtp(GAMES.crash.rtp, luck)) / (1 - rng())) / 100;
  return Math.min(CRASH_MAX, Math.max(1, x));
}
export const crashReturn = (cp: number, target: number): number => (cp >= target ? target : 0);
export const crashMultAt = (t: number): number => Math.max(1, Math.floor(Math.exp(CRASH_RATE * t) * 100) / 100);
export const crashTimeFor = (m: number): number => Math.log(m) / CRASH_RATE;

/* ---------- dice: roll 0.01..100.00, win chance 2..98% ---------- */
export type DiceMode = 'under' | 'over';
export const diceRoll = (rng: Rng): number => (1 + pick(rng, 10000)) / 100;
export const diceChance = (mode: DiceMode, t: number): number => (mode === 'under' ? t : 100 - t) / 100;
export const diceMult = (mode: DiceMode, t: number, luck = 0): number => Math.floor((effRtp(GAMES.dice.rtp, luck) / diceChance(mode, t)) * 10000) / 10000;
export const diceWins = (roll: number, mode: DiceMode, t: number): boolean => (mode === 'under' ? roll <= t : roll > t);
export const diceReturn = (roll: number, mode: DiceMode, t: number, luck = 0): number => (diceWins(roll, mode, t) ? diceMult(mode, t, luck) : 0);

/* ---------- coin flip streak: x1.96 per step, compounding, up to 8 ---------- */
export const COIN_MAX = 8;
export const coinStep = (luck = 0): number => 2 * effRtp(GAMES.coin.rtp, luck);
export const coinMult = (k: number, luck = 0): number => Math.pow(coinStep(luck), k);
/** true = the call was right. */
export const coinFlip = (rng: Rng): boolean => rng() < 0.5;

/* ---------- scratch card: 3x3, match three ---------- */
export const SCRATCH = {
  SYMS: ['🍃', '🔑', '🌙', '⭐', '💎', '👑', '⚡'],
  /** Prize symbol index, prize multiple of the card price, probability. */
  TIERS: [
    { sym: 0, mult: 1, p: 0.13 },
    { sym: 1, mult: 2, p: 0.075 },
    { sym: 2, mult: 5, p: 0.037 },
    { sym: 3, mult: 10, p: 0.018 },
    { sym: 4, mult: 25, p: 0.006 },
    { sym: 5, mult: 100, p: 0.001 },
    { sym: 6, mult: 250, p: 0.0001 },
  ],
};
export function scratchCard(rng: Rng, luck = 0): { grid: number[]; sym: number; mult: number } {
  let roll = rng();
  let tier: (typeof SCRATCH.TIERS)[number] | null = null;
  for (const t of SCRATCH.TIERS) {
    if (roll < t.p) { tier = t; break; }
    roll -= t.p;
  }
  const all = SCRATCH.SYMS.map((_, i) => i);
  const bag: number[] = [];
  (tier ? all.filter((i) => i !== tier.sym) : all).forEach((s) => bag.push(s, s));
  shuffle(bag, rng);
  let grid: number[];
  if (tier) {
    grid = bag.slice(0, 6);
    const sym = tier.sym;
    const spots = shuffle([0, 1, 2, 3, 4, 5, 6, 7, 8], rng).slice(0, 3).sort((a, b) => a - b);
    spots.forEach((p) => grid.splice(p, 0, sym));
  } else grid = bag.slice(0, 9);
  return { grid, sym: tier ? tier.sym : -1, mult: tier ? tier.mult * boost(GAMES.scratch.rtp, luck) : 0 };
}
export const scratchExactRtp = (): number => SCRATCH.TIERS.reduce((a, t) => a + t.p * t.mult, 0);
