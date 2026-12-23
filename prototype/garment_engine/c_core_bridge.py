"""ctypes bridge to the pure C99 garment_core shared library."""

from __future__ import annotations

import ctypes
import os
from pathlib import Path
from typing import Optional

import numpy as np

from .contracts import (
    ALPHA_THRESHOLD,
    CATEGORY_ID,
    AnchorBox,
    GarmentCategory,
    MeshBuffers,
    parse_category,
)

# Status codes mirroring GcStatus in core-c/include/garment_core.h
_GC_OK = 0
_GC_ERR_NULL = 1
_GC_ERR_DIM = 2
_GC_ERR_CATEGORY = 3
_GC_ERR_MISMATCH = 4
_GC_ERR_OOM = 5

_STATUS_NAMES = {
    _GC_OK: "GC_OK",
    _GC_ERR_NULL: "GC_ERR_NULL",
    _GC_ERR_DIM: "GC_ERR_DIM",
    _GC_ERR_CATEGORY: "GC_ERR_CATEGORY",
    _GC_ERR_MISMATCH: "GC_ERR_MISMATCH",
    _GC_ERR_OOM: "GC_ERR_OOM",
}


class _GcAnchorBox(ctypes.Structure):
    _fields_ = [
        ("min_x", ctypes.c_float),
        ("max_x", ctypes.c_float),
        ("min_y", ctypes.c_float),
        ("max_y", ctypes.c_float),
        ("min_z", ctypes.c_float),
        ("max_z", ctypes.c_float),
        ("shell_offset", ctypes.c_float),
    ]


class _GcConfig(ctypes.Structure):
    _fields_ = [
        ("category", ctypes.c_int32),
        ("voxel_depth", ctypes.c_float),
        ("alpha_threshold", ctypes.c_uint8),
        ("_pad", ctypes.c_uint8 * 3),
    ]


class _GcGrid(ctypes.Structure):
    _fields_ = [
        ("width", ctypes.c_uint32),
        ("height", ctypes.c_uint32),
        ("rgba", ctypes.POINTER(ctypes.c_uint8)),
    ]


class _GcMesh(ctypes.Structure):
    _fields_ = [
        ("positions", ctypes.POINTER(ctypes.c_float)),
        ("normals", ctypes.POINTER(ctypes.c_float)),
        ("colors", ctypes.POINTER(ctypes.c_uint8)),
        ("indices", ctypes.POINTER(ctypes.c_uint32)),
        ("vertex_count", ctypes.c_uint32),
        ("index_count", ctypes.c_uint32),
    ]


_cached_lib: Optional[ctypes.CDLL] = None
_cached_path: Optional[Path] = None
_load_attempted = False


def _candidate_paths() -> list[Path]:
    env_override = os.environ.get("GARMENT_CORE_LIB", "").strip()
    candidates: list[Path] = []
    if env_override:
        candidates.append(Path(env_override))

    repo_root = Path(__file__).resolve().parents[2]
    names = ("garment_core.dll", "libgarment_core.so", "libgarment_core.dylib")
    dirs = (
        repo_root / "build",
        repo_root / "build" / "Release",
        repo_root / "build" / "Debug",
        repo_root / "core-c" / "build",
        repo_root / "core-c" / "build" / "Release",
        repo_root / "core-c" / "build" / "Debug",
    )
    for d in dirs:
        for name in names:
            candidates.append(d / name)
    return candidates


def _configure_signatures(lib: ctypes.CDLL) -> None:
    lib.gc_version.argtypes = []
    lib.gc_version.restype = ctypes.c_char_p

    lib.gc_get_anchors.argtypes = [ctypes.c_int32, ctypes.POINTER(_GcAnchorBox)]
    lib.gc_get_anchors.restype = ctypes.c_int32

    lib.gc_build_garment_mesh.argtypes = [
        ctypes.POINTER(_GcGrid),
        ctypes.POINTER(_GcGrid),
        ctypes.POINTER(_GcConfig),
        ctypes.POINTER(_GcMesh),
    ]
    lib.gc_build_garment_mesh.restype = ctypes.c_int32

    lib.gc_build_mannequin_mesh.argtypes = [ctypes.POINTER(_GcMesh)]
    lib.gc_build_mannequin_mesh.restype = ctypes.c_int32

    lib.gc_mesh_free.argtypes = [ctypes.POINTER(_GcMesh)]
    lib.gc_mesh_free.restype = None


def _ensure_loaded() -> Optional[ctypes.CDLL]:
    global _cached_lib, _cached_path, _load_attempted
    if _load_attempted:
        return _cached_lib
    _load_attempted = True

    for path in _candidate_paths():
        if not path.is_file():
            continue
        try:
            lib = ctypes.CDLL(str(path))
            _configure_signatures(lib)
            _cached_lib = lib
            _cached_path = path.resolve()
            return _cached_lib
        except OSError:
            continue
    return None


