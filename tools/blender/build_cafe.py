"""Builds the LAN Café GLBs (shell, gaming stations, counter, snack shelf, casino placeholder, signs, pads,
build-mode furniture, instanced cash, escaped toys) into public/assets/cafe/ with Blender (bpy 5.x).

    python tools/blender/build_cafe.py [--only coin,bill] [--rebake] [--no-qa] [--review DIR]

Reuses bl_common.py and the helpers of build_assets.py (same materials, AO bake, QA, meshopt export).
Coordinates are Blender Z-up metres; game(x, y, z) = (bx, bz, -by). Café constants mirror src/content/cafe.ts,
furniture sizes mirror src/content/furniture.ts (cells x 0.5 m minus a 4 cm gap).
"""
import argparse
import json
import math
import os
import random
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bpy  # noqa: E402,F401
import bmesh  # noqa: E402
import numpy as np  # noqa: E402
from mathutils import Vector  # noqa: E402

import bl_common as C  # noqa: E402
import build_assets as B  # noqa: E402
from bl_common import Asset, bm_box, bm_cyl, bm_grid, bm_lathe, bm_merge, bm_prism, bm_sphere, bm_tube, bm_xf, rounded_rect  # noqa: E402
from build_assets import bevelled, cut, lin, paint, set_uv, setmat, tbox  # noqa: E402

OUT = B.REPO / 'public' / 'assets' / 'cafe'
TEX = C.TEXDIR

# src/content/cafe.ts
CAFE = dict(x0=-3.4, x1=6.6, z0=11.4, z1=20.4, h=3.2)
CASINO = dict(x0=2.2, x1=6.2, z0=11.8, z1=14.0)

# ------------------------------------------------------------------ materials (added to the shared table at runtime)
C.MATS.update({
    'vinyl': dict(tex='vinyl', tile=1.2, metal=0.0),
    'felt': dict(tex='felt', tile=0.5, metal=0.0),
    'carpet': dict(tex='carpet', tile=0.5, metal=0.0),
    'wall_paint': dict(base=(0.022, 0.024, 0.034), rough=0.82),
    'ceiling_dark': dict(base=(0.012, 0.012, 0.016), rough=0.9),
    'desk_black': dict(base=(0.012, 0.012, 0.014), rough=0.32),
    'quartz': dict(base=(0.04, 0.04, 0.045), rough=0.12),
    'accent': dict(base=(0.16, 0.02, 0.32), rough=0.48, tex='fabric', tile=0.3),
    'sofa': dict(base=(0.11, 0.05, 0.2), rough=0.92, tex='fabric', tile=0.3),
    'duvet': dict(base=(0.08, 0.17, 0.4), rough=0.9, tex='fabric', tile=0.3),
    'sheet': dict(base=(0.8, 0.8, 0.78), rough=0.85, tex='fabric', tile=0.3),
    'velvet': dict(base=(0.32, 0.005, 0.03), rough=0.75, tex='fabric', tile=0.15),
    'ceramic_black': dict(base=(0.02, 0.02, 0.022), rough=0.25),
    'snack': dict(base=(1.0, 1.0, 1.0), rough=0.28, vcol=True),
    'sock': dict(base=(1.0, 1.0, 1.0), rough=0.95, vcol=True, tex='fabric', tile=0.08),
    'rubber_grey': dict(base=(0.12, 0.12, 0.13), rough=0.7),
    'btn_red': dict(base=(0.6, 0.02, 0.02), rough=0.35),
    'arcade_blue': dict(base=(0.02, 0.03, 0.16), rough=0.35),
    'shade_cream': dict(base=(0.8, 0.72, 0.6), rough=0.9, emit=(1.0, 0.72, 0.42), emit_strength=1.2),
    'rgb_cyan': dict(base=(0.01, 0.01, 0.01), rough=0.5, emit=(0.05, 0.85, 1.0), emit_strength=5.0),
    'rgb_magenta': dict(base=(0.01, 0.01, 0.01), rough=0.5, emit=(1.0, 0.08, 0.7), emit_strength=5.0),
    'rgb_purple': dict(base=(0.01, 0.01, 0.01), rough=0.5, emit=(0.45, 0.12, 1.0), emit_strength=5.0),
    'glow_gold': dict(base=(0.01, 0.01, 0.01), rough=0.5, emit=(1.0, 0.7, 0.15), emit_strength=6.0),
    'panel_light': dict(base=(0.8, 0.8, 0.8), rough=0.5, emit=(0.82, 0.92, 1.0), emit_strength=3.0),
    'pad_glow': dict(base=(0.01, 0.01, 0.01), rough=0.5, emit=(0.16, 0.94, 1.0), emit_strength=4.0),
    'station_screen': dict(base=(0.0, 0.0, 0.0), rough=0.2, emit_img='cafe_screen', emit_strength=1.0),
    'till_screen': dict(base=(0.0, 0.0, 0.0), rough=0.2, emit_img='till_screen', emit_strength=1.0),
    'arcade_screen': dict(base=(0.0, 0.0, 0.0), rough=0.2, emit_img='arcade_screen', emit_strength=1.2),
    'marquee': dict(base=(0.0, 0.0, 0.0), rough=0.3, emit_img='marquee', emit_strength=1.5),
    'rug_cafe': dict(color_img='rug_cafe_c', normal_img='rug_n', rough=0.98),
    'coin': dict(color_img='coin_c', normal_img='coin_n', rough=0.3, metal=1.0),
    'bill': dict(color_img='bill_c', normal_img='bill_n', rough=0.8),
})


# ------------------------------------------------------------------ textures
def _vinyl():
    m = C._proc_set('vinyl', (0.04, 0.042, 0.05), 0.5)
    nt, b = m.node_tree, C._principled(m)
    tc = nt.nodes.new('ShaderNodeTexCoord')
    br = nt.nodes.new('ShaderNodeTexBrick')
    br.inputs['Scale'].default_value = 1.0
    br.inputs['Brick Width'].default_value = 0.6
    br.inputs['Row Height'].default_value = 0.6
    br.inputs['Mortar Size'].default_value = 0.002
    br.inputs['Mortar Smooth'].default_value = 0.3
    br.offset = 0.0
    br.inputs['Color1'].default_value = (0.032, 0.034, 0.042, 1)
    br.inputs['Color2'].default_value = (0.046, 0.048, 0.058, 1)
    br.inputs['Mortar'].default_value = (0.01, 0.01, 0.012, 1)
    nt.links.new(tc.outputs['Object'], br.inputs['Vector'])
    nz = nt.nodes.new('ShaderNodeTexNoise')
    nz.inputs['Scale'].default_value = 60.0
    nz.inputs['Detail'].default_value = 8.0
    nt.links.new(tc.outputs['Object'], nz.inputs['Vector'])
    mx = nt.nodes.new('ShaderNodeMix')
    mx.data_type = 'RGBA'
    mx.blend_type = 'OVERLAY'
    mx.inputs[0].default_value = 0.25
    nt.links.new(br.outputs['Color'], mx.inputs[6])
    nt.links.new(nz.outputs['Color'], mx.inputs[7])
    nt.links.new(mx.outputs[2], b.inputs['Base Color'])
    rr = nt.nodes.new('ShaderNodeMath')
    rr.operation = 'MULTIPLY_ADD'
    rr.inputs[1].default_value = 0.35
    rr.inputs[2].default_value = 0.32
    nt.links.new(nz.outputs['Fac'], rr.inputs[0])
    nt.links.new(rr.outputs[0], b.inputs['Roughness'])
    add = nt.nodes.new('ShaderNodeMath')
    add.operation = 'MULTIPLY_ADD'
    add.inputs[1].default_value = 0.08
    nt.links.new(nz.outputs['Fac'], add.inputs[0])
    nt.links.new(br.outputs['Fac'], add.inputs[2])
    bp = nt.nodes.new('ShaderNodeBump')
    bp.inputs['Strength'].default_value = 0.5
    bp.inputs['Distance'].default_value = 0.002
    nt.links.new(add.outputs[0], bp.inputs['Height'])
    nt.links.new(bp.outputs['Normal'], b.inputs['Normal'])
    return m


def _felt():
    m = C._proc_set('felt', (0.03, 0.034, 0.055), 0.95)
    t, fac = C._noise_bump(m, 500, 0.35, 10)
    nt, b = m.node_tree, C._principled(m)
    ramp = nt.nodes.new('ShaderNodeValToRGB')
    ramp.color_ramp.elements[0].color = (0.022, 0.025, 0.042, 1)
    ramp.color_ramp.elements[1].color = (0.045, 0.05, 0.075, 1)
    nt.links.new(fac, ramp.inputs['Fac'])
    nt.links.new(ramp.outputs['Color'], b.inputs['Base Color'])
    return m


def _carpet():
    m = C._proc_set('carpet', (0.2, 0.01, 0.025), 0.97)
    nt, b = m.node_tree, C._principled(m)
    t, fac = C._noise_bump(m, 900, 0.4, 6)
    tc = nt.nodes.new('ShaderNodeTexCoord')
    ck = nt.nodes.new('ShaderNodeTexChecker')
    ck.inputs['Scale'].default_value = 8.0  # 0.5 m tile -> 4 diamonds per side
    ck.inputs['Color1'].default_value = (0.2, 0.008, 0.022, 1)
    ck.inputs['Color2'].default_value = (0.13, 0.004, 0.014, 1)
    mp = nt.nodes.new('ShaderNodeMapping')
    mp.inputs['Rotation'].default_value = (0, 0, math.radians(45))
    mp.inputs['Scale'].default_value = (1.4142, 1.4142, 1)
    nt.links.new(tc.outputs['Object'], mp.inputs['Vector'])
    nt.links.new(mp.outputs[0], ck.inputs['Vector'])
    nt.links.new(ck.outputs['Color'], b.inputs['Base Color'])
    return m


