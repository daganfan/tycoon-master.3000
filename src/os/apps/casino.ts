import { formatCash } from '@/core/num';
import * as E from '@/sim/casino/engine';
import { GAMES, GAME_IDS, type GameId } from '@/sim/casino/engine';
import { CHIPS, MIN_BET, betProblem, claimFreeSpin, freeSpinBet, freeSpinReady, luckLevel, sessionNet, settle, tableMax, take, withinLossLimit } from '@/sim/casino/casino';
import type { Game } from '@/sim/game';
import type { OsApp } from '../os';
import type { Rect, Ui } from '../ui';
import { list } from './apps';

/**
 * Casino app: Cash only, no real money. Rules, RNG and payouts live in src/sim/casino;
 * this file is the canvas UI. Stakes are taken from the wallet when a round starts and
 * returns are paid at once; the header balance hides pending wins until the animation reveals them.
 */

const FELT = '#0f3d2a';
const GOLD = '#f5b301';
type Tab = 'lobby' | GameId;

const fmt = (n: number): string => (n >= 1e6 ? `${+(n / 1e6).toFixed(2)}M` : n >= 1e3 ? `${+(n / 1e3).toFixed(1)}K` : String(+n.toFixed(2)));
const pct = (x: number): string => `${(x * 100).toFixed(1)}%`;
const mulFmt = (m: number): string => (m >= 100 ? m.toFixed(0) : m >= 10 ? m.toFixed(1) : m.toFixed(2));

/** Injectable for tests. */
export const rngBox = { rng: E.mulberry32((Date.now() ^ Math.floor(Math.random() * 2 ** 31)) >>> 0) };

let lastDraw = 0;
const S = {
  tab: 'lobby' as Tab,
  bet: 100,
  typing: false,
  text: '',
  lastBet: 0,
  auto: 0,
  msg: { text: '', tone: '', at: 0 },
  holds: [] as { amt: number; until: number }[],
};

/** Test hook: jump to a tab (lobby or a game id). */
export const setCasinoTab = (t: string): void => void (S.tab = t as Tab);

const say = (text: string, tone = '', at = 0): void => void (S.msg = { text, tone, at });
const hold = (amt: number, until: number): void => void S.holds.push({ amt, until });
const reduced = (g: Game): boolean => !!g.state.settings.reducedMotion;

/* ---------- typed amount: capture keys while the field is focused ---------- */
let keyHandler: ((e: KeyboardEvent) => void) | null = null;
function focusField(on: boolean): void {
  if (typeof window === 'undefined') return;
  if (!on) {
    if (keyHandler) window.removeEventListener('keydown', keyHandler, true);
    keyHandler = null;
    S.typing = false;
    return;
  }
  S.typing = true;
  S.text = '';
  if (keyHandler) return;
  keyHandler = (e) => {
    if (Date.now() - lastDraw > 500) return focusField(false); // window closed or hidden
    const digit = /^(Digit|Numpad)\d$/.test(e.code);
    if (!digit && !['Backspace', 'Enter', 'NumpadEnter', 'Escape', 'KeyK'].includes(e.code)) return;
    e.preventDefault();
    e.stopImmediatePropagation();
    if (digit) S.text = (S.text + e.code.slice(-1)).slice(0, 9);
    else if (e.code === 'KeyK') S.text = S.text ? (S.text + '000').slice(0, 9) : '';
    else if (e.code === 'Backspace') S.text = S.text.slice(0, -1);
    else focusField(false);
    if (S.text) S.bet = +S.text;
  };
  window.addEventListener('keydown', keyHandler, true);
}

/* ---------- drawing helpers ---------- */
function felt(ui: Ui, r: Rect): void {
  ui.rect(r, FELT, 8);
}
function msgLine(ui: Ui, r: Rect): void {
  if (!S.msg.text || ui.time < S.msg.at) return;
  const col = S.msg.tone === 'win' ? '#ffd24a' : S.msg.tone === 'lose' ? '#ff9a9a' : '#d6e8dc';
  ui.text(S.msg.text, r.x + r.w / 2, r.y + r.h / 2, { size: 15, bold: true, color: col, align: 'center', maxWidth: r.w - 8 });
}
/** Split a rect into n equal columns with a gap. */
function cols(r: Rect, n: number, gap = 6): Rect[] {
  const w = (r.w - gap * (n - 1)) / n;
  return Array.from({ length: n }, (_, i) => ({ x: r.x + i * (w + gap), y: r.y, w, h: r.h }));
}
/** Columns sized by weight. */
function wcols(r: Rect, weights: number[], gap = 6): Rect[] {
  const total = weights.reduce((a, b) => a + b, 0);
  const free = r.w - gap * (weights.length - 1);
  let x = r.x;
  return weights.map((w) => {
    const rr = { x, y: r.y, w: (free * w) / total, h: r.h };
    x += rr.w + gap;
    return rr;
  });
}

/* ---------- shared bet round plumbing ---------- */
function startRound(game: Game, id: GameId, amount: number): boolean {
  focusField(false);
  const p = betProblem(game, id, amount);
  if (p) {
    say(p, 'lose');
    S.auto = 0;
    return false;
  }
  take(game, amount);
  S.lastBet = amount;
  return true;
}
/** Pay `ret` for a round that staked `staked`; the win is shown from `at` on. */
function finishRound(game: Game, staked: number, ret: number, at: number, label: string): void {
  const net = settle(game, staked, ret);
  const paid = staked + net;
  hold(paid, at);
  say(net > 0 ? `${label}: won ${fmt(net)}` : net === 0 ? `${label}: bet back` : `${label}: lost ${fmt(-net)}`, net > 0 ? 'win' : net < 0 ? 'lose' : '', at);
}

/* ---------- slots ---------- */
const slots = { res: null as E.SlotResult | null, t0: -99, dur: 1.5, free: false, bet: 0 };
const slotsBusy = (ui: Ui): boolean => ui.time < slots.t0 + slots.dur;

