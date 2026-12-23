"""FastAPI local server for the PixelMesh Try-On prototype."""

from __future__ import annotations

import threading
import uuid
from collections import OrderedDict
from contextlib import asynccontextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import AsyncIterator, Optional

from fastapi import FastAPI, File, Form, HTTPException, Request, Response, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from PIL import UnidentifiedImageError

from prototype.garment_engine.contracts import parse_category
from prototype.garment_engine.pipeline import get_active_backend_info, run_pipeline
from prototype.garment_engine.sample_assets import ensure_sample_assets, get_sample_pair_bytes

_MAX_CACHE_JOBS = 20
_CATEGORIES: list[dict[str, str]] = [
    {"id": "t-shirt", "label": "T-Shirt"},
    {"id": "hoodie", "label": "Hoodie"},
    {"id": "pants", "label": "Pants"},
]
_VALID_CATEGORIES = {item["id"] for item in _CATEGORIES}
_WEB_DIR = Path(__file__).resolve().parents[1] / "web"


@dataclass(frozen=True)
class _CachedJob:
    category: str
    scene_glb: bytes
    garment_glb: bytes


class _JobCache:
    """Thread-safe bounded LRU cache storing recent GLB binary pairs."""

    def __init__(self, max_items: int = _MAX_CACHE_JOBS) -> None:
        self._max_items = max_items
        self._lock = threading.Lock()
        self._entries: OrderedDict[str, _CachedJob] = OrderedDict()

    def put(self, job_id: str, category: str, scene_glb: bytes, garment_glb: bytes) -> None:
        with self._lock:
            self._entries[job_id] = _CachedJob(
                category=category,
                scene_glb=scene_glb,
                garment_glb=garment_glb,
            )
            self._entries.move_to_end(job_id)
            while len(self._entries) > self._max_items:
                self._entries.popitem(last=False)

    def get(self, job_id: str) -> Optional[_CachedJob]:
        with self._lock:
            entry = self._entries.get(job_id)
            if entry is not None:
                self._entries.move_to_end(job_id)
            return entry


_job_cache = _JobCache(_MAX_CACHE_JOBS)
_sample_paths: dict[str, tuple[Path, Path]] = {}


def _get_sample_paths() -> dict[str, tuple[Path, Path]]:
    global _sample_paths
    if not _sample_paths:
        _sample_paths = ensure_sample_assets()
    return _sample_paths


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    global _sample_paths
    _sample_paths = ensure_sample_assets()
    yield


app = FastAPI(title="PixelMesh Try-On API", version="0.1.0", lifespan=lifespan)


@app.middleware("http")
async def _no_cache_dev_headers(request: Request, call_next) -> Response:
    response = await call_next(request)
    if request.url.path == "/" or request.url.path.endswith((".html", ".js", ".css")):
        response.headers["Cache-Control"] = "no-store, max-age=0"
    return response


@app.get("/api/health")
def api_health() -> dict[str, object]:
    info = get_active_backend_info()
    return {
        "status": "ok",
        "engine_backend": info["backend"],
        "c_lib_path": info["lib_path"],
        "c_core_version": info["version"],
        "segmentation_default": "algorithmic",
        "categories": [item["id"] for item in _CATEGORIES],
    }


@app.get("/api/samples")
def api_samples() -> dict[str, object]:
    _get_sample_paths()
    return {
        "categories": [
            {
                "id": item["id"],
                "label": item["label"],
                "front_url": f"/api/samples/{item['id']}/front",
                "back_url": f"/api/samples/{item['id']}/back",
            }
            for item in _CATEGORIES
        ]
    }


@app.get("/api/samples/{category}/{side}")
def api_sample_image(category: str, side: str) -> Response:
    cat_key = category.strip().lower()
    side_key = side.strip().lower()
    if cat_key not in _VALID_CATEGORIES or side_key not in {"front", "back"}:
        raise HTTPException(status_code=404, detail="Sample image not found.")

    paths = _get_sample_paths()
    front_path, back_path = paths[cat_key]
    target = front_path if side_key == "front" else back_path
    if not target.is_file():
        paths = ensure_sample_assets()
        front_path, back_path = paths[cat_key]
        target = front_path if side_key == "front" else back_path

    return FileResponse(target, media_type="image/png", headers={"Cache-Control": "no-store"})


@app.post("/api/generate")
async def api_generate(
    category: str = Form("t-shirt"),
    resolution: int = Form(32),
    quantize_colors: int = Form(16),
    voxel_depth: float = Form(0.022),
    use_sample: bool = Form(False),
    use_ml_rembg: bool = Form(False),
    front: Optional[UploadFile] = File(None),
    back: Optional[UploadFile] = File(None),
) -> JSONResponse:
    try:
        cat = parse_category(category)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    res = max(8, min(64, int(resolution)))
    q_colors = int(quantize_colors)
    if q_colors != 0:
        q_colors = max(4, min(64, q_colors))
    depth = max(0.004, min(0.06, float(voxel_depth)))

    if use_sample:
        front_bytes, back_bytes = get_sample_pair_bytes(cat)
    else:
        if front is None or back is None:
            raise HTTPException(
                status_code=400,
                detail="Both 'front' and 'back' image uploads are required unless use_sample=true.",
            )
        front_bytes = await front.read()
        back_bytes = await back.read()
        if not front_bytes or not back_bytes:
            raise HTTPException(status_code=400, detail="Uploaded image files must not be empty.")

    try:
        result = run_pipeline(
            front_bytes,
            back_bytes,
            category=cat,
            resolution=res,
            voxel_depth=depth,
            quantize_colors=q_colors,
            use_ml_rembg=use_ml_rembg,
        )
    except (UnidentifiedImageError, OSError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=f"Invalid image or parameters: {exc}") from exc

    job_id = str(uuid.uuid4())
    _job_cache.put(job_id, cat.value, result.scene_glb, result.garment_glb)

    return JSONResponse(
        {
            "job_id": job_id,
            "category": cat.value,
            "resolution": res,
            "quantize_colors": q_colors,
            "voxel_depth": depth,
            "engine_backend": result.engine_backend,
            "segmentation_method": result.segmentation_method,
            "scene_glb_url": f"/api/models/{job_id}.glb",
            "garment_glb_url": f"/api/models/{job_id}-garment.glb",
            "front_grid_preview": result.front_preview_uri,
            "back_grid_preview": result.back_preview_uri,
            "stats": result.stats,
        }
    )


@app.get("/api/models/{job_id}-garment.glb")
def api_get_garment_glb(job_id: str) -> Response:
    entry = _job_cache.get(job_id)
    if entry is None:
        raise HTTPException(status_code=404, detail="Model job not found or evicted.")
    return Response(
        content=entry.garment_glb,
        media_type="model/gltf-binary",
        headers={
            "Content-Disposition": f'attachment; filename="{entry.category}-garment.glb"',
            "Cache-Control": "no-store",
        },
    )


@app.get("/api/models/{job_id}.glb")
def api_get_scene_glb(job_id: str) -> Response:
    entry = _job_cache.get(job_id)
    if entry is None:
        raise HTTPException(status_code=404, detail="Model job not found or evicted.")
    return Response(
        content=entry.scene_glb,
        media_type="model/gltf-binary",
        headers={
            "Content-Disposition": f'inline; filename="{entry.category}-tryon.glb"',
            "Cache-Control": "no-store",
        },
    )


if _WEB_DIR.is_dir():
    app.mount("/", StaticFiles(directory=str(_WEB_DIR), html=True), name="web")
