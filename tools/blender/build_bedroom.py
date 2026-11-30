"""Builds the bedroom furniture / fixtures / props GLBs into public/assets/bedroom/ with Blender (bpy 5.x).

    python tools/blender/build_bedroom.py [--only bed,nightstand] [--no-qa] [--review DIR]

Reuses bl_common (materials, AO bake, meshopt export) and build_assets (QA, collider hints). Geometry is written in
GAME space (y up, front +z, metres, mirroring the procedural builders in src/world/*.ts) and turned into Blender
space (x, -z, y) per part, so the numbers here can be compared 1:1 with the TypeScript they replace.
"""
import argparse
import json
import math
import os
import random
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import build_assets as B  # noqa: E402  (imports bpy before bmesh)
import bmesh  # noqa: E402
import bpy  # noqa: E402
from mathutils import Matrix, Vector  # noqa: E402

import bl_common as C  # noqa: E402
from bl_common import Asset, bm_box, bm_cyl, bm_grid, bm_lathe, bm_merge, bm_sphere, bm_tube, bm_xf, catmull, rounded_rect  # noqa: E402,F401

OUT = B.REPO / 'public' / 'assets' / 'bedroom'
lin = B.lin

# ------------------------------------------------------------------ extra materials (scene-linear)
C.MATS.update({
    'paint_white': dict(base=(0.74, 0.72, 0.67), rough=0.45),
    'paint_cream': dict(base=(0.80, 0.75, 0.64), rough=0.42),
    'table_leg': dict(base=(0.79, 0.76, 0.69), rough=0.45),
    'sheet': dict(base=(0.84, 0.82, 0.76), rough=0.92, tex='fabric', tile=0.25),
    'blanket': dict(base=(0.05, 0.11, 0.26), rough=0.95, tex='fabric', tile=0.35, double=True),
    'throw': dict(base=(0.56, 0.17, 0.05), rough=0.95, tex='fabric', tile=0.25),
    'beanbag': dict(base=(1.0, 1.0, 1.0), rough=0.9, tex='fabric', tile=0.3),  # tinted per instance in the game
    'curtain': dict(base=(0.58, 0.47, 0.3), rough=0.95, tex='fabric', tile=0.3, double=True),
    'cardboard': dict(base=(0.40, 0.24, 0.10), rough=0.88, tex='fabric', tile=0.8),
    'tape': dict(base=(0.62, 0.52, 0.32), rough=0.3),
    'crusty': dict(base=(0.62, 0.58, 0.46), rough=0.62),
    'crusty_light': dict(base=(0.70, 0.66, 0.54), rough=0.55),
    'radiator': dict(base=(0.86, 0.85, 0.80), rough=0.32),
    'cutmat': dict(base=(0.03, 0.15, 0.08), rough=0.8),
    'piggy': dict(base=(0.92, 0.36, 0.5), rough=0.22),
    'fan_blade': dict(base=(0.06, 0.32, 0.55), rough=0.35),
    'white_plastic': dict(base=(0.8, 0.8, 0.78), rough=0.38),
    'lava_glass': dict(base=(1.0, 1.0, 1.0), rough=0.12, emit=(1.0, 1.0, 1.0), emit_strength=0.9),  # tinted per instance
    'frosted': dict(base=(0.95, 0.92, 0.86), rough=0.25, emit=(1.0, 0.85, 0.65), emit_strength=2.2),
    'led_green': dict(base=(0.01, 0.05, 0.01), rough=0.3, emit=(0.22, 1.0, 0.42), emit_strength=5.0),
    'led_amber': dict(base=(0.05, 0.03, 0.0), rough=0.3, emit=(1.0, 0.68, 0.17), emit_strength=5.0),
    'led_blue': dict(base=(0.0, 0.0, 0.0), rough=0.3, emit=(0.3, 0.64, 1.0), emit_strength=4.0),
    'snake_leaf': dict(base=(1.0, 1.0, 1.0), rough=0.45, vcol=True, double=True),
    'plant_leaf': dict(base=(0.09, 0.28, 0.08), rough=0.5, double=True),
    'photo': dict(color_img='mom_photo', rough=0.5),
    'glass_dark': dict(base=(0.012, 0.013, 0.013), rough=0.12),
})
SMALL = {'beanbag', 'box', 'fan', 'lava_lamp', 'piggy', 'plant_snake', 'sill_plant', 'ceiling_lamp', 'monitor_flat', 'pc_tower', 'desk_riser', 'radiator'}


def make_images():
    from PIL import Image, ImageDraw, ImageFont
    p = C.TEXDIR / 'mom_photo.png'
    if p.exists():
        return
    im = Image.new('RGB', (192, 256), (243, 217, 192))
    d = ImageDraw.Draw(im)
    for y in range(256):
        d.line([(0, y), (192, y)], fill=(int(150 + 60 * y / 256), int(185 - 30 * y / 256), int(215 - 40 * y / 256)))
    d.ellipse([56, 46, 136, 136], fill=(232, 190, 160))  # face
    d.chord([40, 26, 152, 120], 180, 360, fill=(110, 62, 40))  # hair
    d.ellipse([78, 82, 86, 90], fill=(40, 30, 30))
    d.ellipse([106, 82, 114, 90], fill=(40, 30, 30))
    d.arc([80, 96, 112, 118], 20, 160, fill=(150, 60, 60), width=3)
    d.rounded_rectangle([30, 140, 162, 256], 40, fill=(190, 70, 90))
    f = '/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf'
    font = ImageFont.truetype(f, 30) if os.path.exists(f) else ImageFont.load_default()
    d.text((52, 196), 'MOM', font=font, fill=(255, 240, 230))
    im.save(p)


# ------------------------------------------------------------------ game-space helpers
TO_BL = Matrix.Rotation(math.pi / 2, 4, 'X')  # game (x, y, z) -> blender (x, -z, y)


def box(w, h, d, x=0.0, y=0.0, z=0.0, bev=0.003, seg=1, drop=(), rot=None):
    """Bevelled box in game space; drop = game-axis faces to delete before bevelling ('+y', '-z', ...)."""
    b = bm_box((w, h, d))
    if drop:
        B.cut(b, *drop)
    if bev:
        B.bevelled(b, min(bev, w / 2.2, h / 2.2, d / 2.2), seg)
    return bm_xf(b, loc=(x, y, z), rot=rot or (0, 0, 0))


