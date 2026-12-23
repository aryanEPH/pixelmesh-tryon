# Architecture

PixelMesh Try-On separates deterministic 3D mesh generation into a portable pure C99 library (`core-c/`) so the exact same geometry engine runs in the local Python prototype today and in native Android/iOS host shells later.

## Repository Layout

```text
c:\App Development\
├── core-c/                    # Pure C99 geometry kernel (zero external dependencies)
│   ├── CMakeLists.txt
│   ├── include/garment_core.h # Stable C ABI: gc_version, gc_get_anchors,
│   │                          #   gc_build_garment_mesh, gc_build_mannequin_mesh, gc_mesh_free
│   ├── src/garment_core.c     # Watertight double-sided voxel-shell & mannequin builder
│   └── tests/test_core.c      # Standalone C unit tests
├── prototype/
│   ├── requirements.txt       # Pinned core Python deps (offline-safe)
│   ├── requirements-ml.txt    # Optional rembg + onnxruntime ML deps
│   ├── garment_engine/        # Image segmentation, downsampling, C/Python bridge, GLB writer
│   ├── server/                # FastAPI local API + static web host
│   ├── web/                   # Zero-CDN Three.js 0.170.0 ES module viewer
│   │   └── vendor/            # Vendored three.module.js, OrbitControls, GLTFLoader, BufferGeometryUtils
│   └── tests/                 # Segmentation, C↔Python parity, strict GLB & API tests
├── android-shell/             # Planned Kotlin/NDK host (links core-c via CMake)
├── ios-shell/                 # Planned Swift host (links core-c static lib + bridging header)
├── docs/
│   ├── ARCHITECTURE.md        # This document
│   └── GLB_CONTRACT.md        # Coordinate frame, anchors, vertex/index/material contract
└── scripts/
    ├── setup_and_run.ps1      # Windows bootstrap (uv + zig cc/cmake + tests + uvicorn)
    └── setup_and_run.sh       # macOS/Linux bootstrap
```

## Runtime Data Flow

1. User uploads two photos (`front`, `back`) or selects built-in synthetic sample garments (`t-shirt`, `hoodie`, `pants`).
2. `prototype/garment_engine/segmentation.py` isolates foreground garment pixels using the deterministic offline algorithmic mask by default (corner-seeded border flood-fill + chroma/luminance heuristics that preserve white interior logos), or optional `rembg` when explicitly requested and installed.
3. Images are downsampled with aspect preservation onto an aligned `N × N` RGBA grid (`8 <= N <= 64`, default `32`) with optional median-cut color quantization (`0` off, or `4..64` colors).
4. `prototype/garment_engine/pipeline.py` calls `core-c` via `ctypes` (`c_core_bridge.py`) when `build/garment_core.{dll,so,dylib}` is present; otherwise it falls back transparently to `py_core_adapter.py`, which mirrors the C99 algorithm bit-for-bit on geometry indices/colors and within `1e-5` on floats.
5. `glb_writer.py` packs both `Mannequin` and `Garment` nodes into a single glTF 2.0 binary (`scene.glb`) and writes a standalone `garment.glb` containing only the `Garment` node.
6. The FastAPI server stores generated `.glb` bytes in a bounded in-memory LRU cache (max 20 jobs) and serves the Three.js viewer at `http://127.0.0.1:8000/`.

## Android NDK Integration (`android-shell/`)

Target ABI: `arm64-v8a` (API 24+). Add `core-c/` via `add_subdirectory` in `android-shell/app/src/main/cpp/CMakeLists.txt` and build with the NDK toolchain:

```bash
cmake -S core-c -B build-android-arm64 \
  -DCMAKE_TOOLCHAIN_FILE="$ANDROID_NDK_HOME/build/cmake/android.toolchain.cmake" \
  -DANDROID_ABI=arm64-v8a \
  -DANDROID_PLATFORM=android-24 \
  -DCMAKE_BUILD_TYPE=Release
cmake --build build-android-arm64 --config Release
```

A thin JNI wrapper converts Kotlin `ByteArray` RGBA grids into `GcGrid` structs, invokes `gc_build_garment_mesh`, copies `positions`/`normals`/`colors`/`indices` into direct `ByteBuffer`s or Filament vertex/index buffers, and releases C heap memory immediately with `gc_mesh_free(&mesh)`.

## iOS Static Library Integration (`ios-shell/`)

Build `core-c` as a static library (`-DGC_STATIC`) for `arm64` device and simulator using CMake or Xcode:

```bash
cmake -S core-c -B build-ios \
  -G Xcode \
  -DCMAKE_SYSTEM_NAME=iOS \
  -DCMAKE_OSX_ARCHITECTURES=arm64 \
  -DCMAKE_OSX_DEPLOYMENT_TARGET=15.0 \
  -DGC_STATIC=ON
cmake --build build-ios --config Release
```

Expose `core-c/include/garment_core.h` via the Swift target's Objective-C bridging header (or a Clang module map). Construct `GcGrid` pointers inside `data.withUnsafeBytes`, call `gc_build_garment_mesh`, copy the generated arrays into `SCNGeometrySource` / `RealityKit.MeshDescriptor` buffers, and always pair every successful call with `defer { gc_mesh_free(&mesh) }`.

## Threading & Memory Ownership Rules

- **Thread safety**: `gc_version`, `gc_get_anchors`, `gc_build_garment_mesh`, and `gc_build_mannequin_mesh` are pure, stateless functions with zero mutable global state. Multiple background worker threads may call them concurrently with distinct `GcMesh` outputs.
- **UI thread discipline**: Never invoke mesh generation or image segmentation on the Android main thread or iOS main actor; dispatch to a worker pool / Swift detached task and upload immutable buffers back to the renderer.
- **Ownership**: `gc_build_garment_mesh` and `gc_build_mannequin_mesh` allocate `positions`, `normals`, `colors`, and `indices` with `realloc`/`free`. The caller exclusively owns those pointers until calling `gc_mesh_free(&mesh)`.
- **Error hygiene**: On any non-`GC_OK` return status, `core-c` frees all partially allocated internal buffers and zeroes `out_mesh` so calling `gc_mesh_free` is always safe and idempotent (including on `NULL` or already-freed structs).
