"""Builds the garage GLBs into public/assets/garage/ with Blender (bpy 5.x).

    python tools/blender/build_garage.py [--only factory,props,shell,scrap] [--retex] [--no-qa] [--review DIR]

Four files, each holding several items as top-level nodes (shared textures, one AO atlas per file):
  garage_factory.glb  factory pieces (belt, droppers, upgraders, furnace, tank, robot, speed motor, pad, decor)
  garage_props.glb    garage eBuy props (g_*)
  garage_shell.glb    the garage building in WORLD space (floor, walls, roll-up door, fixtures, workbench, ...)
  garage_scrap.glb    the six scrap kinds (vertex colours only, white = tinted per instance by the game)
Items are laid out along Blender X while building (so their AO does not touch); the item node's translation is
that layout offset, the loader resets it. Inside an item: origin at the base centre, game axes.
Textures are generated procedurally with numpy (tileable FFT noise), not downloaded. See README.md for the room build.
"""
import argparse
import json
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bpy  # noqa: E402,F401
import bmesh  # noqa: E402
import numpy as np  # noqa: E402
from mathutils import Vector  # noqa: E402

import bl_common as C  # noqa: E402
from bl_common import Asset, bm_box, bm_cyl, bm_merge, bm_sphere, bm_tube, bm_xf, rounded_rect, bm_prism  # noqa: E402

REPO = C.HERE.parent.parent
OUT = REPO / 'public' / 'assets' / 'garage'
TEX = C.CACHE / 'tex_garage'
TEX.mkdir(parents=True, exist_ok=True)
C.TEXDIR = TEX  # make_material / _load read textures from here (module global)

# game constants (src/content/garage.ts, src/world/room.ts)
GX0, GX1, GZ0, GZ1, GH = -3.4, 6.6, 2.7, 10.7, 3.0
LINES = dict(A=dict(z=6.0, x0=-1.7, x1=4.35), B=dict(z=8.0, x0=-1.7, x1=4.35))
BELT_W, BELT_TOP = 0.62, 0.42
FURNACE = dict(x=4.95, z=7.0, hx=0.62, hz=1.55)
TANK = dict(x=6.02, z=7.0, r=0.36, h=1.7)
ROOM_Z1 = 2.5
DOOR = dict(x=1.6, w=0.9, h=2.05)
PLOT = dict(x0=-2.05, x1=5.75, z0=4.75, z1=9.0)

# ------------------------------------------------------------------ materials
GM = {
    'paint': dict(tex='paint', tile=0.9, metal=0.0, vcol=True),          # worn enamel, tinted by vertex colour
    'steel': dict(tex='steel', tile=0.7, metal=0.9),                     # greasy brushed steel
    'iron': dict(tex='iron', tile=1.2, metal=0.35),                      # rusty cast/plate iron
    'concrete': dict(tex='concrete', tile=3.0, metal=0.0),
    'cinder': dict(tex='cinder', tile=1.6, metal=0.0),
    'gwood': dict(tex='gwood', tile=1.0, metal=0.0),
    'cardboard': dict(tex='cardboard', tile=0.6, metal=0.0),
    'hazard': dict(color_img='hazard', tile=0.25, rough=0.6),
    'belt': dict(color_img='belt_c', normal_img='belt_n', rough=0.82),
    'rubber': dict(base=(0.018, 0.018, 0.02), rough=0.88),
    'plastic': dict(base=(0.5, 0.5, 0.5), rough=0.45, vcol=True),        # moulded plastic, tinted
    'gold': dict(base=(0.85, 0.6, 0.2), rough=0.3, metal=1.0),
    'chrome': dict(base=(0.75, 0.75, 0.77), rough=0.2, metal=1.0),
    'mirror': dict(base=(0.9, 0.9, 0.92), rough=0.06, metal=1.0),
    'film': dict(base=(0.6, 0.75, 0.85), rough=0.15),
    'glass': dict(base=(0.25, 0.4, 0.5), rough=0.05, alpha=0.3),
    'can': dict(base=(1, 1, 1), rough=0.3, metal=0.6, vcol=True),
    'glow_fire': dict(base=(0.05, 0.01, 0.0), rough=0.6, emit=(1.0, 0.33, 0.0), emit_strength=3.0),
    'glow_green': dict(base=(0.02, 0.05, 0.02), rough=0.3, emit=(0.32, 0.81, 0.4), emit_strength=2.0),
    'glow_red': dict(base=(0.05, 0.0, 0.0), rough=0.3, emit=(1.0, 0.25, 0.25), emit_strength=2.0),
    'glow_cyan': dict(base=(0.0, 0.03, 0.04), rough=0.2, emit=(0.23, 0.79, 0.86), emit_strength=2.0),
    'glow_tube': dict(base=(0.8, 0.8, 0.8), rough=0.2, emit=(0.93, 0.96, 1.0), emit_strength=2.2),
    'glow_pad': dict(base=(0.12, 0.16, 0.14), rough=0.35, emit=(0.25, 0.75, 0.34), emit_strength=1.2),
    'glow_neon': dict(base=(0.9, 0.9, 0.9), rough=0.3, emit=(1.0, 1.0, 1.0), emit_strength=2.0),
    'glow_heat': dict(base=(0.1, 0.02, 0.0), rough=0.6, emit=(1.0, 0.27, 0.0), emit_strength=2.2),
    'glow_panel': dict(base=(0.9, 0.9, 0.9), rough=0.3, emit=(0.97, 0.98, 1.0), emit_strength=2.5),
    'glow_fridge': dict(base=(0.5, 0.6, 0.7), rough=0.4, emit=(0.45, 0.75, 1.0), emit_strength=0.4),
    'sky': dict(base=(0.6, 0.75, 0.9), rough=1.0, emit=(0.81, 0.91, 1.0), emit_strength=1.0),
    'ceiling': dict(base=(0.6, 0.58, 0.54), rough=0.95),
    'peg': dict(color_img='pegboard', tile=0.5, rough=0.85),
    'scrap': dict(base=(1.0, 1.0, 1.0), rough=0.55, metal=0.1, vcol=True),
}
GM['paint_tint'] = dict(GM['paint'])  # same look, own material: the game recolours it per instance
GM['plastic_tint'] = dict(GM['plastic'])
C.MATS.update({f'g_{k}': v for k, v in GM.items()})

