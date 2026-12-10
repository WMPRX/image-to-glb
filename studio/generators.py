"""Generators for the Image-to-GLB Studio.

Every generator returns ``(nodes, textures_pil, material_specs, node_notes)`` and
is built on top of ``scripts/glb_toolkit.py`` (numpy + Pillow only).

Image modes
    relief   luminance (or silhouette) -> textured height-field plaque
    inflate  silhouette -> smooth, mirrored "pillow" solid (front + back)
    lathe    silhouette profile -> revolved solid (vases, towers, bottles)
Preset modes
    windmill, cabin, lighthouse, pines
"""

import math
import os
import sys

import numpy as np
from PIL import Image, ImageFilter

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

from glb_toolkit import (  # noqa: E402
    MeshBuilder,
    tex_brick,
    tex_concrete,
    tex_foliage,
    tex_roof_tiles,
    tex_rusted_metal,
    tex_stone,
    tex_wood,
)

# --------------------------------------------------------------------------
# Image helpers
# --------------------------------------------------------------------------


def _prepare_image(img: Image.Image, max_side: int = 512) -> Image.Image:
    img = img.convert("RGBA")
    if max(img.size) > max_side:
        s = max_side / max(img.size)
        img = img.resize((max(1, round(img.width * s)), max(1, round(img.height * s))), Image.LANCZOS)
    return img


def _box_blur(a: np.ndarray, r: int) -> np.ndarray:
    if r <= 0:
        return a
    k = 2 * r + 1
    p = np.pad(a, ((r, r), (0, 0)), mode="edge")
    c = np.cumsum(np.pad(p, ((1, 0), (0, 0))), axis=0)
    a = (c[k:] - c[:-k]) / k
    p = np.pad(a, ((0, 0), (r, r)), mode="edge")
    c = np.cumsum(np.pad(p, ((0, 0), (1, 0))), axis=1)
    return (c[:, k:] - c[:, :-k]) / k


def _cell_to_vertex(a: np.ndarray, outside: float = None) -> np.ndarray:
    """Average the (up to) four cells around each vertex -> (H+1, W+1) grid."""
    p = np.pad(a, 1, mode="edge") if outside is None else np.pad(a, 1, constant_values=outside)
    return (p[:-1, :-1] + p[:-1, 1:] + p[1:, :-1] + p[1:, 1:]) / 4


def _distance_in_mask(mask: np.ndarray) -> np.ndarray:
    """Chamfer distance (in cells) from each foreground cell to the background."""
    H, W = mask.shape
    INF = 1e9
    d = np.where(mask, INF, 0.0).tolist()
    for y in range(H):
        row, prev = d[y], d[y - 1] if y else None
        for x in range(W):
            if row[x] == 0.0:
                continue
            v = row[x - 1] + 1 if x else 1
            if prev is not None:
                v = min(v, prev[x] + 1)
                if x:
                    v = min(v, prev[x - 1] + 1.414)
                if x + 1 < W:
                    v = min(v, prev[x + 1] + 1.414)
            row[x] = min(row[x], v)
    for y in range(H - 1, -1, -1):
        row, nxt = d[y], d[y + 1] if y + 1 < H else None
        for x in range(W - 1, -1, -1):
            if row[x] == 0.0:
                continue
            v = row[x + 1] + 1 if x + 1 < W else INF
            if nxt is not None:
                v = min(v, nxt[x] + 1)
                if x + 1 < W:
                    v = min(v, nxt[x + 1] + 1.414)
                if x:
                    v = min(v, nxt[x - 1] + 1.414)
            row[x] = min(row[x], v)
    out = np.asarray(d, dtype=np.float32)
    out[out >= INF / 2] = 1.0  # fully filled frame
    return out


def silhouette_mask(img: Image.Image, threshold: float = 40.0) -> np.ndarray:
    """Foreground mask (bool HxW): alpha channel if the image has transparency,
    otherwise colour distance from the median border colour."""
    arr = np.asarray(img.convert("RGBA"), dtype=np.float32)
    alpha = arr[..., 3]
    if alpha.min() < 250:
        m = alpha > 127
    else:
        rgb = arr[..., :3]
        border = np.concatenate([rgb[0], rgb[-1], rgb[:, 0], rgb[:, -1]])
        bg = np.median(border, axis=0)
        m = np.linalg.norm(rgb - bg, axis=2) > threshold
    # close tiny holes / remove specks
    f = _box_blur(m.astype(np.float32), 2)
    m = f > 0.5
    if m.sum() < 16:  # nothing detected -> use the whole frame
        m = np.ones_like(m)
    return m