function spinSlots(ui: Ui, game: Game, free: boolean): void {
  const bet = free ? freeSpinBet(game) : S.bet;
  if (free) {
    if (!claimFreeSpin(game.state.casino)) return;
  } else if (!startRound(game, 'slots', bet)) return;
  const res = E.slotSpin(rngBox.rng, luckLevel(game));
  slots.res = res;
  slots.bet = bet;
  slots.free = free;
  slots.t0 = ui.time;
  slots.dur = reduced(game) ? 0 : 1.5;
  finishRound(game, free ? 0 : bet, bet * res.mult, ui.time + slots.dur, free ? 'Free spin' : 'Spin');
}

function drawSlots(ui: Ui, a: Rect, c: Rect, game: Game): void {
  felt(ui, a);
  const area = { x: a.x, y: a.y + 24, w: a.w, h: a.h - 24 };
  msgLine(ui, { x: a.x, y: a.y, w: a.w, h: 24 });
  const cell = Math.max(24, Math.min(64, area.h / 3 - 4, area.w / 4));
  const left = area.x + area.w / 2 - (cell * 3 + 12) / 2;
  const top = area.y + area.h / 2 - (cell * 3 + 8) / 2;
  const spinning = slotsBusy(ui);
  for (let reel = 0; reel < 3; reel++) {
    const stopAt = slots.t0 + 0.7 + reel * 0.35;
    const rolling = spinning && ui.time < stopAt;
    const strip = E.SLOTS.STRIPS[reel]!;
    for (let row = 0; row < 3; row++) {
      const r = { x: left + reel * (cell + 6), y: top + row * (cell + 4), w: cell, h: cell };
      ui.rect(r, '#f4f0e0', 6);
      const sym = rolling ? strip[(Math.floor(ui.time * 16) + reel * 7 + row) % strip.length]! : (slots.res?.grid[reel]![row] ?? (reel + row) % 5);
      ui.emoji(E.SLOTS.SYMS[sym]!, r.x + cell / 2, r.y + cell / 2 + 2, cell * 0.55);
      if (!spinning && slots.res?.wins.some((w) => E.SLOTS.LINES[w.line]![reel] === row)) {
        ui.g.strokeStyle = GOLD;
        ui.g.lineWidth = 3;
        ui.g.beginPath();
        ui.g.roundRect(r.x, r.y, r.w, r.h, 6);
        ui.g.stroke();
      }
    }
  }
  const [b1, b2, b3] = wcols(c, [2, 1.3, 1.3]);
  const busy = slotsBusy(ui);
  if (ui.button(b1!, S.auto > 0 ? `Stop auto (${S.auto})` : `Spin ${fmt(S.bet)}`, { primary: true, disabled: busy && S.auto === 0 })) {
    if (S.auto > 0) S.auto = 0;
    else spinSlots(ui, game, false);
  }
  if (ui.button(b2!, 'Auto x10', { disabled: busy || S.auto > 0 })) {
    S.auto = 10;
    spinSlots(ui, game, false);
    S.auto = Math.max(0, S.auto - 1);
  }
  const ready = freeSpinReady(game.state.casino);
  if (ui.button(b3!, ready ? '🎁 Free spin' : 'Free: tomorrow', { disabled: busy || !ready })) spinSlots(ui, game, true);
  if (S.auto > 0 && !busy && S.tab === 'slots') {
    spinSlots(ui, game, false);
    S.auto = Math.max(0, S.auto - 1);
  }
}

/* ---------- roulette ---------- */
const roul = { bets: {} as Record<string, number>, last: {} as Record<string, number>, n: -1, t0: -99, dur: 2.2, history: [] as number[] };
const roulTotal = (): number => Object.values(roul.bets).reduce((a, b) => a + b, 0);
const roulBusy = (ui: Ui): boolean => ui.time < roul.t0 + roul.dur;
const NUMCOL = { red: '#c62828', black: '#222', green: '#1b8a3a' };

function drawRoulette(ui: Ui, a: Rect, c: Rect, game: Game): void {
  felt(ui, a);
  const busy = roulBusy(ui);
  const head = { x: a.x + 6, y: a.y + 4, w: a.w - 12, h: 28 };
  // result ball + history
  const shown = busy ? Math.floor(ui.time * 18) % 37 : roul.n;
  if (shown >= 0) {
    ui.rect({ x: head.x, y: head.y, w: 30, h: 26 }, NUMCOL[E.rouletteColor(shown)], 13);
    ui.text(String(shown), head.x + 15, head.y + 14, { size: 14, bold: true, color: '#fff', align: 'center', maxWidth: 28 });
  }
  roul.history.slice(0, 8).forEach((n, i) => {
    const r = { x: head.x + 38 + i * 24, y: head.y + 3, w: 22, h: 20 };
    ui.rect(r, NUMCOL[E.rouletteColor(n)], 10);
    ui.text(String(n), r.x + 11, r.y + 11, { size: 10, bold: true, color: '#fff', align: 'center', maxWidth: 20 });
  });
  const msgW = Math.max(0, head.w - (38 + 8 * 24) - 4);
  if (msgW > 120) msgLine(ui, { x: head.x + 38 + 8 * 24, y: head.y, w: msgW, h: head.h });
  else msgLine(ui, { x: a.x, y: a.y + a.h - 18, w: a.w, h: 16 });
  // table
  const t = { x: a.x + 6, y: a.y + 36, w: a.w - 12, h: a.h - 36 - (msgW > 120 ? 6 : 22) };
  const cw = t.w / 14, rows = 5, ch = Math.min(46, t.h / rows);
  const spot = (key: string, r: Rect, label: string, fill: string): void => {
    ui.rect(r, fill, 3);
    const amt = roul.bets[key];
    ui.text(label, r.x + (amt ? 4 : r.w / 2), r.y + r.h / 2, { size: 11, bold: true, color: '#fff', align: amt ? 'left' : 'center', maxWidth: amt ? r.w * 0.5 : r.w - 4 });
    if (amt) {
      ui.rect({ x: r.x + r.w * 0.5, y: r.y + r.h / 2 - 7, w: r.w * 0.5 - 2, h: 14 }, GOLD, 7);
      ui.text(fmt(amt), r.x + r.w * 0.75 - 1, r.y + r.h / 2, { size: 9, bold: true, color: '#111', align: 'center', maxWidth: r.w * 0.5 - 4 });
    }
    if (ui.clicked(r) && !busy) place(key);
  };
  const place = (key: string): void => {
    if (roulTotal() + S.bet > tableMax(game.state.lifetimeCash, 'roulette')) return say(`Table max is ${tableMax(game.state.lifetimeCash, 'roulette')}`, 'lose');
    roul.bets[key] = (roul.bets[key] ?? 0) + S.bet;
  };
  spot('n0', { x: t.x, y: t.y, w: cw - 2, h: ch * 3 - 2 }, '0', NUMCOL.green);
  for (let n = 1; n <= 36; n++) {
    const col = Math.floor((n - 1) / 3), row = 2 - ((n - 1) % 3);
    spot(`n${n}`, { x: t.x + cw * (col + 1), y: t.y + ch * row, w: cw - 2, h: ch - 2 }, String(n), NUMCOL[E.rouletteColor(n)]);
  }
  (['c3', 'c2', 'c1'] as const).forEach((k, i) => spot(k, { x: t.x + cw * 13, y: t.y + ch * i, w: cw - 2, h: ch - 2 }, '2:1', '#2d5a45'));
  (['d1', 'd2', 'd3'] as const).forEach((k, i) => spot(k, { x: t.x + cw * (1 + i * 4), y: t.y + ch * 3, w: cw * 4 - 2, h: ch - 2 }, ['1st 12', '2nd 12', '3rd 12'][i]!, '#2d5a45'));
  const even: [string, string, string][] = [['low', '1-18', '#2d5a45'], ['even', 'Even', '#2d5a45'], ['red', 'Red', NUMCOL.red], ['black', 'Black', NUMCOL.black], ['odd', 'Odd', '#2d5a45'], ['high', '19-36', '#2d5a45']];
  even.forEach(([k, label, fill], i) => spot(k, { x: t.x + cw * (1 + i * (12 / 6)), y: t.y + ch * 4, w: cw * 2 - 2, h: ch - 2 }, label, fill));
  const [b1, b2] = wcols(c, [2.4, 1]);
  const total = roulTotal();
  if (ui.button(b1!, total ? `Spin (${fmt(total)})` : 'Place chips, then spin', { primary: true, disabled: busy || !total })) {
    if (startRound(game, 'roulette', total)) {
      const n = E.rouletteSpin(rngBox.rng);
      roul.n = n;
      roul.t0 = ui.time;
      roul.dur = reduced(game) ? 0 : 2.2;
      const ret = E.rouletteReturn(roul.bets, n, luckLevel(game));
      roul.history.unshift(n);
      finishRound(game, total, ret, ui.time + roul.dur, `Ball on ${n}`);
      roul.last = { ...roul.bets };
      roul.bets = {};
    }
  }
  if (ui.button(b2!, 'Clear table', { disabled: busy || !total })) roul.bets = {};
}