def _raise_for_status(status: int, action: str) -> None:
    if status == _GC_OK:
        return
    name = _STATUS_NAMES.get(status, f"UNKNOWN({status})")
    if status == _GC_ERR_OOM:
        raise MemoryError(f"{action} failed with {name}")
    if status in (_GC_ERR_NULL, _GC_ERR_DIM, _GC_ERR_CATEGORY, _GC_ERR_MISMATCH):
        raise ValueError(f"{action} failed with {name}")
    raise RuntimeError(f"{action} failed with {name}")


def _copy_and_free_mesh(lib: ctypes.CDLL, mesh: _GcMesh) -> MeshBuffers:
    try:
        v_count = int(mesh.vertex_count)
        i_count = int(mesh.index_count)
        if v_count == 0 or i_count == 0:
            return MeshBuffers(
                positions=np.zeros((0, 3), dtype=np.float32),
                normals=np.zeros((0, 3), dtype=np.float32),
                colors=np.zeros((0, 4), dtype=np.uint8),
                indices=np.zeros((0,), dtype=np.uint32),
            )
        positions = np.ctypeslib.as_array(mesh.positions, shape=(v_count, 3)).copy()
        normals = np.ctypeslib.as_array(mesh.normals, shape=(v_count, 3)).copy()
        colors = np.ctypeslib.as_array(mesh.colors, shape=(v_count, 4)).copy()
        indices = np.ctypeslib.as_array(mesh.indices, shape=(i_count,)).copy()
        return MeshBuffers(
            positions=np.ascontiguousarray(positions, dtype=np.float32),
            normals=np.ascontiguousarray(normals, dtype=np.float32),
            colors=np.ascontiguousarray(colors, dtype=np.uint8),
            indices=np.ascontiguousarray(indices, dtype=np.uint32),
        )
    finally:
        lib.gc_mesh_free(ctypes.byref(mesh))


def is_available() -> bool:
    return _ensure_loaded() is not None


def get_lib_path() -> Optional[str]:
    _ensure_loaded()
    return str(_cached_path) if _cached_path is not None else None


def get_version() -> str:
    lib = _ensure_loaded()
    if lib is None:
        raise RuntimeError("garment_core shared library is not loaded")
    raw = lib.gc_version()
    return raw.decode("utf-8") if raw else ""


def get_anchors(category: GarmentCategory | str) -> AnchorBox:
    lib = _ensure_loaded()
    if lib is None:
        raise RuntimeError("garment_core shared library is not loaded")
    cat = parse_category(category)
    box = _GcAnchorBox()
    st = int(lib.gc_get_anchors(CATEGORY_ID[cat], ctypes.byref(box)))
    _raise_for_status(st, "gc_get_anchors")
    return AnchorBox(
        min_x=float(box.min_x),
        max_x=float(box.max_x),
        min_y=float(box.min_y),
        max_y=float(box.max_y),
        min_z=float(box.min_z),
        max_z=float(box.max_z),
        shell_offset=float(box.shell_offset),
    )


def build_garment_mesh(
    front_grid: np.ndarray,
    back_grid: np.ndarray,
    category: GarmentCategory | str,
    voxel_depth: float = 0.024,
    alpha_threshold: int = ALPHA_THRESHOLD,
) -> MeshBuffers:
    lib = _ensure_loaded()
    if lib is None:
        raise RuntimeError("garment_core shared library is not loaded")

    cat = parse_category(category)
    front = np.ascontiguousarray(front_grid, dtype=np.uint8)
    back = np.ascontiguousarray(back_grid, dtype=np.uint8)
    if front.ndim != 3 or front.shape[2] != 4 or back.ndim != 3 or back.shape[2] != 4:
        raise ValueError("front_grid and back_grid must have shape (H, W, 4)")

    fh, fw, _ = front.shape
    bh, bw, _ = back.shape
    gf = _GcGrid(width=fw, height=fh, rgba=front.ctypes.data_as(ctypes.POINTER(ctypes.c_uint8)))
    gb = _GcGrid(width=bw, height=bh, rgba=back.ctypes.data_as(ctypes.POINTER(ctypes.c_uint8)))
    cfg = _GcConfig(
        category=CATEGORY_ID[cat],
        voxel_depth=float(voxel_depth),
        alpha_threshold=max(0, min(255, int(alpha_threshold))),
    )
    mesh = _GcMesh()
    try:
        st = int(lib.gc_build_garment_mesh(
            ctypes.byref(gf),
            ctypes.byref(gb),
            ctypes.byref(cfg),
            ctypes.byref(mesh),
        ))
        _raise_for_status(st, "gc_build_garment_mesh")
        return _copy_and_free_mesh(lib, mesh)
    except Exception:
        lib.gc_mesh_free(ctypes.byref(mesh))
        raise


def build_mannequin_mesh() -> MeshBuffers:
    lib = _ensure_loaded()
    if lib is None:
        raise RuntimeError("garment_core shared library is not loaded")
    mesh = _GcMesh()
    try:
        st = int(lib.gc_build_mannequin_mesh(ctypes.byref(mesh)))
        _raise_for_status(st, "gc_build_mannequin_mesh")
        return _copy_and_free_mesh(lib, mesh)
    except Exception:
        lib.gc_mesh_free(ctypes.byref(mesh))
        raise