def dominant_colors(img: Image.Image, n: int = 4):
    small = img.convert("RGB").resize((96, 96))
    q = small.quantize(colors=n, method=Image.MEDIANCUT)
    pal = q.getpalette()[: n * 3]
    counts = sorted(q.getcolors(), reverse=True)
    out = []
    for cnt, idx in counts:
        out.append(tuple(pal[idx * 3: idx * 3 + 3]))
    return out


def _lum(c):
    return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]


def _crop_to_mask(img: Image.Image, mask: np.ndarray, pad: int = 2):
    ys, xs = np.where(mask)
    x0, x1 = max(xs.min() - pad, 0), min(xs.max() + 1 + pad, img.width)
    y0, y1 = max(ys.min() - pad, 0), min(ys.max() + 1 + pad, img.height)
    return img.crop((x0, y0, x1, y1)), mask[y0:y1, x0:x1]


def _flat_material(tex_key="image", rough=0.85, metal=0.0):
    return {"image": (tex_key, [1, 1, 1, 1], metal, rough, {})}


# --------------------------------------------------------------------------
# Image -> 3D
# --------------------------------------------------------------------------


def _heightfield_solid(node, mat, zf, zb, mask, width_m, height_m):
    """Closed solid between front surface zf and back surface zb (both (H+1,W+1)
    vertex grids), only over cells where ``mask`` (H,W) is True. Image is in the
    XY plane facing +Z, bottom edge on y = 0, centred on x = 0."""
    H, W = mask.shape
    xs = (np.arange(W + 1) / W - 0.5) * width_m
    ys = (1.0 - np.arange(H + 1) / H) * height_m
    X, Y = np.meshgrid(xs, ys)
    U, V = np.meshgrid(np.arange(W + 1) / W, np.arange(H + 1) / H)  # glTF: v=0 is the image top

    cy, cx = np.where(mask)
    if len(cy) == 0:
        raise ValueError("Empty silhouette")

    def grid_idx(r, c):
        return r * (W + 1) + c

    # normals from height gradient (per unit of metres)
    def normals(Z, sign):
        dzdx = np.gradient(Z, axis=1) / (width_m / W)
        dzdy = -np.gradient(Z, axis=0) / (height_m / H)  # rows go downward
        n = np.stack([-dzdx, -dzdy, np.ones_like(Z)], axis=-1) * sign
        n /= np.linalg.norm(n, axis=-1, keepdims=True)
        return n.reshape(-1, 3)

    tl, tr = grid_idx(cy, cx), grid_idx(cy, cx + 1)
    bl, br = grid_idx(cy + 1, cx), grid_idx(cy + 1, cx + 1)

    # front
    Pf = np.stack([X, Y, zf], axis=-1).reshape(-1, 3)
    uvf = np.stack([U, V], axis=-1).reshape(-1, 2)
    idx_f = np.stack([tl, bl, br, tl, br, tr], axis=1).reshape(-1)
    node._add(mat, Pf, normals(zf, 1.0), uvf, idx_f)
    # back (mirrored UV, reversed winding)
    Pb = np.stack([X, Y, zb], axis=-1).reshape(-1, 3)
    uvb = np.stack([1.0 - U, V], axis=-1).reshape(-1, 2)
    idx_b = np.stack([tl, br, bl, tl, tr, br], axis=1).reshape(-1)
    node._add(mat, Pb, normals(zb, -1.0), uvb, idx_b)

    # side walls where a mask cell borders emptiness
    pad = np.pad(mask, 1, constant_values=False)
    sides = []  # (a_row,a_col,b_row,b_col, normal)
    for dr, dc, nrm, (ea, eb) in (
        (-1, 0, (0, 1, 0), ((0, 0), (0, 1))),   # top edge
        (1, 0, (0, -1, 0), ((1, 1), (1, 0))),   # bottom edge
        (0, -1, (-1, 0, 0), ((1, 0), (0, 0))),  # left edge
        (0, 1, (1, 0, 0), ((0, 1), (1, 1))),    # right edge
    ):
        edge = mask & ~pad[1 + dr:1 + dr + H, 1 + dc:1 + dc + W]
        r, c = np.where(edge)
        if len(r) == 0:
            continue
        sides.append((r + ea[0], c + ea[1], r + eb[0], c + eb[1], nrm, r, c))
    for ar, ac, br_, bc, nrm, cr, cc in sides:
        n = len(ar)
        pa_f = np.stack([X[ar, ac], Y[ar, ac], zf[ar, ac]], 1)
        pb_f = np.stack([X[br_, bc], Y[br_, bc], zf[br_, bc]], 1)
        pa_b = np.stack([X[ar, ac], Y[ar, ac], zb[ar, ac]], 1)
        pb_b = np.stack([X[br_, bc], Y[br_, bc], zb[br_, bc]], 1)
        verts = np.concatenate([pa_b, pb_b, pb_f, pa_f], axis=0)
        # wall colour: sample the interior cell centre (edge pixels often hold background fringe)
        cuv = np.stack([(cc + 0.5) / W, (cr + 0.5) / H], 1)
        uv = np.concatenate([cuv, cuv, cuv, cuv], axis=0)
        norms = np.tile(np.asarray(nrm, dtype=np.float32), (4 * n, 1))
        k = np.arange(n)
        idx = np.stack([k, k + n, k + 2 * n, k, k + 2 * n, k + 3 * n], axis=1).reshape(-1)
        node._add(mat, verts, norms, uv, idx)