MY_TILES = {'vinyl': (_vinyl, 1.2, 1024), 'felt': (_felt, 0.5, 512), 'carpet': (_carpet, 0.5, 512)}


def bake_my_tiles(force=False):
    if not force and all((TEX / f'{k}_n.png').exists() for k in MY_TILES):
        return
    meta_path = TEX / 'meta.json'
    old = json.loads(meta_path.read_text()) if meta_path.exists() else {}
    tiles, normal_only = C.TILES, C.NORMAL_ONLY
    C.TILES, C.NORMAL_ONLY = MY_TILES, set()
    try:
        meta = C.bake_tiles(force=True)
    finally:
        C.TILES, C.NORMAL_ONLY = tiles, normal_only
    old.update(meta)
    meta_path.write_text(json.dumps(old, indent=1))
    C._TEXMETA.clear()


def _font(size, bold=True):
    from PIL import ImageFont
    p = '/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf' if bold else '/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf'
    return ImageFont.truetype(p, size) if os.path.exists(p) else ImageFont.load_default(size)


def _normal_from_height(h, s):
    gr, gc = np.gradient(h)
    n = np.stack([-gc * s, gr * s, np.ones_like(h)], -1)
    n /= np.linalg.norm(n, axis=-1, keepdims=True)
    return ((n * 0.5 + 0.5) * 255).astype(np.uint8)


