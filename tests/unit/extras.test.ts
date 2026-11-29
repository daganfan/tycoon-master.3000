import { describe, expect, it } from 'vitest';
import { Game } from '@/sim/game';
import { createInitialState } from '@/sim/state';
import { num } from '@/core/num';
import { deserialize, serialize } from '@/sim/save';
import { ALBUM_SETS, COLLECTIBLES, setItems } from '@/content/collection';
import { COSMETICS } from '@/content/cosmetics';
import { DUPE_REFUND, PITY_EPIC, PITY_RARE, POINTS_PER_BOX } from '@/sim/extras/courier';
import { ADOPT_AT, FEED_COST } from '@/sim/extras/cat';
import { OUTAGE_CLICKS, RENT_PERIOD, RENT_WINDOW, VIRUS_CLICKS } from '@/sim/extras/events';
import { itemById } from '@/content/items';
import { DECOR_ITEMS } from '@/content/decor';

const fresh = (seed = 1) => {
  const g = new Game(createInitialState(seed, 0));
  g.setFlag('booted');
  g.closeApp('main', 'lemon_mogul'); // nothing earns on its own, so cash is exactly what the test sets
  return g;
};
const run = (g: Game, secs: number, step = 1) => {
  for (let t = 0; t < secs; t += step) g.tick(step);
};
const notes = (g: Game) => {
  const out: string[] = [];
  g.bus.on('notify', (n) => out.push(n.text));
  return out;
};

describe('random events', () => {
  it('stays quiet at first; outage and virus are cleared by clicking', () => {
    const g = fresh();
    run(g, 300);
    expect(g.events.outage() || g.events.virus()).toBe(false);
    const s = g.state.extras.events;
    s.outage = OUTAGE_CLICKS;
    for (let i = 0; i < OUTAGE_CLICKS - 1; i++) expect(g.events.fixOutage()).toBe(true);
    expect(g.events.outage()).toBe(true);
    g.events.fixOutage();
    expect(g.events.outage()).toBe(false);
    expect(g.events.fixOutage()).toBe(false);
    s.virus = VIRUS_CLICKS;
    for (let i = 0; i < VIRUS_CLICKS; i++) g.events.cleanVirus();
    expect(g.events.virus()).toBe(false);
  });

  it('a random event does eventually start, and is rare', () => {
    const g = fresh();
    g.state.cash = num(0); // below the rent threshold: only random events can fire
    const n = notes(g);
    run(g, 3600, 5);
    const hits = n.filter((t) => t.includes('Power outage') || t.includes('Computer virus')).length;
    expect(hits).toBeGreaterThanOrEqual(1);
    expect(hits).toBeLessThanOrEqual(8);
  });

  it('events time out on their own and never survive a reload', () => {
    const g = fresh();
    g.state.extras.events.outage = 3;
    g.state.extras.events.outageEnds = g.state.time + 30;
    run(g, 40);
    expect(g.events.outage()).toBe(false);
    g.state.extras.events.virus = 2;
    const g2 = new Game(deserialize(serialize(g.state)));
    expect(g2.events.virus()).toBe(false);
  });

  it('does nothing before the PC is booted', () => {
    const g = new Game(createInitialState(1, 0));
    run(g, 5000, 5);
    expect(g.state.extras.events.rentDue).toBe('');
    expect(g.state.extras.events.next).toBe(0);
  });

  it('noise from mayhem makes the neighbour complain (with a cooldown)', () => {
    const g = fresh();
    const n = notes(g);
    g.events.addNoise(10);
    g.tick(1);
    expect(n.some((t) => t.includes('neighbour'))).toBe(true);
    expect(g.state.counters.complaints).toBe(1);
    g.events.addNoise(10);
    g.tick(1);
    expect(g.state.counters.complaints).toBe(1);
  });

  it('rent: warns, can be paid, and a missed payment costs at most 10% of cash', () => {
    const g = fresh();
    const n = notes(g);
    g.state.cash = num(1000);
    run(g, RENT_PERIOD + 1);
    expect(g.events.rentLeft()).not.toBeNull();
    expect(g.events.rentAmount().toNumber()).toBe(50);
    expect(n.some((t) => t.includes('rent is due'))).toBe(true);
    expect(g.events.payRent()).toBe(true);
    expect(g.state.cash.toNumber()).toBeLessThanOrEqual(950.1);
    expect(g.events.rentLeft()).toBeNull();
    // Next period: ignore it and watch the warnings.
    g.state.cash = num(1000);
    run(g, RENT_PERIOD + 1);
    expect(g.events.rentLeft()).not.toBeNull();
    n.length = 0;
    run(g, RENT_WINDOW - 30);
    expect(n.some((t) => t.includes('1 minute'))).toBe(true);
    run(g, 40);
    expect(n.some((t) => t.includes('took'))).toBe(true);
    expect(g.events.rentLeft()).toBeNull();
    expect(g.state.cash.toNumber()).toBeGreaterThanOrEqual(900 - 1);
  });

  it('rent is waived when broke and cannot be paid without cash', () => {
    const g = fresh();
    g.state.cash = num(10);
    run(g, RENT_PERIOD + 1);
    expect(g.events.rentLeft()).toBeNull();
    g.state.extras.events.rentDue = '500';
    g.state.extras.events.rentDeadline = g.state.time + 100;
    expect(g.events.payRent()).toBe(false);
  });
});