def _unwrap_for_lathe(img: Image.Image, mask: np.ndarray) -> Image.Image:
    """Per-row stretch of the silhouette span to the full width, then mirrored
    (front | back) so the wrap around the solid is seamless and background-free."""
    rgb = np.asarray(img.convert("RGB"), dtype=np.float32)
    H, W, _ = rgb.shape
    out = np.zeros((H, W, 3), np.float32)
    xs_all = np.arange(W)
    for r in range(H):
        xs = np.where(mask[r])[0]
        if len(xs) < 2:
            out[r] = out[r - 1] if r else rgb[r].mean(axis=0)
            continue
        src = np.linspace(xs.min(), xs.max(), W)
        for c in range(3):
            out[r, :, c] = np.interp(src, xs_all, rgb[r, :, c])
    half = Image.fromarray(out.clip(0, 255).astype(np.uint8))
    full = Image.new("RGB", (W * 2, H))
    full.paste(half, (0, 0))
    full.paste(half.transpose(Image.FLIP_LEFT_RIGHT), (W, 0))
    return full


def build_image_solid(img: Image.Image, mode: str, p: dict):
    img = _prepare_image(img, 512)
    height_m = float(p.get("height", 2.0))
    depth_m = float(p.get("depth", 0.35))
    res = int(np.clip(p.get("resolution", 96), 24, 180))
    thr = float(p.get("threshold", 40))
    name = {"relief": "Relief", "inflate": "Inflated", "lathe": "Lathe"}[mode]

    mask_full = silhouette_mask(img, thr)
    use_cut = bool(p.get("cutout", True)) or mode in ("inflate", "lathe")
    if use_cut:
        img, mask_full = _crop_to_mask(img, mask_full)
    else:
        mask_full = np.ones(mask_full.shape, bool)

    aspect = img.width / img.height
    width_m = height_m * aspect
    textures = {"image": img.convert("RGB")}
    if mode == "lathe":
        textures = {"image": _unwrap_for_lathe(img, mask_full)}
    node = MeshBuilder(f"{name}_Body")
    notes = {}

    if mode in ("relief", "inflate"):
        H = res
        W = max(8, round(res * aspect))
        small = img.resize((W, H), Image.LANCZOS)
        mk = np.asarray(Image.fromarray((mask_full * 255).astype(np.uint8)).resize((W, H), Image.BILINEAR)) > 235  # >92% coverage: no background fringe
        if mk.sum() < 8:
            mk = np.ones((H, W), bool)
        if mode == "relief":
            lum = np.asarray(small.convert("L"), dtype=np.float32) / 255.0
            if p.get("invert"):
                lum = 1.0 - lum
            lum = (lum - lum[mk].min()) / max(float(np.ptp(lum[mk])), 1e-4)
            lum = _box_blur(lum, int(p.get("smooth", 1)))
            hv = _cell_to_vertex(lum)
            base = 0.04 * height_m
            zf = base + hv * depth_m
            zb = np.zeros_like(zf)
            notes[node.name] = "Textured height-field plaque (image luminance -> depth), flat back, bottom edge on y=0"
        else:
            dist = _distance_in_mask(mk)
            rad = max(float(dist.max()), 1.0)
            t = np.clip(1.0 - dist / rad, 0.0, 1.0)
            hv = _cell_to_vertex(np.sqrt(np.clip(1.0 - t * t, 0, 1)) * mk, outside=0.0)  # circular profile
            hv = hv * (_cell_to_vertex(mk.astype(np.float32), outside=0.0) > 0.999)  # rim vertices -> 0: no side walls
            zf = 0.01 + hv * depth_m * 0.5
            zb = -zf
            notes[node.name] = "Silhouette inflated into a mirrored pillow solid; image projected on front and back"
        _heightfield_solid(node, "image", zf, zb, mk, width_m, height_m)
        mats = _flat_material()
        mats["image"] = ("image", [1, 1, 1, 1], 0.0, 0.8, {"doubleSided": False})
        return [node], textures, mats, notes

    # ---- lathe ----
    rows = int(np.clip(res, 24, 128))
    segs = int(p.get("segments", 48))
    ys = np.where(mask_full.any(axis=1))[0]
    mask = mask_full[ys.min():ys.max() + 1]
    sel = np.linspace(0, mask.shape[0] - 1, rows).astype(int)
    radii = np.zeros(rows, np.float32)
    for k, r in enumerate(sel):
        xs = np.where(mask[r])[0]
        radii[k] = (xs.max() - xs.min() + 1) * 0.5 if len(xs) else 0.0
    radii = np.convolve(np.pad(radii, 2, mode="edge"), np.ones(5) / 5, mode="valid")
    scale = height_m / mask.shape[0]
    radii = radii * scale
    y = (1.0 - np.arange(rows) / (rows - 1)) * height_m
    dr = np.gradient(radii) / np.gradient(y)
    ang = np.arange(segs + 1) / segs * 2 * math.pi
    ca, sa = np.cos(ang), np.sin(ang)
    V = np.zeros((rows, segs + 1, 3), np.float32)
    N = np.zeros_like(V)
    UV = np.zeros((rows, segs + 1, 2), np.float32)
    for i in range(rows):
        V[i, :, 0], V[i, :, 1], V[i, :, 2] = radii[i] * ca, y[i], -radii[i] * sa
        n = np.stack([ca, np.full_like(ca, -dr[i]), -sa], axis=1)
        N[i] = n / np.linalg.norm(n, axis=1, keepdims=True)
        UV[i, :, 0] = np.arange(segs + 1) / segs
        UV[i, :, 1] = i / (rows - 1)
    idx = []
    st = segs + 1
    for i in range(rows - 1):
        for s in range(segs):
            a = i * st + s
            idx += [a, a + st, a + 1, a + 1, a + st, a + st + 1]
    node._add("image", V.reshape(-1, 3), N.reshape(-1, 3), UV.reshape(-1, 2), idx)
    # caps
    for yy, rr, nrm, top in ((y[0], radii[0], (0, 1, 0), True), (y[-1], radii[-1], (0, -1, 0), False)):
        if rr < 1e-4:
            continue
        cv = [[0, yy, 0]] + [[rr * ca[s], yy, -rr * sa[s]] for s in range(segs + 1)]
        cuv = [[0.5, 0.5]] + [[0.5 + 0.5 * ca[s], 0.5 - 0.5 * sa[s]] for s in range(segs + 1)]
        ci = []
        for s in range(segs):
            ci += [0, s + 1, s + 2] if top else [0, s + 2, s + 1]
        node._add("cap", cv, [nrm] * len(cv), cuv, ci)
    # cap colour = average of the image's top/bottom row inside the mask
    rgb = np.asarray(img.convert("RGB"), dtype=np.float32)
    cap_col = rgb[mask_full].mean(axis=0) / 255.0 if mask_full.any() else np.array([0.7, 0.7, 0.7])
    mats = {
        "image": ("image", [1, 1, 1, 1], 0.0, 0.7, {"doubleSided": True}),
        "cap": (None, [float(c) for c in cap_col] + [1.0], 0.0, 0.8, {}),
    }
    notes[node.name] = "Silhouette profile revolved around the Y axis; image wrapped around the surface"
    return [node], textures, mats, notes


