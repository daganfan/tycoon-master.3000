import { describe, expect, it } from 'vitest';
import { Game } from '@/sim/game';
import { createInitialState, SAVE_VERSION } from '@/sim/state';
import { deserialize, serialize } from '@/sim/save';
import { num } from '@/core/num';
import { crewBonus } from '@/sim/garage/factory';
import { SESSION_S } from '@/sim/cafe';
import {
  GRID, MAX_TEMPLATES, canPlace, createBuildState, deleteTemplate, loadTemplate, move, pieceAt, place, remove, saveTemplate,
} from '@/sim/build';
import { addLike, applyTrade, canTrade, tradable } from '@/sim/social';
import { activeSeasons, isHanukkah } from '@/content/seasons';
import { COSMETICS } from '@/content/cosmetics';

const rich = () => {
  const g = new Game(createInitialState(3, 0));
  g.setFlag('booted');
  g.state.cash = num(1e15);
  expect(g.buyItem('garage_key')).toBe(true);
  return g;
};

describe('save v6 migration', () => {
  it('upgrades a v5 save and keeps its data', () => {
    const s = createInitialState(1, 0) as unknown as Record<string, unknown>;
    s.version = 5;
    delete s.cafe;
    delete s.build;
    delete s.social;
    const out = deserialize(JSON.stringify({ ...s, cash: '42', lifetimeCash: '42', floorCash: '0' }));
    expect(out.version).toBe(SAVE_VERSION);
    expect(out.cafe).toEqual({ till: 0, lifetime: 0, served: 0 });
    expect(out.build.placed).toEqual([]);
    expect(out.social.likes).toBe(0);
    expect(out.cash.toString()).toBe('42');
  });

  it('round-trips the new state', () => {
    const g = rich();
    place(g.state.build, { id: 'sofa', x: 1, z: 1, r: 0 });
    saveTemplate(g.state.build, 'Chill');
    g.state.social.likes = 3;
    const back = deserialize(serialize(g.state));
    expect(back.build.placed).toHaveLength(1);
    expect(Object.keys(back.build.templates)).toEqual(['Chill']);
    expect(back.social.likes).toBe(3);
  });
});

describe('LAN Café', () => {
  it('needs the garage first, then the lease opens the phase', () => {
    const g = new Game(createInitialState(3, 0));
    g.state.cash = num(1e15);
    expect(g.canBuyItem('lan_lease')).toBe(false);
    g.buyItem('garage_key');
    expect(g.buyItem('cafe_pc')).toBe(false); // phase not open yet
    expect(g.buyItem('lan_lease')).toBe(true);
    expect(g.phaseOpen('lancafe')).toBe(true);
    expect(g.buyItem('cafe_pc')).toBe(true);
  });

  it('customers pay per session; machines and demand cap the income', () => {
    const g = rich();
    g.buyItem('lan_lease');
    expect(g.cafe.rate()).toBe(0); // no machines
    g.buyItem('cafe_pc');
    const one = g.cafe.rate();
    expect(one).toBeCloseTo(g.cafe.fee() / SESSION_S, 5);
    for (let i = 0; i < 30; i++) g.buyItem('cafe_pc');
    expect(g.cafe.rate()).toBeCloseTo(g.cafe.arrivals() * g.cafe.fee(), 5); // saturated by walk-ins
    const before = g.cafe.rate();
    g.buyItem('cafe_sign');
    expect(g.cafe.rate()).toBeGreaterThan(before);
  });

  it('collects the till into cash, and the till has a cap', () => {
    const g = rich();
    g.buyItem('lan_lease');
    g.buyItem('cafe_pc');
    g.tick(0.1);
    g.cafe.tick(1e6);
    expect(g.state.cafe.till).toBeCloseTo(g.cafe.rate() * 1800, 3);
    const cash = g.state.cash;
    const got = g.cafe.collect();
    expect(got.gt(0)).toBe(true);
    expect(g.state.cash.gt(cash)).toBe(true);
    expect(g.state.cafe.till).toBe(0);
  });

  it('earns nothing before the lease', () => {
    const g = rich();
    g.cafe.tick(1000);
    expect(g.state.cafe.till).toBe(0);
  });
});

describe('shared factory crew', () => {
  it('each friend adds 10%, capped at 5 friends', () => {
    expect(crewBonus(0)).toBe(1);
    expect(crewBonus(2)).toBeCloseTo(1.2);
    expect(crewBonus(99)).toBeCloseTo(1.5);
    const g = rich();
    const base = g.garage.globalMult();
    g.garage.crew = 3;
    expect(g.garage.globalMult()).toBeCloseTo(base * 1.3);
  });
});

