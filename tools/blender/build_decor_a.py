"""Builds the decor_a Junk Mart GLBs into public/assets/decor/ (+ manifest_a.json) with Blender (bpy 5.x).

    python tools/blender/build_decor_a.py [--only gnome,dartboard] [--no-qa] [--review DIR]

Each model mirrors its recipe in src/world/decor/recipes.ts (same footprint, so the recipe's collider still fits) and
is loaded by src/world/assets/decor.ts, which swaps the procedural visual for the GLB. Geometry is authored here in
GAME space (Y-up, origin at the base centre, facing +Z, three.js primitive conventions) and rotated to Blender Z-up
on output. Parts animated by recipe behaviour fx[i] go under an empty `FX<i>` in that pivot's local space; materials
driven by fx[i] (pulse / flicker) carry `FXMAT<i>` in their name. See src/world/assets/decor.ts.
Reuses tools/blender/bl_common.py (Asset, AO bake, materials, meshopt export) and build_assets.py (QA).
"""
import argparse
import json
import math
import os
import sys
from contextlib import contextmanager

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bpy  # noqa: E402,F401
import bmesh  # noqa: E402
import numpy as np  # noqa: E402
from mathutils import Matrix, Vector  # noqa: E402

import bl_common as C  # noqa: E402
import build_assets as BA  # noqa: E402
from bl_common import Asset, bm_lathe, bm_merge, bm_prism, bm_tube, catmull  # noqa: E402

REPO = C.HERE.parent.parent
OUT = REPO / 'public' / 'assets' / 'decor'
GROUP = 'a'
PI = math.pi
H = PI / 2
G2B = Matrix.Rotation(H, 4, 'X')  # game (x, y, z) -> blender (x, -z, y)


# ------------------------------------------------------------------ materials
def lin(hexs):
    h = hexs.lstrip('#')
    if len(h) == 3:
        h = ''.join(c * 2 for c in h)
    c = [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    return tuple(x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4 for x in c)


EXTRA = {}  # spec -> principled overrides applied after finalize (coat, transmission, ...)


def spec(name, **kw):
    extra = {k: kw.pop(k) for k in ('coat', 'coat_rough', 'trans', 'ior', 'alpha') if k in kw}
    C.MATS[name] = kw
    if extra:
        EXTRA[name] = extra
    return name


def key(*a):
    return '_'.join(str(x).lstrip('#').replace('.', '') for x in a)


def plastic(c, rough=0.38, coat=0.35, metal=0.0):
    return spec(key('pl', c, rough, coat, metal), base=lin(c), rough=rough, metal=metal, coat=coat, coat_rough=0.4)


def matte(c, rough=0.85):
    return spec(key('mt', c, rough), base=lin(c), rough=rough)


def rubber(c):
    return spec(key('rb', c), base=lin(c), rough=0.55)


def metal(c, rough=0.35):
    return spec(key('me', c, rough), base=lin(c), rough=rough, metal=1.0)


def chrome():
    return spec('chrome_d', base=lin('#e8eaee'), rough=0.08, metal=1.0)


def gold(rough=0.18):
    return spec(key('gold', rough), base=lin('#f2c14e'), rough=rough, metal=1.0)


def brass():
    return spec('brass_d', base=lin('#c9a24a'), rough=0.3, metal=1.0)


def ceramic(c):
    return spec(key('ce', c), base=lin(c), rough=0.22, coat=0.8, coat_rough=0.15)


def glow(c, strength=1.6, fx=None):
    return spec(key('gl', c, strength) + (f'_FXMAT{fx}' if fx is not None else ''), base=(0.0, 0.0, 0.0), rough=0.4,
                emit=lin(c), emit_strength=strength)


def glass(c='#ffffff'):
    return spec(key('gs', c), base=lin(c), rough=0.04, trans=1.0, ior=1.45)


def water(c='#6fc3ff'):
    return spec(key('wa', c), base=lin(c), rough=0.08, trans=0.85, ior=1.33)


# textured families (small tileable WebP sets derived from the room's baked tiles or generated here)
TEX_RES = 256


def _save(name, col, nrm=None):
    from PIL import Image
    Image.fromarray((np.clip(col, 0, 1) * 255 + 0.5).astype(np.uint8)).save(C.TEXDIR / f'{name}_c.png')
    if nrm is None:
        nrm = np.zeros(col.shape[:2] + (3,), np.float32) + (0.5, 0.5, 1.0)
    Image.fromarray((np.clip(nrm, 0, 1) * 255 + 0.5).astype(np.uint8)).save(C.TEXDIR / f'{name}_n.png')


def _src(name, res=TEX_RES):
    from PIL import Image
    return np.asarray(Image.open(C.TEXDIR / name).convert('RGB').resize((res, res), Image.LANCZOS)).astype(np.float32) / 255


def _pnoise(res, scale, seed, aniso=(1, 1)):
    """Periodic smooth noise in [0, 1] (FFT low-pass of white noise, so it tiles)."""
    rng = np.random.default_rng(seed)
    f = np.fft.fft2(rng.standard_normal((res, res)))
    ky = np.fft.fftfreq(res)[:, None] * aniso[1]
    kx = np.fft.fftfreq(res)[None, :] * aniso[0]
    f *= np.exp(-(kx ** 2 + ky ** 2) * (scale ** 2))
    n = np.real(np.fft.ifft2(f))
    return (n - n.min()) / (np.ptp(n) + 1e-9)


def _h2n(h, strength):
    gx = (np.roll(h, -1, 1) - np.roll(h, 1, 1)) * strength
    gy = (np.roll(h, -1, 0) - np.roll(h, 1, 0)) * strength
    n = np.stack([-gx, gy, np.ones_like(h)], -1)
    n /= np.linalg.norm(n, axis=-1, keepdims=True)
    return n * 0.5 + 0.5


def _srgb(c):
    h = c.lstrip('#')
    return np.array([int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)], np.float32)


def _texmeta(name, rough):
    if not C._TEXMETA and (C.TEXDIR / 'meta.json').exists():
        C._TEXMETA = json.loads((C.TEXDIR / 'meta.json').read_text())
    C._TEXMETA[name] = {'rough': rough, 'rough_std': 0.0}


def wood(c='#8a5a34', rough=0.62):
    name = key('wd', c)
    if not (C.TEXDIR / f'{name}_c.png').exists():
        src = _src('walnut_c.png')
        lum = src.mean(-1, keepdims=True)
        lum = 0.55 + 0.45 * lum / lum.mean()
        _save(name, _srgb(c) * lum, _src('walnut_n.png'))
    _texmeta(name, rough)
    return spec(name, tex=name, tile=0.3, metal=0.0, rough=rough)


def marble(c='#f1efe9'):
    name = key('mb', c)
    if not (C.TEXDIR / f'{name}_c.png').exists():
        res = TEX_RES * 2
        n1 = _pnoise(res, 18, 3)
        n2 = _pnoise(res, 6, 4)
        y = np.linspace(0, 1, res, endpoint=False)
        x = y[None, :] + y[:, None] * 0.0
        vein = np.abs(np.sin((x * 2 + n1 * 3.5 + n2 * 0.6) * PI * 2))
        vein = np.clip(1 - vein ** 0.18, 0, 1) ** 2
        base = _srgb(c) * (0.94 + 0.06 * n2[..., None])
        col = base * (1 - 0.5 * vein[..., None]) + np.array([0.55, 0.55, 0.58]) * 0.5 * vein[..., None]
        _save(name, col, _h2n(n2, 0.6))
    _texmeta(name, 0.25)
    return spec(name, tex=name, tile=0.5, metal=0.0, coat=0.6, coat_rough=0.2)


def stone(c):
    name = key('st', c)
    if not (C.TEXDIR / f'{name}_c.png').exists():
        n = _pnoise(TEX_RES, 4, 7) * 0.6 + _pnoise(TEX_RES, 1.2, 8) * 0.4
        _save(name, _srgb(c) * (0.85 + 0.3 * n[..., None]), _h2n(n, 3.0))
    _texmeta(name, 0.75)
    return spec(name, tex=name, tile=0.15, metal=0.0)


def sand(c='#e6d7b2'):
    name = key('sd', c)
    if not (C.TEXDIR / f'{name}_c.png').exists():
        rng = np.random.default_rng(11)
        g = rng.random((TEX_RES, TEX_RES))
        n = _pnoise(TEX_RES, 3, 12)
        _save(name, _srgb(c) * (0.9 + 0.08 * n[..., None] + 0.06 * g[..., None]), _h2n(g * 0.5 + n, 2.0))
    _texmeta(name, 1.0)
    return spec(name, tex=name, tile=0.06, metal=0.0)


def cardboard(c='#b98a5a'):
    name = key('cb', c)
    if not (C.TEXDIR / f'{name}_c.png').exists():
        n = _pnoise(TEX_RES, 2, 21, aniso=(1, 0.2))
        fib = np.random.default_rng(5).random((TEX_RES, TEX_RES))
        _save(name, _srgb(c) * (0.9 + 0.12 * n[..., None] + 0.05 * fib[..., None]), _h2n(n * 0.5 + fib * 0.2, 1.5))
    _texmeta(name, 0.9)
    return spec(name, tex=name, tile=0.4, metal=0.0)


def fabric(c):
    name = 'fab_n'
    if not (C.TEXDIR / f'{name}_n.png').exists():
        _save(name, np.ones((8, 8, 3), np.float32), _src('fabric_n.png'))
    C.NORMAL_ONLY.add(name)
    return spec(key('fb', c), base=lin(c), rough=0.95, tex=name, tile=0.05)


def terracotta(c):
    name = key('tc', c)
    if not (C.TEXDIR / f'{name}_c.png').exists():
        src = _src('terracotta_c.png')
        lum = src.mean(-1, keepdims=True)
        _save(name, _srgb(c) * (0.7 + 0.3 * lum / lum.mean()), _src('terracotta_n.png'))
    _texmeta(name, 0.8)
    return spec(name, tex=name, tile=0.15, metal=0.0)