/* ---------- blackjack ---------- */
const bj = { shoe: E.newShoe(rngBox.rng), r: null as E.BjRound | null, bet: 0 };
const RANKS = ['A', '2', '3', '4', '5', '6', '7', '8', '9', '10', 'J', 'Q', 'K'];
const SUITS = ['♠', '♥', '♦', '♣'];
const bjActive = (): boolean => !!bj.r && !bj.r.over;

function drawCards(ui: Ui, r: Rect, cards: number[], hideSecond: boolean, ch: number): void {
  const cw = ch * 0.7;
  const step = Math.min(cw + 6, (r.w - cw) / Math.max(1, cards.length - 1));
  cards.forEach((card, i) => {
    const cr = { x: r.x + i * step, y: r.y, w: cw, h: ch };
    if (hideSecond && i === 1) {
      ui.rect(cr, '#1d4e89', 5);
      ui.emoji('🂠', cr.x + cw / 2, cr.y + ch / 2, ch * 0.5);
      return;
    }
    ui.rect(cr, '#fffdf5', 5);
    const red = Math.floor(card / 13) % 4 === 1 || Math.floor(card / 13) % 4 === 2;
    ui.text(`${RANKS[card % 13]}${SUITS[Math.floor(card / 13) % 4]}`, cr.x + 4, cr.y + 12, { size: Math.max(11, Math.min(16, ch * 0.24)), bold: true, color: red ? '#c62828' : '#111', maxWidth: cw - 6 });
  });
}

function finishBj(game: Game): void {
  const r = bj.r!;
  const labels = r.hands.map((h) => h.result).join(' / ');
  finishRound(game, r.stake!, r.totalReturn!, 0, `Blackjack (${labels})`);
}

function drawBlackjack(ui: Ui, a: Rect, c: Rect, game: Game): void {
  felt(ui, a);
  const r = bj.r;
  msgLine(ui, { x: a.x, y: a.y, w: a.w, h: 22 });
  const ch = Math.max(34, Math.min(66, (a.h - 70) / 2));
  const body = { x: a.x + 10, w: a.w - 20 };
  ui.text(`Dealer${r ? ` · ${r.over ? r.dealerTotal : E.bjValue([r.dealer[0]!]).total}` : ''}`, body.x, a.y + 30, { size: 12, color: '#cfe3d6', maxWidth: body.w });
  if (r) drawCards(ui, { x: body.x, y: a.y + 40, w: body.w, h: ch }, r.dealer, !r.over, ch);
  const py = a.y + 40 + ch + 22;
  if (r) {
    r.hands.forEach((h, i) => {
      const w = body.w / r.hands.length;
      const x = body.x + i * w;
      const mark = r.hands.length > 1 && i === r.active && !r.over ? '▶ ' : '';
      ui.text(`${mark}You · ${E.bjValue(h.cards).total} · bet ${fmt(h.bet)}${h.result ? ` · ${h.result}` : ''}`, x, py - 10, { size: 12, color: '#cfe3d6', maxWidth: w - 8 });
      drawCards(ui, { x, y: py, w: w - 8, h: ch }, h.cards, false, ch);
    });
  } else ui.text('Place a bet and deal. Blackjack pays 3:2.', a.x + a.w / 2, a.y + a.h / 2, { size: 14, color: '#cfe3d6', align: 'center', maxWidth: a.w - 20 });

  const cash = game.state.cash;
  if (!r || r.over) {
    if (ui.button(c, `Deal ${fmt(S.bet)}`, { primary: true })) {
      if (E.shoeNeedsShuffle(bj.shoe)) E.shoeReshuffle(bj.shoe);
      if (startRound(game, 'blackjack', S.bet)) {
        bj.r = E.bjDeal(bj.shoe, S.bet, luckLevel(game));
        say('');
        if (bj.r.over) finishBj(game);
      }
    }
    return;
  }
  if (r.phase === 'insurance') {
    const [b1, b2] = cols(c, 2);
    const cost = r.hands[0]!.bet / 2;
    if (ui.button(b1!, `Insurance ${fmt(cost)}`, { disabled: cash.lt(cost) || !withinLossLimit(game, cost) })) {
      if (!take(game, cost)) return;
      E.bjInsurance(r, true);
      if (r.over) finishBj(game);
    }
    if (ui.button(b2!, 'No thanks', { primary: true })) {
      E.bjInsurance(r, false);
      if (r.over) finishBj(game);
    }
    return;
  }
  const h = E.bjHandActive(r);
  const [b1, b2, b3, b4] = cols(c, 4);
  const act = (what: E.BjAct, extra = 0): void => {
    if (extra && !take(game, extra)) return;
    E.bjAct(r, what);
    if (r.over) finishBj(game);
  };
  if (ui.button(b1!, 'Hit', { primary: true })) act('hit');
  if (ui.button(b2!, 'Stand')) act('stand');
  if (ui.button(b3!, 'Double', { disabled: !E.bjCanDouble(r) || cash.lt(h.bet) || !withinLossLimit(game, h.bet) })) act('double', h.bet);
  if (ui.button(b4!, 'Split', { disabled: !E.bjCanSplit(r) || cash.lt(h.bet) || !withinLossLimit(game, h.bet) })) act('split', h.bet);
}

