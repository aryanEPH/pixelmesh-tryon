"""Tests for deterministic background removal and pixel-grid quantization."""

from __future__ import annotations

import numpy as np
from PIL import Image, ImageDraw

from prototype.garment_engine.quantize import grid_to_preview_data_uri, preprocess_to_grid
from prototype.garment_engine.segmentation import remove_background


def _make_studio_tshirt_with_white_logo(size: int = 160) -> Image.Image:
    """Synthetic flat-lay garment on white studio background with an interior white logo."""
    img = Image.new("RGB", (size, size), (248, 248, 250))
    draw = ImageDraw.Draw(img)

    # Torso and sleeves in bold navy blue
    draw.rectangle((48, 36, 112, 132), fill=(26, 48, 96))
    draw.rectangle((22, 40, 48, 72), fill=(26, 48, 96))
    draw.rectangle((112, 40, 138, 72), fill=(26, 48, 96))

    # Bright white interior logo & stripe (must remain foreground!)
    draw.rectangle((66, 62, 94, 88), fill=(255, 255, 255))
    draw.rectangle((56, 102, 104, 110), fill=(220, 60, 60))
    return img


def test_algorithmic_removes_studio_bg_preserves_white_logo() -> None:
    src = _make_studio_tshirt_with_white_logo(160)
    rgba, method, fg_ratio = remove_background(src, use_ml_rembg=False)

    assert method == "algorithmic"
    assert rgba.mode == "RGBA"
    assert rgba.size == src.size

    arr = np.asarray(rgba)
    # Outer corners must be transparent background.
    assert arr[2, 2, 3] == 0
    assert arr[2, 157, 3] == 0
    assert arr[157, 2, 3] == 0
    assert arr[157, 157, 3] == 0

    # Interior navy fabric and enclosed pure-white logo must remain opaque.
    assert arr[50, 80, 3] == 255
    assert arr[75, 80, 3] == 255
    assert tuple(arr[75, 80, :3]) == (255, 255, 255)
    assert 0.20 < fg_ratio < 0.70


def test_respects_existing_alpha_cutout() -> None:
    img = Image.new("RGBA", (96, 96), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    draw.rectangle((20, 16, 76, 80), fill=(40, 160, 90, 255))
    # Interior transparent hole inside garment silhouette should be closed.
    draw.rectangle((40, 38, 56, 54), fill=(0, 0, 0, 0))

    out, method, fg_ratio = remove_background(img, use_ml_rembg=False)
    arr = np.asarray(out)

    assert method == "algorithmic"
    assert arr[4, 4, 3] == 0
    assert arr[46, 48, 3] == 255
    assert 0.35 < fg_ratio < 0.65


def test_preprocess_grid_shape_alpha_and_quantization() -> None:
    # Rich multi-color gradient garment on transparent background
    img = Image.new("RGBA", (128, 128), (0, 0, 0, 0))
    arr = np.asarray(img).copy()
    for y in range(20, 108):
        for x in range(24, 104):
            arr[y, x] = (
                int((x - 24) * 255 / 80),
                int((y - 20) * 255 / 88),
                int(((x + y) % 64) * 4),
                255,
            )
    rgba = Image.fromarray(arr, mode="RGBA")

    grid_full = preprocess_to_grid(rgba, resolution=32, quantize_colors=0)
    assert grid_full.shape == (32, 32, 4)
    assert grid_full.dtype == np.uint8
    assert set(np.unique(grid_full[:, :, 3]).tolist()).issubset({0, 255})

    grid_q8 = preprocess_to_grid(rgba, resolution=32, quantize_colors=8)
    assert grid_q8.shape == (32, 32, 4)
    opaque = grid_q8[:, :, 3] >= 128
    assert np.any(opaque)
    unique_rgb = np.unique(grid_q8[:, :, :3][opaque].reshape(-1, 3), axis=0)
    assert len(unique_rgb) <= 8

    preview_uri = grid_to_preview_data_uri(grid_q8, scale=4)
    assert preview_uri.startswith("data:image/png;base64,")
