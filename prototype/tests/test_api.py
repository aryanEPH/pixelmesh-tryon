"""FastAPI smoke tests for the PixelMesh Try-On server."""

from __future__ import annotations

import struct
from io import BytesIO

import pytest
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw

from prototype.server.app import app

_GLB_MAGIC = 0x46546C67


@pytest.fixture(scope="module")
def client() -> TestClient:
    with TestClient(app) as tc:
        yield tc


def _synthetic_png_bytes(fill: tuple[int, int, int]) -> bytes:
    img = Image.new("RGB", (96, 96), (246, 246, 248))
    draw = ImageDraw.Draw(img)
    draw.rectangle((24, 18, 72, 82), fill=fill)
    buf = BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def test_health_and_samples(client: TestClient) -> None:
    resp = client.get("/api/health")
    assert resp.status_code == 200
    health = resp.json()
    assert health["status"] == "ok"
    assert health["engine_backend"] in {"core-c", "py_core_adapter"}
    assert health["categories"] == ["t-shirt", "hoodie", "pants"]

    s_resp = client.get("/api/samples")
    assert s_resp.status_code == 200
    samples = s_resp.json()["categories"]
    assert len(samples) == 3

    img_resp = client.get("/api/samples/t-shirt/front")
    assert img_resp.status_code == 200
    assert img_resp.headers["content-type"] == "image/png"
    assert img_resp.content[:8] == b"\x89PNG\r\n\x1a\n"

    bad_sample = client.get("/api/samples/jacket/front")
    assert bad_sample.status_code == 404


@pytest.mark.parametrize("category", ["t-shirt", "hoodie", "pants"])
def test_generate_sample_and_download_glbs(client: TestClient, category: str) -> None:
    resp = client.post(
        "/api/generate",
        data={
            "category": category,
            "resolution": "16",
            "quantize_colors": "16",
            "voxel_depth": "0.022",
            "use_sample": "true",
            "use_ml_rembg": "false",
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["category"] == category
    assert body["segmentation_method"] == "algorithmic"
    assert body["front_grid_preview"].startswith("data:image/png;base64,")
    assert body["back_grid_preview"].startswith("data:image/png;base64,")

    scene_resp = client.get(body["scene_glb_url"])
    assert scene_resp.status_code == 200
    assert scene_resp.headers["content-type"] == "model/gltf-binary"
    magic, version, length = struct.unpack_from("<III", scene_resp.content, 0)
    assert magic == _GLB_MAGIC
    assert version == 2
    assert length == len(scene_resp.content)

    garment_resp = client.get(body["garment_glb_url"])
    assert garment_resp.status_code == 200
    assert garment_resp.headers["content-type"] == "model/gltf-binary"
    assert "attachment" in garment_resp.headers.get("content-disposition", "")
    g_magic, g_version, g_length = struct.unpack_from("<III", garment_resp.content, 0)
    assert g_magic == _GLB_MAGIC
    assert g_version == 2
    assert g_length == len(garment_resp.content)


def test_generate_with_uploaded_images(client: TestClient) -> None:
    front_png = _synthetic_png_bytes((35, 95, 195))
    back_png = _synthetic_png_bytes((205, 70, 60))

    resp = client.post(
        "/api/generate",
        data={
            "category": "hoodie",
            "resolution": "24",
            "quantize_colors": "8",
            "voxel_depth": "0.025",
            "use_sample": "false",
        },
        files={
            "front": ("front.png", front_png, "image/png"),
            "back": ("back.png", back_png, "image/png"),
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["category"] == "hoodie"
    assert body["stats"]["triangle_count"] > 0


def test_generate_validation_errors(client: TestClient) -> None:
    bad_cat = client.post("/api/generate", data={"category": "cape", "use_sample": "true"})
    assert bad_cat.status_code == 400

    missing_files = client.post("/api/generate", data={"category": "t-shirt", "use_sample": "false"})
    assert missing_files.status_code == 400

    bad_img = client.post(
        "/api/generate",
        data={"category": "t-shirt", "use_sample": "false"},
        files={
            "front": ("front.png", b"not-an-image", "image/png"),
            "back": ("back.png", b"also-bad", "image/png"),
        },
    )
    assert bad_img.status_code == 400
