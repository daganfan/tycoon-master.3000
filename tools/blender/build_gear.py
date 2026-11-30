"""Builds the shop "gear" GLBs into public/assets/decor/gear_<prop>.glb (+ manifest_gear.json) with Blender (bpy 5.x).

    python tools/blender/build_gear.py [--only headset,router] [--no-qa] [--review DIR]

Each model mirrors its recipe in src/world/decor/gear.ts (GEAR_RECIPES: same footprint, so the recipe's collider still
fits) and is loaded by src/world/assets/decor.ts (manifest key `gear_<prop>`). Same authoring conventions and helpers as
build_decor_a.py (game space, Builder, FX<i> nodes, FXMAT<i> materials where fx[i] of the recipe drives a material, with i
the index in the array the recipe's build() returns). Batch 1 is below; add further batches as more `@recipe def r_<prop>`
functions and append the prop to ORDER.
"""
import argparse
import json
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bpy  # noqa: E402,F401
from mathutils import Vector  # noqa: E402

import bl_common as C  # noqa: E402
import build_assets as BA  # noqa: E402
import build_decor_a as D  # noqa: E402
from build_decor_a import chrome, ceramic, glass, glow, matte, metal, plastic, rubber, _rot  # noqa: E402,F401

REPO = C.HERE.parent.parent
OUT = REPO / 'public' / 'assets' / 'decor'
GROUP = 'gear'
PI = math.pi
H = PI / 2
RECIPES = {}


def recipe(fn):
    RECIPES['gear_' + fn.__name__[2:]] = fn
    return fn


def link(b, p0, p1, w, d, m):
    """Flat bar between two points of the same height (rotation about Y only)."""
    dx, dz = p1[0] - p0[0], p1[2] - p0[2]
    b.box(math.hypot(dx, dz), w, d, m, ((p0[0] + p1[0]) / 2, p0[1], (p0[2] + p1[2]) / 2), (0, math.atan2(-dz, dx), 0), 0.004)


# ================================================================= batch 1
# QA rule of thumb: every detail protrudes >= 2 mm from its host face (the z-fight check works at ~1 mm).
@recipe
def r_headset(b, v):
    black = plastic('#1c1d21', 0.35)
    foam = matte('#2c2c30', 0.9)
    steel = metal('#3a3a40', 0.3)
    rgb = glow('#29f0ff', 1.6, fx=0)  # fx[0] hue
    b.cyl(0.05, 0.055, 0.012, black, (0, 0.006, 0), None, 22)
    b.cyl(0.008, 0.008, 0.23, steel, (0, 0.125, 0), None, 10, bev=0)
    b.cyl(0.02, 0.014, 0.012, black, (0, 0.244, 0), None, 14)
    b.torus(0.085, 0.012, black, (0, 0.17, 0), (0, H, 0), PI, 6, 20)
    for s in (-1, 1):
        b.box(0.014, 0.075, 0.016, steel, (0, 0.14, s * 0.088), None, 0.004)  # yoke band -> cup
        b.cyl(0.045, 0.045, 0.035, black, (0, 0.11, s * 0.085), (H, 0, 0), 16)
        b.cyl(0.036, 0.04, 0.006, plastic('#2b2c31', 0.3), (0, 0.11, s * 0.1055), (H, 0, 0), 20, bev=0)
        b.torus(0.035, 0.012, foam, (0, 0.11, s * 0.065), None, 2 * PI, 5, 12)
        b.torus(0.044, 0.003, rgb, (0, 0.11, s * 0.103), None, 2 * PI, 4, 16)
    b.tube([(0, 0.09, 0.1), (0.05, 0.07, 0.11), (0.09, 0.08, 0.09)], 0.004, black, 6, 8)
    b.sph(0.01, rubber('#222222'), (0.09, 0.08, 0.09), None, 10)


