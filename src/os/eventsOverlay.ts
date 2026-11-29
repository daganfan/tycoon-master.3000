import { formatCash } from '@/core/num';
import { OUTAGE_CLICKS, VIRUS_CLICKS } from '@/sim/extras/events';
import type { TycoonOS } from './os';
import type { Rect } from './ui';

/** Random-event widgets drawn on top of every screen: outage dimming, virus popups, rent notice. */

const BREAKER_SPOTS: [number, number][] = [[0.22, 0.62], [0.7, 0.7], [0.5, 0.82], [0.28, 0.8], [0.72, 0.58]];
const POPUP = { w: 300, h: 112 };

function virusRects(os: TycoonOS): Rect[] {
  const n = os.game.state.extras.events.virus;
  const out: Rect[] = [];
  for (let i = 0; i < n; i++) {
    const slot = i + (VIRUS_CLICKS - n);
    out.push({
      x: 40 + ((slot * 397) % Math.max(1, os.vw - POPUP.w - 80)),
      y: 40 + ((slot * 251) % Math.max(1, os.vh - POPUP.h - 140)),
      ...POPUP,
    });
  }
  return out;
}

const rentRect = (os: TycoonOS): Rect => ({ x: os.vw - 360, y: 10, w: 350, h: 96 });

/** Areas that catch clicks; `blockAll` means the whole screen is held up (outage). */
export function eventAreas(os: TycoonOS): { rects: Rect[]; blockAll: boolean } {
  const e = os.game.events;
  const full = { x: 0, y: 0, w: os.vw, h: os.vh };
  if (e.outage()) return { rects: [full], blockAll: true };
  const rects = e.virus() ? virusRects(os) : [];
  if (e.rentLeft() !== null) rects.push(rentRect(os));
  return { rects, blockAll: false };
}

export function drawEvents(os: TycoonOS): void {
  const ui = os.ui;
  const e = os.game.events;
  if (e.rentLeft() !== null) drawRent(os);
  if (e.virus()) {
    const n = os.game.state.extras.events.virus;
    virusRects(os).forEach((r) => {
      ui.panel(r, '#fff3f3', false);
      ui.rect({ x: r.x, y: r.y, w: r.w, h: 26 }, '#c62828', 0);
      ui.text('🦠 virus.exe', r.x + 8, r.y + 14, { size: 14, bold: true, color: '#fff' });
      ui.text('Your files are infected!', r.x + 12, r.y + 46, { size: 15, bold: true, color: '#400' });
      if (ui.button({ x: r.x + 12, y: r.y + 62, w: r.w - 24, h: 38 }, `🛡️ Clean (${n} left)`, { primary: true, size: 15 })) e.cleanVirus();
    });
  }
  if (e.outage()) {
    const n = os.game.state.extras.events.outage;
    ui.rect({ x: 0, y: 0, w: os.vw, h: os.vh }, 'rgba(0,0,0,0.78)', 0);
    ui.text('⚡ POWER OUTAGE', os.vw / 2, os.vh * 0.3, { size: 44, bold: true, color: '#ffd24a', align: 'center' });
    ui.text(`Click the breaker to flip it back on (${n} to go). It also fixes itself soon.`, os.vw / 2, os.vh * 0.3 + 44, { size: 18, color: '#ddd', align: 'center', maxWidth: os.vw - 40 });
    const [fx, fy] = BREAKER_SPOTS[(OUTAGE_CLICKS - n) % BREAKER_SPOTS.length]!;
    const b = { x: fx * os.vw - 100, y: fy * os.vh - 30, w: 200, h: 60 };
    if (ui.button(b, '🔌 Flip breaker', { color: '#e65100', size: 20 })) e.fixOutage();
  }
}

function drawRent(os: TycoonOS): void {
  const ui = os.ui;
  const e = os.game.events;
  const left = e.rentLeft() ?? 0;
  const amount = e.rentAmount();
  const urgent = left <= 60;
  const r = rentRect(os);
  ui.panel(r, urgent ? '#fff0e0' : '#fffbe6', false);
  ui.rect({ x: r.x, y: r.y, w: r.w, h: 6 }, urgent ? '#d32f2f' : '#f5b301', 0);
  const mm = `${Math.floor(left / 60)}:${String(Math.floor(left % 60)).padStart(2, '0')}`;
  ui.text(`🏠 Rent due: ${formatCash(amount)}`, r.x + 12, r.y + 26, { size: 17, bold: true, color: '#222', maxWidth: r.w - 24 });
  ui.text(`⏱ ${mm} left${urgent ? '  · PAY NOW' : ''}`, r.x + 12, r.y + 50, { size: 14, bold: true, color: urgent ? '#c62828' : '#555' });
  const afford = os.game.state.cash.gte(amount);
  if (ui.button({ x: r.x + r.w - 130, y: r.y + 38, w: 118, h: 44 }, afford ? 'Pay rent' : 'Too poor', { primary: true, disabled: !afford, size: 15 })) e.payRent();
  ui.bar({ x: r.x + 12, y: r.y + 72, w: 190, h: 8 }, left / 180, urgent ? '#d32f2f' : '#f5b301');
  os.dirty = true;
}