def ycyl(rb, rt, h, x=0.0, y=0.0, z=0.0, segs=16, caps=True):
    """Cylinder along game y (rb bottom radius, rt top radius), centred at (x, y, z)."""
    b = bmesh.new()
    bmesh.ops.create_cone(b, cap_ends=caps, segments=segs, radius1=rb, radius2=rt, depth=h)
    bm_xf(b, rot=(-math.pi / 2, 0, 0))
    return bm_xf(b, loc=(x, y, z))


def xf(b, loc=(0, 0, 0), rot=(0, 0, 0), scale=(1, 1, 1)):
    return bm_xf(b, loc=loc, rot=rot, scale=scale)


def gpart(a, name, bms, spec, pivot=None, **kw):
    bm = bm_merge(*bms) if isinstance(bms, (list, tuple)) else bms
    bmesh.ops.transform(bm, matrix=TO_BL, verts=bm.verts)
    bm.normal_update()
    if pivot is not None:
        pivot = (pivot[0], -pivot[2], pivot[1])
    kw.setdefault('bevel', 0)
    return a.part(name, bm, spec, pivot=pivot, **kw)


def lathe_y(profile, segs=20):
    """bm_lathe around game y: profile (r, y)."""
    b = bm_lathe(profile, segs)
    return xf(b, rot=(-math.pi / 2, 0, 0))


def faces_up(bm, axis=1):
    """Flip an open sheet so its average normal points +axis (game space)."""
    bm.normal_update()
    s = sum(f.normal[axis] * f.calc_area() for f in bm.faces)
    if s < 0:
        for f in bm.faces:
            f.normal_flip()
    return bm


# ------------------------------------------------------------------ desk riser (src/world/furniture.ts DESK)
def build_riser():
    a = Asset('desk_riser', ao_res=256)
    a.meta = dict(use='Monitor riser 0.56 x 0.28 x 0.14 m (walnut, matches desk.glb). Origin = bottom centre on the desk top, front +Z.', front='+Z')
    rw, rh, rd = 0.56, 0.14, 0.28
    gpart(a, 'Riser_Top', box(rw, 0.025, rd, 0, rh - 0.0125, 0, 0.005, 2), 'walnut', collider='box')
    gpart(a, 'Riser_Legs', [box(0.025, rh - 0.025, rd - 0.02, sx * (rw / 2 - 0.03), (rh - 0.025) / 2, 0, 0.003, 1, drop=('+y',)) for sx in (-1, 1)], 'walnut')
    return a


# ------------------------------------------------------------------ bed
def blanket_pts(W=0.97, L=1.32, hang=0.2, foot=0.18, nx=26, ny=32):
    rc = 0.05
    ah = W / 2 - rc
    arc = rc * math.pi / 2
    smax = ah + arc + hang
    tflat = L - rc
    tmax = tflat + arc + foot
    r = random.Random(97)
    ph = [r.random() * math.tau for _ in range(6)]

    def drape(u):
        au = abs(u)
        if au <= ah:
            return u, 0.0
        sg = math.copysign(1, u)
        if au <= ah + arc:
            phi = (au - ah) / rc
            return sg * (ah + rc * math.sin(phi)), rc * (1 - math.cos(phi))
        dd = au - ah - arc
        return sg * (ah + rc + 0.03 * (dd / max(0.01, hang)) ** 2), rc + dd

    def fn(u, v):
        s = (u * 2 - 1) * smax
        t = (1 - v) * tmax
        x, ds = drape(s)
        dt = 0.0
        if t <= tflat:
            z = t
        elif t <= tflat + arc:
            phi = (t - tflat) / rc
            z = tflat + rc * math.sin(phi)
            dt = rc * (1 - math.cos(phi))
        else:
            dd = t - tflat - arc
            z = tflat + rc + 0.02 * (dd / foot) ** 2
            dt = rc + dd
        top = max(0, 1 - max(ds, dt) / 0.02)
        lump = 0.01 + 0.009 * math.sin(t * 7 + ph[0]) * math.sin(s * 5 + ph[1]) + 0.005 * math.sin(t * 13 + s * 4 + ph[2])
        hang_amt = min(1, max(ds, dt) / 0.12)
        q = t if ds > dt else s
        fold = (0.01 * math.sin(q * 18 + ph[3]) + 0.004 * math.sin(q * 41 + ph[4])) * hang_amt
        nx_ = math.copysign(1, s) if ds > 0.02 else 0
        nz_ = 1 if dt > 0.02 else 0
        return (x + nx_ * fold, lump * top - ds - dt, z + nz_ * fold)
    return bm_grid(nx, ny, fn)


def pillow(W, H, D, u=20, v=12):
    b = bm_sphere(1.0, u, v)
    for vt in b.verts:
        x, y, z = vt.co.x, vt.co.z, vt.co.y  # bmesh sphere is z-up: use z as game y
        sx = math.copysign(abs(x) ** 0.45, x)
        sz = math.copysign(abs(z) ** 0.45, z)
        edge = (1 - 0.55 * sx * sx) * (1 - 0.55 * sz * sz)
        vt.co = (sx * W / 2, y * H * edge / 2, sz * D / 2)
    bmesh.ops.remove_doubles(b, verts=b.verts, dist=1e-6)
    bmesh.ops.recalc_face_normals(b, faces=b.faces)
    return b