@recipe
def r_router(b, v):
    b.box(0.22, 0.032, 0.14, plastic('#17181b', 0.25), (0, 0.019, 0), None, 0.01)
    for x in (-0.09, 0.09):
        for z in (-0.055, 0.055):
            b.cyl(0.008, 0.009, 0.005, rubber('#0c0c0d'), (x, 0.0025, z), None, 10, bev=0)
    for i in range(7):  # top vents
        b.box(0.1, 0.004, 0.004, matte('#08090a'), (0.0, 0.035, -0.02 + i * 0.011), None, 0, 0)
    for i in range(4):  # LAN ports on the back
        b.box(0.018, 0.012, 0.007, matte('#050506'), (-0.075 + i * 0.026, 0.02, -0.07), None, 0, 0)
    b.box(0.018, 0.012, 0.007, matte('#1d4fd0'), (0.045, 0.02, -0.07), None, 0, 0)
    b.cyl(0.005, 0.005, 0.008, rubber('#111111'), (0.09, 0.02, -0.07), (H, 0, 0), 8, bev=0)
    for i in range(6):
        x = -0.09 + i * 0.036
        b.cyl(0.006, 0.008, 0.14, plastic('#17181b', 0.3), (x, 0.1, -0.06), (-0.15 * (i % 2), 0, (i - 2.5) * 0.12), 10, bev=0)
        b.cyl(0.0105, 0.0105, 0.018, plastic('#0f1012', 0.3), (x, 0.037, -0.06), None, 10, bev=0)  # hinge boss
    for i in range(5):
        b.sph(0.003, glow('#ffb030' if i == 4 else '#3dff8a', 2), (-0.06 + i * 0.03, 0.03, 0.0705), None, 8)


@recipe
def r_monarm(b, v):
    m = metal('#2a2b2f', 0.3)
    ch = chrome()
    b.box(0.08, 0.03, 0.08, m, (0, 0.015, 0), None, 0.006)
    b.cyl(0.012, 0.012, 0.012, m, (0, 0.034, 0), None, 14, bev=0)  # collar
    b.cyl(0.015, 0.015, 0.35, ch, (0, 0.2, 0), None, 16)
    b.cyl(0.02, 0.02, 0.014, m, (0, 0.3, 0), None, 16, bev=0.002)  # joint 1
    b.cyl(0.016, 0.016, 0.01, m, (0, 0.378, 0), None, 14, bev=0.002)  # pole cap
    link(b, (0.0, 0.3, 0.0), (0.15, 0.3, 0.075), 0.02, 0.035, m)
    b.cyl(0.02, 0.02, 0.06, m, (0.15, 0.315, 0.075), None, 16, bev=0.002)  # joint 2 spans both arm heights
    link(b, (0.15, 0.33, 0.075), (0.2, 0.33, 0.16), 0.02, 0.03, m)
    b.cyl(0.015, 0.015, 0.04, m, (0.2, 0.335, 0.16), None, 14, bev=0.002)  # swivel
    b.box(0.1, 0.1, 0.012, m, (0.2, 0.34, 0.17), None, 0.006)  # VESA plate
    for x in (-0.0375, 0.0375):
        for y in (-0.0375, 0.0375):
            b.cyl(0.0045, 0.0045, 0.004, ch, (0.2 + x, 0.34 + y, 0.178), (H, 0, 0), 8, bev=0)
    b.box(0.014, 0.014, 0.012, m, (0, 0.33, -0.017), None, 0.002)  # cable clip
    b.cyl(0.004, 0.004, 0.05, matte('#111113'), (0.0, 0.33, -0.024), None, 8, bev=0)


