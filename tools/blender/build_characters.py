"""Characters: the player avatar (rigged, animated) and the room cat -> public/assets/characters/.

    .venv/bin/python tools/blender/build_characters.py [--only avatar,cat] [--no-qa] [--review DIR]

Both are skinned meshes on a simple FK armature with baked AO (UV1) and procedural numpy textures (WebP).
Avatar: origin at the feet, faces +Z (game), floor at y = 0, 1.47 m tall. Clips: Idle, Walk, Run, Jump, Flop, Sit,
Type, Wave, Dance. Material M_hoodie is the cosmetic slot (grey knit texture x baseColorFactor), every other
material is fixed. Bones Head / Hand.L / Hand.R / Chest are the attach points (hats, held items).
Cat: origin at the feet, faces +Z, clips: Idle, Walk, Sit, Sleep, Eat.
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
from mathutils import Euler, Matrix, Vector  # noqa: E402

import bl_common as C  # noqa: E402

OUT = C.HERE.parent.parent / 'public' / 'assets' / 'characters'
FPS = 30
X, Y, Z = Vector((1, 0, 0)), Vector((0, 1, 0)), Vector((0, 0, 1))


# ------------------------------------------------------------------ textures (numpy, tileable)
def _noise(res, cells, seed):
    """Tileable value noise."""
    rng = np.random.default_rng(seed)
    g = rng.random((cells, cells))
    t = np.arange(res) / res * cells
    i0 = np.floor(t).astype(int)
    f = t - i0
    f = f * f * (3 - 2 * f)
    i1 = (i0 + 1) % cells
    a = g[i0][:, i0] * (1 - f)[None, :] + g[i0][:, i1] * f[None, :]
    b = g[i1][:, i0] * (1 - f)[None, :] + g[i1][:, i1] * f[None, :]
    return a * (1 - f)[:, None] + b * f[:, None]


def _fbm(res, seed, octaves=((4, 0.5), (8, 0.25), (16, 0.15), (32, 0.1))):
    return sum(w * _noise(res, c, seed + i) for i, (c, w) in enumerate(octaves))


def _normal_from_height(h, strength):
    dx = (np.roll(h, -1, 1) - np.roll(h, 1, 1)) * strength
    dy = (np.roll(h, -1, 0) - np.roll(h, 1, 0)) * strength
    n = np.stack([-dx, dy, np.ones_like(h)], -1)
    n /= np.linalg.norm(n, axis=-1, keepdims=True)
    return ((n * 0.5 + 0.5) * 255).astype(np.uint8)


def _save(arr, name):
    from PIL import Image
    p = C.TEXDIR / f'ch_{name}.png'
    Image.fromarray(arr).save(p)
    return p


def make_textures():
    res = 256
    yy, xx = np.mgrid[0:res, 0:res] / res
    out = {}
    # knit: vertical ribs of little V stitches + fibre noise; grey so the cosmetic colour (baseColorFactor) tints it
    col = 2 * np.pi * xx * 48
    row = 2 * np.pi * yy * 64
    stitch = 0.5 + 0.5 * np.sin(col) * (0.6 + 0.4 * np.sin(row + np.abs(np.sin(col / 2)) * 3))
    fib = _fbm(res, 11)
    h = stitch * 0.7 + fib * 0.6
    c = 0.80 + 0.12 * (stitch - 0.5) + 0.18 * (fib - 0.5)
    out['knit_c'] = _save(np.repeat((np.clip(c, 0, 1) * 255).astype(np.uint8)[..., None], 3, 2), 'knit_c')
    out['knit_n'] = _save(_normal_from_height(h, 1.6), 'knit_n')
    # denim: 3/1 twill diagonals, indigo with lighter fading
    tw = 0.5 + 0.5 * np.sin(2 * np.pi * (xx + yy) * 64)
    wear = _fbm(res, 21)
    base = np.array([0.20, 0.27, 0.40])
    light = np.array([0.42, 0.52, 0.66])
    k = np.clip(0.25 * tw + 0.6 * (wear - 0.35), 0, 1)[..., None]
    out['denim_c'] = _save((np.clip(base * (1 - k) + light * k, 0, 1) * 255).astype(np.uint8), 'denim_c')
    out['denim_n'] = _save(_normal_from_height(tw * 0.6 + wear * 0.4, 1.4), 'denim_n')
    # canvas for the sneakers
    cv = 0.5 + 0.25 * np.sin(2 * np.pi * xx * 40) + 0.25 * np.sin(2 * np.pi * yy * 40)
    out['canvas_n'] = _save(_normal_from_height(cv + _fbm(res, 31) * 0.5, 1.0), 'canvas_n')
    # hair strands (along V)
    st = _fbm(res, 41, ((64, 0.6), (128, 0.4)))
    st = np.repeat(st[:1], res, 0) * 0.8 + _fbm(res, 42) * 0.2
    out['hair_n'] = _save(_normal_from_height(st, 2.5), 'hair_n')
    # skin pores
    out['skin_n'] = _save(_normal_from_height(_fbm(res, 51, ((32, 0.5), (64, 0.5))), 0.5), 'skin_n')
    # fur
    fur = _fbm(res, 61, ((32, 0.3), (96, 0.4), (128, 0.3)))
    out['fur_n'] = _save(_normal_from_height(fur, 1.6), 'fur_n')
    return out


def lin(hexs):
    c = [int(hexs[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    return tuple(x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4 for x in c)


def material(name, base, rough, tex=None, color=None, nstr=0.5, ao=None, metal=0.0, vcol=False, emit=None):
    m = bpy.data.materials.new(name)
    nt = m.node_tree
    b = C._principled(m)
    L = nt.links.new
    b.inputs['Base Color'].default_value = (*base, 1)
    b.inputs['Roughness'].default_value = rough
    b.inputs['Metallic'].default_value = metal
    src = None
    if color:
        t = nt.nodes.new('ShaderNodeTexImage')
        t.image = C._load(color, True)
        src = t.outputs['Color']
        if base != (1, 1, 1):  # texture x factor (glTF baseColorFactor)
            mix = nt.nodes.new('ShaderNodeMix')
            mix.data_type = 'RGBA'
            mix.blend_type = 'MULTIPLY'
            mix.inputs[0].default_value = 1.0
            L(src, mix.inputs[6])
            mix.inputs[7].default_value = (*base, 1)
            src = mix.outputs[2]
    if vcol:
        ca = nt.nodes.new('ShaderNodeVertexColor')
        ca.layer_name = 'Col'
        mix = nt.nodes.new('ShaderNodeMix')
        mix.data_type = 'RGBA'
        mix.blend_type = 'MULTIPLY'
        mix.inputs[0].default_value = 1.0
        if src:
            L(src, mix.inputs[6])
        else:
            mix.inputs[6].default_value = (*base, 1)
        L(ca.outputs['Color'], mix.inputs[7])
        src = mix.outputs[2]
    if src:
        L(src, b.inputs['Base Color'])
    if tex:
        n = nt.nodes.new('ShaderNodeTexImage')
        n.image = C._load(tex, False)
        nm = nt.nodes.new('ShaderNodeNormalMap')
        nm.inputs['Strength'].default_value = nstr
        L(n.outputs['Color'], nm.inputs['Color'])
        L(nm.outputs['Normal'], b.inputs['Normal'])
    if emit:
        b.inputs['Emission Color'].default_value = (*emit[0], 1)
        b.inputs['Emission Strength'].default_value = emit[1]
    if ao is not None:
        uv = nt.nodes.new('ShaderNodeUVMap')
        uv.uv_map = 'UV1'
        a = nt.nodes.new('ShaderNodeTexImage')
        a.image = ao
        grp = nt.nodes.new('ShaderNodeGroup')
        grp.node_tree = C._ao_group()
        L(uv.outputs[0], a.inputs['Vector'])
        L(a.outputs['Color'], grp.inputs['Occlusion'])
    return m


# ------------------------------------------------------------------ geometry helpers
def frame(d, ref=Y):
    d = d.normalized()
    u = ref.cross(d)
    if u.length < 1e-4:
        u = Z.cross(d)
    u.normalize()
    return u, d.cross(u).normalized()


def loft(rings, segs=16, cap0=0.0, cap1=0.0, ref=Y, shape=None):
    """rings: [(center, a, b)] or [(center, a, b, (u, v))]. Ring frames follow the path; caps close the ends with a
    pole pushed out by cap0/cap1 (m). shape(theta) -> radius multiplier for non-elliptic sections."""
    bm = bmesh.new()
    loops = []
    n = len(rings)
    for i, r in enumerate(rings):
        c = Vector(r[0])
        if len(r) > 3:
            u, v = r[3]
        else:
            d = Vector(rings[min(i + 1, n - 1)][0]) - Vector(rings[max(i - 1, 0)][0])
            u, v = frame(d, ref)
        ring = []
        for k in range(segs):
            t = 2 * math.pi * k / segs
            s = shape(t) if shape else 1.0
            ring.append(bm.verts.new(c + u * (r[1] * math.cos(t) * s) + v * (r[2] * math.sin(t) * s)))
        loops.append(ring)
    for a, b in zip(loops, loops[1:]):
        for k in range(segs):
            bm.faces.new((a[k], a[(k + 1) % segs], b[(k + 1) % segs], b[k]))
    for ring, r, nxt, off in ((loops[0], rings[0], rings[1], cap0), (loops[-1], rings[-1], rings[-2], cap1)):
        if off is None:
            continue
        d = (Vector(r[0]) - Vector(nxt[0])).normalized()
        p = bm.verts.new(Vector(r[0]) + d * off)
        for k in range(segs):
            bm.faces.new((ring[k], ring[(k + 1) % segs], p))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    return bm


def sphere(r, center, u=16, v=10, fn=None):
    """Ellipsoid r=(rx, ry, rz); fn(co) deforms vertices in local (unit-centred) space."""
    bm = bmesh.new()
    bmesh.ops.create_uvsphere(bm, u_segments=u, v_segments=v, radius=1.0)
    for vt in bm.verts:
        co = vt.co.copy()
        if fn:
            co = fn(co)
        vt.co = Vector((co.x * r[0], co.y * r[1], co.z * r[2])) + Vector(center)
    return bm


def xf(bm, loc=(0, 0, 0), rot=(0, 0, 0), scale=(1, 1, 1), pivot=(0, 0, 0)):
    m = Matrix.Translation(Vector(loc) + Vector(pivot)) @ Euler(rot).to_matrix().to_4x4() @ Matrix.Diagonal((*scale, 1)) @ Matrix.Translation(-Vector(pivot))
    bmesh.ops.transform(bm, matrix=m, verts=bm.verts)
    return bm


def mirror_x(bm):
    bmesh.ops.transform(bm, matrix=Matrix.Diagonal((-1, 1, 1, 1)), verts=bm.verts)
    bmesh.ops.reverse_faces(bm, faces=bm.faces)
    return bm


def clone(bm):
    b = bmesh.new()
    me = bpy.data.meshes.new('_tmp')
    bm.to_mesh(me)
    b.from_mesh(me)
    bpy.data.meshes.remove(me)
    return b


def rbox(size, center, r=0.01, seg=2):
    bm = C.bm_box(size, center)
    bmesh.ops.bevel(bm, geom=list(bm.edges), offset=r, offset_type='OFFSET', segments=seg, profile=0.5, affect='EDGES', clamp_overlap=True)
    big = [f for f in bm.faces if len(f.verts) > 4]
    if big:
        bmesh.ops.triangulate(bm, faces=big)
    return bm


# ------------------------------------------------------------------ armature, weights, animation
def build_armature(name, bones):
    """bones: [(name, head, tail, parent, deform)]"""
    ad = bpy.data.armatures.new(name)
    ob = bpy.data.objects.new(name, ad)
    bpy.context.scene.collection.objects.link(ob)
    bpy.context.view_layer.objects.active = ob
    bpy.ops.object.mode_set(mode='EDIT')
    for bn, h, t, p, _ in bones:
        e = ad.edit_bones.new(bn)
        e.head, e.tail = Vector(h), Vector(t)
        e.roll = 0
        if p:
            e.parent = ad.edit_bones[p]
            e.use_connect = False
    for bn, *_rest, deform in bones:
        ad.edit_bones[bn].use_deform = deform
    bpy.ops.object.mode_set(mode='OBJECT')
    for pb in ob.pose.bones:
        pb.rotation_mode = 'QUATERNION'
    return ob


def seg_dist(p, a, b):
    ab = b - a
    t = np.clip(((p - a) @ ab) / max(ab @ ab, 1e-9), 0, 1)
    return np.linalg.norm(p - (a + t[:, None] * ab), axis=1)


def skin_part(ob, arm, bones, power=6.0, bias=None):
    """Weights by distance to the candidate bone segments (inverse power, top 3, normalised)."""
    me = ob.data
    co = np.array([ob.matrix_world @ v.co for v in me.vertices])
    D = []
    for bn in bones:
        bb = arm.data.bones[bn]
        d = seg_dist(co, np.array(arm.matrix_world @ bb.head_local), np.array(arm.matrix_world @ bb.tail_local))
        if bias and bn in bias:
            d = d * bias[bn]
        D.append(d)
    D = np.maximum(np.array(D), 1e-4)
    W = D ** -power
    if len(bones) > 3:
        cut = np.sort(W, 0)[-3]
        W = np.where(W >= cut, W, 0)
    W /= W.sum(0, keepdims=True)
    for i, bn in enumerate(bones):
        vg = ob.vertex_groups.get(bn) or ob.vertex_groups.new(name=bn)
        for vi in np.nonzero(W[i] > 0.01)[0]:
            vg.add([int(vi)], float(W[i, vi]), 'REPLACE')


class Poser:
    """Key FK poses given as rotations about ARMATURE axes (applied in each bone's rest frame)."""

    def __init__(self, arm):
        self.arm = arm
        self.rest = {b.name: b.matrix_local.to_3x3() for b in arm.data.bones}

    def clip(self, name, frames, fn, loop=True):
        act = bpy.data.actions.new(name)
        act.use_fake_user = True
        ad = self.arm.animation_data or self.arm.animation_data_create()
        ad.action = act
        last = frames if not loop else frames  # loop: last key == first (periodic fn)
        for f in range(0, last + 1):
            ph = f / frames
            pose = fn(ph)
            for pb in self.arm.pose.bones:
                r = pose.get(pb.name, (0, 0, 0))
                R = self.rest[pb.name]
                q = (R.inverted() @ Euler(r, 'XYZ').to_matrix() @ R).to_quaternion()
                pb.rotation_quaternion = q
                pb.keyframe_insert('rotation_quaternion', frame=f + 1)
                loc = pose.get(pb.name + '@loc')
                if loc is not None or pb.name == self.root:
                    pb.location = R.inverted() @ Vector(loc or (0, 0, 0))
                    pb.keyframe_insert('location', frame=f + 1)
        # NLA track per clip, so each action exports as its own glTF animation
        tr = ad.nla_tracks.new()
        tr.name = name
        st = tr.strips.new(name, 1, act)
        st.name = name
        ad.action = None
        return act


def ease(x):
    return 0.5 - 0.5 * math.cos(math.pi * max(0.0, min(1.0, x)))


def export_skinned(path, arm):
    C._enable_meshopt()
    bpy.ops.export_scene.gltf(
        filepath=str(path), export_format='GLB', export_image_format='WEBP', export_image_quality=82,
        export_meshopt_compression_enable=True, export_yup=True, export_apply=False,
        export_cameras=False, export_lights=False, export_extras=False, export_texcoords=True, export_normals=True,
        export_vertex_color='ACTIVE', export_active_vertex_color_when_no_material=True,
        export_materials='EXPORT', use_selection=False, export_skins=True, export_animations=True,
        export_animation_mode='NLA_TRACKS', export_force_sampling=True, export_frame_step=1, export_optimize_animation_size=True,
        export_def_bones=False, export_rest_position_armature=True, export_all_influences=False, export_influence_nb=4,
        export_anim_slide_to_zero=True, export_bake_animation=False, export_reset_pose_bones=True)
    return C.glb_info(path)


# ------------------------------------------------------------------ AVATAR
AV_BONES = [
    ('Hips', (0, 0, 0.80), (0, 0, 0.90), None, True),
    ('Spine', (0, 0, 0.90), (0, 0, 1.02), 'Hips', True),
    ('Chest', (0, 0, 1.02), (0, 0, 1.20), 'Spine', True),
    ('Neck', (0, 0.0, 1.20), (0, -0.005, 1.29), 'Chest', True),
    ('Head', (0, -0.005, 1.29), (0, -0.005, 1.48), 'Neck', True),
]
for s, sd in ((1, 'L'), (-1, 'R')):
    AV_BONES += [
        (f'Shoulder.{sd}', (s * 0.03, 0, 1.17), (s * 0.165, 0, 1.19), 'Chest', True),
        (f'UpperArm.{sd}', (s * 0.175, 0, 1.19), (s * 0.207, 0.012, 0.94), f'Shoulder.{sd}', True),
        (f'LowerArm.{sd}', (s * 0.207, 0.012, 0.94), (s * 0.236, 0.0, 0.715), f'UpperArm.{sd}', True),
        (f'Hand.{sd}', (s * 0.236, 0.0, 0.715), (s * 0.244, -0.005, 0.57), f'LowerArm.{sd}', True),
        (f'UpperLeg.{sd}', (s * 0.088, 0, 0.80), (s * 0.09, -0.005, 0.43), 'Hips', True),
        (f'LowerLeg.{sd}', (s * 0.09, -0.005, 0.43), (s * 0.09, 0.012, 0.085), f'UpperLeg.{sd}', True),
        (f'Foot.{sd}', (s * 0.09, 0.012, 0.085), (s * 0.09, -0.10, 0.03), f'LowerLeg.{sd}', True),
        (f'Toe.{sd}', (s * 0.09, -0.10, 0.03), (s * 0.09, -0.19, 0.025), f'Foot.{sd}', True),
        (f'Eye.{sd}', (s * 0.034, -0.08, 1.385), (s * 0.034, -0.11, 1.385), 'Head', True),
    ]

C.MATS.update({
    'av_hoodie': dict(tile=0.16), 'av_jeans': dict(tile=0.2), 'av_skin': dict(tile=0.1), 'av_hair': dict(tile=0.12),
    'av_shoe': dict(tile=0.12), 'av_sole': dict(tile=0.2), 'av_eye': dict(tile=1), 'av_iris': dict(tile=1),
    'av_lips': dict(tile=1), 'av_cord': dict(tile=1), 'av_brow': dict(tile=1),
    'cat_fur': dict(tile=0.1), 'cat_eye': dict(tile=1), 'cat_nose': dict(tile=1),
})


def head_shape(co):
    t = co.z
    if t < 0.1:  # jaw narrows toward the chin, chin comes forward a little
        k = min(1.0, (0.1 - t) / 1.1)
        co.x *= 1 - 0.32 * k ** 1.3
        if co.y < 0:
            co.y *= 1 - 0.1 * k
        else:
            co.y *= 1 - 0.35 * k
    if co.y > 0 and t > -0.3:  # occiput
        co.y *= 1.1
    if co.y < -0.5 and abs(co.x) < 0.45 and 0.0 < t < 0.45:  # brow / eye socket plane is flatter
        co.y *= 0.96
    return co


def build_avatar():
    a = C.Asset('avatar', ao_res=512)
    P = {}  # part -> bone candidates

    def part(name, bm, spec, bones, **kw):
        P[name] = (bones, kw.pop('power', 6.0), kw.pop('bias', None))
        return a.part(name, bm, spec, bevel=0, shade_angle=kw.pop('shade', 75), **kw)

    # torso (hoodie): elliptic sections, a bit fuller at the chest
    tz = [(0.695, 0.168, 0.118), (0.73, 0.164, 0.115), (0.80, 0.154, 0.108), (0.90, 0.150, 0.104), (0.99, 0.158, 0.108),
          (1.07, 0.166, 0.114), (1.13, 0.168, 0.11), (1.172, 0.158, 0.1), (1.205, 0.128, 0.088), (1.228, 0.090, 0.074),
          (1.245, 0.062, 0.058)]
    bm = loft([((0, 0.004, z), rx, ry, (X, Y)) for z, rx, ry in tz], segs=20, cap0=0.004, cap1=0.0)
    part('Hoodie_Body', bm, 'av_hoodie', ['Hips', 'Spine', 'Chest', 'Neck', 'Shoulder.L', 'Shoulder.R'],
         bias={'Shoulder.L': 1.6, 'Shoulder.R': 1.6, 'Neck': 1.3})
    # hem rib and kangaroo pocket
    bm = loft([((0, 0.004, z), rx, ry, (X, Y)) for z, rx, ry in [(0.69, 0.170, 0.12), (0.705, 0.173, 0.123), (0.735, 0.171, 0.121), (0.745, 0.165, 0.116)]], segs=20, cap0=None, cap1=None)
    bmesh.ops.contextual_create(bm, geom=[e for e in bm.edges if e.is_boundary])
    bmesh.ops.triangulate(bm, faces=[f for f in bm.faces if len(f.verts) > 4])
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    part('Hoodie_Hem', bm, 'av_hoodie', ['Hips', 'Spine'])
    pk = rbox((0.20, 0.012, 0.1), (0, 0, 0), r=0.005, seg=2)
    xf(pk, loc=(0, -0.1035, 0.82), rot=(math.radians(-6), 0, 0))
    part('Hoodie_Pocket', pk, 'av_hoodie', ['Hips', 'Spine'])
    # hood: a bunched collar ring plus the hood lying on the upper back
    hood = sphere((0.115, 0.06, 0.09), (0, 0.105, 1.155), 16, 10, lambda c: Vector((c.x * (1 - 0.25 * max(0, -c.z)), c.y, c.z)))
    xf(hood, rot=(math.radians(18), 0, 0), pivot=(0, 0.105, 1.155))
    part('Hoodie_Hood', hood, 'av_hoodie', ['Chest', 'Neck'], bias={'Neck': 1.5})
    tor = bmesh.new()
    R, rr, U, V = 0.074, 0.024, 20, 8
    vs = [[tor.verts.new(Vector(((R + rr * math.cos(q)) * math.cos(p) * 1.08, (R + rr * math.cos(q)) * math.sin(p) * 0.92 + 0.012, 1.228 + rr * math.sin(q) * 1.1)))
           for q in [2 * math.pi * j / V for j in range(V)]] for p in [2 * math.pi * i / U for i in range(U)]]
    for i in range(U):
        for j in range(V):
            tor.faces.new((vs[i][j], vs[(i + 1) % U][j], vs[(i + 1) % U][(j + 1) % V], vs[i][(j + 1) % V]))
    bmesh.ops.recalc_face_normals(tor, faces=tor.faces)
    part('Hoodie_Collar', tor, 'av_hoodie', ['Chest', 'Neck'], bias={'Neck': 1.2})
    for s, sd in ((1, 'L'), (-1, 'R')):
        st = loft([((s * 0.028, -0.108, 1.215), 0.0045, 0.0045), ((s * 0.031, -0.119, 1.12), 0.0045, 0.0045), ((s * 0.033, -0.12, 1.06), 0.0045, 0.0045)], segs=6, cap0=0.0, cap1=0.0)
        tip = loft([((s * 0.033, -0.12, 1.065), 0.0065, 0.0065), ((s * 0.033, -0.12, 1.04), 0.006, 0.006)], segs=8, cap0=0.002, cap1=0.003)
        part(f'Cord.{sd}', st, 'av_cord', ['Chest'])
        part(f'Aglet.{sd}', tip, 'av_cord', ['Chest'])

    # neck + head
    neck = loft([((0, 0.004, 1.19), 0.046, 0.044), ((0, 0.0, 1.25), 0.043, 0.042), ((0, -0.004, 1.31), 0.045, 0.045)], segs=14, cap0=0.0, cap1=0.0, ref=Y)
    part('Neck', neck, 'av_skin', ['Chest', 'Neck', 'Head'], bias={'Chest': 1.5})
    head = sphere((0.091, 0.102, 0.112), (0, -0.004, 1.372), 22, 16, head_shape)
    part('Head', head, 'av_skin', ['Head'])
    nose = sphere((0.0105, 0.015, 0.019), (0, -0.101, 1.352), 10, 8, lambda c: Vector((c.x * (0.7 + 0.3 * (1 - c.z)), c.y, c.z)))
    xf(nose, rot=(math.radians(-14), 0, 0), pivot=(0, -0.101, 1.352))
    part('Nose', nose, 'av_skin', ['Head'])
    for s, sd in ((1, 'L'), (-1, 'R')):
        ear = sphere((0.011, 0.02, 0.03), (s * 0.089, 0.004, 1.368), 10, 8)
        xf(ear, rot=(0, 0, s * math.radians(-18)), pivot=(s * 0.089, 0.004, 1.368))
        part(f'Ear.{sd}', ear, 'av_skin', ['Head'])
        eye = sphere((0.0155, 0.012, 0.0135), (s * 0.034, -0.0845, 1.386), 12, 8)
        part(f'Eye.{sd}', eye, 'av_eye', [f'Eye.{sd}'])
        iris = sphere((0.0078, 0.003, 0.0078), (s * 0.034, -0.0955, 1.386), 10, 6)
        part(f'Iris.{sd}', iris, 'av_iris', [f'Eye.{sd}'])
        brow = rbox((0.034, 0.008, 0.007), (0, 0, 0), r=0.003, seg=1)
        xf(brow, loc=(s * 0.036, -0.0915, 1.411), rot=(0, s * math.radians(4), s * math.radians(-8)))
        part(f'Brow.{sd}', brow, 'av_brow', ['Head'])
    lips = sphere((0.019, 0.006, 0.0055), (0, -0.0905, 1.312), 12, 6, lambda c: Vector((c.x, c.y + 0.6 * c.x * c.x, c.z)))
    part('Lips', lips, 'av_lips', ['Head'])

    # hair: a cap cut along the hairline (closed underneath), with tufts for volume and a swept fringe
    def hair_fn(c):
        c = head_shape(c.copy())
        return c
    cap = sphere((0.098, 0.111, 0.117), (0, -0.002, 1.378), 22, 14, hair_fn)
    cut_n = Vector((0, 0.6, 1)).normalized()  # plane rises toward the face
    cut_p = Vector((0, -0.002, 1.378 + 0.005))
    kill = [v for v in cap.verts if (v.co - cut_p).dot(cut_n) < -0.02 and not (v.co.y > -0.02 and v.co.z > 1.31)]
    bmesh.ops.delete(cap, geom=kill, context='VERTS')
    bmesh.ops.holes_fill(cap, edges=[e for e in cap.edges if e.is_boundary], sides=0)
    bmesh.ops.triangulate(cap, faces=[f for f in cap.faces if len(f.verts) > 4])
    bmesh.ops.recalc_face_normals(cap, faces=cap.faces)
    part('Hair_Cap', cap, 'av_hair', ['Head'])
    tufts = [((-0.035, -0.05, 1.462), (0.055, 0.06, 0.018), (0.25, 0.08, 0.3)), ((0.03, -0.055, 1.46), (0.055, 0.055, 0.018), (0.3, -0.08, -0.3)),
             ((0.0, 0.0, 1.487), (0.065, 0.08, 0.02), (0.05, 0.05, 0.2)), ((0.0, 0.07, 1.455), (0.07, 0.05, 0.026), (-0.6, 0, 0)),
             ((-0.068, -0.03, 1.44), (0.026, 0.05, 0.03), (0.1, 0.35, 0.2)), ((0.07, -0.03, 1.44), (0.026, 0.05, 0.03), (0.1, -0.35, -0.2))]
    for i, (c, r, rot) in enumerate(tufts):
        t = sphere(r, c, 10, 6, lambda q: Vector((q.x, q.y, q.z * (1 - 0.35 * max(0, q.y)))))
        xf(t, rot=rot, pivot=c)
        part(f'Hair_Tuft{i}', t, 'av_hair', ['Head'])
    fringe = loft([((0.0, -0.085, 1.47), 0.05, 0.012, (X, Vector((0, -0.3, 1)).normalized())), ((0.012, -0.11, 1.44), 0.04, 0.01, (X, Vector((0, -0.6, 1)).normalized())),
                   ((0.03, -0.112, 1.418), 0.022, 0.007, (X, Vector((0, -1, 0.5)).normalized()))], segs=10, cap0=0.004, cap1=0.006)
    part('Hair_Fringe', fringe, 'av_hair', ['Head'])
    for s, sd in ((1, 'L'), (-1, 'R')):
        sb = sphere((0.012, 0.022, 0.03), (s * 0.087, -0.03, 1.375), 8, 6)
        part(f'Hair_Side.{sd}', sb, 'av_hair', ['Head'])

    # arms: sleeve (hoodie) + hands (skin)
    for s, sd in ((1, 'L'), (-1, 'R')):
        sh, el, wr = Vector((s * 0.172, 0, 1.19)), Vector((s * 0.207, 0.012, 0.94)), Vector((s * 0.236, 0.0, 0.715))
        up, lo = (el - sh), (wr - el)
        rings = [(sh + Vector((-s * 0.05, 0, -0.06)), 0.035, 0.045), (sh + Vector((-s * 0.008, 0, -0.04)), 0.048, 0.052), (sh + up * 0.25, 0.05, 0.053),
                 (sh + up * 0.6, 0.05, 0.052), (sh + up * 0.88, 0.046, 0.048), (el, 0.045, 0.047), (el + lo * 0.12, 0.045, 0.046),
                 (el + lo * 0.5, 0.043, 0.042), (el + lo * 0.82, 0.041, 0.04), (el + lo * 0.9, 0.043, 0.042), (el + lo * 1.0, 0.043, 0.042),
                 (el + lo * 1.02, 0.034, 0.033)]
        bm = loft(rings, segs=14, cap0=0.01, cap1=-0.01)
        part(f'Sleeve.{sd}', bm, 'av_hoodie', [f'Shoulder.{sd}', f'UpperArm.{sd}', f'LowerArm.{sd}', 'Chest'], bias={'Chest': 1.8, f'Shoulder.{sd}': 1.2})
        d = Vector((s * 0.008, -0.005, -0.145)).normalized()
        hw = wr + d * 0.0
        inward = Vector((-s, 0, 0))
        hand = loft([(hw + d * -0.03, 0.022, 0.026, (X, Y)), (hw + d * 0.01, 0.019, 0.027, (X, Y)), (hw + d * 0.045, 0.017, 0.037, (X, Y)),
                     (hw + d * 0.085 + inward * 0.003, 0.016, 0.04, (X, Y)), (hw + d * 0.12 + inward * 0.01, 0.013, 0.037, (X, Y)),
                     (hw + d * 0.15 + inward * 0.022, 0.009, 0.03, (X, Y))], segs=12, cap0=0.0, cap1=0.008)
        part(f'Hand.{sd}', hand, 'av_skin', [f'LowerArm.{sd}', f'Hand.{sd}'], bias={f'LowerArm.{sd}': 1.4})
        tb = hw + d * 0.035 + Vector((0, -0.024, 0)) + inward * 0.004
        thumb = loft([(tb, 0.011, 0.011), (tb + Vector((inward.x * 0.012, -0.018, -0.022)), 0.0095, 0.0095), (tb + Vector((inward.x * 0.018, -0.026, -0.048)), 0.008, 0.008)], segs=8, cap0=0.0, cap1=0.006)
        part(f'Thumb.{sd}', thumb, 'av_skin', [f'Hand.{sd}'])

    # pelvis + legs (jeans)
    pel = sphere((0.158, 0.106, 0.11), (0, 0.006, 0.79), 18, 10, lambda c: Vector((c.x, c.y, c.z if c.z > 0 else c.z * 0.9)))
    part('Jeans_Pelvis', pel, 'av_jeans', ['Hips', 'UpperLeg.L', 'UpperLeg.R'], bias={'Hips': 0.8})
    for s, sd in ((1, 'L'), (-1, 'R')):
        lz = [(0.82, 0.088, 0.096, 0.088), (0.74, 0.085, 0.09, 0.089), (0.64, 0.077, 0.08, 0.089), (0.54, 0.067, 0.07, 0.09), (0.46, 0.061, 0.064, 0.09),
              (0.43, 0.06, 0.063, 0.09), (0.39, 0.058, 0.06, 0.09), (0.30, 0.056, 0.058, 0.09), (0.20, 0.051, 0.053, 0.09), (0.13, 0.049, 0.05, 0.09),
              (0.10, 0.052, 0.054, 0.09), (0.085, 0.05, 0.052, 0.09)]
        bm = loft([((s * x, -0.005 + (0.012 if z < 0.43 else 0) * (0.43 - z) / 0.35, z), rx, ry, (X, Y)) for z, rx, ry, x in lz], segs=14, cap0=0.0, cap1=0.0)
        part(f'Jeans_Leg.{sd}', bm, 'av_jeans', ['Hips', f'UpperLeg.{sd}', f'LowerLeg.{sd}', f'Foot.{sd}'], bias={'Hips': 1.4, f'Foot.{sd}': 1.6})
        # sneaker upper: lofted along -Y (forward)
        fx = s * 0.09
        ys = [(0.065, 0.052, 0.040, 0.05), (0.045, 0.072, 0.047, 0.07), (0.01, 0.075, 0.05, 0.072), (-0.03, 0.058, 0.052, 0.055),
              (-0.08, 0.046, 0.052, 0.044), (-0.13, 0.038, 0.049, 0.035), (-0.165, 0.032, 0.042, 0.027), (-0.188, 0.03, 0.028, 0.019)]
        up = loft([((fx, y, 0.018 + cz), rx, rz, (X, Z)) for y, cz, rx, rz in ys], segs=14, cap0=0.006, cap1=0.008, ref=Z,
                  shape=lambda t: 1.0 - 0.12 * max(0.0, -math.sin(t)))
        part(f'Shoe.{sd}', up, 'av_shoe', [f'Foot.{sd}', f'Toe.{sd}', f'LowerLeg.{sd}'], bias={f'LowerLeg.{sd}': 2.0}, power=5.0)
        sole = loft([((fx, y, 0.016), rx, 0.016, (X, Z)) for y, rx in [(0.075, 0.04), (0.06, 0.05), (0.0, 0.054), (-0.08, 0.052), (-0.15, 0.047), (-0.19, 0.038), (-0.205, 0.022)]],
                    segs=14, cap0=0.004, cap1=0.006, ref=Z, shape=lambda t: 1.0 / max(0.72, abs(math.cos(t)) ** 0.25 if abs(math.cos(t)) > 0.2 else 0.72))
        for v in sole.verts:
            v.co.z = max(v.co.z, 0.0)
        part(f'Sole.{sd}', sole, 'av_sole', [f'Foot.{sd}', f'Toe.{sd}'])
        for i in range(3):
            lc = rbox((0.05, 0.009, 0.006), (0, 0, 0), r=0.002, seg=1)
            y = -0.035 - i * 0.026
            topz = 0.018 + [0.052, 0.049, 0.046][i] + [0.052, 0.046, 0.04][i] * 0.88
            xf(lc, loc=(fx, y, topz), rot=(math.radians(-25), 0, 0))
            part(f'Lace{i}.{sd}', lc, 'av_cord', [f'Foot.{sd}'])

    return a, P


def avatar_clips(arm):
    po = Poser(arm)
    po.root = 'Hips'
    L, Rr = 'L', 'R'

    def stance(p, arms_down=0.12):
        # arms relaxed just off the body, small elbow bend
        for s, sd in ((1, L), (-1, Rr)):
            p.setdefault(f'UpperArm.{sd}', (0.02, -s * 0.03, 0))
            p.setdefault(f'LowerArm.{sd}', (-0.18, 0, 0))
            p.setdefault(f'Hand.{sd}', (0, 0, s * 0.05))
        return p

    def idle(ph):
        w = 2 * math.pi * ph
        b = math.sin(w)
        p = {'Hips@loc': (0, 0, -0.003 + 0.002 * b), 'Spine': (0.01 * b, 0, 0), 'Chest': (-0.02 * b, 0, 0.01 * math.sin(w + 1)),
             'Neck': (0.015 * b, 0, 0), 'Head': (0, 0.03 * math.sin(w + 0.5), 0.01 * math.sin(w))}
        for s, sd in ((1, L), (-1, Rr)):
            p[f'UpperArm.{sd}'] = (0.03 + 0.02 * math.sin(w + s), -s * 0.05, 0)
            p[f'LowerArm.{sd}'] = (-0.2 - 0.03 * b, 0, 0)
            p[f'UpperLeg.{sd}'] = (0.0, 0, s * 0.02)
            p[f'LowerLeg.{sd}'] = (0.03, 0, 0)
            p[f'Foot.{sd}'] = (-0.03, 0, 0)
        return stance(p)

    def gait(run):
        A = 0.75 if run else 0.48  # thigh swing (rad)

        def fn(ph):
            w = 2 * math.pi * ph
            p = {}
            bob = (0.035 if run else 0.018) * math.cos(2 * w)
            p['Hips@loc'] = (0, 0, -(0.04 if run else 0.015) + bob)
            p['Hips'] = (0.0 if not run else 0.0, 0, 0.08 * math.sin(w))
            p['Spine'] = (-(0.12 if run else 0.03), 0, -0.05 * math.sin(w))
            p['Chest'] = (-(0.06 if run else 0.02), 0, -0.09 * math.sin(w))
            p['Neck'] = ((0.1 if run else 0.03), 0, 0.04 * math.sin(w))
            p['Head'] = ((0.06 if run else 0.0), 0, 0.03 * math.sin(w))
            for s, sd, off in ((1, L, 0.0), (-1, Rr, math.pi)):
                q = w + off
                thigh = -A * math.sin(q)  # negative = forward
                knee = (1.35 if run else 0.75) * max(0.0, math.sin(q - 0.9)) ** 1.2 + 0.08 + (0.25 if run else 0) * max(0, -math.cos(q))
                p[f'UpperLeg.{sd}'] = (thigh - (0.15 if run else 0.0), 0, 0)
                p[f'LowerLeg.{sd}'] = (knee, 0, 0)
                p[f'Foot.{sd}'] = (-0.25 * math.sin(q + 0.6) - (0.1 if run else 0), 0, 0)
                p[f'Toe.{sd}'] = (max(0.0, 0.35 * math.sin(q + 2.0)), 0, 0)
                arm = (0.75 if run else 0.4) * math.sin(q)
                p[f'UpperArm.{sd}'] = (arm, -s * (0.12 if run else 0.06), 0)
                p[f'LowerArm.{sd}'] = (-(1.45 if run else 0.3) - (0.25 if run else 0.15) * max(0, -math.sin(q)), 0, 0)
                p[f'Hand.{sd}'] = (0, 0, s * 0.1)
            return p
        return fn

    def jump(ph):
        # 0-.25 crouch, .25-.45 push off, .45-1 airborne tuck (game holds the last frame while in the air)
        c = ease(ph / 0.22) * (1 - ease((ph - 0.22) / 0.2))
        air = ease((ph - 0.4) / 0.4)
        p = {'Hips@loc': (0, 0, -0.12 * c + 0.02 * air), 'Spine': (-0.25 * c + 0.05 * air, 0, 0), 'Chest': (-0.1 * c, 0, 0), 'Head': (0.25 * c, 0, 0)}
        for s, sd in ((1, L), (-1, Rr)):
            tuck = air * (0.45 if sd == L else 0.25)
            p[f'UpperLeg.{sd}'] = (-0.75 * c - 0.6 * tuck, 0, s * 0.05)
            p[f'LowerLeg.{sd}'] = (1.4 * c + 1.1 * tuck + 0.1 * air, 0, 0)
            p[f'Foot.{sd}'] = (-0.6 * c + 0.4 * air, 0, 0)
            p[f'UpperArm.{sd}'] = (0.55 * c - 0.9 * air, -s * (0.15 + 0.45 * air), 0)
            p[f'LowerArm.{sd}'] = (-0.3 - 0.5 * air, 0, 0)
        return p

    def flop(ph):
        # loose star pose with a slow limp flail; works at any body orientation (the capsule tumbles)
        w = 2 * math.pi * ph
        p = {'Spine': (0.15 + 0.06 * math.sin(w), 0, 0.05 * math.sin(w)), 'Chest': (0.12, 0.05 * math.sin(w + 1), 0), 'Neck': (0.2, 0, 0.1 * math.sin(w + 2)),
             'Head': (0.25 + 0.1 * math.sin(w * 2), 0.15 * math.sin(w), 0)}
        for s, sd in ((1, L), (-1, Rr)):
            k = w + (0 if sd == L else 1.7)
            p[f'UpperArm.{sd}'] = (-0.4 + 0.5 * math.sin(k * 2), -s * (1.35 + 0.35 * math.sin(k)), 0)
            p[f'LowerArm.{sd}'] = (-0.6 - 0.4 * math.sin(k * 2 + 1), 0, 0)
            p[f'Hand.{sd}'] = (0.3 * math.sin(k * 3), 0, s * 0.3)
            p[f'UpperLeg.{sd}'] = (-0.35 + 0.3 * math.sin(k * 2 + 0.5), -s * 0.08, -s * (0.35 + 0.1 * math.sin(k)))
            p[f'LowerLeg.{sd}'] = (0.7 + 0.4 * math.sin(k * 2 + 2), 0, 0)
            p[f'Foot.{sd}'] = (0.4, 0, 0)
        return p

    def sit(ph):
        w = 2 * math.pi * ph
        b = math.sin(w)
        p = {'Hips@loc': (0, 0.06, -0.34), 'Hips': (0, 0, 0), 'Spine': (0.06 + 0.01 * b, 0, 0), 'Chest': (0.04 - 0.015 * b, 0, 0), 'Head': (-0.05, 0, 0)}
        for s, sd in ((1, L), (-1, Rr)):
            p[f'UpperLeg.{sd}'] = (-1.5, 0, -s * 0.06)
            p[f'LowerLeg.{sd}'] = (1.45, 0, 0)
            p[f'Foot.{sd}'] = (0.05, 0, 0)
            p[f'UpperArm.{sd}'] = (-0.35, -s * 0.12, 0)
            p[f'LowerArm.{sd}'] = (-0.9, 0, 0)
            p[f'Hand.{sd}'] = (0, 0, s * 0.2)
        return p

    def type_(ph):
        # upper body at the keyboard, legs in a relaxed stance (works standing at the desk or layered on Sit)
        w = 2 * math.pi * ph
        p = idle(ph)
        p['Spine'] = (-0.06, 0, 0)
        p['Chest'] = (-0.04 + 0.01 * math.sin(w), 0, 0)
        p['Neck'] = (0.12, 0, 0)
        p['Head'] = (0.1 + 0.03 * math.sin(w * 2), 0.04 * math.sin(w), 0)
        for s, sd in ((1, L), (-1, Rr)):
            tap = math.sin(w * 6 + (0 if sd == L else 2.1)) * 0.06 + math.sin(w * 4 + s) * 0.03
            p[f'UpperArm.{sd}'] = (-0.6, -s * 0.12, -s * 0.15)
            p[f'LowerArm.{sd}'] = (-1.15 + tap, 0, -s * 0.45)
            p[f'Hand.{sd}'] = (0.2 - tap * 1.5, 0, -s * 0.3)
        return p

    def wave(ph):
        w = 2 * math.pi * ph
        p = idle(ph)
        p['UpperArm.R'] = (-0.2, 2.6, 0)
        p['LowerArm.R'] = (-0.5 + 0.0, 0.45 * math.sin(w * 2), 0)
        p['Hand.R'] = (0, 0.2 * math.sin(w * 2), 0)
        p['Head'] = (0.0, -0.1, -0.08)
        return p

    def dance(ph):
        w = 2 * math.pi * ph
        p = {'Hips@loc': (0.03 * math.sin(w * 2), 0, -0.03 + 0.03 * abs(math.sin(w * 2))), 'Hips': (0, 0, 0.25 * math.sin(w * 2)),
             'Spine': (0, 0.12 * math.sin(w * 2), 0), 'Chest': (0, 0.1 * math.sin(w * 2 + 0.5), -0.2 * math.sin(w * 2)),
             'Head': (0.1 * math.sin(w * 4), 0.15 * math.sin(w * 2 + 1), 0)}
        for s, sd in ((1, L), (-1, Rr)):
            k = w * 2 + (0 if sd == L else math.pi)
            p[f'UpperArm.{sd}'] = (-0.3, -s * (2.2 + 0.4 * math.sin(k)), 0)
            p[f'LowerArm.{sd}'] = (-0.6 - 0.3 * math.sin(k), 0, 0)
            p[f'UpperLeg.{sd}'] = (-0.3 * max(0, math.sin(k)), 0, 0)
            p[f'LowerLeg.{sd}'] = (0.5 * max(0, math.sin(k)) + 0.1, 0, 0)
        return p

    po.clip('Idle', 72, idle)
    po.clip('Walk', 30, gait(False))
    po.clip('Run', 20, gait(True))
    po.clip('Jump', 24, jump, loop=False)
    po.clip('Flop', 36, flop)
    po.clip('Sit', 60, sit)
    po.clip('Type', 36, type_)
    po.clip('Wave', 30, wave)
    po.clip('Dance', 30, dance)


# ------------------------------------------------------------------ CAT
CAT_BONES = [
    ('Hips', (0, 0.12, 0.2), (0, 0.04, 0.215), None, True),
    ('Spine', (0, 0.04, 0.215), (0, -0.06, 0.22), 'Hips', True),
    ('Chest', (0, -0.06, 0.22), (0, -0.14, 0.215), 'Spine', True),
    ('Neck', (0, -0.14, 0.215), (0, -0.18, 0.27), 'Chest', True),
    ('Head', (0, -0.18, 0.27), (0, -0.25, 0.28), 'Neck', True),
    ('Tail1', (0, 0.15, 0.215), (0, 0.22, 0.22), 'Hips', True),
    ('Tail2', (0, 0.22, 0.22), (0, 0.28, 0.25), 'Tail1', True),
    ('Tail3', (0, 0.28, 0.25), (0, 0.32, 0.30), 'Tail2', True),
    ('Tail4', (0, 0.32, 0.30), (0, 0.34, 0.36), 'Tail3', True),
]
for s, sd in ((1, 'L'), (-1, 'R')):
    CAT_BONES += [
        (f'Arm.{sd}', (s * 0.045, -0.12, 0.2), (s * 0.045, -0.115, 0.1), 'Chest', True),
        (f'Fore.{sd}', (s * 0.045, -0.115, 0.1), (s * 0.045, -0.12, 0.02), f'Arm.{sd}', True),
        (f'Paw.{sd}', (s * 0.045, -0.12, 0.02), (s * 0.045, -0.15, 0.008), f'Fore.{sd}', True),
        (f'Thigh.{sd}', (s * 0.05, 0.1, 0.19), (s * 0.05, 0.07, 0.11), 'Hips', True),
        (f'Shin.{sd}', (s * 0.05, 0.07, 0.11), (s * 0.05, 0.12, 0.05), f'Thigh.{sd}', True),
        (f'Foot.{sd}', (s * 0.05, 0.12, 0.05), (s * 0.05, 0.11, 0.012), f'Shin.{sd}', True),
        (f'Ear.{sd}', (s * 0.03, -0.2, 0.31), (s * 0.038, -0.2, 0.345), 'Head', True),
    ]


def build_cat():
    a = C.Asset('cat', ao_res=256)
    P = {}

    def part(name, bm, spec, bones, **kw):
        P[name] = (bones, kw.pop('power', 6.0), kw.pop('bias', None))
        return a.part(name, bm, spec, bevel=0, shade_angle=kw.pop('shade', 75), **kw)

    # body: rump -> chest -> neck, deeper chest, belly tuck
    rings = [(0.165, 0.198, 0.02, 0.025), (0.15, 0.2, 0.048, 0.055), (0.11, 0.205, 0.062, 0.07), (0.05, 0.21, 0.058, 0.066),
             (-0.02, 0.212, 0.056, 0.068), (-0.08, 0.212, 0.058, 0.074), (-0.13, 0.215, 0.054, 0.07), (-0.16, 0.24, 0.042, 0.05),
             (-0.18, 0.265, 0.034, 0.038)]
    bm = loft([((0, y, z), rx, rz, (X, Z)) for y, z, rx, rz in rings], segs=14, cap0=0.006, cap1=None, ref=Z)
    bmesh.ops.holes_fill(bm, edges=[e for e in bm.edges if e.is_boundary], sides=0)
    bmesh.ops.triangulate(bm, faces=[f for f in bm.faces if len(f.verts) > 4])
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    part('Cat_Body', bm, 'cat_fur', ['Hips', 'Spine', 'Chest', 'Neck', 'Tail1'], bias={'Tail1': 2.5})

    def cat_head(c):
        if c.y < 0 and c.z < 0.35:  # muzzle
            k = max(0, -c.y) * max(0, 0.35 - c.z)
            c.y -= 0.35 * k
            c.x *= 1 - 0.25 * k
        if c.z < -0.2:
            c.x *= 0.85
        return c
    head = sphere((0.052, 0.05, 0.045), (0, -0.205, 0.282), 16, 12, cat_head)
    part('Cat_Head', head, 'cat_fur', ['Head'])
    for s, sd in ((1, 'L'), (-1, 'R')):
        ear = bmesh.new()
        base = Vector((s * 0.03, -0.2, 0.312))
        tip = Vector((s * 0.04, -0.195, 0.352))
        vs = [ear.verts.new(base + Vector((math.cos(t) * 0.016, math.sin(t) * 0.009 * (0.4 if math.sin(t) > 0 else 1), 0))) for t in [2 * math.pi * i / 6 for i in range(6)]]
        tp = ear.verts.new(tip)
        bp = ear.verts.new(base + Vector((0, 0.0, -0.006)))
        for i in range(6):
            ear.faces.new((vs[i], vs[(i + 1) % 6], tp))
            ear.faces.new((vs[(i + 1) % 6], vs[i], bp))
        bmesh.ops.recalc_face_normals(ear, faces=ear.faces)
        part(f'Cat_Ear.{sd}', ear, 'cat_fur', [f'Ear.{sd}'])
        eye = sphere((0.011, 0.007, 0.0095), (s * 0.022, -0.248, 0.292), 10, 6)
        xf(eye, rot=(0, 0, s * math.radians(-20)), pivot=(s * 0.022, -0.248, 0.292))
        part(f'Cat_Eye.{sd}', eye, 'cat_eye', ['Head'])
        # legs
        fl = loft([((s * 0.045, -0.12, 0.2), 0.026, 0.03, (X, Y)), ((s * 0.046, -0.118, 0.14), 0.02, 0.022, (X, Y)), ((s * 0.045, -0.115, 0.1), 0.016, 0.017, (X, Y)),
                   ((s * 0.045, -0.118, 0.05), 0.014, 0.015, (X, Y)), ((s * 0.045, -0.122, 0.02), 0.015, 0.016, (X, Y))], segs=10, cap0=None, cap1=None)
        bmesh.ops.holes_fill(fl, edges=[e for e in fl.edges if e.is_boundary], sides=0)
        bmesh.ops.triangulate(fl, faces=[f for f in fl.faces if len(f.verts) > 4])
        bmesh.ops.recalc_face_normals(fl, faces=fl.faces)
        part(f'Cat_ArmLeg.{sd}', fl, 'cat_fur', ['Chest', f'Arm.{sd}', f'Fore.{sd}', f'Paw.{sd}'], bias={'Chest': 1.6})
        paw = sphere((0.018, 0.026, 0.012), (s * 0.045, -0.132, 0.012), 10, 6, lambda c: Vector((c.x, c.y, max(c.z, -0.9))))
        part(f'Cat_Paw.{sd}', paw, 'cat_fur', [f'Paw.{sd}', f'Fore.{sd}'])
        hl = loft([((s * 0.05, 0.1, 0.2), 0.032, 0.045, (X, Y)), ((s * 0.052, 0.085, 0.15), 0.03, 0.04, (X, Y)), ((s * 0.05, 0.07, 0.11), 0.02, 0.025, (X, Y)),
                   ((s * 0.05, 0.095, 0.08), 0.014, 0.016, (X, Y)), ((s * 0.05, 0.12, 0.05), 0.013, 0.014, (X, Y)), ((s * 0.05, 0.115, 0.02), 0.014, 0.015, (X, Y))],
                  segs=12, cap0=None, cap1=None)
        bmesh.ops.holes_fill(hl, edges=[e for e in hl.edges if e.is_boundary], sides=0)
        bmesh.ops.triangulate(hl, faces=[f for f in hl.faces if len(f.verts) > 4])
        bmesh.ops.recalc_face_normals(hl, faces=hl.faces)
        part(f'Cat_HindLeg.{sd}', hl, 'cat_fur', ['Hips', f'Thigh.{sd}', f'Shin.{sd}', f'Foot.{sd}'], bias={'Hips': 1.6})
        hp = sphere((0.017, 0.028, 0.012), (s * 0.05, 0.103, 0.012), 10, 6)
        part(f'Cat_HindPaw.{sd}', hp, 'cat_fur', [f'Foot.{sd}'])
    nose = sphere((0.008, 0.005, 0.005), (0, -0.264, 0.282), 8, 5)
    part('Cat_Nose', nose, 'cat_nose', ['Head'])
    tail = loft([((0, 0.15, 0.212), 0.016, 0.016), ((0, 0.22, 0.22), 0.015, 0.015), ((0, 0.28, 0.25), 0.014, 0.014), ((0, 0.32, 0.30), 0.0135, 0.0135),
                 ((0, 0.34, 0.36), 0.013, 0.013), ((0, 0.343, 0.375), 0.009, 0.009)], segs=8, cap0=0.0, cap1=0.005, ref=X)
    part('Cat_Tail', tail, 'cat_fur', ['Hips', 'Tail1', 'Tail2', 'Tail3', 'Tail4'], bias={'Hips': 2.5})
    return a, P


def cat_colours(ob):
    """Orange tabby: dark stripes across the back/tail/legs, cream belly, chest, muzzle and paws."""
    me = ob.data
    ca = me.color_attributes.new('Col', 'BYTE_COLOR', 'CORNER')
    orange, dark, cream = np.array(lin('#d9822b')), np.array(lin('#7a3a10')), np.array(lin('#f4e6cc'))
    cols = []
    for lp in me.loops:
        v = ob.matrix_world @ me.vertices[lp.vertex_index].co
        n = me.vertices[lp.vertex_index].normal
        stripe = 0.5 + 0.5 * math.sin(v.y * 95 + 6 * math.sin(v.x * 40) + v.z * 30)
        stripe = max(0.0, (stripe - 0.4) / 0.6) ** 0.7 * (1.0 if v.z > 0.18 or v.y > 0.15 else 0.6)
        if v.z < 0.27 and v.y < -0.17 and abs(v.x) < 0.05 and v.z > 0.18:
            stripe *= 0.3
        c = orange * (1 - stripe) + dark * stripe
        belly = max(0.0, min(1.0, (-n.z - 0.2) * 2)) * (1 if v.z > 0.12 else 0)
        chest = 1.0 if (v.y < -0.13 and v.z < 0.24 and n.y < -0.2 and v.z > 0.12) else 0.0
        muzzle = 1.0 if (v.y < -0.235 and v.z < 0.285) else 0.0
        paws = 1.0 if v.z < 0.03 else 0.0
        tip = 1.0 if v.z > 0.36 and v.y > 0.3 else 0.0
        w = max(belly, chest, muzzle, paws, tip * 0.0)
        c = c * (1 - w) + cream * w
        cols.append((*c, 1.0))
    ca.data.foreach_set('color', np.array(cols, np.float32).ravel())
    me.color_attributes.active_color = ca
    me.color_attributes.render_color_index = 0


def cat_clips(arm):
    po = Poser(arm)
    po.root = 'Hips'

    def legs_stand(p):
        for sd in ('L', 'R'):
            p.setdefault(f'Arm.{sd}', (0, 0, 0))
        return p

    def idle(ph):
        w = 2 * math.pi * ph
        return {'Spine': (0.01 * math.sin(w), 0, 0), 'Head': (0.05 * math.sin(w * 0.5), 0.1 * math.sin(w), 0),
                'Tail1': (0.1, 0, 0.25 * math.sin(w)), 'Tail2': (0.1, 0, 0.3 * math.sin(w - 0.7)), 'Tail3': (0.05, 0, 0.35 * math.sin(w - 1.4)),
                'Tail4': (0, 0, 0.3 * math.sin(w - 2.1)), 'Ear.L': (0, 0, 0.1 * max(0, math.sin(w * 3)) ** 8)}

    def walk(ph):
        w = 2 * math.pi * ph
        p = {'Hips@loc': (0, 0, 0.004 * math.cos(2 * w)), 'Spine': (0, 0, 0.06 * math.sin(w)), 'Chest': (0, 0, -0.05 * math.sin(w)),
             'Head': (-0.05, 0, 0.04 * math.sin(w)), 'Tail1': (-0.15, 0, 0.15 * math.sin(w)), 'Tail2': (0.1, 0, 0.2 * math.sin(w - 0.6)),
             'Tail3': (0.15, 0, 0.25 * math.sin(w - 1.2)), 'Tail4': (0.1, 0, 0.25 * math.sin(w - 1.8))}
        # lateral sequence: LH, LF, RH, RF
        for sd, off in (('L', 0.0), ('R', math.pi)):
            q = w + off
            p[f'Thigh.{sd}'] = (0.45 * math.sin(q), 0, 0)
            p[f'Shin.{sd}'] = (-0.35 * max(0, math.sin(q + 1.2)), 0, 0)
            p[f'Foot.{sd}'] = (0.3 * max(0, math.sin(q + 1.5)), 0, 0)
            f = q + math.pi / 2
            p[f'Arm.{sd}'] = (0.4 * math.sin(f), 0, 0)
            p[f'Fore.{sd}'] = (-0.6 * max(0, math.sin(f + 1.3)), 0, 0)
            p[f'Paw.{sd}'] = (0.5 * max(0, math.sin(f + 1.6)), 0, 0)
        return p

    def sit(ph):
        w = 2 * math.pi * ph
        p = {'Hips@loc': (0, 0.02, -0.13), 'Hips': (-0.85, 0, 0), 'Spine': (-0.1, 0, 0), 'Chest': (-0.1, 0, 0), 'Neck': (0.7, 0, 0),
             'Head': (0.3, 0.12 * math.sin(w), 0), 'Tail1': (-0.2, 0, 0.9), 'Tail2': (0.0, 0, 0.8), 'Tail3': (0.0, 0, 0.6 + 0.15 * math.sin(w * 2)),
             'Tail4': (0, 0, 0.4 + 0.25 * math.sin(w * 2 - 0.6))}
        for sd in ('L', 'R'):
            p[f'Thigh.{sd}'] = (-0.5, 0, 0)
            p[f'Shin.{sd}'] = (2.4, 0, 0)
            p[f'Foot.{sd}'] = (-2.2, 0, 0)
            p[f'Arm.{sd}'] = (1.0, 0, 0)
            p[f'Fore.{sd}'] = (0.05, 0, 0)
            p[f'Paw.{sd}'] = (0.0, 0, 0)
        return p

    def sleep(ph):
        # curled loaf: legs tucked, chin on the paws, tail wrapped round, slow breathing
        w = 2 * math.pi * ph
        br = math.sin(w)
        p = {'Hips@loc': (0, 0, -0.125), 'Hips': (0, 0, 0.25), 'Spine': (0.02 * br, 0, 0.25), 'Chest': (-0.02 * br, 0, 0.25), 'Neck': (0.55, 0, 0.3),
             'Head': (0.25, 0.25, 0.2), 'Tail1': (-1.05, 0, -0.9), 'Tail2': (-0.2, 0, -0.9), 'Tail3': (0, 0, -0.8), 'Tail4': (0, 0, -0.6)}
        for sd in ('L', 'R'):
            p[f'Thigh.{sd}'] = (-1.3, 0, 0)
            p[f'Shin.{sd}'] = (2.5, 0, 0)
            p[f'Foot.{sd}'] = (-1.0, 0, 0)
            p[f'Arm.{sd}'] = (1.4, 0, 0)
            p[f'Fore.{sd}'] = (-2.6, 0, 0)
            p[f'Paw.{sd}'] = (1.2, 0, 0)
        return p

    def eat(ph):
        w = 2 * math.pi * ph
        chew = 0.08 * math.sin(w * 4)
        p = {'Hips@loc': (0, 0, -0.01), 'Chest': (0.15, 0, 0), 'Neck': (0.7 + chew, 0, 0), 'Head': (0.4 + chew, 0.05 * math.sin(w), 0),
             'Tail1': (0.1, 0, 0.2 * math.sin(w)), 'Tail2': (0.1, 0, 0.25 * math.sin(w - 0.6)), 'Tail3': (0, 0, 0.3 * math.sin(w - 1.2)),
             'Tail4': (0, 0, 0.3 * math.sin(w - 1.8))}
        for sd in ('L', 'R'):
            p[f'Arm.{sd}'] = (-0.15, 0, 0)
            p[f'Fore.{sd}'] = (0.25, 0, 0)
            p[f'Paw.{sd}'] = (-0.1, 0, 0)
            p[f'Thigh.{sd}'] = (-0.2, 0, 0)
            p[f'Shin.{sd}'] = (-0.3, 0, 0)
            p[f'Foot.{sd}'] = (0.3, 0, 0)
        return p

    po.clip('Idle', 60, idle)
    po.clip('Walk', 24, walk)
    po.clip('Sit', 60, sit)
    po.clip('Sleep', 90, sleep)
    po.clip('Eat', 30, eat)


# ------------------------------------------------------------------ driver
def finish(a, P, bones, arm_name, mats, out, qa_on, review_dir, clips, max_tris, colour=None):
    for o in a.parts:
        a._box_uv(o)
    ao = a._bake_ao()
    aoimg = ao[0] if ao else None
    cache = {}
    for o in a.parts:
        for i, s in enumerate(o['spec'].split(',')):
            if s not in cache:
                cache[s] = mats[s](aoimg)
            o.data.materials[i] = cache[s]
    for m in [m for m in bpy.data.materials if m.name.startswith('_ph_') or m.name == '_aobake']:
        bpy.data.materials.remove(m)
    arm = build_armature(arm_name, bones)
    for o in a.parts:
        bl, power, bias = P[o.name]
        skin_part(o, arm, bl, power, bias)
    print('tris by part:', sorted(((C.tri_count(o.data), o.name) for o in a.parts), reverse=True)[:14])
    qa_res = run_qa([o.name for o in a.parts]) if qa_on else None
    print('QA:', json.dumps(qa_res, indent=1)[:3000])
    # join into one skinned mesh
    vl = bpy.context.view_layer
    for o in vl.objects:
        o.select_set(False)
    for o in a.parts:
        o.select_set(True)
    vl.objects.active = a.parts[0]
    with bpy.context.temp_override(active_object=a.parts[0], selected_objects=a.parts, selected_editable_objects=a.parts, object=a.parts[0]):
        bpy.ops.object.join()
    body = vl.objects.active
    body.name = body.data.name = f'{arm_name}_Mesh'
    body.parent = arm
    body.matrix_parent_inverse = Matrix()
    mod = body.modifiers.new('Armature', 'ARMATURE')
    mod.object = arm
    bpy.data.objects.remove(a.root)
    if colour:
        colour(body)
    body.data.uv_layers.active = body.data.uv_layers['UV0']
    body.data.uv_layers['UV0'].active_render = True
    tris = C.tri_count(body.data)
    bpy.context.scene.render.fps = FPS
    clips(arm)
    path = out / f'{a.name}.glb'
    info = export_skinned(path, arm)
    j = info['json']
    if review_dir:
        a.parts = [body]
        review_poses(a, arm, os.path.join(review_dir, f'{a.name}.png'))
    entry = dict(file=path.name, bytes=info['bytes'], triangles=tris, bones=len(arm.data.bones),
                 materials=[m['name'] for m in j.get('materials', [])], images=len(j.get('images', [])),
                 animations={an['name']: round(max(j['accessors'][s['input']]['max'][0] for s in an['samplers']), 3) for an in j.get('animations', [])},
                 extensions=j.get('extensionsUsed', []), qa=qa_res)
    assert tris <= max_tris, f'{a.name}: {tris} tris over the {max_tris} budget'
    return entry


def review_poses(a, arm, path):
    """Rest-pose contact sheet plus one sheet per clip at mid-cycle (deformation check)."""
    from PIL import Image
    sheets = []
    ad = arm.animation_data
    tracks = list(ad.nla_tracks) if ad else []
    for t in tracks:
        t.mute = True
    for pb in arm.pose.bones:
        pb.rotation_quaternion = (1, 0, 0, 0)
        pb.location = (0, 0, 0)
    bpy.context.view_layer.update()
    top = max((a.parts[0].matrix_world @ Vector(c)).z for c in a.parts[0].bound_box)
    hc = Vector((0, -0.02, top - 0.11 if top > 1 else top * 0.75))
    hd = 0.55 if top > 1 else 0.6
    C.review(a, path.replace('.png', '_rest.png'), cams=[(Vector((0, -3.2, top * 0.55)) if top > 1 else Vector((0.3, -1.2, 0.35)), Vector((0, 0, top * 0.5))),
                                                         (Vector((2.2, -2.2, top * 0.8)) if top > 1 else Vector((-0.9, 0.9, 0.5)), Vector((0, 0, top * 0.5))),
                                                         (hc + Vector((0.12, -hd, 0.02)), hc), (hc + Vector((-0.3, hd * 0.6, 0.1)), hc)], res=480)
    sheets.append(path.replace('.png', '_rest.png'))
    for t in tracks:
        t.mute = False
        st = t.strips[0]
        bpy.context.scene.frame_set(int(st.frame_start + (st.frame_end - st.frame_start) * 0.3))
        p = path.replace('.png', f'_{t.name}.png')
        dg = bpy.context.evaluated_depsgraph_get()
        ev = a.parts[0].evaluated_get(dg)
        zs = [(a.parts[0].matrix_world @ v.co).z for v in ev.to_mesh().vertices]
        ev.to_mesh_clear()
        print(f'pose {t.name}: min z {min(zs):.3f} max z {max(zs):.3f}')
        C.review(a, p, cams=None, res=300)
        sheets.append(p)
        t.mute = True
    for o in list(bpy.data.objects):
        if o.name.startswith('rv_'):
            bpy.data.objects.remove(o)
    print('review:', sheets)
    _ = Image


def run_qa(names):
    sp = C.HERE.parent.parent / '.claude' / 'skills' / 'blender-asset-qa' / 'scripts'
    if not sp.exists():
        return {'skipped': 'blender-asset-qa script not found'}
    if str(sp) not in sys.path:
        sys.path.insert(0, str(sp))
    import qa_check
    bpy.context.view_layer.update()
    r = qa_check.run(objects=names, profile='game', eps=0.0005, tol=0.004)
    for n in names:
        ob = bpy.data.objects[n]
        ob.data.uv_layers.active = ob.data.uv_layers['UV1']
    r1 = qa_check.run(objects=names, profile='game', eps=0.0005, tol=0.004)
    for n in names:
        ob = bpy.data.objects[n]
        ob.data.uv_layers.active = ob.data.uv_layers['UV0']
    uv1 = max([m.get('uv_overlap_pct', 0) for m in r1['objects'].values()] or [0])
    e = list(r['errors']) + ([f'UV1 (AO) overlap {uv1}%'] if uv1 > 2 else [])
    w = [x for x in r['warnings'] if 'UV overlap' not in x]
    return dict(passed=not e, errors=e, warnings=w, ground_z=r['ground_z'], uv1_ao_overlap_pct_max=uv1)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--only', default='')
    ap.add_argument('--no-qa', action='store_true')
    ap.add_argument('--review', default='')
    ap.add_argument('--out', default=str(OUT))
    args = ap.parse_args(sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else sys.argv[1:])
    out = C.pathlib.Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    T = make_textures()
    mpath = out / 'manifest.json'
    man = json.loads(mpath.read_text()) if mpath.exists() else {}
    assets = man.get('assets', {})
    only = args.only.split(',') if args.only else ['avatar', 'cat']
    if 'avatar' in only:
        a, P = build_avatar()
        mats = {
            'av_hoodie': lambda ao: material('M_hoodie', lin('#4a6fa5'), 0.92, tex=T['knit_n'], color=T['knit_c'], nstr=0.6, ao=ao),
            'av_jeans': lambda ao: material('M_jeans', (1, 1, 1), 0.85, tex=T['denim_n'], color=T['denim_c'], nstr=0.5, ao=ao),
            'av_skin': lambda ao: material('M_skin', lin('#e2ad8c'), 0.52, tex=T['skin_n'], nstr=0.15, ao=ao),
            'av_hair': lambda ao: material('M_hair', lin('#3a281b'), 0.55, tex=T['hair_n'], nstr=0.6, ao=ao),
            'av_brow': lambda ao: material('M_brow', lin('#3a281b'), 0.7),
            'av_shoe': lambda ao: material('M_shoe', lin('#b8322e'), 0.7, tex=T['canvas_n'], nstr=0.5, ao=ao),
            'av_sole': lambda ao: material('M_sole', lin('#f1efe8'), 0.55, ao=ao),
            'av_eye': lambda ao: material('M_eye', lin('#f4f2ee'), 0.15),
            'av_iris': lambda ao: material('M_iris', lin('#3b2414'), 0.08),
            'av_lips': lambda ao: material('M_lips', lin('#b66a5e'), 0.45),
            'av_cord': lambda ao: material('M_cord', lin('#f2f2ee'), 0.6),
        }
        assets['avatar'] = finish(a, P, AV_BONES, 'Avatar', mats, out, not args.no_qa, args.review, avatar_clips, 8000)
        assets['avatar'].update(
            origin='feet centre (floor y = 0), faces +Z, 1.47 m tall; game Avatar offsets it by -0.65 (physics capsule centre)',
            cosmetic_material='M_hoodie (texture is neutral grey knit: material.color is the hoodie colour); every other material is fixed (noSkin)',
            attach_bones=['Head', 'Chest', 'Hand.L', 'Hand.R'],
            clip_notes={'Walk': 'nominal 1.4 m/s', 'Run': 'nominal 3.6 m/s', 'Jump': 'one-shot, hold the last frame in the air',
                        'Type': 'upper body at a keyboard, legs idle', 'Sit': 'pelvis drops 0.34 m (seat at ~0.45 m)', 'Flop': 'ragdoll flail, loop'})
        print('avatar', assets['avatar']['triangles'], 'tris', assets['avatar']['bytes'] // 1024, 'KB')
    if 'cat' in only:
        a, P = build_cat()
        mats = {
            'cat_fur': lambda ao: material('M_fur', (1, 1, 1), 0.85, tex=T['fur_n'], nstr=0.5, ao=ao, vcol=True),
            'cat_eye': lambda ao: material('M_cat_eye', lin('#7fae3a'), 0.05, emit=(lin('#7fae3a'), 0.15)),
            'cat_nose': lambda ao: material('M_cat_nose', lin('#d98a8a'), 0.4),
        }
        assets['cat'] = finish(a, P, CAT_BONES, 'Cat', mats, out, not args.no_qa, args.review, cat_clips, 3000, colour=cat_colours)
        assets['cat'].update(origin='feet centre (floor y = 0), faces +Z', clip_notes={'Walk': 'nominal 0.8 m/s'})
        print('cat', assets['cat']['triangles'], 'tris', assets['cat']['bytes'] // 1024, 'KB')
    man = dict(generator='tools/blender/build_characters.py (Blender bpy 5.3)',
               coordinate_system='glTF Y-up, metres, origin at the feet, front faces +Z.',
               loader='GLTFLoader + MeshoptDecoder; SkinnedMesh + AnimationMixer (clips by name). Clone with SkeletonUtils.clone.',
               ao_note='Baked AO in occlusionTexture on TEXCOORD_1.',
               total_bytes=sum(v['bytes'] for v in assets.values()), assets=assets)
    mpath.write_text(json.dumps(man, indent=1))
    fails = [(k, v['qa']['errors']) for k, v in assets.items() if v.get('qa') and not v['qa'].get('passed', True)]
    print('total', man['total_bytes'] / 1e6, 'MB')
    assert man['total_bytes'] < 6_000_000
    assert not fails, f'QA errors: {fails}'


if __name__ == '__main__':
    main()