def build_bed():
    a = Asset('bed', ao_res=1024)
    a.meta = dict(use='Single bed 1.1 x 2.05 m: walnut frame with head/footboard, mattress, draped blanket, pillows. Origin = floor centre, headboard at -Z.', front='+Z')
    fr = [box(0.05, 0.2, 2.0, -0.5, 0.2, 0, 0.008), box(0.05, 0.2, 2.0, 0.5, 0.2, 0, 0.008), box(0.948, 0.04, 1.96, 0, 0.27, 0, 0.006, drop=('+x', '-x'))]
    fr += [box(0.06, 0.12, 0.06, lx, 0.06, lz, 0.006, drop=('+y',)) for lx, lz in ((-0.5, -0.94), (0.5, -0.94), (-0.5, 0.94), (0.5, 0.94))]
    hb = [box(1.1, 0.06, 0.07, 0, 0.92, -1.0, 0.015, 2), box(0.07, 0.95, 0.07, -0.53, 0.47, -1.0, 0.015, 2, drop=('+y',)), box(0.07, 0.95, 0.07, 0.53, 0.47, -1.0, 0.015, 2, drop=('+y',)),
          box(0.99, 0.38, 0.03, 0, 0.68, -1.0, 0.004)]
    hb += [box(0.035, 0.3, 0.012, -0.36 + i * 0.18, 0.68, -0.979, 0.003, drop=('-z',)) for i in range(5)]  # slats in relief
    fb = [box(1.1, 0.05, 0.06, 0, 0.5, 1.01, 0.012, 2), box(0.06, 0.475, 0.06, -0.53, 0.2375, 1.01, 0.012, 2, drop=('+y',)), box(0.06, 0.475, 0.06, 0.53, 0.2375, 1.01, 0.012, 2, drop=('+y',))]
    gpart(a, 'Bed_Frame', fr + hb + fb, 'walnut', collider='box')
    gpart(a, 'Bed_Mattress', box(0.95, 0.18, 1.92, 0, 0.39, 0, 0.05, 3), 'sheet')
    bl = faces_up(blanket_pts())
    gpart(a, 'Bed_Blanket', xf(bl, loc=(0, 0.495, -0.34)), 'blanket', ao=False, shade_angle=70)
    gpart(a, 'Bed_Turndown', box(0.99, 0.035, 0.16, 0, 0.497, -0.33, 0.015, 2, rot=(0.05, 0, 0)), 'sheet')
    gpart(a, 'Bed_Pillow', xf(pillow(0.62, 0.16, 0.36), loc=(0, 0.54, -0.72), rot=(-0.25, 0, 0)), 'sheet', shade_angle=70)
    gpart(a, 'Bed_Throw', xf(pillow(0.36, 0.13, 0.36), loc=(0.18, 0.59, -0.6), rot=(-0.9, 0.3, 0.1)), 'throw', shade_angle=70)
    return a


# ------------------------------------------------------------------ nightstand
def build_nightstand():
    a = Asset('nightstand', ao_res=512)
    a.meta = dict(use='Nightstand 0.42 x 0.55 x 0.38 m with one drawer (Nightstand_Drawer + _Knob share a pivot at the closed drawer front) and an alarm clock. Origin = floor centre, front +Z.', front='+Z')
    W, H, D = 0.42, 0.55, 0.38
    body = [box(W, 0.03, D, 0, H - 0.015, 0, 0.006, 2),
            box(0.02, H - 0.05, D - 0.01, -W / 2 + 0.01, (H - 0.05) / 2 + 0.02, 0, 0.003, drop=('+y',)),
            box(0.02, H - 0.05, D - 0.01, W / 2 - 0.01, (H - 0.05) / 2 + 0.02, 0, 0.003, drop=('+y',)),
            box(W - 0.04, 0.02, D - 0.02, 0, 0.03, 0, 0.002),
            box(W - 0.04, H - 0.07, 0.012, 0, (H - 0.07) / 2 + 0.02, -D / 2 + 0.012, 0.0, drop=('+x', '-x', '+y', '-y')),
            box(W - 0.04, 0.02, D - 0.02, 0, 0.2, 0, 0.002, drop=('+x', '-x'))]
    gpart(a, 'Nightstand_Body', body, 'shelf_wood', collider='box')
    dz = D / 2 - 0.01
    gpart(a, 'Nightstand_Drawer', box(W - 0.05, 0.2, 0.02, 0, 0.37, dz, 0.005, 2), 'shelf_wood', pivot=(0, 0.37, dz))
    gpart(a, 'Nightstand_Knob', xf(bm_sphere(0.016, 12, 8), loc=(0, 0.37, dz + 0.023)), 'brass', pivot=(0, 0.37, dz), ao=False)
    gpart(a, 'Nightstand_Clock', box(0.12, 0.07, 0.05, 0.1, H + 0.035, -0.05, 0.01, 2), 'plastic_dark')
    return a


# ------------------------------------------------------------------ craft table
def build_table():
    a = Asset('craft_table', ao_res=512)
    a.meta = dict(use='Craft table 1.4 x 0.76 x 0.65 m: wood top, painted legs + stretchers, green cutting mat. Origin = floor centre, front +Z.', front='+Z')
    W, D, T = 1.4, 0.65, 0.74
    gpart(a, 'Table_Top', box(W, 0.04, D, 0, T, 0, 0.008, 2), 'shelf_wood', collider='box')
    lx, lz = W / 2 - 0.06, D / 2 - 0.06
    legs = [box(0.045, T - 0.02, 0.045, px, (T - 0.02) / 2, pz, 0.006, drop=('+y',)) for px, pz in ((-lx, -lz), (lx, -lz), (-lx, lz), (lx, lz))]
    legs += [box(0.02, 0.04, D - 0.165, -lx, 0.18, 0, 0.002, drop=('+z', '-z')), box(0.02, 0.04, D - 0.165, lx, 0.18, 0, 0.002, drop=('+z', '-z')),
             box(W - 0.165, 0.04, 0.02, 0, 0.18, -lz, 0.002, drop=('+x', '-x'))]
    legs += [box(W - 0.165, 0.06, 0.02, 0, T - 0.05, sz * lz, 0.002, drop=('+x', '-x', '+y')) for sz in (-1, 1)]  # aprons
    gpart(a, 'Table_Frame', legs, 'table_leg')
    gpart(a, 'Table_Mat', box(0.45, 0.004, 0.3, -0.35, T + 0.022, 0.05, 0.0015, drop=('-y',)), 'cutmat', ao=False)
    return a


# ------------------------------------------------------------------ bookcase
BOOKCASE = dict(w=0.95, h=1.9, d=0.34, shelves=[0.06, 0.42, 0.8, 1.18, 1.56])
BOOK_COLS = [lin(c) for c in ((0.64, 0.23, 0.23), (0.23, 0.42, 0.64), (0.88, 0.69, 0.25), (0.29, 0.55, 0.29), (0.48, 0.29, 0.64), (0.84, 0.8, 0.71), (0.17, 0.17, 0.17), (0.77, 0.42, 0.23), (0.35, 0.5, 0.56))]


