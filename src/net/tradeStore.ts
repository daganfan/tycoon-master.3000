import { IdbStore, readSave, writeSave } from '@/sim/save';
import { applyTrade, tradable } from '@/sim/social';

/**
 * A visitor's own save is never loaded while visiting (the room on screen is the host's).
 * Trading is the one exception: it reads the visitor's own save, swaps one cosmetic and writes it back.
 */
const store = (): IdbStore | null => {
  try {
    return new IdbStore();
  } catch {
    return null;
  }
};

/** Cosmetics the visitor could give away right now. */
export async function ownTradables(): Promise<string[]> {
  const s = store();
  const state = s && (await readSave(s).catch(() => undefined));
  return state ? tradable(state) : [];
}

/** Swap `give` for `want` in the visitor's own save. False if it is no longer legal (nothing is changed then). */
export async function applyGuestTrade(give: string, want: string): Promise<boolean> {
  const s = store();
  const state = s && (await readSave(s).catch(() => undefined));
  if (!s || !state || !applyTrade(state, give, want)) return false;
  await writeSave(s, state);
  return true;
}
