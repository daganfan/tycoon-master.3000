import { formatCash } from '@/core/num';
import { ALBUM_SETS, setItems } from '@/content/collection';
import { cosmeticById } from '@/content/cosmetics';
import { collectibleById } from '@/content/collection';
import { FED_MAX, FEED_COST } from '@/sim/extras/cat';
import { PITY_EPIC, PITY_RARE, POINTS_PER_BOX, type BoxResult } from '@/sim/extras/courier';
import type { OsApp } from '../os';
import type { Rect, Ui } from '../ui';

const RARITY_COLOR: Record<string, string> = { common: '#8a8f98', rare: '#3d95ff', epic: '#a259ff', legendary: '#f5b301', glitched: '#ff3d8b' };
const TOKEN_ICON: Record<string, string> = { grind: '🟢', mogul: '🔵', chaos: '🟠', pixel: '🟣', golden: '🟡' };

const section = (ui: Ui, r: Rect, y: number, title: string): void => {
  ui.text(title, r.x, y, { size: 18, bold: true });
};

/* ---------------- Packages ---------------- */

let lastBox: BoxResult | null = null;

const packages: OsApp = {
  id: 'packages',
  title: 'Packages',
  icon: '📦',
  draw(ui, r, os) {
    const g = os.game;
    const c = g.state.extras.courier;
    section(ui, r, r.y + 16, '📦 Courier Packages');
    ui.paragraph('Earned by playing: trophies, quests, level-ups, fixing problems and time well spent. They cannot be bought.', { x: r.x, y: r.y + 30, w: r.w, h: 40 }, 13, ui.theme.muted, 2);
    ui.text(`Next delivery`, r.x, r.y + 86, { size: 14 });
    ui.bar({ x: r.x + 130, y: r.y + 78, w: r.w - 130, h: 16 }, c.points / POINTS_PER_BOX, '#f5b301');
    ui.text(`Waiting at the door: ${c.boxes}`, r.x, r.y + 116, { size: 16, bold: true });
    ui.text(`Rare guaranteed in ${Math.max(0, PITY_RARE - c.pity)} · Epic guaranteed in ${Math.max(0, PITY_EPIC - c.pityEpic)} boxes`, r.x, r.y + 138, { size: 12, color: ui.theme.muted, maxWidth: r.w });
    if (ui.button({ x: r.x, y: r.y + 154, w: Math.min(260, r.w), h: 44 }, c.boxes ? '📦 Open a package' : 'No packages yet', { primary: true, disabled: !c.boxes, size: 17 })) lastBox = g.courier.open();
    if (!lastBox) return;
    const cos = cosmeticById(lastBox.cosmetic.id);
    const res = { x: r.x, y: r.y + 214, w: r.w, h: 112 };
    ui.rect(res, 'rgba(0,0,0,0.08)', 8);
    const col = RARITY_COLOR[lastBox.cosmetic.rarity] ?? '#888';
    ui.rect({ x: res.x, y: res.y, w: 6, h: res.h }, col, 3);
    ui.text(`${cos?.name ?? lastBox.cosmetic.id}`, res.x + 18, res.y + 24, { size: 18, bold: true, maxWidth: res.w - 30 });
    ui.text(`${lastBox.cosmetic.rarity.toUpperCase()} ${cos?.kind ?? ''}`, res.x + 18, res.y + 46, { size: 13, bold: true, color: col });
    if (lastBox.cosmetic.dupe) {
      const refund = Object.entries(lastBox.cosmetic.refund ?? {}).map(([t, v]) => `${TOKEN_ICON[t]}${v}`).join(' ');
      ui.text(`Duplicate! Converted to ${refund}`, res.x + 18, res.y + 68, { size: 14, maxWidth: res.w - 30 });
    } else ui.text('New! Equip it in Wardrobe.', res.x + 18, res.y + 68, { size: 14, color: ui.theme.muted });
    if (lastBox.collectible) {
      const it = collectibleById(lastBox.collectible.id);
      ui.text(`${it?.icon ?? ''} Also: ${it?.name ?? ''}${lastBox.collectible.isNew ? ' (new for the Album!)' : ' (duplicate)'}`, res.x + 18, res.y + 92, { size: 14, maxWidth: res.w - 30 });
    }
  },
};

/* ---------------- Album ---------------- */