def build_bookcase():
    a = Asset('bookcase', ao_res=1024)
    a.meta = dict(use='Bookcase 0.95 x 1.9 x 0.34 m, plinth + 4 shelves, books on shelves 1-4 (same runs as src/world/furniture.ts). Origin = floor centre, front +Z.', front='+Z')
    W, H, D, sh = BOOKCASE['w'], BOOKCASE['h'], BOOKCASE['d'], BOOKCASE['shelves']
    T = 0.022
    body = [box(T, H, D, -W / 2 + T / 2, H / 2, 0, 0.004), box(T, H, D, W / 2 - T / 2, H / 2, 0, 0.004), box(W - 2 * T, T, D, 0, H - T / 2, 0, 0.004, drop=('+x', '-x')),
            box(W - 2 * T, H - T - sh[0], 0.008, 0, sh[0] + (H - T - sh[0]) / 2, -D / 2 + 0.004, 0, drop=('+x', '-x', '+y', '-y')),
            box(W - 2 * T, sh[0], D - 0.02, 0, sh[0] / 2, 0.01, 0.004, drop=('+x', '-x', '-y'))]
    body += [box(W - 2 * T, T, D - 0.02 - 0.008, 0, y - T / 2, 0.014, 0.003, drop=('+x', '-x', '-z')) for y in sh[1:]]
    gpart(a, 'Bookcase_Body', body, 'shelf_wood', collider='box')
    br = random.Random(311)
    runs = [(1, -0.42, 0.42), (2, -0.42, -0.05), (3, 0.05, 0.42), (4, -0.42, -0.15)]
    books = []
    cream = lin((0.85, 0.8, 0.68))
    for si, x0, x1 in runs:
        y = sh[si]
        cx = x0
        while cx < x1 - 0.03:
            bw, bh, bd = 0.025 + br.random() * 0.02, 0.2 + br.random() * 0.09, 0.17 + br.random() * 0.06
            col = BOOK_COLS[br.randrange(len(BOOK_COLS))]
            b = box(bw, bh, bd, cx + bw / 2, y + bh / 2, -D / 2 + 0.009 + bd / 2, 0.002, drop=('-y',))
            B.paint(b, lambda f, col=col: cream if abs(f.normal.y) > 0.8 else col)
            books.append(b)
            cx += bw + 0.002
    gpart(a, 'Bookcase_Books', books, 'books', shade_angle=50)
    return a


# ------------------------------------------------------------------ dresser
def build_dresser():
    a = Asset('dresser', ao_res=512)
    a.meta = dict(use='Dresser 1.13 x 0.86 x 0.5 m, three drawers (Dresser_Drawer_N + Dresser_Knobs_N share a pivot at the closed front, N=1 bottom), framed photo on top. Origin = floor centre, front +Z.', front='+Z')
    W, H, D = 1.1, 0.86, 0.48
    body = [box(W + 0.03, 0.03, D + 0.02, 0, H - 0.015, 0.005, 0.008, 2),
            box(0.025, H - 0.1, D, -W / 2 + 0.0125, (H - 0.1) / 2 + 0.07, 0, 0.003, drop=('+y',)),
            box(0.025, H - 0.1, D, W / 2 - 0.0125, (H - 0.1) / 2 + 0.07, 0, 0.003, drop=('+y',)),
            box(W - 0.05, 0.03, D, 0, 0.085, 0, 0.002, drop=('+x', '-x')),
            box(W - 0.05, H - 0.1 - 0.03, 0.01, 0, 0.1 + (H - 0.13) / 2, -D / 2 + 0.005, 0, drop=('+x', '-x', '+y', '-y'))]
    body += [ycyl(0.018, 0.025, 0.07, sx * (W / 2 - 0.05), 0.035, sz * (D / 2 - 0.05), 12) for sx in (-1, 1) for sz in (-1, 1)]
    gpart(a, 'Dresser_Body', body, 'paint_white', collider='box')
    dh = (H - 0.15) / 3
    for i in range(3):
        y, z = 0.11 + dh / 2 + i * dh, D / 2 - 0.008
        gpart(a, f'Dresser_Drawer_{i + 1}', box(W - 0.06, dh - 0.02, 0.022, 0, y, z, 0.006, 2), 'paint_white', pivot=(0, y, z))
        gpart(a, f'Dresser_Knobs_{i + 1}', [xf(bm_sphere(0.018, 12, 8), loc=(kx, y, z + 0.027)) for kx in (-0.25, 0.25)], 'brass', pivot=(0, y, z), ao=False)
    # photo frame on top, leaning back (rotation x = -0.12 about its centre)
    fr = [box(0.02, 0.2, 0.015, sx * 0.07, 0, 0, 0.003) for sx in (-1, 1)] + [box(0.12, 0.02, 0.015, 0, sy * 0.09, 0, 0.003, drop=('+x', '-x')) for sy in (-1, 1)]
    fr.append(box(0.12, 0.16, 0.004, 0, 0, -0.004, 0, drop=('+x', '-x', '+y', '-y')))
    fr.append(box(0.03, 0.11, 0.012, 0, -0.045, -0.012, 0.002, rot=(-0.35, 0, 0)))  # strut
    tf = lambda b: xf(xf(b, rot=(-0.12, 0, 0)), loc=(-0.38, H + 0.1, -0.1))  # noqa: E731
    gpart(a, 'Dresser_Photo_Frame', [tf(b) for b in fr], 'walnut', ao=False)
    pic = bm_grid(1, 1, lambda u, v: ((u - 0.5) * 0.12, (v - 0.5) * 0.16, 0.002))
    faces_up(pic, 2)
    B.set_uv(pic, lambda c: (c.x / 0.12 + 0.5, c.y / 0.16 + 0.5))
    gpart(a, 'Dresser_Photo', tf(pic), 'photo', ao=False)['uv_keep'] = True
    return a


