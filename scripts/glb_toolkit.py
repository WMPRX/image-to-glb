"""Reusable pure-Python (numpy + Pillow) toolkit for building, validating,
packaging, and preview-rendering Binary glTF 2.0 (.glb) 3D game assets.
"""

import io
import json
import math
import os
import struct
import zipfile
import numpy as np
from PIL import Image, ImageDraw, ImageFont


# =============================================================================
# 1. PROCEDURAL PBR TEXTURE HELPERS
# =============================================================================

def img_to_png_bytes(img: Image.Image) -> bytes:
    buf = io.BytesIO()
    img.save(buf, format="PNG", optimize=True)
    return buf.getvalue()


def make_noise(h: int, w: int, scale: int = 8, seed: int = 1) -> np.ndarray:
    r = np.random.default_rng(seed)
    gh, gw = max(2, h // scale), max(2, w // scale)
    grid = r.random((gh, gw), dtype=np.float32)
    pil = Image.fromarray((grid * 255).astype(np.uint8)).resize((w, h), Image.Resampling.BILINEAR)
    return np.asarray(pil, dtype=np.float32) / 255.0


def tex_wood(base_rgb=(138, 114, 88), plank_rows=16, vertical=False, size=256, seed=10) -> Image.Image:
    arr = np.zeros((size, size, 3), dtype=np.float32)
    n1 = make_noise(size, size, 16, seed)
    n2 = make_noise(size, size, 4, seed + 1)
    grain = make_noise(size, size, 2, seed + 2)
    if not vertical:
        grain = np.asarray(
            Image.fromarray((grain * 255).astype(np.uint8)).resize((size * 4, size)).crop((0, 0, size, size)),
            dtype=np.float32,
        ) / 255.0
    else:
        grain = np.asarray(
            Image.fromarray((grain * 255).astype(np.uint8)).resize((size, size * 4)).crop((0, 0, size, size)),
            dtype=np.float32,
        ) / 255.0

    r = np.random.default_rng(seed + 5)
    plank_w = size / plank_rows
    for i in range(plank_rows):
        p0 = int(round(i * plank_w))
        p1 = int(round((i + 1) * plank_w))
        tone = r.uniform(0.84, 1.14)
        for c in range(3):
            if not vertical:
                arr[p0:p1, :, c] = base_rgb[c] * tone
            else:
                arr[:, p0:p1, c] = base_rgb[c] * tone
        if not vertical:
            arr[p0:min(size, p0 + 2), :, :] *= 0.45
            if p1 - 2 > p0:
                arr[p1 - 2:p1, :, :] *= 0.85
        else:
            arr[:, p0:min(size, p0 + 2), :] *= 0.45

    mod = 0.85 + 0.18 * n1 + 0.10 * n2 + 0.08 * grain
    return Image.fromarray(np.clip(arr * mod[..., None], 0, 255).astype(np.uint8), "RGB")


def tex_roof_tiles(base_rgb=(104, 108, 114), rows=16, cols=12, size=256, seed=20) -> Image.Image:
    arr = np.zeros((size, size, 3), dtype=np.float32)
    rh, cw = size / rows, size / cols
    r = np.random.default_rng(seed)
    n = make_noise(size, size, 8, seed + 1)
    for row in range(rows):
        y0, y1 = int(round(row * rh)), int(round((row + 1) * rh))
        offset = (row % 2) * (cw * 0.5)
        for col in range(-1, cols + 1):
            x0 = max(0, int(round(col * cw + offset)))
            x1 = min(size, int(round((col + 1) * cw + offset)))
            if x1 <= x0:
                continue
            base = np.array(base_rgb, dtype=np.float32) * r.uniform(0.78, 1.18)
            if r.random() < 0.15:
                base += np.array([10, 6, -4])
            arr[y0:y1, x0:x1] = base
            arr[y0:min(size, y0 + 2), x0:x1] *= 0.52
            arr[y0:y1, x0:min(size, x0 + 1)] *= 0.65
    return Image.fromarray(np.clip(arr * (0.88 + 0.22 * n[..., None]), 0, 255).astype(np.uint8), "RGB")


def tex_rusted_metal(size=256, seed=30) -> Image.Image:
    x = np.linspace(0, 2 * math.pi * 24, size)[None, :]
    corrug = 0.86 + 0.14 * np.sin(x)
    n1 = make_noise(size, size, 24, seed)
    n2 = make_noise(size, size, 6, seed + 1)
    rust_mask = np.clip((n1 * 0.7 + n2 * 0.5 - 0.32) * 2.2, 0.0, 1.0)
    base_red = np.array([126, 62, 50], dtype=np.float32)
    rust_col = np.array([148, 76, 44], dtype=np.float32)
    dark_steel = np.array([96, 86, 84], dtype=np.float32)
    col = base_red * (1.0 - rust_mask[..., None]) + rust_col * rust_mask[..., None]
    patch = np.clip((n1 - 0.55) * 3.0, 0.0, 0.6)[..., None]
    col = (col * (1.0 - patch) + dark_steel * patch) * corrug[..., None]
    return Image.fromarray(np.clip(col, 0, 255).astype(np.uint8), "RGB")


def tex_stone(size=256, seed=40) -> Image.Image:
    img = Image.new("RGB", (size, size), (82, 78, 72))
    draw = ImageDraw.Draw(img)
    r = np.random.default_rng(seed)
    rows = 10
    rh = size / rows
    for row in range(rows):
        y0, y1 = int(row * rh), int((row + 1) * rh)
        x = -int(r.integers(0, 20))
        while x < size:
            w = int(r.integers(24, 48))
            shade = int(r.integers(112, 166))
            warm = int(r.integers(-8, 14))
            c = (min(255, shade + warm), min(255, shade + warm // 2), max(0, shade - 4))
            draw.rounded_rectangle([x + 2, y0 + 2, x + w - 2, y1 - 2], radius=5, fill=c, outline=(68, 64, 58), width=1)
            x += w
    arr = np.asarray(img, dtype=np.float32)
    n = make_noise(size, size, 6, seed + 2)
    return Image.fromarray(np.clip(arr * (0.85 + 0.25 * n[..., None]), 0, 255).astype(np.uint8), "RGB")


def tex_brick(size=256, seed=50) -> Image.Image:
    img = Image.new("RGB", (size, size), (178, 170, 158))
    draw = ImageDraw.Draw(img)
    r = np.random.default_rng(seed)
    rows, cols = 16, 8
    rh, cw = size / rows, size / cols
    for row in range(rows):
        y0, y1 = int(row * rh), int((row + 1) * rh)
        off = (row % 2) * (cw * 0.5)
        for col in range(-1, cols + 1):
            x0, x1 = int(col * cw + off), int((col + 1) * cw + off)
            c = (int(r.integers(132, 175)), int(r.integers(66, 92)), int(r.integers(52, 72)))
            draw.rectangle([x0 + 2, y0 + 2, x1 - 2, y1 - 2], fill=c)
    arr = np.asarray(img, dtype=np.float32)
    n = make_noise(size, size, 4, seed + 1)
    return Image.fromarray(np.clip(arr * (0.88 + 0.2 * n[..., None]), 0, 255).astype(np.uint8), "RGB")


def tex_concrete(base_rgb=(176, 172, 165), size=128, seed=90) -> Image.Image:
    n1 = make_noise(size, size, 16, seed)
    n2 = make_noise(size, size, 4, seed + 1)
    base = np.array(base_rgb, dtype=np.float32)
    return Image.fromarray(np.clip(base * (0.90 + 0.14 * n1[..., None] + 0.08 * n2[..., None]), 0, 255).astype(np.uint8), "RGB")


def tex_foliage(base_rgb=(78, 106, 52), size=128, seed=100) -> Image.Image:
    n1 = make_noise(size, size, 12, seed)
    n2 = make_noise(size, size, 3, seed + 1)
    base = np.array(base_rgb, dtype=np.float32)
    return Image.fromarray(np.clip(base * (0.72 + 0.32 * n1[..., None] + 0.24 * n2[..., None]), 0, 255).astype(np.uint8), "RGB")


def tex_ground_strata(size=256, seed=60) -> Image.Image:
    y = np.linspace(0, 1, size)[:, None]
    n1 = make_noise(size, size, 16, seed)
    n2 = make_noise(size, size, 4, seed + 1)
    arr = np.zeros((size, size, 3), dtype=np.float32)
    grass = np.array([92, 108, 60], dtype=np.float32)
    topsoil = np.array([96, 72, 50], dtype=np.float32)
    clay = np.array([128, 98, 68], dtype=np.float32)
    rock = np.array([122, 114, 102], dtype=np.float32)
    y_w = y + (n1 - 0.5) * 0.14
    for ri in range(size):
        for ci in range(size):
            v = y_w[ri, ci]
            if v < 0.10:
                col = grass
            elif v < 0.35:
                t = (v - 0.10) / 0.25
                col = topsoil * (1 - t) + clay * t
            elif v < 0.62:
                t = (v - 0.35) / 0.27
                col = clay * (1 - t) + rock * t
            else:
                col = rock * (0.9 + 0.15 * math.sin(v * 25))
            arr[ri, ci] = col
    arr *= (0.80 + 0.35 * n2[..., None])
    return Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), "RGB")


# =============================================================================
# 2. MODULAR 3D MESH BUILDER (Y-Up, Metric, Outward Normals + UVs)
# =============================================================================

class MeshBuilder:
    """Collects geometry split by material name for a single glTF scene node."""

    def __init__(self, name: str, translation=(0.0, 0.0, 0.0)):
        self.name = name
        self.translation = [float(translation[0]), float(translation[1]), float(translation[2])]
        self.parts = {}

    def _add(self, mat, verts, norms, uvs, indices):
        verts = np.asarray(verts, dtype=np.float32)
        norms = np.asarray(norms, dtype=np.float32)
        uvs = np.asarray(uvs, dtype=np.float32)
        indices = np.asarray(indices, dtype=np.uint32)
        self.parts.setdefault(mat, []).append((verts, norms, uvs, indices))

    @staticmethod
    def _transform(verts, norms, pos=(0, 0, 0), rot_y=0.0, rot_x=0.0, rot_z=0.0, order="xzy"):
        v = np.asarray(verts, dtype=np.float32).copy()
        n = np.asarray(norms, dtype=np.float32).copy()
        R = np.eye(3, dtype=np.float32)
        for ax in order:
            if ax == "x" and rot_x != 0.0:
                c, s = math.cos(rot_x), math.sin(rot_x)
                R = np.array([[1, 0, 0], [0, c, -s], [0, s, c]], dtype=np.float32) @ R
            elif ax == "y" and rot_y != 0.0:
                c, s = math.cos(rot_y), math.sin(rot_y)
                R = np.array([[c, 0, s], [0, 1, 0], [-s, 0, c]], dtype=np.float32) @ R
            elif ax == "z" and rot_z != 0.0:
                c, s = math.cos(rot_z), math.sin(rot_z)
                R = np.array([[c, -s, 0], [s, c, 0], [0, 0, 1]], dtype=np.float32) @ R
        v = v @ R.T + np.asarray(pos, dtype=np.float32)
        n = n @ R.T
        lens = np.linalg.norm(n, axis=1, keepdims=True)
        n = np.where(lens > 1e-7, n / lens, np.array([0, 1, 0], dtype=np.float32))
        return v, n

    def add_quad(self, mat, p0, p1, p2, p3, uv_scale=1.0, uvs=None):
        p0, p1, p2, p3 = [np.asarray(p, dtype=np.float32) for p in (p0, p1, p2, p3)]
        e1, e2 = p1 - p0, p3 - p0
        n = np.cross(e1, e2)
        nl = np.linalg.norm(n)
        n = n / nl if nl > 1e-7 else np.array([0, 1, 0], dtype=np.float32)
        if uvs is None:
            w = np.linalg.norm(e1) * uv_scale
            h = np.linalg.norm(e2) * uv_scale
            uvs = [[0, 0], [w, 0], [w, h], [0, h]]
        self._add(mat, np.stack([p0, p1, p2, p3]), np.tile(n, (4, 1)), uvs, [0, 1, 2, 0, 2, 3])

    def add_tri(self, mat, p0, p1, p2, uv_scale=1.0):
        p0, p1, p2 = [np.asarray(p, dtype=np.float32) for p in (p0, p1, p2)]
        e1, e2 = p1 - p0, p2 - p0
        n = np.cross(e1, e2)
        nl = np.linalg.norm(n)
        n = n / nl if nl > 1e-7 else np.array([0, 1, 0], dtype=np.float32)
        l1 = np.linalg.norm(e1) + 1e-7
        u1 = l1 * uv_scale
        u2 = np.dot(e2, e1 / l1) * uv_scale
        v2 = (np.linalg.norm(np.cross(e1, e2)) / l1) * uv_scale
        self._add(mat, np.stack([p0, p1, p2]), np.tile(n, (3, 1)), [[0, 0], [u1, 0], [u2, v2]], [0, 1, 2])

    def add_box(self, mat, size, pos=(0, 0, 0), rot_y=0.0, rot_x=0.0, rot_z=0.0, uv_scale=0.5, order="xzy"):
        hx, hy, hz = size[0] * 0.5, size[1] * 0.5, size[2] * 0.5
        sx, sy, sz = size[0] * uv_scale, size[1] * uv_scale, size[2] * uv_scale
        faces = [
            ([[-hx, -hy, hz], [hx, -hy, hz], [hx, hy, hz], [-hx, hy, hz]], [0, 0, 1], [[0, 0], [sx, 0], [sx, sy], [0, sy]]),
            ([[hx, -hy, -hz], [-hx, -hy, -hz], [-hx, hy, -hz], [hx, hy, -hz]], [0, 0, -1], [[0, 0], [sx, 0], [sx, sy], [0, sy]]),
            ([[hx, -hy, hz], [hx, -hy, -hz], [hx, hy, -hz], [hx, hy, hz]], [1, 0, 0], [[0, 0], [sz, 0], [sz, sy], [0, sy]]),
            ([[-hx, -hy, -hz], [-hx, -hy, hz], [-hx, hy, hz], [-hx, hy, -hz]], [-1, 0, 0], [[0, 0], [sz, 0], [sz, sy], [0, sy]]),
            ([[-hx, hy, hz], [hx, hy, hz], [hx, hy, -hz], [-hx, hy, -hz]], [0, 1, 0], [[0, 0], [sx, 0], [sx, sz], [0, sz]]),
            ([[-hx, -hy, -hz], [hx, -hy, -hz], [hx, -hy, hz], [-hx, -hy, hz]], [0, -1, 0], [[0, 0], [sx, 0], [sx, sz], [0, sz]]),
        ]
        verts, norms, uvs, idx = [], [], [], []
        for fi, (pts, nrm, fuv) in enumerate(faces):
            b = fi * 4
            verts.extend(pts)
            norms.extend([nrm] * 4)
            uvs.extend(fuv)
            idx.extend([b, b + 1, b + 2, b, b + 2, b + 3])
        v, n = self._transform(verts, norms, pos, rot_y, rot_x, rot_z, order=order)
        self._add(mat, v, n, uvs, idx)

    def add_gable_roof(self, mat_roof, mat_gable, width, depth, peak_h, overhang=0.35, thickness=0.14, pos=(0, 0, 0), rot_y=0.0):
        hw, hd = width * 0.5, depth * 0.5
        ow, od = hw + overhang, hd + overhang
        ey = -overhang * (peak_h / hd)

        def tx(pts):
            c, s = math.cos(rot_y), math.sin(rot_y)
            R = np.array([[c, 0, s], [0, 1, 0], [-s, 0, c]], dtype=np.float32)
            return np.asarray(pts, dtype=np.float32) @ R.T + np.asarray(pos, dtype=np.float32)

        for side in (1, -1):
            ze = side * od
            pts = tx([
                [-ow, peak_h + thickness, 0], [ow, peak_h + thickness, 0],
                [ow, ey + thickness, ze], [-ow, ey + thickness, ze],
                [-ow, peak_h, 0], [ow, peak_h, 0],
                [ow, ey, ze], [-ow, ey, ze],
            ])
            if side == 1:
                self.add_quad(mat_roof, pts[3], pts[2], pts[1], pts[0], uv_scale=0.45)
                self.add_quad(mat_gable, pts[4], pts[5], pts[6], pts[7], uv_scale=0.45)
                self.add_quad(mat_gable, pts[7], pts[6], pts[2], pts[3], uv_scale=0.5)
                self.add_quad(mat_gable, pts[6], pts[5], pts[1], pts[2], uv_scale=0.5)
                self.add_quad(mat_gable, pts[4], pts[7], pts[3], pts[0], uv_scale=0.5)
            else:
                self.add_quad(mat_roof, pts[2], pts[3], pts[0], pts[1], uv_scale=0.45)
                self.add_quad(mat_gable, pts[5], pts[4], pts[7], pts[6], uv_scale=0.45)
                self.add_quad(mat_gable, pts[6], pts[7], pts[3], pts[2], uv_scale=0.5)
                self.add_quad(mat_gable, pts[5], pts[6], pts[2], pts[1], uv_scale=0.5)
                self.add_quad(mat_gable, pts[7], pts[4], pts[0], pts[3], uv_scale=0.5)

        g_pts = tx([
            [hw, 0, hd], [hw, 0, -hd], [hw, peak_h, 0],
            [-hw, 0, -hd], [-hw, 0, hd], [-hw, peak_h, 0],
        ])
        self.add_tri(mat_gable, g_pts[0], g_pts[1], g_pts[2], uv_scale=0.5)
        self.add_tri(mat_gable, g_pts[3], g_pts[4], g_pts[5], uv_scale=0.5)

    def add_cylinder(self, mat, r_bot, r_top, height, segs=20, pos=(0, 0, 0), rot_y=0.0, rot_x=0.0, rot_z=0.0,
                     cap_top=True, cap_bot=True, uv_scale_u=1.0, uv_scale_v=1.0, mat_top=None, planar_top_uv=False):
        verts, norms, uvs, idx = [], [], [], []
        slope = (r_bot - r_top) / max(height, 1e-6)
        for i in range(segs + 1):
            t = i / segs
            ang = t * 2 * math.pi
            ca, sa = math.cos(ang), math.sin(ang)
            nx, ny, nz = ca, slope, sa
            nl = math.sqrt(nx * nx + ny * ny + nz * nz)
            nx, ny, nz = nx / nl, ny / nl, nz / nl
            verts.append([r_bot * ca, 0.0, -r_bot * sa])
            norms.append([nx, ny, -nz])
            uvs.append([t * uv_scale_u, 0.0])
            verts.append([r_top * ca, height, -r_top * sa])
            norms.append([nx, ny, -nz])
            uvs.append([t * uv_scale_u, uv_scale_v])
        for i in range(segs):
            b0 = i * 2
            idx.extend([b0, b0 + 2, b0 + 3, b0, b0 + 3, b0 + 1])
        v, n = self._transform(verts, norms, pos, rot_y, rot_x, rot_z)
        self._add(mat, v, n, uvs, idx)

        if cap_top and r_top > 1e-5:
            cv, cn, cuv, cidx = [[0.0, height, 0.0]], [[0.0, 1.0, 0.0]], [[0.5, 0.5]], []
            for i in range(segs + 1):
                ang = (i / segs) * 2 * math.pi
                ca, sa = math.cos(ang), math.sin(ang)
                x, z = r_top * ca, -r_top * sa
                cv.append([x, height, z])
                cn.append([0.0, 1.0, 0.0])
                cuv.append([x / (2.0 * r_top) + 0.5, z / (2.0 * r_top) + 0.5] if planar_top_uv else [0.5 + 0.5 * ca, 0.5 - 0.5 * sa])
            for i in range(segs):
                cidx.extend([0, i + 1, i + 2])
            vt, nt = self._transform(cv, cn, pos, rot_y, rot_x, rot_z)
            self._add(mat_top or mat, vt, nt, cuv, cidx)

        if cap_bot and r_bot > 1e-5:
            cv, cn, cuv, cidx = [[0.0, 0.0, 0.0]], [[0.0, -1.0, 0.0]], [[0.5, 0.5]], []
            for i in range(segs + 1):
                ang = (i / segs) * 2 * math.pi
                ca, sa = math.cos(ang), math.sin(ang)
                cv.append([r_bot * ca, 0.0, -r_bot * sa])
                cn.append([0.0, -1.0, 0.0])
                cuv.append([0.5 + 0.5 * ca, 0.5 + 0.5 * sa])
            for i in range(segs):
                cidx.extend([0, i + 2, i + 1])
            vb, nb = self._transform(cv, cn, pos, rot_y, rot_x, rot_z)
            self._add(mat, vb, nb, cuv, cidx)

    def add_cone(self, mat, radius, height, segs=16, pos=(0, 0, 0), rot_y=0.0, rot_x=0.0, rot_z=0.0):
        self.add_cylinder(mat, radius, 0.02, height, segs=segs, pos=pos, rot_y=rot_y, rot_x=rot_x, rot_z=rot_z, cap_top=False)

    def add_sphere(self, mat, radius, pos=(0, 0, 0), scale=(1, 1, 1), rings=10, segs=14, hemi=False, jitter=0.0, seed=1):
        r_gen = np.random.default_rng(seed)
        verts, norms, uvs, idx = [], [], [], []
        max_phi = (math.pi * 0.5) if hemi else math.pi
        for r_i in range(rings + 1):
            v_t = r_i / rings
            phi = v_t * max_phi
            sp, cp = math.sin(phi), math.cos(phi)
            for s_i in range(segs + 1):
                u_t = s_i / segs
                theta = u_t * 2 * math.pi
                ct, st = math.cos(theta), math.sin(theta)
                nx, ny, nz = sp * ct, cp, -sp * st
                jit = 1.0 + (r_gen.uniform(-jitter, jitter) if (jitter > 0 and 0 < r_i < rings and s_i < segs) else 0.0)
                verts.append([
                    pos[0] + nx * radius * scale[0] * jit,
                    pos[1] + ny * radius * scale[1] * jit,
                    pos[2] + nz * radius * scale[2] * jit,
                ])
                nnx, nny, nnz = nx / scale[0], ny / scale[1], nz / scale[2]
                nl = math.sqrt(nnx * nnx + nny * nny + nnz * nnz) + 1e-7
                norms.append([nnx / nl, nny / nl, nnz / nl])
                uvs.append([u_t * 2.0, v_t * 2.0])
        stride = segs + 1
        for r_i in range(rings):
            for s_i in range(segs):
                a = r_i * stride + s_i
                b, c, d = a + 1, a + stride, a + stride + 1
                if r_i > 0:
                    idx.extend([a, c, b])
                if r_i < rings - 1 or hemi:
                    idx.extend([b, c, d])
        self._add(mat, verts, norms, uvs, idx)

    def add_beam(self, mat, p0, p1, thickness=0.12):
        p0, p1 = np.asarray(p0, dtype=np.float32), np.asarray(p1, dtype=np.float32)
        diff = p1 - p0
        length = float(np.linalg.norm(diff))
        if length < 1e-5:
            return
        mid = (p0 + p1) * 0.5
        up = diff / length
        ref = np.array([0, 1, 0], dtype=np.float32) if abs(up[1]) < 0.95 else np.array([1, 0, 0], dtype=np.float32)
        right = np.cross(ref, up)
        right /= np.linalg.norm(right)
        fwd = np.cross(up, right)
        R = np.stack([right, up, fwd], axis=1)
        hx = hz = thickness * 0.5
        hy = length * 0.5
        corners = np.asarray([
            [-hx, -hy, hz], [hx, -hy, hz], [hx, hy, hz], [-hx, hy, hz],
            [hx, -hy, -hz], [-hx, -hy, -hz], [-hx, hy, -hz], [hx, hy, -hz],
        ], dtype=np.float32)
        box_faces = [
            ([0, 1, 2, 3], [0, 0, 1]), ([4, 5, 6, 7], [0, 0, -1]),
            ([1, 4, 7, 2], [1, 0, 0]), ([5, 0, 3, 6], [-1, 0, 0]),
            ([3, 2, 7, 6], [0, 1, 0]), ([5, 4, 1, 0], [0, -1, 0]),
        ]
        verts, norms, uvs, idx = [], [], [], []
        for fi, (ci, ln) in enumerate(box_faces):
            b = fi * 4
            for k in ci:
                verts.append(corners[k] @ R.T + mid)
            wn = np.asarray(ln, dtype=np.float32) @ R.T
            norms.extend([wn] * 4)
            uvs.extend([[0, 0], [thickness, 0], [thickness, length], [0, length]])
            idx.extend([b, b + 1, b + 2, b, b + 2, b + 3])
        self._add(mat, verts, norms, uvs, idx)

    def add_window(self, x, y, z, w, h, rot_y=0.0, frame_mat="wood_trim", pane_mat="window_glow"):
        d, t = 0.08, 0.07
        self.add_box(pane_mat, (w - 0.08, h - 0.08, 0.04), (x, y, z), rot_y=rot_y)
        c, s = math.cos(rot_y), math.sin(rot_y)

        def loc(lx, ly, lz):
            return (x + lx * c + lz * s, y + ly, z - lx * s + lz * c)

        self.add_box(frame_mat, (w + 0.06, t, d), loc(0, h * 0.5, 0.03), rot_y=rot_y)
        self.add_box(frame_mat, (w + 0.12, t * 1.2, d * 1.6), loc(0, -h * 0.5, 0.05), rot_y=rot_y)
        self.add_box(frame_mat, (t, h, d), loc(-w * 0.5, 0, 0.03), rot_y=rot_y)
        self.add_box(frame_mat, (t, h, d), loc(w * 0.5, 0, 0.03), rot_y=rot_y)
        self.add_box(frame_mat, (0.035, h - 0.08, 0.05), loc(0, 0, 0.03), rot_y=rot_y)
        self.add_box(frame_mat, (w - 0.08, 0.035, 0.05), loc(0, 0, 0.03), rot_y=rot_y)


def verify_and_fix_winding(nodes) -> tuple:
    """Ensure every triangle's geometric winding aligns with its vertex normals."""
    flipped, total = 0, 0
    for mb in nodes:
        for clist in mb.parts.values():
            for ci, (v, n, u, idx) in enumerate(clist):
                tris = idx.reshape(-1, 3)
                total += len(tris)
                p0, p1, p2 = v[tris[:, 0]], v[tris[:, 1]], v[tris[:, 2]]
                fn = np.cross(p1 - p0, p2 - p0)
                vn = n[tris[:, 0]] + n[tris[:, 1]] + n[tris[:, 2]]
                bad = np.sum(fn * vn, axis=1) < -1e-9
                if np.any(bad):
                    flipped += int(np.sum(bad))
                    tris[bad, 1], tris[bad, 2] = tris[bad, 2].copy(), tris[bad, 1].copy()
                    clist[ci] = (v, n, u, tris.reshape(-1))
    return total, flipped


# =============================================================================
# 3. BINARY glTF 2.0 (.glb) EXPORTER, VALIDATOR & ZIP PACKAGER
# =============================================================================

def export_glb_bytes(nodes, textures_pil: dict, material_specs: dict, root_name: str = "Asset_Root") -> tuple:
    """Pack MeshBuilder nodes, PIL textures, and PBR material specs into GLB bytes.

    material_specs format:
        {mat_name: (tex_key_or_None, [r,g,b,a], metallic, roughness, extra_gltf_dict)}
    Returns:
        (glb_bytes, stats_dict)
    """
    bin_chunks = bytearray()
    buffer_views, accessors, images, textures, materials, meshes, gltf_nodes = [], [], [], [], [], [], []

    def append_bin(data_bytes, target=None):
        while len(bin_chunks) % 4 != 0:
            bin_chunks.append(0)
        offset = len(bin_chunks)
        bin_chunks.extend(data_bytes)
        bv = {"buffer": 0, "byteOffset": offset, "byteLength": len(data_bytes)}
        if target is not None:
            bv["target"] = target
        buffer_views.append(bv)
        return len(buffer_views) - 1

    tex_index_map = {}
    for tname, pil_img in textures_pil.items():
        bv_idx = append_bin(img_to_png_bytes(pil_img), target=None)
        images.append({"name": tname, "bufferView": bv_idx, "mimeType": "image/png"})
        textures.append({"sampler": 0, "source": len(images) - 1})
        tex_index_map[tname] = len(textures) - 1

    mat_index_map = {}
    for mname, (tkey, base_col, met, rough, extra) in material_specs.items():
        pbr = {
            "baseColorFactor": [float(c) for c in base_col],
            "metallicFactor": float(met),
            "roughnessFactor": float(rough),
        }
        if tkey is not None:
            pbr["baseColorTexture"] = {"index": tex_index_map[tkey]}
        mobj = {"name": mname, "pbrMetallicRoughness": pbr}
        mobj.update(extra)
        materials.append(mobj)
        mat_index_map[mname] = len(materials) - 1

    total_verts, total_tris = 0, 0
    child_node_indices = []

    for mb in nodes:
        if not mb.parts:
            continue
        primitives = []
        for mname, chunk_list in mb.parts.items():
            v_all, n_all, u_all, i_all = [], [], [], []
            v_off = 0
            for v, n, u, idx in chunk_list:
                v_all.append(v)
                n_all.append(n)
                u_all.append(u)
                i_all.append(idx + v_off)
                v_off += len(v)
            V = np.vstack(v_all).astype(np.float32)
            N = np.vstack(n_all).astype(np.float32)
            U = np.vstack(u_all).astype(np.float32)
            I = np.concatenate(i_all).astype(np.uint32)
            if not (np.isfinite(V).all() and np.isfinite(N).all() and np.isfinite(U).all()):
                raise ValueError(f"Non-finite vertex attributes in node {mb.name}, material {mname}")
            if int(I.max()) >= len(V):
                raise ValueError(f"Index out of bounds in node {mb.name}, material {mname}")

            total_verts += len(V)
            total_tris += len(I) // 3
            bv_v = append_bin(V.tobytes(), target=34962)
            bv_n = append_bin(N.tobytes(), target=34962)
            bv_u = append_bin(U.tobytes(), target=34962)
            bv_i = append_bin(I.tobytes(), target=34963)

            acc_v = len(accessors)
            accessors.append({
                "bufferView": bv_v, "componentType": 5126, "count": len(V), "type": "VEC3",
                "min": [float(x) for x in V.min(axis=0)], "max": [float(x) for x in V.max(axis=0)],
            })
            acc_n = len(accessors)
            accessors.append({"bufferView": bv_n, "componentType": 5126, "count": len(N), "type": "VEC3"})
            acc_u = len(accessors)
            accessors.append({"bufferView": bv_u, "componentType": 5126, "count": len(U), "type": "VEC2"})
            acc_i = len(accessors)
            accessors.append({"bufferView": bv_i, "componentType": 5125, "count": len(I), "type": "SCALAR"})

            primitives.append({
                "attributes": {"POSITION": acc_v, "NORMAL": acc_n, "TEXCOORD_0": acc_u},
                "indices": acc_i,
                "material": mat_index_map[mname],
            })

        meshes.append({"name": mb.name + "_Mesh", "primitives": primitives})
        node_obj = {"name": mb.name, "mesh": len(meshes) - 1}
        if any(abs(c) > 1e-6 for c in mb.translation):
            node_obj["translation"] = [float(c) for c in mb.translation]
        gltf_nodes.append(node_obj)
        child_node_indices.append(len(gltf_nodes) - 1)

    root_idx = len(gltf_nodes)
    gltf_nodes.append({"name": root_name, "children": child_node_indices})

    while len(bin_chunks) % 4 != 0:
        bin_chunks.append(0)

    gltf = {
        "asset": {"version": "2.0", "generator": "Procedural glTF 2.0 Asset Toolkit"},
        "scene": 0,
        "scenes": [{"name": root_name + "_Scene", "nodes": [root_idx]}],
        "nodes": gltf_nodes,
        "meshes": meshes,
        "materials": materials,
        "textures": textures,
        "images": images,
        "samplers": [{"magFilter": 9729, "minFilter": 9987, "wrapS": 10497, "wrapT": 10497}],
        "accessors": accessors,
        "bufferViews": buffer_views,
        "buffers": [{"byteLength": len(bin_chunks)}],
    }

    json_bytes = json.dumps(gltf, separators=(",", ":")).encode("utf-8")
    while len(json_bytes) % 4 != 0:
        json_bytes += b" "

    total_len = 12 + 8 + len(json_bytes) + 8 + len(bin_chunks)
    out = bytearray()
    out.extend(struct.pack("<4sII", b"glTF", 2, total_len))
    out.extend(struct.pack("<II", len(json_bytes), 0x4E4F534A))
    out.extend(json_bytes)
    out.extend(struct.pack("<II", len(bin_chunks), 0x004E4942))
    out.extend(bin_chunks)

    stats = {
        "vertices": total_verts,
        "triangles": total_tris,
        "nodes": len(child_node_indices),
        "node_names": [gltf_nodes[i]["name"] for i in child_node_indices],
        "textures": len(textures),
        "materials": len(materials),
        "bytes": len(out),
    }
    return bytes(out), stats


def validate_glb_bytes(raw: bytes) -> dict:
    """Validate Binary glTF 2.0 header, chunk types, alignment, and buffer bounds."""
    if len(raw) < 28:
        raise ValueError("GLB payload too short")
    magic, version, total_len = struct.unpack("<4sII", raw[:12])
    if magic != b"glTF" or version != 2 or total_len != len(raw):
        raise ValueError(f"Invalid GLB header: magic={magic}, version={version}, len={total_len}/{len(raw)}")
    jlen, jtype = struct.unpack("<II", raw[12:20])
    if jtype != 0x4E4F534A or jlen % 4 != 0:
        raise ValueError("Invalid JSON chunk header or alignment")
    parsed = json.loads(raw[20:20 + jlen].decode("utf-8"))
    blen, btype = struct.unpack("<II", raw[20 + jlen:28 + jlen])
    if btype != 0x004E4942 or blen != parsed["buffers"][0]["byteLength"]:
        raise ValueError("Invalid BIN chunk header or buffer length mismatch")
    return parsed


def package_asset_zip(zip_path: str, glb_filename: str, glb_bytes: bytes, stats: dict, node_notes: dict = None):
    """Save GLB and standardized game-engine README.txt into a downloadable ZIP."""
    node_notes = node_notes or {}
    lines = [
        f"{glb_filename.upper()} - 3D ASSET PACK",
        "=" * 48,
        "Format: Binary glTF 2.0 (.glb) | Y-Up | Metric Scale (1 unit = 1 meter)",
        f"Geometry: {stats['vertices']:,} Vertices | {stats['triangles']:,} Triangles",
        f"Materials: {stats['materials']} PBR Materials ({stats['textures']} Embedded PNG Textures)",
        "",
        f"MODULAR SCENE HIERARCHY ({stats['nodes']} Nodes):",
    ]
    for nname in stats["node_names"]:
        desc = node_notes.get(nname, "")
        lines.append(f"  - {nname}" + (f": {desc}" if desc else ""))
    lines.extend([
        "",
        "IMPORT GUIDE:",
        f"  - Godot 4: Drag {glb_filename} directly into res:// (native glTF 2.0 support).",
        f"  - Unreal Engine 5: Drag {glb_filename} into Content Browser (built-in glTF importer).",
        f"  - Unity: Install glTFast via Package Manager and drop {glb_filename} into Assets/, or convert via Blender to FBX.",
        f"  - Blender: File -> Import -> glTF 2.0 (.glb/.gltf).",
    ])
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        zf.writestr(glb_filename, glb_bytes)
        zf.writestr("README.txt", "\n".join(lines) + "\n")


# =============================================================================
# 4. LINEAR-SPACE 4-ANGLE SOFTWARE RASTERIZER FOR REAL .GLB PREVIEWS
# =============================================================================

def _look_at(eye, target, up=(0, 1, 0)):
    eye, target, up = [np.array(x, dtype=np.float32) for x in (eye, target, up)]
    z_axis = eye - target
    z_axis /= np.linalg.norm(z_axis) + 1e-8
    x_axis = np.cross(up, z_axis)
    if np.linalg.norm(x_axis) < 1e-6:
        x_axis = np.cross(np.array([0, 0, 1], dtype=np.float32), z_axis)
    x_axis /= np.linalg.norm(x_axis) + 1e-8
    y_axis = np.cross(z_axis, x_axis)
    M = np.eye(4, dtype=np.float32)
    M[0, :3], M[1, :3], M[2, :3] = x_axis, y_axis, z_axis
    M[:3, 3] = [-np.dot(x_axis, eye), -np.dot(y_axis, eye), -np.dot(z_axis, eye)]
    return M


def _perspective(fov_deg, aspect, near=0.2, far=500.0):
    f = 1.0 / math.tan(math.radians(fov_deg) * 0.5)
    P = np.zeros((4, 4), dtype=np.float32)
    P[0, 0], P[1, 1] = f / aspect, f
    P[2, 2], P[2, 3], P[3, 2] = (far + near) / (near - far), (2 * far * near) / (near - far), -1.0
    return P


def render_preview_sheet(glb_bytes: bytes, out_png: str, title: str = "3D Asset Preview",
                         custom_views=None, panel_w: int = 720, panel_h: int = 480):
    """Render a labeled 2x2 multi-angle preview PNG directly from GLB bytes."""
    gltf = validate_glb_bytes(glb_bytes)
    jlen, _ = struct.unpack("<II", glb_bytes[12:20])
    blen, _ = struct.unpack("<II", glb_bytes[20 + jlen:28 + jlen])
    bin_buf = glb_bytes[28 + jlen:28 + jlen + blen]

    def read_acc(acc_idx):
        acc = gltf["accessors"][acc_idx]
        bv = gltf["bufferViews"][acc["bufferView"]]
        off = bv.get("byteOffset", 0) + acc.get("byteOffset", 0)
        cmap = {5120: np.int8, 5121: np.uint8, 5122: np.int16, 5123: np.uint16, 5125: np.uint32, 5126: np.float32}
        nmap = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4}
        arr = np.frombuffer(bin_buf, dtype=cmap[acc["componentType"]], count=acc["count"] * nmap[acc["type"]], offset=off)
        return arr.reshape((acc["count"], nmap[acc["type"]])) if nmap[acc["type"]] > 1 else arr

    loaded_tex = []
    for img_def in gltf.get("images", []):
        bv = gltf["bufferViews"][img_def["bufferView"]]
        off = bv.get("byteOffset", 0)
        pil_im = Image.open(io.BytesIO(bin_buf[off:off + bv["byteLength"]])).convert("RGB")
        srgb = np.asarray(pil_im, dtype=np.float32) / 255.0
        loaded_tex.append(np.power(np.clip(srgb, 0.0, 1.0), 2.2))

    materials = []
    for mdef in gltf["materials"]:
        pbr = mdef.get("pbrMetallicRoughness", {})
        base_col = np.array(pbr.get("baseColorFactor", [1, 1, 1, 1]), dtype=np.float32)
        tex_arr = None
        if "baseColorTexture" in pbr:
            img_idx = gltf["textures"][pbr["baseColorTexture"]["index"]]["source"]
            tex_arr = loaded_tex[img_idx]
        else:
            base_col[:3] = np.power(np.clip(base_col[:3], 0.0, 1.0), 1.8)
        materials.append({
            "base_col": base_col,
            "tex": tex_arr,
            "emissive": np.array(mdef.get("emissiveFactor", [0, 0, 0]), dtype=np.float32),
            "alpha_mode": mdef.get("alphaMode", "OPAQUE"),
            "metallic": float(pbr.get("metallicFactor", 0.0)),
            "roughness": float(pbr.get("roughnessFactor", 0.8)),
        })

    draw_calls = []
    all_mins, all_maxs = [], []
    total_v, total_t = 0, 0
    for node in gltf["nodes"]:
        if "mesh" not in node:
            continue
        trans = np.array(node.get("translation", [0.0, 0.0, 0.0]), dtype=np.float32)
        for prim in gltf["meshes"][node["mesh"]]["primitives"]:
            V = read_acc(prim["attributes"]["POSITION"]).astype(np.float32) + trans
            N = read_acc(prim["attributes"]["NORMAL"]).astype(np.float32)
            U = read_acc(prim["attributes"]["TEXCOORD_0"]).astype(np.float32)
            I = read_acc(prim["indices"]).astype(np.int32).reshape(-1, 3)
            draw_calls.append((V, N, U, I, materials[prim["material"]]))
            all_mins.append(V.min(axis=0))
            all_maxs.append(V.max(axis=0))
            total_v += len(V)
            total_t += len(I)

    bmin = np.min(all_mins, axis=0)
    bmax = np.max(all_maxs, axis=0)
    center = (bmin + bmax) * 0.5
    radius = float(np.linalg.norm(bmax - bmin) * 0.5)
    dist = max(2.0, radius * 2.55)

    if custom_views is None:
        custom_views = [
            ("Front-Isometric (Main)", (center[0] - dist * 0.45, center[1] + dist * 0.52, center[2] + dist * 0.82), center, 34.0),
            ("Rear-Right (360 Check)", (center[0] + dist * 0.58, center[1] + dist * 0.48, center[2] - dist * 0.72), center, 34.0),
            ("Close-Up Detail", (center[0] - dist * 0.48, center[1] + dist * 0.24, center[2] + dist * 0.48), center - np.array([radius * 0.12, 0.0, 0.0]), 34.0),
            ("Top-Down Layout", (center[0], center[1] + dist * 1.15, center[2] + dist * 0.34), center, 38.0),
        ]

    ordered = sorted(draw_calls, key=lambda dc: 1 if dc[4]["alpha_mode"] == "BLEND" else 0)
    sun_dir = np.array([-0.55, 0.72, 0.42], dtype=np.float32)
    sun_dir /= np.linalg.norm(sun_dir)
    fill_dir = np.array([0.65, 0.35, -0.55], dtype=np.float32)
    fill_dir /= np.linalg.norm(fill_dir)

    def render_one(eye, target, fov):
        MVP = _perspective(fov, panel_w / panel_h, near=max(0.05, dist * 0.01), far=dist * 10.0) @ _look_at(eye, target)
        eye_v = np.array(eye, dtype=np.float32)
        gy = np.linspace(0, 1, panel_h, dtype=np.float32)[:, None, None]
        fb = np.broadcast_to((1 - gy) * np.array([0.28, 0.25, 0.22], dtype=np.float32) + gy * np.array([0.16, 0.14, 0.12], dtype=np.float32), (panel_h, panel_w, 3)).copy()
        zb = np.full((panel_h, panel_w), 1e9, dtype=np.float32)

        for V, N, U, I, mat in ordered:
            clip = np.hstack([V, np.ones((len(V), 1), dtype=np.float32)]) @ MVP.T
            w = clip[:, 3:4]
            valid_v = w[:, 0] > 0.05
            ndc = clip[:, :3] / np.where(np.abs(w) > 1e-6, w, 1e-6)
            sx = (ndc[:, 0] * 0.5 + 0.5) * panel_w
            sy = (0.5 - ndc[:, 1] * 0.5) * panel_h
            sz = ndc[:, 2]
            inv_w = 1.0 / np.where(np.abs(w[:, 0]) > 1e-6, w[:, 0], 1e-6)

            i0, i1, i2 = I[:, 0], I[:, 1], I[:, 2]
            mask = valid_v[i0] & valid_v[i1] & valid_v[i2]
            x0, y0, x1, y1, x2, y2 = sx[i0], sy[i0], sx[i1], sy[i1], sx[i2], sy[i2]
            area = (x1 - x0) * (y2 - y0) - (y1 - y0) * (x2 - x0)
            is_blend = mat["alpha_mode"] == "BLEND"
            mask &= (np.abs(area) > 1e-4) if is_blend else (area < -1e-4)
            minx, maxx = np.minimum(np.minimum(x0, x1), x2), np.maximum(np.maximum(x0, x1), x2)
            miny, maxy = np.minimum(np.minimum(y0, y1), y2), np.maximum(np.maximum(y0, y1), y2)
            mask &= (maxx >= 0) & (minx < panel_w) & (maxy >= 0) & (miny < panel_h)
            idxs = np.nonzero(mask)[0]
            if len(idxs) == 0:
                continue

            ndotl = np.clip(N @ sun_dir, 0.0, 1.0)
            ndotfill = np.clip(N @ fill_dir, 0.0, 1.0)
            hemi = 0.5 + 0.5 * N[:, 1]
            vd = eye_v[None, :] - V
            vd /= np.linalg.norm(vd, axis=1, keepdims=True) + 1e-6
            hv = vd + sun_dir[None, :]
            hv /= np.linalg.norm(hv, axis=1, keepdims=True) + 1e-6
            shininess = max(6.0, (1.0 - mat["roughness"]) * 56.0)
            spec_str = (0.08 + 0.65 * mat["metallic"]) * (1.0 - 0.55 * mat["roughness"])
            spec = (np.clip(np.sum(N * hv, axis=1), 0.0, 1.0) ** shininess) * spec_str
            ao = np.clip(0.68 + 0.32 * np.clip((V[:, 1] - bmin[1]) / max(1.0, (bmax[1] - bmin[1]) * 0.25), 0.0, 1.0), 0.68, 1.0)

            light_rgb = (
                (0.24 + 0.22 * hemi)[:, None] * np.array([0.82, 0.88, 1.00], dtype=np.float32)
                + (1.35 * ndotl)[:, None] * np.array([1.08, 0.96, 0.80], dtype=np.float32)
                + (0.26 * ndotfill)[:, None] * np.array([0.74, 0.82, 0.95], dtype=np.float32)
            ) * ao[:, None] + spec[:, None] * np.array([1.0, 0.96, 0.88], dtype=np.float32)

            tex = mat["tex"]
            th, tw = (tex.shape[0], tex.shape[1]) if tex is not None else (0, 0)
            base_rgb = mat["base_col"][:3]
            alpha = float(mat["base_col"][3])
            emissive = mat["emissive"] * 1.4

            for ti in idxs:
                a, b, c = i0[ti], i1[ti], i2[ti]
                ax, ay, az = x0[ti], y0[ti], sz[a]
                bx, by, bz = x1[ti], y1[ti], sz[b]
                cx, cy, cz = x2[ti], y2[ti], sz[c]
                bx0, bx1 = max(0, int(math.floor(minx[ti]))), min(panel_w - 1, int(math.ceil(maxx[ti])))
                by0, by1 = max(0, int(math.floor(miny[ti]))), min(panel_h - 1, int(math.ceil(maxy[ti])))
                if bx1 < bx0 or by1 < by0:
                    continue
                px, py = np.meshgrid(np.arange(bx0, bx1 + 1, dtype=np.float32) + 0.5,
                                     np.arange(by0, by1 + 1, dtype=np.float32) + 0.5)
                denom = area[ti]
                w0 = ((bx - px) * (cy - py) - (by - py) * (cx - px)) / denom
                w1 = ((cx - px) * (ay - py) - (cy - py) * (ax - px)) / denom
                w2 = 1.0 - w0 - w1
                inside = (w0 >= -1e-4) & (w1 >= -1e-4) & (w2 >= -1e-4)
                if not np.any(inside):
                    continue
                iw0, iw1, iw2 = w0[inside], w1[inside], w2[inside]
                zv = iw0 * az + iw1 * bz + iw2 * cz
                py_i, px_i = np.nonzero(inside)
                gy_i, gx_i = py_i + by0, px_i + bx0
                zp = zv < zb[gy_i, gx_i]
                if not np.any(zp):
                    continue
                gy_i, gx_i, zv = gy_i[zp], gx_i[zp], zv[zp]
                iw0, iw1, iw2 = iw0[zp], iw1[zp], iw2[zp]
                p0, p1, p2 = iw0 * inv_w[a], iw1 * inv_w[b], iw2 * inv_w[c]
                ps = p0 + p1 + p2 + 1e-8
                p0 /= ps; p1 /= ps; p2 /= ps
                lit = p0[:, None] * light_rgb[a] + p1[:, None] * light_rgb[b] + p2[:, None] * light_rgb[c]
                if tex is not None:
                    uu = p0 * U[a, 0] + p1 * U[b, 0] + p2 * U[c, 0]
                    vv = p0 * U[a, 1] + p1 * U[b, 1] + p2 * U[c, 1]
                    albedo = tex[np.floor((vv % 1.0) * (th - 1)).astype(np.int32),
                                 np.floor((uu % 1.0) * (tw - 1)).astype(np.int32)] * base_rgb
                else:
                    albedo = base_rgb
                col = albedo * lit + emissive
                if is_blend:
                    fb[gy_i, gx_i] = fb[gy_i, gx_i] * (1.0 - alpha) + col * alpha
                else:
                    zb[gy_i, gx_i] = zv
                    fb[gy_i, gx_i] = col

        fb = np.clip(fb, 0.0, None)
        fb = (fb * (2.51 * fb + 0.03)) / (fb * (2.43 * fb + 0.59) + 0.14)
        fb = np.clip(fb, 0.0, 1.0) ** (1.0 / 2.2)
        return Image.fromarray((fb * 255).astype(np.uint8), "RGB")

    pad, header_h = 22, 68
    sheet = Image.new("RGB", (panel_w * 2 + pad * 3, panel_h * 2 + pad * 3 + header_h), (24, 26, 30))
    draw = ImageDraw.Draw(sheet)
    font_lg = font_sm = None
    for fp in ["/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
               "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf"]:
        if os.path.exists(fp):
            font_lg, font_sm = ImageFont.truetype(fp, 24), ImageFont.truetype(fp, 15)
            break
    if font_lg is None:
        font_lg = font_sm = ImageFont.load_default()

    draw.text((pad, 15), title, fill=(242, 238, 230), font=font_lg)
    subtitle = f"{total_v:,} Vertices  |  {total_t:,} Triangles  |  {len(gltf['meshes'])} Nodes  |  {len(materials)} PBR Materials"
    draw.text((pad, 44), subtitle, fill=(172, 178, 186), font=font_sm)

    positions = [
        (pad, header_h + pad),
        (pad * 2 + panel_w, header_h + pad),
        (pad, header_h + pad * 2 + panel_h),
        (pad * 2 + panel_w, header_h + pad * 2 + panel_h),
    ]
    for (vtitle, eye, tgt, fov), (x, y) in zip(custom_views[:4], positions):
        im = render_one(eye, tgt, fov)
        sheet.paste(im, (x, y))
        draw.rectangle([x - 1, y - 1, x + panel_w, y + panel_h], outline=(76, 80, 88), width=2)
        bb = draw.textbbox((0, 0), vtitle, font=font_sm)
        draw.rectangle([x + 12, y + 12, x + 32 + (bb[2] - bb[0]), y + 40], fill=(20, 22, 26))
        draw.text((x + 22, y + 17), vtitle, fill=(244, 240, 232), font=font_sm)

    sheet.save(out_png, optimize=True)
    return out_png
