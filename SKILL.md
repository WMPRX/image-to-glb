---
name: image-to-glb-asset
description: Generate game-ready, modular 3D Binary glTF 2.0 (.glb) asset packs with embedded procedural PBR textures and multi-angle 3D previews from 2D reference images or text descriptions. Use whenever the user asks to convert an image into a 3D model or .glb asset, build a 3D game asset for Unity, Unreal Engine, Godot, or Blender, export a procedural 3D diorama/prop/building as GLB, or render a multi-angle preview of a generated .glb file. Also trigger on Turkish requests like "gorseli 3 boyutlu modele donustur", "3D asset olustur", "glb dosyasi yap", "oyun icin 3D model cikar", or "3D onizlemesini goster".
---

# Image to GLB Asset

Build modular, game-ready Binary glTF 2.0 (`.glb`) 3D models with embedded procedural PBR textures, package them as downloadable `.zip` files with engine import notes, and render 4-angle visual previews directly from the exported `.glb` geometry.

## When to Use

- The user uploads or references a 2D image and asks to turn it into a 3D `.glb` asset for a game engine (Unity, Unreal Engine, Godot, Blender).
- The user describes a 3D building, diorama, environment, vehicle, or prop and asks for a downloadable `.glb` file.
- The user wants to iterate on, refine, or re-render a multi-angle preview of a generated `.glb` asset.

## Steps

### 1. Clarify Scope and Manage Expectations Honestly

- Never generate a 2D screenshot of 3D software (such as a fake Blender viewport image) when the user asks for a real 3D model file.
- Produce a real, validated `.glb` file using Python. Because procedural modeling creates clean mid-poly geometry rather than photogrammetry-level high-poly scans, mention briefly if the user expects exact pixel-to-mesh reconstruction that dedicated Image-to-3D services (such as Meshy AI or Tripo3D) can be used for high-poly sculpting, while this workflow delivers clean, modular, engine-ready `.glb` assets immediately.

### 2. Load the Reusable Toolkit

- Read and import `scripts/glb_toolkit.py` located alongside this `SKILL.md` file before writing model code so you reuse the tested mesh primitives, winding-order verifier, Binary glTF 2.0 packer, and 4-angle software rasterizer instead of rewriting them from scratch.
- Ensure `numpy` and `Pillow` (`PIL`) are available in the Python environment (`pip install -r requirements.txt` if running locally).
- Execute the build script in Python and save final deliverable files in the working output directory.

### 3. Plan a Modular Scene Hierarchy

Analyze the reference image or text description and break the model into logical, independent glTF nodes before coding:

- **Base or Terrain:** Ground plane, pedestal, or diorama cross-section with a top-down painted terrain texture if paths, lawns, or beds exist.
- **Primary Structures:** Main buildings, hulls, or core bodies with solid walls, roofs, trims, and 360-degree detailing (always model back and side faces so rotating the camera in-game never reveals blank walls).
- **Animatable or Movable Parts:** Place rotating or interactive parts (wheels, windmill blades, doors, vehicles, props) in their own `MeshBuilder` nodes with `node.translation` set to the local pivot point so game developers can animate them directly.
- **Environment and Props:** Separate foliage, fences, rocks, and small props into clean groups.
- **Metric Scale and Orientation:** Use Y-Up coordinates and metric scale (`1 unit = 1 meter`), keeping the ground plane at `y = 0`.

### 4. Build Geometry and Procedural PBR Textures

- Use `MeshBuilder` primitives (`add_box`, `add_gable_roof`, `add_cylinder`, `add_cone`, `add_sphere`, `add_beam`, `add_quad`, `add_tri`, `add_window`) from `scripts/glb_toolkit.py`.
- Generate tiled procedural PNG textures (wood planks, roof tiles, rusted metal, stone, brick, concrete, foliage, or custom top-down terrain maps) and pair them with PBR material parameters (`metallicFactor`, `roughnessFactor`, `emissiveFactor` for glowing windows/lights, and `alphaMode: "BLEND"` with `doubleSided: True` for glass or water).
- Call `verify_and_fix_winding(nodes)` before exporting so every triangle has consistent outward CCW winding and renders cleanly with backface culling enabled in game engines.

### 5. Export, Validate, and Package

- Export the model with `export_glb_bytes(nodes, textures_pil, material_specs)` and verify the binary output with `validate_glb_bytes(glb_bytes)` to confirm glTF 2.0 header integrity, 4-byte chunk alignment, JSON validity, and buffer length match.
- Package `<asset_name>.glb` and a concise `README.txt` (listing vertex/triangle counts, node hierarchy, pivot notes, and Unity, Unreal Engine 5, Godot 4, and Blender import steps) into `<asset_name>_asset.zip` using `package_asset_zip`.
- Keep output artifacts clean by removing intermediate temporary files once packaged.

### 6. Render a Multi-Angle 3D Preview

- Render a 4-angle preview sheet (`<asset_name>_preview.png`) directly from the exported `.glb` bytes using `render_preview_sheet` from `scripts/glb_toolkit.py`.
- The rasterizer reads the real `.glb` geometry and embedded PNG textures in linear color space with ACES filmic tone mapping, showing Front-Isometric, Rear-360 Check, Close-Up Detail, and Top-Down views automatically framed to the model's bounding box.
- Visually inspect the generated preview image before responding to catch inverted faces, floating parts, misaligned rotations, or washed-out lighting. Fix any defects and re-export before delivering.

### 7. Deliver Concise Summary

Report to the user in their language:

- The downloadable `.zip` asset pack and the 4-angle preview image.
- Key technical specs (vertex count, triangle count, PBR material/texture count, scale).
- A compact table or list of the modular node hierarchy and any animation-ready pivot notes.
- Brief import instructions for Unity, Unreal Engine 5, Godot 4, and Blender.

## Gotchas

- **Rotation order for radial parts:** When building radial arrays (such as turbine or windmill blades), apply local blade pitch before rotating around the wheel axis (`order="yxz"`) so blades fan symmetrically instead of skewing.
- **Gamma and color space:** glTF 2.0 PNG base-color textures are sRGB. The preview renderer decodes textures to linear space before lighting and applies ACES tone mapping plus sRGB gamma at the end, preventing washed-out previews.
- **Single-sided roof slabs:** Always give sloped roofs thickness (top, underside, and fascia edges) so cameras looking from below never see through transparent backfaces.
- **Zero heavy 3D dependencies:** Do not assume `trimesh`, `pyrender`, or Blender (`bpy`) are installed. Rely strictly on `numpy`, `Pillow`, and the Python standard library provided in `scripts/glb_toolkit.py`.