# ------------------------------------------------------------------ PC tower (beige, 90s)
def build_pc():
    a = Asset('pc_tower', ao_res=512)
    a.meta = dict(use='Beige 90s PC tower 0.2 x 0.42 x 0.44 m. PC_Power (button, pivot at its centre), PC_LED_Power / PC_LED_HDD are separate nodes. Origin = floor centre, front +Z.', front='+Z')
    gpart(a, 'PC_Case', [box(0.2, 0.42, 0.44, 0, 0.21, 0, 0.012, 2), box(0.196, 0.41, 0.02, 0, 0.21, 0.229, 0.008, 2, drop=('-z',))], 'crusty', collider='box')
    bays = [box(0.16, 0.042, 0.006, 0, 0.37, 0.241, 0.002, drop=('-z',)), box(0.16, 0.042, 0.006, 0, 0.322, 0.241, 0.002, drop=('-z',)), box(0.1, 0.026, 0.006, 0, 0.27, 0.241, 0.002, drop=('-z',))]
    gpart(a, 'PC_Bays', bays, 'crusty_light')
    sl = [box(0.13, 0.004, 0.003, 0, 0.362, 0.2455, 0, drop=('-z',)), box(0.08, 0.005, 0.003, 0, 0.274, 0.2455, 0, drop=('-z',))]
    sl += [box(0.12, 0.004, 0.003, 0, 0.05 + i * 0.012, 0.2405, 0, drop=('-z',)) for i in range(7)]
    sl.append(ycyl(0.045, 0.045, 0.004, 0, 0, 0, 24))  # rear fan disc
    sl[-1] = xf(sl[-1], rot=(math.pi / 2, 0, 0), loc=(0, 0.32, -0.222))
    gpart(a, 'PC_Vents', sl, 'plastic_dark', ao=False)
    pw = xf(ycyl(0.016, 0.016, 0.01, segs=16), rot=(math.pi / 2, 0, 0), loc=(0, 0.19, 0.243))
    gpart(a, 'PC_Power', pw, 'crusty_light', pivot=(0, 0.19, 0.243), ao=False)
    gpart(a, 'PC_LED_Power', xf(ycyl(0.004, 0.004, 0.004, segs=8), rot=(math.pi / 2, 0, 0), loc=(0.05, 0.19, 0.241)), 'led_green', ao=False)
    gpart(a, 'PC_LED_HDD', xf(ycyl(0.004, 0.004, 0.004, segs=8), rot=(math.pi / 2, 0, 0), loc=(0.065, 0.19, 0.241)), 'led_amber', ao=False)
    return a


# ------------------------------------------------------------------ flat monitor (props: monitor, pc)
def build_monitor_flat():
    a = Asset('monitor_flat', ao_res=256)
    w, h, depth = 0.44, 0.275, 0.05
    cy = 0.16 + h / 2
    a.meta = dict(use=f'Flat 4:3-ish monitor body, panel {w} x {h} m, panel centre y={cy:.4f}; the game keeps its own screen plane at z=+0.027. Scale x by w/{w}, y by h/{h} for other sizes. Origin = foot centre, front +Z.', front='+Z')
    bez = box(w + 0.03, h + 0.03, depth, 0, cy, 0, 0.008, 2)
    gpart(a, 'Monitor_Bezel', bez, 'plastic_dark', collider='box')
    gpart(a, 'Monitor_Back', box(w * 0.6, h * 0.6, 0.04, 0, cy, -depth / 2 - 0.0195, 0.012, 2, drop=('+z',)), 'plastic_dark')
    neck = box(0.05, 0.18, 0.025, 0, 0.09, -0.05, 0.006, 1, rot=(-0.12, 0, 0))
    foot = xf(ycyl(0.115, 0.11, 0.014, segs=28), loc=(0, 0.007, -0.04), scale=(1.1, 1, 0.8))
    gpart(a, 'Monitor_Stand', [neck, foot], 'black_metal')
    gpart(a, 'Monitor_LED', xf(ycyl(0.003, 0.003, 0.002, segs=8), rot=(math.pi / 2, 0, 0), loc=(w / 2 - 0.01, cy - h / 2 - 0.008, depth / 2 + 0.0005)), 'led_blue', ao=False)
    return a


# ------------------------------------------------------------------ radiator
def build_radiator():
    a = Asset('radiator', ao_res=512)
    a.meta = dict(use='Column radiator 1.13 x 0.6 x 0.065 m (16 sections, top/bottom manifolds, valve). Origin = floor point under its centre, sections along X, front +Z.', front='+Z')
    y0 = 0.42
    fins = [box(0.05, 0.5, 0.065, -0.525 + i * 0.07, y0, 0, 0.014, 2) for i in range(16)]
    pipes = []
    for py in (0.2, -0.2):
        p = xf(ycyl(0.018, 0.018, 1.13, segs=12), rot=(0, 0, math.pi / 2), loc=(0, y0 + py, 0))
        pipes.append(p)
    gpart(a, 'Radiator', fins + pipes, 'radiator', collider='box')
    v = [ycyl(0.012, 0.012, 0.18, 0.57, y0 - 0.33, 0, 12), ycyl(0.02, 0.02, 0.05, 0.57, y0 - 0.24, 0, 12)]
    gpart(a, 'Radiator_Valve', v, 'chrome', ao=False)
    return a


# ------------------------------------------------------------------ door leaf
def build_door():
    a = Asset('door', ao_res=512)
    a.meta = dict(use='Four-panel door leaf 0.9 x 2.05 x 0.05 m with brass knobs both sides. Origin = bottom of the hinge edge; the leaf extends +X; the room side is -Z.', front='-Z')
    W, Hh, T = 0.9, 2.05, 0.05
    gpart(a, 'Door_Leaf', box(W, Hh, T, W / 2, Hh / 2, 0, 0.008, 2), 'paint_cream', collider='box')
    pan = []
    for sz in (-1, 1):
        for py, ph in ((1.55, 0.7), (0.55, 0.75)):
            for px in (-0.2, 0.2):
                pan.append(box(0.3, ph, 0.016, W / 2 + px, py, sz * (T / 2 + 0.0005), 0.006, 2))
    gpart(a, 'Door_Panels', pan, 'paint_cream')
    kn = []
    for sz in (-1, 1):
        kn.append(xf(ycyl(0.028, 0.028, 0.006, segs=16), rot=(math.pi / 2, 0, 0), loc=(0.8, 1.0, sz * (T / 2 + 0.003))))
        kn.append(xf(ycyl(0.007, 0.009, 0.022, segs=10), rot=(math.pi / 2, 0, 0), loc=(0.8, 1.0, sz * (T / 2 + 0.017))))
        kn.append(xf(bm_sphere(0.028, 14, 8, scale=(1, 1, 0.8)), loc=(0.8, 1.0, sz * (T / 2 + 0.045))))
    gpart(a, 'Door_Knobs', kn, 'brass', ao=False)
    return a


# ------------------------------------------------------------------ ceiling lamp
def build_ceiling_lamp():
    a = Asset('ceiling_lamp', ao_res=0)
    a.meta = dict(use='Flush ceiling dome lamp, 0.38 m wide. Origin = mounting point on the ceiling; it hangs down (-Y). Lamp_Diffuser is the glowing shade (the game swaps in its light-switch material).', front='+Z')
    base = lathe_y([(0, 0), (0.19, 0), (0.19, -0.018), (0.182, -0.026), (0.0, -0.026)], 40)
    gpart(a, 'Lamp_Canopy', base, 'brass', shade_angle=50, ao=False)
    dome = [(0.172, -0.026)] + [(0.172 * math.cos(t), -0.026 - 0.094 * math.sin(t)) for t in (k / 10 * math.pi / 2 for k in range(1, 10))] + [(0.0, -0.12)]
    gpart(a, 'Lamp_Diffuser', lathe_y(dome, 40), 'frosted', shade_angle=60, ao=False)
    gpart(a, 'Lamp_Finial', xf(bm_sphere(0.016, 12, 8), loc=(0, -0.132, 0)), 'brass', ao=False)
    return a