describe('courier packages', () => {
  it('delivers a box after enough progress and opens it for a skin/modifier', () => {
    const g = fresh();
    const n = notes(g);
    g.courier.addPoints(POINTS_PER_BOX);
    expect(g.courier.boxes).toBe(1);
    expect(n.some((t) => t.includes('courier'))).toBe(true);
    const r = g.courier.open()!;
    expect(COSMETICS.some((c) => c.id === r.cosmetic.id)).toBe(true);
    expect(g.state.cosmetics.owned).toContain(r.cosmetic.id);
    expect(g.courier.boxes).toBe(0);
    expect(g.courier.open()).toBeNull();
  });

  it('cannot be bought: cash never changes when opening', () => {
    const g = fresh();
    g.state.cash = num(777);
    g.courier.addPoints(POINTS_PER_BOX * 3);
    for (let i = 0; i < 3; i++) g.courier.open();
    expect(g.state.cash.toNumber()).toBe(777);
  });

  it('play time and trophies feed the progress', () => {
    const g = fresh();
    const before = g.state.extras.courier.points;
    g.courier.tick(600);
    expect(g.state.extras.courier.points).toBeCloseTo(before + 1, 5);
    g.bus.emit('achievement', { id: 'x', name: 'x', icon: 'x', secret: false });
    expect(g.state.extras.courier.points).toBeCloseTo(before + 1 + 3, 5);
  });

  it('pity timers guarantee a rare within PITY_RARE boxes and an epic within PITY_EPIC', () => {
    for (let seed = 1; seed <= 20; seed++) {
      const g = fresh(seed);
      let sinceRare = 0;
      let sinceEpic = 0;
      for (let i = 0; i < 40; i++) {
        g.state.cosmetics.owned = []; // keep fresh drops available so pity is the thing under test
        g.courier.addPoints(POINTS_PER_BOX);
        const r = g.courier.open()!;
        const rank = ['common', 'rare', 'epic', 'legendary', 'glitched'].indexOf(r.cosmetic.rarity);
        sinceRare = rank >= 1 ? 0 : sinceRare + 1;
        sinceEpic = rank >= 2 ? 0 : sinceEpic + 1;
        expect(sinceRare).toBeLessThan(PITY_RARE);
        expect(sinceEpic).toBeLessThan(PITY_EPIC);
      }
    }
  });

  it('duplicates are converted to tokens instead of being granted twice', () => {
    const g = fresh();
    g.state.cosmetics.owned = COSMETICS.map((c) => c.id);
    const before = { ...g.state.tokens };
    g.courier.addPoints(POINTS_PER_BOX);
    const r = g.courier.open()!;
    expect(r.cosmetic.dupe).toBe(true);
    expect(g.state.cosmetics.owned.filter((id) => id === r.cosmetic.id)).toHaveLength(1);
    for (const [t, v] of Object.entries(DUPE_REFUND[r.cosmetic.rarity])) {
      expect(g.state.tokens[t as keyof typeof before]).toBe(before[t as keyof typeof before] + v);
    }
  });
});