/* ---------- plinko ---------- */
interface Ball { t0: number; dur: number; path: number[]; slot: number; mult: number; rows: number }
const plinko = { rows: 12, risk: 'med' as E.PlinkoRisk, balls: [] as Ball[], lastSlot: -1, lastRows: 0 };

function drawPlinko(ui: Ui, a: Rect, c: Rect, game: Game): void {
  felt(ui, a);
  msgLine(ui, { x: a.x, y: a.y, w: a.w, h: 22 });
  const R = plinko.rows;
  const table = E.plinkoTable(plinko.risk, R, luckLevel(game));
  const sx = Math.min((a.w - 16) / (R + 1), 34);
  const top = a.y + 30, bottom = a.y + a.h - 24;
  const sy = (bottom - top) / R;
  const cx = a.x + a.w / 2;
  ui.g.fillStyle = '#cfe3d6';
  for (let i = 0; i < R; i++)
    for (let j = 0; j <= i; j++) {
      ui.g.beginPath();
      ui.g.arc(cx + (j - i / 2) * sx, top + i * sy, 2, 0, Math.PI * 2);
      ui.g.fill();
    }
  const sw = sx - 2;
  table.forEach((m, k) => {
    const r = { x: cx + (k - R / 2) * sx - sw / 2, y: bottom + 2, w: sw, h: 18 };
    const hot = m >= 1;
    ui.rect(r, m >= 5 ? '#b3261e' : hot ? '#c9a227' : '#4a6a5a', 3);
    ui.text(mulFmt(m), r.x + r.w / 2, r.y + 9, { size: 9, bold: true, color: '#fff', align: 'center', maxWidth: r.w });
  });
  plinko.balls = plinko.balls.filter((b) => ui.time < b.t0 + b.dur + 0.4);
  for (const b of plinko.balls) {
    const f = b.dur > 0 ? Math.min(b.rows, ((ui.time - b.t0) / b.dur) * b.rows) : b.rows; // reduced motion: dur 0
    const i = Math.min(b.rows - 1, Math.floor(f));
    let off = 0;
    for (let j = 0; j < i; j++) off += b.path[j]! - 0.5;
    off += (f - i) * (b.path[i]! - 0.5);
    const bounce = f >= b.rows ? 0 : Math.abs(Math.sin((f - i) * Math.PI)) * 4;
    ui.g.fillStyle = GOLD;
    ui.g.beginPath();
    ui.g.arc(cx + off * sx, top + f * sy - bounce, 4.5, 0, Math.PI * 2);
    ui.g.fill();
  }
  const [b1, b2, b3, b4] = wcols(c, [1, 1.2, 1.2, 2]);
  const drop = (): void => {
    if (!startRound(game, 'plinko', S.bet)) return;
    const d = E.plinkoDrop(rngBox.rng, R, plinko.risk, luckLevel(game));
    const dur = reduced(game) ? 0 : 0.2 * R;
    plinko.balls.push({ t0: ui.time, dur, path: d.path, slot: d.slot, mult: d.mult, rows: R });
    finishRound(game, S.bet, S.bet * d.mult, ui.time + dur, `Slot x${mulFmt(d.mult)}`);
  };
  if (ui.button(b1!, `Rows ${R} −`, { size: 13, disabled: R <= 8 })) plinko.rows = R - 1;
  if (ui.button(b2!, `Rows ${R} +`, { size: 13, disabled: R >= 15 })) plinko.rows = R + 1;
  if (ui.button(b3!, `Risk: ${plinko.risk}`, { size: 13 })) plinko.risk = E.PLINKO_RISKS[(E.PLINKO_RISKS.indexOf(plinko.risk) + 1) % 3]!;
  if (ui.button(b4!, `Drop ${fmt(S.bet)}`, { primary: true })) drop();
}

/* ---------- crash ---------- */
const crash = { on: false, cp: 1, t0: 0, bet: 0, target: 2, curve: [] as number[], done: 0 };
const CRASH_TARGETS = [0, 1.2, 1.5, 2, 3, 5, 10, 50];

function crashStep(ui: Ui, game: Game): number {
  const m = E.crashMultAt(ui.time - crash.t0);
  if (crash.on) {
    if (crash.target > 0 && m >= crash.target && crash.target <= crash.cp) cashCrash(ui, game, crash.target);
    else if (m >= crash.cp) {
      crash.on = false;
      crash.done = crash.cp;
      finishRound(game, crash.bet, 0, 0, `Crashed at x${mulFmt(crash.cp)}`);
    }
  }
  return crash.on ? m : crash.done;
}
function cashCrash(ui: Ui, game: Game, m: number): void {
  crash.on = false;
  crash.done = m;
  finishRound(game, crash.bet, crash.bet * m, 0, `Cashed out x${mulFmt(m)}`);
}

