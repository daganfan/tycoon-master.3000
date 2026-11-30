import type { QuestDef } from '@/sim/types';
import { GARAGE_QUESTS } from './garageQuests';

const c = (s: { counters: Record<string, number> }, k: string): number => s.counters[k] ?? 0;
type Items = { items: Record<string, number> };
const ownedDecor = (s: Items): number => Object.entries(s.items).reduce((n, [id, k]) => (id.startsWith('jm_') ? n + k : n), 0);
const ownedGear = (s: Items): number => Object.entries(s.items).reduce((n, [id, k]) => (id.startsWith('jm_') || id === 'garage_key' ? n : n + k), 0);

/** Onboarding objectives (GDD §9), delivered as Mom's sticky notes / Mail. */
export const QUESTS: QuestDef[] = [
  { id: 'q_boot', title: 'Rent due. -Mom', text: 'Boot up the crusty PC (walk to the desk and press E).', reward: 0,
    done: (s) => s.flags.includes('booted') },
  { id: 'q_first_sale', title: 'First customer', text: 'Sell your first cup in Lemon Mogul.', reward: 2,
    done: (s) => (s.tycoons.lemon_mogul?.lifetime ?? 0) > 0 },
  { id: 'q_cash_out', title: 'Make it rain', text: 'Cash out from Lemon Mogul. Money comes out of the PC!', reward: 0,
    done: (s) => c(s, 'cashouts') >= 1 },
  { id: 'q_collect', title: 'Bank it', text: 'Cash out from your games 20 times.', reward: 5,
    done: (s) => c(s, 'coinsCollected') >= 20 },
  { id: 'q_monitor', title: 'Upgrade time', text: 'Buy a Second-hand Monitor in eBuy: +1 screen, so you can run another game at once.', reward: 10,
    done: (s) => (s.items.used_monitor ?? 0) >= 1 },
  { id: 'q_node', title: 'Skill issue', text: 'Buy your first skill tree node (press T).', reward: 15,
    done: (s) => s.nodes.length > 1 },
  { id: 'q_duck', title: 'Diversify', text: 'Install Rubber Duck Works from the App Store.', reward: 25,
    done: (s) => s.tycoons.rubber_duck_works !== undefined },
  { id: 'q_chaos', title: 'Mayhem pays', text: 'Fill the Chaos Meter (knock stuff over, cause coin avalanches, take a real fall) to earn a Chaos Token.', reward: 40,
    done: (s) => c(s, 'chaosEarned') >= 1 || s.tokens.chaos > 0 },
  { id: 'q_socks', title: 'Sock it to them', text: 'Install Sock Syndicate from the App Store ($1,200).', reward: 150,
    done: (s) => s.tycoons.sock_syndicate !== undefined },
  // Stepping stones in the long stretch before Couch Coin Mining. A save that is already past a later quest skips them.
  { id: 'q_gear', title: 'Gear up', text: 'Own 30 pieces of gear from eBuy (every one boosts your games).', reward: 250,
    done: (s) => ownedGear(s) >= 30 || s.quests.includes('q_couch') },
  { id: 'q_nodes', title: 'Specialist', text: 'Buy 11 skill tree nodes (press T).', reward: 400,
    done: (s) => s.nodes.length >= 12 || s.quests.includes('q_couch') },
  { id: 'q_couch', title: 'Dig deep', text: 'Install Couch Coin Mining from the App Store ($20,000).', reward: 600,
    done: (s) => s.tycoons.couch_coin_mining !== undefined },
  { id: 'q_decor', title: 'Make it yours', text: 'Buy 3 decorations from Junk Mart.', reward: 1500,
    done: (s) => ownedDecor(s) >= 3 || (s.items.garage_key ?? 0) >= 1 },
  { id: 'q_garage', title: 'Moving out', text: 'Save up for the Garage Key.', reward: 0,
    done: (s) => (s.items.garage_key ?? 0) >= 1 },
  ...GARAGE_QUESTS,
];
