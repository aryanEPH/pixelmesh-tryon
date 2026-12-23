"""Exact 1:1 Python mirror of core-c/src/garment_core.c."""

from __future__ import annotations

import math

import numpy as np

from .contracts import (
    ALPHA_THRESHOLD,
    ANCHOR_BOXES,
    MAX_RESOLUTION,
    MIN_RESOLUTION,
    AnchorBox,
    GarmentCategory,
    MeshBuffers,
    parse_category,
)

# Exact mannequin box list, order, and RGB colors matching core-c/src/garment_core.c
_MANNEQUIN_BOXES: tuple[tuple[float, float, float, float, float, float, tuple[int, int, int]], ...] = (
    # Head
    (-0.100,  0.100, 1.500, 1.750, -0.095, 0.095, (214, 218, 224)),
    # Neck
    (-0.045,  0.045, 1.430, 1.500, -0.045, 0.045, (190, 196, 204)),
    # Torso
    (-0.170,  0.170, 1.010, 1.430, -0.095, 0.095, (198, 204, 212)),
    # Waistband cue strip
    (-0.162,  0.162, 0.990, 1.015, -0.092, 0.092, (164, 172, 182)),
    # Pelvis
    (-0.155,  0.155, 0.830, 0.990, -0.090, 0.090, (186, 192, 202)),
    # Left Arm
    (-0.450, -0.170, 1.260, 1.380, -0.052, 0.052, (198, 204, 212)),
    # Left Hand
    (-0.530, -0.450, 1.270, 1.370, -0.038, 0.038, (214, 218, 224)),
    # Right Arm
    ( 0.170,  0.450, 1.260, 1.380, -0.052, 0.052, (198, 204, 212)),
    # Right Hand
    ( 0.450,  0.530, 1.270, 1.370, -0.038, 0.038, (214, 218, 224)),
    # Left Leg
    (-0.145, -0.025, 0.070, 0.830, -0.070, 0.070, (186, 192, 202)),
    # Right Leg
    ( 0.025,  0.145, 0.070, 0.830, -0.070, 0.070, (186, 192, 202)),
    # Left Foot
    (-0.150, -0.020, 0.000, 0.070, -0.075, 0.125, (148, 156, 166)),
    # Right Foot
    ( 0.020,  0.150, 0.000, 0.070, -0.075, 0.125, (148, 156, 166)),
)


def _clampf32(v: float, lo: float, hi: float) -> np.float32:
    fv = np.float32(v)
    flo = np.float32(lo)
    fhi = np.float32(hi)
    if fv < flo:
        return flo
    if fv > fhi:
        return fhi
    return fv


def _cell_z_out(
    cat: GarmentCategory,
    box: AnchorBox,
    cx: np.float32,
    cy: np.float32,
    voxel_depth: float,
) -> np.float32:
    span_half = np.float32((np.float32(box.max_x) - np.float32(box.min_x)) * np.float32(0.5))
    u = _clampf32(float(cx / span_half), -1.0, 1.0) if span_half > np.float32(0.0) else np.float32(0.0)
    rad = np.float32(1.0) - np.float32(u * u)
    if rad < np.float32(0.0):
        rad = np.float32(0.0)
    arch = np.float32(0.72) + np.float32(np.float32(0.28) * np.float32(math.sqrt(float(rad))))

    if cat == GarmentCategory.TSHIRT:
        half_depth = np.float32(0.105) if abs(float(cx)) <= 0.19 else np.float32(0.068)
    elif cat == GarmentCategory.HOODIE:
        if float(cy) >= 1.44:
            half_depth = np.float32(0.125)
        elif abs(float(cx)) <= 0.19:
            half_depth = np.float32(0.112)
        else:
            half_depth = np.float32(0.072)
    else:  # PANTS
        half_depth = np.float32(0.105) if float(cy) >= 0.80 else np.float32(0.088)

    vd = float(voxel_depth)
    if math.isnan(vd):
        vd = 0.024
    vd32 = _clampf32(vd, 0.004, 0.080)
    return np.float32(np.float32(half_depth * arch) + np.float32(box.shell_offset) + vd32)