def paper(c):
    return spec(key('pa', c), base=lin(c), rough=0.9)


def fur(c):
    name = key('fu', c)
    if not (C.TEXDIR / f'{name}_c.png').exists():
        n = _pnoise(TEX_RES, 1.0, 31, aniso=(0.15, 1))
        _save(name, _srgb(c) * (0.75 + 0.4 * n[..., None]), _h2n(n, 2.5))
    _texmeta(name, 0.92)
    return spec(name, tex=name, tile=0.08, metal=0.0)


# ------------------------------------------------------------------ game-space modelling kit
def _rot(r):
    if not r:
        return Matrix.Identity(4)
    return Matrix.Rotation(r[0], 4, 'X') @ Matrix.Rotation(r[1], 4, 'Y') @ Matrix.Rotation(r[2], 4, 'Z')  # three.js 'XYZ'


def _trs(pos=None, rot=None, scale=None):
    m = Matrix.Translation(Vector(pos or (0, 0, 0))) @ _rot(rot)
    if scale:
        m = m @ Matrix.Diagonal(Vector((*scale, 1)))
    return m


Z2Y = Matrix.Rotation(-H, 4, 'X')  # bmesh primitives are built along Z; three.js ones along Y


def _bevel(bm, w, seg=1, angle=35):
    if w > 0:
        edges = [e for e in bm.edges if len(e.link_faces) == 2 and e.calc_face_angle(0) > math.radians(angle)]
        bmesh.ops.bevel(bm, geom=edges, offset=w, offset_type='OFFSET', segments=seg, profile=0.5, affect='EDGES', clamp_overlap=True)
    return bm


class Builder:
    """Collects bmeshes per node ('' = static, 'FX<i>' = animated pivot) with a material spec each."""

    def __init__(self):
        self.nodes = {'': []}
        self.pivots = {}
        self.node = ''
        self.stack = [Matrix.Identity(4)]

    @contextmanager
    def at(self, pos=None, rot=None):
        self.stack.append(self.stack[-1] @ _trs(pos, rot))
        yield
        self.stack.pop()

    @contextmanager
    def fx(self, name, pos=None, rot=None):
        """Parts of an animated pivot, authored in its local space (pos/rot = the recipe's pivot transform)."""
        prev, prev_stack = self.node, self.stack
        self.pivots[name] = self.stack[-1] @ _trs(pos, rot)
        self.node, self.stack = name, [Matrix.Identity(4)]
        self.nodes.setdefault(name, [])
        yield
        self.node, self.stack = prev, prev_stack

    def add(self, bm, m, mat=None):
        bmesh.ops.transform(bm, matrix=self.stack[-1] @ (mat or Matrix.Identity(4)), verts=bm.verts)
        self.nodes[self.node].append((bm, m))
        return bm

    # three.js-like primitives -------------------------------------------------
    def box(self, w, h, d, m, pos=None, rot=None, r=0.0, bev=None):
        bm = bmesh.new()
        bmesh.ops.create_cube(bm, size=1.0)
        bmesh.ops.scale(bm, vec=(w, h, d), verts=bm.verts)
        lo = min(w, h, d)
        r = r or 0.0
        if r > 0:
            _bevel(bm, min(r, lo / 2 - 1e-4), 2)
        elif bev is None and lo > 0.005:
            _bevel(bm, min(0.0015, lo / 5), 1)
        elif bev:
            _bevel(bm, bev, 1)
        return self.add(bm, m, _trs(pos, rot))

    def cyl(self, rt, rb, h, m, pos=None, rot=None, seg=28, open_=False, bev=None):
        bm = bmesh.new()
        bmesh.ops.create_cone(bm, cap_ends=not open_, segments=seg, radius1=rb, radius2=rt, depth=h)
        if not open_:
            w = bev if bev is not None else (min(0.0015, min(rt, rb) * 0.2, h * 0.2) if min(rt, rb) > 0.004 and h > 0.004 else 0)
            _bevel(bm, w, 1, angle=50)
        return self.add(bm, m, _trs(pos, rot) @ Z2Y)

    def sph(self, r, m, pos=None, scale=None, seg=24):
        bm = bmesh.new()
        bmesh.ops.create_uvsphere(bm, u_segments=seg, v_segments=max(6, round(seg * 0.6)), radius=r)
        return self.add(bm, m, _trs(pos, None, scale) @ Z2Y)

    def cone(self, r, h, m, pos=None, rot=None, seg=28):
        bm = bmesh.new()
        bmesh.ops.create_cone(bm, cap_ends=True, segments=seg, radius1=r, radius2=0.0, depth=h)
        bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-7)
        return self.add(bm, m, _trs(pos, rot) @ Z2Y)

    def torus(self, R, t, m, pos=None, rot=None, arc=2 * PI, tseg=10, rseg=None):
        """three.js TorusGeometry: ring in the XY plane, arc from +X counter-clockwise. Open arcs get capped."""
        rseg = rseg or max(8, round(40 * arc / (2 * PI)))
        bm = bmesh.new()
        closed = arc >= 2 * PI - 1e-6
        n = rseg if closed else rseg + 1
        rings = []
        for i in range(n):
            u = arc * i / rseg
            rings.append([bm.verts.new(((R + t * math.cos(v)) * math.cos(u), (R + t * math.cos(v)) * math.sin(u), t * math.sin(v)))
                          for v in (2 * PI * j / tseg for j in range(tseg))])
        for i in range(rseg):
            a, b = rings[i], rings[(i + 1) % n]
            for j in range(tseg):
                bm.faces.new((a[j], b[j], b[(j + 1) % tseg], a[(j + 1) % tseg]))
        if not closed:
            bm.faces.new(rings[0])
            bm.faces.new(rings[-1][::-1])
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
        return self.add(bm, m, _trs(pos, rot))

    def lathe(self, pts, m, pos=None, seg=40):
        prof = [(max(0.0, r), y) for r, y in pts]
        bm = bm_lathe(prof, seg)
        return self.add(bm, m, _trs(pos) @ Z2Y)

    def capsule(self, r, length, m, pos=None, rot=None, seg=16):
        prof = [(0.0, -length / 2 - r)]
        for k in range(1, 5):
            a = -H + H * k / 4
            prof.append((r * math.cos(a), -length / 2 + r * math.sin(a)))
        for k in range(0, 5):
            a = H * k / 4
            prof.append((r * math.cos(a), length / 2 + r * math.sin(a)))
        prof[-1] = (0.0, length / 2 + r)
        bm = bm_lathe(prof, seg)
        return self.add(bm, m, _trs(pos, rot) @ Z2Y)

    def tube(self, pts, radius, m, per=8, seg=10, radii=None):
        path = catmull(pts, per) if len(pts) > 2 else [Vector(p) for p in pts]
        if radii is not None:
            radii = [radii[0] + (radii[1] - radii[0]) * i / (len(path) - 1) for i in range(len(path))]
        return self.add(bm_tube(path, radius, seg, caps=True, radii=radii), m)

    def slab(self, pts, depth, m, pos=None, rot=None, bevel=0.004):
        """three.js ExtrudeGeometry of a 2D shape (x, y), thickness along Z centred (bevel thickens it like three.js)."""
        area = sum(pts[i][0] * pts[(i + 1) % len(pts)][1] - pts[(i + 1) % len(pts)][0] * pts[i][1] for i in range(len(pts)))
        if area < 0:
            pts = pts[::-1]
        t = depth / 2 + bevel
        bm = bm_prism(pts, -t, t)
        _bevel(bm, min(bevel, t * 0.9), 2, angle=60)
        return self.add(bm, m, _trs(pos, rot))


# ------------------------------------------------------------------ recipes (mirroring recipes.ts)
def googly(b, r, gap, pos):
    with b.at(pos):
        for s in (-1, 1):
            b.sph(r, plastic('#ffffff', 0.2), (s * gap, 0, 0), (1, 1, 0.5), 12)
            b.sph(r * 0.5, plastic('#111111', 0.2), (s * gap + r * 0.15, -r * 0.2, r * 0.3 + 0.0012), (1, 1, 0.4), 10)  # pupil proud of the white


def duck(b, x, z, s, ry=0, color='#ffd21f'):
    y = plastic(color, 0.3)
    with b.at((x, 0, z), (0, ry, 0)):
        b.sph(0.05 * s, y, (0, 0.042 * s, 0), (1.25, 0.85, 1), 12)
        b.sph(0.032 * s, y, (0.04 * s, 0.095 * s, 0), None, 10)
        b.cone(0.012 * s, 0.03 * s, plastic('#ff7a1a'), (0.077 * s, 0.09 * s, 0), (0, 0, -H), 8)
        for k in (-1, 1):
            b.sph(0.005 * s, plastic('#111111', 0.15), (0.066 * s, 0.105 * s, k * 0.016 * s), None, 6)
        b.cone(0.02 * s, 0.03 * s, y, (-0.06 * s, 0.07 * s, 0), (0, 0, 0.9), 8)


def r_rubber_chicken(b, v):
    y, o, r = rubber('#f4d03f'), rubber('#f39c12'), rubber('#e5322d')
    b.capsule(0.032, 0.13, y, (0, 0.034, 0), (0, 0, H), 16)
    b.tube([(0.06, 0.04, 0), (0.1, 0.08, 0), (0.115, 0.13, 0), (0.12, 0.15, 0)], 0.016, y, 6, 12, radii=(0.022, 0.015))
    b.sph(0.025, y, (0.12, 0.15, 0), None, 14)
    b.cone(0.01, 0.035, o, (0.155, 0.148, 0), (0, 0, -H), 10)
    for s in (-1, 1):
        b.sph(0.005, plastic('#111111', 0.15), (0.135, 0.16, s * 0.0205), None, 8)
    b.cone(0.009, 0.022, r, (0.112, 0.18, 0), None, 10)
    b.cone(0.009, 0.02, r, (0.127, 0.1765, 0), None, 10)
    b.sph(0.007, r, (0.143, 0.128, 0), (1, 1.6, 0.6), 10)
    b.tube([(-0.07, 0.04, 0), (-0.105, 0.06, 0), (-0.125, 0.09, 0)], 0.012, y, 6, 10, radii=(0.016, 0.006))
    for s in (-1, 1):
        b.box(0.035, 0.006, 0.022, o, (0.0, 0.003, s * 0.022), None, 0.002)
        b.cyl(0.004, 0.004, 0.012, o, (0.0, 0.009, s * 0.022), None, 8)


