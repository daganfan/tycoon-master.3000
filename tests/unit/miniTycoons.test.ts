import { describe, expect, it } from 'vitest';
import { Game } from '@/sim/game';
import { createInitialState } from '@/sim/state';
import { num } from '@/core/num';
import { TYCOONS, tycoonById } from '@/sim/tycoons';
import { combCapacity } from '@/sim/tycoons/beeAndBreakfast';
import { moodPrice } from '@/sim/tycoons/gardenGnomeEmpire';
import { TREASURE, type YardState } from '@/sim/tycoons/yardSaleKingpin';
import { THROTTLE, type CloudState } from '@/sim/tycoons/cloudFarm';
import { guestValue, stayChance } from '@/sim/tycoons/hauntedHotel';
import { EARLY_PENALTY, FULL_BONUS, truckCapacity, type PastaState } from '@/sim/tycoons/spaghettiLogistics';
import { TREND_SECONDS, type PenguinState } from '@/sim/tycoons/penguinIceCream';
import { capacity, type DinoState } from '@/sim/tycoons/dinoDaycare';
import type { BeeState } from '@/sim/tycoons/beeAndBreakfast';
import type { GnomeState } from '@/sim/tycoons/gardenGnomeEmpire';
import type { HotelState } from '@/sim/tycoons/hauntedHotel';

const NEW = ['bee_and_breakfast', 'garden_gnome_empire', 'yard_sale_kingpin', 'cloud_farm', 'haunted_hotel', 'spaghetti_logistics', 'penguin_ice_cream', 'dino_daycare'];

/** A rich player in the café phase with a game installed (bypassing the level gate) and running. */
const play = (id: string, upgrades: Record<string, number> = {}) => {
  const g = new Game(createInitialState(9, 0));
  g.setFlag('booted');
  g.state.cash = num(1e15);
  g.buyItem('garage_key');
  g.buyItem('lancafe_key');
  for (let i = 0; i < 3; i++) g.buyItem('refurb_pc');
  const need = tycoonById(id).unlockAfter!;
  g.state.tycoons[need.id] ??= { ...g.state.tycoons.lemon_mogul!, id: need.id, level: 9, installed: false };
  expect(g.unlockTycoon(id), id).toBe(true);
  g.setRunning(id, true);
  Object.assign(g.state.tycoons[id]!.upgrades, upgrades);
  return { g, rt: g.state.tycoons[id]!, s: g.state.tycoons[id]!.state };
};

const run = (g: Game, secs: number) => {
  for (let i = 0; i < secs * 10; i++) g.tick(0.1);
};