class _MeshBuilder:
    __slots__ = ("positions", "normals", "colors", "indices", "v_len")

    def __init__(self) -> None:
        self.positions: list[tuple[np.float32, np.float32, np.float32]] = []
        self.normals: list[tuple[np.float32, np.float32, np.float32]] = []
        self.colors: list[tuple[int, int, int, int]] = []
        self.indices: list[int] = []
        self.v_len = 0

    def emit_quad(
        self,
        p0: tuple[np.float32, np.float32, np.float32],
        p1: tuple[np.float32, np.float32, np.float32],
        p2: tuple[np.float32, np.float32, np.float32],
        p3: tuple[np.float32, np.float32, np.float32],
        nrm: tuple[np.float32, np.float32, np.float32],
        rgb: tuple[int, int, int],
    ) -> None:
        base = self.v_len
        self.positions.extend((p0, p1, p2, p3))
        self.normals.extend((nrm, nrm, nrm, nrm))
        rgba = (int(rgb[0]), int(rgb[1]), int(rgb[2]), 255)
        self.colors.extend((rgba, rgba, rgba, rgba))
        self.indices.extend((base, base + 1, base + 2, base, base + 2, base + 3))
        self.v_len += 4

    def face_pz(self, x0: np.float32, x1: np.float32, y0: np.float32, y1: np.float32, z: np.float32, rgb: tuple[int, int, int]) -> None:
        self.emit_quad((x0, y0, z), (x1, y0, z), (x1, y1, z), (x0, y1, z), (np.float32(0), np.float32(0), np.float32(1)), rgb)

    def face_nz(self, x0: np.float32, x1: np.float32, y0: np.float32, y1: np.float32, z: np.float32, rgb: tuple[int, int, int]) -> None:
        self.emit_quad((x1, y0, z), (x0, y0, z), (x0, y1, z), (x1, y1, z), (np.float32(0), np.float32(0), np.float32(-1)), rgb)

    def face_nx(self, x: np.float32, y0: np.float32, y1: np.float32, za: np.float32, zb: np.float32, rgb: tuple[int, int, int]) -> None:
        self.emit_quad((x, y0, za), (x, y0, zb), (x, y1, zb), (x, y1, za), (np.float32(-1), np.float32(0), np.float32(0)), rgb)

    def face_px(self, x: np.float32, y0: np.float32, y1: np.float32, za: np.float32, zb: np.float32, rgb: tuple[int, int, int]) -> None:
        self.emit_quad((x, y0, zb), (x, y0, za), (x, y1, za), (x, y1, zb), (np.float32(1), np.float32(0), np.float32(0)), rgb)

    def face_py(self, x0: np.float32, x1: np.float32, y: np.float32, za: np.float32, zb: np.float32, rgb: tuple[int, int, int]) -> None:
        self.emit_quad((x0, y, zb), (x1, y, zb), (x1, y, za), (x0, y, za), (np.float32(0), np.float32(1), np.float32(0)), rgb)

    def face_ny(self, x0: np.float32, x1: np.float32, y: np.float32, za: np.float32, zb: np.float32, rgb: tuple[int, int, int]) -> None:
        self.emit_quad((x0, y, za), (x1, y, za), (x1, y, zb), (x0, y, zb), (np.float32(0), np.float32(-1), np.float32(0)), rgb)

    def to_mesh_buffers(self) -> MeshBuffers:
        if self.v_len == 0:
            return MeshBuffers(
                positions=np.zeros((0, 3), dtype=np.float32),
                normals=np.zeros((0, 3), dtype=np.float32),
                colors=np.zeros((0, 4), dtype=np.uint8),
                indices=np.zeros((0,), dtype=np.uint32),
            )
        return MeshBuffers(
            positions=np.asarray(self.positions, dtype=np.float32),
            normals=np.asarray(self.normals, dtype=np.float32),
            colors=np.asarray(self.colors, dtype=np.uint8),
            indices=np.asarray(self.indices, dtype=np.uint32),
        )


def get_anchors(category: GarmentCategory | str) -> AnchorBox:
    cat = parse_category(category)
    return ANCHOR_BOXES[cat]


