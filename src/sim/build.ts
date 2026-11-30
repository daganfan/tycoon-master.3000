import { furnitureById } from '@/content/furniture';

/** Build mode: furniture on a grid (the Café Lounge plot), plus saved room templates. */
export const GRID = { cols: 16, rows: 12, cell: 0.5 } as const;
export const MAX_PIECES = 60;
export const MAX_TEMPLATES = 5;

/** One placed piece: top-left cell, rotation (0 or 1 = quarter turn). */
export interface Placed {
  id: string;
  x: number;
  z: number;
  r: 0 | 1;
  /** Cash actually paid for this piece (refunds are half of it, never more: prices inflate). */
  paid?: number;
}

export interface BuildState {
  placed: Placed[];
  templates: Record<string, Placed[]>;
}

export const createBuildState = (): BuildState => ({ placed: [], templates: {} });

/** Footprint in cells after rotation, or null for an unknown piece. */
export function footprint(id: string, r: 0 | 1): { w: number; d: number } | null {
  const f = furnitureById(id);
  return f ? (r ? { w: f.d, d: f.w } : { w: f.w, d: f.d }) : null;
}

const overlap = (a: Placed, b: Placed): boolean => {
  const fa = footprint(a.id, a.r)!;
  const fb = footprint(b.id, b.r)!;
  return a.x < b.x + fb.w && b.x < a.x + fa.w && a.z < b.z + fb.d && b.z < a.z + fa.d;
};

/** Valid if known, whole-cell, inside the grid and not touching another piece (rugs may sit under anything). */
export function canPlace(b: BuildState, p: Placed, ignore = -1): boolean {
  const f = footprint(p.id, p.r);
  if (!f || !Number.isInteger(p.x) || !Number.isInteger(p.z)) return false;
  if (p.x < 0 || p.z < 0 || p.x + f.w > GRID.cols || p.z + f.d > GRID.rows) return false;
  if (ignore < 0 && b.placed.length >= MAX_PIECES) return false;
  return b.placed.every((q, i) => i === ignore || p.id === 'rug' || q.id === 'rug' || !overlap(p, q));
}

export function place(b: BuildState, p: Placed): boolean {
  if (!canPlace(b, p)) return false;
  b.placed.push({ id: p.id, x: p.x, z: p.z, r: p.r });
  return true;
}

/** Index of the topmost piece covering a cell, or -1. */
export function pieceAt(b: BuildState, x: number, z: number): number {
  for (let i = b.placed.length - 1; i >= 0; i--) {
    const p = b.placed[i]!;
    const f = footprint(p.id, p.r)!;
    if (x >= p.x && x < p.x + f.w && z >= p.z && z < p.z + f.d) return i;
  }
  return -1;
}

export function remove(b: BuildState, index: number): boolean {
  if (index < 0 || index >= b.placed.length) return false;
  b.placed.splice(index, 1);
  return true;
}

export function move(b: BuildState, index: number, x: number, z: number, r?: 0 | 1): boolean {
  const cur = b.placed[index];
  if (!cur) return false;
  const next: Placed = { id: cur.id, x, z, r: r ?? cur.r };
  if (cur.paid !== undefined) next.paid = cur.paid; // moving must not forfeit the refund value
  if (!canPlace(b, next, index)) return false;
  b.placed[index] = next;
  return true;
}

const cleanName = (n: string): string => n.replace(/[^\p{L}\p{N} _-]/gu, '').trim().slice(0, 20);

/** Save the current layout under a name (overwrites the same name; at most MAX_TEMPLATES). */
export function saveTemplate(b: BuildState, name: string): boolean {
  const n = cleanName(name);
  if (!n || n === '__proto__' || (!Object.hasOwn(b.templates, n) && Object.keys(b.templates).length >= MAX_TEMPLATES)) return false;
  b.templates[n] = b.placed.map(({ id, x, z, r }) => ({ id, x, z, r }));
  return true;
}

/** Replace the room with a template. Pieces that no longer fit are skipped. Returns how many were placed. */
export function loadTemplate(b: BuildState, name: string): number {
  const t = Object.hasOwn(b.templates, name) ? b.templates[name] : undefined;
  if (!t) return -1;
  b.placed = [];
  for (const p of t) place(b, p);
  return b.placed.length;
}

export function deleteTemplate(b: BuildState, name: string): boolean {
  if (!Object.hasOwn(b.templates, name)) return false;
  delete b.templates[name];
  return true;
}

/** Rebuild a loaded build state: drops unknown / out-of-grid / overlapping pieces and junk `paid` values. */
export function sanitizeBuild(raw: Partial<BuildState> | undefined): BuildState {
  const out = createBuildState();
  for (const p of Array.isArray(raw?.placed) ? raw.placed : []) {
    if (!p || typeof p.id !== 'string' || (p.r !== 0 && p.r !== 1) || !canPlace(out, p)) continue;
    const piece: Placed = { id: p.id, x: p.x, z: p.z, r: p.r };
    if (typeof p.paid === 'number' && Number.isFinite(p.paid) && p.paid >= 0) piece.paid = p.paid;
    out.placed.push(piece);
  }
  const t = raw?.templates;
  if (t && typeof t === 'object') for (const [k, v] of Object.entries(t)) if (Array.isArray(v) && Object.keys(out.templates).length < MAX_TEMPLATES) out.templates[k] = v.filter((q) => !!q && typeof q.id === 'string');
  return out;
}