# ------------------------------------------------------------------ curtains (two panels + rod)
def curtain(w, h, folds, seed, nx=40, ny=18):
    r = random.Random(seed)
    ph = r.random() * 6

    def fn(u, v):
        x, y = (u - 0.5) * w, (v - 0.5) * h
        down = (h / 2 - y) / h
        amp = 0.035 + 0.02 * down
        z = math.sin((x / w) * folds * math.pi * 2 + ph + down * 0.6) * amp + math.sin((x / w) * folds * 5.3 + ph) * 0.006
        return (x * (1 - 0.08 * down * down), y, z + 0.04)
    g = bm_grid(nx, ny, fn)
    return faces_up(g, 2)


def build_curtains():
    a = Asset('curtains', ao_res=0)
    WW, WH = 1.6, 1.15
    rod_y = WH / 2 + 0.17
    ch = rod_y - (-WH / 2 - 0.12)
    a.meta = dict(use=f'Window curtains: Curtain_L / Curtain_R are {0.46} x {ch:.3f} m pleated panels, origin = panel centre (hang them from a pivot at the rod, y offset -{ch / 2:.4f}); Curtain_Rod is centred on the rod. Window-local: +X along the wall, +Z into the room.', front='+Z')
    for nm, side in (('Curtain_L', -1), ('Curtain_R', 1)):
        g = curtain(0.46, ch, 4, side + 5)
        # pinch the heading into small pleats so the top reads as hung from rings
        gpart(a, nm, xf(g, loc=(side * 0.6 * 0, 0, 0)), 'curtain', ao=False, shade_angle=80)
    rod = [xf(ycyl(0.012, 0.012, WW + 0.5, segs=12), rot=(0, 0, math.pi / 2))]
    rod += [xf(bm_sphere(0.022, 12, 8), loc=(sx * (WW / 2 + 0.26), 0, 0)) for sx in (-1, 1)]
    rod += [xf(ycyl(0.008, 0.008, 0.087, segs=8), rot=(math.pi / 2, 0, 0), loc=(sx * (WW / 2 + 0.16), 0, -0.0435)) for sx in (-1, 1)]  # wall brackets
    rod += [xf(ycyl(0.03, 0.03, 0.006, segs=16), rot=(math.pi / 2, 0, 0), loc=(sx * (WW / 2 + 0.16), 0, -0.088)) for sx in (-1, 1)]
    gpart(a, 'Curtain_Rod', rod, 'black_metal', ao=False)
    a.meta['qa_split'] = [['Curtain_L'], ['Curtain_R'], ['Curtain_Rod']]
    return a


# ------------------------------------------------------------------ window sill plant
def build_sill_plant():
    a = Asset('sill_plant', ao_res=0)
    a.meta = dict(use='Small potted succulent for the window sill, 0.11 m pot. Origin = pot base centre.', front='+Z')
    gpart(a, 'Sill_Pot', lathe_y([(0, 0), (0.04, 0), (0.055, 0.085), (0.058, 0.09), (0.05, 0.09), (0.047, 0.075), (0, 0.075)], 20), 'terracotta', shade_angle=50)
    r = random.Random(5)
    leaves = []
    for i in range(10):
        ang = i / 10 * math.tau + r.random() * 0.4
        tilt = 0.35 + r.random() * 0.55
        lf = xf(bm_sphere(0.035, 8, 6), scale=(0.45, 1.8, 0.16))
        xf(lf, loc=(0, 0.06, 0))
        xf(lf, rot=(tilt, ang, 0))
        xf(lf, loc=(0, 0.075, 0))
        leaves.append(lf)
    gpart(a, 'Sill_Leaves', leaves, 'plant_leaf', ao=False, shade_angle=70)
    return a


# ------------------------------------------------------------------ props
def build_beanbag():
    a = Asset('beanbag', ao_res=0)
    a.meta = dict(use='Bean bag ~0.86 m wide, origin = body centre (0.26 m above the floor, like the game ball collider); fabric is white, tint material colour per instance.', front='+Z')
    b = bm_sphere(1.0, 28, 18)
    r = random.Random(3)
    ph = [r.random() * math.tau for _ in range(4)]
    for v in b.verts:
        x, y, z = v.co.x, v.co.z, v.co.y
        ang = math.atan2(z, x)
        wr = 1 + 0.03 * math.sin(ang * 5 + ph[0]) * (1 - abs(y)) + 0.02 * math.sin(ang * 9 + ph[1])
        yy = y * 0.62
        if y < -0.55:
            yy = -0.62 * 0.55 - (abs(y) - 0.55) * 0.12  # flattened base
        top = max(0.0, y) ** 2
        yy -= top * 0.12 * (0.6 + 0.4 * math.sin(ang * 2 + ph[2]))  # sat-in dent
        v.co = (x * 0.42 * wr, yy * 0.42, z * 0.42 * wr)
    bmesh.ops.reverse_faces(b, faces=b.faces)  # the y/z swap above mirrored the winding
    gpart(a, 'Beanbag', b, 'beanbag', ao=False, shade_angle=80)
    return a


def build_box():
    a = Asset('box', ao_res=256)
    a.meta = dict(use='Taped cardboard box 0.4 m cube, origin = centre (like the game body).', front='+Z')
    gpart(a, 'Box', box(0.4, 0.4, 0.4, 0, 0, 0, 0.012, 2), 'cardboard', collider='box')
    tape = [box(0.08, 0.0015, 0.4, 0, 0.2009, 0, 0, drop=('-y', '+z', '-z')), box(0.08, 0.1, 0.0015, 0, 0.15, 0.2009, 0, drop=('-z', '+y')), box(0.08, 0.1, 0.0015, 0, 0.15, -0.2009, 0, drop=('+z', '+y'))]
    gpart(a, 'Box_Tape', tape, 'tape', ao=False)
    return a


