"""Example script demonstrating the image-to-glb-asset toolkit.

Builds a modular stone watchtower with an animatable windmill rotor,
packages it into a downloadable ZIP, and renders a 4-angle preview PNG.

Run from the skill root:
    python examples/build_example_windmill.py
"""

import math
import os
import sys

# Allow importing scripts/glb_toolkit.py regardless of current working directory
SKILL_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(SKILL_ROOT, "scripts"))

from glb_toolkit import (
    MeshBuilder,
    export_glb_bytes,
    package_asset_zip,
    render_preview_sheet,
    tex_concrete,
    tex_roof_tiles,
    tex_stone,
    tex_wood,
    validate_glb_bytes,
    verify_and_fix_winding,
)


def main():
    out_dir = os.path.join(SKILL_ROOT, "output")
    os.makedirs(out_dir, exist_ok=True)

    # 1. Modular nodes
    base = MeshBuilder("Base_Pedestal")
    base.add_cylinder("concrete", 3.6, 3.5, 0.35, segs=32, pos=(0, -0.35, 0), uv_scale_u=6, uv_scale_v=1)

    tower = MeshBuilder("Stone_Tower")
    tower.add_cylinder("stone", 1.85, 1.50, 5.4, segs=24, pos=(0, 0.0, 0), uv_scale_u=3, uv_scale_v=2)
    tower.add_cone("roof_slate", 1.95, 2.2, segs=24, pos=(0, 5.4, 0))
    tower.add_box("wood_dark", (0.95, 1.85, 0.25), (0, 0.925, 1.82))
    tower.add_window(0, 3.6, 1.62, 0.72, 0.92, rot_y=0.0)
    tower.add_window(0, 3.6, -1.62, 0.72, 0.92, rot_y=math.pi)

    # Separate rotor node with pivot centered at shaft hub (rotate Local Z in engine)
    rotor = MeshBuilder("Windmill_Rotor", translation=(0.0, 4.75, 1.72))
    rotor.add_cylinder("wood_dark", 0.22, 0.22, 0.55, segs=12, pos=(0, 0, -0.25), rot_x=math.pi * 0.5)
    for i in range(4):
        ang = i * (math.pi * 0.5)
        rotor.add_box("wood_dark", (0.14, 2.6, 0.10), (math.sin(ang) * 1.35, math.cos(ang) * 1.35, 0.18), rot_z=-ang)
        rotor.add_box("sail_cloth", (0.55, 2.0, 0.04), (math.sin(ang) * 1.55 + math.cos(ang) * 0.32,
                                                        math.cos(ang) * 1.55 - math.sin(ang) * 0.32, 0.22),
                      rot_y=0.22, rot_z=-ang, order="yzx")

    nodes = [base, tower, rotor]
    total_tris, fixed = verify_and_fix_winding(nodes)
    print(f"Verified {total_tris:,} triangles (fixed {fixed} inverted faces).")

    # 2. Procedural PBR textures & materials
    textures_pil = {
        "stone": tex_stone(seed=11),
        "roof_slate": tex_roof_tiles(seed=22),
        "wood_dark": tex_wood((96, 70, 48), plank_rows=10, vertical=True, seed=33),
        "concrete": tex_concrete(seed=44),
    }
    material_specs = {
        "stone": ("stone", [1, 1, 1, 1], 0.0, 0.90, {}),
        "roof_slate": ("roof_slate", [1, 1, 1, 1], 0.05, 0.78, {}),
        "wood_dark": ("wood_dark", [1, 1, 1, 1], 0.0, 0.82, {}),
        "wood_trim": (None, [0.76, 0.69, 0.58, 1.0], 0.0, 0.78, {}),
        "concrete": ("concrete", [1, 1, 1, 1], 0.0, 0.86, {}),
        "sail_cloth": (None, [0.92, 0.88, 0.78, 1.0], 0.0, 0.88, {}),
        "window_glow": (None, [0.98, 0.76, 0.42, 1.0], 0.0, 0.35, {"emissiveFactor": [0.75, 0.50, 0.18]}),
    }

    # 3. Export, validate, package & render preview
    glb_bytes, stats = export_glb_bytes(nodes, textures_pil, material_specs, root_name="Windmill_Tower_Root")
    validate_glb_bytes(glb_bytes)

    zip_path = os.path.join(out_dir, "windmill_tower_asset.zip")
    package_asset_zip(
        zip_path,
        "windmill_tower.glb",
        glb_bytes,
        stats,
        node_notes={
            "Base_Pedestal": "Circular concrete base",
            "Stone_Tower": "Tapered stone tower with conical slate roof and glowing windows",
            "Windmill_Rotor": "Separate pivot at hub center (animate Local Z rotation)",
        },
    )
    preview_path = os.path.join(out_dir, "windmill_tower_preview.png")
    render_preview_sheet(glb_bytes, preview_path, title="windmill_tower.glb | 4-Angle Preview")

    print(f"Exported: {zip_path} ({os.path.getsize(zip_path) / 1024:.1f} KB)")
    print(f"Preview : {preview_path} ({os.path.getsize(preview_path) / 1024:.1f} KB)")


if __name__ == "__main__":
    main()