@recipe
def r_ups(b, v):
    b.box(0.16, 0.3, 0.36, plastic('#1d1e22', 0.4), (0, 0.154, 0), None, 0.012)
    for x in (-0.06, 0.06):
        for z in (-0.14, 0.14):
            b.cyl(0.012, 0.014, 0.006, rubber('#0b0b0c'), (x, 0.003, z), None, 10, bev=0)
    b.box(0.14, 0.27, 0.004, plastic('#101114', 0.3), (0, 0.15, 0.18), None, 0.003)  # face plate (front .182)
    b.box(0.09, 0.05, 0.004, plastic('#08090a', 0.1), (0, 0.24, 0.183), None, 0.0015)  # LCD bezel
    b.box(0.08, 0.04, 0.004, glow('#46c8ff', 1.2, fx=0), (0, 0.24, 0.185), None, 0, 0)  # fx[0] pulse
    b.cyl(0.016, 0.016, 0.004, plastic('#26272c', 0.3), (0, 0.18, 0.1825), (H, 0, 0), 16, bev=0)
    b.cyl(0.012, 0.012, 0.004, glow('#3dff8a', 1.5), (0, 0.18, 0.1855), (H, 0, 0), 14, bev=0)
    for i in range(6):
        b.box(0.12, 0.006, 0.004, plastic('#2c2d33'), (0, 0.05 + i * 0.018, 0.182), None, 0.001)
    for x in (-0.02, 0.02):  # top ventilation
        b.box(0.008, 0.004, 0.2, matte('#08090a'), (x, 0.304, 0.0), None, 0, 0)
    b.box(0.04, 0.03, 0.004, matte('#08090a'), (0, 0.12, -0.18), None, 0, 0)  # rear socket


@recipe
def r_server(b, v):
    frame = metal('#18191c', 0.35)
    steel = metal('#3a3d44', 0.3)
    bay = plastic('#111111')
    slot = metal('#6a6e76', 0.3)
    b.box(0.6, 1.1, 0.6, frame, (0, 0.562, 0), None, 0.012)
    for x in (-0.26, 0.26):
        for z in (-0.26, 0.26):
            b.cyl(0.02, 0.02, 0.028, rubber('#0b0b0c'), (x, 0.014, z), None, 10, bev=0)
    for i in range(5):  # roof vents
        b.box(0.4, 0.004, 0.012, matte('#050506'), (0, 1.112, -0.1 + i * 0.05), None, 0, 0)
    for s in (-1, 1):  # side vent grilles
        for k in range(6):
            b.box(0.004, 0.5, 0.012, matte('#050506'), (s * 0.3, 0.56, -0.2 + k * 0.05), None, 0, 0)
    for i in range(9):
        y = 0.12 + i * 0.105
        b.box(0.52, 0.09, 0.02, steel, (0, y, 0.3), None, 0.004)
        b.box(0.012, 0.05, 0.008, chrome(), (0.25, y, 0.309), None, 0, 0.0015)  # pull handle
        b.sph(0.007, glow('#3dff8a' if i % 3 else '#ffb030', 2, fx=i), (-0.22, y, 0.312), None, 6)  # fx[i] pulse
        for k in range(4):
            b.box(0.06, 0.05, 0.005, bay, (k * 0.07, y, 0.3115), None, 0, 0)
            b.box(0.05, 0.004, 0.003, slot, (k * 0.07, y - 0.018, 0.3155), None, 0, 0)


