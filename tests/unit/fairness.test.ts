import { describe, expect, it } from 'vitest';
import { Game } from '@/sim/game';
import { createInitialState } from '@/sim/state';
import { num } from '@/core/num';
import { INFLATION_START, priceScale, priceScaleFor } from '@/sim/inflation';
import { BLOCK_RATIO, FAIR_RATIO, TradeLedger, assessTrade, tradeAllowed, tradeValue } from '@/sim/social';
import { COSMETICS } from '@/content/cosmetics';
import { FURNITURE } from '@/content/furniture';
import { ITEMS, itemById } from '@/content/items';
import { FEED_COST } from '@/sim/extras/cat';
import { tableMax } from '@/sim/casino/casino';
import { GAMES } from '@/sim/casino/engine';
import { parseFromGuest } from '@/net/protocol';
import { runGarageBot } from '../sim/garageBot';

describe('fair trading', () => {
  it('values cosmetics by price and rarity, and grades trades', () => {
    expect(tradeValue('nope')).toBe(0);
    for (const c of COSMETICS) expect(tradeValue(c.id), c.id).toBeGreaterThan(0);
    expect(assessTrade('skin_walnut', 'skin_retro_beige').verdict).toBe('fair'); // two commons
    expect(assessTrade('skin_walnut', 'skin_gold_os').verdict).toBe('blocked'); // common vs legendary
    expect(assessTrade('skin_gold_os', 'skin_walnut').ratio).toBeCloseTo(assessTrade('skin_walnut', 'skin_gold_os').ratio);
    const verdicts = new Set(COSMETICS.flatMap((a) => COSMETICS.map((b) => assessTrade(a.id, b.id).verdict)));
    expect(verdicts).toEqual(new Set(['fair', 'lopsided', 'blocked']));
    expect(FAIR_RATIO).toBeLessThan(BLOCK_RATIO);
  });

  it('blocked trades need explicit confirmation from both sides', () => {
    expect(tradeAllowed('skin_walnut', 'skin_gold_os', false)).toBe(false);
    expect(tradeAllowed('skin_walnut', 'skin_gold_os', true)).toBe(true);
    expect(tradeAllowed('skin_walnut', 'skin_retro_beige', false)).toBe(true);
  });

  it('the host only trades skins the visitor claimed on join, once, and ignores replays', () => {
    const l = new TradeLedger();
    l.join('a', ['skin_walnut', 'not_a_skin']);
    expect(l.owns('a', 'skin_walnut')).toBe(true);
    expect(l.owns('a', 'not_a_skin')).toBe(false);
    expect(l.owns('a', 'skin_gold_rush')).toBe(false);
    expect(l.owns('b', 'skin_walnut')).toBe(false); // someone else's claim
    expect(l.fresh('a', 10)).toBe(true);
    expect(l.fresh('a', 10)).toBe(false); // replay
    expect(l.fresh('a', 9)).toBe(false); // old
    expect(l.fresh('a', 11)).toBe(true);
    l.settle('a', 'skin_walnut', 'skin_gold_rush');
    expect(l.owns('a', 'skin_walnut')).toBe(false); // no longer owned: cannot be offered again
    expect(l.owns('a', 'skin_gold_rush')).toBe(true);
    l.leave('a');
    expect(l.owns('a', 'skin_gold_rush')).toBe(false);
  });

  it('hello carries a bounded owned list and offers carry a nonce', () => {
    const m = parseFromGuest(JSON.stringify({ t: 'hello', proto: 1, save: 6, name: 'x', color: '#ffffff', owned: ['a', 5, 'b'.repeat(80), ...Array(400).fill('c')] }));
    expect(m?.t === 'hello' && m.owned.length).toBe(300);
    expect(parseFromGuest('{"t":"offer","give":"a","want":"b"}')).toBeNull(); // no nonce
    expect(parseFromGuest('{"t":"offer","give":"a","want":"b","n":1,"force":true}')).toEqual({ t: 'offer', give: 'a', want: 'b', n: 1, force: true });
  });
});