function drawCrash(ui: Ui, a: Rect, c: Rect, game: Game): void {
  felt(ui, a);
  const m = crashStep(ui, game);
  msgLine(ui, { x: a.x, y: a.y, w: a.w, h: 22 });
  const plot = { x: a.x + 12, y: a.y + 28, w: a.w - 24, h: a.h - 40 };
  const shown = crash.on || crash.done > 0 ? m : 1;
  const tNow = crash.on ? ui.time - crash.t0 : E.crashTimeFor(Math.max(1, crash.done));
  const tMax = Math.max(6, tNow * 1.15), mMax = Math.max(2, shown * 1.15);
  ui.g.strokeStyle = !crash.on && crash.done > 0 && crash.done === crash.cp ? '#ff6b6b' : GOLD;
  ui.g.lineWidth = 3;
  ui.g.beginPath();
  for (let i = 0; i <= 40; i++) {
    const t = (tNow * i) / 40;
    const x = plot.x + (t / tMax) * plot.w;
    const y = plot.y + plot.h - ((Math.exp(E.CRASH_RATE * t) - 1) / (mMax - 1)) * plot.h;
    if (i === 0) ui.g.moveTo(x, y);
    else ui.g.lineTo(x, y);
  }
  ui.g.stroke();
  ui.text(`x${mulFmt(shown)}`, a.x + a.w / 2, a.y + a.h / 2, { size: Math.min(46, a.h * 0.3), bold: true, color: crash.on ? '#fff' : crash.done > 0 && crash.done === crash.cp ? '#ff6b6b' : '#cfe3d6', align: 'center', maxWidth: a.w - 20 });
  const [b1, b2] = wcols(c, [1, 2]);
  if (crash.on) {
    if (ui.button(b2!, `Cash out ${fmt(Math.floor(crash.bet * m * 100) / 100)}`, { primary: true })) cashCrash(ui, game, m);
    ui.button(b1!, crash.target ? `Auto x${crash.target}` : 'Auto off', { disabled: true, size: 13 });
    return;
  }
  const ti = CRASH_TARGETS.indexOf(crash.target);
  if (ui.button(b1!, crash.target ? `Auto x${crash.target}` : 'Auto off', { size: 13 })) crash.target = CRASH_TARGETS[(ti + 1) % CRASH_TARGETS.length]!;
  if (ui.button(b2!, `Launch ${fmt(S.bet)}`, { primary: true }) && startRound(game, 'crash', S.bet)) {
    crash.cp = E.crashPoint(rngBox.rng, luckLevel(game));
    crash.t0 = ui.time;
    crash.bet = S.bet;
    crash.on = true;
    crash.done = 0;
    say('');
  }
}

/* ---------- dice ---------- */
const dice = { mode: 'under' as E.DiceMode, target: 50, roll: -1, t0: -99, win: false };

function drawDice(ui: Ui, a: Rect, c: Rect, game: Game): void {
  felt(ui, a);
  msgLine(ui, { x: a.x, y: a.y, w: a.w, h: 22 });
  const luck = luckLevel(game);
  const bar = { x: a.x + 20, y: a.y + a.h / 2 - 8, w: a.w - 40, h: 16 };
  ui.rect(bar, '#7a2b2b', 6);
  const wx = dice.mode === 'under' ? bar.x : bar.x + (dice.target / 100) * bar.w;
  const ww = (dice.mode === 'under' ? dice.target : 100 - dice.target) / 100 * bar.w;
  ui.rect({ x: wx, y: bar.y, w: ww, h: bar.h }, '#2e8b57', 6);
  const rolling = ui.time < dice.t0 + 0.8;
  const shown = rolling ? (Math.floor(ui.time * 40) * 37.77) % 100 : dice.roll;
  if (shown >= 0) {
    const x = bar.x + (shown / 100) * bar.w;
    ui.rect({ x: x - 3, y: bar.y - 6, w: 6, h: bar.h + 12 }, '#fff', 3);
    ui.text(shown.toFixed(2), a.x + a.w / 2, a.y + a.h / 2 - 44, { size: 34, bold: true, color: rolling ? '#cfe3d6' : dice.win ? '#ffd24a' : '#ff9a9a', align: 'center', maxWidth: a.w - 20 });
  }
  const chance = E.diceChance(dice.mode, dice.target);
  ui.text(`Win chance ${(chance * 100).toFixed(0)}% · pays x${E.diceMult(dice.mode, dice.target, luck).toFixed(2)}`, a.x + a.w / 2, a.y + a.h / 2 + 40, { size: 13, color: '#cfe3d6', align: 'center', maxWidth: a.w - 20 });
  const [m, d10, d1, t, u1, u10, roll] = wcols(c, [1.5, 0.8, 0.8, 1.1, 0.8, 0.8, 1.6], 4);
  const setT = (v: number): void => void (dice.target = Math.max(2, Math.min(98, v)));
  if (ui.button(m!, dice.mode === 'under' ? 'Roll under' : 'Roll over', { size: 12 })) dice.mode = dice.mode === 'under' ? 'over' : 'under';
  if (ui.button(d10!, '−10', { size: 12 })) setT(dice.target - 10);
  if (ui.button(d1!, '−1', { size: 12 })) setT(dice.target - 1);
  ui.text(`${dice.mode === 'under' ? '≤' : '>'} ${dice.target}`, t!.x + t!.w / 2, t!.y + t!.h / 2, { size: 14, bold: true, align: 'center', maxWidth: t!.w });
  if (ui.button(u1!, '+1', { size: 12 })) setT(dice.target + 1);
  if (ui.button(u10!, '+10', { size: 12 })) setT(dice.target + 10);
  if (ui.button(roll!, `Roll ${fmt(S.bet)}`, { primary: true, size: 13, disabled: rolling }) && startRound(game, 'dice', S.bet)) {
    const rr = E.diceRoll(rngBox.rng);
    const mult = E.diceReturn(rr, dice.mode, dice.target, luck);
    dice.roll = rr;
    dice.win = mult > 0;
    dice.t0 = reduced(game) ? -99 : ui.time;
    finishRound(game, S.bet, S.bet * mult, dice.t0 + 0.8, `Rolled ${rr.toFixed(2)}`);
  }
}