@recipe
def r_ringlight(b, v):
    black = metal('#1b1b1e', 0.35)
    for i in range(3):
        a = (i / 3) * PI * 2
        pos = (math.cos(a) * 0.12, 0.226, math.sin(a) * 0.12)
        rot = (-math.sin(a) * 0.5, 0, math.cos(a) * 0.5)  # legs splay out towards the floor
        b.cyl(0.008, 0.008, 0.5, black, pos, rot, 10, bev=0)
        end = Vector(pos) - _rot(rot) @ Vector((0, 0.25, 0))
        b.cyl(0.011, 0.013, 0.012, rubber('#0b0b0c'), (end.x, 0.006, end.z), None, 10, bev=0)
    b.cyl(0.024, 0.024, 0.05, plastic('#26272c', 0.4), (0, 0.44, 0), None, 14, bev=0.002)  # leg hub
    b.cyl(0.012, 0.012, 0.71, black, (0, 0.795, 0), None, 12, bev=0)
    b.cyl(0.018, 0.018, 0.04, plastic('#26272c', 0.4), (0, 0.62, 0), None, 14, bev=0.002)  # lock collar
    b.box(0.04, 0.05, 0.03, plastic('#26272c', 0.4), (0, 1.15, -0.005), None, 0.005)  # bracket under the ring
    b.torus(0.2, 0.03, plastic('#17171a', 0.4), (0, 1.35, -0.014), None, 2 * PI, 6, 36)  # housing behind the LEDs
    b.torus(0.2, 0.025, glow('#fff4e0', 1.8), (0, 1.35, 0), None, 2 * PI, 8, 36)
    b.box(0.012, 0.12, 0.006, black, (0, 1.23, 0.004), None, 0.002)  # phone arm
    b.box(0.07, 0.13, 0.008, plastic('#111111', 0.1), (0, 1.35, 0.01), None, 0.008)
    b.cyl(0.013, 0.013, 0.004, matte('#202226'), (0.015, 1.395, 0.0135), (H, 0, 0), 14, bev=0)
    b.cyl(0.009, 0.009, 0.004, plastic('#05060a', 0.05), (0.015, 1.395, 0.0155), (H, 0, 0), 12, bev=0)  # camera lens


@recipe
def r_fridge(b, v):
    white = plastic('#f2f2ef', 0.3)
    door = plastic('#f6f6f3', 0.28)
    ch = chrome()
    b.box(0.46, 0.55, 0.46, white, (0, 0.285, 0), None, 0.025)
    b.box(0.43, 0.376, 0.012, door, (0, 0.223, 0.231), None, 0.012)  # main door
    b.box(0.43, 0.113, 0.012, door, (0, 0.4745, 0.231), None, 0.012)  # freezer door
    for x in (-0.19, 0.19):
        for y in (0.1, 0.35):
            b.cyl(0.01, 0.01, 0.014, metal('#9a9da3', 0.3), (x, y, -0.235), (H, 0, 0), 10, bev=0)  # rear hinges
    for y in (0.22, 0.38):
        b.box(0.02, 0.02, 0.02, ch, (0.19, y, 0.2375), None, 0.004)  # handle standoffs
    b.box(0.02, 0.2, 0.012, ch, (0.19, 0.3, 0.25), None, 0.006)
    for x in (-0.19, 0.19):
        for z in (-0.19, 0.19):
            b.cyl(0.016, 0.018, 0.012, rubber('#1b1b1e'), (x, 0.006, z), None, 12, bev=0)
    for i, c in enumerate(['#38e07b', '#ff3d7f', '#3dc0ff', '#ffd23d']):
        x, z = -0.15 + i * 0.1, (i % 2) * 0.06 - 0.03
        b.lathe([(0, 0.0), (0.027, 0.0), (0.032, 0.006), (0.032, 0.1), (0.028, 0.114), (0.027, 0.118), (0, 0.118)], metal(c, 0.25), (x, 0.55, z), 20)
        b.cyl(0.0285, 0.0285, 0.004, metal('#cfd3d8', 0.2), (x, 0.672, z), None, 20, bev=0)
        b.box(0.012, 0.003, 0.008, metal('#9aa0a8', 0.2), (x, 0.6755, z), None, 0, 0)  # pull tab
        b.cyl(0.034, 0.034, 0.03, matte('#f2f2ef', 0.5), (x, 0.61, z), None, 20, bev=0)  # label band


