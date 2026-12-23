"""Mesh generation, C↔Python contract parity, and strict GLB binary tests."""

from __future__ import annotations

import json
import struct

import numpy as np
import pytest

from prototype.garment_engine import c_core_bridge, py_core_adapter
from prototype.garment_engine.contracts import GarmentCategory
from prototype.garment_engine.glb_writer import export_scene_glb, export_single_glb

_GLB_MAGIC = 0x46546C67
_CHUNK_JSON = 0x4E4F534A
_CHUNK_BIN = 0x004E4942


def _make_asymmetric_pair(size: int = 16) -> tuple[np.ndarray, np.ndarray]:
    """Builds asymmetric front & back RGBA grids so horizontal mirroring is exercised."""
    front = np.zeros((size, size, 4), dtype=np.uint8)
    back = np.zeros((size, size, 4), dtype=np.uint8)

    # Main body block
    front[2 : size - 2, 3 : size - 3] = (40, 100, 200, 255)
    back[2 : size - 2, 3 : size - 3] = (180, 65, 55, 255)

    # Asymmetric sleeve/tab on front left (x = 1..3) and back right (x = size-3..size-1)
    # After back mirroring (bx = W - 1 - x), these align in world space!
    front[3:7, 1:3] = (240, 220, 60, 255)
    back[3:7, size - 3 : size - 1] = (60, 220, 160, 255)

    # Asymmetric pixel only on front right to verify one-sided fallback fill
    front[8:11, size - 3 : size - 1] = (255, 255, 255, 255)
    return np.ascontiguousarray(front), np.ascontiguousarray(back)


def _validate_glb(glb_bytes: bytes, expected_nodes: set[str]) -> dict:
    assert len(glb_bytes) >= 20
    magic, version, total_len = struct.unpack_from("<III", glb_bytes, 0)
    assert magic == _GLB_MAGIC
    assert version == 2
    assert total_len == len(glb_bytes)

    offset = 12
    assert offset % 4 == 0
    json_len, json_type = struct.unpack_from("<II", glb_bytes, offset)
    assert json_type == _CHUNK_JSON
    assert json_len % 4 == 0
    offset += 8
    json_raw = glb_bytes[offset : offset + json_len]
    offset += json_len
    doc = json.loads(json_raw.decode("utf-8"))

    assert offset < total_len
    bin_len, bin_type = struct.unpack_from("<II", glb_bytes, offset)
    assert bin_type == _CHUNK_BIN
    assert bin_len % 4 == 0
    offset += 8
    bin_chunk = glb_bytes[offset : offset + bin_len]
    offset += bin_len
    assert offset == total_len

    node_names = {n["name"] for n in doc["nodes"]}
    assert node_names == expected_nodes

    buffer_views = doc["bufferViews"]
    accessors = doc["accessors"]

    for mesh in doc["meshes"]:
        for prim in mesh["primitives"]:
            attrs = prim["attributes"]
            pos_acc = accessors[attrs["POSITION"]]
            nrm_acc = accessors[attrs["NORMAL"]]
            idx_acc = accessors[prim["indices"]]

            assert pos_acc["count"] > 0
            assert idx_acc["count"] > 0
            assert idx_acc["count"] % 3 == 0

            # Check finite min/max bounds
            for v in pos_acc["min"] + pos_acc["max"]:
                assert np.isfinite(v)

            pos_bv = buffer_views[pos_acc["bufferView"]]
            pos = np.frombuffer(
                bin_chunk,
                dtype=np.float32,
                count=pos_acc["count"] * 3,
                offset=pos_bv["byteOffset"],
            ).reshape(-1, 3)
            assert np.all(np.isfinite(pos))
            np.testing.assert_allclose(pos.min(axis=0), pos_acc["min"], atol=1e-6)
            np.testing.assert_allclose(pos.max(axis=0), pos_acc["max"], atol=1e-6)

            # Check unit-length normals
            nrm_bv = buffer_views[nrm_acc["bufferView"]]
            nrm = np.frombuffer(
                bin_chunk,
                dtype=np.float32,
                count=nrm_acc["count"] * 3,
                offset=nrm_bv["byteOffset"],
            ).reshape(-1, 3)
            lengths = np.linalg.norm(nrm, axis=1)
            np.testing.assert_allclose(lengths, np.ones_like(lengths), atol=1e-5)

            # Check valid index ranges
            idx_bv = buffer_views[idx_acc["bufferView"]]
            idx = np.frombuffer(
                bin_chunk,
                dtype=np.uint32,
                count=idx_acc["count"],
                offset=idx_bv["byteOffset"],
            )
            assert int(idx.min()) >= 0
            assert int(idx.max()) < pos_acc["count"]

    return doc


@pytest.mark.parametrize(
    "category",
    [GarmentCategory.TSHIRT, GarmentCategory.HOODIE, GarmentCategory.PANTS],
)
def test_py_adapter_and_glb_contract(category: GarmentCategory) -> None:
    front, back = _make_asymmetric_pair(16)
    garment = py_core_adapter.build_garment_mesh(front, back, category=category, voxel_depth=0.022)
    mannequin = py_core_adapter.build_mannequin_mesh()

    assert garment.vertex_count > 0
    assert garment.triangle_count > 0
    assert mannequin.vertex_count > 0
    assert mannequin.triangle_count > 0

    scene_glb = export_scene_glb(mannequin, garment)
    _validate_glb(scene_glb, {"Mannequin", "Garment"})

    garment_glb = export_single_glb(garment, name="Garment")
    _validate_glb(garment_glb, {"Garment"})


@pytest.mark.parametrize(
    "category",
    [GarmentCategory.TSHIRT, GarmentCategory.HOODIE, GarmentCategory.PANTS],
)
def test_c_and_python_garment_parity(category: GarmentCategory) -> None:
    if not c_core_bridge.is_available():
        pytest.skip("core-c shared library is not compiled in build/")

    front, back = _make_asymmetric_pair(16)
    c_mesh = c_core_bridge.build_garment_mesh(front, back, category=category, voxel_depth=0.022)
    p_mesh = py_core_adapter.build_garment_mesh(front, back, category=category, voxel_depth=0.022)

    assert c_mesh.vertex_count == p_mesh.vertex_count
    assert c_mesh.index_count == p_mesh.index_count
    np.testing.assert_allclose(c_mesh.positions, p_mesh.positions, atol=1e-5, rtol=0.0)
    np.testing.assert_allclose(c_mesh.normals, p_mesh.normals, atol=1e-5, rtol=0.0)
    np.testing.assert_array_equal(c_mesh.colors, p_mesh.colors)
    np.testing.assert_array_equal(c_mesh.indices, p_mesh.indices)


def test_c_and_python_mannequin_parity() -> None:
    if not c_core_bridge.is_available():
        pytest.skip("core-c shared library is not compiled in build/")

    c_mesh = c_core_bridge.build_mannequin_mesh()
    p_mesh = py_core_adapter.build_mannequin_mesh()

    assert c_mesh.vertex_count == p_mesh.vertex_count
    assert c_mesh.index_count == p_mesh.index_count
    np.testing.assert_allclose(c_mesh.positions, p_mesh.positions, atol=1e-5, rtol=0.0)
    np.testing.assert_allclose(c_mesh.normals, p_mesh.normals, atol=1e-5, rtol=0.0)
    np.testing.assert_array_equal(c_mesh.colors, p_mesh.colors)
    np.testing.assert_array_equal(c_mesh.indices, p_mesh.indices)