/* ---------- coin flip streak ---------- */
const coin = { k: 0, bet: 0, last: -1 as -1 | 0 | 1, t0: -99 };

function drawCoin(ui: Ui, a: Rect, c: Rect, game: Game): void {
  felt(ui, a);
  msgLine(ui, { x: a.x, y: a.y, w: a.w, h: 22 });
  const luck = luckLevel(game);
  const flipping = ui.time < coin.t0 + 0.7;
  const squash = flipping ? Math.abs(Math.cos((ui.time - coin.t0) * 14)) : 1;
  ui.g.save();
  ui.g.translate(a.x + a.w / 2, a.y + a.h / 2 - 8);
  ui.g.scale(1, Math.max(0.1, squash));
  ui.emoji('🪙', 0, 0, Math.min(80, a.h * 0.5));
  ui.g.restore();
  const next = E.coinMult(coin.k + 1, luck);
  ui.text(coin.k ? `Streak ${coin.k}/${E.COIN_MAX} · now x${E.coinMult(coin.k, luck).toFixed(2)}` : 'Call it: each win multiplies your stake', a.x + a.w / 2, a.y + a.h - 34, { size: 13, color: '#cfe3d6', align: 'center', maxWidth: a.w - 16 });
  ui.text(`Next win: x${next.toFixed(2)}`, a.x + a.w / 2, a.y + a.h - 14, { size: 12, color: '#cfe3d6', align: 'center', maxWidth: a.w - 16 });
  const [b1, b2, b3] = coin.k ? wcols(c, [1, 1, 1.4]) : wcols(c, [1, 1, 0.01]);
  const call = (face: string): void => {
    if (coin.k === 0 && !startRound(game, 'coin', S.bet)) return;
    if (coin.k === 0) coin.bet = S.bet;
    coin.t0 = reduced(game) ? -99 : ui.time;
    const at = coin.t0 + 0.7;
    if (E.coinFlip(rngBox.rng)) {
      coin.k++;
      if (coin.k >= E.COIN_MAX) {
        finishRound(game, coin.bet, coin.bet * E.coinMult(coin.k, luck), at, `${face}! Max streak`);
        coin.k = 0;
      } else say(`${face}! x${E.coinMult(coin.k, luck).toFixed(2)}`, 'win', at);
    } else {
      finishRound(game, coin.bet, 0, at, 'Wrong call');
      coin.k = 0;
    }
  };
  const busy = flipping;
  if (ui.button(b1!, 'Heads', { primary: true, disabled: busy })) call('Heads');
  if (ui.button(b2!, 'Tails', { primary: true, disabled: busy })) call('Tails');
  if (coin.k && ui.button(b3!, `Cash out ${fmt(Math.floor(coin.bet * E.coinMult(coin.k, luck) * 100) / 100)}`, { disabled: busy })) {
    finishRound(game, coin.bet, coin.bet * E.coinMult(coin.k, luck), 0, `Cashed out x${E.coinMult(coin.k, luck).toFixed(2)}`);
    coin.k = 0;
  }
}

/* ---------- scratch card ---------- */
const scratch = { card: null as ReturnType<typeof E.scratchCard> | null, open: new Set<number>(), holdRef: null as { amt: number; until: number } | null, bet: 0 };

/** Show the whole card: releases the held win and its message. */
function revealScratch(): void {
  for (let i = 0; i < 9; i++) scratch.open.add(i);
  if (scratch.holdRef) scratch.holdRef.until = 0;
  scratch.holdRef = null;
  S.msg.at = 0;
}

function drawScratch(ui: Ui, a: Rect, c: Rect, game: Game): void {
  felt(ui, a);
  msgLine(ui, { x: a.x, y: a.y, w: a.w, h: 22 });
  const card = scratch.card;
  const cell = Math.max(24, Math.min(58, (a.h - 34) / 3 - 4, a.w / 4));
  const left = a.x + a.w / 2 - (cell * 3 + 8) / 2, top = a.y + 26 + (a.h - 26 - (cell * 3 + 8)) / 2;
  for (let i = 0; i < 9; i++) {
    const r = { x: left + (i % 3) * (cell + 4), y: top + Math.floor(i / 3) * (cell + 4), w: cell, h: cell };
    const open = !!card && scratch.open.has(i);
    ui.rect(r, open ? '#f4f0e0' : '#9aa5a0', 6);
    if (open) {
      ui.emoji(E.SCRATCH.SYMS[card!.grid[i]!]!, r.x + cell / 2, r.y + cell / 2 + 2, cell * 0.55);
      if (card!.sym >= 0 && card!.grid[i] === card!.sym && scratch.open.size === 9) {
        ui.g.strokeStyle = GOLD;
        ui.g.lineWidth = 3;
        ui.g.beginPath();
        ui.g.roundRect(r.x, r.y, r.w, r.h, 6);
        ui.g.stroke();
      }
    } else if (card) ui.emoji('✨', r.x + cell / 2, r.y + cell / 2, cell * 0.4);
    if (card && !open && ui.clicked(r)) {
      scratch.open.add(i);
      if (scratch.open.size === 9) revealScratch();
    }
  }
  const [b1, b2] = wcols(c, [2, 1.2]);
  const unrevealed = !!card && scratch.open.size < 9;
  if (ui.button(b1!, `Buy card ${fmt(S.bet)}`, { primary: true, disabled: unrevealed }) && startRound(game, 'scratch', S.bet)) {
    const cd = E.scratchCard(rngBox.rng, luckLevel(game));
    scratch.card = cd;
    scratch.open = new Set();
    scratch.bet = S.bet;
    finishRound(game, S.bet, S.bet * cd.mult, Infinity, cd.sym >= 0 ? `Match 3 ${E.SCRATCH.SYMS[cd.sym]}` : 'No match');
    scratch.holdRef = S.holds[S.holds.length - 1]!;
    if (reduced(game)) revealScratch();
  }
  if (ui.button(b2!, 'Reveal all', { disabled: !unrevealed })) revealScratch();
}

/* ---------- lobby ---------- */
const LIMITS = [0, 1000, 5000, 10000, 50000, 100000, 500000, 1000000];

