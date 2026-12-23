"""Deterministic background removal with optional rembg hook."""

from __future__ import annotations

import logging
from collections import deque
from io import BytesIO

import numpy as np
from PIL import Image, ImageOps

logger = logging.getLogger(__name__)


def _flood_fill_border(passable: np.ndarray) -> np.ndarray:
    """Returns a boolean mask of pixels in `passable` connected to the border."""
    h, w = passable.shape
    if h == 0 or w == 0:
        return np.zeros_like(passable, dtype=bool)

    visited = np.zeros((h, w), dtype=bool)
    seed = np.zeros((h, w), dtype=bool)
    seed[0, :] = passable[0, :]
    seed[-1, :] = passable[-1, :]
    seed[:, 0] = passable[:, 0]
    seed[:, -1] = passable[:, -1]
    visited |= seed

    # Iterative 4-connected expansion executed in C-speed NumPy.
    while True:
        expanded = visited.copy()
        expanded[1:, :] |= visited[:-1, :]
        expanded[:-1, :] |= visited[1:, :]
        expanded[:, 1:] |= visited[:, :-1]
        expanded[:, :-1] |= visited[:, 1:]
        expanded &= passable
        if np.array_equal(expanded, visited):
            break
        visited = expanded
    return visited


def _filter_components(mask: np.ndarray, min_ratio: float = 0.015) -> np.ndarray:
    """Keeps the largest foreground component and significant nearby details."""
    h, w = mask.shape
    if not np.any(mask):
        return mask

    # Downsample mask to keep connected-component labeling instant with pure stdlib.
    max_dim = max(h, w)
    work_scale = 1
    if max_dim > 256:
        work_scale = max(1, int(np.ceil(max_dim / 256.0)))
        work_img = Image.fromarray((mask.astype(np.uint8) * 255), mode="L").resize(
            (max(1, w // work_scale), max(1, h // work_scale)),
            resample=Image.Resampling.NEAREST,
        )
        work = np.asarray(work_img) >= 128
    else:
        work = mask.copy()

    wh, ww = work.shape
    labels = np.zeros((wh, ww), dtype=np.int32)
    sizes: dict[int, int] = {}
    cur_label = 0
    work_list = work.tolist()
    label_list = labels.tolist()

    for y in range(wh):
        row = work_list[y]
        lrow = label_list[y]
        for x in range(ww):
            if not row[x] or lrow[x] != 0:
                continue
            cur_label += 1
            q: deque[tuple[int, int]] = deque([(y, x)])
            lrow[x] = cur_label
            count = 0
            while q:
                cy, cx = q.popleft()
                count += 1
                if cy > 0 and work_list[cy - 1][cx] and label_list[cy - 1][cx] == 0:
                    label_list[cy - 1][cx] = cur_label
                    q.append((cy - 1, cx))
                if cy + 1 < wh and work_list[cy + 1][cx] and label_list[cy + 1][cx] == 0:
                    label_list[cy + 1][cx] = cur_label
                    q.append((cy + 1, cx))
                if cx > 0 and work_list[cy][cx - 1] and label_list[cy][cx - 1] == 0:
                    label_list[cy][cx - 1] = cur_label
                    q.append((cy, cx - 1))
                if cx + 1 < ww and work_list[cy][cx + 1] and label_list[cy][cx + 1] == 0:
                    label_list[cy][cx + 1] = cur_label
                    q.append((cy, cx + 1))
            sizes[cur_label] = count

    if not sizes:
        return mask

    max_size = max(sizes.values())
    keep_threshold = max(4, int(max_size * min_ratio))
    keep_labels = {lbl for lbl, sz in sizes.items() if sz >= keep_threshold}

    kept_work = np.zeros((wh, ww), dtype=bool)
    labels_arr = np.asarray(label_list, dtype=np.int32)
    for lbl in keep_labels:
        kept_work |= labels_arr == lbl

    if work_scale > 1:
        up = Image.fromarray((kept_work.astype(np.uint8) * 255), mode="L").resize(
            (w, h), resample=Image.Resampling.NEAREST
        )
        return mask & (np.asarray(up) >= 128)
    return kept_work


def _fill_interior_holes(fg_mask: np.ndarray) -> np.ndarray:
    """Fills enclosed transparent holes so white prints/logos remain opaque."""
    exterior = _flood_fill_border(~fg_mask)
    return ~exterior


def _algorithmic_segment(rgba_img: Image.Image) -> tuple[Image.Image, float]:
    """Perimeter-median MAD flood-fill background segmentation."""
    arr = np.asarray(rgba_img, dtype=np.uint8).copy()
    h, w, _ = arr.shape
    if h == 0 or w == 0:
        return rgba_img, 0.0

    # If the upload already carries a clean alpha cutout, respect it.
    border_alpha = np.concatenate(
        [arr[0, :, 3], arr[-1, :, 3], arr[:, 0, 3], arr[:, -1, 3]]
    )
    if float(np.mean(border_alpha < 128)) > 0.25:
        fg = arr[:, :, 3] >= 128
        fg = _filter_components(fg)
        fg = _fill_interior_holes(fg)
        arr[:, :, 3] = np.where(fg, 255, 0).astype(np.uint8)
        return Image.fromarray(arr, mode="RGBA"), float(np.mean(fg))

    # Downscale working RGB copy if very large so flood-fill remains snappy.
    max_dim = max(h, w)
    if max_dim > 512:
        scale = 512.0 / float(max_dim)
        sw = max(16, int(round(w * scale)))
        sh = max(16, int(round(h * scale)))
        work_rgb = np.asarray(
            rgba_img.convert("RGB").resize((sw, sh), resample=Image.Resampling.BILINEAR),
            dtype=np.float32,
        )
    else:
        sw, sh = w, h
        work_rgb = arr[:, :, :3].astype(np.float32)

    strip = max(2, min(6, min(sh, sw) // 16))
    border_pixels = np.concatenate(
        [
            work_rgb[:strip, :, :].reshape(-1, 3),
            work_rgb[-strip:, :, :].reshape(-1, 3),
            work_rgb[:, :strip, :].reshape(-1, 3),
            work_rgb[:, -strip:, :].reshape(-1, 3),
        ],
        axis=0,
    )

    bg_median = np.median(border_pixels, axis=0)
    mad = np.median(np.abs(border_pixels - bg_median), axis=0)
    max_mad = float(np.max(mad))
    dist_thresh = float(np.clip(18.0 + 4.5 * max_mad, 24.0, 58.0))

    diff_med = work_rgb - bg_median.reshape(1, 1, 3)
    dist = np.sqrt(np.sum(diff_med * diff_med, axis=2))
    passable = dist <= dist_thresh

    # Also allow gentle corner-color matching to handle uneven studio backdrops.
    c_pad = max(2, min(8, min(sh, sw) // 12))
    corners = [
        np.median(work_rgb[:c_pad, :c_pad, :].reshape(-1, 3), axis=0),
        np.median(work_rgb[:c_pad, -c_pad:, :].reshape(-1, 3), axis=0),
        np.median(work_rgb[-c_pad:, :c_pad, :].reshape(-1, 3), axis=0),
        np.median(work_rgb[-c_pad:, -c_pad:, :].reshape(-1, 3), axis=0),
    ]
    for c_med in corners:
        cd = work_rgb - c_med.reshape(1, 1, 3)
        if float(np.linalg.norm(c_med - bg_median)) <= 45.0:
            passable |= np.sqrt(np.sum(cd * cd, axis=2)) <= max(20.0, dist_thresh * 0.72)

    bg_mask = _flood_fill_border(passable)
    fg_work = ~bg_mask
    fg_work = _filter_components(fg_work, min_ratio=0.015)
    fg_work = _fill_interior_holes(fg_work)

    if (sw, sh) != (w, h):
        fg = np.asarray(
            Image.fromarray((fg_work.astype(np.uint8) * 255), mode="L").resize(
                (w, h), resample=Image.Resampling.BILINEAR
            )
        ) >= 128
    else:
        fg = fg_work

    # Guard against empty mask when background matches garment strongly.
    fg_ratio = float(np.mean(fg))
    if fg_ratio < 0.01:
        fg = np.ones((h, w), dtype=bool)
        fg_ratio = 1.0

    arr[:, :, 3] = np.where(fg, 255, 0).astype(np.uint8)
    return Image.fromarray(arr, mode="RGBA"), fg_ratio


def remove_background(
    img: Image.Image,
    use_ml_rembg: bool = False,
) -> tuple[Image.Image, str, float]:
    """Removes image background deterministically or via optional rembg hook.

    Returns:
        (rgba_image, method_name, foreground_ratio)
    """
    normalized = ImageOps.exif_transpose(img).convert("RGBA")

    if use_ml_rembg:
        try:
            import rembg  # type: ignore[import-not-found]

            buf = BytesIO()
            normalized.save(buf, format="PNG")
            out_bytes = rembg.remove(buf.getvalue())
            out_img = Image.open(BytesIO(out_bytes)).convert("RGBA")
            arr = np.asarray(out_img, dtype=np.uint8)
            fg_ratio = float(np.mean(arr[:, :, 3] >= 128))
            if fg_ratio >= 0.01:
                return out_img, "rembg", fg_ratio
            logger.warning("rembg produced an empty mask; falling back to algorithmic segmentation.")
        except Exception as exc:
            logger.warning("rembg unavailable or failed (%s); falling back to algorithmic segmentation.", exc)

    out_rgba, fg_ratio = _algorithmic_segment(normalized)
    return out_rgba, "algorithmic", fg_ratio
