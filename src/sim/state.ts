import { ZERO } from '@/core/num';
import type { GameState } from './types';
import { createGarageState } from './garage/factory';
import { createDesk } from './desk';
import { createCasino } from './casino/casino';
import { createExtras } from './extras';
import { createCafeState } from './cafe';
import { createBuildState } from './build';
import { createSocialState } from './social';

export const SAVE_VERSION = 6;

/** Starting exchange rate (internal money → Cash) before any upgrades. */
export const BASE_EXCHANGE = 0.3;

export const BASE_STATS: Record<string, number> = {
  'click.power': 1,
  'tycoon.speed': 1,
  /** Background slots: minimized games that keep running (screens/windows are separate). */
  slots: 0,
  /** Internal game money → Cash. Starts low; skills, gear and vibe raise it. */
  'exchange.rate': BASE_EXCHANGE,
  vibe: 0,
  'grind.threshold': 240,
  'magnet.radius': 1.5,
  'offline.cap': 2 * 3600,
  'offline.rate': 0.5,
  'shop.discount': 1,
  /** Multiplier on Chaos Meter points. */
  'chaos.mult': 1,
  /** Seconds before the same kind of mayhem with the same object counts again. */
  'chaos.cooldown': 10,
  /** Multiplier on how fast "you did that already" fatigue wears off. */
  'chaos.decay': 1,
  /** Multiplier on the meter size needed per Chaos Token. */
  'chaos.need': 1,
  'chaos.topple': 1,
  'chaos.ragdoll': 1,
  'crit.chance': 0,
  'crit.mult': 1,
  'macro.rate': 1,
  'os.speed': 1,
  'coin.bounce': 0.3,
  'pickup.mult': 1,
  'cosmetic.slots': 1,
  'cosmetic.discount': 1,
  'os.tier': 0,
  /** Factory: item value multiplier, dropper speed multiplier, Robo-Helper interval multiplier. */
  /** Casino Luck level (0..5): +0.4 pp RTP each, capped at 99%. */
  luck: 0,
  'garage.mult': 1,
  'garage.speed': 1,
  'garage.robot': 1,
  /** LAN Café: fee per session and customer arrival multipliers. */
  'cafe.fee': 1,
  'cafe.demand': 1,
};

export function createInitialState(seed = Date.now() >>> 0, now = Date.now()): GameState {
  return {
    version: SAVE_VERSION,
    rngState: seed,
    time: 0,
    lastSaved: now,
    cash: ZERO,
    lifetimeCash: ZERO,
    floorCash: ZERO,
    tokens: { grind: 0, mogul: 0, chaos: 0, pixel: 0, golden: 0 },
    nodes: ['root'],
    items: {},
    tycoons: {},
    cosmetics: { owned: [], equipped: {} },
    counters: {},
    quests: [],
    flags: [],
    settings: { comfort: 1, volume: 0.6, wallpaper: 0, reducedMotion: false, quality: 'auto', camMode: 'third', mouseSens: 1, invertY: false, fov: 60, headBob: false, physicalCash: false },
    layout: {},
    garage: createGarageState(),
    desk: createDesk(),
    achievements: [],
    casino: createCasino(),
    extras: createExtras(),
    cafe: createCafeState(),
    build: createBuildState(),
    social: createSocialState(),
  };
}
