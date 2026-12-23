"""Square-padded pixel grid quantization and PNG preview rendering."""

from __future__ import annotations

import base64
from io import BytesIO

import numpy as np
from PIL import Image

from .contracts import ALPHA_THRESHOLD, MAX_RESOLUTION, MIN_RESOLUTION


def _premultiplied_box_resize(rgba: np.ndarray, target_size: int) -> np.ndarray:
    """Area-like box downsampling with premultiplied RGB and majority alpha."""
    h, w, _ = rgba.shape
    if h == target_size and w == target_size:
        return rgba.copy()

    # Exact integer/subpixel area binning using Pillow premultiplied trick.
    rgb_f = rgba[:, :, :3].astype(np.float32)
    a_f = rgba[:, :, 3:4].astype(np.float32) / 255.0
    pm_rgb = np.clip(np.round(rgb_f * a_f), 0, 255).astype(np.uint8)
    alpha_u8 = rgba[:, :, 3]

    pm_img = Image.fromarray(pm_rgb, mode="RGB").resize(
        (target_size, target_size), resample=Image.Resampling.BOX
    )
    a_img = Image.fromarray(alpha_u8, mode="L").resize(
        (target_size, target_size), resample=Image.Resampling.BOX
    )

    pm_out = np.asarray(pm_img, dtype=np.float32)
    a_out = np.asarray(a_img, dtype=np.float32)

    out = np.zeros((target_size, target_size, 4), dtype=np.uint8)
    nz = a_out > 1.0
    if np.any(nz):
        inv_a = np.where(nz, 255.0 / np.maximum(a_out, 1.0), 0.0)
        unpm = np.clip(np.round(pm_out * inv_a[:, :, None]), 0, 255).astype(np.uint8)
        out[:, :, :3] = np.where(nz[:, :, None], unpm, 0)
    out[:, :, 3] = np.clip(np.round(a_out), 0, 255).astype(np.uint8)
    return out


def _quantize_opaque_colors(grid: np.ndarray, num_colors: int, alpha_threshold: int) -> np.ndarray:
    """Applies deterministic Pillow median-cut palette quantization to opaque cells."""
    k = max(2, min(64, int(num_colors)))
    opaque_mask = grid[:, :, 3] >= alpha_threshold
    if not np.any(opaque_mask):
        return grid

    rgb_pixels = grid[:, :, :3][opaque_mask]
    count = int(rgb_pixels.shape[0])
    if count <= k:
        return grid

    # Pack opaque pixels into a 1D strip image for deterministic median-cut quantization.
    strip = Image.fromarray(rgb_pixels.reshape(1, count, 3), mode="RGB")
    quantized = strip.quantize(colors=k, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE)
    quant_rgb = np.asarray(quantized.convert("RGB"), dtype=np.uint8).reshape(count, 3)

    out = grid.copy()
    out[:, :, :3][opaque_mask] = quant_rgb
    return out


def preprocess_to_grid(
    rgba_img: Image.Image,
    resolution: int = 32,
    quantize_colors: int = 0,
    alpha_threshold: int = ALPHA_THRESHOLD,
    target_aspect: float | None = None,
    pad_fraction: float | None = None,
) -> np.ndarray:
    """Crops to foreground bbox, pads to square or anchor aspect, resizes to N×N RGBA grid."""
    import math

    res = max(MIN_RESOLUTION, min(MAX_RESOLUTION, int(resolution)))
    rgba = np.asarray(rgba_img.convert("RGBA"), dtype=np.uint8)
    mask = rgba[:, :, 3] >= alpha_threshold

    if not np.any(mask):
        return np.zeros((res, res, 4), dtype=np.uint8)

    ys, xs = np.nonzero(mask)
    y0, y1 = int(ys.min()), int(ys.max()) + 1
    x0, x1 = int(xs.min()), int(xs.max()) + 1
    crop = rgba[y0:y1, x0:x1]
    ch, cw = crop.shape[:2]

    if target_aspect is not None and target_aspect > 0.0:
        # Fit foreground crop tightly into the target anchor box aspect ratio
        # so wide tops and tall pants wrap accurately without squeezing limbs.
        pf = 0.02 if pad_fraction is None else max(0.0, float(pad_fraction))
        cw_pad = cw * (1.0 + 2.0 * pf)
        ch_pad = ch * (1.0 + 2.0 * pf)
        if (cw_pad / max(ch_pad, 1.0)) > target_aspect:
            canvas_w = max(cw, int(math.ceil(cw_pad)))
            canvas_h = max(ch, int(math.ceil(cw_pad / target_aspect)))
        else:
            canvas_h = max(ch, int(math.ceil(ch_pad)))
            canvas_w = max(cw, int(math.ceil(ch_pad * target_aspect)))
    else:
        # Legacy square canvas with ~6% breathing room around silhouette.
        pf = 0.06 if pad_fraction is None else max(0.0, float(pad_fraction))
        side = max(ch, cw)
        pad = max(1, int(round(side * pf)))
        canvas_w = side + 2 * pad
        canvas_h = side + 2 * pad

    canvas = np.zeros((canvas_h, canvas_w, 4), dtype=np.uint8)
    ox = (canvas_w - cw) // 2
    oy = (canvas_h - ch) // 2
    canvas[oy : oy + ch, ox : ox + cw] = crop

    grid = _premultiplied_box_resize(canvas, res)
    solid = grid[:, :, 3] >= alpha_threshold
    grid[:, :, 3] = np.where(solid, 255, 0).astype(np.uint8)
    grid[:, :, :3] = np.where(solid[:, :, None], grid[:, :, :3], 0)

    if quantize_colors and int(quantize_colors) > 0:
        grid = _quantize_opaque_colors(grid, int(quantize_colors), alpha_threshold)

    return np.ascontiguousarray(grid, dtype=np.uint8)


def grid_to_preview_data_uri(grid: np.ndarray, scale: int = 8) -> str:
    """Renders an RGBA grid onto a subtle checkerboard as a base64 PNG data URI."""
    h, w, _ = grid.shape
    sc = max(1, min(16, int(scale)))
    # Build subtle checkerboard tile matching the grid cell boundaries.
    yy, xx = np.indices((h, w))
    checker = ((yy + xx) % 2) == 0
    bg = np.where(
        checker[:, :, None],
        np.array([232, 235, 240], dtype=np.float32),
        np.array([214, 219, 226], dtype=np.float32),
    )

    fg_rgb = grid[:, :, :3].astype(np.float32)
    alpha = grid[:, :, 3:4].astype(np.float32) / 255.0
    comp = np.clip(np.round(fg_rgb * alpha + bg * (1.0 - alpha)), 0, 255).astype(np.uint8)

    img = Image.fromarray(comp, mode="RGB").resize(
        (w * sc, h * sc), resample=Image.Resampling.NEAREST
    )
    buf = BytesIO()
    img.save(buf, format="PNG")
    b64 = base64.b64encode(buf.getvalue()).decode("ascii")
    return f"data:image/png;base64,{b64}"