def build_garment_mesh(
    front_grid: np.ndarray,
    back_grid: np.ndarray,
    category: GarmentCategory | str,
    voxel_depth: float = 0.024,
    alpha_threshold: int = ALPHA_THRESHOLD,
) -> MeshBuffers:
    """Builds a watertight double-sided garment shell matching core-c exactly."""
    cat = parse_category(category)
    front = np.ascontiguousarray(front_grid, dtype=np.uint8)
    back = np.ascontiguousarray(back_grid, dtype=np.uint8)

    if front.ndim != 3 or front.shape[2] != 4 or back.ndim != 3 or back.shape[2] != 4:
        raise ValueError("front_grid and back_grid must have shape (H, W, 4)")
    fh, fw, _ = front.shape
    bh, bw, _ = back.shape
    if (
        fw < MIN_RESOLUTION
        or fw > MAX_RESOLUTION
        or fh < MIN_RESOLUTION
        or fh > MAX_RESOLUTION
        or bw < MIN_RESOLUTION
        or bw > MAX_RESOLUTION
        or bh < MIN_RESOLUTION
        or bh > MAX_RESOLUTION
    ):
        raise ValueError(f"Grid dimensions must be within [{MIN_RESOLUTION}, {MAX_RESOLUTION}]")
    if fh != bh or fw != bw:
        raise ValueError("front_grid and back_grid dimensions must match")

    box = ANCHOR_BOXES[cat]
    min_x = np.float32(box.min_x)
    max_x = np.float32(box.max_x)
    max_y = np.float32(box.max_y)
    min_y = np.float32(box.min_y)
    cell_w = np.float32((max_x - min_x) / np.float32(fw))
    cell_h = np.float32((max_y - min_y) / np.float32(fh))
    thresh = int(alpha_threshold)

    active = np.zeros((fh, fw), dtype=bool)
    z_grid = np.zeros((fh, fw), dtype=np.float32)
    f_rgb = np.zeros((fh, fw, 3), dtype=np.uint8)
    b_rgb = np.zeros((fh, fw, 3), dtype=np.uint8)

    for r in range(fh):
        y0 = np.float32(max_y - np.float32(r + 1) * cell_h)
        y1 = np.float32(max_y - np.float32(r) * cell_h)
        cy = np.float32(np.float32(0.5) * (y0 + y1))
        for wc in range(fw):
            fp = front[r, wc]
            bp = back[r, fw - 1 - wc]
            f_solid = int(fp[3]) >= thresh
            b_solid = int(bp[3]) >= thresh
            if not f_solid and not b_solid:
                continue
            active[r, wc] = True
            fc = fp if f_solid else bp
            bc = bp if b_solid else fp
            f_rgb[r, wc] = fc[:3]
            b_rgb[r, wc] = bc[:3]
            x0 = np.float32(min_x + np.float32(wc) * cell_w)
            x1 = np.float32(min_x + np.float32(wc + 1) * cell_w)
            cx = np.float32(np.float32(0.5) * (x0 + x1))
            z_grid[r, wc] = _cell_z_out(cat, box, cx, cy, voxel_depth)

    builder = _MeshBuilder()
    eps = np.float32(1e-6)
    zero = np.float32(0.0)

    for r in range(fh):
        y0 = np.float32(max_y - np.float32(r + 1) * cell_h)
        y1 = np.float32(max_y - np.float32(r) * cell_h)
        for wc in range(fw):
            if not active[r, wc]:
                continue
            x0 = np.float32(min_x + np.float32(wc) * cell_w)
            x1 = np.float32(min_x + np.float32(wc + 1) * cell_w)
            z_out = z_grid[r, wc]
            neg_z = np.float32(-z_out)
            fc = (int(f_rgb[r, wc, 0]), int(f_rgb[r, wc, 1]), int(f_rgb[r, wc, 2]))
            bc = (int(b_rgb[r, wc, 0]), int(b_rgb[r, wc, 1]), int(b_rgb[r, wc, 2]))

            builder.face_pz(x0, x1, y0, y1, z_out, fc)
            builder.face_nz(x0, x1, y0, y1, neg_z, bc)

            # -X neighbor (left)
            nz = z_grid[r, wc - 1] if (wc > 0 and active[r, wc - 1]) else zero
            if z_out > nz + eps:
                neg_nz = np.float32(-nz)
                builder.face_nx(x0, y0, y1, nz, z_out, fc)
                builder.face_nx(x0, y0, y1, neg_z, neg_nz, bc)

            # +X neighbor (right)
            nz = z_grid[r, wc + 1] if (wc + 1 < fw and active[r, wc + 1]) else zero
            if z_out > nz + eps:
                neg_nz = np.float32(-nz)
                builder.face_px(x1, y0, y1, nz, z_out, fc)
                builder.face_px(x1, y0, y1, neg_z, neg_nz, bc)

            # +Y neighbor (up -> row r - 1)
            nz = z_grid[r - 1, wc] if (r > 0 and active[r - 1, wc]) else zero
            if z_out > nz + eps:
                neg_nz = np.float32(-nz)
                builder.face_py(x0, x1, y1, nz, z_out, fc)
                builder.face_py(x0, x1, y1, neg_z, neg_nz, bc)

            # -Y neighbor (down -> row r + 1)
            nz = z_grid[r + 1, wc] if (r + 1 < fh and active[r + 1, wc]) else zero
            if z_out > nz + eps:
                neg_nz = np.float32(-nz)
                builder.face_ny(x0, x1, y0, nz, z_out, fc)
                builder.face_ny(x0, x1, y0, neg_z, neg_nz, bc)

    return builder.to_mesh_buffers()


def build_mannequin_mesh() -> MeshBuffers:
    """Builds the 1.75 m low-poly block mannequin matching core-c exactly."""
    builder = _MeshBuilder()
    for x0, x1, y0, y1, z0, z1, rgb in _MANNEQUIN_BOXES:
        fx0, fx1 = np.float32(x0), np.float32(x1)
        fy0, fy1 = np.float32(y0), np.float32(y1)
        fz0, fz1 = np.float32(z0), np.float32(z1)
        builder.face_pz(fx0, fx1, fy0, fy1, fz1, rgb)
        builder.face_nz(fx0, fx1, fy0, fy1, fz0, rgb)
        builder.face_nx(fx0, fy0, fy1, fz0, fz1, rgb)
        builder.face_px(fx1, fy0, fy1, fz0, fz1, rgb)
        builder.face_py(fx0, fx1, fy1, fz0, fz1, rgb)
        builder.face_ny(fx0, fx1, fy0, fz0, fz1, rgb)
    return builder.to_mesh_buffers()