# --------------------------------------------------------------------------
# Presets
# --------------------------------------------------------------------------


def _tint(color, pal, idx, mix=0.65):
    """Blend a base RGB(0-1) colour with an image palette colour."""
    if not pal:
        return list(color) + [1.0]
    c = np.array(pal[idx % len(pal)], dtype=np.float32) / 255.0
    return [float(x) for x in (np.array(color) * (1 - mix) + c * mix)] + [1.0]


def _palette_for(img):
    if img is None:
        return []
    cols = dominant_colors(img, 5)
    return sorted(cols, key=_lum)  # dark -> light


def preset_windmill(p, pal):
    s = float(p.get("scale", 1.0))
    blades = int(p.get("blades", 4))
    seed = int(p.get("seed", 1))
    th = 5.4 * float(p.get("tower_height", 1.0))
    base = MeshBuilder("Base_Pedestal")
    base.add_cylinder("concrete", 3.6, 3.5, 0.35, segs=32, pos=(0, -0.35, 0), uv_scale_u=6, uv_scale_v=1)
    tower = MeshBuilder("Stone_Tower")
    tower.add_cylinder("stone", 1.85, 1.50, th, segs=24, uv_scale_u=3, uv_scale_v=2)
    tower.add_cone("roof_slate", 1.95, 2.2, segs=24, pos=(0, th, 0))
    tower.add_box("wood_dark", (0.95, 1.85, 0.25), (0, 0.925, 1.82))
    for k in range(2):
        tower.add_window(0, th * 0.67, 1.62 if k == 0 else -1.62, 0.72, 0.92, rot_y=0.0 if k == 0 else math.pi)
    hub_y = th - 0.65
    rotor = MeshBuilder("Windmill_Rotor", translation=(0.0, hub_y, 1.72))
    rotor.add_cylinder("wood_dark", 0.22, 0.22, 0.55, segs=12, pos=(0, 0, -0.25), rot_x=math.pi * 0.5)
    for i in range(blades):
        a = i * (2 * math.pi / blades)
        rotor.add_box("wood_dark", (0.14, 2.6, 0.10), (math.sin(a) * 1.35, math.cos(a) * 1.35, 0.18), rot_z=-a)
        rotor.add_box("sail_cloth", (0.55, 2.0, 0.04), (math.sin(a) * 1.55 + math.cos(a) * 0.32,
                                                       math.cos(a) * 1.55 - math.sin(a) * 0.32, 0.22),
                      rot_y=0.22, rot_z=-a, order="yzx")
    tex = {
        "stone": tex_stone(seed=11 + seed), "roof_slate": tex_roof_tiles(seed=22 + seed),
        "wood_dark": tex_wood((96, 70, 48), plank_rows=10, vertical=True, seed=33 + seed),
        "concrete": tex_concrete(seed=44 + seed),
    }
    mats = {
        "stone": ("stone", _tint((1, 1, 1), pal, 2, 0.35), 0.0, 0.9, {}),
        "roof_slate": ("roof_slate", _tint((1, 1, 1), pal, 0, 0.4), 0.05, 0.78, {}),
        "wood_dark": ("wood_dark", [1, 1, 1, 1], 0.0, 0.82, {}),
        "wood_trim": (None, [0.76, 0.69, 0.58, 1.0], 0.0, 0.78, {}),
        "concrete": ("concrete", [1, 1, 1, 1], 0.0, 0.86, {}),
        "sail_cloth": (None, _tint((0.92, 0.88, 0.78), pal, 4, 0.5), 0.0, 0.88, {}),
        "window_glow": (None, [0.98, 0.76, 0.42, 1.0], 0.0, 0.35, {"emissiveFactor": [0.75, 0.5, 0.18]}),
    }
    notes = {"Base_Pedestal": "Circular concrete base", "Stone_Tower": "Tapered tower, slate cone roof, glowing windows",
             "Windmill_Rotor": "Pivot at hub; animate local Z rotation"}
    return _scale([base, tower, rotor], s), tex, mats, notes


