# Room assets (Blender -> GLB)

Reproducible build of `public/assets/room/*.glb` and `manifest.json`.

    python -m venv .venv && .venv/bin/pip install bpy==5.3.0 numpy pillow
    .venv/bin/python tools/blender/build_assets.py            # everything
    .venv/bin/python tools/blender/build_assets.py --only desk,desk_chair --no-qa
    .venv/bin/python tools/blender/build_assets.py --rebake   # regenerate cached textures
    .venv/bin/python tools/blender/build_assets.py --review DIR  # Cycles contact sheets per asset

Needs `gcc` once (builds `meshopt_shim.c`, because the PyPI bpy wheel ships libmeshoptimizer but not the glTF
exporter's meshopt bridge; official Blender builds do not need it). Textures cache in `tools/blender/.cache` (ignored).

Pipeline: procedural materials (planks, walnut, plaster, leather, ...) are baked in Cycles on a plane into tileable
colour / normal / roughness maps and made seamless; props are bevelled bmesh geometry; AO is baked per asset on a
second UV set (`UV1`, exported as `occlusionTexture` with `texCoord 1`); QA (`.claude/skills/blender-asset-qa`)
runs on every asset and the build fails on errors, small props over 2000 tris, or a total over 6 MB.
Export: GLB, WebP textures, `EXT_meshopt_compression`. Load with `GLTFLoader` + `MeshoptDecoder`.

Conventions: Blender Z-up metres; game (x, y, z) = (bx, bz, -by). Props have their origin at the base centre and
face +Z in game space (chair faces -Z like the current game chair). `room_shell` and `string_lights` are in world
space. Room constants at the top of `build_assets.py` mirror `src/world/room.ts`; keep them in sync.

`manifest.json` lists nodes, use, front direction, screen mesh (`monitor_ultrawide` / `Monitor_Screen` / `M_screen`,
set `emissiveMap` to the canvas), collision hints, QA results and suggested placements (hints only).
UV0 overlap warnings from QA are intended (tiling UVs); UV1 (AO) overlap is checked and must be 0.