describe('the eight new mini-tycoons', () => {
  it('are registered, unique, capped, gated in a gradual chain', () => {
    expect(TYCOONS).toHaveLength(14);
    for (const id of NEW) {
      const d = tycoonById(id);
      expect(d.actions.filter((a) => a.primary)).toHaveLength(1);
      for (const u of d.upgrades) expect(u.max, `${id}.${u.id}`).toBeDefined();
      expect(d.unlockAfter, id).toBeDefined();
      expect(d.summary).toBeDefined();
    }
    for (let i = 1; i < NEW.length; i++) {
      expect(tycoonById(NEW[i]!).unlockAfter!.id).toBe(NEW[i - 1]);
      expect(tycoonById(NEW[i]!).unlockCost).toBeGreaterThan(tycoonById(NEW[i - 1]!).unlockCost);
    }
    expect(tycoonById('bee_and_breakfast').unlockAfter!.id).toBe('robo_car_wash');
  });

  it('unlock gradually: the previous game must reach its level, and the phase must be open', () => {
    const g = new Game(createInitialState(9, 0));
    g.state.cash = num(1e15);
    g.buyItem('garage_key');
    expect(g.canUnlockTycoon('bee_and_breakfast')).toBe(false); // needs Robo Car Wash level 2
    for (let i = 0; i < 3; i++) g.buyItem('refurb_pc');
    g.unlockTycoon('robo_car_wash');
    expect(g.canUnlockTycoon('bee_and_breakfast')).toBe(false);
    g.state.tycoons.robo_car_wash!.level = 2;
    expect(g.canUnlockTycoon('bee_and_breakfast')).toBe(true);
    g.state.tycoons.robo_car_wash!.level = 1;
    expect(g.canUnlockTycoon('bee_and_breakfast')).toBe(false);
    g.state.tycoons.robo_car_wash!.level = 2;
    g.unlockTycoon('bee_and_breakfast');
    g.state.tycoons.bee_and_breakfast!.level = 2;
    delete g.state.tycoons.garden_gnome_empire;
    expect(g.canUnlockTycoon('garden_gnome_empire')).toBe(true);
    expect(g.canUnlockTycoon('cloud_farm')).toBe(false); // café phase still closed AND chain unmet
  });

  it('every game earns with a few upgrades, and clicking the primary action earns too', () => {
    for (const id of NEW) {
      const d = tycoonById(id);
      const up = Object.fromEntries(d.upgrades.slice(0, 2).map((u) => [u.id, 3]));
      const { g, rt } = play(id, up);
      for (let i = 0; i < 600; i++) {
        if (i % 4 === 0) g.action(id, d.actions.find((a) => a.primary)!.id);
        g.tick(0.1);
      }
      expect(rt.lifetime, id).toBeGreaterThan(0);
      expect(Number.isFinite(rt.lifetime), id).toBe(true);
    }
  });

  it('survive a save round-trip and offline time without NaN', () => {
    for (const id of NEW) {
      const { g, rt } = play(id, Object.fromEntries(tycoonById(id).upgrades.map((u) => [u.id, u.max!])));
      g.applyOffline(3600);
      expect(Number.isFinite(rt.money), id).toBe(true);
      expect(JSON.parse(JSON.stringify(rt.state))).toEqual(rt.state);
    }
  });

  it('Bee & Breakfast: full combs stop production until harvested', () => {
    const { g, s } = play('bee_and_breakfast', { hive: 10 });
    const st = s as BeeState;
    run(g, 120);
    expect(st.honey).toBe(combCapacity({}));
    const before = g.state.tycoons.bee_and_breakfast!.lifetime;
    g.action('bee_and_breakfast', 'harvest');
    expect(st.honey).toBe(0);
    expect(g.state.tycoons.bee_and_breakfast!.lifetime).toBeGreaterThan(before);
  });

  it('Garden Gnome Empire: sulking gnomes sell for less, polish helps', () => {
    expect(moodPrice(1, {})).toBeGreaterThan(moodPrice(0, {}) * 3);
    const { g, s } = play('garden_gnome_empire', { kiln: 3, stall: 3 });
    const st = s as GnomeState;
    run(g, 120);
    expect(st.mood).toBeLessThan(0.3);
    g.action('garden_gnome_empire', 'polish');
    expect(st.mood).toBeGreaterThan(0.25);
  });

  it('Yard Sale Kingpin: browsers take cheap stuff first; haggling takes the treasure', () => {
    const { g, s } = play('yard_sale_kingpin', { sign: 6 });
    const st = s as YardState;
    st.table = [TREASURE, 1, 2];
    g.state.tycoons.yard_sale_kingpin!.upgrades.attic = 0;
    run(g, 5);
    expect(st.table).toContain(TREASURE);
    expect(st.stolen).toBe(0);
    const before = g.state.tycoons.yard_sale_kingpin!.lifetime;
    g.action('yard_sale_kingpin', 'haggle');
    expect(g.state.tycoons.yard_sale_kingpin!.lifetime - before).toBeGreaterThanOrEqual(TREASURE);
  });

  it('Cloud Farm: racks overheat and throttle; venting restores speed', () => {
    const { g, s } = play('cloud_farm', { rack: 20 });
    const st = s as CloudState;
    run(g, 120);
    expect(st.heat).toBeGreaterThanOrEqual(1);
    const a = g.state.tycoons.cloud_farm!.lifetime;
    run(g, 10);
    const hot = g.state.tycoons.cloud_farm!.lifetime - a;
    st.heat = 0;
    const b = g.state.tycoons.cloud_farm!.lifetime;
    run(g, 2); // cool again for a couple of seconds
    expect((g.state.tycoons.cloud_farm!.lifetime - b) / 2).toBeGreaterThan((hot / 10) * 2);
  });

  it('Haunted Hotel: there is a sweet spot on the scare dial', () => {
    const up = {};
    const best = [...Array(21).keys()].map((i) => i / 2).reduce((a, b) => (guestValue(b, up) > guestValue(a, up) ? b : a));
    expect(best).toBeGreaterThan(2);
    expect(best).toBeLessThan(9);
    expect(guestValue(best, up)).toBeGreaterThan(guestValue(0, up));
    expect(guestValue(best, up)).toBeGreaterThan(guestValue(10, up) * 2);
    expect(stayChance(10, up)).toBeLessThan(0.1);
    const { g, s } = play('haunted_hotel');
    const st = s as HotelState;
    g.action('haunted_hotel', 'dial', 1);
    expect(st.scare).toBe(3);
    g.action('haunted_hotel', 'dial', -1);
    g.action('haunted_hotel', 'dial', -1);
    g.action('haunted_hotel', 'dial', -1);
    g.action('haunted_hotel', 'dial', -1);
    expect(st.scare).toBe(0);
    g.state.tycoons.haunted_hotel!.upgrades.butler = 1;
    g.tick(0.1);
    expect(st.scare).toBe(best);
  });

  it('Spaghetti Logistics: full trucks pay more than early ones', () => {
    const { g, s } = play('spaghetti_logistics');
    const st = s as PastaState;
    const rt = g.state.tycoons.spaghetti_logistics!;
    st.load = 10;
    g.action('spaghetti_logistics', 'send');
    const early = rt.lifetime;
    expect(early).toBeCloseTo(10 * 1.2 * EARLY_PENALTY, 5);
    st.load = truckCapacity({});
    g.tick(0.1);
    expect(rt.lifetime - early).toBeCloseTo(truckCapacity({}) * 1.2 * FULL_BONUS, 5);
    expect(st.trips).toBe(2);
    expect(st.early).toBe(1);
  });

  it('Penguin Ice Cream: the trending flavor pays double and rotates', () => {
    const { g, s } = play('penguin_ice_cream');
    const st = s as PenguinState;
    st.stock = [20, 20, 20];
    st.trend = 0;
    g.tick(5);
    const trendSold = 20 - st.stock[0]!;
    const otherSold = 20 - st.stock[1]!;
    expect(trendSold).toBeGreaterThan(otherSold * 2);
    run(g, TREND_SECONDS + 1);
    expect(st.trend).not.toBe(0);
    g.action('penguin_ice_cream', 'scoop', 2);
    expect(st.stock[2]).toBeGreaterThan(0);
  });

  it('Dino Daycare: dinos graduate for a fee; hungry herds lose members', () => {
    const { g, s } = play('dino_daycare', { nursery: 3 });
    const st = s as DinoState;
    run(g, 60);
    expect(st.graduated).toBeGreaterThan(0);
    expect(st.dinos.length).toBeLessThanOrEqual(capacity({ nursery: 3 }));
    st.dinos = [1, 1, 1, 1, 1];
    st.hunger = 0.999;
    g.tick(0.5);
    expect(st.escaped).toBeGreaterThan(0);
    st.hunger = 0.9;
    g.action('dino_daycare', 'feed');
    expect(st.hunger).toBeLessThan(0.8);
  });
});
