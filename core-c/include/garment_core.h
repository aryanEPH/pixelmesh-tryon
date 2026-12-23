/**
 * @file garment_core.h
 * @brief Pure C99 ABI for watertight two-view pixel-mesh garment generation
 *        and low-poly mannequin geometry.
 *
 * Coordinate system: glTF 2.0 right-handed, +Y up, +Z front, -Z back, meters.
 *
 * Memory ownership:
 *   - gc_build_garment_mesh() and gc_build_mannequin_mesh() heap-allocate the
 *     `positions`, `normals`, `colors`, and `indices` buffers inside `out_mesh`
 *     (all may be NULL when `vertex_count == 0` / `index_count == 0`).
 *   - The caller MUST release every populated GcMesh via gc_mesh_free(&mesh).
 *   - On error, output buffers are freed internally and `out_mesh` is zeroed.
 *   - Buffers are packed tightly:
 *       positions: vertex_count * 3 floats (x, y, z)
 *       normals:   vertex_count * 3 floats (nx, ny, nz), unit length
 *       colors:    vertex_count * 4 uint8_t (r, g, b, a), sRGB, alpha = 255
 *       indices:   index_count uint32_t (CCW outward triangle winding)
 */

#ifndef GARMENT_CORE_H
#define GARMENT_CORE_H

#include <stddef.h>
#include <stdint.h>

#if defined(_WIN32)
  #if defined(GC_STATIC)
    #define GC_API
  #elif defined(GC_BUILD_SHARED)
    #define GC_API __declspec(dllexport)
  #else
    #define GC_API __declspec(dllimport)
  #endif
#elif defined(__GNUC__) || defined(__clang__)
  #define GC_API __attribute__((visibility("default")))
#else
  #define GC_API
#endif

#ifdef __cplusplus
extern "C" {
#endif

#define GC_MIN_GRID_DIM 8u
#define GC_MAX_GRID_DIM 64u

typedef enum GcCategory {
    GC_CAT_TSHIRT = 0,
    GC_CAT_HOODIE = 1,
    GC_CAT_PANTS  = 2
} GcCategory;

typedef enum GcStatus {
    GC_OK           = 0,
    GC_ERR_NULL     = 1,
    GC_ERR_DIM      = 2,
    GC_ERR_CATEGORY = 3,
    GC_ERR_MISMATCH = 4,
    GC_ERR_OOM      = 5
} GcStatus;

typedef struct GcAnchorBox {
    float min_x;
    float max_x;
    float min_y;
    float max_y;
    float min_z;
    float max_z;
    float shell_offset;
} GcAnchorBox;

typedef struct GcConfig {
    int32_t category;
    float voxel_depth;
    uint8_t alpha_threshold;
    uint8_t _pad[3];
} GcConfig;

typedef struct GcGrid {
    uint32_t width;
    uint32_t height;
    const uint8_t* rgba;
} GcGrid;

typedef struct GcMesh {
    float* positions;
    float* normals;
    uint8_t* colors;
    uint32_t* indices;
    uint32_t vertex_count;
    uint32_t index_count;
} GcMesh;

/** Returns a static null-terminated semantic version string. */
GC_API const char* gc_version(void);

/** Retrieves the world-space anchor box for the given GcCategory. */
GC_API GcStatus gc_get_anchors(int32_t category, GcAnchorBox* out_box);

/**
 * Builds a watertight double-sided voxel-shell garment mesh from aligned
 * front and back RGBA grids. The back grid is sampled horizontally mirrored
 * so left/right sides align in world space.
 *
 * Caller owns `out_mesh` buffers and MUST call gc_mesh_free(out_mesh).
 */
GC_API GcStatus gc_build_garment_mesh(
    const GcGrid* front,
    const GcGrid* back,
    const GcConfig* cfg,
    GcMesh* out_mesh
);

/**
 * Builds the reference low-poly block mannequin mesh (1.75 m tall, feet at
 * y = 0.0) sized strictly inside the garment anchor shells.
 *
 * Caller owns `out_mesh` buffers and MUST call gc_mesh_free(out_mesh).
 */
GC_API GcStatus gc_build_mannequin_mesh(GcMesh* out_mesh);

/**
 * Releases all heap buffers owned by `mesh` and zeroes all fields.
 * Safe to call with NULL or an already-freed mesh.
 */
GC_API void gc_mesh_free(GcMesh* mesh);

#ifdef __cplusplus
}
#endif

#endif /* GARMENT_CORE_H */
