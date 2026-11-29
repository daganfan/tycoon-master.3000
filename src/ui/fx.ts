/**
 * Cheap 2D feedback effects. DOM + Web Animations only: no physics, a hard cap on live elements,
 * and everything is skipped under prefers-reduced-motion.
 */
export const reducedMotion = (): boolean => typeof matchMedia === 'function' && matchMedia('(prefers-reduced-motion: reduce)').matches;

const MAX_LIVE = 24;
let live = 0;

export interface Pt {
  x: number;
  y: number;
}
export const centerOf = (el: Element): Pt => {
  const r = el.getBoundingClientRect();
  return { x: r.left + r.width / 2, y: r.top + r.height / 2 };
};

function bezier(a: Pt, c: Pt, b: Pt, t: number): Pt {
  const u = 1 - t;
  return { x: u * u * a.x + 2 * u * t * c.x + t * t * b.x, y: u * u * a.y + 2 * u * t * c.y + t * t * b.y };
}

/** Little discs that arc from `from` to `to`; `onLand(i)` fires as each one arrives. */
export function fly(layer: HTMLElement, cls: string, from: Pt, to: Pt, count: number, onLand: (i: number) => void, opts: { stagger?: number; ms?: number; lift?: number } = {}): void {
  const { stagger = 45, ms = 650, lift = 120 } = opts;
  if (reducedMotion()) {
    for (let i = 0; i < count; i++) onLand(i);
    return;
  }
  const n = Math.max(0, Math.min(count, MAX_LIVE - live));
  for (let i = n; i < count; i++) onLand(i); // over the cap: skip the visual, keep the feedback
  for (let i = 0; i < n; i++) {
    const el = document.createElement('span');
    el.className = cls;
    layer.appendChild(el);
    live++;
    const ctrl = { x: (from.x + to.x) / 2 + (i % 2 ? 40 : -40) * (0.4 + (i % 3) * 0.3), y: Math.min(from.y, to.y) - lift - (i % 4) * 10 };
    const frames = Array.from({ length: 13 }, (_, k) => {
      const t = k / 12;
      const e = t < 0.5 ? 2 * t * t : 1 - Math.pow(-2 * t + 2, 2) / 2;
      const p = bezier(from, ctrl, to, e);
      return { transform: `translate(${p.x}px, ${p.y}px) translate(-50%, -50%) scale(${1 - 0.35 * e}) rotate(${t * 540}deg)`, opacity: t > 0.92 ? 0.2 : 1 };
    });
    const a = el.animate(frames, { duration: ms, delay: i * stagger, easing: 'linear', fill: 'both' });
    a.onfinish = () => {
      el.remove();
      live--;
      onLand(i);
    };
  }
}

/** Pop a ring at a point (token earned). */
export function ring(layer: HTMLElement, at: Pt, color: string): void {
  if (reducedMotion()) return;
  const el = document.createElement('span');
  el.className = 'fx-ring';
  el.style.setProperty('--c', color);
  el.style.left = `${at.x}px`;
  el.style.top = `${at.y}px`;
  layer.appendChild(el);
  el.animate(
    [
      { transform: 'translate(-50%,-50%) scale(0.2)', opacity: 1 },
      { transform: 'translate(-50%,-50%) scale(1.6)', opacity: 0 },
    ],
    { duration: 450, easing: 'cubic-bezier(0.22,1,0.36,1)' },
  ).onfinish = () => el.remove();
}

/** Ripple from the pointer position on any HUD button. */
export function rippleOnPress(e: PointerEvent): void {
  if (reducedMotion()) return;
  const b = (e.target as Element | null)?.closest?.('#app button') as HTMLButtonElement | null;
  if (!b || b.disabled) return;
  const r = b.getBoundingClientRect();
  const d = Math.max(r.width, r.height) * 2;
  const s = document.createElement('span');
  s.className = 'ripple';
  s.style.cssText = `width:${d}px;height:${d}px;left:${e.clientX - r.left - d / 2}px;top:${e.clientY - r.top - d / 2}px`;
  b.appendChild(s);
  setTimeout(() => s.remove(), 600);
}

/** Strip emoji from sim-authored text (the HUD shows SVG icons instead). */
export const stripEmoji = (s: string): string => s.replace(/[\p{Extended_Pictographic}️‍]/gu, '').replace(/\s+/g, ' ').trim();
