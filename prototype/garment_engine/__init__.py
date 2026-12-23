"""Two-photo pixel-mesh 3D garment try-on engine."""

from .contracts import (
    ALPHA_THRESHOLD,
    ANCHOR_BOXES,
    CATEGORY_ID,
    DEFAULT_RESOLUTION,
    MAX_RESOLUTION,
    MIN_RESOLUTION,
    AnchorBox,
    GarmentCategory,
    MeshBuffers,
    PipelineResult,
    parse_category,
)
from .pipeline import get_active_backend_info, run_pipeline

__all__ = [
    "ALPHA_THRESHOLD",
    "ANCHOR_BOXES",
    "CATEGORY_ID",
    "DEFAULT_RESOLUTION",
    "MAX_RESOLUTION",
    "MIN_RESOLUTION",
    "AnchorBox",
    "GarmentCategory",
    "MeshBuffers",
    "PipelineResult",
    "get_active_backend_info",
    "parse_category",
    "run_pipeline",
]