const album: OsApp = {
  id: 'album',
  title: 'Album',
  icon: '📒',
  draw(ui, r, os) {
    const g = os.game;
    let y = r.y + 14;
    ui.text('📒 Collection Album', r.x, y, { size: 18, bold: true });
    ui.text('Found in packages, by tidying, picking up coins and duck mishaps.', r.x, y + 22, { size: 12, color: ui.theme.muted, maxWidth: r.w });
    y += 44;
    for (const set of ALBUM_SETS) {
      const p = g.album.progress(set.id);
      const done = p.have === p.total;
      ui.text(`${set.icon} ${set.name}  ${p.have}/${p.total}`, r.x, y + 10, { size: 15, bold: true });
      ui.text(`${done ? '✅ ' : ''}${set.bonusText}`, r.x + r.w, y + 10, { size: 13, align: 'right', color: done ? '#2e9e4f' : ui.theme.muted });
      const items = setItems(set.id);
      const cell = Math.min(64, (r.w - 4 * (items.length - 1)) / items.length);
      items.forEach((it, i) => {
        const n = g.album.count(it.id);
        const cr = { x: r.x + i * (cell + 4), y: y + 26, w: cell, h: cell };
        ui.rect(cr, n ? 'rgba(245,179,1,0.2)' : 'rgba(0,0,0,0.08)', 6);
        ui.rect({ x: cr.x, y: cr.y + cr.h - 4, w: cr.w, h: 4 }, n ? (RARITY_COLOR[it.rarity] ?? '#888') : 'rgba(0,0,0,0.1)', 2);
        if (n) ui.emoji(it.icon, cr.x + cell / 2, cr.y + cell / 2 - 3, cell * 0.5);
        else ui.text('?', cr.x + cell / 2, cr.y + cell / 2, { size: 20, color: ui.theme.muted, align: 'center' });
        if (n > 1) ui.text(`x${n}`, cr.x + cell - 3, cr.y + 10, { size: 11, bold: true, align: 'right' });
        if (ui.inside(cr)) ui.text(n ? it.name : 'Not found yet', r.x, y + 26 + cell + 14, { size: 12, color: ui.theme.muted });
      });
      y += 26 + 64 + 30;
    }
  },
};

/* ---------------- Stream ---------------- */

const stream: OsApp = {
  id: 'stream',
  title: 'Stream',
  icon: '📡',
  draw(ui, r, os) {
    const g = os.game;
    const st = g.state.extras.stream;
    const s = g.stream;
    ui.text('📡 TwitchPit Studio', r.x, r.y + 16, { size: 18, bold: true });
    ui.paragraph('Go live and strangers watch you play. A better decorated room brings more viewers. Streams only run while this window is open.', { x: r.x, y: r.y + 30, w: r.w, h: 48 }, 13, ui.theme.muted, 3);
    const live = s.active();
    if (ui.button({ x: r.x, y: r.y + 92, w: Math.min(240, r.w), h: 44 }, st.live ? '⏹ End stream' : '🔴 Go live', { primary: !st.live, size: 17 })) s.setLive(!st.live);
    const rows: [string, string][] = [
      ['Status', live ? '🔴 LIVE' : st.live ? 'Waiting (PC off?)' : 'Offline'],
      ['Viewers', `${live ? s.viewers() : 0}`],
      ['Followers', `${s.followers()}`],
      ['Income', `${formatCash(s.incomePerSec().toFixed(2))}/s`],
      ['Total earned', formatCash(Math.floor(st.earned))],
      ['Room decor score', `${s.decorScore()} (buy Junk Mart decor for more viewers)`],
    ];
    rows.forEach(([k, v], i) => {
      const y = r.y + 170 + i * 28;
      ui.text(k, r.x, y, { size: 14, color: ui.theme.muted });
      ui.text(v, r.x + 150, y, { size: 15, bold: true, maxWidth: r.w - 150 });
    });
  },
};

/* ---------------- Pet ---------------- */

const pet: OsApp = {
  id: 'pet',
  title: 'Pet',
  icon: '🐱',
  draw(ui, r, os) {
    const g = os.game;
    const cat = g.cat;
    const st = g.state.extras.cat;
    ui.text('🐱 Room Cat', r.x, r.y + 16, { size: 18, bold: true });
    if (!cat.adopted) {
      ui.paragraph(cat.canAdopt() ? 'A stray cat keeps meowing at your window. Adopt it?' : 'No cat yet. Earn a little more cash and a stray will show up.', { x: r.x, y: r.y + 36, w: r.w, h: 40 }, 14, ui.theme.text, 3);
      if (ui.button({ x: r.x, y: r.y + 100, w: Math.min(240, r.w), h: 44 }, '🐱 Adopt', { primary: true, disabled: !cat.canAdopt(), size: 17 })) cat.adopt();
      return;
    }
    ui.text(`Mood: ${st.fed > 0 ? 'happy' : 'hungry'}  ·  Bonus: ${cat.bonus() ? `Vibe +${cat.bonus()}` : 'none (feed me!)'}`, r.x, r.y + 44, { size: 14, bold: true, color: st.fed > 0 ? '#2e9e4f' : '#c44' });
    ui.bar({ x: r.x, y: r.y + 62, w: r.w, h: 16 }, st.fed / FED_MAX, '#f5a623');
    ui.text(`Fed ${st.bond} times. Every 10 feedings raise the bonus (up to Vibe +3).`, r.x, r.y + 96, { size: 12, color: ui.theme.muted, maxWidth: r.w });
    if (ui.button({ x: r.x, y: r.y + 114, w: Math.min(260, r.w), h: 44 }, `🐟 Feed (${formatCash(FEED_COST)})`, { primary: true, disabled: !cat.canFeed(), size: 17 })) cat.feed();
    ui.text(`Doing: ${cat.mode} (${cat.anchor})`, r.x, r.y + 184, { size: 12, color: ui.theme.muted });
  },
};

export const extraApps: OsApp[] = [packages, album, stream, pet];