def make_images(force=False):
    from PIL import Image, ImageDraw, ImageFilter
    if not force and (TEX / 'bill_n.png').exists() and (TEX / 'coin_n.png').exists():
        return
    rnd = random.Random(11)
    # gaming PC screen: 16:9 shooter-ish scene with HUD
    W, H = 512, 288
    im = Image.new('RGB', (W, H))
    d = ImageDraw.Draw(im)
    for y in range(H):
        t = y / H
        d.line([(0, y), (W, y)], fill=(int(40 + 160 * t), int(20 + 60 * t), int(90 + 40 * (1 - t))))
    for k, col in enumerate(((30, 18, 60), (18, 12, 40))):
        pts = [(0, H)] + [(x, int(150 + 40 * k + 30 * math.sin(x / (40 + 20 * k) + k * 2) + rnd.uniform(-6, 6))) for x in range(0, W + 16, 16)] + [(W, H)]
        d.polygon(pts, fill=col)
    d.rectangle([0, 230, W, H], fill=(14, 10, 30))
    for i in range(12):
        x = i * 46 + 10
        d.line([(x, 230), (W / 2 + (x - W / 2) * 3, H)], fill=(0, 220, 255), width=1)
    d.line([(W / 2 - 10, H / 2), (W / 2 + 10, H / 2)], fill=(255, 255, 255), width=2)
    d.line([(W / 2, H / 2 - 10), (W / 2, H / 2 + 10)], fill=(255, 255, 255), width=2)
    d.rounded_rectangle([14, 250, 150, 266], 6, outline=(255, 255, 255), width=2)
    d.rounded_rectangle([17, 253, 120, 263], 4, fill=(60, 230, 120))
    d.text((W - 120, 248), '127 | 30', font=_font(18), fill=(255, 210, 80))
    d.text((14, 12), 'LAN PARTY  K 12  D 3', font=_font(14), fill=(230, 230, 240))
    im.save(TEX / 'cafe_screen.png')
    # till (POS) screen
    im = Image.new('RGB', (256, 192), (18, 24, 38))
    d = ImageDraw.Draw(im)
    d.rectangle([0, 0, 256, 26], fill=(40, 60, 90))
    d.text((8, 5), 'LAN CAFE  TILL', font=_font(14), fill=(255, 210, 80))
    for i, (a, b) in enumerate((('PC 45 min', '$12'), ('Chips', '$3'), ('Energy drink', '$4'))):
        d.text((10, 38 + i * 24), a, font=_font(13, False), fill=(220, 225, 235))
        d.text((200, 38 + i * 24), b, font=_font(13), fill=(220, 225, 235))
    d.rounded_rectangle([10, 138, 246, 180], 10, fill=(40, 200, 120))
    d.text((84, 148), 'PAY  $19', font=_font(18), fill=(10, 30, 20))
    im.save(TEX / 'till_screen.png')
    # arcade screen (pixel invaders) + marquee
    im = Image.new('RGB', (64, 80), (4, 4, 16))
    d = ImageDraw.Draw(im)
    inv = ['..X.....X..', '...X...X...', '..XXXXXXX..', '.XX.XXX.XX.', 'XXXXXXXXXXX', 'X.XXXXXXX.X', 'X.X.....X.X', '...XX.XX...']
    for row, col in ((0, (255, 80, 200)), (1, (80, 220, 255)), (2, (255, 220, 60))):
        for c in range(4):
            ox, oy = 4 + c * 15, 6 + row * 13
            for j, line in enumerate(inv):
                for i, ch in enumerate(line):
                    if ch == 'X':
                        d.point((ox + i, oy + j), fill=col)
    d.rectangle([28, 70, 36, 74], fill=(60, 255, 120))
    d.line([(32, 50), (32, 66)], fill=(255, 255, 255))
    im.resize((256, 320), Image.NEAREST).save(TEX / 'arcade_screen.png')
    im = Image.new('RGB', (512, 128), (20, 4, 40))
    d = ImageDraw.Draw(im)
    for y in range(128):
        d.line([(0, y), (512, y)], fill=(int(40 + 80 * y / 128), 6, int(80 - 40 * y / 128)))
    d.text((256, 64), 'TYCOON BLASTER', font=_font(52), fill=(255, 230, 90), anchor='mm', stroke_width=3, stroke_fill=(255, 40, 160))
    im.save(TEX / 'marquee.png')
    # build-mode rug: dark with neon geometry
    RW, RH = 512, 384
    rg = Image.new('RGB', (RW, RH), (22, 20, 40))
    d = ImageDraw.Draw(rg)
    d.rounded_rectangle([14, 14, RW - 14, RH - 14], 30, outline=(0, 200, 230), width=10)
    d.rounded_rectangle([40, 40, RW - 40, RH - 40], 22, outline=(230, 40, 170), width=6)
    for i in range(6):
        cx = 110 + i * 58
        d.regular_polygon((cx, RH / 2, 30), 6, rotation=30, outline=(120, 70, 230), width=5)
    px = rg.load()
    for _ in range(6000):
        x, y = rnd.randrange(RW), rnd.randrange(RH)
        j = rnd.randint(-10, 10)
        px[x, y] = tuple(max(0, min(255, k + j)) for k in px[x, y])
    rg.filter(ImageFilter.GaussianBlur(0.8)).save(TEX / 'rug_cafe_c.png')

    # coin: 256x256. Face disc in u 0.0625..0.9375, v 0.125..1 (PIL rows 0..224); reeded edge strip in v 0..0.1 (rows 230..256)
    S = 256
    face_px = 224
    h = np.zeros((S, S), np.float32)
    yy, xx = np.mgrid[0:S, 0:S].astype(np.float32)
    cx, cy, R = S / 2, face_px / 2, face_px / 2
    r = np.hypot(xx - cx, yy - cy) / R
    h += np.clip((r - 0.86) * 12, 0, 1) * (r < 1.02)  # raised rim
    h += ((r > 0.72) & (r < 0.76)) * 0.35  # inner ring
    glyph = Image.new('L', (S, S), 0)
    gd = ImageDraw.Draw(glyph)
    gd.text((cx, cy + 4), '$', font=_font(120), fill=255, anchor='mm')
    for k in range(12):
        a = k / 12 * math.tau
        gd.ellipse([cx + math.cos(a) * R * 0.8 - 4, cy + math.sin(a) * R * 0.8 - 4, cx + math.cos(a) * R * 0.8 + 4, cy + math.sin(a) * R * 0.8 + 4], fill=200)
    g = np.asarray(glyph.filter(ImageFilter.GaussianBlur(1.6))).astype(np.float32) / 255
    h += g * 0.8
    edge_rows = slice(230, 256)
    h[edge_rows] = (np.sin(xx[edge_rows] / S * math.tau * 48) * 0.5 + 0.5)
    h[face_px:230] = 0
    Image.fromarray(_normal_from_height(h, 4.0)).save(TEX / 'coin_n.png')
    col = np.zeros((S, S, 3), np.float32)
    base = np.array([228, 176, 72], np.float32)
    shade = 1.0 - 0.18 * g[..., None] - 0.1 * ((r > 0.72) & (r < 0.76))[..., None]
    col[:] = base * shade
    col *= 1 + (np.random.RandomState(4).rand(S, S, 1) - 0.5) * 0.06
    Image.fromarray(np.clip(col, 0, 255).astype(np.uint8)).save(TEX / 'coin_c.png')

    # bill atlas 512x256 (v rows like src/world/cash.ts): face v 0.5..1 (rows 0..128), edge v 0.27..0.48 (rows 133..187), band v 0.02..0.23 (rows 197..251)
    im = Image.new('RGB', (512, 256), (200, 200, 190))
    d = ImageDraw.Draw(im)
    d.rectangle([0, 0, 512, 128], fill=(132, 170, 120))
    d.rectangle([6, 6, 505, 121], outline=(60, 96, 64), width=4)
    d.rectangle([16, 16, 495, 111], outline=(90, 130, 90), width=1)
    d.ellipse([196, 18, 316, 110], fill=(150, 186, 140), outline=(60, 96, 64), width=3)
    d.text((256, 64), 'T', font=_font(60), fill=(60, 96, 64), anchor='mm')
    for x0 in (40, 420):
        d.text((x0 + 26, 64), '100', font=_font(34), fill=(48, 84, 52), anchor='mm')
    d.text((256, 116), 'TYCOON RESERVE NOTE', font=_font(10), fill=(48, 84, 52), anchor='mm')
    for y in range(133, 188):  # stacked paper edges
        c = 205 + (14 if (y // 2) % 2 else -8) + rnd.randint(-6, 6)
        d.line([(0, y), (512, y)], fill=(c - 30, c - 4, c - 40))
    d.rectangle([0, 197, 512, 251], fill=(226, 190, 92))
    d.text((256, 224), '$10,000', font=_font(26), fill=(120, 70, 20), anchor='mm')
    im.save(TEX / 'bill_c.png')
    hb = np.asarray(im.convert('L')).astype(np.float32) / 255
    hb[133:188] = (np.sin(np.arange(133, 188) * 1.6)[:, None] * 0.5 + 0.5) * np.ones((1, 512))
    Image.fromarray(_normal_from_height(hb * 0.6, 2.0)).save(TEX / 'bill_n.png')


# ------------------------------------------------------------------ helpers
def text_bm(body, height, extrude=0.008, bevel=0.0025):
    """Extruded text in the Blender XZ plane facing -Y (game +Z), centred, cap height ~ `height`."""
    cu = bpy.data.curves.new('txt', 'FONT')
    cu.body = body
    cu.size = height * 2 / 0.72  # built at 2x and scaled by 0.5 (cleaner tessellation)
    cu.extrude = extrude
    cu.bevel_depth = bevel
    cu.bevel_resolution = 0
    cu.resolution_u = 2
    cu.align_x = 'CENTER'
    cu.align_y = 'CENTER'
    cu.space_line = 1.1
    cu.space_character = 1.06
    ob = bpy.data.objects.new('txt', cu)
    bpy.context.scene.collection.objects.link(ob)
    dg = bpy.context.evaluated_depsgraph_get()
    me = bpy.data.meshes.new_from_object(ob.evaluated_get(dg), depsgraph=dg)
    bpy.data.objects.remove(ob)
    bpy.data.curves.remove(cu)
    bm = bmesh.new()
    bm.from_mesh(me)
    bpy.data.meshes.remove(me)
    for lay in list(bm.loops.layers.uv):
        bm.loops.layers.uv.remove(lay)
    bm_xf(bm, rot=(math.pi / 2, 0, 0), scale=(0.5, 0.5, 0.5))
    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-5)
    bmesh.ops.triangulate(bm, faces=bm.faces[:])
    bmesh.ops.dissolve_degenerate(bm, dist=1e-5, edges=bm.edges[:])
    bmesh.ops.delete(bm, geom=[f for f in bm.faces if f.calc_area() < 1e-9], context='FACES_ONLY')
    bmesh.ops.delete(bm, geom=[v for v in bm.verts if not v.link_faces], context='VERTS')
    set_uv(bm, lambda c: (c.x + 0.37 * c.y, c.z + 0.61 * c.y))
    return bm


def text_part(a, name, body, height, spec, loc, parent=None):
    bm = text_bm(body, height)
    bm_xf(bm, loc=loc)
    o = a.part(name, bm, spec, bevel=0, ao=False, shade_angle=60, parent=parent)
    o['uv_keep'] = True
    return o


def flat_plane(w, h, center, uvf=None):
    """Plane in XZ facing -Y with UV 0..1."""
    g = bm_grid(1, 1, lambda u, v: (center[0] + (u - 0.5) * w, center[1], center[2] + (v - 0.5) * h))
    for f in g.faces:
        if f.normal.y > 0:
            f.normal_flip()
    set_uv(g, uvf or (lambda c: ((c.x - center[0]) / w + 0.5, (c.z - center[2]) / h + 0.5)))
    return g


def ring_bm(R, r, segs=16, prof=4):
    """Torus (ring) around Z with radius R and tube radius r."""
    pts = [(R + r * math.cos(a), r * math.sin(a)) for a in (k * math.tau / prof + math.pi / prof for k in range(prof + 1))]
    return bm_lathe(pts, segs)


def stanchion(x, y):
    p = bm_lathe([(0, 0), (0.15, 0), (0.15, 0.012), (0.12, 0.03), (0.03, 0.045), (0, 0.045)], 20)
    pole = bm_cyl(0.022, 0.895, 14, center=(0, 0, 0.4825))
    top = bm_sphere(0.04, 14, 8, center=(0, 0, 0.94))
    collar = bm_cyl(0.032, 0.04, 14, center=(0, 0, 0.9))
    m = bm_merge(p, pole, top, collar)
    bm_xf(m, loc=(x, y, 0.004))
    return m


def rope(p0, p1, sag=0.16, r=0.017, n=14):
    pts = []
    for i in range(n + 1):
        t = i / n
        p = Vector(p0).lerp(Vector(p1), t)
        p.z -= sag * 4 * t * (1 - t)
        pts.append(p)
    return bm_tube(pts, r, 8, caps=True)


def chair_parts(a, oy, accent='accent'):
    """Racing-style gaming chair at (0, oy); sitter faces +Y (the desk)."""
    sw = a.group('Chair_Swivel', loc=(0, oy, 0))
    base, cast = [], []
    for i in range(5):
        ang = i / 5 * math.tau + math.radians(18)
        leg = bevelled(bm_box((0.25, 0.045, 0.03), (0.15, 0, 0.08)), 0.008, 1)
        fk = bm_box((0.024, 0.024, 0.045), (0.27, 0, 0.065))
        cw = bm_sphere(0.028, 10, 6, scale=(0.55, 1, 1), center=(0.27, 0, 0.028))
        for b in (leg, fk, cw):
            bm_xf(b, rot=(0, 0, ang))
        base += [leg, fk]
        cast.append(cw)
    base.append(bm_cyl(0.045, 0.06, 16, center=(0, 0, 0.085)))
    a.part('Chair_Base', bm_merge(*base), 'plastic_dark', bevel=0, parent=sw, ao=False)
    a.part('Chair_Casters', bm_merge(*cast), 'black_gloss', bevel=0, shade_angle=80, parent=sw, ao=False)
    a.part('Chair_Pole', bm_cyl(0.022, 0.32, 14, center=(0, 0, 0.27)), 'chrome', bevel=0, parent=sw, ao=False)
    a.part('Chair_Seat', bm_box((0.52, 0.5, 0.1), (0, 0, 0.47)), ['leather'], bevel=0.035, seg=3, parent=sw, ao=False)
    bol = [bm_box((0.08, 0.46, 0.06), (sx * 0.22, 0, 0.53)) for sx in (-1, 1)]
    a.part('Chair_SeatBolsters', bm_merge(*[bevelled(b, 0.02, 2) for b in bol]), accent, bevel=0, parent=sw, ao=False)
    back = bm_box((0.52, 0.1, 0.8), (0, 0, 0))
    bm_xf(back, loc=(0, -0.24, 0.93), rot=(0.12, 0, 0))
    a.part('Chair_Back', back, 'leather', bevel=0.04, seg=3, parent=sw, ao=False)
    stripes = []
    for sx in (-1, 1):
        s = bevelled(bm_box((0.07, 0.11, 0.7), (sx * 0.2, 0, 0)), 0.015, 2)
        bm_xf(s, loc=(0, -0.235, 0.92), rot=(0.12, 0, 0))
        stripes.append(s)
    pil = bevelled(bm_box((0.26, 0.08, 0.12), (0, 0, 0)), 0.03, 2)
    bm_xf(pil, loc=(0, -0.21, 1.2), rot=(0.12, 0, 0))
    stripes.append(pil)
    a.part('Chair_Accents', bm_merge(*stripes), accent, bevel=0, parent=sw, ao=False)
    arms = []
    for sx in (-1, 1):
        arms.append(tbox((0.03, 0.03, 0.22), (sx * 0.27, -0.02, 0.6), 0.004, 1))
        arms.append(tbox((0.07, 0.26, 0.03), (sx * 0.27, -0.02, 0.715), 0.01, 2))
    a.part('Chair_Arms', bm_merge(*arms), 'plastic_dark', bevel=0, parent=sw, ao=False)
    return sw


# ------------------------------------------------------------------ café shell (world space)
def build_shell():
    a = Asset('cafe_shell', ao_res=1024, world=True)
    a.meta = dict(use='LAN Café room in WORLD space (origin = game origin): floor, walls (0.2 m, centred on the CAFE bounds like the old boxes), ceiling, '
                  'felt wainscot, RGB LED strips (wainscot + ceiling cove), four ceiling light panels. Physics stays in cafe.ts.', placed='world')
    x0, x1, h = CAFE['x0'], CAFE['x1'], CAFE['h']
    y0, y1 = -CAFE['z1'], -CAFE['z0']  # Blender y
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    W, D = x1 - x0, y1 - y0
    t = 0.2
    a.meta['cams'] = [((cx + 4.5, y0 + 0.8, 1.7), (cx - 2.0, y1, 1.0)), ((x0 + 0.6, y1 - 0.6, 2.2), (x1, y0, 0.6))]
    a.meta['light'] = ((cx, cy, 2.6), 900)
    fl = bm_box((W, D, 0.1), (cx, cy, -0.05))
    a.part('Cafe_Floor', fl, 'vinyl', bevel=0)
    a.part('Cafe_Ceiling', bm_box((W, D, 0.1), (cx, cy, h + 0.05)), 'ceiling_dark', bevel=0)
    walls = [bm_box((W, t, h), (cx, y0, h / 2)), bm_box((W, t, h), (cx, y1, h / 2)),
             bm_box((t, D - t, h), (x0, cy, h / 2)), bm_box((t, D - t, h), (x1, cy, h / 2))]
    a.part('Cafe_Walls', bm_merge(*walls), 'wall_paint', bevel=0)
    ix0, ix1, iy0, iy1 = x0 + t / 2, x1 - t / 2, y0 + t / 2, y1 - t / 2
    wt, wh = 0.03, 1.15

    def runs(depth, z, hh, off=0.0):
        """Boxes hugging the four inner walls (standing `off` proud of them): N/S run corner to corner, W/E stop at the N/S boxes."""
        d = depth + off
        return [bm_box((ix1 - ix0 - 2 * off, depth, hh), (cx, iy0 + d - depth / 2, z)),
                bm_box((ix1 - ix0 - 2 * off, depth, hh), (cx, iy1 - d + depth / 2, z)),
                bm_box((depth, iy1 - iy0 - 2 * d, hh), (ix0 + d - depth / 2, cy, z)),
                bm_box((depth, iy1 - iy0 - 2 * d, hh), (ix1 - d + depth / 2, cy, z))]
    wains = [cut(b, '-z') for b in runs(wt, wh / 2, wh)]
    a.part('Cafe_Wainscot', bm_merge(*wains), 'felt', bevel=0)
    # LED strip on the wainscot cap, slightly proud of the felt
    a.part('Cafe_LED_Wainscot', bm_merge(*runs(wt + 0.01, wh + 0.004, 0.016, off=0.003)), 'rgb_cyan', bevel=0, ao=False)
    # ceiling cove: a dark fascia with a magenta strip under it
    fas = [cut(b, '+z') for b in runs(0.12, h - 0.09, 0.18)]
    a.part('Cafe_Cove', bm_merge(*fas), 'ceiling_dark', bevel=0)
    a.part('Cafe_LED_Cove', bm_merge(*runs(0.124, h - 0.18, 0.012, off=0.003)), 'rgb_magenta', bevel=0, ao=False)
    # light panels (same layout as the old glowing strips)
    frames, panels = [], []
    for i in range(4):
        z = -(CAFE['z0'] + 1.5 + i * 2.4)
        frames.append(cut(tbox((W - 1.0, 0.26, 0.05), (cx, z, h - 0.02), 0.006, 1), '+z'))
        panels.append(bm_box((W - 1.04, 0.2, 0.01), (cx, z, h - 0.046)))
    a.part('Cafe_LightFrames', bm_merge(*frames), 'black_metal', bevel=0)
    a.part('Cafe_LightPanels', bm_merge(*panels), 'panel_light', bevel=0, ao=False)
    return a


# ------------------------------------------------------------------ gaming station
def build_station():
    a = Asset('pc_station', ao_res=512)
    a.meta = dict(use='One rentable gaming station: desk 0.9 x 0.65 m (top at 0.755), 27" monitor, RGB tower under the desk, keyboard, mouse and a racing chair. '
                  'Origin = floor centre of the desk; the player sits at +Z (chair) facing the monitor at -Z.', front='+Z', screen='Station_Screen')
    a.part('Desk_Top', bm_box((0.9, 0.65, 0.03), (0, 0, 0.74)), 'desk_black', bevel=0.005, seg=2, collider='box')
    legs = [tbox((0.04, 0.6, 0.715), (sx * 0.41, 0, 0.3725), 0.004, 1) for sx in (-1, 1)]
    legs += [tbox((0.12, 0.62, 0.03), (sx * 0.41, 0, 0.015), 0.004, 1) for sx in (-1, 1)]
    legs.append(tbox((0.8, 0.02, 0.32), (0, 0.28, 0.55), 0.003, 1))
    a.part('Desk_Frame', bm_merge(*legs), 'black_metal', bevel=0)
    a.part('Desk_RGB', bm_box((0.86, 0.008, 0.008), (0, -0.326, 0.735)), 'rgb_cyan', bevel=0, ao=False)
    # monitor
    a.part('Monitor_Foot', bm_box((0.26, 0.18, 0.01), (0, 0.17, 0.759)), 'black_metal', bevel=0.003, seg=1)
    a.part('Monitor_Neck', bm_box((0.045, 0.025, 0.32), (0, 0.2, 0.92)), 'black_metal', bevel=0.003, seg=1)
    a.part('Monitor_Body', bm_box((0.64, 0.03, 0.38), (0, 0.16, 1.03)), 'plastic_dark', bevel=0.005, seg=2, collider='box')
    a.part('Monitor_Glow', bm_box((0.5, 0.006, 0.006), (0, 0.176, 0.85)), 'rgb_purple', bevel=0, ao=False)
    scr = flat_plane(0.61, 0.345, (0, 0.1435, 1.035))
    o = a.part('Station_Screen', scr, 'station_screen', bevel=0, ao=False)
    o['uv_keep'] = True
    # tower under the desk (front glass with three RGB fans)
    a.part('Tower_Case', bm_box((0.2, 0.42, 0.45), (0.25, 0.0, 0.225)), 'black_gloss', bevel=0.006, seg=2, collider='box')
    fans = []
    for k in range(3):
        f = ring_bm(0.055, 0.007, 16, 4)
        bm_xf(f, loc=(0.25, -0.21, 0.08 + k * 0.13 + 0.03), rot=(math.pi / 2, 0, 0))
        fans.append(f)
    a.part('Tower_Fans', bm_merge(*fans), 'rgb_magenta', bevel=0, ao=False, shade_angle=80)
    a.part('Tower_Strip', bm_box((0.006, 0.4, 0.006), (0.148, 0.0, 0.44)), 'rgb_cyan', bevel=0, ao=False)
    # peripherals
    a.part('Keyboard', bm_box((0.44, 0.14, 0.02), (-0.05, -0.17, 0.762)), 'plastic_dark', bevel=0.004, seg=1)
    a.part('Keyboard_Keys', bm_box((0.42, 0.12, 0.01), (-0.05, -0.17, 0.774)), 'plastic_key', bevel=0.002, seg=1, ao=False)
    a.part('Keyboard_Glow', bm_box((0.445, 0.145, 0.004), (-0.05, -0.17, 0.7555)), 'rgb_magenta', bevel=0, ao=False)
    ms = bm_sphere(1.0, 16, 8, scale=(0.03, 0.055, 0.02), center=(0.0, 0, 0))
    bmesh.ops.delete(ms, geom=[v for v in ms.verts if v.co.z < -1e-6], context='VERTS')
    bmesh.ops.holes_fill(ms, edges=[e for e in ms.edges if e.is_boundary], sides=0)
    bm_xf(ms, loc=(0.3, -0.17, 0.7575))
    a.part('Mouse', ms, 'plastic_dark', bevel=0, ao=False, shade_angle=60)
    a.part('Mousepad', bm_box((0.26, 0.22, 0.004), (0.3, -0.17, 0.7565)), 'deskmat', bevel=0, ao=False)
    chair_parts(a, -0.62)
    return a


# ------------------------------------------------------------------ counter
def build_counter():
    a = Asset('counter', ao_res=512)
    a.meta = dict(use='Service counter 2.4 x 0.7 x 1.0 m with walnut slat front, quartz top, RGB strips, POS till and coffee machine. '
                  'Origin = floor centre; customer side faces +Z (rotate by PI to face into the café from the south wall). Till at local x = +0.6.', front='+Z')
    a.part('Counter_Body', bm_box((2.36, 0.62, 0.965), (0, 0, 0.4825)), 'desk_black', bevel=0, collider='box')
    slats = [tbox((0.06, 0.03, 0.86), (-1.14 + i * (2.28 / 23), -0.322, 0.51), 0.004, 1) for i in range(24)]
    a.part('Counter_Slats', bm_merge(*slats), 'walnut', bevel=0, tile=0.6)
    a.part('Counter_Top', bm_box((2.44, 0.72, 0.04), (0, 0, 0.98)), 'quartz', bevel=0.006, seg=2, collider='box')
    a.part('Counter_RGB_Top', bm_box((2.36, 0.008, 0.006), (0, -0.352, 0.958)), 'rgb_cyan', bevel=0, ao=False)
    a.part('Counter_RGB_Kick', bm_box((2.3, 0.01, 0.01), (0, -0.312, 0.045)), 'rgb_magenta', bevel=0, ao=False)
    # till (screen faces the staff side, +Y)
    till = [tbox((0.24, 0.2, 0.03), (0.6, 0.05, 1.012), 0.004, 1), tbox((0.04, 0.03, 0.2), (0.6, 0.08, 1.12), 0.004, 1)]
    a.part('Till_Base', bm_merge(*till), 'plastic_dark', bevel=0)
    tab = bm_box((0.26, 0.016, 0.19), (0, 0, 0))
    bm_xf(tab, loc=(0.6, 0.07, 1.2), rot=(-0.35, 0, 0))
    a.part('Till_Tablet', tab, 'black_gloss', bevel=0.004, seg=1)
    scr = bm_grid(1, 1, lambda u, v: ((u - 0.5) * 0.24, 0.0095, (v - 0.5) * 0.17))
    for f in scr.faces:
        if f.normal.y < 0:
            f.normal_flip()
    set_uv(scr, lambda c: (0.5 - c.x / 0.24, c.z / 0.17 + 0.5))
    bm_xf(scr, loc=(0.6, 0.07, 1.2), rot=(-0.35, 0, 0))
    o = a.part('Till_Screen', scr, 'till_screen', bevel=0, ao=False)
    o['uv_keep'] = True
    a.part('Till_Reader', tbox((0.08, 0.12, 0.03), (0.38, -0.12, 1.013), 0.006, 2), 'plastic_dark', bevel=0)
    # coffee machine at local -0.75
    cm = [tbox((0.34, 0.36, 0.42), (-0.75, 0.1, 1.205), 0.015, 2)]
    a.part('Coffee_Body', bm_merge(*cm), 'chrome', bevel=0)
    a.part('Coffee_Front', tbox((0.28, 0.02, 0.16), (-0.75, -0.085, 1.28), 0.004, 1), 'black_gloss', bevel=0)
    cups = [bm_cyl(0.035, 0.09, 14, r2=0.04, center=(-0.75 + dx, -0.15, 1.044)) for dx in (-0.06, 0.06)]
    a.part('Coffee_Cups', bm_merge(*cups), 'ceramic_cream', bevel=0, ao=False)
    return a


# ------------------------------------------------------------------ snack shelf
SNACK_COLS = [lin(c) for c in ((0.95, 0.2, 0.15), (0.98, 0.75, 0.1), (0.2, 0.6, 0.95), (0.3, 0.8, 0.3), (0.8, 0.25, 0.85), (0.98, 0.5, 0.1))]


def build_snack_shelf():
    a = Asset('snack_shelf', ao_res=512)
    a.meta = dict(use='Snack shelf 1.2 x 0.45 x 1.8 m with chips, cans and cup noodles, LED shelf edges. Origin = floor centre, front +Z.', front='+Z')
    fr = [tbox((0.03, 0.45, 1.77), (sx * 0.585, 0, 0.885), 0.004, 1) for sx in (-1, 1)]
    fr.append(tbox((1.16, 0.02, 1.76), (0, 0.21, 0.89), 0.003, 1))
    fr.append(tbox((1.19, 0.455, 0.03), (0, 0, 1.785), 0.004, 1))
    levels = [0.05, 0.42, 0.79, 1.16, 1.53]
    fr += [tbox((1.15, 0.43, 0.025), (0, 0.0, z), 0.003, 1) for z in levels]
    a.part('Shelf_Frame', bm_merge(*fr), 'black_metal', bevel=0, collider='box')
    a.part('Shelf_LEDs', bm_merge(*[bm_box((1.14, 0.006, 0.01), (0, -0.216, z - 0.004)) for z in levels[1:]]), 'rgb_cyan', bevel=0, ao=False)
    a.part('Shelf_Header', bm_box((1.14, 0.012, 0.06), (0, -0.226, 1.72)), 'rgb_magenta', bevel=0, ao=False)
    rnd = random.Random(3)
    prods = []
    top = lambda z: z + 0.0125  # noqa: E731
    # bottom: cans
    for row in range(2):
        for i in range(10):
            col = SNACK_COLS[(i // 2 + row) % len(SNACK_COLS)]
            c = cut(bm_cyl(0.033, 0.12, 10, center=(-0.5 + i * 0.111, -0.12 + row * 0.15, top(levels[0]) + 0.059)), '-z')
            paint(c, lambda f, col=col: (0.8, 0.8, 0.82) if f.normal.z > 0.8 else col)
            prods.append(c)
    # chips bags on the middle shelves
    for li in (1, 2, 3):
        for i in range(8):
            col = SNACK_COLS[(i // 2 + li * 2) % len(SNACK_COLS)]
            hh = rnd.uniform(0.2, 0.24)
            b = bevelled(bm_box((0.12, 0.06, hh), (0, 0, 0)), 0.02, 1)
            for v in b.verts:  # pillow: thinner at the top/bottom seams
                v.co.y *= 1.0 - 0.6 * (abs(v.co.z) / (hh / 2)) ** 2
            bm_xf(b, loc=(-0.49 + i * 0.14, -0.05, top(levels[li]) + hh / 2 - 0.002), rot=(rnd.uniform(-0.12, -0.04), 0, 0))
            paint(b, lambda f, col=col: col if abs(f.calc_center_median().z) < 1 else col)
            prods.append(b)
    # top: cup noodles
    for i in range(9):
        col = SNACK_COLS[i % len(SNACK_COLS)]
        c = cut(bm_cyl(0.045, 0.1, 10, r2=0.038, center=(-0.48 + i * 0.12, -0.05, top(levels[4]) + 0.049)), '-z')
        bm_xf(c, rot=(math.pi, 0, 0))
        bm_xf(c, loc=(0, -0.1, 2 * (top(levels[4]) + 0.049)))
        paint(c, lambda f, col=col: (0.95, 0.95, 0.92) if abs(f.normal.z) > 0.8 else col)
        prods.append(c)
    a.part('Shelf_Products', bm_merge(*prods), 'snack', bevel=0, shade_angle=50)
    return a


# ------------------------------------------------------------------ casino placeholder (world space) + signs + pads
def build_casino_area():
    a = Asset('casino_area', ao_res=512, world=True)
    a.meta = dict(use='Casino placeholder in WORLD space: red carpet over CASINO_ROOM, brass stanchions and sagging velvet ropes along the south (z1) and west (x0) edges. '
                  'Physics (the two rope colliders) stays in cafe.ts.', placed='world')
    x0, x1, z0, z1 = CASINO['x0'], CASINO['x1'], CASINO['z0'], CASINO['z1']
    by0, by1 = -z1, -z0
    a.meta['cams'] = [((x0 - 1.5, by0 - 2.0, 1.6), ((x0 + x1) / 2, (by0 + by1) / 2, 0.4))]
    a.part('Casino_Carpet', bm_box((x1 - x0 + 0.3, by1 - by0 + 0.3, 0.012), ((x0 + x1) / 2, (by0 + by1) / 2, 0.006)), 'carpet', bevel=0.003, seg=1)
    south = [(x0 + (x1 - x0) * k / 3, by0) for k in range(4)]
    west = [(x0, by0 + (by1 - by0) * k / 2) for k in range(1, 3)]
    posts = south + west + [(x1, by1)]
    a.part('Casino_Stanchions', bm_merge(*[stanchion(x, y) for x, y in posts]), 'brass', bevel=0, shade_angle=50)
    ropes = []
    chain = [west[1], west[0], south[0], south[1], south[2], south[3]]
    for p, q in zip(chain, chain[1:]):
        ropes.append(rope((p[0], p[1], 0.9), (q[0], q[1], 0.9)))
    a.part('Casino_Ropes', bm_merge(*ropes), 'velvet', bevel=0, shade_angle=70)
    return a


def build_sign_casino():
    a = Asset('sign_casino', ao_res=0)
    a.meta = dict(use='Free-standing CASINO / COMING SOON sign, 1.6 x 0.8 m board centred 1.9 m up. Origin = floor centre, front +Z.', front='+Z')
    a.part('Sign_Board', bm_box((1.6, 0.05, 0.8), (0, 0, 1.9)), 'black_gloss', bevel=0.008, seg=2)
    fr = [bm_box((1.62, 0.02, 0.025), (0, -0.02, 1.9 + sz * 0.39)) for sz in (-1, 1)] + [bm_box((0.025, 0.02, 0.76), (sx * 0.8, -0.02, 1.9)) for sx in (-1, 1)]
    a.part('Sign_Frame', bm_merge(*fr), 'glow_gold', bevel=0)
    legs = [tbox((0.04, 0.04, 1.51), (sx * 0.65, 0.0, 0.765), 0.004, 1) for sx in (-1, 1)]
    legs += [tbox((0.08, 0.36, 0.03), (sx * 0.65, 0.0, 0.015), 0.005, 1) for sx in (-1, 1)]
    a.part('Sign_Legs', bm_merge(*legs), 'black_metal', bevel=0)
    text_part(a, 'Sign_Casino', 'CASINO', 0.2, 'glow_gold', (0, -0.028, 2.04))
    text_part(a, 'Sign_Soon', 'COMING SOON', 0.11, 'rgb_cyan', (0, -0.028, 1.74))
    return a


def wall_sign(name, text, w, hgt, th, spec, arrow=False):
    a = Asset(name, ao_res=0)
    a.meta = dict(use=f'Wall-mounted neon sign "{text}" ({w} x {hgt} m). Origin = centre of the BACK face (put it on the wall), front +Z.', front='+Z')
    a.part('Sign_Board', bm_box((w, 0.04, hgt), (0, -0.02, 0)), 'black_gloss', bevel=0.006, seg=2)
    fr = [bm_box((w - 0.02, 0.012, 0.016), (0, -0.042, sz * (hgt / 2 - 0.03))) for sz in (-1, 1)] + [bm_box((0.016, 0.012, hgt - 0.076), (sx * (w / 2 - 0.03), -0.042, 0)) for sx in (-1, 1)]
    a.part('Sign_Frame', bm_merge(*fr), 'rgb_cyan' if spec != 'rgb_cyan' else 'rgb_magenta', bevel=0, ao=False)
    tx = 0.0
    if arrow:
        tx = 0.12
        ar = bm_prism([(-0.1, -0.025), (0.02, -0.025), (0.02, -0.06), (0.1, 0.0), (0.02, 0.06), (0.02, 0.025), (-0.1, 0.025)], 0.0, 0.012)
        bm_xf(ar, rot=(math.pi / 2, 0, 0))
        bm_xf(ar, loc=(-w / 2 + 0.2, -0.039, 0))
        a.part('Sign_Arrow', ar, spec, bevel=0, ao=False)
    text_part(a, 'Sign_Text', text, th, spec, (tx, -0.045, 0))
    return a


def build_pad():
    a = Asset('hatch_pad', ao_res=0)
    a.meta = dict(use='Glowing teleport pad (service hatch / way back), radius 0.55 m, 4 cm tall. Origin = floor centre.', front='+Z')
    a.part('Pad_Base', bm_lathe([(0, 0), (0.55, 0), (0.55, 0.012), (0.53, 0.022), (0, 0.022)], 32), 'black_metal', bevel=0, shade_angle=50)
    a.part('Pad_Ring', bm_lathe([(0.44, 0.02), (0.52, 0.02), (0.515, 0.036), (0.445, 0.036)], 32), 'pad_glow', bevel=0, ao=False, shade_angle=50)
    a.part('Pad_Grate', bm_lathe([(0, 0.02), (0.42, 0.02), (0.42, 0.03), (0, 0.03)], 32), 'black_gloss', bevel=0, ao=False, shade_angle=50)
    ch = []
    for k in range(3):
        c = bm_prism([(-0.14, -0.03), (0.0, 0.07), (0.14, -0.03), (0.14, 0.02), (0.0, 0.12), (-0.14, 0.02)], 0.025, 0.034)
        bm_xf(c, loc=(0, -0.22 + k * 0.13, 0))
        ch.append(c)
    a.part('Pad_Chevrons', bm_merge(*ch), 'pad_glow', bevel=0, ao=False)
    return a


# ------------------------------------------------------------------ build-mode furniture (sizes = cells x 0.5 - 0.04)
def fsize(w, d):
    return w * 0.5 - 0.04, d * 0.5 - 0.04


def build_sofa():
    a = Asset('furn_sofa', ao_res=512)
    W, D = fsize(4, 2)
    a.meta = dict(use=f'Build-mode Sofa ({W:.2f} x {D:.2f} x 0.8 m). Origin = floor centre, front +Z.', front='+Z')
    a.part('Sofa_Base', bm_box((W - 0.04, D - 0.06, 0.2), (0, 0.0, 0.17)), 'sofa', bevel=0.02, seg=2, collider='box')
    legs = [bm_cyl(0.025, 0.08, 10, r2=0.018, center=(sx * (W / 2 - 0.12), sy * (D / 2 - 0.12), 0.04)) for sx in (-1, 1) for sy in (-1, 1)]
    a.part('Sofa_Legs', bm_merge(*legs), 'brass', bevel=0, ao=False)
    arms = [bm_box((0.18, D, 0.6), (sx * (W / 2 - 0.09), 0, 0.38)) for sx in (-1, 1)]
    a.part('Sofa_Arms', bm_merge(*[bevelled(x, 0.05, 3) for x in arms]), 'sofa', bevel=0)
    a.part('Sofa_Back', bm_box((W - 0.34, 0.2, 0.52), (0, D / 2 - 0.1, 0.53)), 'sofa', bevel=0.04, seg=3)
    cw = (W - 0.36) / 3
    seats = [bevelled(bm_box((cw - 0.01, D - 0.26, 0.16), (-cw + i * cw, -0.1, 0.34)), 0.04, 3) for i in range(3)]
    a.part('Sofa_Seats', bm_merge(*seats), 'sofa', bevel=0, shade_angle=50)
    backs = []
    for i in range(3):
        b = bevelled(bm_box((cw - 0.02, 0.14, 0.4), (0, 0, 0)), 0.05, 3)
        bm_xf(b, loc=(-cw + i * cw, D / 2 - 0.26, 0.6), rot=(0.18, 0, 0))
        backs.append(b)
    a.part('Sofa_BackCushions', bm_merge(*backs), 'sofa', bevel=0, shade_angle=50)
    pil = bevelled(bm_box((0.34, 0.12, 0.3), (0, 0, 0)), 0.05, 2)
    bm_xf(pil, loc=(-W / 2 + 0.36, D / 2 - 0.38, 0.55), rot=(0.25, 0, 0.3))
    a.part('Sofa_Pillow', pil, 'accent', bevel=0, shade_angle=60)
    return a


def build_table():
    a = Asset('furn_table', ao_res=512)
    W, D = fsize(2, 2)
    a.meta = dict(use=f'Build-mode Coffee Table ({W:.2f} x {D:.2f} x 0.45 m). Origin = floor centre.', front='+Z')
    a.part('Table_Top', bm_prism(rounded_rect(W, D, 0.08, 5), 0.41, 0.45, top_inset=0.006), 'walnut', bevel=0, collider='box', shade_angle=50)
    legs = []
    for sx in (-1, 1):
        for sy in (-1, 1):
            legs.append(bm_cyl(0.022, 0.42, 10, r2=0.014, center=(sx * (W / 2 - 0.1), sy * (D / 2 - 0.1), 0.205)))
    a.part('Table_Legs', bm_merge(*legs), 'black_metal', bevel=0)
    a.part('Table_Shelf', bm_box((W - 0.16, D - 0.16, 0.02), (0, 0, 0.12)), 'walnut', bevel=0.004, seg=1)
    return a


def books_row(x0, x1, z, depth, rnd, y=0.0, lean_last=False):
    out, x = [], x0
    while x < x1:
        w, h = rnd.uniform(0.025, 0.055), rnd.uniform(0.2, 0.3)
        if x + w > x1:
            break
        col = B.BOOK_COLS[rnd.randrange(len(B.BOOK_COLS))]
        cream = lin((0.85, 0.8, 0.68))
        b = cut(bm_box((w, depth, h), (x + w / 2, y, z + h / 2 - 0.001)), '-z')
        paint(b, lambda f, col=col: cream if abs(f.normal.z) > 0.8 else col)
        out.append(b)
        x += w + 0.002
    return out


def build_bookshelf():
    a = Asset('furn_bookshelf', ao_res=512)
    W, D = fsize(3, 1)
    a.meta = dict(use=f'Build-mode Bookshelf ({W:.2f} x {D:.2f} x 1.8 m). Origin = floor centre, open side +Z.', front='+Z')
    fr = [tbox((0.03, D, 1.79), (sx * (W / 2 - 0.015), 0, 0.895), 0.004, 1) for sx in (-1, 1)]
    fr.append(tbox((W - 0.05, 0.015, 1.78), (0, D / 2 - 0.0075, 0.9), 0.002, 1))
    lv = [0.03, 0.47, 0.91, 1.35, 1.785]
    fr += [tbox((W - 0.04, D - 0.02, 0.03), (0, 0.0, z), 0.003, 1) for z in lv]
    a.part('Bookshelf_Frame', bm_merge(*fr), 'shelf_wood', bevel=0, collider='box')
    rnd = random.Random(9)
    books = []
    for i, z in enumerate(lv[:4]):
        s = -W / 2 + 0.04 + (0.15 if i % 2 else 0.0)
        books += books_row(s, s + W * rnd.uniform(0.5, 0.8), z + 0.015, D * 0.7, rnd, y=0.02)
    a.part('Bookshelf_Books', bm_merge(*books), 'books', bevel=0, shade_angle=50)
    deco = [bm_sphere(0.07, 12, 8, center=(W / 2 - 0.15, 0, 0.47 + 0.015 + 0.068)), bm_cyl(0.05, 0.16, 12, center=(W / 2 - 0.2, 0, 1.35 + 0.015 + 0.079))]
    a.part('Bookshelf_Deco', bm_merge(*deco), 'ceramic_black', bevel=0, ao=False)
    return a


def build_rug():
    a = Asset('furn_rug', ao_res=0)
    W, D = fsize(4, 3)
    a.meta = dict(use=f'Build-mode Rug ({W:.2f} x {D:.2f} m, 15 mm). Origin = floor centre.', front='+Z')
    bm = bm_prism(rounded_rect(W, D, 0.06, 5), 0.0, 0.015, top_inset=0.004)
    set_uv(bm, lambda c, n: (c.x / W + 0.5 + n.x * c.z, c.y / D + 0.5 + n.y * c.z), normal=True)
    o = a.part('Rug', bm, 'rug_cafe', bevel=0, ao=False, shade_angle=60)
    o['uv_keep'] = True
    return a


def build_plant():
    a = Asset('furn_plant', ao_res=0)
    a.meta = dict(use='Build-mode Big Plant: snake plant in a black ceramic pot, 1.3 m. Origin = floor centre.', front='+Z')
    prof = [(0, 0), (0.15, 0), (0.17, 0.02), (0.2, 0.42), (0.205, 0.43), (0.19, 0.43), (0.17, 0.06), (0, 0.06)]
    a.part('Plant_Pot', bm_lathe(prof, 24), 'ceramic_black', bevel=0, collider='cylinder', shade_angle=50)
    a.part('Plant_Soil', bm_cyl(0.19, 0.02, 20, center=(0, 0, 0.39)), 'soil', bevel=0)
    rnd = random.Random(5)
    blades = []
    for i in range(13):
        ang = i * 2.39996
        r = rnd.uniform(0.0, 0.11)
        hgt = rnd.uniform(0.55, 0.88)
        lean = rnd.uniform(0.04, 0.16)
        base = Vector((math.cos(ang) * r, math.sin(ang) * r, 0.37))
        tip = base + Vector((math.cos(ang) * lean, math.sin(ang) * lean, hgt))
        pts = [base.lerp(tip, t) + Vector((0, 0, 0)) for t in (0, 0.35, 0.7, 1.0)]
        bl = bm_tube(pts, 1.0, 6, caps=True, radii=[0.03, 0.034, 0.024, 0.002])
        # flatten across the blade
        n = Vector((-math.sin(ang + 0.8), math.cos(ang + 0.8), 0))
        for v in bl.verts:
            d = (v.co - base)
            k = d.dot(n)
            v.co -= n * k * 0.75
        bmesh.ops.recalc_face_normals(bl, faces=bl.faces)
        tint = rnd.uniform(0.8, 1.0)
        paint(bl, lambda f, t=tint: (0.12 * t, 0.3 * t, 0.09 * t) if (f.calc_center_median().z - 0.37) % 0.18 < 0.11 else (0.2 * t, 0.42 * t, 0.12 * t))
        blades.append(bl)
    a.part('Plant_Blades', bm_merge(*blades), 'books', bevel=0, ao=False, shade_angle=60)
    return a


def build_bed():
    a = Asset('furn_bed', ao_res=512)
    W, D = fsize(4, 3)
    a.meta = dict(use=f'Build-mode Bed ({W:.2f} long (X) x {D:.2f} wide x 0.6 m, headboard 0.95 m at -X). Origin = floor centre.', front='+Z')
    a.part('Bed_Frame', bm_box((W - 0.06, D, 0.26), (0.03, 0, 0.17)), 'walnut', bevel=0.01, seg=2, collider='box')
    a.part('Bed_Legs', bm_merge(*[bm_box((0.06, 0.06, 0.06), (sx * (W / 2 - 0.12), sy * (D / 2 - 0.08), 0.035)) for sx in (-1, 1) for sy in (-1, 1)]), 'black_metal', bevel=0.003, seg=1, ao=False)
    a.part('Bed_Headboard', bm_box((0.07, D, 0.95), (-W / 2 + 0.035, 0, 0.475)), 'sofa', bevel=0.025, seg=3)
    a.part('Bed_Mattress', bm_box((W - 0.12, D - 0.08, 0.2), (0.03, 0, 0.39)), 'sheet', bevel=0.04, seg=3)
    duv = bevelled(bm_box((W * 0.62, D - 0.02, 0.07), (W * 0.18, 0, 0.5)), 0.03, 2)
    a.part('Bed_Duvet', duv, 'duvet', bevel=0, shade_angle=50)
    pil = [bevelled(bm_box((0.34, 0.6, 0.12), (-W / 2 + 0.3, sy * 0.33, 0.53)), 0.05, 2) for sy in (-1, 1)]
    a.part('Bed_Pillows', bm_merge(*pil), 'sheet', bevel=0, shade_angle=60)
    return a


def build_arcade():
    a = Asset('furn_arcade', ao_res=512)
    a.meta = dict(use='Build-mode Arcade Cabinet (0.72 wide, 0.75 deep, 1.7 m). Origin = floor centre, screen faces +Z.', front='+Z')
    prof = [(0.35, 0.0), (0.35, 1.7), (-0.2, 1.7), (-0.2, 1.5), (-0.1, 1.45), (-0.1, 1.0), (-0.38, 1.0), (-0.38, 0.88), (-0.25, 0.85), (-0.25, 0.0)]

    def slab(x0, x1):
        b = bm_prism([(-y, z) for y, z in prof][::-1], x0, x1)  # outline in (u=-y?, v=z) then rotate into YZ
        # prism is along Blender Z; map (px, py, pz) -> (pz, -px, py)
        for v in b.verts:
            px, py, pz = v.co
            v.co = (pz, -px, py)
        bmesh.ops.recalc_face_normals(b, faces=b.faces)
        return b
    a.part('Arcade_Sides', bm_merge(slab(-0.36, -0.32), slab(0.32, 0.36)), 'arcade_blue', bevel=0, collider='box')
    a.part('Arcade_Core', slab(-0.32, 0.32), 'desk_black', bevel=0)
    scr = flat_plane(0.56, 0.4, (0, -0.1015, 1.225))
    a.part('Arcade_Screen', scr, 'arcade_screen', bevel=0, ao=False)['uv_keep'] = True
    mq = flat_plane(0.6, 0.18, (0, -0.2015, 1.6))
    a.part('Arcade_Marquee', mq, 'marquee', bevel=0, ao=False)['uv_keep'] = True
    btn = [bm_cyl(0.018, 0.02, 12, center=(0.04 + i * 0.05, -0.27 + (i % 2) * 0.03, 1.006)) for i in range(4)]
    a.part('Arcade_Buttons', bm_merge(*btn), 'btn_red', bevel=0, ao=False)
    a.part('Arcade_Stick', bm_merge(bm_cyl(0.007, 0.07, 8, center=(-0.15, -0.25, 1.03)), bm_sphere(0.022, 10, 6, center=(-0.15, -0.25, 1.07))), 'black_gloss', bevel=0, ao=False)
    a.part('Arcade_RGB', bm_merge(*[bm_box((0.044, 0.01, 0.8), (sx * 0.34, -0.252, 0.43)) for sx in (-1, 1)]), 'rgb_magenta', bevel=0, ao=False)
    a.part('Arcade_Coin', bm_box((0.12, 0.012, 0.16), (0, -0.252, 0.5)), 'glow_gold', bevel=0, ao=False)
    return a


def build_lamp():
    a = Asset('furn_lamp', ao_res=0)
    a.meta = dict(use='Build-mode Floor Lamp, 1.6 m, warm glowing drum shade. Origin = floor centre.', front='+Z')
    a.part('Lamp_Base', bm_lathe([(0, 0), (0.17, 0), (0.17, 0.015), (0.06, 0.03), (0, 0.03)], 24), 'black_metal', bevel=0, shade_angle=50, collider='cylinder')
    a.part('Lamp_Pole', bm_cyl(0.012, 1.34, 10, center=(0, 0, 0.69)), 'brass', bevel=0)
    a.part('Lamp_Shade', bm_lathe([(0.19, 1.3), (0.2, 1.3), (0.2, 1.6), (0.19, 1.6), (0.19, 1.3)], 28), 'shade_cream', bevel=0, shade_angle=50)
    a.part('Lamp_Diffuser', bm_cyl(0.195, 0.006, 24, center=(0, 0, 1.34)), 'glow_warm', bevel=0)
    return a


# ------------------------------------------------------------------ instanced cash
def build_coin():
    a = Asset('coin', ao_res=0)
    a.meta = dict(use='Coin r 35 mm x 9 mm (Rapier cylinder 0.0045 / 0.035). ONE mesh, ONE material: use with InstancedMesh. Origin = centre.', front='+Y faces')
    hh = 0.0045
    prof = [(0, hh - 0.0007), (0.029, hh - 0.0007), (0.0305, hh), (0.0335, hh), (0.035, hh - 0.0012),
            (0.035, -hh + 0.0012), (0.0335, -hh), (0.0305, -hh), (0.029, -hh + 0.0007), (0, -hh + 0.0007)]
    bm = bm_lathe(prof, 20)
    lay = bm.loops.layers.uv.new('UV0')
    bm.normal_update()
    for f in bm.faces:
        if abs(f.normal.z) > 0.5:
            s = 1 if f.normal.z > 0 else -1
            for l in f.loops:
                x, y = l.vert.co.x, l.vert.co.y
                l[lay].uv = (0.5 + s * x / 0.035 * 0.4375, 0.5625 + y / 0.035 * 0.4375)
        else:
            angs = [math.atan2(l.vert.co.y, l.vert.co.x) % math.tau for l in f.loops]
            if max(angs) - min(angs) > math.pi:
                angs = [x + math.tau if x < math.pi else x for x in angs]
            for l, an in zip(f.loops, angs):
                l[lay].uv = (an / math.tau * 3, 0.01 + (l.vert.co.z + hh) / (2 * hh) * 0.08)
    o = a.part('Coin', bm, 'coin', bevel=0, ao=False, shade_angle=50)
    o['uv_keep'] = True
    return a


def build_bill():
    a = Asset('bill', ao_res=0)
    a.meta = dict(use='Bill bundle 0.15 x 0.025 x 0.07 m with a paper band (Rapier cuboid 0.075/0.0125/0.035). ONE mesh, ONE material (atlas): use with InstancedMesh. Origin = centre.', front='n/a')
    FACE, EDGE, BAND = (0, 0.5, 1, 1), (0, 0.27, 1, 0.48), (0, 0.02, 1, 0.23)

    def atlas(bm, size, rect_top, rect_side):
        lay = bm.loops.layers.uv.get('UV0') or bm.loops.layers.uv.new('UV0')
        bm.normal_update()
        sx, sy, sz = size
        for f in bm.faces:
            n = f.normal
            ax = max(range(3), key=lambda i: abs(n[i]))
            r = rect_top if ax == 2 else rect_side
            for l in f.loops:
                c = l.vert.co
                if ax == 2:
                    u, v = c.x / sx + 0.5, c.y / sy + 0.5
                    if n.z < 0:  # underside: mirror U so the print reads correctly from below too
                        u = 1 - u
                elif ax == 1:
                    u, v = c.x / sx + 0.5, c.z / sz + 0.5
                else:
                    u, v = c.y / sy + 0.5, c.z / sz + 0.5
                l[lay].uv = (r[0] + u * (r[2] - r[0]), r[1] + v * (r[3] - r[1]))
        return bm
    st = atlas(bm_box((0.15, 0.07, 0.025)), (0.15, 0.07, 0.025), FACE, EDGE)
    bd = atlas(bm_box((0.034, 0.0732, 0.0282)), (0.034, 0.0732, 0.0282), BAND, BAND)
    o = a.part('Bill', bm_merge(st, bd), 'bill', bevel=0, ao=False, shade_angle=30)
    o['uv_keep'] = True
    return a


# ------------------------------------------------------------------ escaped toys (origin = collider centre)
def build_toy_duck():
    a = Asset('toy_duck', ao_res=0)
    a.meta = dict(use='Escaped rubber duck ~15 cm, fits a Rapier ball r 0.07. Origin = ball centre (NOT the base), beak toward +Z.', front='+Z')
    body = bm_merge(bm_sphere(0.062, 20, 12, scale=(0.9, 1.15, 0.78), center=(0, 0.01, -0.02)),
                    bm_sphere(0.042, 16, 10, center=(0, -0.045, 0.04)),
                    bm_xf(bm_cyl(0.022, 0.05, 10, r2=0.0), loc=(0, 0.07, 0.0), rot=(-1.0, 0, 0)))
    a.part('Duck_Body', body, 'duck_yellow', bevel=0, ao=False, collider='box')
    beak = bevelled(bm_box((0.036, 0.036, 0.012), (0, -0.09, 0.032)), 0.005, 1)
    a.part('Duck_Beak', beak, 'duck_orange', bevel=0, ao=False)
    eyes = bm_merge(bm_sphere(0.0065, 8, 5, center=(-0.02, -0.075, 0.052)), bm_sphere(0.0065, 8, 5, center=(0.02, -0.075, 0.052)))
    a.part('Duck_Eyes', eyes, 'black_gloss', bevel=0, ao=False)
    return a


def build_toy_sock():
    a = Asset('toy_sock', ao_res=0)
    a.meta = dict(use='Escaped striped sock ~23 cm along X, fits a Rapier capsule (half 0.08, r 0.035) along X. Origin = capsule centre.', front='+Z')
    pts = [Vector((-0.115 + 0.0115 * i, 0, 0)) for i in range(15)]
    pts += [Vector((0.06 + 0.02 * math.sin(t * math.pi / 2) + 0.012 * t, 0, -0.025 * (1 - math.cos(t * math.pi / 2)) - 0.012 * t)) for t in (0.33, 0.66, 1.0)]
    pts += [Vector((0.094 + 0.01 * k, 0, -0.037 - 0.002 * k)) for k in (1, 2)]
    radii = [0.033] * 15 + [0.034, 0.033, 0.031, 0.027, 0.018]
    bm = bm_tube(pts, 0.033, 10, caps=True, radii=radii)
    for v in bm.verts:
        v.co.y *= 0.55
    white, red, blue = lin((0.93, 0.92, 0.88)), lin((0.88, 0.16, 0.16)), lin((0.2, 0.42, 0.88))

    def col(f):
        x = f.calc_center_median().x
        if x < -0.095:
            return red
        if -0.085 < x < -0.07 or -0.06 < x < -0.045:
            return blue if x < -0.06 else red
        if x > 0.085:
            return red
        return white
    paint(bm, col)
    a.part('Sock', bm, 'sock', bevel=0, ao=False, shade_angle=70, collider='box')
    return a


def build_toy_remote():
    a = Asset('toy_remote', ao_res=0)
    a.meta = dict(use='Escaped TV remote 0.055 x 0.026 x 0.195 m (Rapier cuboid 0.03/0.015/0.1). Origin = centre, IR end toward +Z.', front='+Z')
    a.part('Remote_Body', bm_box((0.055, 0.195, 0.026), (0, 0, 0)), 'plastic_dark', bevel=0.008, seg=3, collider='box', ao=False)
    top = 0.013
    a.part('Remote_Power', bm_cyl(0.006, 0.006, 12, center=(0.015, -0.08, top)), 'btn_red', bevel=0, ao=False)
    btn = []
    for r in range(4):
        for c in range(3):
            btn.append(tbox((0.011, 0.008, 0.004), (-0.014 + c * 0.014, 0.045 + r * 0.012, top + 0.0012), 0.0012, 1))
    btn.append(ring_bm(0.012, 0.003, 16, 4))
    bm_xf(btn[-1], loc=(0, -0.035, top))
    btn.append(bm_cyl(0.006, 0.006, 12, center=(0, -0.035, top)))
    for sx in (-1, 1):
        btn.append(tbox((0.008, 0.024, 0.004), (sx * 0.018, 0.01, top + 0.0012), 0.0015, 1))
    a.part('Remote_Buttons', bm_merge(*btn), 'rubber_grey', bevel=0, ao=False)
    a.part('Remote_IR', bm_box((0.03, 0.006, 0.012), (0, -0.0965, 0)), 'black_gloss', bevel=0, ao=False)
    return a


ASSETS = {
    'cafe_shell': build_shell, 'pc_station': build_station, 'counter': build_counter, 'snack_shelf': build_snack_shelf,
    'casino_area': build_casino_area, 'sign_casino': build_sign_casino,
    'sign_lan': lambda: wall_sign('sign_lan', 'LAN CAFÉ', 2.4, 0.6, 0.3, 'rgb_magenta'),
    'sign_garage': lambda: wall_sign('sign_garage', 'GARAGE', 1.4, 0.4, 0.17, 'rgb_cyan', arrow=True),
    'hatch_pad': build_pad,
    'furn_sofa': build_sofa, 'furn_table': build_table, 'furn_bookshelf': build_bookshelf, 'furn_rug': build_rug, 'furn_plant': build_plant,
    'furn_bed': build_bed, 'furn_arcade': build_arcade, 'furn_lamp': build_lamp,
    'coin': build_coin, 'bill': build_bill, 'toy_duck': build_toy_duck, 'toy_sock': build_toy_sock, 'toy_remote': build_toy_remote,
}
SMALL = {'sign_lan', 'sign_garage', 'hatch_pad', 'furn_table', 'furn_rug', 'furn_plant', 'furn_lamp', 'coin', 'bill', 'toy_duck', 'toy_sock', 'toy_remote'}
HERO_LIMIT = 5000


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
    C.make_images(force=False)
    C.bake_tiles(force=False)
    bake_my_tiles(force=args.rebake)
    make_images(force=args.rebake)
    names = [n for n in ASSETS if not args.only or n in args.only.split(',')]
    manifest_path = out / 'manifest.json'
    manifest = json.loads(manifest_path.read_text()) if manifest_path.exists() else {}
    assets_m = manifest.get('assets', {})
    for n in names:
        a = ASSETS[n]()
        qa = None if args.no_qa else (lambda asset: B.run_qa(asset, None))
        qa_res = a.finalize(out, qa)
        tris = a.stats()
        total = sum(tris.values())
        info = a.export(out / f'{n}.glb')
        if args.review:
            C.review(a, os.path.join(args.review, f'{n}.png'), cams=a.meta.get('cams'), light=a.meta.get('light'))
        j = info['json']
        pts = [o.matrix_world @ Vector(c) for o in a.parts for c in o.bound_box]
        lo = Vector((min(p.x for p in pts), min(p.y for p in pts), min(p.z for p in pts)))
        hi = Vector((max(p.x for p in pts), max(p.y for p in pts), max(p.z for p in pts)))
        entry = dict(file=f'{n}.glb', bytes=info['bytes'], triangles=total, triangles_by_node=tris, nodes=[nd['name'] for nd in j['nodes']],
                     materials=[m['name'] for m in j.get('materials', [])], images=len(j.get('images', [])), extensions=j.get('extensionsUsed', []),
                     size_m=[round(hi.x - lo.x, 3), round(hi.z - lo.z, 3), round(hi.y - lo.y, 3)], bounds_min=B.to_game(lo), bounds_max=B.to_game(hi),
                     colliders=B.colliders(a), qa=qa_res)
        entry.update({k: v for k, v in a.meta.items() if k not in ('cams', 'light')})
        assets_m[n] = entry
        print(f'{n}: {info["bytes"] / 1024:.0f} KB, {total} tris, qa={"ok" if not qa_res or all(q["passed"] for q in qa_res) else qa_res}', flush=True)
    manifest = dict(
        generator='tools/blender/build_cafe.py (Blender bpy 5.3)',
        coordinate_system='glTF Y-up, metres. Props: origin at the base centre, front +Z unless the entry says otherwise. cafe_shell and casino_area are in WORLD space. '
                          'Toys, coin and bill have their origin at the physics collider centre.',
        cafe=dict(CAFE, casino=CASINO),
        loader='GLTFLoader with MeshoptDecoder (EXT_meshopt_compression), WebP textures. See src/world/assets/cafe.ts.',
        total_bytes=sum(v['bytes'] for v in assets_m.values()),
        assets={k: assets_m[k] for k in ASSETS if k in assets_m},
    )
    manifest_path.write_text(json.dumps(manifest, indent=1))
    print('total', manifest['total_bytes'] / 1e6, 'MB')
    fails = [(k, q['errors']) for k, v in assets_m.items() for q in (v.get('qa') or []) if not q.get('passed', True)]
    over = [(k, v['triangles']) for k, v in assets_m.items() if v['triangles'] > (2000 if k in SMALL else HERO_LIMIT) and k != 'cafe_shell']
    assert not fails, f'QA errors: {fails}'
    assert not over, f'over the triangle budget: {over}'
    assert manifest['total_bytes'] < 6_000_000, 'cafe assets exceed the 6 MB budget'


if __name__ == '__main__':
    main()
