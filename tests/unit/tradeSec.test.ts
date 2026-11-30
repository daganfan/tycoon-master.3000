import { describe, expect, it } from 'vitest';
import { COSMETICS } from '@/content/cosmetics';
import { Game } from '@/sim/game';
import { createInitialState } from '@/sim/state';
import { applyTrade, TradeLedger } from '@/sim/social';
import { readSave, writeSave, type SaveStore } from '@/sim/save';
import { applyGuestTrade } from '@/net/tradeStore';

const commons: string[] = COSMETICS.filter((c) => c.rarity === 'common').map((c) => c.id);

describe('trade hardening', () => {
  it('ledger nonce survives re-join and leave (no replay of old offers)', () => {
    const l = new TradeLedger();
    l.join('g', [commons[0]!]);
    expect(l.fresh('g', 5)).toBe(true);
    l.join('g', [commons[0]!]);
    expect(l.fresh('g', 5)).toBe(false);
    expect(l.fresh('g', 3)).toBe(false);
    l.leave('g');
    l.join('g', [commons[0]!]);
    expect(l.fresh('g', 5)).toBe(false);
    expect(l.fresh('g', 6)).toBe(true);
  });

  it('concurrent guest trades are serialized, none is lost', async () => {
    const data = new Map<string, string>();
    const slow = <T,>(v: T) => new Promise<T>((r) => setTimeout(() => r(v), 5));
    const store: SaveStore = {
      get: (k) => slow(data.get(k)),
      set: async (k, t) => {
        await slow(0);
        data.set(k, t);
      },
    };
    const st = createInitialState(3, 0);
    st.cosmetics.owned = [commons[0]!, commons[1]!];
    await writeSave(store, st);
    const [a, b] = await Promise.all([
      applyGuestTrade(commons[0]!, commons[2]!, true, store),
      applyGuestTrade(commons[1]!, commons[3]!, true, store),
    ]);
    expect([a, b]).toEqual([true, true]);
    const out = (await readSave(store))!;
    expect([...out.cosmetics.owned].sort()).toEqual([commons[2]!, commons[3]!].sort());
    expect(out.social.trades).toBe(2);
  });

  it('applyTrade itself refuses blocked trades unless both confirmed', () => {
    const legend = COSMETICS.find((c) => c.rarity === 'legendary')!.id;
    const mk = () => {
      const s = createInitialState(3, 0);
      s.cosmetics.owned = [commons[0]!];
      return s;
    };
    const s = mk();
    expect(applyTrade(s, commons[0]!, legend)).toBe(false);
    expect(s.cosmetics.owned).toEqual([commons[0]!]);
    expect(applyTrade(s, commons[0]!, legend, true)).toBe(true);
    expect(applyTrade(mk(), commons[0]!, commons[1]!)).toBe(true); // fair trades unchanged
  });

  it('isTycoon ignores prototype keys', () => {
    const g = new Game(createInitialState(3, 0));
    for (const k of ['__proto__', 'constructor', 'toString', 'hasOwnProperty']) expect(g.isTycoon(k), k).toBe(false);
  });
});