def preset_cabin(p, pal):
    s = float(p.get("scale", 1.0))
    seed = int(p.get("seed", 1))
    w, d, h = 5.0 * float(p.get("width", 1.0)), 4.0, 2.7
    ground = MeshBuilder("Ground")
    ground.add_cylinder("grass", 6.0, 5.8, 0.3, segs=40, pos=(0, -0.3, 0), uv_scale_u=8, uv_scale_v=1,
                        planar_top_uv=True)
    house = MeshBuilder("Cabin_Walls")
    house.add_box("wood_log", (w, h, d), (0, h / 2, 0), uv_scale=0.4)
    house.add_box("stone", (w + 0.2, 0.35, d + 0.2), (0, 0.175, 0))
    house.add_box("wood_dark", (1.0, 1.9, 0.14), (0, 0.95 + 0.35, d / 2 + 0.04))
    for sx in (-1.6, 1.6):
        house.add_window(sx * w / 5.0, 1.65, d / 2 + 0.02, 0.9, 0.9)
    house.add_window(0, 1.65, -d / 2 - 0.02, 1.0, 0.9, rot_y=math.pi)
    for sz in (-0.8, 0.8):
        house.add_window(w / 2 + 0.02, 1.65, sz, 0.8, 0.9, rot_y=math.pi / 2)
        house.add_window(-w / 2 - 0.02, 1.65, sz, 0.8, 0.9, rot_y=-math.pi / 2)
    roof = MeshBuilder("Roof")
    roof.add_gable_roof("roof_slate", "wood_dark", w, d, 1.6, overhang=0.45, pos=(0, h, 0), rot_y=0.0)
    chim = MeshBuilder("Chimney")
    chim.add_box("brick", (0.6, 2.0, 0.6), (w * 0.28, h + 0.9, -d * 0.18))
    chim.add_box("concrete", (0.75, 0.12, 0.75), (w * 0.28, h + 1.95, -d * 0.18))
    porch = MeshBuilder("Porch")
    porch.add_box("wood_dark", (2.2, 0.18, 1.2), (0, 0.09, d / 2 + 0.6))
    for sx in (-1.0, 1.0):
        porch.add_box("wood_dark", (0.12, 2.2, 0.12), (sx, 1.1, d / 2 + 1.1))
    porch.add_box("wood_dark", (2.4, 0.12, 1.4), (0, 2.25, d / 2 + 0.6))
    tex = {
        "wood_log": tex_wood((150, 108, 70), plank_rows=9, seed=5 + seed),
        "wood_dark": tex_wood((92, 66, 44), plank_rows=8, seed=6 + seed),
        "roof_slate": tex_roof_tiles((120, 70, 58), seed=7 + seed),
        "stone": tex_stone(seed=8 + seed), "brick": tex_brick(seed=9 + seed),
        "concrete": tex_concrete(seed=3 + seed), "grass": tex_foliage((88, 130, 62), seed=4 + seed),
    }
    mats = {
        "wood_log": ("wood_log", _tint((1, 1, 1), pal, 3, 0.35), 0.0, 0.85, {}),
        "wood_dark": ("wood_dark", [1, 1, 1, 1], 0.0, 0.85, {}),
        "roof_slate": ("roof_slate", _tint((1, 1, 1), pal, 1, 0.35), 0.0, 0.8, {}),
        "stone": ("stone", [1, 1, 1, 1], 0.0, 0.9, {}), "brick": ("brick", [1, 1, 1, 1], 0.0, 0.9, {}),
        "concrete": ("concrete", [1, 1, 1, 1], 0.0, 0.9, {}), "grass": ("grass", [1, 1, 1, 1], 0.0, 1.0, {}),
        "wood_trim": (None, [0.85, 0.8, 0.7, 1.0], 0.0, 0.8, {}),
        "window_glow": (None, [0.98, 0.8, 0.5, 1.0], 0.0, 0.3, {"emissiveFactor": [0.7, 0.5, 0.2]}),
    }
    notes = {"Ground": "Grass pedestal", "Cabin_Walls": "Log walls, stone footing, door, windows",
             "Roof": "Gable roof with overhang", "Chimney": "Brick chimney", "Porch": "Front porch with roof"}
    return _scale([ground, house, roof, chim, porch], s), tex, mats, notes