function drawLobby(ui: Ui, a: Rect, game: Game): void {
  const c = game.state.casino;
  const luck = luckLevel(game);
  const top = { x: a.x, y: a.y, w: a.w, h: 78 };
  const [fs, st] = wcols(top, [1, 1.2], 8);
  ui.panel(fs!);
  ui.text('🎁 Daily free spin', fs!.x + 10, fs!.y + 16, { size: 14, bold: true, maxWidth: fs!.w - 20 });
  ui.text(`Slots, ${fmt(freeSpinBet(game))} on the house`, fs!.x + 10, fs!.y + 36, { size: 12, color: ui.theme.muted, maxWidth: fs!.w - 20 });
  const ready = freeSpinReady(c);
  if (ui.button({ x: fs!.x + 10, y: fs!.y + 46, w: fs!.w - 20, h: 26 }, ready ? 'Spin now' : 'Come back tomorrow', { primary: true, size: 13, disabled: !ready })) {
    S.tab = 'slots';
    spinSlots(ui, game, true);
  }
  ui.panel(st!);
  const s = sessionNet(c);
  ui.text(`Net ${c.net >= 0 ? '+' : '-'}${fmt(Math.abs(c.net))} · session ${s >= 0 ? '+' : '-'}${fmt(Math.abs(s))}`, st!.x + 10, st!.y + 16, { size: 13, bold: true, maxWidth: st!.w - 20 });
  ui.text(`Biggest win ${fmt(c.biggestWin)}`, st!.x + 10, st!.y + 36, { size: 13, maxWidth: st!.w - 20 });
  ui.text(`Games played ${c.games}`, st!.x + 10, st!.y + 56, { size: 13, maxWidth: st!.w - 20 });
  // loss limit
  const lim = { x: a.x, y: a.y + 86, w: a.w, h: 32 };
  const [lt, lm, lv, lp] = wcols(lim, [3, 0.5, 1, 0.5], 6);
  ui.text('Session loss limit', lt!.x + 2, lt!.y + 16, { size: 13, bold: true, maxWidth: lt!.w - 4 });
  const li = Math.max(0, LIMITS.indexOf(c.lossLimit));
  if (ui.button(lm!, '−', { size: 16, disabled: li === 0 })) c.lossLimit = LIMITS[li - 1]!;
  ui.text(c.lossLimit ? fmt(c.lossLimit) : 'Off', lv!.x + lv!.w / 2, lv!.y + 16, { size: 14, bold: true, align: 'center', maxWidth: lv!.w });
  if (ui.button(lp!, '+', { size: 16, disabled: li === LIMITS.length - 1 })) c.lossLimit = LIMITS[li + 1]!;
  // games list
  const rows = { x: a.x, y: a.y + 124, w: a.w, h: a.h - 124 };
  list(ui, 'casino', rows, GAME_IDS, 40, (id, rr) => {
    ui.rect(rr, 'rgba(0,0,0,0.06)', 6);
    const bw = 76;
    ui.emoji(GAMES[id].icon, rr.x + 20, rr.y + rr.h / 2, 22);
    ui.text(GAMES[id].name, rr.x + 42, rr.y + 12, { size: 14, bold: true, maxWidth: rr.w - bw - 56 });
    ui.text(`Returns ${pct(E.effRtp(GAMES[id].rtp, luck))} · table max ${fmt(tableMax(game.state.lifetimeCash, id))}`, rr.x + 42, rr.y + 27, { size: 11, color: ui.theme.muted, maxWidth: rr.w - bw - 56 });
    if (ui.button({ x: rr.x + rr.w - bw - 4, y: rr.y + 4, w: bw, h: rr.h - 8 }, 'Play', { primary: true, size: 13 })) S.tab = id;
  });
}

/* ---------- bet panel ---------- */
function betPanel(ui: Ui, r: Rect, game: Game, id: GameId, locked: boolean): void {
  const max = tableMax(game.state.lifetimeCash, id);
  if (!S.typing) S.bet = Math.max(MIN_BET, Math.min(max, Math.round(S.bet) || MIN_BET));
  else S.bet = Math.min(max, S.bet);
  const set = (v: number): void => {
    focusField(false);
    S.bet = Math.max(MIN_BET, Math.min(max, Math.floor(v)));
  };
  const rowH = 30;
  const chips = cols({ x: r.x, y: r.y, w: r.w, h: rowH }, CHIPS.length, 4);
  CHIPS.forEach((v, i) => {
    if (ui.button(chips[i]!, fmt(v), { size: 12, disabled: locked || v > max })) set(S.bet + v);
  });
  const row = { x: r.x, y: r.y + rowH + 6, w: r.w, h: rowH };
  const [clr, half, dbl, mx, field, rep] = wcols(row, [1, 0.8, 0.8, 1, 1.8, 1.2], 4);
  if (ui.button(clr!, 'Clear', { size: 12, disabled: locked })) set(MIN_BET);
  if (ui.button(half!, '½', { size: 14, disabled: locked })) set(S.bet / 2);
  if (ui.button(dbl!, '×2', { size: 14, disabled: locked })) set(S.bet * 2);
  if (ui.button(mx!, 'Max', { size: 12, disabled: locked })) set(Math.min(max, Math.floor(game.state.cash.toNumber())));
  // typed amount
  ui.rect(field!, S.typing ? '#fff' : 'rgba(0,0,0,0.12)', 4);
  ui.g.strokeStyle = S.typing ? GOLD : 'rgba(0,0,0,0.3)';
  ui.g.lineWidth = 2;
  ui.g.beginPath();
  ui.g.roundRect(field!.x, field!.y, field!.w, field!.h, 4);
  ui.g.stroke();
  const shown = S.typing ? `${S.text}${Math.floor(ui.time * 2) % 2 ? '' : '|'}` : String(S.bet);
  ui.text(shown, field!.x + field!.w / 2, field!.y + field!.h / 2, { size: 14, bold: true, color: S.typing ? '#111' : ui.theme.text, align: 'center', maxWidth: field!.w - 8 });
  if (ui.clicked(field!) && !locked) focusField(!S.typing);
  const lastOk = id === 'roulette' ? Object.keys(roul.last).length > 0 : S.lastBet >= MIN_BET;
  if (ui.button(rep!, lastOk ? `Repeat ${fmt(S.lastBet)}` : 'Repeat', { size: 12, disabled: locked || !lastOk })) {
    if (id === 'roulette') roul.bets = { ...roul.last };
    else set(S.lastBet);
  }
  // slider (click to set; log scale between the minimum and the table max)
  const sl = { x: r.x, y: r.y + 2 * rowH + 14, w: r.w, h: 22 };
  const [label, track] = wcols(sl, [1.2, 3], 8);
  ui.text(`Bet ${fmt(S.bet)}`, label!.x + 2, label!.y + 11, { size: 12, bold: true, maxWidth: label!.w - 4 });
  ui.text(`max ${fmt(max)}`, label!.x + label!.w - 2, label!.y + 11, { size: 11, color: ui.theme.muted, align: 'right', maxWidth: label!.w * 0.45 });
  const tr = { x: track!.x, y: track!.y + 7, w: track!.w, h: 8 };
  ui.rect(tr, 'rgba(0,0,0,0.25)', 4);
  const frac = max > MIN_BET ? Math.log(S.bet / MIN_BET) / Math.log(max / MIN_BET) : 1;
  ui.rect({ x: tr.x, y: tr.y, w: tr.w * Math.max(0, Math.min(1, frac)), h: tr.h }, GOLD, 4);
  ui.rect({ x: tr.x + tr.w * Math.max(0, Math.min(1, frac)) - 5, y: tr.y - 4, w: 10, h: 16 }, '#fff', 4);
  const hit = { x: track!.x, y: track!.y, w: track!.w, h: track!.h };
  if (ui.inside(hit)) ui.hovering = true;
  if (!locked && ui.clicked(hit)) {
    const f = Math.max(0, Math.min(1, (ui.mx - tr.x) / tr.w));
    const v = MIN_BET * Math.pow(max / MIN_BET, f);
    set(v >= 100 ? Math.round(v / 10) * 10 : Math.round(v));
  }
}