# vertex colours (linear) used with g_paint / g_plastic / g_can
def lin(h):
    h = h.lstrip('#')
    c = [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    return tuple((x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4) for x in c)


WHITE = (1.0, 1.0, 1.0)
P = dict(
    yellow=lin('#e0a800'), grey=lin('#5d646b'), dark=lin('#33383d'), red=lin('#b8261f'), blue=lin('#2a5d9c'),
    green=lin('#3d7a3a'), orange=lin('#d0601a'), cream=lin('#d9d4c5'), white=lin('#e6e3da'), black=lin('#202224'),
    teal=lin('#2a7d7a'), olive=lin('#6b6a3a'), wall=lin('#e8e4da'), lower=lin('#8f9a98'),
)


# ------------------------------------------------------------------ procedural textures (numpy, tileable)
def _fbm(n, beta, seed, aniso=(1.0, 1.0), lo=1.0):
    rs = np.random.RandomState(seed)
    f = np.fft.fft2(rs.randn(n, n))
    fy = np.fft.fftfreq(n)[:, None] * n * aniso[1]
    fx = np.fft.fftfreq(n)[None, :] * n * aniso[0]
    r = np.sqrt(fx * fx + fy * fy)
    r[0, 0] = 1
    amp = np.where(r < lo, 0, r ** -beta)
    amp[0, 0] = 0
    a = np.real(np.fft.ifft2(f * amp))
    lo_, hi_ = np.percentile(a, 1), np.percentile(a, 99)
    return np.clip((a - lo_) / (hi_ - lo_), 0, 1).astype(np.float32)


def _smooth(x, a, b):
    t = np.clip((x - a) / (b - a), 0, 1)
    return t * t * (3 - 2 * t)


def _scratches(n, count, seed, length=(0.03, 0.2), width=1):
    from PIL import Image, ImageDraw
    rs = np.random.RandomState(seed)
    im = Image.new('L', (n * 3, n * 3), 0)
    d = ImageDraw.Draw(im)
    for _ in range(count):
        x, y = rs.rand(2) * n
        a = rs.rand() * math.pi
        L = (length[0] + rs.rand() * (length[1] - length[0])) * n
        v = int(120 + rs.rand() * 135)
        for ox in (0, n, 2 * n):
            for oy in (0, n, 2 * n):
                d.line([(x + ox, y + oy), (x + ox + math.cos(a) * L, y + oy + math.sin(a) * L)], fill=v, width=width)
    a = np.asarray(im, np.float32) / 255
    # fold the 3x3 canvas back onto one tile
    t = np.zeros((n, n), np.float32)
    for i in range(3):
        for j in range(3):
            t = np.maximum(t, a[i * n:(i + 1) * n, j * n:(j + 1) * n])
    return t


def _normal(h, k):
    gc = (np.roll(h, -1, 1) - np.roll(h, 1, 1)) * 0.5
    gr = (np.roll(h, -1, 0) - np.roll(h, 1, 0)) * 0.5
    n = np.stack([-gc * k, gr * k, np.ones_like(h)], -1)
    return n / np.linalg.norm(n, axis=-1, keepdims=True)


def _save(name, col, rough, height, k):
    from PIL import Image
    Image.fromarray((np.clip(col, 0, 1) ** (1 / 2.2) * 255 + 0.5).astype(np.uint8)).save(TEX / f'{name}_c.png')
    mr = np.zeros(rough.shape + (3,), np.float32)
    mr[..., 0] = 1
    mr[..., 1] = np.clip(rough, 0.03, 1)
    Image.fromarray((mr * 255 + 0.5).astype(np.uint8)).save(TEX / f'{name}_mr.png')
    Image.fromarray(((_normal(height, k) * 0.5 + 0.5) * 255 + 0.5).astype(np.uint8)).save(TEX / f'{name}_n.png')
    return {'rough': float(rough.mean()), 'rough_std': float(rough.std())}


def _mix(a, b, t):
    t = t[..., None] if np.ndim(t) == 2 else t
    return np.asarray(a, np.float32) * (1 - t) + np.asarray(b, np.float32) * t


def make_textures(force=False):
    from PIL import Image, ImageDraw
    meta_path = TEX / 'meta.json'
    names = ['paint', 'steel', 'iron', 'concrete', 'cinder', 'gwood', 'cardboard']
    if not force and meta_path.exists() and all((TEX / f'{k}_n.png').exists() for k in names) and (TEX / 'belt_c.png').exists() and (TEX / 'pegboard.png').exists():
        return json.loads(meta_path.read_text())
    meta = {}
    # worn enamel paint (linear albedo, tinted by vertex colour): grime, chips to dark primer/metal, scratches
    n = 512
    grime = _fbm(n, 1.4, 1)
    blotch = _fbm(n, 1.1, 2)
    chips = _smooth(_fbm(n, 1.25, 3), 0.80, 0.84)
    scr = _scratches(n, 90, 4, (0.02, 0.12))
    speck = _fbm(n, 0.4, 5)
    base = np.full((n, n, 3), 0.80, np.float32)
    col = base * (0.72 + 0.28 * (1 - _smooth(grime, 0.55, 1.0)))[..., None]
    col = col * (0.93 + 0.07 * speck)[..., None]
    col = _mix(col, (0.11, 0.105, 0.1), np.maximum(chips, scr * 0.85))
    col = _mix(col, (0.16, 0.12, 0.08), _smooth(blotch, 0.78, 0.95) * 0.5)  # greasy streaks
    rough = 0.5 + 0.25 * _smooth(grime, 0.5, 1) - 0.15 * np.maximum(chips, scr) + 0.05 * speck
    height = -0.6 * chips - 0.35 * scr + 0.05 * speck
    meta['paint'] = _save('paint', col, rough, height, 2.0)
    # greasy brushed steel
    brush = _fbm(n, 1.0, 11, aniso=(0.04, 1.0))
    grease = _fbm(n, 1.5, 12)
    scr = _scratches(n, 60, 13, (0.02, 0.1))
    g = _smooth(grease, 0.6, 0.9)
    v = 0.52 + 0.1 * brush
    col = np.stack([v, v, v * 1.03], -1)
    col = _mix(col, (0.14, 0.12, 0.1), g * 0.85)
    col = col + scr[..., None] * 0.15
    rough = 0.32 + 0.12 * brush + 0.35 * g - 0.1 * scr
    meta['steel'] = _save('steel', col, rough, brush * 0.3 - scr * 0.2, 1.5)
    # rusty iron plate
    rust = _fbm(n, 1.3, 21)
    pit = _fbm(n, 0.6, 22)
    m = _smooth(rust, 0.58, 0.85)
    col = _mix((0.075, 0.072, 0.07), (0.30, 0.11, 0.035), m)
    col = col * (0.8 + 0.4 * _fbm(n, 1.0, 23))[..., None]
    col = _mix(col, (0.18, 0.06, 0.02), _smooth(pit, 0.7, 0.9) * m)
    rough = 0.5 + 0.4 * m + 0.05 * pit
    meta['iron'] = _save('iron', col, rough, 0.6 * m * pit + 0.2 * rust, 2.5)
    # concrete floor (3 m tile): mottling, aggregate, hairline cracks, tyre/oil darkening
    n = 1024
    mott = _fbm(n, 1.3, 31)
    agg = _fbm(n, 0.2, 32)
    dark = _fbm(n, 1.6, 33)
    im = Image.new('L', (n * 3, n * 3), 0)
    d = ImageDraw.Draw(im)
    rs = np.random.RandomState(35)
    for _ in range(7):
        x, y = rs.rand(2) * n + n
        a = rs.rand() * math.tau
        pts = [(x, y)]
        for _k in range(40):
            a += rs.randn() * 0.35
            x += math.cos(a) * 9
            y += math.sin(a) * 9
            pts.append((x, y))
        d.line(pts, fill=255, width=2)
    c3 = np.asarray(im, np.float32) / 255
    cr = np.zeros((n, n), np.float32)
    for i in range(3):
        for j in range(3):
            cr = np.maximum(cr, c3[i * n:(i + 1) * n, j * n:(j + 1) * n])
    v = 0.30 + 0.07 * mott + 0.05 * (agg - 0.5)
    col = np.stack([v, v * 0.98, v * 0.95], -1)
    col = col * (1 - 0.35 * _smooth(dark, 0.6, 0.95))[..., None]
    col = col * (1 - 0.6 * cr)[..., None]
    rough = 0.78 + 0.12 * mott - 0.3 * _smooth(dark, 0.7, 0.98)
    meta['concrete'] = _save('concrete', col, rough, 0.3 * agg - 0.8 * cr + 0.2 * mott, 2.0)
    # painted cinder block (1.6 m tile: 4 blocks of 0.4 x 0.2 m per row, running bond)
    n = 512
    yy, xx = np.mgrid[0:n, 0:n].astype(np.float32) / n
    row = np.floor(yy * 8)
    bx = (xx * 4 + 0.5 * (row % 2)) % 1.0
    by = (yy * 8) % 1.0
    mx = 1 - _smooth(np.minimum(bx, 1 - bx), 0.0, 0.03)
    my = 1 - _smooth(np.minimum(by, 1 - by), 0.0, 0.06)
    mortar = np.maximum(mx, my)
    pits = _smooth(_fbm(n, 0.3, 41), 0.7, 0.9)
    stain = _fbm(n, 1.4, 42)
    v = 0.78 - 0.08 * mortar - 0.12 * pits
    col = np.stack([v, v * 0.985, v * 0.95], -1) * (1 - 0.18 * _smooth(stain, 0.6, 1.0))[..., None]
    rough = 0.82 + 0.1 * pits
    meta['cinder'] = _save('cinder', col, rough, -0.7 * mortar - 0.25 * pits + 0.05 * stain, 3.0)
    # workbench wood (beaten-up pine/plywood)
    grain = _fbm(n, 1.1, 51, aniso=(0.05, 1.0))
    ring = (np.sin(grain * 40) * 0.5 + 0.5)
    dirt = _fbm(n, 1.4, 52)
    col = _mix((0.42, 0.27, 0.14), (0.17, 0.09, 0.04), ring ** 3)
    col = _mix(col, (0.08, 0.06, 0.04), _smooth(dirt, 0.65, 0.95) * 0.7)
    scr = _scratches(n, 80, 53, (0.02, 0.08))
    col = _mix(col, (0.5, 0.36, 0.2), scr * 0.6)
    rough = 0.62 + 0.15 * ring * 0.3 + 0.15 * dirt
    meta['gwood'] = _save('gwood', col, rough, 0.3 * ring - 0.3 * scr, 1.5)
    # cardboard
    fl = _fbm(n, 1.0, 61, aniso=(1.0, 0.03))
    col = _mix((0.42, 0.28, 0.14), (0.32, 0.2, 0.1), fl * 0.6)
    col = _mix(col, (0.2, 0.13, 0.07), _smooth(_fbm(n, 1.5, 62), 0.7, 1.0) * 0.6)
    yy, xx = np.mgrid[0:n, 0:n]
    corr = np.sin(xx / n * math.tau * 48) * 0.5 + 0.5
    meta['cardboard'] = _save('cardboard', col, 0.9 + 0.0 * fl + 0.05 * fl, 0.15 * corr + 0.2 * fl, 1.0)
    # hazard stripes (sRGB image)
    hz = Image.new('RGB', (128, 128))
    d = ImageDraw.Draw(hz)
    for k in range(-4, 8):
        x = k * 32
        d.polygon([(x, 128), (x + 16, 128), (x + 16 + 128, 0), (x + 128, 0)], fill=(222, 170, 10))
        d.polygon([(x + 16, 128), (x + 32, 128), (x + 32 + 128, 0), (x + 16 + 128, 0)], fill=(25, 24, 22))
    a = np.asarray(hz, np.float32) / 255
    a = a * (0.8 + 0.2 * _fbm(128, 1.2, 71))[..., None]
    a = _mix(a, (0.12, 0.11, 0.1), _smooth(_fbm(128, 1.2, 72), 0.75, 0.85))
    Image.fromarray((np.clip(a, 0, 1) * 255).astype(np.uint8)).save(TEX / 'hazard.png')
    # conveyor belt rubber: u along the belt (0.5 m per tile), v across; transverse cleats + wear
    W, H_ = 256, 256
    uu = np.mgrid[0:H_, 0:W][1].astype(np.float32) / W
    cle = 1 - _smooth(np.abs(((uu * 4) % 1.0) - 0.5), 0.06, 0.1)
    wear = _fbm(W, 1.2, 81)
    fine = _fbm(W, 0.3, 82)
    v = 0.035 + 0.02 * fine + 0.03 * cle
    edge = np.mgrid[0:H_, 0:W][0].astype(np.float32) / H_
    side = _smooth(np.minimum(edge, 1 - edge), 0.05, 0.0)
    col = np.stack([v, v, v * 1.05], -1)
    col = col + (_smooth(wear, 0.65, 1.0) * 0.06)[..., None]
    col = _mix(col, (0.5, 0.42, 0.1), side * 0.8)  # painted yellow edge marks
    Image.fromarray((np.clip(col, 0, 1) ** (1 / 2.2) * 255 + 0.5).astype(np.uint8)).save(TEX / 'belt_c.png')
    Image.fromarray(((_normal(cle * 1.0 + 0.1 * fine, 3.0) * 0.5 + 0.5) * 255 + 0.5).astype(np.uint8)).save(TEX / 'belt_n.png')
    # pegboard (hardboard with 25 mm hole grid), 0.5 m tile
    pb = np.zeros((256, 256, 3), np.float32) + np.array((0.45, 0.3, 0.17), np.float32)
    pb *= (0.85 + 0.15 * _fbm(256, 1.0, 91))[..., None]
    yy, xx = np.mgrid[0:256, 0:256].astype(np.float32)
    hole = (np.hypot((xx % 12.8) - 6.4, (yy % 12.8) - 6.4) < 2.2).astype(np.float32)
    pb = _mix(pb, (0.03, 0.025, 0.02), hole)
    Image.fromarray((np.clip(pb, 0, 1) ** (1 / 2.2) * 255 + 0.5).astype(np.uint8)).save(TEX / 'pegboard.png')
    meta_path.write_text(json.dumps(meta, indent=1))
    return meta


# ------------------------------------------------------------------ geometry helpers (GAME coordinates)
def B(x, y, z):
    return (x, -z, y)


def box(sx, sy, sz, x=0.0, y=0.0, z=0.0):
    return bm_box((sx, sz, sy), B(x, y, z))


def cyl(r, h, x=0.0, y=0.0, z=0.0, axis='y', segs=16, r2=None, caps=True):
    """Cylinder of length h along a game axis, centred at (x, y, z). r2 = radius at the +axis end."""
    b = bm_cyl(r, h, segs, r2=r2, caps=caps)
    if axis == 'x':
        bm_xf(b, rot=(0, math.pi / 2, 0))
    elif axis == 'z':
        bm_xf(b, rot=(math.pi / 2, 0, 0))  # blender +Z -> -Y = game +Z
    bm_xf(b, loc=B(x, y, z))
    return b


def torus(R, r, x=0.0, y=0.0, z=0.0, axis='y', segs=20, tsegs=8, arc=math.tau):
    pts = [(R * math.cos(a), R * math.sin(a), 0) for a in (arc * k / segs for k in range(segs + 1 if arc < math.tau else segs))]
    if arc >= math.tau:
        pts.append(pts[0])
    b = bm_tube(pts, r, tsegs, caps=arc < math.tau)
    if arc >= math.tau:
        bmesh.ops.remove_doubles(b, verts=b.verts, dist=1e-6)
    if axis == 'x':
        bm_xf(b, rot=(0, math.pi / 2, 0))
    elif axis == 'z':
        bm_xf(b, rot=(math.pi / 2, 0, 0))
    bm_xf(b, loc=B(x, y, z))
    return b


def tube(points_game, r, segs=8, caps=True):
    return bm_tube([B(*p) for p in points_game], r, segs, caps)


def rot(b, ry=0.0, rx=0.0, rz=0.0, about=(0, 0, 0)):
    """Rotate about game axes (x, then z, then y) around a game-space point."""
    o = Vector(B(*about))
    bm_xf(b, loc=-o)
    if rx:
        bm_xf(b, rot=(rx, 0, 0))
    if rz:
        bm_xf(b, rot=(0, -rz, 0))
    if ry:
        bm_xf(b, rot=(0, 0, ry))
    bm_xf(b, loc=o)
    return b


def paint(b, color):
    lay = b.loops.layers.float_color.get('Col') or b.loops.layers.float_color.new('Col')
    c = (*color, 1.0)
    for f in b.faces:
        for lp in f.loops:
            lp[lay] = c
    return b


def setmat(b, i):
    for f in b.faces:
        f.material_index = i
    return b


def merge(*bms):
    return bm_merge(*bms)


def rivets(points, r=0.008, axis='x', h=0.01):
    return merge(*[cyl(r, h, *p, axis=axis, segs=6) for p in points])


# ------------------------------------------------------------------ multi-item asset
class Multi(Asset):
    """Several items in one GLB, each under its own empty laid out along X."""

    def __init__(self, name, ao_res, spacing=3.0):
        super().__init__(name, ao_res=ao_res)
        self.items = {}
        self.cursor = 0.0
        self.spacing = spacing
        self.info = {}

    def item(self, name, width=1.0, world=False, **info):
        x = 0.0 if world else self.cursor + width / 2
        if not world:
            self.cursor += width + 0.6
        g = self.group(name, loc=(x, 0, 0))
        self.items[name] = g
        self.info[name] = info
        return g

    def sub(self, item, name, at):
        """Animated sub-node (pivot) of an item: parts parented to it use coordinates relative to `at` (game)."""
        return self.group(f'{item}__{name}', parent=self.items[item], loc=B(*at))

    def p(self, item, name, bm, spec, parent=None, uv_keep=False, **kw):
        g = parent or self.items[item]
        o = self.part(f'{item}__{name}', bm, spec, parent=g, **kw)
        o['item'] = item
        if uv_keep:
            o['uv_keep'] = True
        return o

    def finalize(self, out_dir, qa=None):
        r = super().finalize(out_dir, qa)
        for m in bpy.data.materials:  # translucent specs (glass): Principled alpha -> glTF alphaMode BLEND
            spec = C.MATS.get(m.name[2:].removesuffix('_ao'))
            if spec and spec.get('alpha') is not None:
                C._principled(m).inputs['Alpha'].default_value = spec['alpha']
                m.surface_render_method = 'BLENDED'
        return r


def plane_uv(corners_game, uvs):
    """One quad (game-space corners) with explicit UV0."""
    b = bmesh.new()
    f = b.faces.new([b.verts.new(B(*c)) for c in corners_game])
    lay = b.loops.layers.uv.new('UV0')
    for lp, uv in zip(f.loops, uvs):
        lp[lay].uv = uv
    b.normal_update()
    return b


def icosphere(r, sub=2, at=(0, 0, 0)):
    b = bmesh.new()
    bmesh.ops.create_icosphere(b, subdivisions=sub, radius=r)
    bm_xf(b, loc=B(*at))
    return b


def lathe(profile, segs=32, at=(0, 0, 0)):
    b = C.bm_lathe(profile, segs)
    bm_xf(b, loc=B(*at))
    return b


# ================================================================== factory pieces
def f_belt(a):
    it, L, w, t = 'belt', LINES['A']['x1'] - LINES['A']['x0'], BELT_W, BELT_TOP
    a.item(it, L, use='Conveyor belt, one per line. Origin = floor under the belt centre; runs along X.',
           animated={'belt__Surface': 'scroll material map (+normalMap) offset.x like the procedural belt texture; UV u = x / 0.5 m'})
    a.p(it, 'Channel', paint(merge(*[box(L, 0.12, 0.05, 0, t - 0.07, s * (w / 2 + 0.025)) for s in (-1, 1)]), P['dark']), 'g_paint', bevel=0.006)
    a.p(it, 'Guard', paint(merge(*[box(L - 0.02, 0.15, 0.03, 0, t + 0.06, s * (w / 2 + 0.03)) for s in (-1, 1)]), P['yellow']), 'g_paint', bevel=0.006)
    bolts = [cyl(0.009, 0.012, x, y, s * (w / 2 + 0.046), axis='z', segs=6)
             for s in (-1, 1) for x in np.arange(-L / 2 + 0.15, L / 2 - 0.1, 0.75) for y in (t + 0.06,)]
    a.p(it, 'Bolts', merge(*bolts), 'g_steel', bevel=0)
    a.p(it, 'Bed', box(L - 0.16, 0.02, w - 0.004, 0, t - 0.016, 0), 'g_steel', bevel=0.003, seg=1)
    rol = []
    for x in (-L / 2 + 0.07, L / 2 - 0.07):
        rol += [cyl(0.06, w - 0.01, x, t - 0.066, 0, axis='z', segs=20), cyl(0.016, w + 0.12, x, t - 0.066, 0, axis='z', segs=8)]
    a.p(it, 'Rollers', merge(*rol), 'g_steel', bevel=0.004, seg=1)
    brg = [box(0.09, 0.07, 0.03, x, t - 0.066, s * (w / 2 + 0.065)) for x in (-L / 2 + 0.07, L / 2 - 0.07) for s in (-1, 1)]
    a.p(it, 'Bearings', paint(merge(*brg), P['black']), 'g_paint', bevel=0.005)
    a.p(it, 'Return', box(L - 0.14, 0.008, w - 0.06, 0, t - 0.122, 0), 'g_rubber', bevel=0)
    legs = []
    for x in np.arange(-L / 2 + 0.3, L / 2 - 0.19, 1.2):
        for s in (-1, 1):
            legs += [box(0.05, t - 0.125, 0.05, x, (t - 0.125) / 2 + 0.006, s * 0.29), box(0.11, 0.012, 0.11, x, 0.006, s * 0.29)]
        legs.append(box(0.04, 0.04, 0.545, x, 0.16, 0))
    a.p(it, 'Legs', paint(merge(*legs), P['grey']), 'g_paint', bevel=0.004)
    sw = w - 0.012
    x0, x1, y = -L / 2 + 0.01, L / 2 - 0.01, t + 0.002
    srf = plane_uv([(x0, y, sw / 2), (x1, y, sw / 2), (x1, y, -sw / 2), (x0, y, -sw / 2)],
                   [(x0 / 0.5, 0), (x1 / 0.5, 0), (x1 / 0.5, 1), (x0 / 0.5, 1)])
    a.p(it, 'Surface', srf, 'g_belt', bevel=0, uv_keep=True)


def f_dropper(a, mega):
    it = 'dropper_mega' if mega else 'dropper'
    legH, span = (1.65 if mega else 1.45), 0.46
    a.item(it, 1.4, use='Scrap dropper gantry. Origin = floor centre (the drop point). Hopper node bobs on a drop; its bin material '
           '(M_g_paint_tint*) is recoloured per dropper.', animated={f'{it}__Hopper': f'pivot at y={legH + 0.05}'})
    fr = []
    for s in (-1, 1):
        z = s * span
        fr += [box(0.08, legH - 0.006, 0.08, 0, legH / 2 + 0.003, z), box(0.22, 0.015, 0.22, 0, 0.0075, z)]
        fr.append(rot(box(0.03, 0.34, 0.025, 0, legH - 0.15, s * (span - 0.14)), rx=-s * math.pi / 4, about=(0, legH - 0.15, s * (span - 0.14))))
    fr += [box(0.12, 0.1, 2 * span + 0.1, 0, legH, 0), box(0.05, 0.05, 2 * span - 0.06, 0, 0.35, 0)]
    a.p(it, 'Frame', paint(merge(*fr), P['dark']), 'g_paint', bevel=0.005)
    a.p(it, 'FootBolts', merge(*[cyl(0.012, 0.014, dx, 0.019, s * span + dz, segs=6) for s in (-1, 1) for dx in (-0.075, 0.075) for dz in (-0.075, 0.075)]), 'g_steel', bevel=0)
    hop = a.sub(it, 'Hopper', (0, legH + 0.05, 0))
    bs, bh, y0 = (0.7, 0.5, 0.05) if mega else (0.48, 0.36, 0.04)
    a.p(it, 'Bin', paint(box(bs, bh, bs, 0, y0 + bh / 2, 0), WHITE), 'g_paint_tint', parent=hop, bevel=0.012, seg=2)
    rim = [box(bs, 0.035, 0.03, 0, y0 + bh - 0.01, s * (bs / 2)) for s in (-1, 1)] + [box(0.03, 0.03, bs + 0.034, s * (bs / 2), y0 + bh - 0.01, 0) for s in (-1, 1)]
    rim += [box(0.026, bh - 0.05, 0.026, sx * (bs / 2 + 0.003), y0 + bh / 2 - 0.02, sz * (bs / 2 + 0.003)) for sx in (-1, 1) for sz in (-1, 1)]
    a.p(it, 'Rim', paint(merge(*rim), P['dark']), 'g_paint', parent=hop, bevel=0.004)
    fr_ = 0.3 if mega else 0.2
    a.p(it, 'Funnel', merge(cyl(0.045, 0.23, 0, -0.065, 0, r2=fr_, segs=16), cyl(0.05, 0.06, 0, -0.19, 0, segs=12)), 'g_steel', parent=hop, bevel=0.003, seg=1)
    a.p(it, 'BeaconBase', cyl(0.035, 0.03, 0, y0 + bh + 0.012, 0, segs=12), 'g_steel', parent=hop, bevel=0.003, seg=1)
    a.p(it, 'Beacon', bm_sphere(0.03, 12, 8, center=B(0, y0 + bh + 0.04, 0)), 'g_glow_green', parent=hop, bevel=0, ao=False)
    if mega:
        a.p(it, 'Hazard', box(bs + 0.02, 0.08, bs + 0.02, 0, 0.1, 0), 'g_hazard', parent=hop, bevel=0.003, seg=1)
    a.info[it]['icon'] = dict(y=y0 + bh / 2, z=bs / 2 + 0.02, size=0.42 if mega else 0.3)


def f_upgrader(a, fx):
    it, H, span = f'up_{fx}', 1.05, 0.42
    a.item(it, 1.4, use=f'Upgrader gate ({fx}). Origin = floor centre; items pass along X between the posts. '
           'The curtain and the signs stay procedural.')
    fspec, fcol = ('g_gold', None) if fx == 'gold' else ('g_paint', P['dark'])

    def fp(b):
        return b if fcol is None else paint(b, fcol)
    posts = []
    for s in (-1, 1):
        z = s * span
        posts += [box(0.12, H - 0.006, 0.1, 0, H / 2 + 0.003, z), box(0.22, 0.015, 0.18, 0, 0.0075, z)]
    posts.append(box(0.24, 0.16, 2 * span + 0.14, 0, H + 0.06, 0))
    a.p(it, 'Frame', fp(merge(*posts)), fspec, bevel=0.006)
    a.p(it, 'Stripes', merge(*[box(0.125, 0.24, 0.105, 0, 0.14, s * span) for s in (-1, 1)]), 'g_hazard', bevel=0.002, seg=1)
    emi = [box(0.07, H - BELT_TOP - 0.12, 0.03, 0, BELT_TOP + (H - BELT_TOP) / 2 - 0.02, s * (span - 0.06)) for s in (-1, 1)]
    a.p(it, 'Emitters', paint(merge(*emi), P['black']), 'g_paint', bevel=0.004)
    a.p(it, 'JBox', paint(merge(*[box(0.14, 0.1, 0.09, 0, H + 0.19, s * span) for s in (-1, 1)]), P['grey']), 'g_paint', bevel=0.006)
    if fx == 'paint':
        nz = [cyl(0.012 if s > 0 else 0.04, 0.12, 0, 0.75, s * (span - 0.11), axis='z', r2=0.04 if s > 0 else 0.012, segs=12) for s in (-1, 1)]
        a.p(it, 'Nozzles', merge(*nz), 'g_steel', bevel=0.002, seg=1)
        a.p(it, 'Cans', paint(merge(*[cyl(0.06, 0.14, 0.0, H + 0.2, s * 0.25, segs=16) for s in (-1, 1)]), lin('#d6336c')), 'g_paint', bevel=0.004)
    elif fx == 'gold':
        a.p(it, 'Coils', merge(*[torus(0.08, 0.02, 0, 0.7, s * (span - 0.07), axis='z') for s in (-1, 1)]), 'g_gold', bevel=0)
    elif fx == 'wrap':
        a.p(it, 'Roll', cyl(0.09, 2 * span, 0.18, H + 0.24, 0, axis='z', segs=20), 'g_film', bevel=0.006)
        a.p(it, 'Core', cyl(0.025, 2 * span + 0.1, 0.18, H + 0.24, 0, axis='z', segs=10), 'g_steel', bevel=0)
        a.p(it, 'Brackets', paint(merge(*[box(0.22, 0.14, 0.015, 0.1, H + 0.2, s * (span + 0.04)) for s in (-1, 1)]), P['dark']), 'g_paint', bevel=0.003)
    elif fx == 'hat':
        hat = [paint(cyl(0.3, 0.03, 0, H + 0.16, 0, segs=28), P['black']), paint(cyl(0.19, 0.36, 0, H + 0.35, 0, r2=0.18, segs=24), P['black']),
               paint(cyl(0.193, 0.06, 0, H + 0.215, 0, segs=24), P['red'])]
        a.p(it, 'Hat', rot(merge(*hat), rz=0.15, about=(0, H + 0.16, 0)), 'g_plastic', bevel=0.004)


def f_furnace(a):
    it, hx, hz, H = 'furnace', FURNACE['hx'], FURNACE['hz'], 1.7
    a.item(it, 2.0, use='Scrap furnace. Origin = floor centre at FURNACE (x, z); mouths face -X at the belt lines. '
           'Mouth glow material M_g_glow_fire is animated (emissiveIntensity).', animated={'furnace__Mouths': 'emissive flicker'})
    a.p(it, 'Body', box(2 * hx, H - 0.08, 2 * hz, 0, 0.08 + (H - 0.08) / 2, 0), 'g_iron', bevel=0.02, seg=2)
    seams = [box(0.016, H - 0.25, 0.05, s * (hx + 0.006), 0.85, z) for s in (-1, 1) for z in (-0.5, 0.5)]
    seams += [box(2 * hx - 0.1, 0.016, 0.05, 0, H + 0.006, z) for z in (-0.5, 0.5)]
    a.p(it, 'Seams', merge(*seams), 'g_iron', bevel=0.003, seg=1)
    a.p(it, 'Bands', merge(*[box(2 * hx + 0.04, 0.08, 2 * hz + 0.04, 0, y, 0) for y in (0.25, 1.45)]), 'g_steel', bevel=0.006)
    riv = [(s * (hx + 0.022), y, z) for s in (-1, 1) for y in (0.25, 1.45) for z in np.arange(-hz + 0.15, hz - 0.1, 0.3)]
    a.p(it, 'Rivets', rivets(riv, 0.012, 'x', 0.012), 'g_steel', bevel=0)
    a.p(it, 'Feet', merge(*[box(0.22, 0.09, 0.22, sx * (hx - 0.15), 0.045, sz * (hz - 0.2)) for sx in (-1, 1) for sz in (-1, 1)]), 'g_steel', bevel=0.006)
    fr, glow, hoods = [], [], []
    for line in ('A', 'B'):
        z = LINES[line]['z'] - FURNACE['z']
        yc = BELT_TOP + 0.26
        fr += [box(0.12, 0.07, 0.83, -hx - 0.04, yc + 0.295, z)] + [box(0.105, 0.59, 0.07, -hx - 0.035, yc + 0.025, z + s * 0.365) for s in (-1, 1)]
        xg = -hx - 0.003
        glow.append(plane_uv([(xg, yc - 0.26, z + 0.33), (xg, yc - 0.26, z - 0.33), (xg, yc + 0.26, z - 0.33), (xg, yc + 0.26, z + 0.33)],
                             [(0, 0), (1, 0), (1, 1), (0, 1)]))
        hoods.append(rot(box(0.3, 0.1, 0.86, -hx - 0.1, BELT_TOP + 0.62, z), rz=-0.25, about=(-hx, BELT_TOP + 0.62, z)))
    a.p(it, 'MouthFrames', merge(*fr), 'g_steel', bevel=0.008)
    a.p(it, 'Mouths', merge(*glow), 'g_glow_fire', bevel=0, ao=False, uv_keep=True)
    a.p(it, 'Hoods', merge(*hoods), 'g_iron', bevel=0.008)
    a.p(it, 'Chimney', merge(cyl(0.2, 1.42, 0.25, H + 0.69, 0.6, r2=0.16, segs=20), cyl(0.27, 0.06, 0.25, H + 0.02, 0.6, segs=20),
                             cyl(0.19, 0.05, 0.25, H + 1.0, 0.6, segs=20)), 'g_steel', bevel=0.006)
    a.p(it, 'Hatch', merge(box(0.04, 0.6, 0.55, hx + 0.012, 0.72, 0.0), box(0.03, 0.04, 0.2, hx + 0.045, 0.72, 0.0)), 'g_steel', bevel=0.006)
    a.p(it, 'Dial', cyl(0.09, 0.03, hx + 0.02, 1.15, -0.95, axis='x', segs=20), 'g_steel', bevel=0.004)
    a.p(it, 'DialFace', cyl(0.075, 0.01, hx + 0.036, 1.15, -0.95, axis='x', segs=20), 'g_glow_fire', bevel=0, ao=False)
    a.info[it]['label'] = dict(x=-hx - 0.03, y=1.32)


def f_tank(a):
    it, r, h = 'tank', TANK['r'], TANK['h']
    a.item(it, 1.2, use='Melt tank frame. Origin = floor centre at TANK (x, z). Glass and liquid stay procedural (animated fill).')
    a.p(it, 'Base', merge(cyl(r + 0.08, 0.12, 0, 0.06, 0, r2=r + 0.06, segs=28), cyl(r + 0.06, 0.12, 0, h + 0.12, 0, r2=r + 0.08, segs=28)), 'g_steel', bevel=0.006)
    st = [rot(box(0.05, h + 0.02, 0.018, 0, 0.12 + h / 2, r + 0.03), ry=math.pi / 4 + k * math.pi / 2) for k in range(4)]
    a.p(it, 'Struts', paint(merge(*st), P['dark']), 'g_paint', bevel=0.003, seg=1)
    bolts = [cyl(0.014, 0.014, math.cos(t_) * (r + 0.03), h + 0.185, math.sin(t_) * (r + 0.03), segs=6) for t_ in np.linspace(0, math.tau, 12, endpoint=False)]
    a.p(it, 'CapBolts', merge(*bolts), 'g_steel', bevel=0)
    pipe = [cyl(0.05, 0.2, -0.43, 0.5, 0, axis='x', segs=14), cyl(0.075, 0.025, -0.36, 0.5, 0, axis='x', segs=14), cyl(0.075, 0.025, -0.5, 0.5, 0, axis='x', segs=14),
            cyl(0.012, 0.12, -0.43, 0.6, 0, segs=6)]
    a.p(it, 'Pipe', merge(*pipe), 'g_steel', bevel=0.004, seg=1)
    a.p(it, 'Valve', paint(merge(torus(0.06, 0.01, -0.43, 0.66, 0, segs=16, tsegs=6), box(0.11, 0.012, 0.012, -0.43, 0.66, 0), box(0.012, 0.012, 0.11, -0.43, 0.66, 0)), P['red']), 'g_paint', bevel=0)


def f_robot(a):
    it = 'robot'
    a.item(it, 1.0, use='Helper robot. Origin = floor centre; faces -Z (visor). Arms are pivots at the shoulders.',
           animated={'robot__ArmL': 'pivot (-0.2, 0.44, 0), rotation.x', 'robot__ArmR': 'pivot (0.2, 0.44, 0), rotation.x'})
    a.p(it, 'Body', paint(box(0.34, 0.36, 0.28, 0, 0.32, 0), P['cream']), 'g_paint', bevel=0.04, seg=3)
    a.p(it, 'Head', paint(box(0.26, 0.2, 0.22, 0, 0.62, 0), P['cream']), 'g_paint', bevel=0.04, seg=3)
    trim = merge(box(0.2, 0.13, 0.01, 0, 0.33, -0.142), cyl(0.04, 0.07, 0, 0.535, 0, segs=12), cyl(0.008, 0.15, 0, 0.785, 0, segs=6),
                 cyl(0.03, 0.03, 0.135, 0.62, 0, axis='x', segs=12), cyl(0.03, 0.03, -0.135, 0.62, 0, axis='x', segs=12))
    a.p(it, 'Trim', paint(trim, P['dark']), 'g_paint', bevel=0.002, seg=1)
    a.p(it, 'Visor', box(0.2, 0.08, 0.012, 0, 0.63, -0.112), 'g_glow_cyan', bevel=0.003, seg=1, ao=False)
    a.p(it, 'Chest', merge(*[box(0.03, 0.02, 0.01, x, 0.36, -0.148) for x in (-0.05, 0, 0.05)]), 'g_glow_green', bevel=0, ao=False)
    a.p(it, 'Bulb', bm_sphere(0.03, 12, 8, center=B(0, 0.87, 0)), 'g_glow_red', bevel=0, ao=False)
    a.p(it, 'Wheels', merge(*[cyl(0.09, 0.05, s * 0.17, 0.09, 0, axis='x', segs=20) for s in (-1, 1)]), 'g_rubber', bevel=0.008, seg=2)
    a.p(it, 'Hubs', merge(*[cyl(0.045, 0.056, s * 0.17, 0.09, 0, axis='x', segs=12) for s in (-1, 1)]), 'g_steel', bevel=0.003, seg=1)
    for side, s in (('ArmL', -1), ('ArmR', 1)):
        g = a.sub(it, side, (s * 0.2, 0.44, 0))
        arm = merge(bm_sphere(0.035, 12, 8, center=B(0, 0, 0)), box(0.05, 0.22, 0.05, 0, -0.1, 0),
                    box(0.015, 0.05, 0.03, -0.015, -0.23, 0), box(0.015, 0.05, 0.03, 0.015, -0.23, 0))
        a.p(it, side, paint(arm, P['dark']), 'g_paint', parent=g, bevel=0.006)


def f_speed(a):
    it = 'speed'
    a.item(it, 1.0, use='Belt speed motor (one per line). Origin = floor centre; fan on -X spins about X. Housing material M_g_paint_tint* '
           'is recoloured per level.', animated={'speed__Fan': 'pivot (-0.17, 0.18, 0), rotation.x'})
    a.p(it, 'Housing', paint(box(0.3, 0.3, 0.4, 0, 0.17, 0), WHITE), 'g_paint_tint', bevel=0.012, seg=2)
    fins = [box(0.26, 0.04, 0.012, 0, 0.335, z) for z in np.linspace(-0.16, 0.16, 7)] + [box(0.34, 0.02, 0.06, 0, 0.01, s * 0.16) for s in (-1, 1)]
    a.p(it, 'Fins', paint(merge(*fins), P['dark']), 'g_paint', bevel=0.002, seg=1)
    guard = [torus(0.15, 0.007, -0.22, 0.18, 0, axis='x', segs=24, tsegs=5), box(0.008, 0.3, 0.008, -0.22, 0.18, 0), box(0.008, 0.008, 0.3, -0.22, 0.18, 0)]
    guard += [box(0.08, 0.01, 0.01, -0.185, 0.18 + 0.15 * math.sin(t_), 0.15 * math.cos(t_)) for t_ in (0.6, 2.5, 3.8, 5.6)]
    a.p(it, 'Guard', merge(*guard), 'g_steel', bevel=0)
    a.p(it, 'Box', paint(box(0.12, 0.1, 0.06, 0.05, 0.2, 0.225), P['black']), 'g_paint', bevel=0.005)
    fan = a.sub(it, 'Fan', (-0.17, 0.18, 0))
    bl = [cyl(0.035, 0.05, -0.005, 0, 0, axis='x', segs=12)]
    for i in range(3):
        b = rot(box(0.012, 0.11, 0.05, -0.01, 0.07, 0), ry=0.4, about=(0, 0.07, 0))
        bl.append(rot(b, rx=i * math.tau / 3))
    a.p(it, 'Fan', merge(*bl), 'g_steel', parent=fan, bevel=0.002, seg=1)


def f_pad(a):
    it = 'pad'
    a.item(it, 1.1, use='Purchase/collect/rebirth pad base, radius 0.4 (scale XZ by 1.25 for the 0.5 m pads). '
           'pad__Disc gets the game\'s glowing top material.', animated={'pad__Disc': 'material swapped for the pad state'})
    prof = [(0, 0), (0.49, 0), (0.49, 0.028), (0.46, 0.055), (0.405, 0.055), (0.405, 0.045), (0, 0.045)]
    a.p(it, 'Ring', lathe(prof, 40), 'g_steel', bevel=0)
    bolts = [cyl(0.011, 0.01, math.cos(t_) * 0.432, 0.057, math.sin(t_) * 0.432, segs=6) for t_ in np.linspace(0, math.tau, 10, endpoint=False)]
    a.p(it, 'Bolts', merge(*bolts), 'g_steel', bevel=0)
    a.p(it, 'Disc', cyl(0.4, 0.025, 0, 0.0525, 0, segs=40), 'g_glow_pad', bevel=0.004, seg=1, ao=False)


def f_rails(a):
    it, L = 'deco_rails', 4.2 - PLOT['x0']
    a.item(it, L, use='Safety rails (deco_rails). Origin = floor at the rail centre ((plot.x0 + 4.2) / 2, plot.z1 + 0.12).')
    xs = np.linspace(-L / 2, L / 2, 6)
    posts = [cyl(0.03, 0.895, x, 0.4525, 0, segs=12) for x in xs] + [cyl(0.036, 0.03, x, 0.9, 0, segs=12) for x in xs]
    a.p(it, 'Posts', paint(merge(*posts), P['yellow']), 'g_paint', bevel=0.004, seg=1)
    a.p(it, 'Rails', paint(merge(*[cyl(0.022, L, 0, y, 0, axis='x', segs=12) for y in (0.85, 0.45)]), P['yellow']), 'g_paint', bevel=0)
    a.p(it, 'Flanges', merge(*[cyl(0.07, 0.012, x, 0.006, 0, segs=16) for x in xs]), 'g_steel', bevel=0.003, seg=1)
    bolts = [cyl(0.01, 0.012, x + dx, 0.016, dz, segs=6) for x in xs for dx, dz in ((0.045, 0), (-0.045, 0), (0, 0.045), (0, -0.045))]
    a.p(it, 'Bolts', merge(*bolts), 'g_steel', bevel=0)


def f_neon(a, L):
    it = f'neon_{int(round(L * 10))}'
    a.item(it, L, use=f'{L} m neon tube on wall clips (deco_neon). Origin = tube centre; runs along X, wall on -Z. '
           'Tube material M_g_glow_neon: the game sets its emissive colour.')
    a.p(it, 'Tube', cyl(0.025, L - 0.08, 0, 0, 0, axis='x', segs=10), 'g_glow_neon', bevel=0, ao=False)
    xs = np.linspace(-L / 2 + 0.25, L / 2 - 0.25, max(2, int(L / 0.8) + 1))
    clips = [cyl(0.032, 0.06, s * (L / 2 - 0.04), 0, 0, axis='x', segs=10) for s in (-1, 1)]
    clips += [box(0.03, 0.06, 0.06, x, 0, -0.025) for x in xs] + [box(0.05, 0.08, 0.008, x, 0, -0.059) for x in xs]
    a.p(it, 'Clips', paint(merge(*clips), P['black']), 'g_plastic', bevel=0.003, seg=1)


def f_disco(a):
    it = 'disco'
    a.item(it, 0.8, use='Disco ball (deco_neon). Origin = ball centre; Ball node spins about Y; hanger reaches 0.545 m up.',
           animated={'disco__Ball': 'rotation.y; mirror material emissive is animated'})
    g = a.sub(it, 'Ball', (0, 0, 0))
    a.p(it, 'Ball', icosphere(0.22, 2), 'g_mirror', parent=g, bevel=0, shade_angle=1, ao=False)
    a.p(it, 'Hanger', merge(cyl(0.006, 0.34, 0, 0.36, 0, segs=6), box(0.09, 0.05, 0.09, 0, 0.52, 0)), 'g_steel', bevel=0)


def build_factory():
    a = Multi('garage_factory', ao_res=1024)
    f_belt(a)
    f_dropper(a, False)
    f_dropper(a, True)
    for fx in ('paint', 'gold', 'wrap', 'hat'):
        f_upgrader(a, fx)
    f_furnace(a)
    f_tank(a)
    f_robot(a)
    f_speed(a)
    f_pad(a)
    f_rails(a)
    for L in (3.2, 3.6, 2.0):
        f_neon(a, L)
    f_disco(a)
    for k in ('belt', 'furnace', 'dropper', 'dropper_mega', 'robot', 'deco_rails'):  # hero pieces: <= 5000 tris
        a.info[k]['budget'] = 5000
    return a


# ================================================================== garage eBuy props (src/world/garage/garageProps.ts)
def arc_tube(R, r, center, plane='xy', a0=0.0, a1=math.pi, segs=10, tsegs=6):
    cx, cy, cz = center
    pts = []
    for k in range(segs + 1):
        a = a0 + (a1 - a0) * k / segs
        u, v = R * math.cos(a), R * math.sin(a)
        pts.append((cx + u, cy + v, cz) if plane == 'xy' else (cx, cy + v, cz + u) if plane == 'zy' else (cx + u, cy, cz + v))
    return tube(pts, r, tsegs)


def p_power_strip(a):
    it = 'g_power_strip'
    a.item(it, 0.6, use='Power strip on the bench. Origin = base centre; long axis Z, switch at +Z.')
    a.p(it, 'Body', paint(box(0.1, 0.05, 0.4, 0, 0.025, 0), P['white']), 'g_plastic', bevel=0.008, seg=2)
    socks = [box(0.034, 0.006, 0.034, 0, 0.051, -0.15 + i * 0.06) for i in range(6)]
    a.p(it, 'Sockets', paint(merge(*socks), P['black']), 'g_plastic', bevel=0.002, seg=1)
    a.p(it, 'Switch', box(0.032, 0.012, 0.022, 0, 0.054, 0.175), 'g_glow_red', bevel=0.002, seg=1, ao=False)
    a.p(it, 'Cable', tube([(0, 0.02, -0.19), (0, 0.012, -0.26), (0.05, 0.008, -0.31), (0.12, 0.008, -0.31), (0.16, 0.008, -0.27)], 0.006, 6), 'g_rubber', bevel=0)


def p_shop_vac(a):
    it = 'g_shop_vac'
    a.item(it, 0.8, use='Shop vac with a magnet. Origin = floor centre.')
    a.p(it, 'Drum', paint(cyl(0.17, 0.45, 0, 0.27, 0, r2=0.19, segs=24), P['yellow']), 'g_plastic', bevel=0.01, seg=2)
    a.p(it, 'Lid', paint(merge(cyl(0.2, 0.12, 0, 0.545, 0, r2=0.17, segs=24), arc_tube(0.07, 0.012, (0, 0.585, 0), 'xy', 0.15, math.pi - 0.15, 10)), P['black']),
        'g_plastic', bevel=0.006, seg=1)
    a.p(it, 'Casters', merge(*[bm_sphere(0.03, 10, 6, center=B(math.cos(t_) * 0.12, 0.03, math.sin(t_) * 0.12)) for t_ in (0.8, 2.4, 3.9, 5.5)]), 'g_rubber', bevel=0)
    hose = [(0.17, 0.42, 0.0), (0.24, 0.47, 0.05), (0.28, 0.42, 0.14), (0.26, 0.3, 0.2), (0.2, 0.22, 0.22), (0.12, 0.2, 0.2)]
    a.p(it, 'Hose', tube(hose, 0.025, 8), 'g_rubber', bevel=0)
    mag = rot(torus(0.06, 0.02, 0, 0, 0, axis='z', segs=10, tsegs=6, arc=math.pi), rz=math.pi)
    bm_xf(mag, loc=B(0.2, 0.16, 0.12))
    a.p(it, 'Magnet', paint(mag, P['red']), 'g_paint', bevel=0)


def p_heater(a):
    it = 'g_heater'
    a.item(it, 0.6, use='Space heater, grille faces +Z. Origin = floor centre.')
    a.p(it, 'Body', paint(box(0.3, 0.42, 0.18, 0, 0.235, 0), P['dark']), 'g_paint', bevel=0.02, seg=2)
    a.p(it, 'Feet', paint(merge(*[box(0.05, 0.03, 0.24, s * 0.1, 0.015, 0) for s in (-1, 1)]), P['black']), 'g_plastic', bevel=0.006, seg=1)
    a.p(it, 'Glow', box(0.22, 0.28, 0.01, 0, 0.25, 0.088), 'g_glow_heat', bevel=0, ao=False)
    bars = [cyl(0.004, 0.24, 0, 0.13 + i * 0.03, 0.097, axis='x', segs=6) for i in range(9)]
    a.p(it, 'Grille', merge(*bars, box(0.24, 0.02, 0.012, 0, 0.1, 0.095), box(0.24, 0.02, 0.012, 0, 0.4, 0.095)), 'g_steel', bevel=0)
    a.p(it, 'Handle', paint(merge(arc_tube(0.08, 0.012, (0, 0.42, 0), 'xy', 0.25, math.pi - 0.25, 8), cyl(0.022, 0.03, 0.1, 0.45, 0.05, segs=12)), P['black']), 'g_plastic', bevel=0)


def p_neon(a):
    it = 'g_neon'
    a.item(it, 1.6, use='Backboard for the OPEN 24/7 neon sign (the lit text stays procedural at z=0). Origin = sign centre; wall on -Z.', cam=(0.2, -1, 0.2))
    a.p(it, 'Board', paint(box(1.46, 0.5, 0.014, 0, 0, -0.014), P['black']), 'g_paint', bevel=0.004, seg=1)
    a.p(it, 'Standoffs', merge(*[cyl(0.012, 0.03, x, y, -0.034, axis='z', segs=8) for x in (-0.65, 0.65) for y in (-0.2, 0.2)]), 'g_steel', bevel=0)
    a.p(it, 'Transformer', paint(box(0.14, 0.08, 0.05, 0.5, -0.29, -0.03), P['grey']), 'g_paint', bevel=0.004, seg=1)


def p_tool_chest(a):
    it = 'g_tool_chest'
    a.item(it, 0.9, use='Rolling tool chest, drawers face +X. Origin = floor centre.', cam=(1, -0.6, 0.5))
    a.p(it, 'Body', paint(box(0.5, 0.74, 0.66, 0, 0.45, 0), P['red']), 'g_paint', bevel=0.012, seg=2)
    a.p(it, 'Top', paint(box(0.52, 0.03, 0.68, 0, 0.835, 0), P['black']), 'g_plastic', bevel=0.006, seg=1)
    drw = [box(0.014, 0.12, 0.6, 0.252, 0.17 + i * 0.135, 0) for i in range(5)]
    a.p(it, 'Drawers', paint(merge(*drw), P['red']), 'g_paint', bevel=0.004, seg=1)
    a.p(it, 'Handles', merge(*[box(0.02, 0.016, 0.42, 0.265, 0.2 + i * 0.135, 0) for i in range(5)]), 'g_chrome', bevel=0.003, seg=1)
    cas = []
    for dx, dz in ((-0.2, -0.27), (0.2, -0.27), (-0.2, 0.27), (0.2, 0.27)):
        cas.append(box(0.07, 0.012, 0.07, dx, 0.077, dz))
    a.p(it, 'CasterPlates', merge(*cas), 'g_steel', bevel=0)
    a.p(it, 'Wheels', merge(*[cyl(0.038, 0.03, dx, 0.04, dz, axis='x', segs=14) for dx, dz in ((-0.2, -0.27), (0.2, -0.27), (-0.2, 0.27), (0.2, 0.27))]), 'g_rubber', bevel=0.004, seg=1)


def p_grease(a):
    it = 'g_grease'
    a.item(it, 0.6, use='Grease drum; label (procedural) on +Z. Origin = floor centre.')
    a.p(it, 'Drum', paint(cyl(0.17, 0.54, 0, 0.27, 0, segs=24), P['blue']), 'g_paint', bevel=0.008, seg=2)
    a.p(it, 'Hoops', merge(*[torus(0.171, 0.01, 0, y, 0, segs=24, tsegs=6) for y in (0.12, 0.42)], torus(0.162, 0.008, 0, 0.545, 0, segs=24, tsegs=6)), 'g_steel', bevel=0)
    a.p(it, 'Bungs', merge(cyl(0.025, 0.02, 0.09, 0.545, 0.02, segs=10), cyl(0.015, 0.02, -0.08, 0.545, -0.05, segs=8)), 'g_steel', bevel=0.003, seg=1)


def p_soda_fridge(a):
    it = 'g_soda_fridge'
    a.item(it, 0.8, use='Glass-door soda fridge, door faces -X. Origin = floor centre.', cam=(-1, -0.6, 0.4))
    shell = [box(0.54, 0.9, 0.03, 0, 0.45, s * 0.225) for s in (-1, 1)]
    shell += [box(0.03, 0.72, 0.416, 0.255, 0.48, 0), box(0.53, 0.06, 0.42, 0, 0.87, 0), box(0.53, 0.12, 0.42, 0, 0.06, 0)]
    a.p(it, 'Cabinet', paint(merge(*shell), P['white']), 'g_paint', bevel=0.004, seg=1)
    a.p(it, 'Back', box(0.006, 0.7, 0.4, 0.237, 0.48, 0), 'g_glow_fridge', bevel=0, ao=False)
    a.p(it, 'Shelves', merge(*[box(0.44, 0.01, 0.41, 0.01, 0.135 + i * 0.22, 0) for i in range(3)]), 'g_steel', bevel=0)
    cans = []
    for i, c in enumerate(('#c92a2a', '#2b8a3e', '#e67700')):
        for k in range(4):
            cans.append(paint(cyl(0.03, 0.11, -0.12, 0.195 + i * 0.22, -0.15 + k * 0.1, segs=12), lin(c)))
    a.p(it, 'Cans', merge(*cans), 'g_can', bevel=0.003, seg=1)
    door = [box(0.03, 0.04, 0.47, -0.285, y, 0) for y in (0.14, 0.82)] + [box(0.03, 0.68, 0.04, -0.285, 0.48, s * 0.22) for s in (-1, 1)]
    a.p(it, 'Door', paint(merge(*door), P['black']), 'g_plastic', bevel=0.004, seg=1)
    a.p(it, 'Glass', box(0.006, 0.66, 0.41, -0.285, 0.48, 0), 'g_glass', bevel=0, ao=False)
    a.p(it, 'Handle', box(0.02, 0.3, 0.02, -0.308, 0.5, 0.22), 'g_chrome', bevel=0.003, seg=1)
    a.p(it, 'Header', paint(box(0.02, 0.07, 0.46, -0.278, 0.865, 0), P['red']), 'g_paint', bevel=0.003, seg=1)


def p_camera(a):
    it = 'g_camera'
    a.item(it, 0.5, use='Security camera. Origin = arm end; wall plate on -Z. Node g_camera__rec is the blinking LED.', cam=(0.8, -1, 0.3))
    a.p(it, 'Mount', paint(merge(box(0.1, 0.12, 0.012, 0, 0, -0.2), box(0.04, 0.04, 0.2, 0, 0, -0.1)), P['white']), 'g_plastic', bevel=0.004, seg=1)
    about = (0, -0.04, 0.05)
    a.p(it, 'Body', paint(rot(merge(box(0.12, 0.1, 0.24, 0, -0.04, 0.05), box(0.14, 0.012, 0.27, 0, 0.016, 0.06)), rx=0.4, about=about), P['white']), 'g_plastic', bevel=0.004, seg=1)
    a.p(it, 'Lens', paint(rot(cyl(0.035, 0.03, 0, -0.04, 0.18, axis='z', segs=16), rx=0.4, about=about), P['black']), 'g_plastic', bevel=0.003, seg=1)
    a.p(it, 'Glass', rot(cyl(0.026, 0.01, 0, -0.04, 0.196, axis='z', segs=16), rx=0.4, about=about), 'g_glow_cyan', bevel=0, ao=False)
    a.p(it, 'rec', rot(bm_sphere(0.012, 8, 6, center=B(0.035, 0.005, 0.15)), rx=0.4, about=about), 'g_glow_red', bevel=0, ao=False)


def p_dehumidifier(a):
    it = 'g_dehumidifier'
    a.item(it, 0.6, use='Dehumidifier, vents and tank window face -Z. Origin = floor centre.', cam=(0.5, 1, 0.4))
    a.p(it, 'Body', paint(box(0.36, 0.58, 0.28, 0, 0.31, 0), P['white']), 'g_plastic', bevel=0.03, seg=3)
    a.p(it, 'Vents', paint(merge(*[box(0.26, 0.012, 0.012, 0, 0.45 + i * 0.025, -0.142) for i in range(5)]), P['dark']), 'g_plastic', bevel=0)
    a.p(it, 'Tank', box(0.28, 0.15, 0.012, 0, 0.14, -0.142), 'g_film', bevel=0.003, seg=1)
    a.p(it, 'Panel', paint(box(0.2, 0.012, 0.08, 0, 0.6, -0.05), P['dark']), 'g_plastic', bevel=0.003, seg=1)
    a.p(it, 'Led', box(0.02, 0.008, 0.012, 0.06, 0.607, -0.05), 'g_glow_green', bevel=0, ao=False)
    a.p(it, 'Casters', merge(*[bm_sphere(0.022, 10, 6, center=B(sx * 0.13, 0.022, sz * 0.09)) for sx in (-1, 1) for sz in (-1, 1)]), 'g_rubber', bevel=0)


def p_robo_battery(a):
    it = 'g_robo_battery'
    a.item(it, 0.4, use='Robot battery pack. Origin = floor centre; bolt sticker (procedural) on -Z.')
    a.p(it, 'Body', paint(box(0.2, 0.26, 0.16, 0, 0.13, 0), P['green']), 'g_paint', bevel=0.012, seg=2)
    a.p(it, 'Band', paint(box(0.205, 0.08, 0.165, 0, 0.15, 0), P['black']), 'g_plastic', bevel=0.003, seg=1)
    a.p(it, 'TermRed', paint(cyl(0.02, 0.04, 0.05, 0.275, 0, segs=10), P['red']), 'g_plastic', bevel=0.003, seg=1)
    a.p(it, 'TermBlack', paint(cyl(0.02, 0.04, -0.05, 0.275, 0, segs=10), P['black']), 'g_plastic', bevel=0.003, seg=1)
    a.p(it, 'Handle', arc_tube(0.06, 0.008, (0, 0.24, 0), 'zy', 0.2, math.pi - 0.2, 8), 'g_steel', bevel=0)


def p_disco_lamp(a):
    it = 'g_disco_lamp'
    a.item(it, 1.8, use='LED ceiling panel. Origin = panel centre (0.04 m thick).', cam=(0.3, -1, -0.6))
    a.p(it, 'Frame', paint(box(1.6, 0.04, 0.6, 0, 0, 0), P['white']), 'g_paint', bevel=0.006, seg=1)
    a.p(it, 'Diffuser', box(1.52, 0.006, 0.52, 0, -0.021, 0), 'g_glow_panel', bevel=0, ao=False)


def build_props():
    a = Multi('garage_props', ao_res=1024)
    for fn in (p_power_strip, p_shop_vac, p_heater, p_neon, p_tool_chest, p_grease, p_soda_fridge, p_camera, p_dehumidifier, p_robo_battery, p_disco_lamp):
        fn(a)
    return a

# ================================================================== garage building (WORLD space, src/world/garage/building.ts)
def at(b, ox=0.0, oy=0.0, oz=0.0):
    bm_xf(b, loc=B(ox, oy, oz))
    return b


def s_shell(a):
    it = 'shell'
    W, D, CX, CZ, h = GX1 - GX0, GZ1 - GZ0, (GX0 + GX1) / 2, (GZ0 + GZ1) / 2, GH
    a.item(it, world=True, budget=5000, use='Garage floor, cinder-block walls, ceiling, joists, door jamb (world space). '
           'shell__NorthWall is the wall shared with the bedroom (keep it on the default layer: it blocks bedroom light).')
    a.p(it, 'Floor', box(W, 0.1, D, CX, -0.05, CZ), 'g_concrete', bevel=0)
    dl, dr = DOOR['x'] - DOOR['w'] / 2, DOOR['x'] + DOOR['w'] / 2
    t = 0.04
    north = [box(dl - (GX0 - 0.05), h, t, (GX0 - 0.05 + dl) / 2, h / 2, GZ0 - t / 2), box(GX1 + 0.05 - dr, h, t, (dr + GX1 + 0.05) / 2, h / 2, GZ0 - t / 2),
             box(dr - dl, h - DOOR['h'], t, DOOR['x'], (DOOR['h'] + h) / 2, GZ0 - t / 2)]
    a.p(it, 'NorthWall', merge(*north), 'g_cinder', bevel=0)
    walls = [box(GX1 + 0.05 - (GX0 - 0.05), h, t, CX, h / 2, GZ1 + t / 2), box(t, h, D, GX0 - t / 2, h / 2, CZ), box(t, h, D, GX1 + t / 2, h / 2, CZ)]
    a.p(it, 'Walls', merge(*walls), 'g_cinder', bevel=0)
    a.p(it, 'Ceiling', box(W, 0.06, D, CX, h + 0.03, CZ), 'g_ceiling', bevel=0)
    joists = [box(0.06, 0.16, D - 0.002, x, h - 0.08, CZ) for x in np.arange(GX0 + 0.6, GX1, 1.2)]
    a.p(it, 'Joists', merge(*joists), 'g_gwood', bevel=0.004, seg=1)
    jz0, jz1 = ROOM_Z1 + 0.003, GZ0 - 0.005
    jamb = [box(0.04, DOOR['h'] - 0.016, jz1 - jz0, dl - 0.01, (DOOR['h'] - 0.016) / 2 - 0.004, (jz0 + jz1) / 2), box(0.04, DOOR['h'] - 0.016, jz1 - jz0, dr + 0.01, (DOOR['h'] - 0.016) / 2 - 0.004, (jz0 + jz1) / 2),
            box(DOOR['w'] + 0.05, 0.04, jz1 - jz0, DOOR['x'], DOOR['h'] - 0.01, (jz0 + jz1) / 2)]
    jamb += [box(0.074, DOOR['h'] + 0.06, 0.02, dl - 0.035, (DOOR['h'] + 0.06) / 2, GZ0 + 0.008), box(0.074, DOOR['h'] + 0.06, 0.02, dr + 0.035, (DOOR['h'] + 0.06) / 2, GZ0 + 0.008),
             box(DOOR['w'] + 0.21, 0.07, 0.02, DOOR['x'], DOOR['h'] + 0.035, GZ0 + 0.014)]
    a.p(it, 'Jamb', paint(merge(*jamb), P['cream']), 'g_paint', bevel=0.003, seg=1)


def s_rolldoor(a):
    it = 'rolldoor'
    a.item(it, world=True, budget=5000, use='Roll-up door on the south wall (world space).')
    x, z = 1.6, GZ1 - 0.025
    slats = [box(4.84, 0.2, 0.03, x, 0.13 + 0.2 * i, z) for i in range(12)]
    a.p(it, 'Slats', paint(merge(*slats), P['white']), 'g_paint', bevel=0.012, seg=2)
    a.p(it, 'Seal', box(4.84, 0.03, 0.05, x, 0.03, z), 'g_rubber', bevel=0.005, seg=1)
    a.p(it, 'Handle', merge(box(0.3, 0.035, 0.03, x, 0.35, z - 0.04), box(0.03, 0.04, 0.03, x - 0.13, 0.35, z - 0.022), box(0.03, 0.04, 0.03, x + 0.13, 0.35, z - 0.022)), 'g_steel', bevel=0.004, seg=1)
    rails = [box(0.08, 2.5, 0.08, x + s * 2.45, 1.25, GZ1 - 0.04) for s in (-1, 1)]
    a.p(it, 'Rails', rails and merge(*rails), 'g_steel', bevel=0.006)
    a.p(it, 'Housing', merge(cyl(0.22, 5.1, x, 2.72, GZ1 - 0.25, axis='x', segs=24), *[box(0.04, 0.5, 0.5, x + s * 2.565, 2.72, GZ1 - 0.25) for s in (-1, 1)]), 'g_steel', bevel=0.006)


def s_windows(a):
    it = 'windows'
    a.item(it, world=True, use='East-wall window frames (world space); the sky panes stay procedural.')
    fr = []
    for z in (4.3, 9.2):
        fr += [box(0.05, 0.05, 1.32, GX1 - 0.03, 2.05 + dy, z) for dy in (0.37, -0.37)]
        fr += [box(0.05, 0.69, 0.05, GX1 - 0.03, 2.05, z + dz) for dz in (0.625, -0.625)]
        fr += [box(0.03, 0.69, 0.03, GX1 - 0.025, 2.05, z), box(0.1, 0.03, 1.4, GX1 - 0.05, 2.05 - 0.41, z)]
    a.p(it, 'Frames', paint(merge(*fr), P['white']), 'g_paint', bevel=0.004, seg=1)


def s_fixtures(a):
    it = 'fixtures'
    a.item(it, world=True, use='Four fluorescent fixtures (world space). Tube material M_g_glow_tube is dimmed/boosted by the game.')
    hs, tubes, chains = [], [], []
    for x, z in ((-0.6, 4.6), (3.8, 4.6), (-0.6, 8.6), (3.8, 8.6)):
        y = GH - 0.38
        hs += [box(1.3, 0.05, 0.22, x, y, z)] + [box(0.03, 0.05, 0.18, x + s * 0.625, y - 0.04, z) for s in (-1, 1)]
        tubes += [cyl(0.018, 1.22, x, y - 0.04, z + dz, axis='x', segs=10) for dz in (-0.05, 0.05)]
        chains += [cyl(0.004, 0.35, x + dx, y + 0.18, z, segs=5) for dx in (-0.6, 0.6)]
    a.p(it, 'Housings', paint(merge(*hs), P['white']), 'g_paint', bevel=0.006, seg=1)
    a.p(it, 'Tubes', merge(*tubes), 'g_glow_tube', bevel=0, ao=False)
    a.p(it, 'Chains', merge(*chains), 'g_steel', bevel=0)


def s_workbench(a):
    it = 'workbench'
    bx, bz = GX0 + 0.4, 4.25
    a.item(it, world=True, budget=5000, use='Workbench, vise, clutter and pegboard with tools (world space, west wall).')
    top = [box(0.75, 0.06, 1.9, 0, 0.9, 0), box(0.68, 0.03, 1.8, 0, 0.25, 0)]
    legs = [box(0.06, 0.87, 0.06, dx, 0.435, dz) for dx in (-0.32, 0.32) for dz in (-0.88, 0.88)]
    a.p(it, 'Bench', at(merge(*top, *legs), bx, 0, bz), 'g_gwood', bevel=0.006, seg=1)
    a.p(it, 'Vise', at(paint(merge(box(0.16, 0.1, 0.22, 0.25, 0.98, -0.7), box(0.1, 0.06, 0.06, 0.25, 1.05, -0.64)), P['blue']), bx, 0, bz), 'g_paint', bevel=0.008, seg=1)
    a.p(it, 'ViseJaws', at(merge(box(0.18, 0.08, 0.04, 0.25, 1.1, -0.6), cyl(0.012, 0.2, 0.25, 1.08, -0.5, axis='z', segs=8)), bx, 0, bz), 'g_steel', bevel=0.003, seg=1)
    cans = [paint(cyl(0.08, 0.16, -0.15, 1.01, 0.2 + i * 0.19, segs=18), lin(c)) for i, c in enumerate(('#c92a2a', '#2b8a3e', '#e8590c'))]
    a.p(it, 'Cans', at(merge(*cans), bx, 0, bz), 'g_paint', bevel=0.005, seg=1)
    a.p(it, 'Lids', at(merge(*[cyl(0.078, 0.012, -0.15, 1.094, 0.2 + i * 0.19, segs=18) for i in range(3)]), bx, 0, bz), 'g_steel', bevel=0)
    a.p(it, 'Toolbox', at(paint(merge(box(0.22, 0.16, 0.45, 0.05, 1.005, -0.2), arc_tube(0.07, 0.012, (0.05, 1.07, -0.2), 'zy', 0.25, math.pi - 0.25, 8)), P['orange']), bx, 0, bz), 'g_paint', bevel=0.006, seg=1)
    # pegboard + tools (board face at x0 + 0.021; tools sit 1 mm into it)
    px = GX0 + 0.015
    a.p(it, 'Pegboard', box(0.012, 0.9, 1.9, px, 1.65, bz), 'g_peg', bevel=0.002, seg=1)
    fx = GX0 + 0.02
    tools = []
    tools.append(paint(merge(cyl(0.015, 0.3, fx + 0.015, 1.6, 3.55, segs=8)), lin('#9c7a52')))
    tools.append(paint(box(0.04, 0.04, 0.12, fx + 0.02, 1.76, 3.55), P['dark']))
    for zc, tilt in ((3.85, 0.0), (3.98, 0.2)):
        w = merge(box(0.012, 0.26, 0.03, fx + 0.006, 1.6, zc), torus(0.03, 0.01, fx + 0.01, 1.74, zc, axis='x', segs=10, tsegs=5, arc=math.pi * 1.5))
        tools.append(paint(rot(w, rx=tilt, about=(fx, 1.6, zc)), P['grey']))
    tools.append(paint(box(0.006, 0.12, 0.45, fx + 0.003, 1.85, 4.45), P['grey']))
    tools.append(paint(box(0.03, 0.1, 0.12, fx + 0.015, 1.85, 4.72), P['red']))
    for i, c in enumerate(('#f59f00', '#1c7ed6', '#e03131', '#2f9e44')):
        tools.append(paint(cyl(0.014, 0.09, fx + 0.014, 1.55, 4.85 + i * 0.07, segs=8), lin(c)))
        tools.append(paint(cyl(0.004, 0.1, fx + 0.014, 1.46, 4.85 + i * 0.07, segs=6), P['grey']))
    tools.append(paint(torus(0.13, 0.02, fx + 0.02, 1.88, 5.0, axis='x', segs=20, tsegs=6), P['orange']))
    a.p(it, 'Tools', merge(*tools), 'g_paint', bevel=0)


def s_shelving(a):
    it = 'shelving'
    sx, sz = GX1 - 0.3, 9.55
    a.item(it, world=True, budget=5000, use='Steel shelving with cardboard boxes (world space, east wall).')
    posts = [box(0.035, 2.0, 0.035, dx, 1.0, dz) for dx in (-0.22, 0.22) for dz in (-0.8, 0.8)]
    shelves = [box(0.5, 0.025, 1.65, 0, 0.15 + i * 0.55, 0) for i in range(4)]
    a.p(it, 'Rack', at(paint(merge(*posts, *shelves), P['grey']), sx, 0, sz), 'g_paint', bevel=0.003, seg=1)
    bxs = []
    for i in range(4):
        y = 0.15 + i * 0.55
        for k in range(3):
            if (i + k) % 4 == 3:
                continue
            bw = 0.3 + ((i * 7 + k * 3) % 4) * 0.03
            bh = 0.2 + ((i + k) % 3) * 0.08
            bxs.append(box(0.4, bh, bw, 0, y + bh / 2 + 0.0115, -0.55 + k * 0.55))
    a.p(it, 'Boxes', at(merge(*bxs), sx, 0, sz), 'g_cardboard', bevel=0.006, seg=1)


def s_water_heater(a):
    it = 'water_heater'
    hx, hz = GX0 + 0.38, GZ1 - 0.4
    a.item(it, world=True, use='Water heater in the south-west corner (world space).')
    body = lathe([(0, 0.06), (0.28, 0.06), (0.28, 1.44), (0.24, 1.5), (0.06, 1.52), (0, 1.52)], 28)
    a.p(it, 'Tank', at(paint(body, P['white']), hx, 0, hz), 'g_paint', bevel=0)
    a.p(it, 'Legs', at(merge(*[cyl(0.03, 0.07, math.cos(t_) * 0.2, 0.035, math.sin(t_) * 0.2, segs=8) for t_ in (0.5, 2.6, 4.7)]), hx, 0, hz), 'g_steel', bevel=0)
    pipes = [cyl(0.05, 1.5, 0, 2.26, 0, segs=12), cyl(0.016, 1.5, 0.12, 2.24, 0.08, segs=8), cyl(0.016, 1.5, -0.12, 2.24, 0.08, segs=8)]
    a.p(it, 'Pipes', at(merge(*pipes), hx, 0, hz), 'g_steel', bevel=0)
    a.p(it, 'Control', at(paint(merge(box(0.1, 0.12, 0.08, 0.29, 0.35, 0), cyl(0.02, 0.03, 0.34, 0.37, 0, axis='x', segs=10)), P['black']), hx, 0, hz), 'g_plastic', bevel=0.004, seg=1)


def s_bike(a):
    it = 'bike'
    a.item(it, world=True, budget=5000, use='Bicycle leaning by the back wall (world space).')
    parts_r, parts_m, parts_f = [], [], []
    for dx in (-0.52, 0.52):
        parts_r.append(torus(0.33, 0.025, dx, 0.355, 0, axis='z', segs=32, tsegs=6))
        parts_m.append(torus(0.305, 0.01, dx, 0.355, 0, axis='z', segs=28, tsegs=5))
        parts_m.append(cyl(0.03, 0.09, dx, 0.355, 0, axis='z', segs=10))
        for k in range(8):
            parts_m.append(rot(box(0.004, 0.3, 0.004, dx, 0.355 + 0.16, 0), rz=k * math.pi / 4, about=(dx, 0.355, 0)))
    fr = [((-0.52, 0.355, 0), (-0.05, 0.355, 0)), ((-0.05, 0.355, 0), (-0.15, 0.8, 0)), ((-0.15, 0.8, 0), (0.38, 0.78, 0)),
          ((-0.05, 0.355, 0), (0.38, 0.78, 0)), ((0.38, 0.78, 0), (0.52, 0.355, 0)), ((-0.52, 0.355, 0), (-0.15, 0.8, 0)), ((0.38, 0.78, 0), (0.4, 0.96, 0))]
    for p0, p1 in fr:
        parts_f.append(tube([p0, p1], 0.018, 8))
    seat = paint(box(0.2, 0.05, 0.09, -0.16, 0.835, 0), P['black'])
    bars = cyl(0.015, 0.45, 0.4, 0.96, 0, axis='z', segs=8)
    crank = [cyl(0.05, 0.03, -0.05, 0.355, 0, axis='z', segs=14), box(0.02, 0.17, 0.012, -0.05, 0.3, 0.025), box(0.08, 0.02, 0.05, -0.05, 0.22, 0.05)]
    xf = lambda b: at(rot(b, rx=-0.12), -2.0, 0, GZ1 - 0.2)  # noqa: E731
    a.p(it, 'Tyres', xf(merge(*parts_r)), 'g_rubber', bevel=0)
    a.p(it, 'Wheels', xf(merge(*parts_m, bars, *crank)), 'g_chrome', bevel=0)
    a.p(it, 'Frame', xf(paint(merge(*parts_f), P['blue'])), 'g_paint', bevel=0)
    a.p(it, 'Seat', xf(seat), 'g_plastic', bevel=0.01, seg=2)


def s_trash(a):
    it = 'trash'
    a.item(it, world=True, use='Galvanised trash can (world space).')
    prof = [(0, 0), (0.22, 0), (0.25, 0.75), (0.235, 0.75), (0.207, 0.02), (0, 0.02)]
    a.p(it, 'Can', at(lathe(prof, 24), GX1 - 0.35, 0, 3.2), 'g_steel', bevel=0)
    a.p(it, 'Ribs', at(merge(*[torus(0.22 + 0.03 * y / 0.75 + 0.002, 0.01, 0, y, 0, segs=24, tsegs=5) for y in (0.2, 0.5)]), GX1 - 0.35, 0, 3.2), 'g_steel', bevel=0)


def s_broom(a):
    it = 'broom'
    a.item(it, world=True, use='Push broom leaning on the east wall (world space).')
    b = merge(paint(cyl(0.014, 1.3, 0, 0.75, 0, segs=8), lin('#9c7a52')), paint(box(0.3, 0.05, 0.07, 0, 0.12, 0), P['dark']),
              paint(box(0.28, 0.1, 0.05, 0, 0.05, 0), lin('#c9a227')))
    a.p(it, 'Broom', at(rot(b, rz=0.12), GX1 - 0.12, 0, 5.4), 'g_paint', bevel=0)


def build_shell():
    a = Multi('garage_shell', ao_res=2048)
    for fn in (s_shell, s_rolldoor, s_windows, s_fixtures, s_workbench, s_shelving, s_water_heater, s_bike, s_trash, s_broom):
        fn(a)
    return a

# ================================================================== conveyor scrap (src/world/garage/scrap.ts SCRAP[kind].geo())
# Same size/origin as the procedural geometry (origin = collider centre). Base colours are near white / light so the
# per-instance colour (instanceColor) tints them; accents stay darker. <= 300 tris each: instanced MAX_SCRAP times.
def sc_cap(a, it='scrap_cap'):
    a.item(it, 0.3, budget=300, use='Bottle cap, r 0.062, 0.022 high. Origin = centre.')
    top = merge(cyl(0.06, 0.022, 0, 0, 0, segs=18, r2=0.058), cyl(0.064, 0.008, 0, -0.0055, 0, segs=18, r2=0.0615))
    a.p(it, 'Cap', paint(top, WHITE), 'g_scrap', bevel=0)
    a.p(it, 'Liner', paint(cyl(0.05, 0.002, 0, 0.0115, 0, segs=14), lin('#dddddd')), 'g_scrap', bevel=0)


def sc_duck(a, it='scrap_duck'):
    a.item(it, 0.4, budget=300, use='Rubber duck, ~0.15 m. Origin = body centre, beak toward +X.')
    body = merge(bm_sphere(0.07, 10, 6, scale=(1.15, 1.0, 0.85), center=B(0, 0, 0)),
                 bm_sphere(0.045, 8, 5, center=B(0.055, 0.07, 0)),
                 cyl(0.02, 0.05, -0.08, 0.025, 0, axis='x', segs=6, r2=0.003))  # tail tip
    a.p(it, 'Body', paint(body, WHITE), 'g_scrap', bevel=0)
    a.p(it, 'Beak', paint(cyl(0.018, 0.04, 0.105, 0.065, 0, axis='x', segs=6, r2=0.008), lin('#ff8c1a')), 'g_scrap', bevel=0)
    a.p(it, 'Eyes', paint(merge(box(0.014, 0.014, 0.008, 0.088, 0.088, 0.026), box(0.014, 0.014, 0.008, 0.088, 0.088, -0.026)), lin('#111111')), 'g_scrap', bevel=0)


def sc_phone(a, it='scrap_phone'):
    a.item(it, 0.3, budget=300, use='Cracked phone 0.085 x 0.016 x 0.16. Origin = centre.')
    a.p(it, 'Body', paint(box(0.085, 0.016, 0.16), WHITE), 'g_scrap', bevel=0.004, seg=1)
    a.p(it, 'Screen', paint(box(0.074, 0.002, 0.135, 0, 0.009, 0), lin('#1b2a3a')), 'g_scrap', bevel=0)
    crack = box(0.004, 0.0025, 0.1, 0.01, 0.0105, 0)
    rot(crack, ry=0.6, about=(0.01, 0, 0))
    a.p(it, 'Crack', paint(crack, lin('#c5d3e0')), 'g_scrap', bevel=0)
    a.p(it, 'Lens', paint(cyl(0.011, 0.004, 0.024, -0.009, 0.058, segs=8), lin('#333333')), 'g_scrap', bevel=0)


def sc_sock(a, it='scrap_sock'):
    a.item(it, 0.4, budget=300, use='Striped sock, 0.2 m long. Origin = centre, leg along X.')
    body = merge(bm_sphere(0.035, 12, 6, scale=(0.09 / 0.035, 1.0, 1.0), center=B(0, 0.02, 0)),
                 bm_sphere(0.033, 8, 5, scale=(1.0, 0.058 / 0.033, 1.0), center=B(0.07, -0.03, 0)))
    a.p(it, 'Body', paint(body, WHITE), 'g_scrap', bevel=0)
    a.p(it, 'Stripe', paint(cyl(0.0345, 0.016, -0.07, 0.02, 0, axis='x', segs=10), lin('#d6336c')), 'g_scrap', bevel=0)


def sc_gear(a, it='scrap_gear'):
    a.item(it, 0.4, budget=300, use='Cog, r 0.09 over the teeth, 0.03 thick. Origin = centre, axis Y.')
    parts = [cyl(0.07, 0.03, 0, 0, 0, segs=16)]
    for i in range(10):
        ang = i / 10 * math.tau
        parts.append(rot(box(0.03, 0.024, 0.026, 0.08, 0, 0), ry=-ang))
    a.p(it, 'Body', paint(merge(*parts), WHITE), 'g_scrap', bevel=0)
    a.p(it, 'Hub', paint(cyl(0.02, 0.034, 0, 0, 0, segs=8), lin('#555555')), 'g_scrap', bevel=0)


def sc_crate(a, it='scrap_crate'):
    a.item(it, 0.5, budget=300, use='Wooden crate 0.26 m cube. Origin = centre.')
    a.p(it, 'Body', paint(box(0.26, 0.26, 0.26), WHITE), 'g_scrap', bevel=0)
    slats = merge(*[box(0.272, 0.012, 0.272, 0, y, 0) for y in (-0.08, 0, 0.08)])
    a.p(it, 'Slats', paint(slats, lin('#b3875a')), 'g_scrap', bevel=0)
    posts = merge(*[box(0.02, 0.264, 0.02, sx * 0.125, 0, sz * 0.125) for sx in (-1, 1) for sz in (-1, 1)])
    a.p(it, 'Posts', paint(posts, lin('#e0c8a0')), 'g_scrap', bevel=0)
    a.p(it, 'Label', paint(box(0.06, 0.06, 0.274), lin('#ffd43b')), 'g_scrap', bevel=0)


def build_scrap():
    a = Multi('garage_scrap', ao_res=0)
    for fn in (sc_cap, sc_duck, sc_phone, sc_sock, sc_gear, sc_crate):
        fn(a)
    return a


# ================================================================== driver
def run_qa(a):
    qdir = REPO / '.claude' / 'skills' / 'blender-asset-qa' / 'scripts'
    if not qdir.exists():
        return {'skipped': 'blender-asset-qa script not found'}
    if str(qdir) not in sys.path:
        sys.path.insert(0, str(qdir))
    import qa_check
    bpy.context.view_layer.update()
    res = {}
    for item in a.items:
        names = [o.name for o in a.parts if o.get('item') == item]
        if not names:
            continue
        r = qa_check.run(objects=names, profile='game', eps=0.001, tol=0.003)
        for n in names:
            me = bpy.data.objects[n].data
            if 'UV1' in me.uv_layers:
                me.uv_layers.active = me.uv_layers['UV1']
        r1 = qa_check.run(objects=names, profile='game', eps=0.001, tol=0.003)
        uv1 = {n: m.get('uv_overlap_pct', 0) for n, m in r1['objects'].items() if 'UV1' in bpy.data.objects[n].data.uv_layers}
        bad = {n: v for n, v in uv1.items() if v > 2}
        for n in names:
            me = bpy.data.objects[n].data
            if 'UV0' in me.uv_layers:
                me.uv_layers.active = me.uv_layers['UV0']
        e = list(r['errors']) + ([f'UV1 (AO) overlap: {bad}'] if bad else [])
        w = [x for x in r['warnings'] if 'UV overlap' not in x and 'not resting on ground' not in x]
        res[item] = dict(passed=not e, errors=e, warnings=w[:8], uv1_ao_overlap_pct_max=round(max(uv1.values() or [0]), 2))
    return res


def to_game(v):
    return [round(v.x, 4), round(v.z, 4), round(-v.y, 4)]


def item_bounds(a, item):
    g = a.items[item]
    org = g.matrix_world.translation
    pts = [o.matrix_world @ Vector(c) - org for o in a.parts if o.get('item') == item for c in o.bound_box]
    lo = Vector((min(p.x for p in pts), min(p.y for p in pts), min(p.z for p in pts)))
    hi = Vector((max(p.x for p in pts), max(p.y for p in pts), max(p.z for p in pts)))
    return lo, hi


def review_items(a, path, res=360):
    cams = []
    for item, g in a.items.items():
        lo, hi = item_bounds(a, item)
        org = g.matrix_world.translation
        ctr = org + (lo + hi) / 2
        rad = max((hi - lo).length / 2, 0.15)
        d = Vector(a.info[item].get('cam', (0.55, -1.0, 0.5))).normalized()
        cams.append((ctr + d * rad * 3.0, ctr))
    C.review(a, path, cams=cams, res=res)


BUILDERS = {}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--only', default='')
    ap.add_argument('--retex', action='store_true')
    ap.add_argument('--no-qa', action='store_true')
    ap.add_argument('--review', default='')
    ap.add_argument('--out', default=str(OUT))
    args = ap.parse_args(sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else sys.argv[1:])
    out = C.pathlib.Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    make_textures(force=args.retex)
    C._TEXMETA.clear()
    manifest_path = out / 'manifest.json'
    manifest = json.loads(manifest_path.read_text()) if manifest_path.exists() else {}
    files = manifest.get('files', {})
    for key, fn in BUILDERS.items():
        if args.only and key not in args.only.split(','):
            continue
        a = fn()
        qa_res = a.finalize(out, None if args.no_qa else run_qa)
        name = a.name
        path = out / f'{name}.glb'
        info = a.export(path)
        if args.review:
            review_items(a, os.path.join(args.review, f'{name}.png'))
        j = info['json']
        items = {}
        for item in a.items:
            lo, hi = item_bounds(a, item)
            parts = [o for o in a.parts if o.get('item') == item]
            subs = sorted({o.parent.name for o in parts if o.parent is not a.items[item]})
            e = dict(node=item, triangles=sum(C.tri_count(o.data) for o in parts), parts=[o.name for o in parts], pivots=subs,
                     size_m=[round(hi.x - lo.x, 3), round(hi.z - lo.z, 3), round(hi.y - lo.y, 3)], bounds_min=to_game(lo), bounds_max=to_game(hi),
                     qa=(qa_res or {}).get(item) if isinstance(qa_res, dict) else None)
            e.update(a.info[item])
            e.pop('cam', None)
            items[item] = e
        files[name] = dict(file=f'{name}.glb', bytes=info['bytes'], triangles=sum(v['triangles'] for v in items.values()),
                           materials=[m['name'] for m in j.get('materials', [])], images=len(j.get('images', [])),
                           extensions=j.get('extensionsUsed', []), items=items)
        print(f'{name}: {info["bytes"] / 1024:.0f} KB, {files[name]["triangles"]} tris, {len(items)} items')
    fails = [(f, k, v['qa']['errors']) for f, fv in files.items() for k, v in fv['items'].items() if v.get('qa') and not v['qa'].get('passed', True)]
    over = [(k, v['triangles']) for fv in files.values() for k, v in fv['items'].items() if v['triangles'] > v.get('budget', 2000)]
    manifest = dict(
        generator='tools/blender/build_garage.py (Blender bpy 5.3)',
        coordinate_system='glTF Y-up, metres. Each item is a top-level node under the file root; its translation is only the build layout '
                          '(reset it to 0). Inside an item: origin at the base centre in game axes, unless `use` says otherwise. '
                          'garage_shell items are in WORLD space (translation 0).',
        loader='GLTFLoader with MeshoptDecoder (EXT_meshopt_compression), WebP textures. Baked AO in occlusionTexture on TEXCOORD_1.',
        tint_note='M_g_paint_tint*/M_g_plastic_tint* are white enamel/plastic meant to be recoloured per instance (material.color).',
        total_bytes=sum(v['bytes'] for v in files.values()),
        files=files,
    )
    manifest_path.write_text(json.dumps(manifest, indent=1))
    print('total', manifest['total_bytes'] / 1e6, 'MB')
    assert not fails, f'QA errors: {fails}'
    assert not over, f'items over their triangle budget: {over}'
    assert manifest['total_bytes'] < 6_000_000, 'garage assets exceed the 6 MB budget'


BUILDERS.update(factory=lambda: build_factory())
BUILDERS.update(shell=lambda: build_shell())
BUILDERS.update(props=lambda: build_props())
BUILDERS.update(scrap=lambda: build_scrap())

if __name__ == '__main__':
    main()
