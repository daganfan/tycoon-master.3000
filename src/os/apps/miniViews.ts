import type { TycoonRuntime } from '@/sim/types';
import { tycoonById } from '@/sim/tycoons';
import { FLAVORS } from '@/sim/tycoons/penguinIceCream';
import type { TycoonOS } from '../os';
import type { Rect, Ui } from '../ui';

type View = (ui: Ui, r: Rect, rt: TycoonRuntime, os: TycoonOS) => void;

/** Extra buttons per game (besides the primary one): [action id, label, arg]. */
const EXTRA: Record<string, [string, string, number?][]> = {
  garden_gnome_empire: [['polish', '✨ Polish']],
  cloud_farm: [['vent', '❄️ Vent heat']],
  haunted_hotel: [['dial', '➖ Less scary', -1], ['dial', '➕ Scarier', 1]],
  spaghetti_logistics: [['send', '🚚 Send truck now']],
  penguin_ice_cream: FLAVORS.map((f, i) => ['scoop', `🍦 ${f}`, i] as [string, string, number]),
};

/** One shared look for the games that only need a status panel and a few buttons. */
function miniView(ui: Ui, r: Rect, rt: TycoonRuntime, os: TycoonOS): void {
  const def = tycoonById(rt.id);
  ui.gradient(r, def.color, '#1b1b2a');
  ui.emoji(def.icon, r.x + 40, r.y + 44, 44);
  ui.text(def.name, r.x + 76, r.y + 36, { size: 20, bold: true, color: '#fff', maxWidth: r.w - 90 });
  ui.text(def.tagline, r.x + 76, r.y + 58, { size: 12, color: 'rgba(255,255,255,0.85)', maxWidth: r.w - 90 });
  const lines = def.summary?.(rt.state, rt) ?? [];
  lines.forEach((l, i) => ui.text(l, r.x + 18, r.y + 100 + i * 24, { size: 15, bold: true, color: '#fff', maxWidth: r.w - 36 }));
  const primary = def.actions.find((a) => a.primary)!;
  const bw = Math.min(210, r.w - 20);
  if (ui.button({ x: r.x + r.w - bw - 10, y: r.y + r.h - 106, w: bw, h: 96 }, primary.label, { primary: true, size: 20 })) os.game.action(rt.id, primary.id);
  const extra = EXTRA[rt.id] ?? [];
  const ew = Math.min(170, (r.w - bw - 40) / Math.max(1, extra.length));
  extra.forEach(([id, label, arg], i) => {
    if (ui.button({ x: r.x + 10 + i * (ew + 6), y: r.y + r.h - 56, w: ew, h: 46 }, label, { size: 13 })) os.game.action(rt.id, id, arg);
  });
}

export const MINI_VIEWS: Record<string, View> = Object.fromEntries(
  ['bee_and_breakfast', 'garden_gnome_empire', 'yard_sale_kingpin', 'cloud_farm', 'haunted_hotel', 'spaghetti_logistics', 'penguin_ice_cream', 'dino_daycare'].map((id) => [id, miniView]),
);