/* ---------- app ---------- */
const TAB_LIST: { id: Tab; label: string; icon: string }[] = [{ id: 'lobby', label: 'Lobby', icon: '🏠' }, ...GAME_IDS.map((id) => ({ id: id as Tab, label: GAMES[id].name, icon: GAMES[id].icon }))];

function headerStrip(ui: Ui, r: Rect, game: Game): void {
  S.holds = S.holds.filter((h) => ui.time < h.until);
  const pending = S.holds.reduce((a, h) => a + h.amt, 0);
  const bal = game.state.cash.sub(pending).max(0);
  const [l, m, rr] = wcols(r, [1.4, 1, 1.1], 6);
  ui.text(`💰 ${formatCash(bal)}`, l!.x, l!.y + l!.h / 2, { size: 16, bold: true, maxWidth: l!.w });
  const luck = luckLevel(game);
  ui.text(`🍀 Luck ${luck}/${E.MAX_LUCK} · +${(luck * E.LUCK_STEP * 100).toFixed(1)} pp`, m!.x, m!.y + m!.h / 2, { size: 12, color: ui.theme.muted, maxWidth: m!.w });
  const c = game.state.casino;
  const net = c.net - pending;
  ui.text(`Net ${net >= 0 ? '+' : '-'}${fmt(Math.abs(net))}`, rr!.x + rr!.w, rr!.y + rr!.h / 2, { size: 13, bold: true, color: net >= 0 ? ui.theme.good : ui.theme.bad, align: 'right', maxWidth: rr!.w });
}

export const casino: OsApp = {
  id: 'casino',
  title: 'Casino',
  icon: '🎰',
  draw(ui, r, os) {
    const game = os.game;
    lastDraw = Date.now();
    const animating = ui.time < S.msg.at || S.holds.length > 0 || slotsBusy(ui) || crash.on || plinko.balls.length > 0 || coin.k > 0 || S.typing || S.auto > 0 || ui.time < dice.t0 + 0.8 || ui.time < coin.t0 + 0.7;
    if (animating) os.dirty = true;
    headerStrip(ui, { x: r.x, y: r.y, w: r.w, h: 24 }, game);
    // tabs
    const tabRow = { x: r.x, y: r.y + 28, w: r.w, h: 30 };
    const tabRects = cols(tabRow, TAB_LIST.length, 3);
    TAB_LIST.forEach((t, i) => {
      const w = tabRects[i]!.w;
      const full = `${t.icon} ${t.label}`;
      const text = ui.measure(full, 12, true) <= w - 10 ? full : ui.measure(t.label, 12, true) <= w - 10 ? t.label : t.icon;
      if (ui.button(tabRects[i]!, text, { primary: S.tab === t.id, size: 12 })) {
        if (S.tab !== t.id) S.auto = 0;
        if (scratch.holdRef) revealScratch();
        focusField(false);
        S.tab = t.id;
        say('');
      }
    });
    const body = { x: r.x, y: r.y + 64, w: r.w, h: r.h - 64 };
    if (S.tab === 'lobby') return drawLobby(ui, body, game);
    const id = S.tab;
    const betH = 2 * 30 + 14 + 22 + 4;
    const gameArea = { x: body.x, y: body.y, w: body.w, h: body.h - betH - 8 };
    const ctl = { x: gameArea.x, y: gameArea.y + gameArea.h - 36, w: gameArea.w, h: 34 };
    const vis = { x: gameArea.x, y: gameArea.y, w: gameArea.w, h: gameArea.h - 40 };
    const locked =
      (id === 'slots' && slotsBusy(ui)) || (id === 'roulette' && roulBusy(ui)) || (id === 'blackjack' && bjActive()) || (id === 'crash' && crash.on) || (id === 'coin' && coin.k > 0);
    betPanel(ui, { x: body.x, y: body.y + body.h - betH, w: body.w, h: betH }, game, id, locked);
    if (id === 'slots') drawSlots(ui, vis, ctl, game);
    else if (id === 'roulette') drawRoulette(ui, vis, ctl, game);
    else if (id === 'blackjack') drawBlackjack(ui, vis, ctl, game);
    else if (id === 'plinko') drawPlinko(ui, vis, ctl, game);
    else if (id === 'crash') drawCrash(ui, vis, ctl, game);
    else if (id === 'dice') drawDice(ui, vis, ctl, game);
    else if (id === 'coin') drawCoin(ui, vis, ctl, game);
    else drawScratch(ui, vis, ctl, game);
  },
};