describe('inflation', () => {
  it('is exactly 1 early, continuous, monotonic and logarithmic', () => {
    expect(priceScaleFor(num(0))).toBe(1);
    expect(priceScaleFor(num(INFLATION_START))).toBe(1);
    expect(priceScaleFor(num(INFLATION_START * 1.0001))).toBeCloseTo(1, 3);
    let prev = 1;
    for (let e = 0; e <= 40; e += 0.5) {
      const s = priceScaleFor(num(10).pow(e));
      expect(s).toBeGreaterThanOrEqual(prev);
      prev = s;
    }
    expect(priceScaleFor(num(1e9))).toBeCloseTo(1.5, 5);
    expect(priceScaleFor(num(1e12))).toBeCloseTo(2.25, 5);
  });

  it('prices at the start of the game are unchanged', () => {
    const g = new Game(createInitialState(1, 0));
    expect(priceScale(g.state)).toBe(1);
    for (const i of ITEMS) expect(g.itemCost(i.id).toNumber()).toBe(Math.ceil(i.baseCost * g.stat('shop.discount')));
    for (const f of FURNITURE) expect(g.furnitureCost(f.id)).toBe(f.cost);
    expect(g.tycoonCost('lemon_mogul')).toBe(0);
    expect(g.cat.feedCost()).toBe(FEED_COST);
    expect(tableMax(num(0), 'slots')).toBe(1000);
  });

  it('later prices rise: café items, new games, furniture, seasonal skins, cat food, stream, casino cap', () => {
    const g = new Game(createInitialState(1, 0));
    const base = { gpu: g.itemCost('cafe_gpu').toNumber(), dino: g.tycoonCost('dino_daycare'), sofa: g.furnitureCost('sofa'), feed: g.cat.feedCost(), skin: g.cosmeticCost('skin_summer_sunny').grind ?? 0 };
    g.state.lifetimeCash = num(1e12);
    expect(g.itemCost('cafe_gpu').toNumber()).toBe(Math.ceil(itemById('cafe_gpu')!.baseCost * 2.25));
    expect(g.tycoonCost('dino_daycare')).toBeGreaterThan(base.dino * 2);
    expect(g.furnitureCost('sofa')).toBe(Math.ceil(base.sofa * 2.25));
    expect(g.cat.feedCost()).toBeGreaterThan(base.feed * 2);
    expect(g.cosmeticCost('skin_summer_sunny').grind).toBeGreaterThan(base.skin); // sqrt(2.25) = x1.5
    expect(g.cosmeticCost('skin_halloween_pumpkin').golden).toBe(1); // golden tokens never inflate
    expect(tableMax(num(1e12), 'scratch')).toBe(Math.floor(GAMES.scratch.max * 2.25));
    // Garage-phase items and the older games are NOT inflated.
    expect(g.itemCost('garage_key').toNumber()).toBe(650_000);
    expect(g.tycoonCost('robo_car_wash')).toBe(8_000_000);
    // Casino odds are untouched.
    expect(GAMES.slots.rtp).toBe(0.952);
  });

  it('streaming pays more later, in proportion', () => {
    const g = new Game(createInitialState(1, 0));
    g.state.flags.push('booted');
    g.state.extras.stream.live = true;
    g.state.desk.screens.main = ['stream'];
    const a = g.stream.incomePerSec();
    expect(a).toBeGreaterThan(0);
    g.state.lifetimeCash = num(1e12);
    expect(g.stream.incomePerSec()).toBeCloseTo(a * 2.25, 6);
  });

  it('build mode charges and refunds, and loading a template charges for it', () => {
    const g = new Game(createInitialState(1, 0));
    g.state.cash = num(1e6);
    expect(g.placePiece({ id: 'sofa', x: 0, z: 0, r: 0 })).toBe(true);
    expect(g.state.cash.toNumber()).toBe(1e6 - 400_000);
    expect(g.placePiece({ id: 'bed', x: 5, z: 5, r: 0 })).toBe(true);
    expect(g.placePiece({ id: 'arcade', x: 10, z: 0, r: 0 })).toBe(false); // can't afford (cash left 100k)
    expect(g.state.build.placed).toHaveLength(2);
    expect(g.removePiece(1)).toBe(true);
    expect(g.state.cash.toNumber()).toBe(1e6 - 400_000 - 500_000 + 250_000);
    g.state.build.templates.Big = [{ id: 'arcade', x: 0, z: 0, r: 0 }, { id: 'arcade', x: 3, z: 0, r: 0 }];
    const cash = g.state.cash;
    expect(g.loadRoom('Big')).toBe(false); // 1.8M needed
    expect(g.state.cash.eq(cash)).toBe(true);
    expect(g.state.build.placed).toHaveLength(1); // untouched
    g.state.build.templates.Small = [{ id: 'plant', x: 0, z: 0, r: 0 }];
    expect(g.loadRoom('Small')).toBe(true);
    expect(g.state.build.placed).toMatchObject([{ id: 'plant', x: 0, z: 0, r: 0 }]);
  });
});

describe('affordability with the balance bot', () => {
  it('café prices stay in reach of income at several progression points', () => {
    const r = runGarageBot(5 * 3600, 1.5, 42);
    expect(r.lease).toBeDefined();
    const g = new Game(createInitialState(1, 0));
    // Income proxy at each point: the bot's garage-phase income is ~ the lease price per 2-3.5 h.
    const income = 800_000_000 / r.lease!;
    for (const lifetime of [8e8, 1e10, 1e12, 1e15]) {
      g.state.lifetimeCash = num(lifetime);
      // Income grows at least in step with lifetime, so a player at `lifetime` earns at least this (very conservative):
      const perSec = income * (lifetime / 8e8) ** 0.5;
      const mostExpensive = Math.max(g.itemCost('cafe_gpu').toNumber(), g.tycoonCost('dino_daycare'), g.furnitureCost('arcade') * 10);
      expect(mostExpensive / perSec, `lifetime ${lifetime}`).toBeLessThan(48 * 3600); // never more than two days of (conservative) income
    }
    // The scale itself is far flatter than income growth.
    expect(priceScaleFor(num(1e15)) / priceScaleFor(num(8e8))).toBeLessThan(3);
  });
});