def build_fan():
    a = Asset('fan', ao_res=0)
    a.meta = dict(use='Desk fan 0.42 m. Origin = body origin (0.015 m above the base underside, like the game). Fan_Blades spin about Z through its pivot (0, 0.28, 0.02).', front='+Z')
    gpart(a, 'Fan_Base', [ycyl(0.1, 0.09, 0.03, 0, 0, 0, 28), ycyl(0.03, 0.022, 0.02, 0, 0.025, 0, 16)], 'white_plastic', collider='cylinder')
    gpart(a, 'Fan_Pole', [ycyl(0.012, 0.012, 0.25, 0, 0.145, 0, 12), xf(bm_sphere(0.035, 14, 8, scale=(1, 1, 1.1)), loc=(0, 0.28, -0.03))], 'chrome', ao=False)
    cage = []
    c0 = (0, 0.28, 0.02)
    for zoff in (-0.03, 0.035):
        pts = [(math.cos(t) * 0.115, 0.28 + math.sin(t) * 0.115, 0.02 + zoff) for t in (k / 24 * math.tau for k in range(25))]
        cage.append(bm_tube(pts, 0.0035, 5, caps=False))
    for k in range(9):
        t = k / 9 * math.tau
        pts = [(math.cos(t) * 0.115, 0.28 + math.sin(t) * 0.115, 0.02 - 0.03), (math.cos(t) * 0.118, 0.28 + math.sin(t) * 0.118, 0.022),
               (math.cos(t) * 0.115, 0.28 + math.sin(t) * 0.115, 0.02 + 0.035), (math.cos(t) * 0.02, 0.28 + math.sin(t) * 0.02, 0.02 + 0.055)]
        cage.append(bm_tube(catmull(pts, 3), 0.0022, 4, caps=True))
    cage.append(xf(ycyl(0.022, 0.022, 0.01, segs=14), rot=(math.pi / 2, 0, 0), loc=(0, 0.28, 0.077)))
    gpart(a, 'Fan_Cage', cage, 'chrome', ao=False, shade_angle=70)
    bl = [xf(ycyl(0.022, 0.022, 0.03, segs=14), rot=(math.pi / 2, 0, 0))]
    for k in range(3):
        bl.append(xf(box(0.085, 0.045, 0.004, 0.06, 0, 0, 0.0015, rot=(0.35, 0, 0)), rot=(0, 0, k / 3 * math.tau)))
    gpart(a, 'Fan_Blades', [xf(b, loc=c0) for b in bl], 'fan_blade', pivot=c0, ao=False)
    a.meta['qa_split'] = [['Fan_Base', 'Fan_Pole'], ['Fan_Cage'], ['Fan_Blades']]
    return a


def build_lava_lamp():
    a = Asset('lava_lamp', ao_res=0)
    a.meta = dict(use='Lava lamp 0.36 m. Origin = base underside centre. Lava_Glass material is white: tint colour + emissive per instance.', front='+Z')
    gpart(a, 'Lava_Base', lathe_y([(0, 0), (0.07, 0), (0.07, 0.006), (0.05, 0.08), (0.048, 0.08), (0, 0.08)], 24), 'chrome', shade_angle=40, collider='cylinder')
    gpart(a, 'Lava_Glass', lathe_y([(0, 0.08), (0.048, 0.08), (0.055, 0.14), (0.04, 0.27), (0.034, 0.3), (0, 0.3)], 24), 'lava_glass', shade_angle=40)
    gpart(a, 'Lava_Cap', lathe_y([(0, 0.3), (0.036, 0.3), (0.01, 0.36), (0, 0.362)], 24), 'chrome', shade_angle=40)
    return a


def build_piggy():
    a = Asset('piggy', ao_res=256)
    a.meta = dict(use='Ceramic piggy bank, ~0.27 m long, snout toward +X (like the game). Origin = floor centre between the legs.', front='+X')
    gpart(a, 'Piggy_Body', xf(bm_sphere(0.09, 22, 14), loc=(0, 0.1, 0), scale=(1.3, 1, 1)), 'piggy', shade_angle=80, collider='box')
    parts = [xf(ycyl(0.03, 0.03, 0.03, segs=16), rot=(0, 0, math.pi / 2), loc=(0.135, 0.095, 0))]
    parts += [ycyl(0.016, 0.014, 0.045, lx, 0.0225, lz, 10) for lx, lz in ((-0.06, -0.04), (0.06, -0.04), (-0.06, 0.04), (0.06, 0.04))]
    for sz in (-1, 1):
        e = bmesh.new()
        bmesh.ops.create_cone(e, cap_ends=True, segments=3, radius1=0.025, radius2=0.0, depth=0.04)
        parts.append(xf(xf(e, rot=(-math.pi / 2, 0, 0)), rot=(sz * 0.4, 0, -0.3), loc=(0.07, 0.18, sz * 0.04)))
    tail = bm_tube([(-0.115, 0.11, 0), (-0.135, 0.12, 0.01), (-0.14, 0.135, -0.005), (-0.13, 0.14, 0.008)], 0.004, 5)
    parts.append(tail)
    gpart(a, 'Piggy_Parts', parts, 'piggy', ao=False, shade_angle=50)
    gpart(a, 'Piggy_Slot', box(0.05, 0.004, 0.008, -0.01, 0.1885, 0, 0.001), 'plastic_dark', ao=False)
    gpart(a, 'Piggy_Nostrils', [xf(ycyl(0.005, 0.005, 0.003, segs=8), rot=(0, 0, math.pi / 2), loc=(0.15, 0.095, sz * 0.01)) for sz in (-1, 1)], 'plastic_dark', ao=False)
    gpart(a, 'Piggy_Eyes', [xf(bm_sphere(0.007, 8, 6), loc=(0.098, 0.135, sz * 0.03)) for sz in (-1, 1)], 'black_gloss', ao=False)
    return a


