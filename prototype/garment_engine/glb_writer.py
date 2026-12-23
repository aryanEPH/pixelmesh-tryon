"""Zero-dependency glTF 2.0 binary (.glb) serializer."""

from __future__ import annotations

import json
import struct
from typing import Any

import numpy as np

from .contracts import MeshBuffers

_GLB_MAGIC = 0x46546C67  # b"glTF"
_GLB_VERSION = 2
_CHUNK_JSON = 0x4E4F534A  # b"JSON"
_CHUNK_BIN = 0x004E4942   # b"BIN\x00"

_COMPONENT_FLOAT = 5126
_COMPONENT_UNSIGNED_INT = 5125
_TARGET_ARRAY_BUFFER = 34962
_TARGET_ELEMENT_ARRAY_BUFFER = 34963


def _srgb_to_linear_rgb(colors_u8: np.ndarray) -> np.ndarray:
    """Converts sRGB uint8 RGB/RGBA array to linear float32 RGB per glTF 2.0."""
    srgb = np.ascontiguousarray(colors_u8[:, :3], dtype=np.float32) / np.float32(255.0)
    low = srgb / np.float32(12.92)
    high = np.power((srgb + np.float32(0.055)) / np.float32(1.055), np.float32(2.4))
    linear = np.where(srgb <= np.float32(0.04045), low, high)
    return np.ascontiguousarray(linear, dtype=np.float32)


def _pad4(data: bytes, fill: bytes) -> bytes:
    rem = len(data) % 4
    if rem == 0:
        return data
    return data + fill * (4 - rem)


class _GlbBuilder:
    def __init__(self) -> None:
        self._bin = bytearray()
        self.buffer_views: list[dict[str, Any]] = []
        self.accessors: list[dict[str, Any]] = []
        self.materials: list[dict[str, Any]] = []
        self.meshes: list[dict[str, Any]] = []
        self.nodes: list[dict[str, Any]] = []

    def _append_bytes(self, raw: bytes, target: int) -> int:
        # Ensure 4-byte alignment before appending each accessor buffer view.
        pad = (-len(self._bin)) % 4
        if pad:
            self._bin.extend(b"\x00" * pad)
        offset = len(self._bin)
        self._bin.extend(raw)
        bv_idx = len(self.buffer_views)
        self.buffer_views.append(
            {
                "buffer": 0,
                "byteOffset": offset,
                "byteLength": len(raw),
                "target": target,
            }
        )
        return bv_idx

    def add_mesh_node(
        self,
        name: str,
        mesh: MeshBuffers,
        roughness: float,
    ) -> None:
        mat_idx = len(self.materials)
        self.materials.append(
            {
                "name": f"{name}Material",
                "doubleSided": False,
                "pbrMetallicRoughness": {
                    "baseColorFactor": [1.0, 1.0, 1.0, 1.0],
                    "metallicFactor": 0.0,
                    "roughnessFactor": float(roughness),
                },
            }
        )

        if mesh.vertex_count == 0 or mesh.index_count == 0:
            self.nodes.append({"name": name})
            return

        positions = np.ascontiguousarray(mesh.positions, dtype=np.float32)
        normals = np.ascontiguousarray(mesh.normals, dtype=np.float32)
        colors_lin = _srgb_to_linear_rgb(mesh.colors)
        indices = np.ascontiguousarray(mesh.indices, dtype=np.uint32)

        bv_pos = self._append_bytes(positions.tobytes(), _TARGET_ARRAY_BUFFER)
        bv_nrm = self._append_bytes(normals.tobytes(), _TARGET_ARRAY_BUFFER)
        bv_col = self._append_bytes(colors_lin.tobytes(), _TARGET_ARRAY_BUFFER)
        bv_idx = self._append_bytes(indices.tobytes(), _TARGET_ELEMENT_ARRAY_BUFFER)

        acc_pos = len(self.accessors)
        self.accessors.append(
            {
                "bufferView": bv_pos,
                "componentType": _COMPONENT_FLOAT,
                "count": int(positions.shape[0]),
                "type": "VEC3",
                "min": [float(v) for v in positions.min(axis=0)],
                "max": [float(v) for v in positions.max(axis=0)],
            }
        )
        acc_nrm = len(self.accessors)
        self.accessors.append(
            {
                "bufferView": bv_nrm,
                "componentType": _COMPONENT_FLOAT,
                "count": int(normals.shape[0]),
                "type": "VEC3",
            }
        )
        acc_col = len(self.accessors)
        self.accessors.append(
            {
                "bufferView": bv_col,
                "componentType": _COMPONENT_FLOAT,
                "count": int(colors_lin.shape[0]),
                "type": "VEC3",
            }
        )
        acc_idx = len(self.accessors)
        self.accessors.append(
            {
                "bufferView": bv_idx,
                "componentType": _COMPONENT_UNSIGNED_INT,
                "count": int(indices.shape[0]),
                "type": "SCALAR",
                "min": [int(indices.min())],
                "max": [int(indices.max())],
            }
        )

        mesh_idx = len(self.meshes)
        self.meshes.append(
            {
                "name": name,
                "primitives": [
                    {
                        "attributes": {
                            "POSITION": acc_pos,
                            "NORMAL": acc_nrm,
                            "COLOR_0": acc_col,
                        },
                        "indices": acc_idx,
                        "material": mat_idx,
                        "mode": 4,  # TRIANGLES
                    }
                ],
            }
        )
        self.nodes.append({"name": name, "mesh": mesh_idx})

    def build_bytes(self) -> bytes:
        bin_padded = _pad4(bytes(self._bin), b"\x00")
        gltf: dict[str, Any] = {
            "asset": {
                "version": "2.0",
                "generator": "garment_engine.glb_writer",
            },
            "scene": 0,
            "scenes": [
                {
                    "name": "GarmentTryOnScene",
                    "nodes": list(range(len(self.nodes))),
                }
            ],
            "nodes": self.nodes,
        }
        if self.meshes:
            gltf["meshes"] = self.meshes
        if self.materials:
            gltf["materials"] = self.materials
        if self.accessors:
            gltf["accessors"] = self.accessors
        if self.buffer_views:
            gltf["bufferViews"] = self.buffer_views
        if bin_padded:
            gltf["buffers"] = [{"byteLength": len(bin_padded)}]

        json_raw = json.dumps(gltf, separators=(",", ":"), ensure_ascii=True).encode("utf-8")
        json_padded = _pad4(json_raw, b" ")

        chunks = struct.pack("<II", len(json_padded), _CHUNK_JSON) + json_padded
        if bin_padded:
            chunks += struct.pack("<II", len(bin_padded), _CHUNK_BIN) + bin_padded

        total_length = 12 + len(chunks)
        header = struct.pack("<III", _GLB_MAGIC, _GLB_VERSION, total_length)
        return header + chunks


def export_scene_glb(mannequin_mesh: MeshBuffers, garment_mesh: MeshBuffers) -> bytes:
    """Exports the try-on scene containing named Mannequin and Garment nodes."""
    builder = _GlbBuilder()
    builder.add_mesh_node("Mannequin", mannequin_mesh, roughness=0.85)
    builder.add_mesh_node("Garment", garment_mesh, roughness=0.78)
    return builder.build_bytes()


def export_single_glb(mesh: MeshBuffers, name: str = "Garment") -> bytes:
    """Exports a single named mesh node as a standalone glTF 2.0 binary."""
    roughness = 0.85 if name.lower() == "mannequin" else 0.78
    builder = _GlbBuilder()
    builder.add_mesh_node(name, mesh, roughness=roughness)
    return builder.build_bytes()
