# PixelMesh Try-On Prototype

Local two-photo pixel-mesh 3D garment try-on prototype featuring a portable pure C99 geometry kernel (`core-c/`), a Python/FastAPI backend with deterministic offline segmentation, and a zero-CDN Three.js web studio viewer.

- **Live GitHub Pages Demo (client-side JS mode):** https://aryaneph.github.io/pixelmesh-tryon/
  - When hosted statically without the FastAPI server, `prototype/web/app.js` automatically detects `/api/health` is unavailable and runs the 1:1 in-browser JS engine (`prototype/web/client_engine.js`), showing `engine: js-client` + `seg: algorithmic` badges.

## Quickstart

### Windows (PowerShell)

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\setup_and_run.ps1
```

Then open **http://127.0.0.1:8000/** in your browser. Sample `t-shirt` garments load automatically on startup.

Useful flags:

```powershell
# Setup, compile core-c, run C + Python tests without starting the server
powershell -ExecutionPolicy Bypass -File .\scripts\setup_and_run.ps1 -NoServe

# Run on a custom port
powershell -ExecutionPolicy Bypass -File .\scripts\setup_and_run.ps1 -Port 8080
```

### macOS / Linux (Bash)

```bash
chmod +x ./scripts/setup_and_run.sh
./scripts/setup_and_run.sh
```

Pass `--no-serve` to run setup + tests only, or `--port 8080` to change the port.

### Manual Re-Run (After First Setup)

```powershell
# Windows
.\.venv\Scripts\python.exe -m pytest prototype/tests -v
.\.venv\Scripts\uvicorn.exe prototype.server.app:app --host 127.0.0.1 --port 8000
```

## Features

- **Portable C99 core (`core-c/`)**: Watertight double-sided voxel-shell garment generator + reference `1.75 m` block mannequin with exact Python parity fallback (`py_core_adapter.py`).
- **Offline-first segmentation**: Deterministic corner-seeded border flood-fill + chroma/luminance mask preserves interior white logos. Optional `rembg` support can be installed via `prototype/requirements-ml.txt`.
- **Three garment categories**: `T-Shirt`, `Hoodie` (hood clearance up to `1.78 m`), and `Pants` (layered clearance underneath tops).
- **Interactive Three.js viewer (100% local/offline)**: Live engine/segmentation status badges, drag-and-drop uploads, pixel grid inspector, resolution (`16..64`), color quantization (`Off/8/16/32`), chunky depth slider, Garment/Mannequin/Wireframe toggles, camera presets (`Front`, `Back`, `3/4`, `Reset`), and `.glb` downloads (combined scene and garment-only).

## Documentation

- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) — Repo layout, Android NDK & iOS static library build commands, threading & `gc_mesh_free` ownership rules.
- [docs/GLB_CONTRACT.md](docs/GLB_CONTRACT.md) — Coordinate frame, anchor table, mirroring, buffer specs, node naming, and material settings.

## Assumptions & Limitations

- Designed for **flat-lay or mannequin front/back studio photos** on fairly uniform backgrounds. Complex cluttered backgrounds may benefit from installing optional `rembg` (`prototype/requirements-ml.txt`).
- Back-side images are assumed to show the rear facing the camera and are mirrored horizontally during meshing so left/right sides align in 3D space.
- Geometry is intentionally chunky/voxelized (no cloth simulation, skeletal rigging, or UV texture baking); colors are stored as per-vertex sRGB `COLOR_0`.
- Generated `.glb` artifacts are held in a bounded in-memory LRU cache (20 most recent jobs) and cleared when the server restarts.
