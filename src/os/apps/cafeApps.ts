import { formatCash } from '@/core/num';
import { FURNITURE, furnitureById } from '@/content/furniture';
import { CASINO_ROOM } from '@/content/cafe';
import { GRID, MAX_PIECES, canPlace, deleteTemplate, footprint, pieceAt, saveTemplate } from '@/sim/build';
import type { OsApp } from '../os';
import { list } from './apps';

const visitor = (os: { host: unknown }): boolean => (os.host as { visitor?: boolean }).visitor === true;

/** LAN Café: the till, the machines and what customers pay. */
export const cafeApp: OsApp = {
  id: 'cafe',
  title: 'LAN Café',
  icon: '🏪',
  needsPhase: 'lancafe',
  draw(ui, r, os) {
    const g = os.game;
    const c = g.cafe;
    ui.text('🏪 LAN Café', r.x, r.y + 18, { size: 22, bold: true });
    ui.text(`${c.seats()} machines · customers pay ${formatCash(c.fee())} per 45 s session`, r.x, r.y + 46, { size: 14, color: ui.theme.muted, maxWidth: r.w });
    ui.text(`Walk-ins ${(c.arrivals() * 60).toFixed(1)}/min · serving ${(c.served() * 60).toFixed(1)}/min · ${formatCash(c.rate())}/s`, r.x, r.y + 68, { size: 14, maxWidth: r.w });
    if (c.seats() === 0) ui.text('Buy Café Gaming PCs in eBuy so customers have machines to rent.', r.x, r.y + 92, { size: 13, color: ui.theme.bad, maxWidth: r.w });
    else if (c.seats() / 45 > c.arrivals()) ui.text('More customers needed: a Neon Café Sign or more vibe brings more walk-ins.', r.x, r.y + 92, { size: 13, color: ui.theme.muted, maxWidth: r.w });
    ui.text(`Till: ${formatCash(g.state.cafe.till)}`, r.x, r.y + 130, { size: 26, bold: true, maxWidth: r.w });
    if (ui.button({ x: r.x, y: r.y + 148, w: Math.min(280, r.w), h: 52 }, '💰 Empty the till', { primary: true, size: 18, disabled: g.state.cafe.till < 1 || visitor(os) })) g.cafe.collect();
    ui.text(`Lifetime ${formatCash(g.state.cafe.lifetime)} · ${Math.floor(g.state.cafe.served)} sessions · the till fills up after 30 minutes`, r.x, r.y + 220, { size: 12, color: ui.theme.muted, maxWidth: r.w });
    ui.text('🎰 The casino room (roped off, next to the counter) opens later.', r.x, r.y + 244, { size: 12, color: ui.theme.muted, maxWidth: r.w });
    void CASINO_ROOM;
  },
};

let picked = 'sofa';
let rotation: 0 | 1 = 0;
let tplName = 'My room';

/** Room Builder: top-down grid; pick a piece, click a cell to place, click a placed piece to remove. */
export const builderApp: OsApp = {
  id: 'builder',
  title: 'Room Builder',
  icon: '🧱',
  needsPhase: 'lancafe',
  draw(ui, r, os) {
    const b = os.game.state.build;
    const ro = visitor(os);
    const side = Math.max(190, Math.min(260, r.w * 0.34));
    const cell = Math.min((r.w - side - 12) / GRID.cols, (r.h - 30) / GRID.rows);
    const gx = r.x;
    const gy = r.y + 24;
    ui.text(`🧱 ${b.placed.length}/${MAX_PIECES} pieces · ${picked ? furnitureById(picked)?.name : ''}${rotation ? ' (turned)' : ''}`, r.x, r.y + 10, { size: 13, bold: true, maxWidth: cell * GRID.cols });
    ui.rect({ x: gx, y: gy, w: cell * GRID.cols, h: cell * GRID.rows }, 'rgba(0,0,0,0.12)', 4);
    for (let i = 0; i <= GRID.cols; i++) ui.rect({ x: gx + i * cell, y: gy, w: 1, h: cell * GRID.rows }, 'rgba(255,255,255,0.12)', 0);
    for (let j = 0; j <= GRID.rows; j++) ui.rect({ x: gx, y: gy + j * cell, w: cell * GRID.cols, h: 1 }, 'rgba(255,255,255,0.12)', 0);
    for (const p of b.placed) {
      const f = furnitureById(p.id)!;
      const fp = footprint(p.id, p.r)!;
      ui.rect({ x: gx + p.x * cell + 1, y: gy + p.z * cell + 1, w: fp.w * cell - 2, h: fp.d * cell - 2 }, f.color, 3);
      ui.emoji(f.icon, gx + (p.x + fp.w / 2) * cell, gy + (p.z + fp.d / 2) * cell, Math.min(cell * 1.2, 26));
    }
    // Ghost under the cursor: green if it fits, red if not.
    const cx = Math.floor((ui.mx - gx) / cell);
    const cz = Math.floor((ui.my - gy) / cell);
    if (!ro && cx >= 0 && cz >= 0 && cx < GRID.cols && cz < GRID.rows) {
      const fp = footprint(picked, rotation);
      const ok = canPlace(b, { id: picked, x: cx, z: cz, r: rotation }) && os.game.state.cash.gte(os.game.furnitureCost(picked));
      if (fp) ui.rect({ x: gx + cx * cell, y: gy + cz * cell, w: fp.w * cell, h: fp.d * cell }, ok ? 'rgba(60,200,90,0.35)' : 'rgba(220,60,60,0.35)', 3);
      if (ui.clicked({ x: gx, y: gy, w: cell * GRID.cols, h: cell * GRID.rows })) {
        const over = pieceAt(b, cx, cz);
        if (ok) os.game.placePiece({ id: picked, x: cx, z: cz, r: rotation });
        else if (over >= 0) os.game.removePiece(over);
      }
    }
    // Side panel: pieces, rotate, templates.
    const sx = r.x + cell * GRID.cols + 12;
    const sw = r.w - (sx - r.x);
    const bw = (sw - 6) / 2;
    FURNITURE.forEach((f, i) => {
      if (ui.button({ x: sx + (i % 2) * (bw + 6), y: r.y + Math.floor(i / 2) * 34, w: bw, h: 30 }, `${f.icon} ${f.name} ${formatCash(os.game.furnitureCost(f.id))}`, { size: 11, primary: picked === f.id })) picked = f.id;
    });
    const ry = r.y + Math.ceil(FURNITURE.length / 2) * 34 + 4;
    if (ui.button({ x: sx, y: ry, w: sw, h: 30 }, '🔄 Rotate', { size: 13 })) rotation = rotation ? 0 : 1;
    ui.text('Templates (click to load)', sx, ry + 48, { size: 12, bold: true, maxWidth: sw });
    const names = Object.keys(b.templates);
    list(ui, 'tpl', { x: sx, y: ry + 56, w: sw, h: Math.max(40, r.y + r.h - 40 - (ry + 56)) }, names, 32, (n, rr) => {
      if (ui.button({ x: rr.x, y: rr.y, w: rr.w - 36, h: 28 }, n, { size: 12, disabled: ro })) os.game.loadRoom(n);
      if (ui.button({ x: rr.x + rr.w - 32, y: rr.y, w: 30, h: 28 }, '🗑️', { size: 12, disabled: ro })) deleteTemplate(b, n);
    });
    if (ui.button({ x: sx, y: r.y + r.h - 34, w: sw, h: 30 }, `💾 Save as "${tplName}"`, { size: 12, disabled: ro })) {
      saveTemplate(b, tplName);
      tplName = `Room ${Object.keys(b.templates).length + 1}`;
    }
  },
};