def preset_lighthouse(p, pal):
    s = float(p.get("scale", 1.0))
    seed = int(p.get("seed", 1))
    H = 9.0 * float(p.get("tower_height", 1.0))
    base = MeshBuilder("Rock_Base")
    base.add_sphere("stone", 4.5, pos=(0, -1.2, 0), scale=(1, 0.55, 1), rings=10, segs=24, hemi=True, jitter=0.08, seed=seed)
    tower = MeshBuilder("Tower")
    bands = 5
    for i in range(bands):
        y0 = i * H / bands
        r0 = 1.9 - 0.9 * (y0 / H)
        r1 = 1.9 - 0.9 * ((y0 + H / bands) / H)
        tower.add_cylinder("stripe_a" if i % 2 == 0 else "stripe_b", r0, r1, H / bands, segs=28, pos=(0, y0, 0),
                           cap_bot=(i == 0), cap_top=False)
    tower.add_box("wood_dark", (0.9, 1.7, 0.2), (0, 0.85, 1.9))
    gallery = MeshBuilder("Gallery")
    gallery.add_cylinder("concrete", 1.6, 1.6, 0.25, segs=28, pos=(0, H, 0))
    for i in range(16):
        a = i / 16 * 2 * math.pi
        gallery.add_box("rust", (0.07, 0.9, 0.07), (1.5 * math.cos(a), H + 0.7, 1.5 * math.sin(a)))
    gallery.add_cylinder("rust", 1.55, 1.55, 0.06, segs=28, pos=(0, H + 1.15, 0), cap_bot=False)
    lantern = MeshBuilder("Lantern")
    lantern.add_cylinder("lamp_glow", 0.75, 0.75, 1.3, segs=20, pos=(0, H + 0.25, 0), cap_top=False, cap_bot=False)
    lantern.add_cone("roof_red", 1.0, 0.9, segs=20, pos=(0, H + 1.55, 0))
    lantern.add_sphere("rust", 0.14, pos=(0, H + 2.5, 0))
    tex = {"stone": tex_stone(seed=2 + seed), "concrete": tex_concrete(seed=12 + seed),
           "rust": tex_rusted_metal(seed=21 + seed), "wood_dark": tex_wood((92, 66, 44), vertical=True, seed=31)}
    mats = {
        "stone": ("stone", [1, 1, 1, 1], 0.0, 0.95, {}), "concrete": ("concrete", [1, 1, 1, 1], 0.0, 0.85, {}),
        "rust": ("rust", [1, 1, 1, 1], 0.5, 0.6, {}), "wood_dark": ("wood_dark", [1, 1, 1, 1], 0.0, 0.8, {}),
        "stripe_a": (None, [0.93, 0.93, 0.9, 1.0], 0.0, 0.75, {}),
        "stripe_b": (None, _tint((0.75, 0.12, 0.1), pal, 0, 0.55), 0.0, 0.7, {}),
        "roof_red": (None, _tint((0.6, 0.1, 0.1), pal, 0, 0.55), 0.1, 0.6, {}),
        "lamp_glow": (None, [1.0, 0.92, 0.6, 0.85], 0.0, 0.2,
                      {"emissiveFactor": [1.0, 0.85, 0.4], "alphaMode": "BLEND", "doubleSided": True}),
    }
    notes = {"Rock_Base": "Rocky island", "Tower": "Striped tapered tower", "Gallery": "Railed gallery",
             "Lantern": "Emissive lantern room (animate / light here)"}
    return _scale([base, tower, gallery, lantern], s), tex, mats, notes


