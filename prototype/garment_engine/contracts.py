"""Shared data contracts and spatial anchor definitions."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any

import numpy as np

DEFAULT_RESOLUTION = 32
MIN_RESOLUTION = 8
MAX_RESOLUTION = 64
ALPHA_THRESHOLD = 128


class GarmentCategory(str, Enum):
    TSHIRT = "t-shirt"
    HOODIE = "hoodie"
    PANTS = "pants"


CATEGORY_ID: dict[GarmentCategory, int] = {
    GarmentCategory.TSHIRT: 0,
    GarmentCategory.HOODIE: 1,
    GarmentCategory.PANTS: 2,
}


def parse_category(value: GarmentCategory | str) -> GarmentCategory:
    """Normalizes category strings or enum instances to GarmentCategory."""
    if isinstance(value, GarmentCategory):
        return value
    norm = str(value).strip().lower().replace("_", "-")
    aliases = {
        "tshirt": GarmentCategory.TSHIRT,
        "tee": GarmentCategory.TSHIRT,
        "shirt": GarmentCategory.TSHIRT,
        "t-shirt": GarmentCategory.TSHIRT,
        "hoodie": GarmentCategory.HOODIE,
        "pants": GarmentCategory.PANTS,
        "trousers": GarmentCategory.PANTS,
    }
    if norm not in aliases:
        raise ValueError(
            f"Unsupported garment category {value!r}; expected one of: t-shirt, hoodie, pants"
        )
    return aliases[norm]


@dataclass(frozen=True)
class AnchorBox:
    min_x: float
    max_x: float
    min_y: float
    max_y: float
    min_z: float
    max_z: float
    shell_offset: float


# glTF 2.0 right-handed coordinate space (+Y up, +Z front, -Z back), meters.
# Matches core-c/src/garment_core.c exactly.
ANCHOR_BOXES: dict[GarmentCategory, AnchorBox] = {
    GarmentCategory.TSHIRT: AnchorBox(
        min_x=-0.46,
        max_x=0.46,
        min_y=1.00,
        max_y=1.44,
        min_z=-0.105,
        max_z=0.105,
        shell_offset=0.024,
    ),
    GarmentCategory.HOODIE: AnchorBox(
        min_x=-0.46,
        max_x=0.46,
        min_y=1.00,
        max_y=1.78,
        min_z=-0.135,
        max_z=0.135,
        shell_offset=0.024,
    ),
    GarmentCategory.PANTS: AnchorBox(
        min_x=-0.17,
        max_x=0.17,
        min_y=0.06,
        max_y=1.02,
        min_z=-0.105,
        max_z=0.105,
        shell_offset=0.020,
    ),
}


@dataclass
class MeshBuffers:
    """Indexed flat-shaded triangle mesh buffers."""

    positions: np.ndarray  # (V, 3) float32
    normals: np.ndarray    # (V, 3) float32
    colors: np.ndarray     # (V, 4) uint8 sRGB RGBA
    indices: np.ndarray    # (I,) uint32

    @property
    def vertex_count(self) -> int:
        return int(self.positions.shape[0])

    @property
    def index_count(self) -> int:
        return int(self.indices.shape[0])

    @property
    def triangle_count(self) -> int:
        return int(self.indices.shape[0] // 3)


@dataclass
class PipelineResult:
    scene_glb: bytes
    garment_glb: bytes
    engine_backend: str
    segmentation_method: str
    front_preview_uri: str
    back_preview_uri: str
    stats: dict[str, Any] = field(default_factory=dict)
