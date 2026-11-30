"""Builds the decor_b Junk Mart GLBs into public/assets/decor/ (+ manifest_b.json) with Blender (bpy 5.x).

    python tools/blender/build_decor_b.py [--only disco_ball,bonsai] [--no-qa] [--review DIR]

Each model mirrors its recipe in src/world/decor/recipes.ts (same size and footprint, so the recipe's collider still
fits) and is authored in GAME space (Y up, +Z front, origin at the base centre, three.js Euler XYZ), then converted
to Blender Z-up once per part. Only the static look is in the GLB: animated parts the recipe drives either stay
procedural (lava blobs, plasma arcs, bulbs) or follow group a's convention (see build_decor_a.py): parts of the
node animated by recipe behaviour fx[i] sit under an empty `FX<i>` in that pivot's local space (`Build.pivot`), and
a material driven by fx[i] (pulse / flicker / hue) carries `FXMAT<i>` in its name; src/world/assets/decor.ts swaps them in. Reuses bl_common (materials, AO bake, meshopt export) and build_assets (QA).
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
from mathutils import Matrix, Vector  # noqa: E402

import bl_common as C  # noqa: E402
import build_assets as BA  # noqa: E402
from bl_common import Asset, bm_box, bm_cyl, bm_lathe, bm_merge, bm_prism, bm_sphere, bm_tube, catmull  # noqa: E402

REPO = C.HERE.parent.parent
OUT = REPO / 'public' / 'assets' / 'decor'
MANIFEST = OUT / 'manifest_b.json'
PI, H = math.pi, math.pi / 2

# game (x, y, z) -> Blender (x, -z, y)
GC = Matrix(((1, 0, 0, 0), (0, 0, -1, 0), (0, 1, 0, 0), (0, 0, 0, 1)))
ZY = Matrix.Rotation(-H, 4, 'X')  # Blender-style primitives (axis Z) -> axis Y


def hexl(h):
    h = h.lstrip('#')
    if len(h) == 3:
        h = ''.join(c * 2 for c in h)
    return BA.lin(tuple(int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)))


# ------------------------------------------------------------------ textures (small, 256 px)
def prep_textures():
    from PIL import Image, ImageFilter
    T = C.TEXDIR
    for src, dst in (('shelf_wood_c', 'db_wood_c'), ('shelf_wood_n', 'db_wood_n'), ('walnut_c', 'db_walnut_c'), ('walnut_n', 'db_walnut_n'),
                     ('fabric_n', 'db_fabric_n'), ('leather_n', 'db_leather_n')):
        if not (T / f'{dst}.png').exists():
            Image.open(T / f'{src}.png').convert('RGB').resize((256, 256), Image.LANCZOS).save(T / f'{dst}.png')
    rng = np.random.default_rng(7)
    if not (T / 'db_stone_n.png').exists():
        # tileable value noise -> height -> normal
        h = np.zeros((256, 256))
        for f, a in ((4, 1.0), (8, 0.5), (16, 0.3), (32, 0.18), (64, 0.1)):
            g = rng.random((f, f))
            img = Image.fromarray((g * 255).astype(np.uint8)).resize((256, 256), Image.BICUBIC)
            g2 = np.asarray(img, np.float32) / 255
            h += a * np.roll(g2, (128 // f, 128 // f), (0, 1))
        h = C._seamless(h[..., None])[..., 0]
        gy, gx = np.gradient(h)
        n = np.dstack([-gx * 6, gy * 6, np.ones_like(h)])
        n /= np.linalg.norm(n, axis=2, keepdims=True)
        Image.fromarray(((n * 0.5 + 0.5) * 255).astype(np.uint8)).save(T / 'db_stone_n.png')
    if not (T / 'db_marble_c.png').exists():
        y, x = np.mgrid[0:256, 0:256] / 256.0
        t = np.zeros_like(x)
        for f in (2, 4, 8, 16):
            t += np.sin((x * f + y * f * 0.7) * 2 * PI + rng.random() * 6) / f
        v = np.abs(np.sin((x + y * 0.4 + t * 0.18) * 6 * PI)) ** 0.25
        c = np.dstack([0.95 - (1 - v) * 0.25, 0.94 - (1 - v) * 0.26, 0.91 - (1 - v) * 0.25])
        im = Image.fromarray((np.clip(c, 0, 1) * 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(0.8))
        im.save(T / 'db_marble_c.png')


# ------------------------------------------------------------------ materials
def mat(name, color=None, rough=0.5, metal=0.0, **kw):
    s = dict(rough=rough, metal=metal)
    if color:
        s['base'] = hexl(color)
    s.update(kw)
    C.MATS['db_' + name] = s
    return 'db_' + name


def glow(name, color, strength):
    return mat(name, '#050505', 0.4, emit=hexl(color), emit_strength=strength, glow=True)


# Shared palette (spec names). Extra keys handled by tweak(): trans, ior, coat, sheen, glow.
BRASS = mat('brass', '#c9a24a', 0.28, 1.0)
GOLD = mat('gold', '#f2c14e', 0.16, 1.0)
GOLD_SATIN = mat('gold_satin', '#f2c14e', 0.28, 1.0)
CHROME = mat('chrome', '#e8eaee', 0.08, 1.0)
GLASS = mat('glass', '#f4fbff', 0.03, trans=1.0, ior=1.45)
VELVET_RED = mat('velvet_red', '#9e1b2c', 0.9, normal_img='db_fabric_n', tile=0.08, sheen=1.0)
BLACK_PL = mat('black_plastic', '#1b1b1e', 0.35, coat=0.3)
BLACK_MATTE = mat('black_matte', '#141414', 0.8)
WHITE_PL = mat('white_plastic', '#f2f2ee', 0.35, coat=0.35)
LEAF = mat('leaf', '#3f8f4a', 0.55, double=True)
BARK = mat('bark', '#5a4130', 0.9, normal_img='db_stone_n', tile=0.06)
SOIL = mat('soil', '#3b2a1e', 1.0, normal_img='db_stone_n', tile=0.05)
WOOD = mat('wood', None, 0.55, color_img='db_wood_c', normal_img='db_wood_n', tile=0.5)
WALNUT = mat('walnut', None, 0.4, color_img='db_walnut_c', normal_img='db_walnut_n', tile=0.5)
STEM = mat('stem', '#4f8a3a', 0.6)
RUBBER = mat('rubber', '#111111', 0.6)


# ------------------------------------------------------------------ game-space primitives
def M3(pos=(0, 0, 0), rot=None, scale=None):
    m = Matrix.Translation(Vector(pos))
    if rot:
        m = m @ Matrix.Rotation(rot[0], 4, 'X') @ Matrix.Rotation(rot[1], 4, 'Y') @ Matrix.Rotation(rot[2], 4, 'Z')
    if scale:
        m = m @ Matrix.Diagonal(Vector((*scale, 1)))
    return m


def xf(bm, *ms):
    m = Matrix.Identity(4)
    for k in ms:
        m = m @ k
    bmesh.ops.transform(bm, matrix=m, verts=bm.verts)
    return bm


def bev(bm, w, seg=1, angle=35):
    return BA.bevelled(bm, w, seg, angle) if w else bm


def box(w, h, d, pos=(0, 0, 0), rot=None, r=0.0, seg=2):
    return xf(bev(bm_box((w, h, d)), min(r, w / 2.2, h / 2.2, d / 2.2), seg), M3(pos, rot))


def cyl(rt, rb, h, pos=(0, 0, 0), rot=None, seg=24, r=0.0, caps=True):
    b = bm_cyl(rb, h, seg, r2=rt, caps=caps)
    if r and caps:
        b = bev(b, min(r, h / 2.2, max(rt, rb) / 2.2), 1, 40)
    return xf(b, M3(pos, rot), ZY)


def cone(r, h, pos=(0, 0, 0), rot=None, seg=16):
    return cyl(0.0, r, h, pos, rot, seg)


def sph(r, pos=(0, 0, 0), scale=None, u=16, v=10, rot=None):
    return xf(bm_sphere(r, u, v), M3(pos, rot, scale))


def lathe(pts, pos=(0, 0, 0), seg=24, scale=None):
    return xf(bm_lathe([(max(0.0, a), b) for a, b in pts], seg), M3(pos, None, scale), ZY)


def tube(pts, r, per=6, segs=8, pos=(0, 0, 0), rot=None, caps=True):
    return xf(bm_tube(catmull(pts, per), r, segs, caps=caps), M3(pos, rot))


def ring_tube(pts, r, segs=10):
    """Closed tube through a closed point loop (no caps)."""
    P = [Vector(p) for p in pts]
    n = len(P)
    bm = bmesh.new()
    rings, prev = [], None
    for i, p in enumerate(P):
        t = (P[(i + 1) % n] - P[i - 1]).normalized()
        if prev is None:
            ref = Vector((0, 0, 1)) if abs(t.z) < 0.9 else Vector((1, 0, 0))
            nn = t.cross(ref).normalized()
        else:
            nn = (prev - t * prev.dot(t)).normalized()
        prev = nn
        b = t.cross(nn)
        rings.append([bm.verts.new(p + (nn * math.cos(a) + b * math.sin(a)) * r) for a in (k * math.tau / segs for k in range(segs))])
    for i in range(n):
        a, b = rings[i], rings[(i + 1) % n]
        off = 0
        if i == n - 1:  # close the parallel-transport twist with the best index offset
            off = min(range(segs), key=lambda o: sum((a[k].co - b[(k + o) % segs].co).length for k in range(segs)))
        for k in range(segs):
            bm.faces.new((a[k], a[(k + 1) % segs], b[(k + 1 + off) % segs], b[(k + off) % segs]))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    return bm


def torus(R, t, pos=(0, 0, 0), rot=None, useg=40, vseg=12, scale=None):
    """three.js TorusGeometry: ring in the XY plane around Z."""
    pts = [(R * math.cos(a), R * math.sin(a), 0) for a in (k * math.tau / useg for k in range(useg))]
    return xf(ring_tube(pts, t, vseg), M3(pos, rot, scale))


def capsule(r, ln, pos=(0, 0, 0), rot=None, seg=12):
    prof = [(0, -ln / 2 - r)] + [(r * math.sin(a), -ln / 2 - r * math.cos(a)) for a in (k * H / 4 for k in range(1, 5))]
    prof += [(r * math.cos(a), ln / 2 + r * math.sin(a)) for a in (k * H / 4 for k in range(0, 4))] + [(0, ln / 2 + r)]
    return xf(bm_lathe(prof, seg), M3(pos, rot), ZY)


def slab(pts, depth, pos=(0, 0, 0), rot=None, r=0.0, seg=2):
    b = bm_prism(pts, -depth / 2, depth / 2)
    big = [f for f in b.faces if len(f.verts) > 4]
    if big:
        bmesh.ops.triangulate(b, faces=big)
    if r:
        b = bev(b, r, seg, 30)
    return xf(b, M3(pos, rot))


def heart_pts(s, n=40):
    out = []
    for i in range(n):
        t = i / n * math.tau
        x = 16 * math.sin(t) ** 3
        y = 13 * math.cos(t) - 5 * math.cos(2 * t) - 2 * math.cos(3 * t) - math.cos(4 * t)
        out.append((x / 17 * s, y / 17 * s))
    return out[::-1]


def star_pts(outer, inner, n=5):
    return [((inner if i % 2 else outer) * math.cos(i / (n * 2) * math.tau + H), (inner if i % 2 else outer) * math.sin(i / (n * 2) * math.tau + H)) for i in range(n * 2)]


def curve_y(pts, x, per=6):
    """Height of a catmull curve (as tube() draws it) at x, so leaves and bills sit on their stems."""
    c = catmull(pts, per)
    for a, b in zip(c, c[1:]):
        if (a.x - x) * (b.x - x) <= 0 and a.x != b.x:
            return a.y + (b.y - a.y) * (x - a.x) / (b.x - a.x)
    return c[-1].y


def displace(bm, fn):
    for v in bm.verts:
        v.co = fn(v.co)
    return bm


# ------------------------------------------------------------------ asset builder
class Build:
    """Collects game-space pieces per (material, fx group); one Blender part per bucket."""

    def __init__(self, name, use, ao=256):
        self.a = Asset(name, ao_res=ao)
        self.a.meta = dict(use=use, front='+Z')
        self.name = name
        self.buckets = {}
        self.pivots = {}

    def pivot(self, fx, m):
        """Rest transform (recipe frame, a Matrix) of the pivot node driven by behaviour fx[fx]."""
        self.pivots[fx] = m

    def add(self, spec, *bms, fx=None, shade=40):
        self.buckets.setdefault((spec, fx, shade), []).extend(bms)
        return self

    def done(self):
        pretty = ''.join(w.title() for w in self.name.split('_'))
        for (spec, fx, shade), bms in self.buckets.items():
            parent = None
            bm = bm_merge(*bms)
            bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-6)
            if fx is not None:
                P = self.pivots[fx]
                if f'FX{fx}' not in self.a.groups:
                    self.a.group(f'FX{fx}').matrix_world = GC @ P @ GC.inverted()
                    bpy.context.view_layer.update()
                parent = self.a.groups[f'FX{fx}']
                bmesh.ops.transform(bm, matrix=P.inverted(), verts=bm.verts)  # authored in the recipe frame -> pivot-local
            bmesh.ops.transform(bm, matrix=GC, verts=bm.verts)
            s = C.MATS[spec]
            nm = f"{pretty}_{spec[3:].title().replace('_', '')}" + (f'_FX{fx}' if fx is not None else '')
            self.a.part(nm, bm, spec, parent=parent, bevel=0, shade_angle=shade, ao=not (s.get('glow') or s.get('trans') or s.get('noao')))
        return self.a


def tweak(a):
    """Principled extras the shared make_material does not set (exported as KHR_materials_* by the glTF exporter)."""
    for o in a.parts:
        for m in o.data.materials:
            spec = m.name[2:].removesuffix('_ao')
            s = C.MATS.get(spec, {})
            b = C._principled(m)
            if s.get('trans'):
                b.inputs['Transmission Weight'].default_value = s['trans']
            if s.get('ior'):
                b.inputs['IOR'].default_value = s['ior']
            if s.get('coat'):
                b.inputs['Coat Weight'].default_value = s['coat']
                b.inputs['Coat Roughness'].default_value = 0.2
            if s.get('sheen'):
                b.inputs['Sheen Weight'].default_value = s['sheen']
                b.inputs['Sheen Roughness'].default_value = 0.5
            if s.get('double'):
                m.use_backface_culling = False


# ================================================================== recipes
def velvet_rope():
    b = Build('velvet_rope', 'Velvet rope barrier: two brass stanchions with a sagging velvet rope, 0.94 m wide.')
    for x in (-0.35, 0.35):
        b.add(BRASS, lathe([(0, 0), (0.13, 0), (0.13, 0.008), (0.12, 0.022), (0.06, 0.03), (0.03, 0.045), (0.02, 0.06), (0.02, 0.86), (0.028, 0.87), (0.0, 0.875)], (x, 0, 0), 32),
              sph(0.04, (x, 0.9, 0), u=20, v=12))
    b.add(VELVET_RED, tube([(-0.33, 0.84, 0), (-0.15, 0.68, 0), (0, 0.64, 0), (0.15, 0.68, 0), (0.33, 0.84, 0)], 0.022, 6, 10))
    return b.done()


def tiny_podium():
    b = Build('tiny_podium', 'Winner podium (1st/2nd/3rd blocks) with metal plates, 0.18 m wide.', ao=128)
    plates = {'#e8b730': mat('gold_plate', '#e8b730', 0.25, 1.0), '#c0c4c8': mat('silver_plate', '#c0c4c8', 0.25, 1.0), '#c07a3a': mat('bronze_plate', '#c07a3a', 0.25, 1.0)}
    for x, h, c in ((0, 0.08, '#e8b730'), (-0.06, 0.055, '#c0c4c8'), (0.06, 0.04, '#c07a3a')):
        b.add(WHITE_PL, box(0.06 - (0.0004 if x else 0), h, 0.06, (x, h / 2, 0), r=0.004))
        b.add(plates[c], box(0.062, 0.006, 0.062, (x, h + 0.0025, 0), r=0.001))
        b.add(plates[c], cyl(0.009, 0.009, 0.002, (x, h * 0.55, 0.0305), (H, 0, 0), 16))
    return b.done()


def lava_ocean():
    b = Build('lava_ocean', 'Ocean lava lamp, 0.79 m: chrome base and cap, glass globe. Blobs (glow) stay procedural.')
    b.add(CHROME, lathe([(0, 0), (0.11, 0), (0.112, 0.006), (0.11, 0.02), (0.07, 0.2), (0.075, 0.21), (0.0, 0.212)], seg=36),
          lathe([(0.0605, 0.676), (0.064, 0.68), (0.04, 0.78), (0.03, 0.788), (0.0, 0.79)], seg=36))
    b.add(mat('glass_blue', '#9fe6ff', 0.03, trans=0.9, ior=1.45), lathe([(0.0, 0.212), (0.072, 0.212), (0.11, 0.45), (0.06, 0.678), (0.0, 0.678)], seg=36))
    return b.done()


def lava_cosmic():
    b = Build('lava_cosmic', 'Cosmic lava lamp, 0.36 m: gunmetal base and cap, glass. Blobs stay procedural.', ao=128)
    gm = mat('gunmetal', '#202028', 0.25, 1.0)
    b.add(gm, lathe([(0, 0), (0.055, 0), (0.056, 0.004), (0.055, 0.01), (0.035, 0.09), (0.0, 0.092)], seg=32),
          lathe([(0.0305, 0.308), (0.032, 0.31), (0.02, 0.35), (0.0, 0.355)], seg=32))
    b.add(mat('glass_violet', '#e0d0ff', 0.03, trans=0.9, ior=1.45), lathe([(0.0, 0.092), (0.035, 0.092), (0.055, 0.2), (0.03, 0.309), (0.0, 0.309)], seg=32))
    return b.done()


def disco_ball():
    b = Build('disco_ball', 'Disco ball on a black tripod stand, 1.1 m. FX0 = the spinning mirror ball (fx[0] spin node).')
    blk = mat('stand_black', '#1c1c1f', 0.4, 1.0)
    for i in range(3):
        a = i / 3 * PI * 2
        b.add(blk, cyl(0.008, 0.008, 0.5, (math.cos(a) * 0.1, 0.22, math.sin(a) * 0.1), (math.sin(a) * 0.42, 0, -math.cos(a) * 0.42), 10))
    b.add(blk, cyl(0.012, 0.012, 0.42, (0, 0.62, 0), seg=12, r=0.002), cyl(0.02, 0.02, 0.04, (0, 0.445, 0), seg=16, r=0.003))
    b.add(RUBBER, cyl(0.03, 0.03, 0.012, (0, 0.006, 0), seg=20, r=0.003))
    ico = bmesh.new()
    bmesh.ops.create_icosphere(ico, subdivisions=3, radius=0.16)
    b.pivot(0, M3((0, 0.95, 0)))
    b.add(mat('mirror', '#f4f6fa', 0.04, 1.0), xf(ico, M3((0, 0.95, 0))), fx=0, shade=1)
    b.add(CHROME, cyl(0.006, 0.006, 0.12, (0, 0.76 + 0.0, 0), seg=10), cyl(0.009, 0.009, 0.01, (0, 0.795, 0), seg=12), fx=0)
    return b.done()


def plasma_orb():
    b = Build('plasma_orb', 'Plasma orb, 0.21 m: black base, glass globe. Core and arcs stay procedural.', ao=128)
    b.add(mat('orb_base', '#18181c', 0.3, 1.0), lathe([(0, 0), (0.06, 0), (0.061, 0.004), (0.06, 0.02), (0.04, 0.06), (0.0, 0.062)], seg=32))
    b.add(mat('glass_lilac', '#f0e6ff', 0.02, trans=1.0, ior=1.45), sph(0.075, (0, 0.135, 0), u=28, v=16))
    b.add(CHROME, torus(0.04, 0.003, (0, 0.06, 0), (H, 0, 0), 28, 6))
    return b.done()


def retro_console():
    b = Build('retro_console', 'Retro games console with two corded pads, 0.2 x 0.2 m. Red power LED.', ao=256)
    grey = mat('console_grey', '#c7c3bb', 0.5)
    dark = mat('console_dark', '#3a3a3e', 0.4)
    b.add(grey, box(0.2, 0.05, 0.15, (0, 0.025, 0), r=0.01))
    b.add(dark, box(0.09, 0.012, 0.03, (0, 0.054, -0.02), r=0.003), box(0.16, 0.003, 0.002, (0, 0.03, 0.0755)))
    b.add(mat('cartridge', '#6a3ad6', 0.4), box(0.07, 0.04, 0.012, (0, 0.077, -0.02), r=0.003))
    b.add(glow('led_red', '#ff3030', 3), sph(0.004, (-0.07, 0.04, 0.0745), u=8, v=6))
    pad = mat('pad', '#2c2c30', 0.4)
    for x in (-0.06, 0.06):
        m = M3((x, 0, 0.14), (0, -0.3 if x > 0 else 0.3, 0))
        b.add(pad, xf(box(0.1, 0.018, 0.045, (0, 0.009, 0), r=0.008), m))
        b.add(BLACK_PL, xf(box(0.022, 0.006, 0.007, (-0.025, 0.02, 0), r=0.0015), m), xf(box(0.007, 0.006, 0.022, (-0.025, 0.02, 0), r=0.0015), m))
        b.add(mat('btn_red', '#dd3333', 0.3), xf(cyl(0.006, 0.006, 0.006, (0.02, 0.019, 0.005), seg=12), m))
        b.add(mat('btn_blue', '#3333dd', 0.3), xf(cyl(0.006, 0.006, 0.006, (0.035, 0.019, -0.006), seg=12), m))
        b.add(BLACK_PL, tube([(x * 0.6, 0.02, 0.074), (x * 0.8, 0.008, 0.09), (x, 0.006, 0.1), (x, 0.008, 0.12)], 0.002, 4, 6))
    return b.done()


def robo_vac():
    b = Build('robo_vac', 'Robot vacuum with googly eyes, 0.34 m disc (drives around: whole body moves).')
    b.add(mat('vac_body', '#2a2b30', 0.25, coat=0.6), lathe([(0, 0.008), (0.15, 0.008), (0.16, 0.02), (0.16, 0.068), (0.152, 0.075), (0.0, 0.075)], seg=32))
    b.add(mat('vac_bumper', '#9aa0a8', 0.3, 1.0), torus(0.16, 0.012, (0, 0.035, 0), (H, 0, 0), 28, 6))
    b.add(mat('vac_lid', '#111111', 0.1, coat=1.0), cyl(0.06, 0.06, 0.012, (0, 0.078, -0.02), seg=32, r=0.003))
    b.add(glow('led_green', '#3dff8a', 3), cyl(0.012, 0.012, 0.006, (0, 0.077, 0.06), seg=16))
    b.add(RUBBER, cyl(0.02, 0.02, 0.012, (0.0, 0.006, 0.1), seg=16), cyl(0.15, 0.15, 0.01, (0, 0.008, 0), seg=28))
    for s in (-1, 1):
        b.add(WHITE_PL, sph(0.022, (s * 0.05, 0.06, 0.15), (1, 1, 0.5), 16, 10))
        b.add(BLACK_PL, sph(0.011, (s * 0.05 + 0.0033, 0.0556, 0.1584), (1, 1, 0.4), 12, 8))
    return b.done()


def walkie_talkies():
    b = Build('walkie_talkies', 'Pair of walkie-talkies (yellow, black), 0.22 m tall with antennae and lit displays.', ao=128)
    lcd = glow('lcd_green', '#9dff7a', 0.8)
    for x, c in ((-0.035, '#f2c21b'), (0.035, '#2c2c30')):
        b.add(mat('wt_' + c[1:], c, 0.4, coat=0.3), box(0.05, 0.13, 0.03, (x, 0.065, 0), r=0.008, seg=2))
        b.add(RUBBER, cyl(0.004, 0.005, 0.09, (x + 0.012, 0.175, 0), seg=8, r=0.001), sph(0.0055, (x + 0.012, 0.22, 0), u=8, v=6))
        b.add(BLACK_PL, box(0.035, 0.03, 0.004, (x, 0.045, 0.0155), r=0.0015))
        b.add(lcd, box(0.03, 0.02, 0.003, (x, 0.1, 0.0158)))
        b.add(BLACK_PL, cyl(0.004, 0.004, 0.01, (x - 0.012, 0.133, 0), seg=10))
    return b.done()


def mood_cube():
    b = Build('mood_cube', 'Mood light cube, 0.086 m: metal base and a glowing cube (FXMAT0 = fx[0] hue material).', ao=0)
    b.add(mat('cube_base', '#26262b', 0.3, 1.0), box(0.08, 0.015, 0.08, (0, 0.0075, 0), r=0.004))
    b.add(glow('cube_FXMAT0', '#ff66cc', 1.2), box(0.07, 0.072, 0.07, (0, 0.05, 0), r=0.01))
    return b.done()


def typewriter():
    b = Build('typewriter', 'Vintage green typewriter with paper, 0.34 m wide.')
    body = mat('tw_body', '#24402f', 0.35, 0.6, coat=0.5)
    b.add(body, box(0.3, 0.06, 0.22, (0, 0.03, 0), r=0.02, seg=3), box(0.28, 0.05, 0.1, (0, 0.08, -0.05), (-0.2, 0, 0), r=0.02, seg=3))
    b.add(RUBBER, cyl(0.025, 0.025, 0.34, (0, 0.12, -0.08), (0, 0, H), 24, r=0.004))
    b.add(CHROME, cyl(0.03, 0.03, 0.01, (-0.17, 0.12, -0.08), (0, 0, H), 20, r=0.002), cyl(0.03, 0.03, 0.01, (0.17, 0.12, -0.08), (0, 0, H), 20, r=0.002),
          cyl(0.006, 0.006, 0.05, (-0.195, 0.13, -0.08), (0, 0, H), 10), sph(0.009, (-0.222, 0.13, -0.08), u=10, v=6))
    b.add(mat('paper', '#f9f6ee', 0.9, double=True), box(0.2, 0.16, 0.002, (0, 0.2, -0.09), (-0.25, 0, 0)))
    key = mat('tw_key', '#efe8da', 0.35)
    ring = mat('tw_keyring', '#b0b0b0', 0.3, 1.0)
    for r in range(3):
        for c in range(10):
            p = (-0.11 + c * 0.024 + r * 0.008, 0.065 + r * 0.004, 0.08 - r * 0.025)
            b.add(key, cyl(0.008, 0.008, 0.006, (p[0], p[1] + 0.003, p[2]), seg=10))
            b.add(ring, cyl(0.0092, 0.0092, 0.003, (p[0], p[1] - 0.0012, p[2]), seg=10, caps=False))
    b.add(key, box(0.12, 0.008, 0.014, (0, 0.062, 0.1), r=0.003))
    return b.done()


def landline():
    b = Build('landline', 'Beige 80s desk phone with handset and coiled cord, 0.2 m.')
    beige = mat('phone_beige', '#e8dcc4', 0.45, coat=0.2)
    b.add(beige, box(0.16, 0.05, 0.18, (0, 0.025, 0), (0.12, 0, 0), r=0.015, seg=2))
    b.add(mat('phone_keys', '#c9bda5', 0.45), box(0.07, 0.008, 0.09, (0.025, 0.059, 0.02), (0.12, 0, 0), r=0.003))
    hs = M3((0, 0.075, -0.015), (0, H, 0))
    b.add(beige, xf(box(0.035, 0.022, 0.19, r=0.01), hs), *[xf(box(0.05, 0.03, 0.05, (0, -0.005, z), r=0.012), hs) for z in (-0.08, 0.08)])
    coil = [(-0.09 - i * 0.0015, 0.03 + math.sin(i * 1.2) * 0.008, 0.02 + math.cos(i * 1.2) * 0.008 - i * 0.001) for i in range(61)]
    b.add(mat('phone_cord', '#d8ccb4', 0.45, noao=True), xf(bm_tube(coil, 0.002, 5), Matrix.Identity(4)), cyl(0.004, 0.004, 0.016, (-0.086, 0.03, 0.02), (0, 0, H), 8))
    return b.done()


def bonsai():
    b = Build('bonsai', 'Bonsai in a blue glazed tray, 0.22 m.')
    b.add(mat('bonsai_pot', '#2d5b8c', 0.15, coat=0.6), box(0.22, 0.05, 0.14, (0, 0.025, 0), r=0.008))
    b.add(SOIL, box(0.204, 0.01, 0.124, (0, 0.049, 0)))
    b.add(BARK, tube([(0, 0.045, 0), (0.02, 0.1, 0), (-0.03, 0.15, 0.01), (-0.01, 0.21, 0)], 0.012, 5, 8),
          tube([(-0.02, 0.14, 0.005), (0.04, 0.17, 0.01), (0.08, 0.185, 0)], 0.006, 4, 6), cone(0.02, 0.02, (0.003, 0.058, 0), seg=10))
    leaf = mat('bonsai_leaf', '#3f7a3a', 0.8, normal_img='db_stone_n', tile=0.03)
    for x, y, z, s in ((-0.01, 0.22, 0, 1), (0.08, 0.195, 0.0, 0.8), (-0.06, 0.19, 0.02, 0.7), (0.03, 0.235, -0.02, 0.6)):
        bl = sph(0.05 * s, (x, y, z), (1.4, 0.55, 1.1), 18, 10)
        displace(bl, lambda c, x=x, y=y, z=z: Vector((x, y, z)) + (c - Vector((x, y, z))) * (1 + 0.12 * math.sin(c.x * 260) * math.sin(c.z * 230)))
        b.add(leaf, bl)
    b.add(mat('pebble', '#9a958f', 0.75), sph(0.012, (0.06, 0.056, 0.03), (1, 0.6, 1), 10, 6))
    return b.done()


def fish_tank():
    b = Build('fish_tank', 'Aquarium on a dark wood cabinet, 0.7 x 0.93 m. FX0/FX2/FX4 = the three fish (swim nodes).', ao=512)
    cab = mat('cabinet', '#2b2622', 0.45, normal_img='db_wood_n', tile=0.4)
    b.add(cab, box(0.7, 0.5, 0.34, (0, 0.25, 0), r=0.01))
    door = mat('cab_door', '#3a332c', 0.4, normal_img='db_wood_n', tile=0.4)
    b.add(door, box(0.32, 0.4, 0.006, (-0.165, 0.25, 0.171), r=0.002), box(0.32, 0.4, 0.006, (0.165, 0.25, 0.171), r=0.002))
    b.add(CHROME, *[box(0.008, 0.06, 0.012, (x, 0.3, 0.178), r=0.003) for x in (-0.03, 0.03)])
    b.add(GLASS, box(0.66, 0.4, 0.3, (0, 0.7015, 0)))
    b.add(mat('water', '#5fc7e8', 0.05, trans=0.85, ior=1.33), box(0.64, 0.34, 0.28, (0, 0.68, 0)))
    b.add(mat('sand', '#d8c7a4', 0.95, normal_img='db_stone_n', tile=0.08), box(0.63, 0.04, 0.27, (0, 0.531, 0)))
    b.add(mat('tank_trim', '#1b1b1b', 0.35), box(0.68, 0.025, 0.32, (0, 0.9125, 0), r=0.006), box(0.68, 0.02, 0.32, (0, 0.508, 0), r=0.004))
    weed = mat('weed', '#2f9e4f', 0.6, double=True)
    for i in range(6):
        b.add(weed, slab([(-0.01, 0), (0.01, 0), (0.005, 0.18 + (i % 3) * 0.04), (-0.005, 0.15)], 0.002, (-0.28 + i * 0.03 + (0.45 if i > 2 else 0), 0.54, -0.08 + (i % 2) * 0.06), (0, i, math.sin(i) * 0.2)))
    b.add(mat('tank_rock', '#7a756e', 0.8, normal_img='db_stone_n', tile=0.05), sph(0.04, (0.1, 0.555, -0.06), (1.4, 0.8, 1), 14, 8))
    for i, col in enumerate(('#ff7a1a', '#ffd21f', '#3d8bff')):
        p = (0, 0.62 + i * 0.07, -0.06 + i * 0.06)
        b.pivot(2 * i, M3(p))
        m = mat(f'fish{i}', col, 0.2, coat=0.6)
        b.add(m, sph(0.025, p, (1.5, 1, 0.5), 14, 8), cone(0.018, 0.03, (p[0] - 0.045, p[1], p[2]), (0, 0, H), 4), fx=2 * i)
        b.add(BLACK_PL, sph(0.004, (p[0] + 0.025, p[1] + 0.006, p[2] + 0.009), u=8, v=5), sph(0.004, (p[0] + 0.025, p[1] + 0.006, p[2] - 0.009), u=8, v=5), fx=2 * i)
    return b.done()


def pet_rock():
    b = Build('pet_rock', 'Pet rock with googly eyes, 9 cm.', ao=128)
    ico = bmesh.new()
    bmesh.ops.create_icosphere(ico, subdivisions=3, radius=0.035)
    displace(ico, lambda c: Vector((c.x * 1.3, c.y * 0.8, c.z)) * (1 + 0.08 * math.sin(c.x * 140 + c.y * 70) * math.cos(c.z * 120)))
    b.add(mat('rock', '#8a8580', 0.8, normal_img='db_stone_n', tile=0.03), xf(ico, M3((0, 0.028, 0))))
    for s in (-1, 1):
        b.add(WHITE_PL, sph(0.009, (s * 0.013, 0.042, 0.03), (1, 1, 0.5), 14, 8))
        b.add(BLACK_PL, sph(0.0045, (s * 0.013 + 0.0014, 0.0402, 0.0337), (1, 1, 0.4), 10, 6))
    return b.done()


def flytrap():
    b = Build('flytrap', 'Venus flytrap in a glazed pot, 0.2 m. FX0..FX2 = the three trap heads (sway nodes).', ao=128)
    pot(b, 0.045, 0.07, '#5b7c99')
    green = mat('trap_green', '#6aa84f', 0.6)
    red = mat('trap_red', '#c0392b', 0.7, double=True)
    for i in range(3):
        a = i / 3 * PI * 2
        P = M3((math.cos(a) * 0.015, 0.07, math.sin(a) * 0.015), (math.sin(a) * 0.4, 0, -math.cos(a) * 0.4))
        b.add(STEM, xf(cyl(0.003, 0.004, 0.09, (0, 0.045, 0), seg=8), P))
        T = P @ M3((0, 0.1, 0))
        b.pivot(i, T)
        for s in (-1, 1):
            L = T @ M3((0, 0, 0), (0, 0 if s > 0 else PI, s * 0.5), (1, 1, 0.5))
            outer = half_shell(0.02, 0.0025)
            b.add(green, xf(outer[0], L), fx=i)
            b.add(red, xf(outer[1], L), fx=i)
            teeth = [cone(0.0012, 0.008, (math.cos(t) * 0.02, math.sin(t) * 0.02 + 0.0, 0.0), (0, 0, t - H), 4) for t in np.linspace(0.3, PI - 0.3, 7)]
            b.add(green, *[xf(tb, L) for tb in teeth], fx=i)
    return b.done()


def half_shell(r, th):
    """Clam lobe (z >= 0 half of a sphere): outer shell and a slightly smaller inner shell facing inward."""
    o = bm_sphere(r, 12, 8)
    bmesh.ops.bisect_plane(o, geom=list(o.verts) + list(o.edges) + list(o.faces), plane_co=(0, 0, 0), plane_no=(0, 0, 1), clear_inner=True)
    i = o.copy()
    k = (r - th) / r
    xf(i, Matrix.Diagonal(Vector((k, k, k, 1))))
    return o, i


def pot(b, r, h, color):
    b.add(mat('pot_' + color[1:], color, 0.18, coat=0.6), lathe([(0, 0.0), (r * 0.72, 0), (r * 0.8, 0.02), (r, h * 0.92), (r * 1.07, h * 0.93), (r * 1.07, h), (r * 0.92, h), (r * 0.9, h * 0.94), (0, h * 0.94)], seg=28))
    b.add(SOIL, cyl(r * 0.895, r * 0.895, 0.01, (0, h * 0.94, 0), seg=28))


def sunflower():
    b = Build('sunflower', 'Sunflower in a soup tin, 0.33 m.', ao=128)
    b.add(mat('tin', '#c8ccd2', 0.25, 1.0), lathe([(0, 0), (0.033, 0), (0.035, 0.003), (0.035, 0.087), (0.033, 0.09), (0.031, 0.088), (0.0, 0.088)], seg=28))
    b.add(mat('tin_label', '#d93a2b', 0.6), cyl(0.0366, 0.0366, 0.05, (0, 0.045, 0), seg=28, caps=False))
    b.add(STEM, tube([(0, 0.085, 0), (0.005, 0.18, 0), (0, 0.26, 0.02), (0, 0.28, 0.025)], 0.004, 5, 6))
    b.add(LEAF, slab([(0, 0), (0.04, 0.02), (0.05, 0.035), (0.01, 0.015)], 0.002, (0.0, 0.15, 0)))
    hd = M3((0, 0.28, 0.025), (-0.35, 0, 0))
    b.add(mat('seed', '#5a3417', 0.9, normal_img='db_stone_n', tile=0.01), xf(cyl(0.025, 0.025, 0.012, (0, 0, 0), (H, 0, 0), 24, r=0.003), hd))
    petal = mat('petal', '#f6c90e', 0.6)
    for i in range(14):
        a = i / 14 * PI * 2
        b.add(petal, xf(sph(0.016, (math.cos(a) * 0.038, math.sin(a) * 0.038, -0.002), (0.45, 1.1, 0.12), 8, 6, (0, 0, a - H)), hd))
    return b.done()


def goldfish_bowl():
    b = Build('goldfish_bowl', 'Goldfish bowl, 0.16 m. FX0 = the goldfish (swim node).', ao=0)
    b.add(mat('bowl_glass', '#e8fbff', 0.02, trans=1.0, ior=1.45, double=True), lathe([(0.0, 0.0), (0.03, 0), (0.07, 0.04), (0.08, 0.08), (0.07, 0.13), (0.05, 0.15), (0.055, 0.155), (0.05, 0.152)], seg=36))
    b.add(mat('bowl_water', '#7fd4ff', 0.05, trans=0.85, ior=1.33), lathe([(0, 0.006), (0.028, 0.006), (0.066, 0.04), (0.075, 0.08), (0.066, 0.12), (0.0, 0.12)], seg=36))
    b.add(mat('gravel', '#e09a5a', 0.9, normal_img='db_stone_n', tile=0.02), cyl(0.04, 0.04, 0.012, (0, 0.014, 0), seg=24))
    o = mat('goldfish', '#ff7a1a', 0.2, coat=0.6)
    b.pivot(0, M3((0, 0.075, 0)))
    b.add(o, sph(0.016, (0, 0.075, 0), (1.4, 1, 0.6), 14, 8), cone(0.012, 0.02, (-0.026, 0.075, 0), (0, 0, H), 4), fx=0)
    b.add(BLACK_PL, sph(0.0025, (0.015, 0.078, 0.0065), u=6, v=4), sph(0.0025, (0.015, 0.078, -0.0065), u=6, v=4), fx=0)
    return b.done()


def office_palm():
    b = Build('office_palm', 'Office palm in a cream glazed pot, 1.0 m.', ao=256)
    pot(b, 0.13, 0.26, '#e8e4dc')
    for i in range(5):
        b.add(BARK, cyl(0.025 - i * 0.002, 0.03 - i * 0.002, 0.13, (math.sin(i) * 0.01, 0.32 + i * 0.12, 0), seg=10, r=0.004))
    for i in range(8):
        F = M3((0, 0.88, 0), (0, i / 8 * PI * 2, 0))
        fr = [(0, 0, 0), (0.15, 0.08, 0), (0.32, 0.0, 0), (0.4, -0.16, 0)]
        b.add(mat('frond_stem', '#4a7a2a', 0.6), xf(tube(fr, 0.004, 4, 5), F))
        for k in range(6):
            x = 0.06 + k * 0.055
            b.add(LEAF, xf(slab([(-0.004, 0), (0.04, 0.015), (0.08, 0)], 0.002, (x, curve_y(fr, x), 0), (H - 0.3, 0, -0.2 - k * 0.1)), F))
    return b.done()


def cat_bed():
    b = Build('cat_bed', 'Round plush cat bed, 0.58 m.')
    b.add(mat('bed_rim', '#7a8794', 0.95, normal_img='db_fabric_n', tile=0.06, sheen=1.0), torus(0.22, 0.07, (0, 0.07, 0), (H, 0, 0), 48, 14))
    b.add(mat('bed_cushion', '#d9d4cb', 0.95, normal_img='db_fabric_n', tile=0.06, sheen=1.0),
          lathe([(0, 0.005), (0.19, 0.005), (0.2, 0.02), (0.2, 0.05), (0.15, 0.058), (0.0, 0.06)], seg=40))
    b.add(mat('bed_paw', '#9aa5b0', 0.95, sheen=1.0), cyl(0.03, 0.03, 0.006, (0.08, 0.06, 0.04), seg=16, r=0.002), cyl(0.02, 0.02, 0.006, (0.04, 0.06, 0.1), seg=16, r=0.002))
    return b.done()


def glow_shroom():
    b = Build('glow_shroom', 'Glowing mushroom cluster on a soil mound, 0.13 m. Caps use the FXMAT0 glow material (fx[0] pulse).', ao=128)
    b.add(SOIL, sph(0.06, (0, 0.0, 0), (1, 0.35, 1), 20, 10))
    stem = mat('shroom_stem', '#f2efe6', 0.25, coat=0.6)
    cap = glow('shroom_cap_FXMAT0', '#5cf2ff', 1.4)
    for x, z, h, r in ((0, 0, 0.12, 0.045), (0.04, 0.025, 0.07, 0.028), (-0.035, 0.02, 0.05, 0.022)):
        b.add(stem, cyl(r * 0.3, r * 0.4, h, (x, h / 2, z), seg=12))
        arc = [(r * math.cos(t), r * math.sin(t)) for t in np.linspace(0, H, 7)]
        b.add(cap, lathe([(0, 0)] + arc[:-1] + [(0, r)], (x, h - 0.003, z), seg=24))
    return b.done()


def ant_farm():
    b = Build('ant_farm', 'Ant farm: green frame, sand with tunnels, glass, 0.2 m.', ao=128)
    g = mat('ant_green', '#3aa35a', 0.35, coat=0.4)
    b.add(g, box(0.2, 0.02, 0.05, (0, 0.01, 0), r=0.004), box(0.2, 0.012, 0.022, (0, 0.196, 0), r=0.003))
    b.add(mat('ant_sand', '#c9a46a', 1.0, normal_img='db_stone_n', tile=0.03), box(0.18, 0.14, 0.012, (0, 0.09, 0)))
    b.add(mat('ant_top', '#e8d8b0', 0.95), box(0.18, 0.03, 0.013, (0, 0.175, 0)))
    b.add(mat('tunnel', '#6b4a2a', 0.95), tube([(-0.07, 0.15, 0.004), (-0.05, 0.1, 0.004), (0.0, 0.08, 0.004), (0.05, 0.05, 0.004), (0.07, 0.11, 0.004)], 0.004, 5, 6))
    b.add(BLACK_PL, *[sph(0.002, (-0.06 + i * 0.024, 0.06 + math.sin(i * 2) * 0.04, 0.0075), u=6, v=4) for i in range(6)])
    b.add(GLASS, box(0.2, 0.172, 0.02, (0, 0.105, 0)))
    return b.done()


def gold_toilet():
    b = Build('gold_toilet', 'Solid gold toilet, 0.79 m tall.', ao=512)
    b.add(GOLD, lathe([(0, 0), (0.1, 0), (0.11, 0.015), (0.075, 0.08), (0.07, 0.205), (0.0, 0.205)], (0, 0, 0.06), 32))
    b.add(GOLD, lathe([(0.0, 0.2), (0.12, 0.22), (0.18, 0.33), (0.19, 0.4), (0.16, 0.405), (0.15, 0.39), (0.1, 0.3), (0, 0.29)], (0, 0, 0.06), 36, scale=(1, 1, 1.25)))
    b.add(GOLD_SATIN, torus(0.15, 0.022, (0, 0.42, 0.065), (H, 0, 0), 40, 10, scale=(1, 1.25, 1)))
    b.add(GOLD, box(0.36, 0.33, 0.17, (0, 0.58, -0.17), r=0.03, seg=3), box(0.38, 0.03, 0.19, (0, 0.76, -0.17), r=0.01))
    b.add(CHROME, box(0.05, 0.015, 0.02, (0.12, 0.7, -0.08), r=0.004))
    b.add(GOLD_SATIN, box(0.34, 0.02, 0.38, (0, 0.6, -0.05), (-1.35, 0, 0), r=0.008))
    return b.done()


def diamond_weight():
    b = Build('diamond_weight', 'Giant diamond paperweight on a velvet cushion, 0.12 m.', ao=128)
    b.add(mat('cushion', '#8c1c2c', 0.9, normal_img='db_fabric_n', tile=0.05, sheen=1.0), box(0.12, 0.035, 0.12, (0, 0.0175, 0), r=0.015, seg=3))
    b.add(GOLD, *[sph(0.007, (x, 0.035, z), u=10, v=6) for x, z in ((-0.05, -0.05), (0.05, -0.05), (-0.05, 0.05), (0.05, 0.05))])
    gem = mat('diamond', '#eaf6ff', 0.0, trans=1.0, ior=2.4)
    b.add(gem, lathe([(0, 0.033), (0.045, 0.1025), (0.03, 0.1175), (0, 0.1175)], seg=8), shade=1)
    return b.done()


def caviar_tin():
    b = Build('caviar_tin', 'Open caviar tin with gold trim and a mother-of-pearl spoon, 0.12 m.', ao=128)
    blue = mat('tin_blue', '#24406b', 0.3, 1.0)
    b.add(blue, lathe([(0, 0), (0.049, 0), (0.05, 0.002), (0.05, 0.03), (0.047, 0.03), (0.047, 0.004), (0, 0.004)], seg=40))
    b.add(mat('caviar', '#1a1a1a', 0.15, coat=1.0, normal_img='db_stone_n', tile=0.01), cyl(0.0468, 0.0468, 0.024, (0, 0.016, 0), seg=40))
    b.add(GOLD, torus(0.0508, 0.0026, (0, 0.0295, 0), (H, 0, 0), 40, 6))
    L = M3((0, 0.03, -0.05), (-1.2, 0, 0))
    b.add(blue, xf(cyl(0.052, 0.052, 0.006, (0, 0, 0.05), seg=40, r=0.002), L))
    b.add(GOLD, xf(cyl(0.03, 0.03, 0.009, (0, 0, 0.05), seg=28, r=0.002), L))
    b.add(mat('pearl', '#f4eee6', 0.2, coat=1.0), box(0.008, 0.003, 0.07, (0.065, 0.0015, 0.0), (0, 0.3, 0), r=0.001), sph(0.012, (0.0715, 0.003, 0.04), (1, 0.25, 1.3), 12, 6, (0, 0.3, 0)))
    return b.done()


BAR_ROT = math.radians(50)


def gold_bars():
    b = Build('gold_bars', 'Pyramid of six gold bars, 0.42 m.', ao=256)
    gold = mat('bar_gold', '#f2c14e', 0.22, 1.0)
    for (x, y) in [(-0.14 + i * 0.14, 0) for i in range(3)] + [(-0.07 + i * 0.14, 0.05) for i in range(2)] + [(0, 0.1)]:
        bb = bm_cyl(0.075, 0.05, 4, r2=0.06)
        bb = bev(bb, 0.004, 2, 20)
        # long thin ingots turned ~50 degrees so the pyramid fills the recipe's 0.57 x 0.29 m footprint
        b.add(gold, xf(bb, M3((x, y + 0.025 + (0.0005 if y else 0), 0), (0, BAR_ROT, 0), (2.13 * 0.999, 1, 0.6)), ZY), shade=20)
    return b.done()


def juice_tower():
    b = Build('juice_tower', 'Champagne-coupe tower of grape juice on a chrome tray, 0.32 m.', ao=0)
    b.add(CHROME, cyl(0.16, 0.16, 0.01, (0, 0.005, 0), seg=48, r=0.003))
    glass = mat('coupe', '#ffffff', 0.02, trans=1.0, ior=1.5)
    juice = mat('juice', '#6b1f5a', 0.05, coat=1.0)
    lv = [[(-0.09, -0.05), (0, -0.05), (0.09, -0.05), (-0.045, 0.05), (0.045, 0.05), (0, 0.12)], [(-0.045, -0.02), (0.045, -0.02), (0, 0.06)], [(0, 0.01)]]
    for i, row in enumerate(lv):
        for x, z in row:
            y, z = 0.01 + i * 0.077, z - 0.02
            b.add(glass, lathe([(0, 0), (0.02, 0), (0.02, 0.003), (0.003, 0.006), (0.003, 0.052), (0.035, 0.06), (0.045, 0.075), (0.043, 0.076), (0.034, 0.062), (0.003, 0.055), (0, 0.055)], (x, y, z), 14))
            b.add(juice, cyl(0.038, 0.012, 0.012, (x, y + 0.065, z), seg=14))
    return b.done()


def velvet_throne():
    b = Build('velvet_throne', 'Gold and red velvet throne, 1.46 m tall, 0.74 m wide.', ao=512)
    gold = GOLD_SATIN
    velvet = mat('throne_velvet', '#7a0f24', 0.9, normal_img='db_fabric_n', tile=0.06, sheen=1.0)
    for x, z in ((-0.3, -0.25), (0.3, -0.25), (-0.3, 0.25), (0.3, 0.25)):
        b.add(gold, lathe([(0, 0), (0.03, 0), (0.04, 0.05), (0.025, 0.2), (0.035, 0.38), (0.0, 0.38)], (x, 0, z), 16))
    b.add(velvet, box(0.7, 0.12, 0.62, (0, 0.44, 0), r=0.05, seg=3))
    b.add(gold, box(0.72, 0.04, 0.64, (0, 0.38, 0), r=0.01))
    b.add(velvet, slab([(-0.33, 0), (0.33, 0), (0.35, 0.65), (0.2, 0.8), (0, 0.86), (-0.2, 0.8), (-0.35, 0.65)][::-1], 0.1, (0, 0.48, -0.27), r=0.025, seg=2))
    b.add(gold, tube([(-0.36, 0.5, -0.24), (-0.37, 1.1, -0.22), (-0.22, 1.29, -0.22), (0, 1.36, -0.22), (0.22, 1.29, -0.22), (0.37, 1.1, -0.22), (0.36, 0.5, -0.24)], 0.025, 6, 12))
    for s in (-1, 1):
        b.add(velvet, box(0.08, 0.06, 0.6, (s * 0.36, 0.66, 0), r=0.025))
        b.add(gold, cyl(0.02, 0.02, 0.2, (s * 0.36, 0.55, 0.26), seg=12), sph(0.035, (s * 0.36, 0.67, 0.3), u=14, v=8))
    for i in range(5):
        b.add(gold, cone(0.025, 0.08, (-0.12 + i * 0.06, 1.42 - abs(i - 2) * 0.02, -0.22), seg=8))
    b.add(glow('ruby', '#ff2030', 1.0), sph(0.025, (0, 1.32, -0.2), u=12, v=8))
    return b.done()


def abstract_statue():
    b = Build('abstract_statue', 'Marble plinth with a torus-knot sculpture and gold orb, 0.97 m.', ao=512)
    marble = mat('marble', None, 0.25, color_img='db_marble_c', tile=0.4, coat=0.5)
    b.add(marble, box(0.36, 0.46, 0.36, (0, 0.27, 0), r=0.01))
    b.add(mat('plinth_base', '#2a2a2a', 0.6, normal_img='db_stone_n', tile=0.2), box(0.4, 0.04, 0.4, (0, 0.02, 0), r=0.01))
    R, p, q = 0.12, 2, 3
    pts = []
    for k in range(160):
        u = k / 160 * p * math.tau
        cs = math.cos(q / p * u)
        pts.append((R * (2 + cs) * 0.5 * math.cos(u), R * (2 + cs) * math.sin(u) * 0.5 + 0.72, R * math.sin(q / p * u) * 0.5))
    b.add(marble, ring_tube(pts, 0.035, 12))
    b.add(GOLD, sph(0.05, (0.0, 0.92, 0), u=20, v=12), box(0.12, 0.03, 0.004, (0, 0.42, 0.181), r=0.001))
    return b.done()


def money_plant():
    b = Build('money_plant', 'Money tree in a yellow pot, 0.95 m. FX0 = the swaying crown (branches + bills).', ao=256)
    pot(b, 0.12, 0.22, '#e8b730')
    b.add(BARK, tube([(0, 0.2, 0), (0.02, 0.45, 0), (-0.02, 0.65, 0)], 0.02, 6, 8))
    cash = mat('cash', '#7fb36e', 0.85, double=True)
    b.pivot(0, M3((0, 0.6, 0)))
    for i in range(6):
        Bm = M3((0, 0.6, 0), (0, i / 6 * PI * 2, 0))
        br = [(0.012 + i * 0.001, 0.002 * i, 0), (0.12, 0.08, 0), (0.24, 0.1, 0)]
        b.add(BARK, xf(tube(br, 0.008, 4, 6), Bm), fx=0)
        for k in range(5):
            sgn = 1 if k % 2 else -1
            x = 0.06 + k * 0.045
            b.add(cash, xf(box(0.07, 0.002, 0.032, (x, curve_y(br, x), sgn * 0.006), (0.3 * sgn, k, 0.4)), Bm), fx=0)
    return b.done()


def indoor_jetski():
    b = Build('indoor_jetski', 'Jet ski parked indoors, 1.35 m long.', ao=512)
    hull = mat('hull', '#f2f4f7', 0.2, coat=1.0)
    teal = mat('hull_teal', '#11a3b5', 0.2, coat=1.0)
    b.add(hull, box(1.1, 0.22, 0.44, (0, 0.13, 0), r=0.08, seg=3), cyl(0.0, 0.11, 0.4, (0.749, 0.13, 0), (0, 0, -H), 24))
    b.buckets[(hull, None, 40)][-1] = xf(b.buckets[(hull, None, 40)][-1], M3((0.749, 0.13, 0)), Matrix.Diagonal(Vector((1, 1, 2, 1))), M3((-0.749, -0.13, 0)))
    b.add(teal, box(0.9, 0.08, 0.4, (0, 0.27, 0), r=0.035))
    b.add(mat('seat', '#1b1b1b', 0.55, normal_img='db_leather_n', tile=0.2), box(0.5, 0.1, 0.24, (-0.15, 0.35, 0), r=0.04, seg=3))
    b.add(mat('jet_metal', '#333333', 0.4, 1.0), cyl(0.03, 0.03, 0.18, (0.3, 0.38, 0), (0, 0, -0.5), 16))
    b.add(mat('bars', '#222222', 0.3, 1.0), tube([(0.35, 0.47, -0.22), (0.36, 0.48, 0), (0.35, 0.47, 0.22)], 0.012, 6, 8))
    b.add(RUBBER, *[capsule(0.016, 0.06, (0.35, 0.47, s * 0.22), (H, 0, 0)) for s in (-1, 1)])
    b.add(mat('windshield', '#9fd8ff', 0.03, trans=0.9, ior=1.45), slab([(0, 0), (0.2, 0), (0.08, 0.14)][::-1], 0.24, (0.42, 0.3, 0), r=0.008))
    b.add(mat('skid', '#2a2a2a', 0.4, 1.0), box(0.06, 0.04, 0.46, (-0.53, 0.06, 0), r=0.01))
    return b.done()


def personal_atm():
    b = Build('personal_atm', 'Personal ATM, 1.54 m: steel body, keypad, card slot, lit sign. Screen (pulse) stays procedural.', ao=512)
    body = mat('atm_body', '#3a4150', 0.35, 1.0)
    b.add(body, box(0.5, 1.4, 0.42, (0, 0.7, 0), r=0.02))
    b.add(mat('atm_panel', '#555c6b', 0.3, 1.0), box(0.44, 0.5, 0.06, (0, 1.0, 0.22), (-0.2, 0, 0), r=0.01))
    key = mat('atm_key', '#c9ccd1', 0.3, 1.0)
    for r in range(4):
        for c in range(3):
            b.add(key, box(0.03, 0.006, 0.022, (-0.035 + c * 0.035, 0.845, 0.25 + r * 0.025), r=0.002))
    b.add(mat('keyshelf', '#2c313c', 0.4, 1.0), box(0.16, 0.012, 0.15, (0, 0.836, 0.28), r=0.003))
    b.add(BLACK_MATTE, box(0.14, 0.012, 0.02, (0.13, 0.92, 0.25)), box(0.22, 0.02, 0.03, (0, 0.68, 0.215), r=0.004))
    b.add(glow('atm_sign', '#3dff8a', 1.5), box(0.46, 0.12, 0.04, (0, 1.46, 0.0), r=0.01))
    return b.done()


def pumpkin():
    b = Build('pumpkin', 'Jack-o-lantern, 0.24 m. Carved face uses the FXMAT0 glow material (fx[0] flicker).', ao=256)
    pk = bm_sphere(0.108, 32, 16)

    def rib(c):
        a = math.atan2(c.y, c.x)
        k = 1 - 0.07 * abs(math.sin(a * 4)) ** 0.6
        return Vector((c.x * k, c.y * k, c.z * 0.787))
    displace(pk, rib)
    b.add(mat('pumpkin', '#f07a12', 0.5, coat=0.2), xf(pk, M3((0, 0.1, 0)), ZY))
    b.add(mat('pk_stem', '#4f6b2a', 0.8), tube([(0, 0.15, 0), (0, 0.19, 0), (0.005, 0.21, 0), (0.025, 0.23, 0)], 0.012, 4, 8))
    face = glow('pk_face_FXMAT0', '#ffb84a', 2.2)
    for sx in (-1, 1):
        b.add(face, slab([(-0.02, 0), (0.02, 0), (0, 0.03)], 0.006, (sx * 0.04, 0.12, 0.092), (0, sx * 0.25, 0), r=0))
    b.add(face, slab([(-0.06, 0), (-0.03, -0.015), (0, 0), (0.03, -0.015), (0.06, 0), (0.04, -0.035), (-0.04, -0.035)], 0.006, (0, 0.08, 0.1), r=0))
    return b.done()


def tiny_tree():
    b = Build('tiny_tree', 'Tiny Christmas tree in a red pot, 0.28 m. Bulbs (hue) stay procedural.', ao=128)
    b.add(mat('tree_pot', '#b3261e', 0.35, coat=0.6), lathe([(0, 0), (0.032, 0), (0.04, 0.05), (0.042, 0.05), (0.042, 0.054), (0.0, 0.054)], seg=24))
    b.add(mat('trunk', '#5a3920', 0.8), cyl(0.008, 0.008, 0.04, (0, 0.07, 0), seg=8))
    green = mat('fir', '#2f6b3a', 0.8, normal_img='db_stone_n', tile=0.02)
    for i in range(3):
        c = bm_cyl(0.075 - i * 0.018, 0.09, 24, r2=0.0)
        displace(c, lambda v: Vector((v.x * (1 + 0.1 * math.sin(math.atan2(v.y, v.x) * 12)), v.y * (1 + 0.1 * math.sin(math.atan2(v.y, v.x) * 12)), v.z)))
        b.add(green, xf(c, M3((0, 0.1 + i * 0.055, 0)), ZY))
    b.add(glow('star', '#ffd84a', 1.6), slab(star_pts(0.022, 0.01), 0.006, (0, 0.262, 0), r=0.0015))
    return b.done()


def foam_snowman():
    b = Build('foam_snowman', 'Foam snowman with scarf, hat and stick arms, 0.77 m.', ao=256)
    foam = mat('foam', '#f7f8fa', 0.95, normal_img='db_stone_n', tile=0.08)
    b.add(foam, sph(0.16, (0, 0.15, 0), u=22, v=12), sph(0.12, (0, 0.4, 0), u=20, v=11), sph(0.09, (0, 0.6, 0), u=18, v=10))
    coal = mat('coal', '#151515', 0.7)
    b.add(coal, *[sph(0.01, (s * 0.03, 0.63, 0.081), u=8, v=6) for s in (-1, 1)], *[sph(0.012, (0, 0.36 + i * 0.06, math.sqrt(0.12 ** 2 - (i * 0.06 - 0.04) ** 2) + 0.004), u=8, v=6) for i in range(3)])
    b.add(mat('carrot', '#ff7a1a', 0.7), cone(0.014, 0.08, (0, 0.6, 0.12), (H, 0, 0), 12))
    scarf = mat('scarf', '#c0262e', 0.95, normal_img='db_fabric_n', tile=0.04, sheen=1.0)
    b.add(scarf, torus(0.085, 0.022, (0, 0.52, 0), (H, 0, 0), 32, 10), box(0.04, 0.15, 0.015, (0.05, 0.44, 0.09), (0, 0, 0.2), r=0.005))
    b.add(mat('arm', '#5a3920', 0.9), *[tube([(s * 0.08, 0.42, 0), (s * 0.2, 0.5, 0), (s * 0.26, 0.56, 0.02)], 0.007, 4, 6) for s in (-1, 1)])
    b.add(coal, cyl(0.065, 0.065, 0.008, (0, 0.68, 0), seg=24, r=0.002), cyl(0.045, 0.045, 0.09, (0, 0.725, 0), seg=24, r=0.003))
    return b.done()


def spotted_egg():
    b = Build('spotted_egg', 'Giant spotted egg, 0.34 m (rocks on its own).', ao=256)
    b.add(mat('shell', '#f3e6cf', 0.25, coat=0.5), lathe([(0, 0), (0.09, 0.03), (0.13, 0.12), (0.12, 0.22), (0.07, 0.31), (0.0, 0.34)], seg=40))
    spot = mat('spot', '#4aa37a', 0.25, coat=0.5)
    for i in range(18):
        y = 0.05 + (i % 6) * 0.045
        r = 0.09 + y * 0.35 if y < 0.12 else 0.13 - (y - 0.12) * 0.45
        a = i * 2.39
        sz = 0.018 + (i % 3) * 0.005
        d = sph(sz, (0, 0, 0), (1, 1, 0.25), 8, 6)
        # face outward (three's lookAt points +Z at the axis; same disc either way)
        xf(d, M3((math.cos(a) * (r + 0.002), y, math.sin(a) * (r + 0.002)), (0, H - a, 0)))
        b.add(spot, d)
    return b.done()


def heart_balloon():
    b = Build('heart_balloon', 'Foil heart balloon on a ribbon with a gold weight, 0.71 m (floats).', ao=0)
    red = mat('balloon', '#e0203a', 0.15, 0.3, coat=1.0)
    b.add(red, slab(heart_pts(0.16), 0.16, (0, 0.55, 0), (0, 0, PI), r=0.05, seg=4), cone(0.012, 0.02, (0, 0.41, 0), seg=12))
    b.add(mat('ribbon', '#f5f5f5', 0.6), tube([(0, 0.405, 0), (0.02, 0.28, 0.01), (-0.01, 0.14, 0), (0, 0.018, 0)], 0.0015, 6, 5))
    b.add(GOLD, cyl(0.015, 0.018, 0.02, (0, 0.01, 0), seg=16, r=0.002))
    return b.done()


def popper_crate():
    b = Build('popper_crate', 'Wooden crate of party poppers, 0.36 m.', ao=256)
    for i in range(3):
        for z in (-0.14, 0.14):
            b.add(WOOD, box(0.36, 0.06, 0.015, (0, 0.04 + i * 0.075, z), r=0.002))
        for x in (-0.17, 0.17):
            b.add(WOOD, box(0.015, 0.06, 0.265, (x, 0.04 + i * 0.075, 0), r=0.002))
    b.add(WOOD, box(0.33, 0.01, 0.27, (0, 0.005, 0)))
    b.add(mat('straw', '#d9c48a', 0.95, normal_img='db_stone_n', tile=0.03), box(0.325, 0.19, 0.265, (0, 0.105, 0)))
    cols = ['#ff3d7f', '#3dd5ff', '#ffd23d', '#7a3dff', '#3dff8a']
    for i in range(7):
        b.add(mat('popper' + str(i % 5), cols[i % 5], 0.35, coat=0.6), cone(0.025, 0.12, (-0.11 + (i % 4) * 0.07, 0.24, -0.06 + (i // 4) * 0.1), (PI + math.sin(i) * 0.3, 0, math.cos(i) * 0.3), 16))
    b.add(mat('label', '#e03a2a', 0.8), slab([(-0.08, 0), (0.08, 0), (0.08, 0.06), (-0.08, 0.06)], 0.004, (0, 0.09, 0.149)))
    return b.done()


def party_hats():
    b = Build('party_hats', 'Stack of six party hats, 0.25 m.', ao=128)
    cols = ['#ff3d7f', '#3dd5ff', '#ffd23d', '#7a3dff', '#3dff8a', '#ff8a3d']
    for i, (x, y, z) in enumerate([(-0.06, 0, 0), (0, 0, 0), (0.06, 0, 0), (-0.03, 0.075, 0), (0.03, 0.075, 0), (0, 0.15, 0)]):
        b.add(mat('hat' + str(i), cols[i], 0.6), cyl(0.0, 0.03 - 0.0003 * i, 0.09, (x, y + 0.045, z), seg=20))
        b.add(mat('pompom', '#ffffff', 0.95, sheen=1.0), sph(0.01, (x, y + 0.093, z), u=10, v=6))
    return b.done()


def plastic_roast():
    b = Build('plastic_roast', 'Plastic roast chicken on a plate with peas, 0.24 m.', ao=128)
    b.add(mat('plate', '#fafafa', 0.2, coat=0.8), lathe([(0, 0), (0.09, 0), (0.12, 0.013), (0.12, 0.015), (0.09, 0.006), (0, 0.006)], seg=32))
    skin = mat('roast', '#b8702c', 0.25, coat=1.0)
    b.add(skin, sph(0.07, (0, 0.055, 0), (1.3, 0.8, 1), 18, 10))
    for s in (-1, 1):
        b.add(skin, capsule(0.022, 0.05, (0.07, 0.05, s * 0.045), (0, 0, -1.1)))
        b.add(mat('bone', '#f4efe6', 0.3), sph(0.012, (0.11, 0.075, s * 0.045), u=10, v=6))
    b.add(mat('pea', '#3f8f4a', 0.5), *[sph(0.014, (math.cos(i * 1.3) * 0.095, 0.02, math.sin(i * 1.3) * 0.095), u=10, v=6) for i in range(5)])
    return b.done()


def cauldron():
    b = Build('cauldron', 'Witch cauldron on three legs, 0.35 m. Bubbling goo (glow, pulse) stays procedural.', ao=256)
    iron = mat('iron', '#232325', 0.55, 1.0, normal_img='db_stone_n', tile=0.1)
    for i in range(3):
        a = i / 3 * PI * 2
        b.add(iron, cyl(0.015, 0.012, 0.085, (math.cos(a) * 0.14, 0.0425, math.sin(a) * 0.14), seg=10))
    b.add(iron, lathe([(0.0, 0.06), (0.12, 0.08), (0.2, 0.16), (0.2, 0.26), (0.16, 0.33), (0.18, 0.345), (0.17, 0.35), (0.15, 0.33), (0.13, 0.305), (0.0, 0.305)], seg=36))
    for s in (-1, 1):
        b.add(iron, torus(0.03, 0.005, (s * 0.2, 0.3, 0), (0, H, 0), 16, 6))
    return b.done()


def creepy_doll():
    b = Build('creepy_doll', 'Porcelain doll in a purple dress, 0.22 m (hops on its own).', ao=128)
    b.add(mat('dress', '#6a3a7a', 0.9, normal_img='db_fabric_n', tile=0.03, sheen=1.0), lathe([(0, 0.01), (0.06, 0.01), (0.055, 0.02), (0.03, 0.1), (0.022, 0.12), (0.0, 0.122)], seg=28))
    b.add(mat('petticoat', '#f2efe6', 0.9, sheen=1.0), cyl(0.062, 0.062, 0.015, (0, 0.008, 0), seg=28, r=0.003))
    porcelain = mat('porcelain', '#f6efe8', 0.2, coat=0.8)
    b.add(porcelain, sph(0.042, (0, 0.16, 0), u=16, v=10))
    b.add(mat('hair', '#4a2a18', 0.8), sph(0.045, (0, 0.17, -0.012), (1, 1, 0.9), 16, 10))
    for s in (-1, 1):
        b.add(mat('doll_eye', '#111111', 0.05, coat=1.0), sph(0.007, (s * 0.015, 0.165, 0.037), u=10, v=6))
        b.add(mat('blush', '#f2a0a0', 0.8), sph(0.008, (s * 0.024, 0.15, 0.0335), (1, 0.6, 0.4), 10, 6))
        b.add(porcelain, capsule(0.008, 0.04, (s * 0.035, 0.08, 0.01), (0, 0, s * 0.3), 10))
    b.add(mat('lips', '#b3261e', 0.4), sph(0.004, (0, 0.142, 0.0395), u=8, v=5))
    return b.done()


ASSETS = {f.__name__: f for f in (
    velvet_rope, tiny_podium, lava_ocean, lava_cosmic, disco_ball, plasma_orb, retro_console, robo_vac, walkie_talkies, mood_cube,
    typewriter, landline, bonsai, fish_tank, pet_rock, flytrap, sunflower, goldfish_bowl, office_palm, cat_bed, glow_shroom, ant_farm,
    gold_toilet, diamond_weight, caviar_tin, gold_bars, juice_tower, velvet_throne, abstract_statue, money_plant, indoor_jetski,
    personal_atm, pumpkin, tiny_tree, foam_snowman, spotted_egg, heart_balloon, popper_crate, party_hats, plastic_roast, cauldron,
    creepy_doll)}
# hero pieces (up to 5000 tris)
BIG = {'typewriter', 'juice_tower', 'foam_snowman', 'velvet_rope', 'fish_tank', 'gold_toilet', 'velvet_throne', 'abstract_statue', 'indoor_jetski', 'personal_atm', 'office_palm', 'money_plant'}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--only', default='')
    ap.add_argument('--no-qa', action='store_true')
    ap.add_argument('--review', default='')
    args = ap.parse_args(sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else sys.argv[1:])
    OUT.mkdir(parents=True, exist_ok=True)
    C.make_images()
    C.bake_tiles()
    prep_textures()
    man = json.loads(MANIFEST.read_text()) if MANIFEST.exists() else {}
    assets_m = man.get('assets', {})
    for n in [n for n in ASSETS if not args.only or n in args.only.split(',')]:
        a = ASSETS[n]()
        qa = None if args.no_qa else (lambda asset: BA.run_qa(asset, None))
        qa_res = a.finalize(OUT, qa)
        tweak(a)
        tris = a.stats()
        info = a.export(OUT / f'{n}.glb')
        if args.review:
            C.review(a, os.path.join(args.review, f'{n}.png'))
        j = info['json']
        pts = [o.matrix_world @ Vector(c) for o in a.parts for c in o.bound_box]
        lo = Vector((min(p.x for p in pts), min(p.y for p in pts), min(p.z for p in pts)))
        hi = Vector((max(p.x for p in pts), max(p.y for p in pts), max(p.z for p in pts)))
        assets_m[n] = dict(file=f'{n}.glb', bytes=info['bytes'], triangles=sum(tris.values()), nodes=[nd['name'] for nd in j['nodes']],
                           fx_nodes=sorted(g for g in a.groups if g.startswith('FX')), materials=[m['name'] for m in j.get('materials', [])],
                           images=len(j.get('images', [])), extensions=j.get('extensionsUsed', []),
                           size_m=[round(hi.x - lo.x, 3), round(hi.z - lo.z, 3), round(hi.y - lo.y, 3)],
                           bounds_min=[min(p, q) for p, q in zip(BA.to_game(lo), BA.to_game(hi))], bounds_max=[max(p, q) for p, q in zip(BA.to_game(lo), BA.to_game(hi))], qa=qa_res, **a.meta)
        print(f'{n}: {info["bytes"] / 1024:.0f} KB, {sum(tris.values())} tris')
    out = dict(
        generator='tools/blender/build_decor_b.py (Blender bpy 5.3)',
        coordinate_system='glTF Y-up, metres, recipe frame of src/world/decor/recipes.ts: origin at the base centre, front +Z.',
        loader='src/world/assets/decor.ts (GLTFLoader + MeshoptDecoder). root children = static visual; FX<i> = parts of the recipe fx[i].node in its local space; names with FXMAT<i> = fx[i].mat.',
        total_bytes=sum(v['bytes'] for v in assets_m.values()),
        assets={k: assets_m[k] for k in ASSETS if k in assets_m},
    )
    MANIFEST.write_text(json.dumps(out, indent=1))
    print('total', out['total_bytes'] / 1e6, 'MB')
    fails = [(k, q['errors']) for k, v in assets_m.items() for q in (v.get('qa') or []) if isinstance(q, dict) and not q.get('passed', True)]
    over = [(k, v['triangles']) for k, v in assets_m.items() if v['triangles'] > (5000 if k in BIG else 2000)]
    print('QA fails:', fails)
    print('over budget:', over)
    assert out['total_bytes'] < 6_000_000


if __name__ == '__main__':
    main()