describe('build mode', () => {
  it('places on the grid and rejects overlaps and out-of-bounds', () => {
    const b = createBuildState();
    expect(place(b, { id: 'sofa', x: 0, z: 0, r: 0 })).toBe(true);
    expect(place(b, { id: 'table', x: 3, z: 1, r: 0 })).toBe(false); // overlaps the sofa (cols 0-3)
    expect(place(b, { id: 'table', x: 4, z: 0, r: 0 })).toBe(true);
    expect(canPlace(b, { id: 'sofa', x: GRID.cols - 3, z: 0, r: 0 })).toBe(false);
    expect(canPlace(b, { id: 'sofa', x: 0, z: GRID.rows - 3, r: 1 })).toBe(false); // rotated: 2 wide, 4 deep
    expect(canPlace(b, { id: 'sofa', x: -1, z: 0, r: 0 })).toBe(false);
    expect(canPlace(b, { id: 'sofa', x: 0.5, z: 5, r: 0 })).toBe(false);
    expect(canPlace(b, { id: 'ghost', x: 5, z: 5, r: 0 })).toBe(false);
  });

  it('rugs go under furniture; move and remove work', () => {
    const b = createBuildState();
    place(b, { id: 'rug', x: 0, z: 0, r: 0 });
    expect(place(b, { id: 'sofa', x: 0, z: 0, r: 0 })).toBe(true);
    expect(pieceAt(b, 1, 1)).toBe(1); // the sofa is on top
    expect(move(b, 1, 8, 8, 1)).toBe(true);
    expect(b.placed[1]).toEqual({ id: 'sofa', x: 8, z: 8, r: 1 });
    expect(move(b, 1, 15, 8)).toBe(false);
    expect(remove(b, 0)).toBe(true);
    expect(remove(b, 5)).toBe(false);
  });

  it('saves, loads, caps and deletes templates', () => {
    const b = createBuildState();
    place(b, { id: 'bed', x: 0, z: 0, r: 0 });
    expect(saveTemplate(b, '  Cozy <b>nook  ')).toBe(true);
    expect(Object.keys(b.templates)).toEqual(['Cozy bnook']);
    b.placed = [];
    expect(loadTemplate(b, 'Cozy bnook')).toBe(1);
    expect(loadTemplate(b, 'nope')).toBe(-1);
    for (let i = 0; i < MAX_TEMPLATES; i++) saveTemplate(b, `t${i}`);
    expect(Object.keys(b.templates)).toHaveLength(MAX_TEMPLATES);
    expect(saveTemplate(b, 'one too many')).toBe(false);
    expect(saveTemplate(b, 't0')).toBe(true); // overwriting is fine
    expect(deleteTemplate(b, 't0')).toBe(true);
  });
});

describe('likes and trades', () => {
  const owner = (...ids: string[]) => {
    const s = createInitialState(1, 0);
    s.cosmetics.owned = ids;
    return s;
  };

  it('counts likes', () => {
    const s = createInitialState(1, 0);
    expect(addLike(s)).toBe(1);
    expect(addLike(s)).toBe(2);
  });

  it('swaps cosmetics only when legal', () => {
    const a = owner('skin_walnut', 'skin_toxic');
    const b = owner('skin_gold_rush');
    expect(canTrade(a, 'skin_walnut', 'skin_gold_rush')).toBe(true);
    expect(canTrade(a, 'skin_walnut', 'skin_toxic')).toBe(false); // already owned
    expect(canTrade(a, 'skin_gold_rush', 'skin_walnut')).toBe(false); // not theirs
    expect(canTrade(a, 'skin_walnut', 'nonsense')).toBe(false);
    expect(applyTrade(a, 'skin_walnut', 'skin_gold_rush', true)).toBe(true);
    expect(applyTrade(b, 'skin_gold_rush', 'skin_walnut', true)).toBe(true);
    expect(a.cosmetics.owned.sort()).toEqual(['skin_gold_rush', 'skin_toxic']);
    expect(b.cosmetics.owned).toEqual(['skin_walnut']);
    expect(a.social.trades).toBe(1);
  });

  it('worn items cannot be traded', () => {
    const a = owner('skin_walnut');
    a.cosmetics.equipped = { desk: { skin: 'skin_walnut', mods: [] } };
    expect(tradable(a)).toEqual([]);
    expect(applyTrade(a, 'skin_walnut', 'skin_gold_rush', true)).toBe(false);
  });
});