def r_bobblehead(b, v):
    b.cyl(0.045, 0.05, 0.02, wood('#3b2618', 0.4), (0, 0.01, 0), None, 24)
    b.box(0.06, 0.07, 0.035, plastic('#1f2a44'), (0, 0.055, 0), None, 0.012)
    b.box(0.03, 0.02, 0.002, plastic('#ffffff'), (0, 0.082, 0.018), None, 0, 0)
    b.box(0.012, 0.045, 0.002, plastic('#c0392b'), (0, 0.06, 0.0195), None, 0, 0)
    with b.fx('FX0', (0, 0.092, 0)):
        b.cyl(0.006, 0.006, 0.022, metal('#999999'), (0, 0.009, 0), None, 10)
        b.sph(0.038, plastic('#f1c27d'), (0, 0.04, 0), None, 20)
        b.sph(0.04, plastic('#3a2a1a', 0.6, 0.1), (0, 0.054, -0.006), (1, 0.75, 1), 18)
        googly(b, 0.008, 0.014, (0, 0.045, 0.034))
        b.torus(0.012, 0.003, plastic('#7a2a1a'), (0, 0.026, 0.034), (0, 0, PI), PI, 6, 12)


def r_desk_cactus(b, v):
    r, h = 0.04, 0.06
    b.lathe([(0, 0), (r * 0.72, 0), (r * 0.8, 0.02), (r, h * 0.92), (r * 1.07, h * 0.93), (r * 1.07, h), (r * 0.92, h), (r * 0.9, h * 0.94), (0, h * 0.94)],
            terracotta('#c96b4a'), None, 32)
    b.cyl(r * 0.9, r * 0.9, 0.006, matte('#3b2a1e', 1.0), (0, h * 0.94 + 0.001, 0), None, 24)
    green = spec('cactus_green', base=lin('#3c8d4a'), rough=0.6)
    # ribbed body (lathe with 8 ribs pushed out)
    prof = [(0, -0.059)] + [(0.024, y) for y in np.linspace(-0.035, 0.035, 6)] + [(0.024 * math.cos(a), 0.035 + 0.024 * math.sin(a)) for a in np.linspace(0, H, 5)[1:-1]] + [(0, 0.059)]
    body = bm_lathe(prof, 24)
    for vv in body.verts:
        ang = math.atan2(vv.co.y, vv.co.x)
        vv.co.x *= 1 + 0.12 * math.cos(ang * 8)
        vv.co.y *= 1 + 0.12 * math.cos(ang * 8)
    b.add(body, green, _trs((0, 0.11, 0)) @ Z2Y)
    b.capsule(0.012, 0.025, green, (0.03, 0.12, 0), (0, 0, -0.9), 12)
    b.capsule(0.011, 0.02, green, (-0.028, 0.1, 0), (0, 0, 0.9), 12)
    b.sph(0.011, plastic('#ff6fa8'), (0, 0.168, 0), (1, 0.8, 1), 14)
    spine = matte('#f6f1d5', 0.6)
    for i in range(14):
        a = i * 2.4
        b.cone(0.0015, 0.008, spine, (math.cos(a) * 0.027, 0.085 + (i % 5) * 0.012, math.sin(a) * 0.027), (math.sin(a) * H, 0, -math.cos(a) * H), 4)


def r_ball_pendulum(b, v):
    b.box(0.18, 0.016, 0.1, wood('#2c1d12', 0.35), (0, 0.008, 0), None, 0.004)
    c = chrome()
    for z in (-0.035, 0.035):
        for x in (-0.08, 0.08):
            b.cyl(0.003, 0.003, 0.136, c, (x, 0.081, z), None, 10)
            b.sph(0.0042, c, (x, 0.149, z), None, 10)
        b.cyl(0.003, 0.003, 0.16, c, (0, 0.149, z), (0, 0, H), 10)
    def pend(b):
        for z in (-0.035, 0.035):
            b.tube([(0, 0.0, z * 0.94), (0, -0.081, 0)], 0.0007, c, 1, 4)
        b.sph(0.01, c, (0, -0.09, 0), None, 14)
    for i in range(5):
        x = -0.04 + i * 0.02
        if i in (0, 4):
            with b.fx(f'FX{0 if i == 0 else 1}', (x, 0.146, 0)):
                pend(b)
        else:
            with b.at((x, 0.146, 0)):
                pend(b)


def r_stress_brain(b, v):
    pink, fold = rubber('#f29bb0'), rubber('#e07f98')
    # one lumpy ellipsoid: gyri as a displacement instead of stacked tori
    bm = bmesh.new()
    bmesh.ops.create_icosphere(bm, subdivisions=4, radius=0.045)
    for vv in bm.verts:
        p = vv.co.normalized()
        d = 0.5 + 0.5 * math.sin(p.x * 26 + math.sin(p.y * 9) * 2.2) * math.sin(p.z * 22 + math.cos(p.x * 7) * 2)
        cleft = math.exp(-(p.x / 0.08) ** 2) * (0.35 if p.y > -0.2 else 0.0)
        vv.co = p * 0.045 * (1 + 0.06 * d - cleft * 0.25)
    for f in bm.faces:
        c = f.calc_center_median().normalized()
        f.material_index = 1 if (0.5 + 0.5 * math.sin(c.x * 26 + math.sin(c.y * 9) * 2.2) * math.sin(c.z * 22 + math.cos(c.x * 7) * 2)) < 0.35 else 0
    b.add(bm, (pink, fold), _trs((0, 0.0405, 0), None, (1.15, 0.9, 1)))


def r_desk_spinner(b, v):
    b.cyl(0.04, 0.045, 0.012, metal('#2b2b30', 0.25), (0, 0.006, 0), None, 36)
    b.cyl(0.004, 0.004, 0.05, chrome(), (0, 0.035, 0), None, 10)
    with b.fx('FX0', (0, 0.06, 0)):
        c = plastic('#e8443a')
        for i in range(3):
            a = i / 3 * PI * 2
            b.box(0.05, 0.008, 0.012, c, (math.cos(a) * 0.025, 0, math.sin(a) * 0.025), (0, -a, 0), 0.003)
            b.cyl(0.012, 0.012, 0.012, chrome(), (math.cos(a) * 0.05, 0, math.sin(a) * 0.05), None, 20)
        b.cyl(0.01, 0.01, 0.014, gold(), None, None, 20)


def r_zen_garden(b, v):
    w = wood('#6b4a2e', 0.5)
    b.box(0.24, 0.01, 0.16, w, (0, 0.005, 0))
    for (ww, d, x, z) in ((0.24, 0.012, 0, 0.074), (0.24, 0.012, 0, -0.074), (0.012, 0.14, 0.114, 0), (0.012, 0.14, -0.114, 0)):
        b.box(ww, 0.03, d, w, (x, 0.02 + 0.005, z), None, 0.002)
    # raked sand: one grid with ripples around the big rock
    sd = sand()
    nx, nz = 18, 12
    bm = bmesh.new()
    grid = [[bm.verts.new((-0.1075 + 0.215 * i / nx, 0, -0.0675 + 0.135 * j / nz)) for i in range(nx + 1)] for j in range(nz + 1)]
    for j in range(nz):
        for i in range(nx):
            bm.faces.new((grid[j][i], grid[j + 1][i], grid[j + 1][i + 1], grid[j][i + 1]))
    for vv in bm.verts:
        x, z = vv.co.x, vv.co.z
        vv.co.y = 0.022 + 0.0015 * math.sin(x * 40) * math.cos(z * 30)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    for f in bm.faces:
        if f.normal.y < 0:
            f.normal_flip()
    b.add(bm, sd)
    for i in range(3):  # rake circles around the big rock
        b.torus(0.03 + i * 0.01, 0.0016, sd, (0.05, 0.0225, 0.01), (H, 0, 0), 2 * PI, 4, 24)
    b.sph(0.022, stone('#6e6a66'), (0.05, 0.026, 0.01), (1, 0.6, 0.85), 12)
    b.sph(0.016, stone('#8a857f'), (-0.06, 0.024, -0.03), (1.2, 0.55, 1), 12)
    b.sph(0.01, stone('#55524f'), (-0.03, 0.023, 0.035), (1, 0.6, 1), 10)
    # little rake resting on the rim
    with b.at((-0.04, 0.03, 0.05), (0, 0.4, 0)):
        b.cyl(0.002, 0.002, 0.12, w, None, (0, 0, H), 8)
    b.box(0.004, 0.006, 0.04, w, (-0.095, 0.026, 0.074), (0, 0.4, 0))


def r_fortune_ball(b, v):
    b.torus(0.026, 0.008, wood('#2a1a10', 0.4), (0, 0.008, 0), (H, 0, 0), 2 * PI, 12, 32)
    b.sph(0.04, plastic('#0d0d10', 0.08, 1.0), (0, 0.047, 0), None, 26)
    with b.at((0, 0.06, 0.034), (1.2, 0, 0)):
        b.cyl(0.0175, 0.0175, 0.004, plastic('#f4f4f4', 0.2), (0, 0.0, 0), None, 24)
        b.cone(0.009, 0.006, glow('#3b6bff', 0.8), (0, 0.003, 0), (0, 0, 0), 3)