@recipe
def r_whiteboard(b, v):
    al = metal('#c9ccd1', 0.3)
    dark = rubber('#26272b')
    for s in (-1, 1):
        b.cyl(0.012, 0.012, 1.4, al, (s * 0.38, 0.7, 0), (-0.08, 0, 0), 12, bev=0)
        b.cyl(0.016, 0.016, 0.02, dark, (s * 0.38, 0.0, 0.056), None, 10, bev=0)
    b.cyl(0.01, 0.01, 1.03, al, (0, 0.505, -0.25), (0.55, 0, 0), 10, bev=0)  # rear brace up to the board back
    b.box(0.03, 0.07, 0.06, dark, (0, 0.035, -0.52), None, 0.004)  # rear foot
    b.box(0.78, 0.03, 0.03, al, (0, 0.77, -0.03), (-0.08, 0, 0), 0.004)  # cross bar holding the board
    with b.at((0, 1.05, 0.03), (-0.08, 0, 0)):
        b.box(0.85, 0.6, 0.02, ceramic('#fbfbfb'), None, None, 0.003)
        for sx in (-1, 1):
            b.box(0.03, 0.64, 0.028, al, (sx * 0.43, 0, 0), None, 0.005)
        for sy in (-1, 1):
            b.box(0.85, 0.02, 0.028, al, (0, sy * 0.305, 0), None, 0.005)
        b.box(0.8, 0.012, 0.06, al, (0, -0.312, 0.03), None, 0.004)  # marker tray
        b.box(0.8, 0.02, 0.006, al, (0, -0.3, 0.055), None, 0.002)  # tray lip
        for i, c in enumerate(('#1f9e3f', '#d33333', '#2f5fd8')):
            x = -0.1 + i * 0.13
            b.cyl(0.006, 0.006, 0.1, plastic(c), (x, -0.3, 0.03), (0, 0, H), 10, bev=0)
            b.cyl(0.0045, 0.0045, 0.025, matte('#1b1b1e'), (x + 0.062, -0.3, 0.03), (0, 0, H), 8, bev=0)
        green, red, blue = matte('#1f9e3f', 0.7), matte('#d33333', 0.7), matte('#2f5fd8', 0.7)
        b.tube([(-0.32, -0.19, 0.0125), (-0.18, -0.13, 0.0125), (-0.05, -0.15, 0.0125), (0.1, 0.0, 0.0125), (0.28, 0.17, 0.0125)], 0.0025, green, 4, 6)
        b.cone(0.012, 0.035, green, (0.3, 0.19, 0.0125), (0, 0, -0.8), 6)
        b.box(0.3, 0.01, 0.005, red, (-0.15, 0.2, 0.0115), None, 0, 0)
        b.box(0.22, 0.01, 0.005, blue, (-0.19, 0.15, 0.0115), None, 0, 0)
        b.sph(0.05, red, (0.15, -0.2, 0.0105), (1, 1, 0.04), 14)


@recipe
def r_mic(b, v):
    m = metal('#1c1c1f', 0.3)
    b.cyl(0.06, 0.065, 0.015, m, (0, 0.0075, 0), None, 24)
    b.cyl(0.02, 0.02, 0.02, m, (0, 0.022, 0), None, 14)
    b.cyl(0.008, 0.008, 0.18, m, (0, 0.1, 0), None, 10, bev=0)
    b.tube([(0, 0.19, 0), (0.04, 0.27, 0.04), (0.06, 0.3, 0.1)], 0.006, m, 6, 8)
    b.sph(0.011, m, (0, 0.19, 0), None, 10)
    b.sph(0.01, m, (0.06, 0.3, 0.1), None, 10)
    with b.at((0.06, 0.3, 0.12), (0.4, 0, 0)):
        b.capsule(0.025, 0.06, metal('#2a2a2e', 0.4), None, None, 12)
        b.cyl(0.0285, 0.0285, 0.012, metal('#888888', 0.4), (0, 0.02, 0), None, 14, bev=0)  # grille band
        b.torus(0.0285, 0.004, m, (0, -0.01, 0), (H, 0, 0), 2 * PI, 6, 14)  # shock-mount ring
        b.torus(0.05, 0.004, m, (0, 0.03, 0.07), None, 2 * PI, 6, 20)
        b.cyl(0.048, 0.048, 0.002, matte('#111111', 0.95), (0, 0.03, 0.07), (H, 0, 0), 20, bev=0)
        b.cyl(0.003, 0.003, 0.0495, m, (0, 0.03, 0.04475), (H, 0, 0), 6, bev=0)  # rod to the pop filter


