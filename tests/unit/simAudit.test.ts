import { describe, it, expect } from 'vitest';
import { Game } from '@/sim/game';
import { createInitialState } from '@/sim/state';
import { serialize, deserialize } from '@/sim/save';
import { move } from '@/sim/build';
import { TYCOONS } from '@/sim/tycoons';
import { num, formatNum } from '@/core/num';

describe('sim audit regressions', () => {
  it('tycoon ticks stay finite and non-negative under huge dt', () => {
    for (const def of TYCOONS) {
      const g = new Game(createInitialState(1));
      const rt = { id: def.id, installed: true, money: 0, lifetime: 0, level: 0, upgrades: {}, state: def.init(g.rng) } as never as import('@/sim/types').TycoonRuntime;
      const bad: string[] = [];
      for (let i = 0; i < 400; i++) {
        def.tick(rt.state as never, rt as never, i % 2 ? 5 : 3600, { rng: g.rng, speed: 1, clickPower: 1, earn: (a: number) => { rt.money += a; rt.lifetime += a; }, spawn() {}, notify() {}, flag: () => false } as never);
        if (!Number.isFinite(rt.money) || rt.money < 0) { bad.push(def.id + ' money ' + rt.money); break; }
      }
      expect(bad).toEqual([]);
    }
  });
  it('applyOffline ignores NaN seconds', () => {
    const g = new Game(createInitialState(1));
    const r = g.applyOffline(NaN);
    expect(Number.isFinite(r.seconds)).toBe(true);
  });
  it('deserialize sanitises NaN or negative cash', () => {
    const s = createInitialState(1);
    const t = JSON.parse(serialize(s)); t.cash = 'NaN'; t.lifetimeCash = '-5';
    const d = deserialize(JSON.stringify(t));
    expect(d.cash.isNan()).toBe(false);
    expect(d.lifetimeCash.lt(0)).toBe(false);
  });
  it('big cash survives save roundtrip', () => {
    const s = createInitialState(1); s.cash = num('1e400').add(5); s.lifetimeCash = num(1234567890123456);
    const d = deserialize(serialize(s));
    expect(d.cash.eq(s.cash)).toBe(true); expect(d.lifetimeCash.eq(s.lifetimeCash)).toBe(true);
  });
  it('moving a piece keeps its paid value (refund)', () => {
    const g = new Game(createInitialState(1));
    g.state.lifetimeCash = num(1e12); g.state.cash = num(1e12);
    expect(g.placePiece({ id: 'rug', x: 0, z: 0, r: 0 })).toBe(true);
    const paid = g.state.build.placed[0]!.paid;
    expect(move(g.state.build, 0, 4, 4)).toBe(true);
    expect(g.state.build.placed[0]!.paid).toBe(paid);
  });
  it('deserialize drops unknown build pieces', () => {
    const s = createInitialState(1);
    s.build.placed = [{ id: 'nope', x: 0, z: 0, r: 0 }] as never;
    const d = deserialize(serialize(s));
    expect(d.build.placed.length).toBe(0);
  });
  it('formatNum never prints 1000.00K', () => { expect(formatNum(999999.99)).not.toBe('1000.00K'); expect(formatNum(1e3)).toBe('1.00K'); });
});
