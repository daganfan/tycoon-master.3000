/** Tiny DOM effects (no 3D, no physics): cash flying to the wallet and the "BELT JAMMED" banner. */

export interface Pt {
  x: number;
  y: number;
}

/** Point on a quadratic arc from a to b that bows upward; t in 0..1. */
export function arcPoint(a: Pt, b: Pt, t: number): Pt {
  const c = { x: (a.x + b.x) / 2, y: Math.min(a.y, b.y) - 120 };
  const u = 1 - t;
  return { x: u * u * a.x + 2 * u * t * c.x + t * t * b.x, y: u * u * a.y + 2 * u * t * c.y + t * t * b.y };
}

/** Number of flying coin sprites for a payout (3..8, grows with the amount). */
export function coinCount(amount: number): number {
  return Math.max(3, Math.min(8, Math.round(2 + Math.log10(Math.max(1, amount)))));
}

export function flyCash(from: Pt, amount: number, reduced: boolean): void {
  if (typeof document === 'undefined' || reduced) return;
  const wallet = document.querySelector('[data-testid="hud-cash"]')?.getBoundingClientRect();
  const to = wallet ? { x: wallet.left + 30, y: wallet.top + wallet.height / 2 } : { x: 60, y: 40 };
  for (let i = 0; i < coinCount(amount); i++) {
    const el = document.createElement('div');
    el.textContent = '🪙';
    el.style.cssText = 'position:fixed;left:0;top:0;z-index:60;pointer-events:none;font-size:22px;will-change:transform,opacity;';
    document.body.appendChild(el);
    const start = { x: from.x + (Math.random() - 0.5) * 40, y: from.y + (Math.random() - 0.5) * 20 };
    const frames = [0, 0.25, 0.5, 0.75, 1].map((t) => {
      const p = arcPoint(start, to, t);
      return { transform: `translate(${p.x}px, ${p.y}px) scale(${1 - t * 0.4})`, opacity: t > 0.9 ? 0.2 : 1 };
    });
    const a = el.animate(frames, { duration: 650, delay: i * 45, easing: 'ease-in', fill: 'backwards' });
    a.onfinish = () => el.remove();
  }
}

export function showBanner(text: string, reduced: boolean): void {
  if (typeof document === 'undefined') return;
  const el = document.createElement('div');
  el.textContent = `🦆 ${text}`;
  el.style.cssText =
    'position:fixed;left:50%;top:18%;transform:translateX(-50%);z-index:60;pointer-events:none;padding:8px 18px;border-radius:8px;' +
    'font:800 24px system-ui,sans-serif;letter-spacing:2px;color:#fff;background:rgba(200,40,40,.9);';
  document.body.appendChild(el);
  const a = el.animate(
    reduced ? [{ opacity: 1 }, { opacity: 1 }, { opacity: 0 }] : [{ opacity: 0, top: '22%' }, { opacity: 1, top: '18%', offset: 0.12 }, { opacity: 1 }, { opacity: 0 }],
    { duration: 1800 },
  );
  a.onfinish = () => el.remove();
}