def preset_pines(p, pal):
    s = float(p.get("scale", 1.0))
    seed = int(p.get("seed", 1))
    count = int(p.get("count", 7))
    rng = np.random.default_rng(seed)
    ground = MeshBuilder("Ground")
    ground.add_cylinder("grass", 7.0, 6.8, 0.3, segs=40, pos=(0, -0.3, 0), uv_scale_u=8, uv_scale_v=1,
                        planar_top_uv=True)
    nodes = [ground]
    for i in range(count):
        t = MeshBuilder(f"Pine_{i + 1:02d}")
        rr = 0.0 if i == 0 else 2.0 + rng.uniform(0, 3.4)
        a = rng.uniform(0, 2 * math.pi)
        x, z = rr * math.cos(a), rr * math.sin(a)
        sc = 0.7 + rng.uniform(0, 0.7)
        t.add_cylinder("bark", 0.22 * sc, 0.15 * sc, 1.5 * sc, segs=10, pos=(x, 0, z))
        for k in range(4):
            t.add_cone("needles", (1.5 - 0.3 * k) * sc, 1.6 * sc, segs=14, pos=(x, (1.1 + k * 0.95) * sc, z))
        nodes.append(t)
    tex = {"bark": tex_wood((88, 62, 40), vertical=True, seed=3 + seed), "needles": tex_foliage((42, 88, 56), seed=4 + seed),
           "grass": tex_foliage((88, 130, 62), seed=5 + seed)}
    mats = {"bark": ("bark", [1, 1, 1, 1], 0.0, 0.95, {}),
            "needles": ("needles", _tint((1, 1, 1), pal, 2, 0.3), 0.0, 0.95, {}),
            "grass": ("grass", [1, 1, 1, 1], 0.0, 1.0, {})}
    notes = {"Ground": "Grass pedestal", "Pine_01": "Each tree is its own node (pivot at trunk base)"}
    return _scale(nodes, s), tex, mats, notes