def build_plant_snake():
    a = Asset('plant_snake', ao_res=256)
    a.meta = dict(use='Snake plant in a cream ceramic pot, 0.9 m tall, 0.32 m pot. Origin = floor centre.', front='+Z')
    gpart(a, 'Snake_Pot', lathe_y([(0, 0), (0.12, 0), (0.125, 0.01), (0.16, 0.29), (0.163, 0.3), (0.152, 0.3), (0.148, 0.27), (0, 0.27)], 28), 'ceramic_cream', shade_angle=45, collider='cylinder')
    gpart(a, 'Snake_Soil', ycyl(0.15, 0.15, 0.01, 0, 0.27, 0, 24), 'soil', ao=False)
    r = random.Random(11)
    leaves = []
    dark, light, edge = lin((0.13, 0.3, 0.12)), lin((0.35, 0.5, 0.25)), lin((0.75, 0.7, 0.3))
    for i in range(12):
        ang = i * 2.39996
        rr = 0.02 + r.random() * 0.08
        hgt = 0.35 + r.random() * 0.45
        wid = 0.035 + r.random() * 0.025
        lean = r.random() * 0.25

        def fn(u, v, hgt=hgt, wid=wid, lean=lean):
            w = max(0.004, wid * math.sin(math.pi * min(0.97, v * 1.08 + 0.08)) ** 0.6)
            x = (u - 0.5) * 2 * w
            return (x, v * hgt, abs(x) * 0.5 + lean * v * v * hgt * 0.6)
        g = bm_grid(4, 8, fn)
        B.paint(g, lambda f, s=r.random(): edge if abs(f.calc_center_median().x) > wid * 0.75 else (dark if math.sin(f.calc_center_median().y * 40 + s * 9) > 0 else light))
        xf(g, rot=(-0.04 - r.random() * 0.12, ang, 0), loc=(math.cos(ang) * rr, 0.268, math.sin(ang) * rr))
        leaves.append(g)
    gpart(a, 'Snake_Leaves', leaves, 'snake_leaf', ao=False, shade_angle=60)
    return a


def build_side_table():
    a = Asset('side_table', ao_res=512)
    a.meta = dict(use='Painted side table 0.6 x 0.74 x 0.9 m (for the "pc" prop). Origin = floor centre, long side along Z.', front='+Z')
    gpart(a, 'Side_Top', box(0.6, 0.04, 0.9, 0, 0.72, 0, 0.008, 2), 'paint_white', collider='box')
    legs = [box(0.04, 0.7, 0.04, x, 0.35, z, 0.006, drop=('+y',)) for x, z in ((-0.27, -0.42), (0.27, -0.42), (-0.27, 0.42), (0.27, 0.42))]
    legs += [box(0.5, 0.06, 0.02, 0, 0.67, sz * 0.42, 0.002, drop=('+x', '-x', '+y')) for sz in (-1, 1)]
    legs += [box(0.02, 0.06, 0.8, sx * 0.27, 0.67, 0, 0.002, drop=('+z', '-z', '+y')) for sx in (-1, 1)]
    gpart(a, 'Side_Legs', legs, 'paint_white')
    return a


ASSETS = {
    'desk_riser': build_riser, 'bed': build_bed, 'nightstand': build_nightstand, 'craft_table': build_table, 'bookcase': build_bookcase,
    'dresser': build_dresser, 'pc_tower': build_pc, 'monitor_flat': build_monitor_flat, 'radiator': build_radiator, 'door': build_door,
    'ceiling_lamp': build_ceiling_lamp, 'curtains': build_curtains, 'sill_plant': build_sill_plant, 'beanbag': build_beanbag, 'box': build_box,
    'fan': build_fan, 'lava_lamp': build_lava_lamp, 'piggy': build_piggy, 'plant_snake': build_plant_snake, 'side_table': build_side_table,
}


def run_qa(a):
    groups = a.meta.get('qa_split')
    if not groups:
        return B.run_qa(a, None)
    res = []
    for names in groups:
        saved = a.parts
        a.parts = [o for o in saved if o.name in names]
        res += B.run_qa(a, None)
        a.parts = saved
    return res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--only', default='')
    ap.add_argument('--no-qa', action='store_true')
    ap.add_argument('--review', default='')
    args = ap.parse_args(sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else sys.argv[1:])
    OUT.mkdir(parents=True, exist_ok=True)
    C.make_images()
    make_images()
    C.bake_tiles()
    mp = OUT / 'manifest.json'
    am = json.loads(mp.read_text()).get('assets', {}) if mp.exists() else {}
    for n in [n for n in ASSETS if not args.only or n in args.only.split(',')]:
        a = ASSETS[n]()
        bpy.context.view_layer.update()  # pivoted parts (drawers) need fresh matrix_world before the AO bake copies them
        qa_res = a.finalize(OUT, None if args.no_qa else run_qa)
        tris = a.stats()
        info = a.export(OUT / f'{n}.glb')
        if args.review:
            C.review(a, os.path.join(args.review, f'{n}.png'))
        j = info['json']
        pts = [o.matrix_world @ Vector(c) for o in a.parts for c in o.bound_box]
        lo = Vector((min(p.x for p in pts), min(p.y for p in pts), min(p.z for p in pts)))
        hi = Vector((max(p.x for p in pts), max(p.y for p in pts), max(p.z for p in pts)))
        e = dict(file=f'{n}.glb', bytes=info['bytes'], triangles=sum(tris.values()), triangles_by_node=tris, nodes=[nd['name'] for nd in j['nodes']],
                 materials=[m['name'] for m in j.get('materials', [])], images=len(j.get('images', [])), extensions=j.get('extensionsUsed', []),
                 size_m=[round(hi.x - lo.x, 3), round(hi.z - lo.z, 3), round(hi.y - lo.y, 3)], bounds_min=B.to_game(lo), bounds_max=B.to_game(hi),
                 colliders=B.colliders(a), qa=qa_res)
        e.update({k: v for k, v in a.meta.items() if k not in ('qa_split',)})
        am[n] = e
        print(f'{n}: {info["bytes"] / 1024:.0f} KB, {e["triangles"]} tris, qa={[q.get("passed") for q in (qa_res or [])]}', flush=True)
    manifest = dict(generator='tools/blender/build_bedroom.py (Blender bpy 5.3)',
                    coordinate_system='glTF Y-up, metres. Origin and front per entry (usually base centre, front +Z).',
                    loader='GLTFLoader + MeshoptDecoder (EXT_meshopt_compression), WebP textures. Baked AO in occlusionTexture on TEXCOORD_1.',
                    total_bytes=sum(v['bytes'] for v in am.values()), assets={k: am[k] for k in ASSETS if k in am})
    mp.write_text(json.dumps(manifest, indent=1))
    print('total', manifest['total_bytes'] / 1e6, 'MB')
    fails = [(k, q['errors']) for k, v in am.items() for q in (v.get('qa') or []) if not q.get('passed', True)]
    over = [(k, v['triangles']) for k, v in am.items() if v['triangles'] > (2000 if k in SMALL else 5000)]
    if fails:
        print('QA FAIL', json.dumps(fails, indent=1))
    if over:
        print('OVER BUDGET', over)
    assert manifest['total_bytes'] < 6_000_000


if __name__ == '__main__':
    main()
