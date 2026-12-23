# GLB & Mesh Contract

This document defines the exact geometry and glTF 2.0 binary contract shared between `core-c/`, `prototype/garment_engine/`, and all 3D viewers (Three.js web viewer, future Android/iOS shells).

## Coordinate System

- **Right-handed glTF 2.0 coordinates** in **meters** (`1.0` unit = `1.0` m).
- `+Y`: up (floor plane is `y = 0.0`, mannequin feet rest at `y = 0.0`, head top at `y = 1.75` m).
- `+Z`: front (facing the camera in Front preset).
- `-Z`: back (sampled horizontally mirrored so garment left/right align in world space).
- `+X`: viewer's right when looking from `+Z` toward the origin (mannequin's left side).
- Winding order: **CCW outward** triangles (`(0, 1, 2), (0, 2, 3)` per quad).

## World-Space Anchor Table

Defined identically in `core-c/src/garment_core.c` (`gc_get_anchors`) and `prototype/garment_engine/py_core_adapter.py`:

| Category | Enum | `min_x` .. `max_x` (m) | `min_y` .. `max_y` (m) | `min_z` .. `max_z` (m) | `shell_offset` (m) | Notes |
| --- | --- | --- | --- | --- | --- | --- |
| `t-shirt` | `GC_CAT_TSHIRT (0)` | `-0.46 .. +0.46` | `1.00 .. 1.44` | `-0.105 .. +0.105` | `+0.024` | Tops layering clearance over pants |
| `hoodie` | `GC_CAT_HOODIE (1)` | `-0.46 .. +0.46` | `1.00 .. 1.78` | `-0.135 .. +0.135` | `+0.024` | `1.78 m` clears the `1.75 m` mannequin head |
| `pants` | `GC_CAT_PANTS (2)` | `-0.17 .. +0.17` | `0.06 .. 1.02` | `-0.105 .. +0.105` | `+0.020` | Slightly tighter shell offset so tops drape outside |

Per-cell outward Z depth adds a curved torso arch (`0.72 + 0.28 * sqrt(1 - u^2)`) plus `shell_offset` and clamped `voxel_depth` (`0.004 .. 0.080` m, default `0.022` m in UI).

## Back-View Mirroring

When looking directly at the back photo, the left edge of the photo corresponds to the wearer's **left** side (`+X` in world space). To keep shoulders, sleeves, stripes, and asymmetric prints physically aligned between front and back shells, the back RGBA grid is sampled horizontally mirrored (`bx = width - 1 - gx`).

## Watertight Double-Sided Voxel Shell

- Every cell `(gx, gy)` whose `front.a >= alpha_threshold` or mirrored `back.a >= alpha_threshold` emits a watertight solid voxel shell spanning `[-z_out, +z_out]`:
  - Front face (`+Z`) colored by the front pixel (or fallback to back pixel if front is transparent).
  - Back face (`-Z`) colored by the mirrored back pixel (or fallback to front pixel).
  - Exposed side walls (`-X`, `+X`, `+Y`, `-Y`) emitted wherever `z_out > neighbor_z_out + 1e-6`, split cleanly into front (`[neighbor_z_out, z_out]`) and back (`[-z_out, -neighbor_z_out]`) bands colored by the corresponding side, producing zero internal hidden walls and watertight silhouettes.
- Exact face emission order for C/Python parity: `+Z`, `-Z`, `-X`, `+X`, `+Y`, `-Y`.

## Vertex, Normal, Color & Index Buffers

| Buffer | glTF Attribute | Component Type | Elements / Vertex | Notes |
| --- | --- | --- | --- | --- |
| `positions` | `POSITION` | `FLOAT` (`5126`, `VEC3`) | 3 floats | Finite world-space coordinates; accessor includes exact `min`/`max` |
| `normals` | `NORMAL` | `FLOAT` (`5126`, `VEC3`) | 3 floats | Unit-length outward face normals |
| `colors` | `COLOR_0` | `FLOAT` (`5126`, `VEC3`) | 3 floats | Linear RGB converted from sRGB uint8 per glTF 2.0 |
| `indices` | `indices` | `UNSIGNED_INT` (`5125`, `SCALAR`) | 3 per triangle | `0 <= idx < vertex_count`, CCW outward |

## Node Naming & Scene Variants

1. **Combined Try-On Scene (`{job_id}.glb`)**
   - Scene contains two distinct named top-level nodes:
     - `"Mannequin"` — low-poly reference block mannequin (`1.75 m` tall, feet at `y = 0.0`).
     - `"Garment"` — generated pixel-mesh garment positioned in world coordinates around the mannequin.
   - Viewers toggle garment/mannequin visibility directly by looking up nodes named `"Garment"` and `"Mannequin"`.
2. **Garment-Only Export (`{job_id}-garment.glb`)**
   - Scene contains a single node named `"Garment"`.

## Material Settings

- glTF PBR metallic-roughness material driven directly by `COLOR_0` vertex colors (no external textures required):
  - `baseColorFactor`: `[1.0, 1.0, 1.0, 1.0]`
  - `metallicFactor`: `0.0` (matte fabric/voxel appearance)
  - `roughnessFactor`: `0.78` (garment) / `0.85` (mannequin)
  - `doubleSided`: `false` (meshes are watertight with outward CCW winding)

## Binary GLB Validation Requirements

- Header magic: `0x46546C67` (`"glTF"`), version: `2`, `length == len(data)`.
- Chunk 0: type `0x4E4F534A` (`"JSON"`), 4-byte aligned with ASCII space (`0x20`) padding.
- Chunk 1: type `0x004E4942` (`"BIN\0"`), 4-byte aligned with zero (`0x00`) padding.
- All accessor `min`/`max` values are finite and match actual vertex bounds.