def r_duck_squad(b, v):
    duck(b, 0.06, 0, 1)
    duck(b, 0.0, -0.05, 0.8)
    duck(b, 0.0, 0.05, 0.8)
    duck(b, -0.06, -0.09, 0.7, 0, '#ff6fa8')
    duck(b, -0.06, 0.09, 0.7, 0, '#6fd3ff')


def r_dipping_bird(b, v):
    b.box(0.09, 0.01, 0.07, wood('#7b5233'), (0, 0.005, 0), None, 0.003)
    br = brass()
    for x in (-0.03, 0.03):
        b.cyl(0.003, 0.004, 0.1, br, (x, 0.055, 0), None, 10)
        b.sph(0.0045, br, (x, 0.1, 0), None, 10)
    b.lathe([(0, 0.0), (0.022, 0.0), (0.025, 0.004), (0.025, 0.045), (0.023, 0.045), (0.022, 0.004), (0, 0.004)], glass('#d8f4ff'), (0, 0.0095, 0.045), 28)
    b.cyl(0.021, 0.021, 0.028, water('#8fd6ff'), (0, 0.028, 0.045), None, 24)
    with b.fx('FX0', (0, 0.1, 0)):
        b.cyl(0.004, 0.004, 0.065, metal('#888888'), None, (H, 0, 0), 10)
        b.cyl(0.005, 0.005, 0.11, glass(), None, None, 12)
        b.sph(0.018, spec('bird_belly', base=lin('#e8303a'), rough=0.25, emit=lin('#e8303a'), emit_strength=0.25), (0, -0.055, 0), None, 14)
        b.sph(0.016, plastic('#e8303a'), (0, 0.06, 0), None, 14)
        b.cone(0.005, 0.03, plastic('#222222'), (0, 0.058, 0.026), (H, 0, 0), 10)
        b.cyl(0.014, 0.014, 0.022, plastic('#111111'), (0, 0.084, 0), None, 20)
        b.cyl(0.022, 0.022, 0.003, plastic('#111111'), (0, 0.0735, 0), None, 24)


def r_neon_open(b, v):
    b.box(0.62, 0.28, 0.015, plastic('#15151a', 0.2), (0, 0.14, 0.0075), None, 0.006)
    # clear acrylic standoffs + a hanging chain hint
    for x in (-0.27, 0.27):
        for y in (0.04, 0.24):
            b.cyl(0.006, 0.006, 0.016, chrome(), (x, y, 0.022), (H, 0, 0), 10)
    blue = glow('#3dd8ff', 2.0, fx=1)
    w, h = 0.56, 0.22
    pts = [(-w / 2, 0.03), (w / 2, 0.03), (w / 2, 0.03 + h), (-w / 2, 0.03 + h)]
    loop = []
    rr = 0.012
    for i, (x, y) in enumerate(pts):  # rounded-corner rectangle as one tube
        cx = x + (rr if x < 0 else -rr)
        cy = y + (rr if y < 0.1 else -rr)
        a0 = {0: PI, 1: 1.5 * PI, 2: 0.0, 3: H}[i]
        for k in range(5):
            a = a0 + H * k / 4
            loop.append((cx + rr * math.cos(a), cy + rr * math.sin(a), 0.03))
    loop.append(loop[0])
    b.add(bm_tube([Vector(p) for p in loop], 0.005, 8, caps=True), blue)


def r_singing_bass(b, v):
    b.box(0.38, 0.2, 0.02, wood('#5a3920', 0.45), (0, 0.1, 0.01), None, 0.008)
    b.box(0.1, 0.03, 0.004, gold(), (0, 0.03, 0.022))
    body = plastic('#5d7a3a', 0.35)
    b.sph(0.06, body, (0, 0.11, 0.05), (2, 0.9, 0.45), 22)
    b.sph(0.05, plastic('#d8d6a8'), (0.0, 0.092, 0.058), (1.9, 0.55, 0.38), 18)
    b.sph(0.011, plastic('#ffffff', 0.2), (0.08, 0.125, 0.068), None, 12)
    b.sph(0.005, plastic('#111111'), (0.083, 0.124, 0.078), None, 8)
    b.slab([(-0.03, 0), (0.03, 0), (0, 0.035)], 0.004, body, (0, 0.15, 0.05), None, 0.003)
    b.slab([(0, 0), (-0.03, -0.025), (0.0, -0.03)], 0.004, body, (0.03, 0.08, 0.05), None, 0.003)
    with b.fx('FX0_mouth', (0.115, 0.105, 0.05)):
        b.sph(0.022, plastic('#3a1a1a'), (0, -0.005, 0), (0.8, 0.5, 0.8), 16)
    with b.fx('FX0', (-0.115, 0.11, 0.05)):
        b.slab([(0.005, 0), (-0.06, 0.04), (-0.05, 0), (-0.06, -0.04)], 0.008, body, None, None, 0.003)


def r_backwards_clock(b, v):
    b.cyl(0.15, 0.15, 0.03, plastic('#f6f3ec'), (0, 0.15, 0.015), (H, 0, 0), 48)
    b.torus(0.15, 0.012, metal('#2c2c2c', 0.3), (0, 0.15, 0.025), None, 2 * PI, 8, 48)
    mark = matte('#222222')
    for i in range(12):
        a = i / 12 * PI * 2
        b.box(0.008, 0.025 if i % 3 == 0 else 0.012, 0.003, mark, (math.sin(a) * 0.12, 0.15 + math.cos(a) * 0.12, 0.0315), (0, 0, -a), None, 0)
    b.cyl(0.008, 0.008, 0.0115, metal("#333333"), (0, 0.15, 0.03475), (H, 0, 0), 16)
    with b.fx('FX2', (0, 0.15, 0.034)):
        b.box(0.01, 0.07, 0.0016, mark, (0, 0.03, -0.0005), None, 0, 0)
    with b.fx('FX1', (0, 0.15, 0.037)):
        b.box(0.006, 0.105, 0.0016, mark, (0, 0.045, -0.0015), None, 0, 0)
    with b.fx('FX0', (0, 0.15, 0.04)):
        b.box(0.003, 0.12, 0.0016, plastic('#dd3333'), (0, 0.04, -0.0025), None, 0, 0)