@recipe
def r_mat(b, v):
    rub = rubber('#2a2b2e')
    rib = rubber('#36373b')
    b.box(0.7, 0.018, 0.45, rub, (0, 0.009, 0), None, 0.008)
    for i in range(4):
        b.box(0.62, 0.003, 0.01, rib, (0, 0.019, -0.15 + i * 0.1), None, 0.001)
    for sx in (-1, 1):  # raised lip stripes along the short edges
        b.box(0.012, 0.0035, 0.4, rib, (sx * 0.325, 0.0195, 0), None, 0.001)


@recipe
def r_wristrest(b, v):
    blue = plastic('#3a7bd5', 0.15)
    b.capsule(0.018, 0.36, blue, (0, 0.018, 0), (0, 0, H), 14)
    b.box(0.4, 0.006, 0.05, rubber('#1b1b1e'), (0, 0.003, 0), None, 0.003)


@recipe
def r_coinvac(b, v):
    red = plastic('#d9312b')
    b.capsule(0.035, 0.06, red, (0.035, 0.035, 0), (0, 0, H), 14)
    b.cone(0.03, 0.12, red, (0.14, 0.03, 0), (0, 0, -H), 14)
    b.cyl(0.037, 0.037, 0.07, glass('#ffffff'), (-0.05, 0.04, 0), (0, 0, H), 18, bev=0)  # bin window
    gold = D.gold()
    for i in range(4):
        b.cyl(0.012, 0.012, 0.003, gold, (-0.07 + i * 0.012, 0.01 + (i % 2) * 0.004, (i % 3) * 0.008 - 0.008), (0.5 * i, 0, 0.3), 12, bev=0)
    b.torus(0.035, 0.008, rubber('#222222'), (-0.07, 0.07, 0), None, PI, 6, 16)
    b.cyl(0.032, 0.032, 0.004, metal('#888888', 0.3), (0.085, 0.032, 0), (0, 0, H), 14, bev=0)  # nozzle collar


@recipe
def r_sorter(b, v):
    tray = plastic('#2c3e50', 0.4)
    b.box(0.24, 0.012, 0.12, tray, (0, 0.006, 0), None, 0.004)
    for x in (-0.06, 0, 0.06):
        b.box(0.004, 0.025, 0.112, tray, (x, 0.02, 0))
    for x in (-0.114, 0.114):
        b.box(0.004, 0.025, 0.112, tray, (x, 0.02, 0))
    for z in (-0.056, 0.056):
        b.box(0.236, 0.025, 0.004, tray, (0, 0.02, z))
    mets = [D.gold(), metal('#d9d9dc', 0.2), metal('#b8733a', 0.3), D.gold()]
    for i in range(4):
        r = 0.017 - i * 0.002
        for k in range(2 + i):
            b.cyl(r, r, 0.004, mets[i], (-0.09 + i * 0.06, 0.0135 + k * 0.0038, 0), None, 18, bev=0.0005)


@recipe
def r_rail(b, v):
    c = chrome()
    grey = metal('#888888', 0.3)
    for s in (-1, 1):
        b.cyl(0.012, 0.012, 1.35, c, (s * 0.45, 0.7, 0), None, 10, bev=0)
        b.cyl(0.01, 0.01, 0.4, c, (s * 0.45, 0.03, 0), (H, 0, 0), 8, bev=0)
        b.sph(0.012, c, (s * 0.45, 1.375, 0), None, 8)
    b.cyl(0.012, 0.012, 0.92, c, (0, 1.37, 0), (0, 0, H), 10, bev=0)
    cols = ['#e63946', '#f1faee', '#457b9d', '#1d3557', '#ffb703']
    for i in range(5):
        x = -0.32 + i * 0.16
        b.torus(0.0145, 0.003, grey, (x, 1.37, 0), (0, H, 0), 2 * PI, 4, 10)
        b.cyl(0.003, 0.003, 0.035, grey, (x, 1.3375, 0), None, 6, bev=0)
        with b.at((x, 0, 0), (0, H * 0.9, 0)):
            b.tube([(-0.17, 1.24, 0), (0, 1.32, 0), (0.17, 1.24, 0)], 0.004, grey, 5, 5)
            b.box(0.34, 0.55, 0.03, D.fabric(cols[i]), (0, 0.98, 0), None, 0.012)


