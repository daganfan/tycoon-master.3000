"""Builds the Tycoon Master 3000 room GLBs into public/assets/room/ with Blender (bpy 5.x).

    python tools/blender/build_assets.py [--only desk,monitor_ultrawide] [--rebake] [--no-qa] [--review DIR] [--out DIR]

Needs: bpy (PyPI wheel 5.3), numpy, Pillow, gcc (only to build the tiny meshopt shim). See README.md.
Coordinates are Blender Z-up metres; game(x, y, z) = (bx, bz, -by). Room constants mirror src/world/room.ts.
"""
import argparse
import hashlib
import json
import math
import os
import random
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bpy  # noqa: E402,F401  (must precede bmesh)
import bmesh  # noqa: E402
import numpy as np  # noqa: E402
from mathutils import Euler, Matrix, Vector  # noqa: E402

import bl_common as C  # noqa: E402
from bl_common import (Asset, bm_box, bm_cyl, bm_grid, bm_lathe, bm_merge, bm_prism, bm_sphere, bm_tube, bm_xf,  # noqa: E402
                       catmull, rounded_rect)

REPO = C.HERE.parent.parent
OUT = REPO / 'public' / 'assets' / 'room'

# src/world/room.ts (game x/z) -> Blender (x, -z)
X0, X1, Y0, Y1, H = -4.4, 3.6, -2.5, 4.0, 2.7
DOOR = dict(x=1.6, w=0.9, h=2.05)
WIN = dict(y=1.0, z=1.55, w=1.6, h=1.15, depth=0.16)
DESK = dict(w=2.0, d=0.8, top=0.76, thick=0.045)
DESK_TOP_Y = DESK['top'] + DESK['thick'] / 2  # 0.7825: surface height props sit on


# ------------------------------------------------------------------ small helpers
def bevelled(bm, w=0.004, seg=2, angle=35):
    if w:
        edges = [e for e in bm.edges if len(e.link_faces) == 2 and e.calc_face_angle(0) > math.radians(angle)]
        bmesh.ops.bevel(bm, geom=edges, offset=w, offset_type='OFFSET', segments=seg, profile=0.5, affect='EDGES', clamp_overlap=True)
    return bm


def cut(bm, *dirs):
    """Delete faces whose normal points along any of the given axis strings ('+z', '-y', ...)."""
    v = {'+x': (1, 0, 0), '-x': (-1, 0, 0), '+y': (0, 1, 0), '-y': (0, -1, 0), '+z': (0, 0, 1), '-z': (0, 0, -1)}
    bm.normal_update()
    kill = [f for f in bm.faces if any(f.normal.dot(Vector(v[d])) > 0.9 for d in dirs)]
    bmesh.ops.delete(bm, geom=kill, context='FACES')
    return bm


def tbox(size, center, w=0.003, seg=1, drop=()):
    """Pre-bevelled box for merging into trim parts."""
    b = bm_box(size, center)
    if drop:
        cut(b, *drop)
    return bevelled(b, w, seg) if w else b


def setmat(bm, i):
    for f in bm.faces:
        f.material_index = i
    return bm


def paint(bm, fn, name='Col'):
    """fn(face) -> (r, g, b) linear; writes a float-colour corner attribute."""
    lay = bm.loops.layers.float_color.get(name) or bm.loops.layers.float_color.new(name)
    bm.normal_update()
    for f in bm.faces:
        c = (*fn(f), 1.0)
        for l in f.loops:
            l[lay] = c
    return bm


def set_uv(bm, fn, normal=False):
    lay = bm.loops.layers.uv.get('UV0') or bm.loops.layers.uv.new('UV0')
    bm.normal_update()
    for f in bm.faces:
        for l in f.loops:
            l[lay].uv = fn(l.vert.co, f.normal) if normal else fn(l.vert.co)
    return bm


def lin(c):
    return tuple((x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4) for x in c)


# ------------------------------------------------------------------ shell (world space)
def wall_plane(a, name, mapf, inward, U, V, holes, depth, spec='plaster'):
    """Single-sided wall surface with rectangular openings and reveal faces. mapf(u, v, n) -> xyz."""
    bm = bmesh.new()
    u0, u1 = U
    v0, v1 = V

    def vtx(u, v, n=0.0):
        return bm.verts.new(mapf(u, v, n))

    def quad(pts, want):
        vs = [vtx(*p) for p in pts]
        f = bm.faces.new(vs)
        f.normal_update()  # a new bmesh face has a zero normal until updated (left Wall_South/Wall_East inside-out)
        if f.normal.dot(Vector(want)) < 0:
            f.normal_flip()

    rects = []
    if not holes:
        rects.append((u0, u1, v0, v1))
    for (a0, a1, b0, b1) in holes:
        rects += [(u0, a0, v0, v1), (a1, u1, v0, v1), (a0, a1, b1, v1), (a0, a1, v0, b0)]
    for (ua, ub, va, vb) in rects:
        if ub - ua > 1e-6 and vb - va > 1e-6:
            quad([(ua, va), (ub, va), (ub, vb), (ua, vb)], inward)
    for (a0, a1, b0, b1) in holes:
        cu, cv = (a0 + a1) / 2, (b0 + b1) / 2
        for (p, q) in (((a0, b0), (a1, b0)), ((a1, b0), (a1, b1)), ((a1, b1), (a0, b1)), ((a0, b1), (a0, b0))):
            if abs(p[1] - v0) < 1e-6 and abs(q[1] - v0) < 1e-6:
                continue  # door sill sits on the floor
            f = bm.faces.new([vtx(p[0], p[1], 0), vtx(q[0], q[1], 0), vtx(q[0], q[1], depth), vtx(p[0], p[1], depth)])
            f.normal_update()
            ctr = Vector(mapf(cu, cv, 0)) - f.calc_center_median()
            if f.normal.dot(ctr) < 0:
                f.normal_flip()
    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-6)
    return a.part(name, bm, spec, bevel=0, ao=True)