describe('room cat', () => {
  it('needs a little progress before it can be adopted', () => {
    const g = fresh();
    expect(g.cat.adopt()).toBe(false);
    g.state.lifetimeCash = num(ADOPT_AT);
    expect(g.cat.adopt()).toBe(true);
    expect(g.cat.bonus()).toBe(1);
  });

  it('gives a vibe bonus while fed and loses it when hungry; feeding costs cash', () => {
    const g = fresh();
    g.state.lifetimeCash = num(ADOPT_AT);
    g.state.cash = num(100);
    g.cat.adopt();
    expect(g.stat('vibe')).toBe(1);
    run(g, 700, 5);
    expect(g.cat.hungry()).toBe(true);
    expect(g.stat('vibe')).toBe(0);
    expect(g.cat.feed()).toBe(true);
    expect(g.state.cash.toNumber()).toBe(100 - FEED_COST);
    expect(g.stat('vibe')).toBe(1);
    g.state.cash = num(0);
    expect(g.cat.canFeed()).toBe(false);
  });

  it('survives rebuildStats and a save round-trip', () => {
    const g = fresh();
    g.state.lifetimeCash = num(ADOPT_AT);
    g.cat.adopt();
    g.rebuildStats();
    expect(g.stat('vibe')).toBe(1);
    const g2 = new Game(deserialize(serialize(g.state)));
    expect(g2.cat.adopted).toBe(true);
    expect(g2.stat('vibe')).toBe(1);
  });

  it('only jumps on the desk when the desk spot is clear, and leaves when it is not', () => {
    const g = fresh();
    g.state.lifetimeCash = num(ADOPT_AT);
    g.cat.adopt();
    const seen = new Set<string>();
    for (let i = 0; i < 4000; i++) {
      g.cat.deskClear = false;
      g.cat.step(0.5);
      seen.add(g.cat.mode);
    }
    expect(seen.has('desk')).toBe(false);
    let onDesk = false;
    for (let i = 0; i < 4000 && !onDesk; i++) {
      g.cat.deskClear = true;
      g.cat.step(0.5);
      onDesk = g.cat.mode === 'desk';
    }
    expect(onDesk).toBe(true);
    g.cat.deskClear = false; // something was put there
    g.cat.step(0.1);
    expect(g.cat.mode).not.toBe('desk');
  });

  it('heads for the bowl when hungry', () => {
    const g = fresh();
    g.state.lifetimeCash = num(ADOPT_AT);
    g.cat.adopt();
    g.state.extras.cat.fed = 0;
    g.cat.deskClear = true;
    for (let i = 0; i < 60; i++) {
      g.cat.step(1);
      g.cat.deskClear = true;
    }
    expect(g.cat.anchor).toBe('bowl');
  });
});