def r_dartboard(b, v):
    rings = [(0.2, '#1b1b1b'), (0.17, '#c33a2c'), (0.16, '#efe2c4'), (0.105, '#2f8a3b'), (0.095, '#1b1b1b'), (0.025, '#2f8a3b'), (0.012, '#c33a2c')]
    specs = [matte(c, 0.9) for _, c in rings]
    seg = 40
    # sisal face: one disc whose rings and alternating sectors are material regions
    bm = bmesh.new()
    radii = [r for r, _ in rings][::-1]  # inner -> outer
    z_face = 0.036
    centre = bm.verts.new((0, 0, z_face))
    prev = None
    ring_verts = []
    for k, r in enumerate(radii):
        ring = [bm.verts.new((r * math.cos(a), r * math.sin(a), z_face)) for a in (2 * PI * i / seg for i in range(seg))]
        ring_verts.append(ring)
        ci = len(rings) - 1 - k
        for i in range(seg):
            j = (i + 1) % seg
            if prev is None:
                f = bm.faces.new((centre, ring[i], ring[j]))
            else:
                f = bm.faces.new((prev[i], ring[i], ring[j], prev[j]))
            idx = ci
            if ci in (2, 4) and (i // 2) % 2 == 1:  # alternating cream/black sectors
                idx = 4 if ci == 2 else 2
            if ci in (1, 3) and (i // 2) % 2 == 1:  # alternating red/green doubles & trebles
                idx = 3 if ci == 1 else 1
            f.material_index = idx
        prev = ring
    # rim + back
    outer = ring_verts[-1]
    back = [bm.verts.new((v_.co.x, v_.co.y, 0.0)) for v_ in outer]
    for i in range(seg):
        j = (i + 1) % seg
        f = bm.faces.new((outer[i], back[i], back[j], outer[j]))
        f.material_index = 0
    fb = bm.faces.new(back[::-1])
    fb.material_index = 0
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    b.add(bm, tuple(specs), _trs((0, 0.2, 0)))
    wire = metal('#cccccc', 0.3)
    for i in range(10):
        b.box(0.0016, 0.32, 0.0016, wire, (0, 0.2, z_face + 0.0008), (0, 0, i / 10 * PI), None, 0)
    for r in (0.17, 0.16, 0.105, 0.095):
        b.torus(r, 0.0009, wire, (0, 0.2, z_face), None, 2 * PI, 4, seg)
    # a dart stuck in it
    with b.at((0.04, 0.23, z_face), (H, 0, 0)):
        b.cyl(0.0015, 0.0004, 0.012, metal('#888888'), (0, 0.003, 0), None, 8)
        b.cyl(0.004, 0.0035, 0.04, metal('#9a9a9a', 0.25), (0, 0.029, 0), None, 12)
        b.cyl(0.002, 0.002, 0.03, plastic('#222222'), (0, 0.064, 0), None, 8)
        for k in range(3):
            with b.at((0, 0.072, 0), (0, k * 2 * PI / 3 + 0.3, 0)):
                b.slab([(0.0018, -0.012), (0.012, -0.004), (0.012, 0.012), (0.0018, 0.012)], 0.0008, plastic('#2f7bff'), None, None, 0.0004)


def frame(b, w, h, wd, inner, y=None):
    y = h / 2 if y is None else y
    b.box(w, h, 0.025, wd, (0, y, 0.0125), None, 0.004)
    b.box(w - 0.04, h - 0.04, 0.004, inner, (0, y, 0.026))


def r_platinum_disc(b, v):
    frame(b, 0.34, 0.42, plastic('#111111', 0.2), matte('#f4f1ea'))
    plat = metal('#e5e4e2', 0.12)
    with b.at((0, 0.24, 0.028), (H, 0, 0)):
        b.lathe([(0.0, -0.002), (0.11, -0.002), (0.11, 0.002), (0.105, 0.0024), (0.09, 0.0021), (0.075, 0.0024), (0.06, 0.0021), (0.045, 0.0024), (0.036, 0.0024), (0, 0.0024)], plat, None, 64)
        b.cyl(0.035, 0.035, 0.0012, matte('#b2263a'), (0, 0.003, 0), None, 40, bev=0)
        b.cyl(0.004, 0.004, 0.0016, matte('#111111'), (0, 0.0042, 0), None, 12, bev=0)
    b.box(0.14, 0.03, 0.003, metal('#d7d7d7', 0.2), (0, 0.07, 0.0295))


def r_mounted_sock(b, v):
    b.slab([(-0.12, 0), (0.12, 0), (0.13, 0.2), (0, 0.28), (-0.13, 0.2)], 0.02, wood('#5a3920', 0.4), (0, 0, 0.01), None, 0.004)
    b.box(0.08, 0.02, 0.004, gold(), (0, 0.04, 0.0255))
    sock = fabric('#d9473b')
    b.tube([(0, 0.215, 0.05), (0, 0.13, 0.05), (0.01, 0.095, 0.05), (0.04, 0.09, 0.05), (0.075, 0.09, 0.05)], 0.03, sock, 6, 18, radii=(0.03, 0.028))
    b.cyl(0.033, 0.033, 0.03, fabric('#f2f2f2'), (0, 0.23, 0.05), None, 20)
    b.sph(0.03, fabric('#f2f2f2'), (0.078, 0.09, 0.05), None, 18)
    b.sph(0.022, fabric('#f2f2f2'), (0.0, 0.12, 0.05), (1, 1.2, 1.2), 14)


def r_first_dollar(b, v):
    frame(b, 0.26, 0.18, wood('#3a2416', 0.35), matte('#f3ead2'))
    b.box(0.17, 0.075, 0.0016, paper('#86b37e'), (0, 0.095, 0.0288), None, 0, 0)
    b.cyl(0.022, 0.022, 0.0012, paper('#5e8a57'), (0, 0.095, 0.0306), (H, 0, 0), 24, bev=0)
    b.box(0.06, 0.012, 0.003, gold(), (0, 0.035, 0.0295))


def r_pennant(b, v):
    c = ['#1f4fa8', '#b8262f'][v % 2]
    b.cyl(0.005, 0.005, 0.12, wood('#a07d55'), (-0.2, 0.06, 0.006), None, 10)
    b.slab([(-0.196, 0.0), (0.22, 0.04), (-0.196, 0.11)], 0.004, fabric(c), (0, 0.01, 0.006), None, 0.0015)
    b.slab([(-0.17, 0.035), (0.05, 0.05), (-0.17, 0.075)], 0.0008, fabric('#ffffff'), (0, 0.01, 0.0102), None, 0.0003)


def r_moose_head(b, v):
    b.slab([(-0.14, 0), (0.14, 0), (0.16, 0.22), (0, 0.32), (-0.16, 0.22)], 0.025, wood('#4a2f1b', 0.4), (0, 0, 0.0125), None, 0.004)
    f = fur('#6b4528')
    b.sph(0.08, f, (0, 0.17, 0.08), (0.9, 1, 1.1), 24)
    b.capsule(0.05, 0.1, f, (0, 0.13, 0.17), (1.25, 0, 0), 20)
    b.sph(0.055, fur('#4d311d'), (0, 0.095, 0.24), (1, 0.85, 1.1), 20)
    for s in (-1, 1):
        b.sph(0.01, plastic('#111111', 0.1, 0.8), (s * 0.046, 0.2, 0.148), None, 12)
        b.sph(0.0065, matte('#2a1a10'), (s * 0.02, 0.09, 0.288), None, 8)
        b.cone(0.02, 0.06, f, (s * 0.07, 0.235, 0.075), (0, 0, -s * 1.1), 12)
        antler = matte('#d9c8a2', 0.7)
        with b.at((s * 0.07, 0.26, 0.06), (0, 0, -s * 0.5)):
            b.cyl(0.01, 0.012, 0.08, antler, (0, 0.04, 0), None, 12)
            b.slab([(-0.02, 0), (0.12, 0.02), (0.14, 0.09), (0.1, 0.06), (0.08, 0.11), (0.05, 0.06), (0.02, 0.1), (-0.01, 0.05)], 0.012, antler,
                   (0, 0.07, 0), (0, 0 if s > 0 else PI, 0), 0.004)


def r_fake_window(b, v):
    fr = plastic('#f5f2ea')
    w = 0.5
    t = 0.03
    for (bw, bh, x, y) in ((w, t - 0.0015, 0, 0.25 - w / 2 + t / 2 + 0.00075), (w, t, 0, 0.25 + w / 2 - t / 2), (t - 0.002, w - 2 * t + 0.006, -w / 2 + t / 2 + 0.001, 0.25), (t - 0.002, w - 2 * t + 0.006, w / 2 - t / 2 - 0.001, 0.25)):
        b.box(bw, bh, 0.02 if bw == w else 0.017, fr, (x, y, 0.01), None, 0.004)  # stiles tuck inside the rails
    b.box(w - 2 * t + 0.004, w - 2 * t + 0.004, 0.006, matte('#1c2030'), (0, 0.25, 0.003), None, 0, 0)
    b.box(0.02, 0.44, 0.02, fr, (0, 0.25, 0.028), None, 0.003)
    b.box(0.44, 0.02, 0.02, fr, (0, 0.25, 0.028), None, 0.003)
    b.box(0.56, 0.025, 0.07, fr, (0, 0.0125, 0.038), None, 0.005)
    # little curtain rod with folded curtains at the sides
    b.cyl(0.005, 0.005, 0.56, metal('#b8b8b8', 0.3), (0, 0.49, 0.045), (0, 0, H), 10)
    for s in (-1, 1):
        b.sph(0.009, metal('#b8b8b8', 0.3), (s * 0.285, 0.49, 0.045), None, 10)
        n = 12
        front = [(0.2 + 0.06 * i / n, 0.04 + 0.006 * math.sin(i * PI * 0.75)) for i in range(n + 1)]
        outline = front + [(x, zz - 0.003) for x, zz in front[::-1]]
        outline = [(s * x, -zz) for x, zz in outline]  # (x, -z) outline, extruded along Z, then turned so Z becomes Y
        if s < 0:
            outline = outline[::-1]
        b.add(bm_prism(outline, 0.045, 0.485), fabric('#c9a26b'), Z2Y)


def r_traffic_cone(b, v):
    blk = rubber('#1d1d1d')
    b.box(0.3, 0.025, 0.3, blk, (0, 0.0125, 0), None, 0.02)
    org = plastic('#ff6a13', 0.45, 0.2)
    refl = spec('cone_reflective', base=lin('#f6f6f6'), rough=0.15, metal=0.2)
    # one lathe with the reflective bands as material rings (no z-fighting sleeves)
    prof = [(0.0, 0.025), (0.13, 0.025), (0.11, 0.1), (0.0935, 0.18), (0.077, 0.24), (0.0645, 0.31), (0.052, 0.35), (0.035, 0.44), (0.012, 0.45), (0, 0.452)]
    bm = bm_lathe([(r, y) for r, y in prof], 40)
    bmesh.ops.transform(bm, matrix=Z2Y, verts=bm.verts)
    for f in bm.faces:
        y = f.calc_center_median().y
        f.material_index = 1 if (0.18 < y < 0.24) or (0.31 < y < 0.35) else 0
    b.add(bm, (org, refl))


def r_giant_pencil(b, v):
    L, r = 0.9, 0.045
    with b.at((0, r, 0), (0, 0, H)):
        b.cyl(r, r, L, plastic('#f6c90e', 0.4), None, None, 6, bev=0.002)
        b.cone(r, 0.13, wood('#e4c08b', 0.7), (0, -L / 2 - 0.065, 0), (PI, 0, 0), 6)
        b.cone(r * 0.32, 0.04, metal('#2a2a2a', 0.5), (0, -L / 2 - 0.11, 0), (PI, 0, 0), 12)
        b.cyl(r * 1.04, r * 1.04, 0.05, metal('#bfbfbf', 0.3), (0, L / 2 + 0.025, 0), None, 24)
        for k in (-1, 1):
            b.torus(r * 1.05, 0.002, metal('#bfbfbf', 0.3), (0, L / 2 + 0.025 + k * 0.014, 0), (H, 0, 0), 2 * PI, 6, 24)
        b.cyl(r * 0.98, r, 0.06, rubber('#f08a9a'), (0, L / 2 + 0.08, 0), None, 24, bev=0.006)


def r_bowling_pin(b, v):
    prof = [(0, 0), (0.03, 0), (0.058, 0.04), (0.062, 0.1), (0.045, 0.18), (0.024, 0.24), (0.026, 0.28), (0.034, 0.32), (0.028, 0.36), (0.012, 0.377), (0.0, 0.38)]
    pts = catmull(list((r, y, 0) for r, y in prof), 3)
    bm = bm_lathe([(p.x, p.y) for p in pts], 28)
    bmesh.ops.transform(bm, matrix=Z2Y, verts=bm.verts)
    for f in bm.faces:
        y = f.calc_center_median().y
        f.material_index = 1 if (0.239 < y < 0.251) or (0.261 < y < 0.269) else 0
    b.add(bm, (ceramic('#fbfbf7'), plastic('#d32a2a')))


def r_beanbag_shark(b, v):
    grey = fabric('#6f8798')
    b.sph(0.2, grey, (0, 0.16, 0), (2, 0.8, 1), 32)
    b.sph(0.17, fabric('#eef1f3'), (0.03, 0.11, 0), (2, 0.55, 0.92), 28)
    b.slab([(-0.08, 0), (0.08, 0), (-0.03, 0.15)], 0.04, grey, (0, 0.27, 0), None, 0.012)
    b.slab([(0.02, 0), (-0.16, 0.14), (-0.1, 0), (-0.16, -0.1)], 0.04, grey, (-0.38, 0.17, 0), None, 0.012)
    for s in (-1, 1):
        b.slab([(0.02, 0), (-0.1, -0.03), (-0.06, 0.03)], 0.02, grey, (0.1, 0.1, s * 0.15), (0, 0, -0.3), 0.008)
        b.sph(0.014, plastic('#111111', 0.1, 0.8), (0.3, 0.2, s * 0.088), None, 12)
    for i in range(7):
        z = -0.06 + i * 0.02
        y = 0.13
        xs = 0.4 * math.sqrt(max(0.0, 1 - ((y - 0.16) / 0.16) ** 2 - (z / 0.2) ** 2))
        b.cone(0.008, 0.018, fabric('#ffffff'), (xs - 0.006, y - 0.006, z), (PI, 0, 0), 6)
    b.torus(0.065, 0.008, fabric('#c24b5a'), (0.33, 0.135, 0), (H, -0.15, H), PI, 8, 16)


def r_pool_flamingo(b, v):
    pink = plastic('#ff7fae', 0.25, 0.8)
    b.torus(0.22, 0.08, pink, (0, 0.08, 0), (H, 0, 0), 2 * PI, 20, 48)
    b.tube([(0.0, 0.14, -0.2), (0.0, 0.35, -0.24), (0.0, 0.5, -0.17), (0, 0.48, -0.08)], 0.035, pink, 8, 14, radii=(0.045, 0.03))
    b.sph(0.06, pink, (0, 0.5, -0.12), None, 24)
    b.cone(0.025, 0.08, plastic('#2a2a2a'), (0, 0.47, -0.05), (H + 0.5, 0, 0), 14)
    with b.at((0, 0.52, -0.072)):
        for s in (-1, 1):
            b.sph(0.012, plastic('#ffffff', 0.2), (s * 0.03, 0, 0), (1, 1, 0.5), 14)
            b.sph(0.006, plastic('#111111', 0.2), (s * 0.03 + 0.002, -0.002, 0.0058), (1, 1, 0.4), 10)
    b.slab([(0, 0), (0.12, 0.05), (0.02, 0.1)], 0.03, pink, (0, 0.12, 0.2), (0, -H, 0), 0.01)


def r_cardboard_me(b, v):
    card = cardboard('#b98a5a')
    pts = [(-0.18, 0), (0.18, 0), (0.17, 0.78), (0.25, 1.0), (0.22, 1.18), (0.09, 1.25), (0.11, 1.42), (0, 1.5), (-0.11, 1.42), (-0.09, 1.25), (-0.22, 1.18), (-0.25, 1.0), (-0.17, 0.78)]
    b.slab(pts, 0.008, card, None, None, 0.0)
    l1, l2 = 0.0052, 0.0068  # printed layers, 1.6 mm apart
    b.slab([(-0.16, 0.02), (0.16, 0.02), (0.15, 0.775), (-0.15, 0.775)], 0.0006, paper('#3a5a8c'), (0, 0, l1), None, 0)
    b.slab([(-0.2, 0.78), (0.2, 0.78), (0.22, 1.18), (0.08, 1.24), (-0.08, 1.24), (-0.22, 1.18)], 0.0006, paper('#e8833a'), (0, 0, l1), None, 0)
    b.cyl(0.09, 0.09, 0.0006, paper('#f1c27d'), (0, 1.36, l2), (H, 0, 0), 32, bev=0)
    b.slab([(-0.1, 1.38), (-0.05, 1.38), (0.0, 1.38), (0.05, 1.38), (0.1, 1.38), (0.08, 1.47), (-0.08, 1.47)], 0.0006, paper("#3a2414"), (0, 0, l2 + 0.0012), None, 0)
    b.torus(0.035, 0.004, paper('#5a2a1a'), (0, 1.33, l2), (0, 0, PI), PI, 6, 12)
    for s in (-1, 1):
        b.cyl(0.008, 0.008, 0.0006, paper('#111111'), (s * 0.03, 1.366, l2 + 0.0016), (H, 0, 0), 12, bev=0)
    b.slab([(0, 0), (0.32, 0), (0, 0.7)], 0.008, card, (0, 0, -0.004), (0, H, 0), 0)


def r_boom_box(b, v):
    b.box(0.48, 0.19, 0.12, plastic('#c9ccd1', 0.3, 0.35, 0.5), (0, 0.095, 0), None, 0.02)
    b.box(0.48, 0.05, 0.12, plastic('#26272b'), (0, 0.215, 0), None, 0.015)
    b.tube([(-0.18, 0.235, 0), (-0.17, 0.31, 0), (0.17, 0.31, 0), (0.18, 0.235, 0)], 0.01, chrome(), 12, 10)
    for x in (-0.15, 0.15):
        b.torus(0.075, 0.008, chrome(), (x, 0.11, 0.062), None, 2 * PI, 8, 40)
        b.cyl(0.07, 0.07, 0.006, matte('#151515', 0.9), (x, 0.11, 0.0595), (H, 0, 0), 40, bev=0)
    for i, x in enumerate((-0.15, 0.15)):
        with b.fx(f'FX{i}', (x, 0.11, 0.058)):
            with b.at(None, (H, 0, 0)):
                b.lathe([(0, 0.0048), (0.066, 0.0048), (0.066, 0.0115), (0.062, 0.0125), (0.02, 0.0062), (0, 0.0062)], rubber('#1a1a1a'), None, 32)
            b.sph(0.02, rubber('#333333'), (0, 0, 0.0062), (1, 1, 0.45), 16)
    b.box(0.1, 0.06, 0.006, plastic('#1a1a1a', 0.1), (0, 0.12, 0.062))
    b.box(0.05, 0.025, 0.003, glass('#ccdfff'), (0, 0.12, 0.0665), None, 0, 0)
    b.sph(0.006, glow('#ff3030', 2.0), (-0.02, 0.18, 0.06), None, 10)
    b.sph(0.006, glow('#30ff60', 2.0), (0.0, 0.18, 0.06), None, 10)
    for i in range(6):
        b.box(0.016, 0.012, 0.01, plastic('#777777'), (-0.1 + i * 0.04, 0.245, 0.035), None, 0.002)


def r_hamster_wheel(b, v):
    base = plastic('#3aa0d8')
    b.box(0.26, 0.02, 0.18, base, (0, 0.01, 0), None, 0.008)
    for x in (-0.08, 0.08):
        b.box(0.012, 0.18, 0.025, base, (x, 0.1, 0), None, 0.004)
    with b.fx('FX0', (0, 0.17, 0)):
        wire = metal('#d7d9dc', 0.25)
        for x in (-0.07, 0.07):
            b.torus(0.14, 0.006, wire, (x, 0, 0), (0, H, 0), 2 * PI, 6, 36)
            for k in range(6):
                a = k / 6 * PI * 2
                b.cyl(0.0025, 0.0025, 0.13, wire, (x, math.cos(a) * 0.073, math.sin(a) * 0.073), (a, 0, 0), 6)
        for i in range(18):
            a = i / 18 * PI * 2
            b.cyl(0.003, 0.003, 0.14, wire, (0, math.cos(a) * 0.14, math.sin(a) * 0.14), (0, 0, H), 6)
        b.cyl(0.01, 0.01, 0.166, chrome(), None, (0, 0, H), 16)


def r_gnome(b, v):
    for x in (-0.035, 0.035):
        b.box(0.05, 0.03, 0.08, plastic('#2a1d14'), (x, 0.015, 0.01), None, 0.01)
    b.lathe([(0, 0.02), (0.075, 0.02), (0.08, 0.1), (0.06, 0.18), (0.0, 0.2)], plastic('#2f5fb0'), None, 32)
    b.cyl(0.0805, 0.0805, 0.02, plastic('#4a2a14'), (0, 0.1, 0), None, 32)
    b.box(0.022, 0.018, 0.006, gold(0.3), (0, 0.1, 0.081), None, 0.002)
    b.sph(0.05, plastic('#f2c29a'), (0, 0.22, 0), None, 24)
    beard = spec('gnome_beard', base=lin('#f6f6f2'), rough=0.6)
    b.cone(0.055, 0.12, beard, (0, 0.17, 0.03), (PI + 0.2, 0, 0), 20)
    b.sph(0.017, plastic('#f29b8a'), (0, 0.22, 0.05), None, 14)
    for s in (-1, 1):
        b.sph(0.006, plastic('#111111'), (s * 0.02, 0.24, 0.0445), None, 8)
    b.cone(0.062, 0.17, plastic('#d4282f', 0.5), (0, 0.32, -0.01), (-0.18, 0, 0), 24)


def r_exercise_ball(b, v):
    bm = bmesh.new()
    bmesh.ops.create_uvsphere(bm, u_segments=40, v_segments=24, radius=0.3)
    for f in bm.faces:  # moulded panel seams
        c = f.calc_center_median()
        f.material_index = 1 if abs(math.atan2(c.y, c.x) % (PI / 3) - PI / 6) > PI / 6 - 0.025 else 0
    b.add(bm, (plastic('#7b4fd6', 0.25, 0.6), plastic('#6f45c4', 0.3, 0.6)), _trs((0, 0.3, 0)) @ Z2Y)
    b.cyl(0.012, 0.012, 0.01, plastic('#5b36a8'), (0, 0.6, 0), None, 12)


def r_participation_trophy(b, v):
    b.box(0.08, 0.04, 0.08, stone('#1d1d1f'), (0, 0.02, 0), None, 0.004)
    b.box(0.05, 0.015, 0.002, gold(0.3), (0, 0.02, 0.041), None, 0, 0)
    g = metal('#e8c04a', 0.3)
    b.lathe([(0, 0.04), (0.025, 0.04), (0.02, 0.05), (0.006, 0.08), (0.006, 0.1), (0.012, 0.11), (0.04, 0.17), (0.042, 0.19), (0.038, 0.19), (0.034, 0.175), (0.0, 0.17)], g, None, 32)
    for s in (-1, 1):
        b.torus(0.022, 0.004, g, (s * 0.042, 0.155, 0), (0, 0, -H if s > 0 else H), PI, 8, 14)
    b.cyl(0.003, 0.003, 0.03, g, (0, 0.185, 0), None, 6)
    b.slab(starpts(0.018, 0.008), 0.004, g, (0, 0.207, 0), None, 0.0015)


def starpts(outer, inner, n=5):
    return [((inner if i % 2 else outer) * math.cos(i / (n * 2) * PI * 2 + H), (inner if i % 2 else outer) * math.sin(i / (n * 2) * PI * 2 + H)) for i in range(n * 2)]


def r_golden_mouse(b, v):
    b.box(0.14, 0.05, 0.12, marble(), (0, 0.025, 0), None, 0.006)
    b.box(0.08, 0.015, 0.002, gold(0.3), (0, 0.025, 0.061), None, 0, 0)
    g = gold(0.12)
    b.sph(0.035, g, (0, 0.068, 0), (0.9, 0.55, 1.4), 28)
    b.box(0.0015, 0.008, 0.03, metal('#b88a20', 0.3), (0, 0.084, 0.022), (-0.25, 0, 0), None, 0)
    b.cyl(0.006, 0.006, 0.01, metal('#b88a20', 0.3), (0, 0.084, 0.024), (H, 0, 0), 12)
    b.tube([(0, 0.062, 0.045), (0.0, 0.055, 0.07), (0.03, 0.052, 0.08), (0.05, 0.05, 0.075)], 0.003, g, 6, 8)


def r_coin_shrine(b, v):
    red = plastic('#b3261e', 0.5)
    b.box(0.18, 0.02, 0.12, wood('#2c1a0f', 0.5), (0, 0.01, 0), None, 0.004)
    for x in (-0.07, 0.07):
        b.cyl(0.007, 0.007, 0.13, red, (x, 0.085, 0.03), None, 12)
    b.box(0.2, 0.012, 0.025, red, (0, 0.13, 0.03), None, 0.003)
    # curved kasagi beam
    with b.at((0, 0.149, 0.03)):
        bm = bmesh.new()
        bmesh.ops.create_cube(bm, size=1.0)
        bmesh.ops.scale(bm, vec=(0.24, 0.014, 0.03), verts=bm.verts)
        bmesh.ops.subdivide_edges(bm, edges=[e for e in bm.edges if abs(e.verts[0].co.x - e.verts[1].co.x) > 0.1], cuts=8, use_grid_fill=True)
        for vv in bm.verts:
            vv.co.y += 0.006 * (abs(vv.co.x) / 0.12) ** 3  # upturned ends
        b.add(bm, plastic('#222222'))
    coin = spec('coin_FXMAT0', base=lin('#f2c14e'), rough=0.2, metal=1.0, emit=lin('#ff9a00'), emit_strength=0.4)
    with b.fx('FX1', (0, 0.075, -0.01)):
        with b.at(None, (H, 0, 0)):
            b.lathe([(0, -0.003), (0.028, -0.003), (0.031, -0.0045), (0.035, -0.004), (0.035, 0.004), (0.031, 0.0045), (0.028, 0.003), (0, 0.003)], coin, None, 40)
    b.cyl(0.0015, 0.0015, 0.022, brass(), (0, 0.031, -0.01), None, 8)  # display pin the coin spins on
    b.cyl(0.008, 0.008, 0.02, paper('#f6efe0'), (0.05, 0.03, -0.03), None, 12)
    b.cyl(0.0012, 0.0012, 0.006, matte('#222222'), (0.05, 0.043, -0.03), None, 4, bev=0)


def r_employee_plaque(b, v):
    with b.at((0, 0.095, 0), (-0.15, 0, 0)):
        b.box(0.15, 0.19, 0.012, wood('#5a3920', 0.4), None, None, 0.004)
        b.box(0.11, 0.1, 0.002, paper('#dfe8f4'), (0, 0.025, 0.0068), None, 0, 0)
        b.cyl(0.026, 0.026, 0.0006, paper('#3a2a1a'), (0, 0.042, 0.0091), (H, 0, 0), 20, bev=0)
        b.cyl(0.021, 0.021, 0.0006, paper('#f1c27d'), (0, 0.03, 0.0107), (H, 0, 0), 20, bev=0)
        b.box(0.06, 0.03, 0.0006, paper('#2a62c9'), (0, -0.003, 0.0091), None, 0, 0)
        b.box(0.1, 0.03, 0.002, gold(0.3), (0, -0.055, 0.0068), None, 0, 0)
    b.box(0.012, 0.13, 0.012, wood('#5a3920'), (0, 0.062, -0.03), (0.35, 0, 0))


def r_blue_ribbon(b, v):
    b.slab([(-0.02, 0), (0.0, -0.08), (0.012, -0.06), (0.025, -0.085), (0.025, 0)], 0.003, fabric('#1f4fa8'), (0, 0.0015, 0.0), (H, 0, 0), 0)
    b.slab([(-0.03, -0.003), (-0.034, -0.07), (-0.02, -0.058), (-0.008, -0.075), (0.002, -0.003)], 0.003, fabric('#2a62c9'), (0.0, 0.0045, 0.0), (H, 0, 0), 0)
    # pleated rosette as one wavy ring
    bm = bmesh.new()
    n = 48
    inner = [bm.verts.new((0.022 * math.cos(2 * PI * i / n), 0.006, 0.022 * math.sin(2 * PI * i / n))) for i in range(n)]
    outer = [bm.verts.new((0.05 * math.cos(2 * PI * i / n), 0.004 + 0.004 * (i % 2), 0.05 * math.sin(2 * PI * i / n))) for i in range(n)]
    for i in range(n):
        j = (i + 1) % n
        bm.faces.new((inner[i], inner[j], outer[j], outer[i]))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    for f in bm.faces:
        if f.normal.y < 0:
            f.normal_flip()
    bmesh.ops.solidify(bm, geom=bm.faces[:], thickness=0.003)
    b.add(bm, fabric('#2a62c9'))
    b.cyl(0.03, 0.03, 0.008, fabric('#1f4fa8'), (0, 0.008, 0), None, 32)
    b.cyl(0.02, 0.02, 0.003, gold(0.3), (0, 0.0135, 0), None, 32)


def r_skull_candle(b, v):
    bone = ceramic('#efe8d8')
    # cranium with sunken eye sockets: one deformed sphere
    bm = bmesh.new()
    bmesh.ops.create_uvsphere(bm, u_segments=20, v_segments=12, radius=0.06)
    for vv in bm.verts:
        vv.co.z *= 0.95
    bmesh.ops.transform(bm, matrix=_trs((0, 0.075, 0), None, (1, 0.95, 1.1)) @ Z2Y, verts=bm.verts)  # now in game space
    for vv in bm.verts:  # game space now: push the eye sockets in
        for s in (-1, 1):
            d = (vv.co - Vector((s * 0.024, 0.08, 0.07))).length
            if d < 0.024:
                vv.co.z -= (0.024 - d) * 0.55
    b.add(bm, bone)
    b.box(0.07, 0.035, 0.05, bone, (0, 0.025, 0.035), None, 0.015)
    dark = matte('#1a1412')
    for s in (-1, 1):
        b.sph(0.014, dark, (s * 0.024, 0.08, 0.055), (1, 1.1, 0.5), 10)
    b.cone(0.008, 0.014, dark, (0, 0.055, 0.0605), (-H + 0.4, 0, 0), 3)
    for i in range(5):
        b.box(0.0075, 0.012, 0.003, ceramic('#f7f2e6'), (-0.02 + i * 0.01, 0.03, 0.0605), None, 0.001)
    wax = ceramic('#f4efe6')
    b.cyl(0.02, 0.022, 0.06, wax, (0, 0.155, 0), None, 16)
    for i in range(4):
        b.capsule(0.004, 0.015 + (i % 2) * 0.01, wax, (math.cos(i * 1.6) * 0.021, 0.16 - (i % 2) * 0.01, math.sin(i * 1.6) * 0.021), None, 6)
    b.cyl(0.001, 0.001, 0.012, dark, (0, 0.19, 0), None, 4, bev=0)
    b.sph(0.008, glow('#ffb14a', 3.0, fx=0), (0, 0.202, 0), (1, 2, 1), 12)


def r_desk_globe(b, v):
    br = brass()
    b.cyl(0.05, 0.06, 0.015, wood('#3a2416', 0.4), (0, 0.0075, 0), None, 32)
    b.cyl(0.006, 0.008, 0.04, br, (0, 0.035, 0), None, 12)
    with b.at((0, 0.13, 0), (0, 0, 0.41)):
        b.torus(0.085, 0.004, br, None, (0, 0, -0.1 * PI), PI * 1.2, 8, 40)
        with b.fx('FX0'):
            bm = bmesh.new()
            bmesh.ops.create_icosphere(bm, subdivisions=3, radius=0.075)
            for f in bm.faces:
                c = f.calc_center_median().normalized()
                lat = math.asin(max(-1, min(1, c.z)))
                lon = math.atan2(c.y, c.x)
                land = math.sin(lon * 2 + 0.6) * math.cos(lat * 3) + 0.6 * math.sin(lon * 5 + lat * 4) + 0.4 * math.cos(lon * 3 - lat * 6)
                f.material_index = 2 if abs(lat) > 1.25 else (1 if land > 0.55 else 0)
            b.add(bm, (plastic('#2d7fc4', 0.3), matte('#6aa84f', 0.7), matte('#f2f4f6', 0.6)), Z2Y)
            b.cyl(0.0035, 0.0035, 0.17, br, None, None, 8)


def r_marble_bust(b, v):
    mb = marble()
    b.box(0.36, 0.06, 0.36, mb, (0, 0.03, 0), None, 0.01)
    b.cyl(0.12, 0.13, 0.7, mb, (0, 0.41, 0), None, 24)
    b.box(0.32, 0.05, 0.32, mb, (0, 0.785, 0), None, 0.01)
    b.sph(0.16, mb, (0, 0.86, 0), (1.1, 0.55, 0.7), 28)
    b.cyl(0.05, 0.055, 0.08, mb, (0, 0.96, 0), None, 20)
    b.sph(0.09, mb, (0, 1.06, 0.01), (0.9, 1.1, 1), 28)
    b.cone(0.018, 0.04, mb, (0, 1.055, 0.1), (H, 0, 0), 12)
    b.sph(0.095, stone('#e4e1d8'), (0, 1.11, -0.01), (0.95, 0.7, 1), 24)
    for s in (-1, 1):
        b.sph(0.022, mb, (s * 0.083, 1.06, 0), (0.5, 1, 0.8), 12)
    b.box(0.14, 0.03, 0.003, gold(0.3), (0, 0.7, 0.1305), None, 0, 0)


RECIPES = {k[2:]: f for k, f in globals().items() if k.startswith('r_')}
ORDER = ('rubber_chicken bobblehead desk_cactus ball_pendulum stress_brain desk_spinner zen_garden fortune_ball duck_squad dipping_bird '
         'neon_open singing_bass backwards_clock dartboard platinum_disc mounted_sock first_dollar pennant moose_head fake_window '
         'traffic_cone giant_pencil bowling_pin beanbag_shark pool_flamingo cardboard_me boom_box hamster_wheel gnome exercise_ball '
         'participation_trophy golden_mouse coin_shrine employee_plaque blue_ribbon skull_candle desk_globe marble_bust').split()
VARIANTS = {'pennant': 2}
HERO = {'marble_bust', 'boom_box', 'cardboard_me', 'moose_head', 'beanbag_shark', 'dartboard', 'hamster_wheel', 'pool_flamingo', 'fake_window'}
AO_RES = 256


# ------------------------------------------------------------------ assembly
def build(rid, variant=0):
    b = Builder()
    RECIPES[rid](b, variant)
    name = rid if rid not in VARIANTS else f'{rid}_{variant}'
    a = Asset(name, ao_res=AO_RES)
    a.meta = dict(recipe=rid)
    for node, items in b.nodes.items():
        items = [(bm, m) for bm, m in items if bm is not None]
        if not items:
            continue
        specs = []
        for bm, m in items:
            for s in (m if isinstance(m, tuple) else (m,)):
                if s not in specs:
                    specs.append(s)
        for bm, m in items:
            ms = m if isinstance(m, tuple) else (m,)
            remap = [specs.index(s) for s in ms]
            for f in bm.faces:
                f.material_index = remap[min(f.material_index, len(remap) - 1)]
        merged = bm_merge(*[bm for bm, _ in items])
        bmesh.ops.remove_doubles(merged, verts=merged.verts, dist=1e-6)
        bmesh.ops.dissolve_degenerate(merged, edges=merged.edges, dist=1e-7)
        bmesh.ops.transform(merged, matrix=G2B, verts=merged.verts)
        if node:
            emp = a.group(node)
            emp.matrix_world = G2B @ b.pivots[node] @ G2B.inverted()
            bpy.context.view_layer.update()
            a.part(f'{node}_{rid}', merged, specs, parent=emp, bevel=0, ao=False, shade_angle=45)
        else:
            a.part(f'{rid}_static', merged, specs, bevel=0, ao=True, shade_angle=45)
    return a


def zf_debug(a, eps=0.001):
    """Print where same-facing coplanar triangles overlap (game coordinates), to fix QA z-fighting errors."""
    from mathutils.bvhtree import BVHTree
    verts, tris, nrm, mats = [], [], [], []
    for o in a.parts:
        me = o.data
        me.calc_loop_triangles()
        base = len(verts)
        verts += [o.matrix_world @ v.co for v in me.vertices]
        for t in me.loop_triangles:
            tris.append(tuple(base + i for i in t.vertices))
            nrm.append((o.matrix_world.to_3x3() @ t.normal).normalized())
            mats.append(me.materials[t.material_index].name if me.materials else '?')
    for o in a.parts:
        bm = bmesh.new()
        bm.from_mesh(o.data)
        for e in bm.edges:
            if len(e.link_faces) > 2 or (len(e.link_faces) == 2 and not e.is_contiguous):
                print('  bad edge', o.name, BA.to_game(o.matrix_world @ ((e.verts[0].co + e.verts[1].co) / 2)), len(e.link_faces))
        bm.free()
    bvh = BVHTree.FromPolygons(verts, tris, epsilon=0.0)
    seen = set()
    for ti, t in enumerate(tris):
        cen = sum((verts[i] for i in t), Vector()) / 3
        for p in (cen, cen.lerp(verts[t[0]], .6), cen.lerp(verts[t[1]], .6), cen.lerp(verts[t[2]], .6)):
            for _, _, tj, _ in bvh.find_nearest_range(p, eps):
                if tj is None or tj == ti or set(t) & set(tris[tj]) or nrm[ti].dot(nrm[tj]) < 0.999:
                    continue
                k = (min(ti, tj), max(ti, tj))
                if k not in seen and len(seen) < 12:
                    seen.add(k)
                    print('  zf at game', BA.to_game(p), 'normal', BA.to_game(nrm[ti]), mats[ti], mats[tj])


def patch_materials():
    for m in bpy.data.materials:
        if not m.name.startswith('M_'):
            continue
        s = m.name[2:].removesuffix('_ao')
        ex = EXTRA.get(s)
        if not ex:
            continue
        bsdf = C._principled(m)
        if 'coat' in ex:
            bsdf.inputs['Coat Weight'].default_value = ex['coat']
            bsdf.inputs['Coat Roughness'].default_value = ex.get('coat_rough', 0.3)
        if 'trans' in ex:
            bsdf.inputs['Transmission Weight'].default_value = ex['trans']
            bsdf.inputs['IOR'].default_value = ex.get('ior', 1.45)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--only', default='')
    ap.add_argument('--no-qa', action='store_true')
    ap.add_argument('--review', default='')
    ap.add_argument('--out', default=str(OUT))
    args = ap.parse_args(sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else sys.argv[1:])
    out = C.pathlib.Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    C.bake_tiles()
    mpath = out / f'manifest_{GROUP}.json'
    old = json.loads(mpath.read_text()).get('assets', {}) if mpath.exists() else {}
    ids = [r for r in ORDER if not args.only or r in args.only.split(',')]
    for rid in ids:
        files, entry = [], None
        for var in range(VARIANTS.get(rid, 1)):
            a = build(rid, var)
            qa = None if args.no_qa else (lambda asset: BA.run_qa(asset, None))
            qa_res = a.finalize(out, qa)
            if qa_res and not all(q['passed'] for q in qa_res):
                zf_debug(a)
            patch_materials()
            tris = a.stats()
            path = out / f'{a.name}.glb'
            info = a.export(path)
            if args.review:
                C.review(a, os.path.join(args.review, f'{a.name}.png'))
            pts = [o.matrix_world @ Vector(c) for o in a.parts for c in o.bound_box]
            lo = Vector((min(p.x for p in pts), min(p.y for p in pts), min(p.z for p in pts)))
            hi = Vector((max(p.x for p in pts), max(p.y for p in pts), max(p.z for p in pts)))
            j = info['json']
            files.append(path.name)
            e = dict(bytes=info['bytes'], triangles=sum(tris.values()), triangles_by_node=tris, nodes=[n['name'] for n in j['nodes']],
                     materials=[m['name'] for m in j.get('materials', [])], images=len(j.get('images', [])),
                     bounds_min=[min(p, q) for p, q in zip(BA.to_game(lo), BA.to_game(hi))], bounds_max=[max(p, q) for p, q in zip(BA.to_game(lo), BA.to_game(hi))], qa=qa_res)
            if entry is None:
                entry = e
            else:
                entry['bytes'] += e['bytes']
            print(f'{a.name}: {info["bytes"] / 1024:.0f} KB, {e["triangles"]} tris, qa={"ok" if not qa_res or all(q["passed"] for q in qa_res) else qa_res}', flush=True)
        entry['file'] = files[0] if len(files) == 1 else files
        old[rid] = entry
    assets = {k: old[k] for k in ORDER if k in old}
    manifest = dict(
        generator='tools/blender/build_decor_a.py (Blender bpy 5.3)',
        coordinate_system='glTF Y-up, metres, game axes: origin at the base centre, front faces +Z (same frame as the recipe).',
        conventions='Loaded by src/world/assets/decor.ts: root children = static visual; node FX<i> = parts moved by recipe behaviour fx[i] '
                    '(children in that pivot\'s local space); material names containing FXMAT<i> become fx[i].mat. file may be a list (one per variant).',
        loader='GLTFLoader with MeshoptDecoder (EXT_meshopt_compression), WebP textures, baked AO on TEXCOORD_1.',
        total_bytes=sum(v['bytes'] for v in assets.values()),
        assets=assets,
    )
    mpath.write_text(json.dumps(manifest, indent=1))
    print('total', manifest['total_bytes'] / 1e6, 'MB')
    fails = [(k, q['errors']) for k, v in assets.items() for q in (v.get('qa') or []) if not q.get('passed', True)]
    over = [(k, v['triangles']) for k, v in assets.items() if v['triangles'] > (5000 if k in HERO else 2000)]
    assert not fails, f'QA errors: {fails}'
    assert not over, f'over the triangle budget: {over}'
    assert manifest['total_bytes'] < 6_000_000, 'decor_a exceeds the 6 MB budget'


if __name__ == '__main__':
    main()