def build_shell():
    a = Asset('room_shell', ao_res=1024, world=True)
    a.meta = dict(use='Room architecture in world space (origin = game world origin). Replace the procedural floor, walls, ceiling, wainscot, trim, window frame and door casing.', front='n/a (world space)', placed='world')
    a.meta['cams'] = [((3.3, -2.3, 1.5), (-1.0, 2.5, 1.0)), ((-4.1, -2.3, 1.6), (2.0, 3.0, 0.9)), ((0.0, -2.3, 1.3), (3.6, 1.0, 1.4)), ((1.5, 3.0, 1.3), (1.6, -2.5, 1.0))]
    a.meta['light'] = ((-0.4, 0.75, 2.4), 400)
    t = 0.12
    # floor / ceiling: single quads
    for nm, z, spec, up in (('Floor', 0.0, 'oak_floor', True), ('Ceiling', H, 'plaster', False)):
        bm = bmesh.new()
        vs = [bm.verts.new(p) for p in ((X0, Y0, z), (X1, Y0, z), (X1, Y1, z), (X0, Y1, z))]
        f = bm.faces.new(vs if up else vs[::-1])
        a.part(nm, bm, spec, bevel=0)
    dw = DOOR['w'] / 2
    walls = {
        'Wall_North': (lambda u, v, n: (u, Y1 + n, v), (0, -1, 0), (X0, X1), [], t),
        'Wall_South': (lambda u, v, n: (u, Y0 - n, v), (0, 1, 0), (X0, X1), [(DOOR['x'] - dw, DOOR['x'] + dw, 0.0, DOOR['h'])], t),
        'Wall_West': (lambda u, v, n: (X0 - n, u, v), (1, 0, 0), (Y0, Y1), [], t),
        'Wall_East': (lambda u, v, n: (X1 + n, u, v), (-1, 0, 0), (Y0, Y1), [(WIN['y'] - WIN['w'] / 2, WIN['y'] + WIN['w'] / 2, WIN['z'] - WIN['h'] / 2, WIN['z'] + WIN['h'] / 2)], WIN['depth']),
    }
    for nm, (mf, inward, U, holes, depth) in walls.items():
        wall_plane(a, nm, mf, inward, U, (0, H), holes, depth)

    # per-wall frames: (u0, u1, inward-direction-to-room, mapf) used to lay wainscot / trim boxes in wall-local space
    def wall_boxes(which, items):
        """items: list of (u_center, v_center, w, h, depth, offset) -> boxes standing off the wall by `offset`."""
        out = []
        for (uc, vc, w, h, d, off, kw) in items:
            u0w, u1w = spans[which]
            lo, hi = uc - w / 2, uc + w / 2
            extra = ()
            if which in 'WE':  # stop short of the N/S wall trims so corner boxes never overlap
                if lo < u0w + d + 1e-6:
                    lo, extra = u0w + d, extra + ('-y',)
                elif kw.get('inset'):
                    lo += kw['inset']
                if hi > u1w - d - 1e-6:
                    hi, extra = u1w - d, extra + ('+y',)
                elif kw.get('inset'):
                    hi -= kw['inset']
            else:  # N/S run corner to corner: drop the end faces that touch the side walls
                if lo < u0w + 1e-6:
                    extra += ('-x',)
                elif kw.get('inset'):
                    lo += kw['inset']
                if hi > u1w - 1e-6:
                    extra += ('+x',)
                elif kw.get('inset'):
                    hi -= kw['inset']
            uc, w = (lo + hi) / 2, hi - lo
            if which == 'N':
                c, s = (uc, Y1 - off - d / 2, vc), (w, d, h)
                drop = ('+y',)
            elif which == 'S':
                c, s = (uc, Y0 + off + d / 2, vc), (w, d, h)
                drop = ('-y',)
            elif which == 'W':
                c, s = (X0 + off + d / 2, uc, vc), (d, w, h)
                drop = ('-x',)
            else:
                c, s = (X1 - off - d / 2, uc, vc), (d, w, h)
                drop = ('+x',)
            drop = drop + kw.get('drop', ()) + extra
            out.append(tbox(s, c, kw.get('w', 0.003), kw.get('seg', 1), drop))
        return out

    spans = {'N': (X0, X1), 'S': (X0, X1), 'W': (Y0, Y1), 'E': (Y0, Y1)}
    door_gap = (DOOR['x'] - dw - 0.08, DOOR['x'] + dw + 0.08)
    wains, trims = [], []
    for k, (u0, u1) in spans.items():
        gaps = [door_gap] if k == 'S' else []
        segs = [(u0, u1)]
        for g0, g1 in gaps:
            segs = [(u0, g0), (g1, u1)]
        # wainscot boards (teal) with a floor/trim-free bottom, 14 mm
        for (s0, s1) in segs:
            wains += wall_boxes(k, [((s0 + s1) / 2, 0.465, s1 - s0, 0.93, 0.014, 0.0, dict(w=0.0, drop=('-z',)))])
            # base + cap
            trims += wall_boxes(k, [((s0 + s1) / 2, 0.055, s1 - s0, 0.11, 0.02, 0.0, dict(w=0.004, seg=1, drop=('-z',), inset=0.002)),
                                    ((s0 + s1) / 2, 0.115, s1 - s0, 0.026, 0.028, 0.0, dict(w=0.004, seg=1, inset=0.004))])
            # chair rail
            trims += wall_boxes(k, [((s0 + s1) / 2, 0.92, s1 - s0, 0.045, 0.034, 0.0, dict(w=0.006, seg=2, inset=0.006))])
            # raised panel mouldings
            n = max(1, int((s1 - s0 - 0.3) // 0.95))
            pitch = (s1 - s0) / n
            for i in range(n):
                uc = s0 + pitch * (i + 0.5)
                pw, ph, bar = min(0.66, pitch - 0.3), 0.56, 0.035
                v0 = 0.42
                items = [(uc - pw / 2 + bar / 2, v0, bar, ph - 2 * bar + 0.01, 0.010, 0.014, dict(w=0.0)),
                         (uc + pw / 2 - bar / 2, v0, bar, ph - 2 * bar + 0.01, 0.010, 0.014, dict(w=0.0)),
                         (uc, v0 - ph / 2 + bar / 2, pw + 0.004, bar, 0.012, 0.014, dict(w=0.0)),
                         (uc, v0 + ph / 2 - bar / 2, pw + 0.004, bar, 0.012, 0.014, dict(w=0.0))]
                trims += wall_boxes(k, items)
        # crown moulding all along the wall (corners butt; boxes stop at the ceiling)
        trims += wall_boxes(k, [((u0 + u1) / 2, H - 0.045, u1 - u0, 0.09, 0.06, 0.0, dict(w=0.012, seg=2, drop=('+z',)))])
    # door casing
    dc = []
    for sx in (-1, 1):
        dc += wall_boxes('S', [(DOOR['x'] + sx * (dw + 0.035), DOOR['h'] / 2, 0.07, DOOR['h'], 0.022, 0.0, dict(w=0.005, seg=1, drop=('-z',)))])
    dc += wall_boxes('S', [(DOOR['x'], DOOR['h'] + 0.03, DOOR['w'] + 0.14 + 0.0, 0.08, 0.028, 0.0, dict(w=0.005, seg=1))])
    # window casing, sill, sash
    wy0, wy1 = WIN['y'] - WIN['w'] / 2, WIN['y'] + WIN['w'] / 2
    wz0, wz1 = WIN['z'] - WIN['h'] / 2, WIN['z'] + WIN['h'] / 2
    wc = []
    for sy in (-1, 1):
        wc += wall_boxes('E', [(WIN['y'] + sy * (WIN['w'] / 2 + 0.035), WIN['z'], 0.07, WIN['h'], 0.022, 0.0, dict(w=0.005, seg=1))])
    wc += wall_boxes('E', [(WIN['y'], wz1 + 0.03, WIN['w'] + 0.14, 0.08, 0.028, 0.0, dict(w=0.005, seg=1))])
    wc += wall_boxes('E', [(WIN['y'], wz0 - 0.012, WIN['w'] + 0.22, 0.032, 0.1, 0.0, dict(w=0.008, seg=2))])
    sash = []
    sx0 = X1 + 0.06  # sash plane inside the reveal (x measured from the room-side wall plane outward)
    bw = 0.05
    def sbar(cy, cz, sy, sz, dep):
        sash.append(tbox((dep, sy, sz), (X1 + 0.07, cy, cz), 0.004, 1))
    sbar(WIN['y'], wz0 + bw / 2 - 0.005, WIN['w'] + 0.02, bw + 0.01, 0.040)
    sbar(WIN['y'], wz1 - bw / 2 + 0.005, WIN['w'] + 0.02, bw + 0.01, 0.040)
    sbar(wy0 + bw / 2 - 0.005, WIN['z'], bw + 0.01, WIN['h'] - 2 * bw + 0.02, 0.036)
    sbar(wy1 - bw / 2 + 0.005, WIN['z'], bw + 0.01, WIN['h'] - 2 * bw + 0.02, 0.036)
    sash.append(tbox((0.030, 0.035, WIN['h'] - 0.04), (X1 + 0.07, WIN['y'], WIN['z']), 0.003, 1))
    sash.append(tbox((0.026, WIN['w'] - 0.04, 0.035), (X1 + 0.07, WIN['y'], WIN['z'] + 0.1), 0.003, 1))
    a.part('Wainscot', bm_merge(*wains), 'teal', bevel=0)
    a.part('Trim', bm_merge(*trims), 'trim', bevel=0)
    a.part('Door_Casing', bm_merge(*dc), 'trim', bevel=0)
    a.part('Window_Casing', bm_merge(*wc), 'trim', bevel=0)
    a.part('Window_Sash', bm_merge(*sash), 'trim', bevel=0)
    a.meta['notes'] = ('No window glass is exported (the game owns the breakable glass in src/world/windowGlass.ts). Window_Sash sits 0.07 m outside the room-side wall plane '
                       'inside the 0.16 m reveal. The door leaf is not included (the garage module swings its own).')
    return a


# ------------------------------------------------------------------ desk
def build_desk():
    a = Asset('desk', ao_res=512)
    a.meta = dict(use='Main 2.0 x 0.8 m desk, top surface at y=0.7825. Origin = floor centre, front (sitting side) faces +Z.', front='+Z')
    w, d, ty, th = DESK['w'], DESK['d'], DESK['top'], DESK['thick']
    a.part('Desk_Top', bm_box((w, d, th), (0, 0, ty)), 'walnut', bevel=0.008, seg=2, collider='box')
    lx, ly = w / 2 - 0.05, d / 2 - 0.05
    for i, (sx, sy) in enumerate(((-1, -1), (1, -1), (-1, 1), (1, 1))):
        a.part(f'Desk_Leg_{i + 1}', bm_box((0.05, 0.05, ty - 0.0125), (sx * lx, sy * ly, (ty - 0.0125) / 2 + 0.0125 * 0 + 0.0)), 'black_metal', bevel=0.004, seg=1, collider='box')
    fr = [tbox((w - 0.14, 0.02, 0.05), (0, ly, ty - 0.06), 0.003),
          tbox((0.02, d - 0.06, 0.05), (-lx, 0, ty - 0.06), 0.003), tbox((0.02, d - 0.06, 0.05), (lx, 0, ty - 0.06), 0.003),
          tbox((w - 0.14, 0.03, 0.03), (0, ly, 0.12), 0.003),
          tbox((0.02, 0.62, 0.02), (0.55 - 0.255, -0.04, ty - 0.0225 - 0.012), 0.002), tbox((0.02, 0.62, 0.02), (0.55 + 0.255, -0.04, ty - 0.0225 - 0.012), 0.002)]
    a.part('Desk_Frame', bm_merge(*fr), 'black_metal', bevel=0)
    # drawer: box + front handle, pivot at its centre so the game can slide it along Z
    dr = [tbox((0.5, 0.6, 0.075), (0.55, -0.04, ty - 0.0225 - 0.05), 0.005, 2), tbox((0.14, 0.014, 0.012), (0.55, -0.04 - 0.3 - 0.005, ty - 0.0225 - 0.05), 0.003, 1)]
    a.part('Desk_Drawer', bm_merge(dr[0]), 'walnut', bevel=0, pivot=(0.55, -0.04, ty - 0.0225 - 0.05), collider='box')
    a.part('Desk_Drawer_Handle', dr[1], 'brass', bevel=0, pivot=(0.55, -0.04, ty - 0.0225 - 0.05))
    return a


# ------------------------------------------------------------------ monitor
def bend(bm, R=1.6):
    for v in bm.verts:
        x = v.co.x
        v.co.y -= R - math.sqrt(R * R - x * x)


def curved_box(size, center, cuts):
    b = bm_box(size, center)
    es = [e for e in b.edges if abs(e.verts[0].co.y - e.verts[1].co.y) < 1e-6 and abs(e.verts[0].co.z - e.verts[1].co.z) < 1e-6]
    bmesh.ops.subdivide_edges(b, edges=es, cuts=cuts, use_grid_fill=True)
    bend(b)
    return b


def build_monitor():
    a = Asset('monitor_ultrawide', ao_res=512)
    a.meta = dict(use='34-inch 21:9 curved ultrawide monitor. Origin = centre of the foot on the desk surface. Replace the CRT monitor.',
                  front='+Z', screen='Monitor_Screen')
    W, Hh, zc = 0.83, 0.37, 0.285
    a.part('Monitor_Body', curved_box((W, 0.028, Hh), (0, 0, zc), 16), 'plastic_dark', bevel=0.005, seg=2, collider='box')
    a.part('Monitor_Back', curved_box((0.22, 0.03, 0.2), (0, 0.027, zc), 4), 'plastic_dark', bevel=0.006, seg=2)
    a.part('Monitor_Neck', bm_box((0.05, 0.03, 0.30), (0, 0.036, 0.16)), 'black_metal', bevel=0.004, seg=1)
    a.part('Monitor_Foot', bm_box((0.30, 0.20, 0.012), (0, 0.03, 0.006)), 'black_metal', bevel=0.004, seg=2, collider='box')
    # screen: curved strip; UV maps the full image, v up. Own material M_screen (emissive image slot).
    sw, sh = W - 0.022, Hh - 0.022
    def gp(u, v):
        x = (u - 0.5) * sw
        return (x, -0.0145 - 0.0015 - (1.6 - math.sqrt(1.6 ** 2 - x * x)), zc + (v - 0.5) * sh)
    g = bm_grid(32, 1, gp)
    for f in g.faces:
        f.normal_flip() if f.normal.y > 0 else None
    set_uv(g, lambda c: ((c.x / sw) + 0.5, (c.z - zc) / sh + 0.5))
    o = a.part('Monitor_Screen', g, 'screen', bevel=0, ao=False, pivot=(0, -0.016, zc))
    o['uv_keep'] = True
    return a


# ------------------------------------------------------------------ chair (sitter faces +Y in Blender = -Z in game, like the game's chair)
def build_chair():
    a = Asset('desk_chair', ao_res=512)
    a.meta = dict(use='Gaming/office chair. Origin = floor centre on the swivel axis; seat faces -Z (backrest at +Z), matching the current game chair. Chair_Swivel rotates about Y.', front='-Z')
    swivel = a.group('Chair_Swivel')
    base = [bm_cyl(0.05, 0.05, 20, center=(0, 0, 0.085)), bm_cyl(0.04, 0.16, 20, r2=0.03, center=(0, 0, 0.17))]
    forks = []
    cast = []
    for i in range(5):
        ang = i / 5 * math.tau + math.radians(18)
        leg = bm_box((0.24, 0.045, 0.032), (0.16, 0, 0.085))
        bevelled(leg, 0.008, 1)
        bm_xf(leg, rot=(0, 0, ang))
        base.append(leg)
        fk = bm_box((0.022, 0.022, 0.045), (0.28, 0, 0.07))
        bevelled(fk, 0.003, 1)
        bm_xf(fk, rot=(0, 0, ang))
        forks.append(fk)
        cw = bm_sphere(0.028, 10, 6, scale=(0.55, 1, 1), center=(0.28, 0, 0.028))
        bm_xf(cw, rot=(0, 0, ang))
        cast.append(cw)
    a.part('Chair_Base', bm_merge(*base, *forks), 'plastic_dark', bevel=0, collider='cylinder')
    a.part('Chair_Casters', bm_merge(*cast), 'black_gloss', bevel=0, shade_angle=80)
    a.part('Chair_Pole', bm_cyl(0.022, 0.32, 16, center=(0, 0, 0.33)), 'chrome', bevel=0, parent=swivel)
    a.part('Chair_SeatShell', bm_box((0.44, 0.42, 0.03), (0, 0, 0.43)), 'plastic_dark', bevel=0.012, seg=2, parent=swivel)
    a.part('Chair_Seat', bm_box((0.48, 0.46, 0.08), (0, 0, 0.48)), 'leather', bevel=0.03, seg=3, parent=swivel, collider='box')
    back = bm_box((0.46, 0.07, 0.55), (0, 0, 0))
    bm_xf(back, loc=(0, -0.2, 0.80), rot=(0.08, 0, 0))
    a.part('Chair_Back', back, 'leather', bevel=0.03, seg=3, parent=swivel, collider='box')
    spine = bm_box((0.06, 0.03, 0.31), (0, 0, 0))
    bm_xf(spine, loc=(0, -0.2275, 0.585), rot=(0.19, 0, 0))
    a.part('Chair_Spine', spine, 'plastic_dark', bevel=0.005, seg=1, parent=swivel)
    posts, pads = [], []
    for sx in (-1, 1):
        posts.append(tbox((0.03, 0.03, 0.21), (sx * 0.25, 0.0, 0.555), 0.004, 1))
        pads.append(tbox((0.06, 0.26, 0.03), (sx * 0.25, 0.0, 0.665), 0.01, 2))
    a.part('Chair_ArmPosts', bm_merge(*posts), 'plastic_dark', bevel=0, parent=swivel)
    a.part('Chair_ArmPads', bm_merge(*pads), 'leather', bevel=0, parent=swivel)
    return a


# ------------------------------------------------------------------ rug
def build_rug():
    a = Asset('rug', ao_res=0)
    a.meta = dict(use='Rounded-rectangle rug 2.8 x 2.0 m x 12 mm, origin = centre on the floor. Colour art + tufted normal map share UV0 (0..1 across the whole rug).', front='+Z')
    bm = bm_prism(rounded_rect(2.8, 2.0, 0.09, 6), 0.0, 0.012, top_inset=0.005)
    set_uv(bm, lambda c, n: (c.x / 2.8 + 0.5 + n.x * c.z, c.y / 2.0 + 0.5 + n.y * c.z), normal=True)
    o = a.part('Rug', bm, 'rug', bevel=0, ao=False, shade_angle=60)
    o['uv_keep'] = True
    return a


# ------------------------------------------------------------------ wall shelf + books
BOOK_COLS = [lin(c) for c in ((0.78, 0.2, 0.15), (0.85, 0.65, 0.2), (0.2, 0.55, 0.5), (0.25, 0.32, 0.65), (0.9, 0.86, 0.78), (0.7, 0.28, 0.4), (0.15, 0.15, 0.18), (0.8, 0.5, 0.2))]


def build_shelf():
    a = Asset('wall_shelf', ao_res=512)
    a.meta = dict(use='0.9 x 0.22 wall shelf with books. Origin = centre of the plank; the wall side is -Z, front +Z, so yaw 0 matches WALL_SHELVES on the north wall.', front='+Z')
    a.part('Shelf_Plank', bm_box((0.9, 0.22, 0.03), (0, 0, 0)), 'shelf_wood', bevel=0.006, seg=2, collider='box')
    br = []
    for sx in (-0.3, 0.3):
        br.append(tbox((0.02, 0.012, 0.13), (sx, 0.104, -0.07), 0.002, 1))
        br.append(tbox((0.02, 0.19, 0.0185), (sx, 0.005, -0.0215), 0.002, 1))
    a.part('Shelf_Brackets', bm_merge(*br), 'black_metal', bevel=0)
    rnd = random.Random(7)
    x = -0.42
    books = []
    while x < 0.2:
        w, h = rnd.uniform(0.028, 0.06), rnd.uniform(0.18, 0.30)
        col = BOOK_COLS[rnd.randrange(len(BOOK_COLS))]
        cream = lin((0.85, 0.8, 0.68))
        b = cut(bm_box((w, 0.16, h), (x + w / 2, 0.0, 0.0145 + h / 2)), '-z')
        bevelled(b, 0.002, 1)
        paint(b, lambda f, col=col: cream if abs(f.normal.z) > 0.8 else col)
        books.append(b)
        x += w + 0.003
    a.part('Shelf_Books', bm_merge(*books), 'books', bevel=0, shade_angle=50)
    return a


# ------------------------------------------------------------------ plant
def leafw(size, v):
    return size * 0.5 * math.sin(math.pi * (v ** 0.75)) + 0.006


def build_plant():
    a = Asset('plant_monstera', ao_res=512)
    a.meta = dict(use='Monstera in a terracotta pot, 0.9 m tall. Origin = floor centre.', front='+Z')
    prof = [(0, 0), (0.115, 0), (0.12, 0.012), (0.17, 0.33), (0.178, 0.335), (0.178, 0.345), (0.17, 0.352), (0.16, 0.352), (0.155, 0.34), (0.11, 0.05), (0, 0.05)]
    a.part('Plant_Pot', bm_lathe(prof, 24), 'terracotta', bevel=0, collider='cylinder', shade_angle=50)
    a.part('Plant_Soil', bm_cyl(0.15, 0.02, 20, center=(0, 0, 0.30)), 'soil', bevel=0)
    rnd = random.Random(21)
    stems, leaves = [], []
    for i in range(11):
        ang = i * 2.39996
        r, h, tilt = rnd.uniform(0.02, 0.1), rnd.uniform(0.35, 0.78), rnd.uniform(0.1, 0.5)
        tip = Vector((math.cos(ang) * (r + h * tilt), math.sin(ang) * (r + h * tilt), 0.31 + h))
        mid = Vector(((tip.x + math.cos(ang) * 0.03) / 2 + math.cos(ang) * 0.04, (tip.y + math.sin(ang) * 0.03) / 2 + math.sin(ang) * 0.04, 0.31 + h * 0.6))
        path = catmull([(math.cos(ang) * 0.03, math.sin(ang) * 0.03, 0.30), mid, tip], 4)
        stems.append(bm_tube(path, 0.0055, 5, caps=False))
        size = rnd.uniform(0.34, 0.5)
        droop = rnd.uniform(0.6, 1.4)

        def lf(u, v, size=size, droop=droop):
            w = leafw(size, v)
            x = (u - 0.5) * 2 * w
            yy = v * size
            return (x, yy, abs(x) * 0.35 - droop * yy * yy * 0.9)
        g = bm_grid(6, 12, lf)
        lay = g.loops.layers.uv.new('UV0')  # UV from the unrotated leaf frame (u across, v along)
        for f in g.faces:
            for l in f.loops:
                co = l.vert.co
                v = co.y / size
                w = leafw(size, max(v, 0.0))
                l[lay].uv = (min(max(co.x / (2 * w) + 0.5, 0), 1), min(max(v, 0), 1))
        bm_xf(g, loc=tip, rot=(math.radians(rnd.uniform(15, 45)), math.radians(rnd.uniform(-15, 15)), ang - math.pi / 2))
        tint = rnd.uniform(0.75, 1.0)
        paint(g, lambda f, t=tint: (t, t, t))
        leaves.append(g)
    a.part('Plant_Stems', bm_merge(*stems), 'stem', bevel=0)
    o = a.part('Plant_Leaves', bm_merge(*leaves), 'leaf', bevel=0, ao=False)
    o['uv_keep'] = True
    return a


# ------------------------------------------------------------------ lamp
def build_lamp():
    a = Asset('desk_lamp', ao_res=256)
    a.meta = dict(use='Articulated desk lamp, 0.65 m tall. Origin = centre of the base on the desk surface; shade points toward +Z/down.', front='+Z')
    a.part('Lamp_Base', bm_lathe([(0, 0), (0.07, 0), (0.072, 0.004), (0.07, 0.018), (0.03, 0.022), (0.014, 0.03), (0, 0.03)], 24), 'black_metal', bevel=0, shade_angle=50, collider='cylinder')
    p0, p1, p2 = Vector((0, 0, 0.028)), Vector((0.12, 0, 0.42)), Vector((0.30, 0.05, 0.62))
    arm = bm_tube(catmull([p0, p1, p2], 6), 0.007, 8, caps=True)
    a.part('Lamp_Arm', arm, 'brass', bevel=0, ao=False)
    a.part('Lamp_Joints', bm_merge(bm_sphere(0.013, 10, 6, center=p1), bm_sphere(0.012, 10, 6, center=p2)), 'brass', bevel=0, ao=False)
    rot = Euler((math.radians(-35), 0, 0))
    rm = rot.to_matrix().to_4x4()
    ctr = p2 - rm @ Vector((0, 0, 0.056)) + Vector((0, 0, 0))
    shade = bm_lathe([(0, 0.06), (0.02, 0.06), (0.075, -0.06), (0.071, -0.06), (0.016, 0.056), (0, 0.056)], 24)
    bm_xf(shade, loc=ctr, rot=rot)
    a.part('Lamp_Shade', shade, 'lampshade', bevel=0, shade_angle=50, ao=False)
    sock = bm_cyl(0.013, 0.07, 12, center=(0, 0, 0.0225))
    bm_xf(sock, loc=ctr, rot=rot)
    a.part('Lamp_Socket', sock, 'black_metal', bevel=0, ao=False)
    bulb = bm_sphere(0.022, 12, 8, center=(0, 0, -0.03))
    bm_xf(bulb, loc=ctr, rot=rot)
    a.part('Lamp_Bulb', bulb, 'glow_warm', bevel=0, ao=False)
    return a


# ------------------------------------------------------------------ posters / neon / string lights
def build_posters():
    a = Asset('posters', ao_res=0)
    a.meta = dict(use='Three framed posters 0.5 x 0.68 m, each a root node (Poster_01..03) with its origin at the frame centre, facing +Z. Spaced 0.62 m apart in the file; reparent freely.', front='+Z')
    a.meta['qa_groups'] = True
    for i in range(3):
        g = a.group(f'Poster_{i + 1:02d}', loc=((i - 1) * 0.62, 0, 0))
        bars = [tbox((0.035, 0.025, 0.68), (-0.2325, 0, 0), 0.004, 1), tbox((0.035, 0.025, 0.68), (0.2325, 0, 0), 0.004, 1),
                tbox((0.46, 0.022, 0.03), (0, 0, 0.3225), 0.004, 1), tbox((0.46, 0.022, 0.03), (0, 0, -0.3225), 0.004, 1)]
        a.part(f'Poster_{i + 1:02d}_Frame', bm_merge(*bars), 'black_metal', bevel=0, parent=g, ao=False)
        pl = bm_grid(1, 1, lambda u, v: ((u - 0.5) * 0.44, 0.004, (v - 0.5) * 0.62))
        for f in pl.faces:
            f.normal_flip() if f.normal.y > 0 else None
        set_uv(pl, lambda c: (c.x / 0.44 + 0.5, c.z / 0.62 + 0.5))
        o = a.part(f'Poster_{i + 1:02d}_Art', pl, f'poster{i + 1}', bevel=0, parent=g, ao=False)
        o['uv_keep'] = True
    return a


def build_neon():
    a = Asset('neon_sign', ao_res=0)
    a.meta = dict(use='TYCOON neon text (emissive pink, extruded 12 mm). Origin = centre, faces +Z. Intended above the monitor; the game adds a pink light + bloom.', front='+Z')
    cu = bpy.data.curves.new('neon', 'FONT')
    cu.body = 'TYCOON'
    cu.size = 0.4  # scaled by 0.5 after conversion (QA-clean at this size)
    cu.extrude = 0.006
    cu.bevel_depth = 0.0025
    cu.bevel_resolution = 1
    cu.resolution_u = 3
    cu.align_x = 'CENTER'
    cu.align_y = 'CENTER'
    ob = bpy.data.objects.new('neon', cu)
    a.scene.collection.objects.link(ob)
    dg = bpy.context.evaluated_depsgraph_get()
    me = bpy.data.meshes.new_from_object(ob.evaluated_get(dg), depsgraph=dg)
    bpy.data.objects.remove(ob)
    bm = bmesh.new()
    bm.from_mesh(me)
    bpy.data.meshes.remove(me)
    for lay in list(bm.loops.layers.uv):  # drop the converter's UVMap, UV0 is set below
        bm.loops.layers.uv.remove(lay)
    bm_xf(bm, rot=(math.pi / 2, 0, 0), scale=(0.5, 0.5, 0.5))
    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-5)
    bmesh.ops.triangulate(bm, faces=bm.faces[:])
    bmesh.ops.dissolve_degenerate(bm, dist=1e-5, edges=bm.edges[:])
    bmesh.ops.delete(bm, geom=[f for f in bm.faces if f.calc_area() < 1e-9], context='FACES_ONLY')
    bmesh.ops.delete(bm, geom=[v for v in bm.verts if not v.link_faces], context='VERTS')
    xs = [v.co.x for v in bm.verts]
    set_uv(bm, lambda c: (c.x + 0.37 * c.y, c.z + 0.61 * c.y))  # oblique projection: no collapsed faces
    a.part('Neon_Text', bm, 'glow_pink', bevel=0, ao=False, shade_angle=60)['uv_keep'] = True
    a.part('Neon_Rail', tbox((max(xs) - min(xs) - 0.04, 0.006, 0.01), ((max(xs) + min(xs)) / 2, 0.0058, 0.008), 0.0015, 1), 'black_metal', bevel=0, ao=False)
    return a


def build_string_lights():
    a = Asset('string_lights', ao_res=0, world=True)
    a.meta = dict(use='Fairy-light string along the north wall under the ceiling, in WORLD space (origin = game origin). Bulbs are one emissive mesh (String_Bulbs).', placed='world')
    pts = []
    n = 70
    x0, x1 = X0 + 0.25, X1 - 0.35
    for i in range(n + 1):
        u = i / n
        pts.append((x0 + u * (x1 - x0), Y1 - 0.06, H - 0.12 - abs(math.sin(u * math.pi * 6)) * 0.08))
    a.part('String_Wire', bm_tube(pts, 0.0035, 5, caps=True), 'black_metal', bevel=0, ao=False)
    bulbs = []
    nb = 28
    for k in range(nb):
        u = (k + 0.5) / nb
        i = int(u * n)
        p = Vector(pts[i])
        bulbs.append(bm_sphere(0.018, 6, 4, center=(p.x, p.y, p.z - 0.019)))
    a.meta['cams'] = [((-0.4, -1.8, 1.5), (-0.4, 4.0, 2.3)), ((3.0, -2.0, 1.2), (-2.0, 4.0, 2.4))]
    a.part('String_Bulbs', bm_merge(*bulbs), 'glow_warm', bevel=0, ao=False, shade_angle=80)
    return a


# ------------------------------------------------------------------ small props
def build_mug(color):
    a = Asset(f'mug_{color}', ao_res=0)
    a.meta = dict(use=f'Coffee mug ({color}), 9 cm tall, origin = base centre. Mug_Coffee is a separate surface.', front='+Z')
    prof = [(0, 0), (0.04, 0), (0.044, 0.005), (0.045, 0.088), (0.0435, 0.09), (0.041, 0.088), (0.0405, 0.012), (0, 0.012)]
    a.part('Mug_Body', bm_lathe(prof, 24), f'ceramic_{color}', bevel=0, shade_angle=50, collider='cylinder')
    pts = catmull([(0.043, 0, 0.076), (0.072, 0, 0.072), (0.082, 0, 0.046), (0.071, 0, 0.02), (0.043, 0, 0.014)], 4)
    a.part('Mug_Handle', bm_tube(pts, 0.0065, 8, caps=False), f'ceramic_{color}', bevel=0, ao=False)
    a.part('Mug_Coffee', cut(bm_cyl(0.0393, 0.003, 24, center=(0, 0, 0.075)), '-z'), 'coffee', bevel=0, ao=False)
    return a


def build_duck():
    a = Asset('duck', ao_res=0)
    a.meta = dict(use='Rubber duck, ~10 cm long, origin = base centre, beak toward +Z.', front='+Z')
    body = bm_merge(bm_sphere(0.04, 20, 12, scale=(1.0, 1.25, 0.95), center=(0, 0, 0.038)), bm_sphere(0.025, 16, 10, center=(0, -0.036, 0.078)),
                    bm_xf(bm_cyl(0.014, 0.034, 8, r2=0.0), loc=(0, 0.056, 0.052), rot=(-1.1, 0, 0)))
    a.part('Duck_Body', body, 'duck_yellow', bevel=0, ao=False, collider='box')
    a.part('Duck_Beak', bevelled(bm_box((0.022, 0.022, 0.009), (0, -0.062, 0.074)), 0.003, 1), 'duck_orange', bevel=0, ao=False)
    eyes = bm_merge(bm_sphere(0.0042, 8, 5, center=(-0.0125, -0.05, 0.084)), bm_sphere(0.0042, 8, 5, center=(0.0125, -0.05, 0.084)))
    a.part('Duck_Eyes', eyes, 'black_gloss', bevel=0, ao=False)
    return a


def build_keyboard():
    a = Asset('keyboard', ao_res=0)
    a.meta = dict(use='Compact gaming keyboard 0.44 x 0.135 m with RGB underglow strip. Origin = centre of the underside, rows run along Z (spacebar toward +Z).', front='+Z')
    a.part('Keyboard_Body', bm_box((0.44, 0.135, 0.017), (0, 0, 0.0115)), 'plastic_dark', bevel=0.005, seg=2, collider='box')
    a.part('Keyboard_Glow', bm_box((0.447, 0.142, 0.004), (0, 0, 0.002)), 'glow_rgb', bevel=0.001, seg=1, ao=False)
    keys = []
    pitch = 0.0295
    rows = [(0.0443, [1.0] * 14), (0.0148, [1.0] * 14), (-0.0148, [1.0] * 14), (-0.0443, [1.0] * 3 + [6.0] + [1.0] * 3)]
    for y, row in rows:
        total = sum(row) * pitch
        x = -total / 2
        for wgt in row:
            wk = wgt * pitch - 0.003
            cx = x + wgt * pitch / 2
            x += wgt * pitch
            k = bmesh.new()
            bmesh.ops.create_cone(k, cap_ends=True, segments=4, radius1=0.5, radius2=0.5, depth=1.0)
            bmesh.ops.rotate(k, verts=k.verts, cent=(0, 0, 0), matrix=Matrix.Rotation(math.pi / 4, 3, 'Z'))
            for v in k.verts:  # unit cube-ish frustum
                top = v.co.z > 0
                sx = wk * (0.82 if top else 1.0)
                sy = (pitch - 0.003) * (0.82 if top else 1.0)
                v.co = ((v.co.x * math.sqrt(2)) * sx, (v.co.y * math.sqrt(2)) * sy, 0.019 + (0.008 if top else 0.0))
            bmesh.ops.translate(k, vec=(cx, y, 0), verts=k.verts)
            k.faces.ensure_lookup_table()
            keys.append(k)
    a.part('Keyboard_Keys', bm_merge(*keys), 'plastic_key', bevel=0, ao=False, shade_angle=50)
    return a


def build_mouse():
    a = Asset('mouse', ao_res=0)
    a.meta = dict(use='Gaming mouse ~ 6.4 x 11 cm. Origin = base centre, nose toward +Z.', front='+Z')
    bm = bm_sphere(1.0, 28, 14, scale=(0.032, 0.055, 0.022))
    bmesh.ops.delete(bm, geom=[v for v in bm.verts if v.co.z < -1e-6], context='VERTS')
    for v in bm.verts:
        v.co.x *= 0.78 + 0.22 * (v.co.y / 0.055 + 1) / 2
        v.co.z = max(v.co.z, 0.0)
    bmesh.ops.holes_fill(bm, edges=[e for e in bm.edges if e.is_boundary], sides=0)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    a.part('Mouse_Body', bm, 'plastic_dark', bevel=0, ao=False, shade_angle=60, collider='box')
    whl = bm_cyl(0.0075, 0.007, 12, center=(0, 0, 0))
    bm_xf(whl, loc=(0, -0.03, 0.0195), rot=(0, math.pi / 2, 0))
    a.part('Mouse_Wheel', whl, 'glow_rgb', bevel=0, ao=False)
    return a


def build_deskmat():
    a = Asset('deskmat', ao_res=0)
    a.meta = dict(use='Cloth desk mat 0.9 x 0.4 m x 4 mm. Origin = centre of the underside.', front='+Z')
    a.part('Deskmat', bm_prism(rounded_rect(0.9, 0.4, 0.015, 4), 0.0, 0.004, top_inset=0.001), 'deskmat', bevel=0, ao=False, shade_angle=60)
    return a


SMALL_PROPS = {'mug_cream', 'mug_red', 'duck', 'keyboard', 'mouse', 'deskmat', 'desk_lamp', 'neon_sign', 'string_lights', 'posters'}
ASSETS = {
    'room_shell': build_shell, 'desk': build_desk, 'monitor_ultrawide': build_monitor, 'desk_chair': build_chair, 'rug': build_rug,
    'wall_shelf': build_shelf, 'plant_monstera': build_plant, 'desk_lamp': build_lamp, 'posters': build_posters, 'neon_sign': build_neon,
    'string_lights': build_string_lights, 'mug_cream': lambda: build_mug('cream'), 'mug_red': lambda: build_mug('red'), 'duck': build_duck,
    'keyboard': build_keyboard, 'mouse': build_mouse, 'deskmat': build_deskmat,
}
# Suggested default placements in GAME coordinates (x, y, z, yaw about +Y). Hints only; src/world owns the real layout.
PLACEMENTS = {
    'desk': dict(pos=[-0.2, 0, -3.54], yaw=0), 'monitor_ultrawide': dict(pos=[-0.2, DESK_TOP_Y, -3.62], yaw=0),
    'keyboard': dict(pos=[-0.2, DESK_TOP_Y + 0.004, -3.3], yaw=0), 'mouse': dict(pos=[0.35, DESK_TOP_Y + 0.004, -3.3], yaw=0),
    'deskmat': dict(pos=[-0.1, DESK_TOP_Y, -3.33], yaw=0), 'desk_chair': dict(pos=[-0.2, 0, -2.6], yaw=0),
    'rug': dict(pos=[0.1, 0.0, -0.4], yaw=0), 'plant_monstera': dict(pos=[3.1, 0, -2.4], yaw=0),
    'desk_lamp': dict(pos=[-0.95, DESK_TOP_Y, -3.75], yaw=0), 'mug_cream': dict(pos=[0.7, DESK_TOP_Y, -3.55], yaw=0),
    'mug_red': dict(pos=[0.85, DESK_TOP_Y, -3.4], yaw=0), 'duck': dict(pos=[-0.55, DESK_TOP_Y, -3.55], yaw=0),
    'neon_sign': dict(pos=[-0.35, 1.9, -3.97], yaw=0), 'posters': dict(pos=[0.95, 2.05, -3.98], yaw=0),
    'wall_shelf': dict(pos=[1.75, 1.5, -3.89], yaw=0, also=[dict(pos=[-2.2, 1.45, -3.89], yaw=0), dict(pos=[3.49, 1.45, -3.0], yaw=-1.5708), dict(pos=[-4.29, 1.6, 1.3], yaw=1.5708)]),
}


# ------------------------------------------------------------------ driver
def to_game(v):
    return [round(v.x, 4), round(v.z, 4), round(-v.y, 4)]


def colliders(a):
    out = []
    for o in a.parts:
        kind = o.get('collider')
        if not kind:
            continue
        pts = [o.matrix_world @ Vector(c) for c in o.bound_box]
        lo = Vector((min(p.x for p in pts), min(p.y for p in pts), min(p.z for p in pts)))
        hi = Vector((max(p.x for p in pts), max(p.y for p in pts), max(p.z for p in pts)))
        ctr, half = to_game((lo + hi) / 2), [round((hi.x - lo.x) / 2, 4), round((hi.z - lo.z) / 2, 4), round((hi.y - lo.y) / 2, 4)]
        if kind == 'cylinder':
            out.append(dict(node=o.name, shape='cylinder', center=ctr, radius=round(max(half[0], half[2]), 4), halfHeight=half[1]))
        else:
            out.append(dict(node=o.name, shape='box', center=ctr, half=half))
    return out


def run_qa(a, report):
    sys_paths = [p for p in (C.HERE.parent.parent / '.claude' / 'skills' / 'blender-asset-qa' / 'scripts',) if p.exists()]
    if not sys_paths:
        return {'skipped': 'blender-asset-qa script not found'}
    if str(sys_paths[0]) not in sys.path:
        sys.path.insert(0, str(sys_paths[0]))
    import qa_check
    bpy.context.view_layer.update()
    groups = [[o.name for o in a.parts]]
    if a.meta.get('qa_groups'):
        groups = [[o.name for o in a.parts if o.name.startswith(f'Poster_{i:02d}')] for i in (1, 2, 3)]
    res = []
    for names in groups:
        r = qa_check.run(objects=names, profile='game', eps=0.001, tol=0.003)
        # UV0 is the tiling material UV (overlap is intended); the AO map lives on UV1 and must not overlap
        for n in names:
            ob = bpy.data.objects[n]
            if 'UV1' in ob.data.uv_layers:
                ob.data.uv_layers.active = ob.data.uv_layers['UV1']
        r1 = qa_check.run(objects=names, profile='game', eps=0.001, tol=0.003)
        bad = {n: m['uv_overlap_pct'] for n, m in r1['objects'].items() if 'UV1' in bpy.data.objects[n].data.uv_layers and m.get('uv_overlap_pct', 0) > 2}
        e = [x for x in r['errors']] + ([f'UV1 (AO) overlap: {bad}'] if bad else [])
        w = [x for x in r['warnings'] if 'UV overlap' not in x]
        res.append(dict(passed=not e, errors=e, warnings=w, ground_z=r['ground_z'], uv1_ao_overlap_pct_max=max([m.get('uv_overlap_pct', 0) for n, m in r1['objects'].items() if 'UV1' in bpy.data.objects[n].data.uv_layers] or [0])))
    return res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--only', default='')
    ap.add_argument('--rebake', action='store_true')
    ap.add_argument('--no-qa', action='store_true')
    ap.add_argument('--review', default='')
    ap.add_argument('--out', default=str(OUT))
    args = ap.parse_args(sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else sys.argv[1:])
    out = C.pathlib.Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    C.make_images(force=args.rebake)
    C.bake_tiles(force=args.rebake)
    names = [n for n in ASSETS if not args.only or n in args.only.split(',')]
    manifest_path = out / 'manifest.json'
    manifest = json.loads(manifest_path.read_text()) if manifest_path.exists() else {}
    assets_m = manifest.get('assets', {})
    for n in names:
        a = ASSETS[n]()
        qa = None if args.no_qa else (lambda asset: run_qa(asset, None))
        qa_res = a.finalize(out, qa)
        tris = a.stats()
        total = sum(tris.values())
        path = out / f'{n}.glb'
        info = a.export(path)
        if args.review:
            C.review(a, os.path.join(args.review, f'{n}.png'), cams=a.meta.get('cams'), light=a.meta.get('light'))
        j = info['json']
        nodes = [nd['name'] for nd in j['nodes']]
        # size in game axes from mesh bounds
        pts = [o.matrix_world @ Vector(c) for o in a.parts for c in o.bound_box]
        lo = Vector((min(p.x for p in pts), min(p.y for p in pts), min(p.z for p in pts)))
        hi = Vector((max(p.x for p in pts), max(p.y for p in pts), max(p.z for p in pts)))
        entry = dict(file=f'{n}.glb', bytes=info['bytes'], triangles=total, triangles_by_node=tris, nodes=nodes,
                     materials=[m['name'] for m in j.get('materials', [])], images=len(j.get('images', [])),
                     extensions=j.get('extensionsUsed', []), size_m=[round(hi.x - lo.x, 3), round(hi.z - lo.z, 3), round(hi.y - lo.y, 3)],
                     bounds_min=to_game(lo), bounds_max=to_game(hi), colliders=colliders(a), qa=qa_res)
        entry.update({k: v for k, v in a.meta.items() if k not in ('qa_groups', 'cams', 'light')})
        if n in PLACEMENTS:
            entry['suggested_placement'] = PLACEMENTS[n]
        assets_m[n] = entry
        print(f'{n}: {info["bytes"] / 1024:.0f} KB, {total} tris')
    order = list(ASSETS)
    fails = [(k, q['errors']) for k, v in assets_m.items() for q in (v.get('qa') or []) if not q.get('passed', True)]
    over = [(k, t) for k, v in assets_m.items() for t in [v['triangles']] if k in SMALL_PROPS and t > 2000]
    manifest = dict(
        generator='tools/blender/build_assets.py (Blender bpy 5.3)',
        coordinate_system='glTF Y-up, metres. Props: origin at the base centre, front faces +Z unless the entry says otherwise. room_shell and string_lights are in WORLD space (game origin).',
        room=dict(x0=-4.4, x1=3.6, z0=-4.0, z1=2.5, height=2.7, door=dict(x=1.6, w=0.9, h=2.05), window=dict(z=-1.0, y=1.55, w=1.6, h=1.15, depth=0.16)),
        loader='GLTFLoader with MeshoptDecoder (EXT_meshopt_compression). Textures are WebP (EXT_texture_webp), supported by three.js GLTFLoader.',
        screen_mesh=dict(asset='monitor_ultrawide', node='Monitor_Screen', material='M_screen',
                         how='Replace material.emissiveMap (and keep emissive white, emissiveIntensity 1) with the canvas texture; UV0 covers the full 21:9 panel, flipY handled by the loader. Texture aspect 2.34:1.'),
        ao_note='Baked AO sits in occlusionTexture on TEXCOORD_1 (aoMap.channel = 1, set automatically by GLTFLoader). Parts without UV1 have no AO.',
        total_bytes=sum(v['bytes'] for v in assets_m.values()),
        assets={k: assets_m[k] for k in order if k in assets_m},
    )
    manifest_path.write_text(json.dumps(manifest, indent=1))
    print('total', manifest['total_bytes'] / 1e6, 'MB')
    assert not fails, f'QA errors: {fails}'
    assert not over, f'small props over 2000 tris: {over}'
    assert manifest['total_bytes'] < 6_000_000, 'room assets exceed the 6 MB budget'


if __name__ == '__main__':
    main()