@recipe
def r_powerstrip(b, v):
    white = plastic('#f2f2ef')
    blk = plastic('#1b1b1b')
    for k in range(2):
        with b.at((0, 0, k * 0.09), (0, k * 0.15, 0)):
            b.box(0.32, 0.04, 0.06, white, (0, 0.02, 0), None, 0.01)
            for i in range(5):
                b.box(0.03, 0.035, 0.03, blk, (-0.12 + i * 0.06, 0.055, 0), None, 0.005)
            b.sph(0.006, glow('#ff3030', 2), (0.145, 0.042, 0), None, 8)
            b.box(0.02, 0.012, 0.03, plastic('#c4302b'), (-0.15, 0.046, 0), None, 0.003)  # rocker switch
    b.tube([(0.16, 0.02, 0.0), (0.25, 0.03, 0.05), (0.16, 0.02, 0.09)], 0.006, blk, 8, 8)


@recipe
def r_glasses(b, v):
    f = plastic('#1b1b1e', 0.2)
    gl = glass('#9fd0ff')
    for s in (-1, 1):
        b.torus(0.024, 0.004, f, (s * 0.032, 0.026, 0), None, 2 * PI, 6, 20)
        b.cyl(0.023, 0.023, 0.002, gl, (s * 0.032, 0.026, 0), (H, 0, 0), 20, bev=0)
        b.box(0.004, 0.004, 0.12, f, (s * 0.056, 0.03, -0.06), None, 0.001)
    b.torus(0.008, 0.003, f, (0, 0.03, 0), None, PI, 5, 8)


@recipe
def r_cables(b, v):
    wd = D.wood('#a07d55')
    b.cyl(0.06, 0.06, 0.008, wd, (0, 0.004, 0), None, 24)
    b.cyl(0.06, 0.06, 0.008, wd, (0, 0.07, 0), None, 24)
    b.cyl(0.02, 0.02, 0.07, wd, (0, 0.037, 0), None, 14)
    for i, c in enumerate(['#e63946', '#2a9d8f', '#1d3557', '#f4a261']):
        b.torus(0.032, 0.012, rubber(c), (0, 0.016 + i * 0.0145, 0), (H, 0, 0), 2 * PI, 5, 16)
    blk = plastic('#111111')
    for i in range(5):
        with b.at((0.052, 0.003, (i - 2) * 0.012), (0, (2 - i) * 0.2, 0)):
            b.cyl(0.003, 0.003, 0.11, blk, (0.045, 0.0008, 0), (0, 0, H), 6, bev=0)
            b.cyl(0.005, 0.005, 0.016, blk, (0.088, 0.002, 0), (0, 0, H), 8, bev=0)  # plug


@recipe
def r_sidedesk(b, v):
    top = D.wood('#d8bf96', 0.5)
    leg = metal('#f2f2ef', 0.4)
    b.box(1.0, 0.03, 0.5, top, (0, 0.715, 0), None, 0.006)
    for x in (-0.46, 0.46):
        for z in (-0.21, 0.21):
            b.cyl(0.02, 0.02, 0.696, leg, (x, 0.352, z), None, 14, bev=0)
            b.cyl(0.022, 0.022, 0.008, rubber('#222222'), (x, 0.004, z), None, 14, bev=0)  # foot
    for z in (-0.21, 0.21):
        b.box(0.9, 0.055, 0.02, leg, (0, 0.6775, z), None, 0.002)
    for x in (-0.46, 0.46):
        b.box(0.02, 0.055, 0.4, leg, (x, 0.6775, 0), None, 0.002)
    b.box(0.98, 0.02, 0.46, top, (0, 0.2, 0))
    for i in range(3):
        b.cyl(0.004, 0.004, 0.012, chrome(), (-0.05 + i * 0.05, 0.2165, 0.1), None, 8, bev=0)