describe('seasons', () => {
  const d = (s: string) => new Date(`${s}T12:00:00`);

  it('is date-driven', () => {
    expect(activeSeasons(d('2026-10-31')).map((s) => s.id)).toContain('halloween');
    expect(activeSeasons(d('2026-07-04')).map((s) => s.id)).toEqual(['summer']);
    expect(activeSeasons(d('2026-04-10'))).toEqual([]);
  });

  it('finds Hanukkah on the Hebrew calendar (2025: 15–22 Dec, 2026: 5–12 Dec)', () => {
    expect(isHanukkah(d('2025-12-18'))).toBe(true);
    expect(isHanukkah(d('2025-12-25'))).toBe(false);
    expect(isHanukkah(d('2026-12-08'))).toBe(true);
    expect(isHanukkah(d('2026-11-20'))).toBe(false);
  });

  it('limited skins sell only in season but stay owned forever', () => {
    const g = new Game(createInitialState(1, 0));
    g.state.tokens = { grind: 99, mogul: 99, chaos: 99, pixel: 0, golden: 99 };
    g.now = () => d('2026-04-10');
    expect(g.buyCosmetic('skin_halloween_ghost')).toBe(false);
    g.now = () => d('2026-10-31');
    expect(g.buyCosmetic('skin_halloween_ghost')).toBe(true);
    g.now = () => d('2026-04-10');
    expect(g.state.cosmetics.owned).toContain('skin_halloween_ghost');
    expect(g.equip('coins', 'skin_halloween_ghost')).toBe(true);
  });

  it('every season has skins and ids are unique', () => {
    const seasonal = COSMETICS.filter((c) => c.season);
    expect(new Set(seasonal.map((c) => c.season)).size).toBe(5);
    expect(new Set(COSMETICS.map((c) => c.id)).size).toBe(COSMETICS.length);
  });
});

describe('friend messages on the wire', () => {
  it('validates like / offer / deal', async () => {
    const { parseFromGuest, parseFromHost } = await import('@/net/protocol');
    expect(parseFromGuest('{"t":"like"}')).toEqual({ t: 'like' });
    expect(parseFromGuest('{"t":"offer","give":"skin_walnut","want":"skin_gold_rush","n":5}')).toEqual({ t: 'offer', give: 'skin_walnut', want: 'skin_gold_rush', n: 5, force: false });
    expect(parseFromGuest('{"t":"offer","give":"","want":"x"}')).toBeNull();
    expect(parseFromGuest('{"t":"offer","give":5,"want":"x"}')).toBeNull();
    expect(parseFromGuest(JSON.stringify({ t: 'offer', give: 'a'.repeat(65), want: 'x' }))).toBeNull();
    expect(parseFromHost('{"t":"deal","ok":true,"give":"a","want":"b"}')).toEqual({ t: 'deal', ok: true, give: 'a', want: 'b' });
    expect(parseFromHost('{"t":"deal","ok":true}')).toBeNull();
  });
});

describe('playtest2 regressions', () => {
  it('cafe and garage ignore NaN / negative time steps instead of poisoning the till', () => {
    const g = rich();
    g.buyItem('lan_lease');
    g.buyItem('cafe_pc');
    g.cafe.tick(NaN);
    g.cafe.tick(-3);
    g.garage.tick(NaN);
    expect(g.state.cafe.till).toBe(0);
    g.cafe.tick(10);
    expect(Number.isFinite(g.state.cafe.till) && g.state.cafe.till > 0).toBe(true);
    expect(g.state.garage.robotT).toBe(0);
  });

  it('template names cannot hit Object.prototype keys', () => {
    const b = createBuildState();
    expect(saveTemplate(b, '__proto__')).toBe(false);
    expect(loadTemplate(b, 'constructor')).toBe(-1);
    expect(deleteTemplate(b, 'toString')).toBe(false);
    for (let i = 0; i < MAX_TEMPLATES; i++) expect(saveTemplate(b, `t${i}`)).toBe(true);
    expect(saveTemplate(b, 'constructor')).toBe(false);
    expect(rich().loadRoom('constructor')).toBe(false);
  });
});

describe('furniture refunds', () => {
  it('refund half of what was paid, even after prices inflated (no place/remove profit)', () => {
    const g = new Game(createInitialState(1, 0));
    g.state.cash = num(1e12);
    g.state.lifetimeCash = num(1e7);
    const paid = g.furnitureCost('table');
    expect(g.placePiece({ id: 'table', x: 0, z: 0, r: 0 })).toBe(true);
    g.state.lifetimeCash = num(1e15); // prices inflate a lot
    expect(g.furnitureCost('table')).toBeGreaterThan(paid * 2);
    const before = g.state.cash.toNumber();
    expect(g.removePiece(0)).toBe(true);
    expect(g.state.cash.toNumber() - before).toBe(Math.floor(paid / 2));
  });

  it('survives a save round trip', () => {
    const g = new Game(createInitialState(1, 0));
    g.state.cash = num(1e12);
    g.placePiece({ id: 'table', x: 0, z: 0, r: 0 });
    const s = deserialize(serialize(g.state));
    expect(s.build.placed[0]!.paid).toBe(g.state.build.placed[0]!.paid);
  });
});
