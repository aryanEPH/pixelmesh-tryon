"""End-to-end garment try-on pipeline orchestration."""

from __future__ import annotations

import time
from io import BytesIO
from pathlib import Path
from typing import Any, BinaryIO, Optional, Union

import numpy as np
from PIL import Image

from . import c_core_bridge, py_core_adapter
from .contracts import (
    ALPHA_THRESHOLD,
    ANCHOR_BOXES,
    DEFAULT_RESOLUTION,
    MAX_RESOLUTION,
    MIN_RESOLUTION,
    GarmentCategory,
    PipelineResult,
    parse_category,
)
from .glb_writer import export_scene_glb, export_single_glb
from .quantize import grid_to_preview_data_uri, preprocess_to_grid
from .segmentation import remove_background

ImageInput = Union[Image.Image, bytes, bytearray, str, Path, BinaryIO]


def _load_pil_image(source: ImageInput) -> Image.Image:
    if isinstance(source, Image.Image):
        return source
    if isinstance(source, (bytes, bytearray)):
        return Image.open(BytesIO(bytes(source)))
    if isinstance(source, (str, Path)):
        return Image.open(Path(source))
    # File-like object
    pos = source.tell() if hasattr(source, "tell") and hasattr(source, "seek") else None
    try:
        return Image.open(source)
    finally:
        if pos is not None:
            try:
                source.seek(pos)
            except Exception:
                pass


def get_active_backend_info() -> dict[str, Any]:
    """Reports whether the compiled pure C99 core or Python parity adapter is active."""
    if c_core_bridge.is_available():
        return {
            "backend": "core-c",
            "available": True,
            "lib_path": c_core_bridge.get_lib_path(),
            "version": c_core_bridge.get_version(),
        }
    return {
        "backend": "py_core_adapter",
        "available": False,
        "lib_path": None,
        "version": "0.1.0-py",
    }


def _select_backend(force_backend: Optional[str]) -> tuple[str, Any]:
    if force_backend == "py_core_adapter":
        return "py_core_adapter", py_core_adapter
    if force_backend == "core-c":
        if not c_core_bridge.is_available():
            raise RuntimeError("Requested backend 'core-c' is not built or could not be loaded.")
        return "core-c", c_core_bridge
    if c_core_bridge.is_available():
        return "core-c", c_core_bridge
    return "py_core_adapter", py_core_adapter


def run_pipeline(
    front_input: ImageInput,
    back_input: ImageInput,
    category: GarmentCategory | str = GarmentCategory.TSHIRT,
    resolution: int = DEFAULT_RESOLUTION,
    voxel_depth: float = 0.024,
    quantize_colors: int = 0,
    use_ml_rembg: bool = False,
    force_backend: Optional[str] = None,
    alpha_threshold: int = ALPHA_THRESHOLD,
) -> PipelineResult:
    """Runs segmentation -> grid quantization -> mesh generation -> GLB export."""
    t_start = time.perf_counter()
    cat = parse_category(category)
    res = max(MIN_RESOLUTION, min(MAX_RESOLUTION, int(resolution)))
    depth = max(0.004, min(0.080, float(voxel_depth)))
    q_colors = max(0, min(64, int(quantize_colors)))

    front_raw = _load_pil_image(front_input)
    back_raw = _load_pil_image(back_input)

    t_seg0 = time.perf_counter()
    front_rgba, f_method, f_fg_ratio = remove_background(front_raw, use_ml_rembg=use_ml_rembg)
    back_rgba, b_method, b_fg_ratio = remove_background(back_raw, use_ml_rembg=use_ml_rembg)
    seg_method = "rembg" if (f_method == "rembg" and b_method == "rembg") else "algorithmic"
    t_seg1 = time.perf_counter()

    t_q0 = time.perf_counter()
    anchor = ANCHOR_BOXES[cat]
    target_aspect = (anchor.max_x - anchor.min_x) / max(anchor.max_y - anchor.min_y, 1e-6)
    front_grid = preprocess_to_grid(
        front_rgba,
        resolution=res,
        quantize_colors=q_colors,
        alpha_threshold=alpha_threshold,
        target_aspect=target_aspect,
    )
    back_grid = preprocess_to_grid(
        back_rgba,
        resolution=res,
        quantize_colors=q_colors,
        alpha_threshold=alpha_threshold,
        target_aspect=target_aspect,
    )
    t_q1 = time.perf_counter()

    backend_name, backend_mod = _select_backend(force_backend)

    t_mesh0 = time.perf_counter()
    garment_mesh = backend_mod.build_garment_mesh(
        front_grid,
        back_grid,
        category=cat,
        voxel_depth=depth,
        alpha_threshold=alpha_threshold,
    )
    mannequin_mesh = backend_mod.build_mannequin_mesh()
    t_mesh1 = time.perf_counter()

    t_glb0 = time.perf_counter()
    scene_glb = export_scene_glb(mannequin_mesh, garment_mesh)
    garment_glb = export_single_glb(garment_mesh, name="Garment")
    t_glb1 = time.perf_counter()

    preview_scale = max(4, min(10, 256 // res))
    front_preview = grid_to_preview_data_uri(front_grid, scale=preview_scale)
    back_preview = grid_to_preview_data_uri(back_grid, scale=preview_scale)

    active_cells = int(
        np.sum(
            (front_grid[:, :, 3] >= alpha_threshold)
            | (back_grid[:, ::-1, 3] >= alpha_threshold)
        )
    )
    t_end = time.perf_counter()

    stats: dict[str, Any] = {
        "category": cat.value,
        "resolution": res,
        "voxel_depth": depth,
        "quantize_colors": q_colors,
        "active_cells": active_cells,
        "vertex_count": garment_mesh.vertex_count,
        "triangle_count": garment_mesh.triangle_count,
        "mannequin_vertices": mannequin_mesh.vertex_count,
        "mannequin_triangles": mannequin_mesh.triangle_count,
        "scene_glb_bytes": len(scene_glb),
        "garment_glb_bytes": len(garment_glb),
        "front_fg_ratio": round(f_fg_ratio, 4),
        "back_fg_ratio": round(b_fg_ratio, 4),
        "backend_version": backend_mod.get_version() if backend_name == "core-c" else "0.1.0-py",
        "timings_ms": {
            "segmentation": round((t_seg1 - t_seg0) * 1000.0, 2),
            "quantize": round((t_q1 - t_q0) * 1000.0, 2),
            "meshing": round((t_mesh1 - t_mesh0) * 1000.0, 2),
            "glb_export": round((t_glb1 - t_glb0) * 1000.0, 2),
            "total": round((t_end - t_start) * 1000.0, 2),
        },
    }

    return PipelineResult(
        scene_glb=scene_glb,
        garment_glb=garment_glb,
        engine_backend=backend_name,
        segmentation_method=seg_method,
        front_preview_uri=front_preview,
        back_preview_uri=back_preview,
        stats=stats,
    )