# ================================================================= batch 2: add `@recipe def r_<prop>(b, v)` above, then name it here
ORDER = 'headset router monarm ups server ringlight fridge whiteboard mic mat wristrest coinvac sorter rail powerstrip glasses cables sidedesk'.split()
BIG = {'gear_server', 'gear_fridge', 'gear_sidedesk', 'gear_sorter'}  # 4000 tris, others 2000
D.RECIPES.update(RECIPES)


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
    keys = ['gear_' + p for p in ORDER]
    for rid in [k for k in keys if not args.only or k[5:] in args.only.split(',')]:
        a = D.build(rid, 0)
        qa = None if args.no_qa else (lambda asset: BA.run_qa(asset, None))
        qa_res = a.finalize(out, qa)
        if qa_res and not all(q['passed'] for q in qa_res):
            D.zf_debug(a)
        D.patch_materials()
        tris = a.stats()
        path = out / f'{a.name}.glb'
        info = a.export(path)
        if args.review:
            C.review(a, os.path.join(args.review, f'{a.name}.png'))
        pts = [o.matrix_world @ Vector(c) for o in a.parts for c in o.bound_box]
        lo = Vector((min(p.x for p in pts), min(p.y for p in pts), min(p.z for p in pts)))
        hi = Vector((max(p.x for p in pts), max(p.y for p in pts), max(p.z for p in pts)))
        j = info['json']
        e = dict(bytes=info['bytes'], triangles=sum(tris.values()), triangles_by_node=tris, nodes=[n['name'] for n in j['nodes']],
                 materials=[m['name'] for m in j.get('materials', [])], images=len(j.get('images', [])),
                 bounds_min=[min(p, q) for p, q in zip(BA.to_game(lo), BA.to_game(hi))],
                 bounds_max=[max(p, q) for p, q in zip(BA.to_game(lo), BA.to_game(hi))], qa=qa_res, file=path.name)
        old[rid] = e
        print(f'{a.name}: {info["bytes"] / 1024:.0f} KB, {e["triangles"]} tris, qa={"ok" if not qa_res or all(q["passed"] for q in qa_res) else qa_res}', flush=True)
    assets = {k: old[k] for k in keys if k in old}
    manifest = dict(
        generator='tools/blender/build_gear.py (Blender bpy 5.3)',
        coordinate_system='glTF Y-up, metres, game axes: origin at the base centre, front faces +Z (same frame as the recipe).',
        conventions='Loaded by src/world/assets/decor.ts (keys gear_<prop>): root children = static visual; node FX<i> = parts moved by recipe behaviour fx[i] '
                    '(children in that pivot\'s local space); material names containing FXMAT<i> become fx[i].mat.',
        loader='GLTFLoader with MeshoptDecoder (EXT_meshopt_compression), WebP textures, baked AO on TEXCOORD_1.',
        total_bytes=sum(v['bytes'] for v in assets.values()),
        assets=assets,
    )
    mpath.write_text(json.dumps(manifest, indent=1))
    print('total', manifest['total_bytes'] / 1e6, 'MB')
    fails = [(k, q['errors']) for k, v in assets.items() for q in (v.get('qa') or []) if not q.get('passed', True)]
    over = [(k, v['triangles']) for k, v in assets.items() if v['triangles'] > (4000 if k in BIG else 2000)]
    assert not fails, f'QA errors: {fails}'
    assert not over, f'over the triangle budget: {over}'
    folder = sum(f.stat().st_size for f in out.iterdir() if f.is_file())
    assert folder < 7_000_000, f'decor folder {folder / 1e6:.2f} MB exceeds 7 MB'


if __name__ == '__main__':
    main()