def _scale(nodes, s):
    """Uniformly scale node geometry and translations."""
    if abs(s - 1.0) < 1e-6:
        return nodes
    for n in nodes:
        n.translation = [c * s for c in n.translation]
        for k, lst in n.parts.items():
            n.parts[k] = [(v * s, nn, u, i) for (v, nn, u, i) in lst]
    return nodes


PRESETS = {
    "windmill": {"label": "Yel Değirmeni Kulesi", "fn": preset_windmill,
                 "keywords": ["değirmen", "degirmen", "windmill", "mill", "kule", "tower"],
                 "params": [("scale", "Ölçek", 0.5, 2.0, 0.05, 1.0), ("tower_height", "Kule yüksekliği", 0.6, 1.8, 0.05, 1.0),
                            ("blades", "Kanat sayısı", 3, 8, 1, 4), ("seed", "Doku tohumu", 1, 99, 1, 1)]},
    "cabin": {"label": "Ahşap Kulübe", "fn": preset_cabin,
              "keywords": ["kulübe", "kulube", "ev", "cabin", "house", "bina", "home"],
              "params": [("scale", "Ölçek", 0.5, 2.0, 0.05, 1.0), ("width", "Genişlik", 0.7, 1.6, 0.05, 1.0),
                         ("seed", "Doku tohumu", 1, 99, 1, 1)]},
    "lighthouse": {"label": "Deniz Feneri", "fn": preset_lighthouse,
                   "keywords": ["fener", "lighthouse", "deniz"],
                   "params": [("scale", "Ölçek", 0.5, 2.0, 0.05, 1.0), ("tower_height", "Kule yüksekliği", 0.6, 1.6, 0.05, 1.0),
                              ("seed", "Doku tohumu", 1, 99, 1, 1)]},
    "pines": {"label": "Çam Ormanı", "fn": preset_pines,
              "keywords": ["çam", "cam", "orman", "ağaç", "agac", "pine", "tree", "forest"],
              "params": [("scale", "Ölçek", 0.5, 2.0, 0.05, 1.0), ("count", "Ağaç sayısı", 1, 20, 1, 7),
                         ("seed", "Rastgelelik", 1, 99, 1, 1)]},
}


def pick_preset(prompt: str) -> str:
    q = (prompt or "").lower()
    best, score = "cabin", 0
    for key, d in PRESETS.items():
        sc = sum(1 for kw in d["keywords"] if kw in q)
        if sc > score:
            best, score = key, sc
    return best


def generate(mode: str, params: dict, image: Image.Image = None, prompt: str = ""):
    if mode in ("relief", "inflate", "lathe"):
        if image is None:
            raise ValueError("Bu mod için bir görsel yüklemelisiniz.")
        return build_image_solid(image, mode, params)
    if mode == "auto":
        mode = pick_preset(prompt)
    if mode not in PRESETS:
        raise ValueError(f"Bilinmeyen mod: {mode}")
    pal = _palette_for(image) if (image is not None and params.get("use_palette", True)) else []
    return PRESETS[mode]["fn"](params, pal)