describe('collection album', () => {
  it('has consistent content: unique ids and three sets', () => {
    expect(new Set(COLLECTIBLES.map((c) => c.id)).size).toBe(COLLECTIBLES.length);
    for (const s of ALBUM_SETS) expect(setItems(s.id).length).toBeGreaterThanOrEqual(6);
  });

  it('counts duplicates and completes a set for a permanent bonus', () => {
    const g = fresh();
    const n = notes(g);
    const ducks = setItems('ducks');
    expect(g.album.add(ducks[0]!.id)!.isNew).toBe(true);
    expect(g.album.add(ducks[0]!.id)!.isNew).toBe(false);
    expect(g.album.count(ducks[0]!.id)).toBe(2);
    expect(g.album.progress('ducks').have).toBe(1);
    expect(g.stat('vibe')).toBe(0);
    for (const d of ducks) g.album.add(d.id);
    expect(g.album.setDone('ducks')).toBe(true);
    expect(g.stat('vibe')).toBe(1);
    expect(n.some((t) => t.includes('Set complete'))).toBe(true);
    g.rebuildStats();
    expect(g.stat('vibe')).toBe(1);
    expect(g.album.add('nope')).toBeNull();
  });

  it('coin and junk set bonuses touch exchange rate and shop discount', () => {
    const g = fresh();
    const rate = g.stat('exchange.rate');
    for (const c of setItems('coins')) g.album.add(c.id);
    expect(g.stat('exchange.rate')).toBeCloseTo(rate * 1.05);
    for (const c of setItems('junk')) g.album.add(c.id);
    expect(g.stat('shop.discount')).toBeCloseTo(0.97);
  });

  it('roll prefers items the player does not have yet', () => {
    const g = fresh();
    const all = setItems('ducks');
    const missing = all.filter((d) => d.rarity === 'common')[0]!;
    for (const d of all) if (d.id !== missing.id) g.album.add(d.id);
    let hits = 0;
    for (let i = 0; i < 200; i++) if (g.album.roll('common', 'ducks').id === missing.id) hits++;
    // The common tier has one missing item, so every common roll lands on it.
    expect(hits).toBeGreaterThan(80);
  });

  it('survives a save round-trip and ignores junk in a hand-edited save', () => {
    const g = fresh();
    g.album.add('duck_classic');
    g.album.add('duck_classic');
    const raw = JSON.parse(serialize(g.state));
    raw.extras.album.bogus = 'x';
    const g2 = new Game(deserialize(JSON.stringify(raw)));
    expect(g2.album.count('duck_classic')).toBe(2);
    expect(g2.state.extras.album.bogus).toBeUndefined();
  });
});

describe('streaming', () => {
  const decor = DECOR_ITEMS[0]!.id;

  it('earns nothing until live, with the app open, and the PC on', () => {
    const g = fresh();
    run(g, 10);
    expect(g.state.cash.toNumber()).toBe(0);
    g.stream.setLive(true);
    run(g, 10);
    expect(g.state.cash.toNumber()).toBe(0); // app not open
    g.openApp('main', 'stream');
    expect(g.stream.appOpen()).toBe(true);
    run(g, 10);
    expect(g.state.cash.toNumber()).toBeGreaterThan(0);
    expect(g.state.extras.stream.seconds).toBeCloseTo(10);
  });

  it('a more decorated room brings more viewers and income', () => {
    const g = fresh();
    g.openApp('main', 'stream');
    g.stream.setLive(true);
    const v0 = g.stream.viewers();
    const i0 = g.stream.incomePerSec();
    expect(itemById(decor)?.category).toBe('decor');
    g.state.items[decor] = 3;
    expect(g.stream.decorScore()).toBe(3);
    expect(g.stream.viewers()).toBeGreaterThan(v0);
    expect(g.stream.incomePerSec()).toBeGreaterThan(i0);
  });

  it('gains followers over time and persists', () => {
    const g = fresh();
    g.openApp('main', 'stream');
    g.stream.setLive(true);
    g.state.items[decor] = 5;
    run(g, 600, 5);
    expect(g.stream.followers()).toBeGreaterThan(5);
    const g2 = new Game(deserialize(serialize(g.state)));
    expect(g2.stream.followers()).toBe(g.stream.followers());
  });
});

describe('extras save data', () => {
  it('old saves without extras load with defaults', () => {
    const g = fresh();
    const raw = JSON.parse(serialize(g.state));
    delete raw.extras;
    const g2 = new Game(deserialize(JSON.stringify(raw)));
    expect(g2.state.extras.courier.boxes).toBe(0);
    expect(g2.cat.adopted).toBe(false);
    expect(g2.state.extras.album).toEqual({});
  });
});
