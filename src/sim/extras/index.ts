import { createCat, type CatState } from './cat';
import { createCourier, type CourierState } from './courier';
import { createEvents, type EventsState } from './events';
import { createStream, type StreamState } from './stream';
import type { AlbumState } from './album';

/** Save data for the "fun" systems (events, packages, cat, album, streaming). */
export interface ExtrasState {
  events: EventsState;
  courier: CourierState;
  cat: CatState;
  album: AlbumState;
  stream: StreamState;
}

export const createExtras = (): ExtrasState => ({
  events: createEvents(), courier: createCourier(), cat: createCat(), album: {}, stream: createStream(),
});

/** Fill in anything missing from an older or hand-edited save. */
export function mergeExtras(raw: Partial<ExtrasState> | undefined): ExtrasState {
  const d = createExtras();
  const album: AlbumState = {};
  for (const [k, v] of Object.entries(raw?.album ?? {})) if (typeof v === 'number' && v > 0) album[k] = Math.floor(v);
  return {
    events: { ...d.events, ...raw?.events },
    courier: { ...d.courier, ...raw?.courier },
    cat: { ...d.cat, ...raw?.cat },
    album,
    stream: { ...d.stream, ...raw?.stream },
  };
}
