#include "garment_core.h"

#include <math.h>
#include <stddef.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>

#define GC_VERSION_STR "0.1.0"

static float gc_clampf(float v, float lo, float hi) {
    if (v < lo) return lo;
    if (v > hi) return hi;
    return v;
}

static int gc_is_valid_category(int32_t category) {
    return category == GC_CAT_TSHIRT ||
           category == GC_CAT_HOODIE ||
           category == GC_CAT_PANTS;
}

static void gc_zero_mesh(GcMesh* mesh) {
    mesh->positions = NULL;
    mesh->normals = NULL;
    mesh->colors = NULL;
    mesh->indices = NULL;
    mesh->vertex_count = 0u;
    mesh->index_count = 0u;
}

/* Overflow-safe dynamic mesh builder. */
typedef struct GcMeshBuilder {
    float* positions;
    float* normals;
    uint8_t* colors;
    uint32_t* indices;
    uint32_t v_len;
    uint32_t v_cap;
    uint32_t i_len;
    uint32_t i_cap;
} GcMeshBuilder;

static void gc_builder_free(GcMeshBuilder* b) {
    free(b->positions);
    free(b->normals);
    free(b->colors);
    free(b->indices);
    memset(b, 0, sizeof(*b));
}

static int gc_mul_size_overflow(size_t a, size_t b, size_t* out) {
    if (a != 0u && b > SIZE_MAX / a) {
        return 1;
    }
    *out = a * b;
    return 0;
}

static GcStatus gc_builder_reserve_verts(GcMeshBuilder* b, uint32_t add) {
    if (add > UINT32_MAX - b->v_len) {
        return GC_ERR_OOM;
    }
    uint32_t needed = b->v_len + add;
    if (needed <= b->v_cap) {
        return GC_OK;
    }

    uint32_t new_cap = (b->v_cap == 0u) ? 256u : b->v_cap;
    while (new_cap < needed) {
        if (new_cap > UINT32_MAX / 2u) {
            new_cap = needed;
            break;
        }
        new_cap *= 2u;
    }

    size_t pos_elems = 0u, col_elems = 0u;
    size_t pos_bytes = 0u, col_bytes = 0u;
    if (gc_mul_size_overflow((size_t)new_cap, 3u, &pos_elems) ||
        gc_mul_size_overflow(pos_elems, sizeof(float), &pos_bytes) ||
        gc_mul_size_overflow((size_t)new_cap, 4u, &col_elems) ||
        gc_mul_size_overflow(col_elems, sizeof(uint8_t), &col_bytes)) {
        return GC_ERR_OOM;
    }

    float* new_pos = (float*)realloc(b->positions, pos_bytes);
    if (!new_pos) {
        return GC_ERR_OOM;
    }
    b->positions = new_pos;

    float* new_nrm = (float*)realloc(b->normals, pos_bytes);
    if (!new_nrm) {
        return GC_ERR_OOM;
    }
    b->normals = new_nrm;

    uint8_t* new_col = (uint8_t*)realloc(b->colors, col_bytes);
    if (!new_col) {
        return GC_ERR_OOM;
    }
    b->colors = new_col;

    b->v_cap = new_cap;
    return GC_OK;
}

static GcStatus gc_builder_reserve_indices(GcMeshBuilder* b, uint32_t add) {
    if (add > UINT32_MAX - b->i_len) {
        return GC_ERR_OOM;
    }
    uint32_t needed = b->i_len + add;
    if (needed <= b->i_cap) {
        return GC_OK;
    }

    uint32_t new_cap = (b->i_cap == 0u) ? 384u : b->i_cap;
    while (new_cap < needed) {
        if (new_cap > UINT32_MAX / 2u) {
            new_cap = needed;
            break;
        }
        new_cap *= 2u;
    }

    size_t idx_bytes = 0u;
    if (gc_mul_size_overflow((size_t)new_cap, sizeof(uint32_t), &idx_bytes)) {
        return GC_ERR_OOM;
    }

    uint32_t* new_idx = (uint32_t*)realloc(b->indices, idx_bytes);
    if (!new_idx) {
        return GC_ERR_OOM;
    }
    b->indices = new_idx;
    b->i_cap = new_cap;
    return GC_OK;
}

static GcStatus gc_emit_quad(
    GcMeshBuilder* b,
    float p0x, float p0y, float p0z,
    float p1x, float p1y, float p1z,
    float p2x, float p2y, float p2z,
    float p3x, float p3y, float p3z,
    float nx, float ny, float nz,
    uint8_t r, uint8_t g, uint8_t bl
) {
    GcStatus st = gc_builder_reserve_verts(b, 4u);
    if (st != GC_OK) return st;
    st = gc_builder_reserve_indices(b, 6u);
    if (st != GC_OK) return st;

    uint32_t base = b->v_len;
    size_t vp = (size_t)base * 3u;
    size_t cp = (size_t)base * 4u;

    b->positions[vp + 0u]  = p0x; b->positions[vp + 1u]  = p0y; b->positions[vp + 2u]  = p0z;
    b->positions[vp + 3u]  = p1x; b->positions[vp + 4u]  = p1y; b->positions[vp + 5u]  = p1z;
    b->positions[vp + 6u]  = p2x; b->positions[vp + 7u]  = p2y; b->positions[vp + 8u]  = p2z;
    b->positions[vp + 9u]  = p3x; b->positions[vp + 10u] = p3y; b->positions[vp + 11u] = p3z;

    for (uint32_t k = 0u; k < 4u; ++k) {
        size_t np = vp + (size_t)k * 3u;
        size_t kp = cp + (size_t)k * 4u;
        b->normals[np + 0u] = nx;
        b->normals[np + 1u] = ny;
        b->normals[np + 2u] = nz;
        b->colors[kp + 0u]  = r;
        b->colors[kp + 1u]  = g;
        b->colors[kp + 2u]  = bl;
        b->colors[kp + 3u]  = 255u;
    }

    size_t ip = (size_t)b->i_len;
    b->indices[ip + 0u] = base + 0u;
    b->indices[ip + 1u] = base + 1u;
    b->indices[ip + 2u] = base + 2u;
    b->indices[ip + 3u] = base + 0u;
    b->indices[ip + 4u] = base + 2u;
    b->indices[ip + 5u] = base + 3u;

    b->v_len += 4u;
    b->i_len += 6u;
    return GC_OK;
}

static GcStatus gc_emit_face_pz(GcMeshBuilder* b, float x0, float x1, float y0, float y1, float z, const uint8_t rgb[3]) {
    return gc_emit_quad(b,
        x0, y0, z,
        x1, y0, z,
        x1, y1, z,
        x0, y1, z,
        0.0f, 0.0f, 1.0f,
        rgb[0], rgb[1], rgb[2]);
}

static GcStatus gc_emit_face_nz(GcMeshBuilder* b, float x0, float x1, float y0, float y1, float z, const uint8_t rgb[3]) {
    return gc_emit_quad(b,
        x1, y0, z,
        x0, y0, z,
        x0, y1, z,
        x1, y1, z,
        0.0f, 0.0f, -1.0f,
        rgb[0], rgb[1], rgb[2]);
}

static GcStatus gc_emit_face_nx(GcMeshBuilder* b, float x, float y0, float y1, float za, float zb, const uint8_t rgb[3]) {
    return gc_emit_quad(b,
        x, y0, za,
        x, y0, zb,
        x, y1, zb,
        x, y1, za,
        -1.0f, 0.0f, 0.0f,
        rgb[0], rgb[1], rgb[2]);
}

static GcStatus gc_emit_face_px(GcMeshBuilder* b, float x, float y0, float y1, float za, float zb, const uint8_t rgb[3]) {
    return gc_emit_quad(b,
        x, y0, zb,
        x, y0, za,
        x, y1, za,
        x, y1, zb,
        1.0f, 0.0f, 0.0f,
        rgb[0], rgb[1], rgb[2]);
}

static GcStatus gc_emit_face_py(GcMeshBuilder* b, float x0, float x1, float y, float za, float zb, const uint8_t rgb[3]) {
    return gc_emit_quad(b,
        x0, y, zb,
        x1, y, zb,
        x1, y, za,
        x0, y, za,
        0.0f, 1.0f, 0.0f,
        rgb[0], rgb[1], rgb[2]);
}

static GcStatus gc_emit_face_ny(GcMeshBuilder* b, float x0, float x1, float y, float za, float zb, const uint8_t rgb[3]) {
    return gc_emit_quad(b,
        x0, y, za,
        x1, y, za,
        x1, y, zb,
        x0, y, zb,
        0.0f, -1.0f, 0.0f,
        rgb[0], rgb[1], rgb[2]);
}

static GcStatus gc_emit_box(
    GcMeshBuilder* b,
    float x0, float x1,
    float y0, float y1,
    float z0, float z1,
    const uint8_t rgb[3]
) {
    GcStatus st;
    /* Exact face order: +Z, -Z, -X, +X, +Y, -Y */
    st = gc_emit_face_pz(b, x0, x1, y0, y1, z1, rgb); if (st != GC_OK) return st;
    st = gc_emit_face_nz(b, x0, x1, y0, y1, z0, rgb); if (st != GC_OK) return st;
    st = gc_emit_face_nx(b, x0, y0, y1, z0, z1, rgb); if (st != GC_OK) return st;
    st = gc_emit_face_px(b, x1, y0, y1, z0, z1, rgb); if (st != GC_OK) return st;
    st = gc_emit_face_py(b, x0, x1, y1, z0, z1, rgb); if (st != GC_OK) return st;
    st = gc_emit_face_ny(b, x0, x1, y0, z0, z1, rgb); if (st != GC_OK) return st;
    return GC_OK;
}

static float gc_cell_z_out(
    int32_t category,
    const GcAnchorBox* box,
    float cx,
    float cy,
    float voxel_depth
) {
    float span_half = (box->max_x - box->min_x) * 0.5f;
    float u = (span_half > 0.0f) ? gc_clampf(cx / span_half, -1.0f, 1.0f) : 0.0f;
    float rad = 1.0f - u * u;
    if (rad < 0.0f) rad = 0.0f;
    float arch = 0.72f + 0.28f * sqrtf(rad);

    float half_depth = 0.0f;
    switch (category) {
        case GC_CAT_TSHIRT:
            half_depth = (fabsf(cx) <= 0.19f) ? 0.105f : 0.068f;
            break;
        case GC_CAT_HOODIE:
            half_depth = (cy >= 1.44f) ? 0.125f : ((fabsf(cx) <= 0.19f) ? 0.112f : 0.072f);
            break;
        case GC_CAT_PANTS:
            half_depth = (cy >= 0.80f) ? 0.105f : 0.088f;
            break;
        default:
            half_depth = 0.088f;
            break;
    }

    float vd = voxel_depth;
    if (!(vd == vd)) { /* NaN guard */
        vd = 0.024f;
    }
    vd = gc_clampf(vd, 0.004f, 0.080f);
    return half_depth * arch + box->shell_offset + vd;
}

GC_API const char* gc_version(void) {
    return GC_VERSION_STR;
}

GC_API GcStatus gc_get_anchors(int32_t category, GcAnchorBox* out_box) {
    if (!out_box) {
        return GC_ERR_NULL;
    }
    switch (category) {
        case GC_CAT_TSHIRT:
            out_box->min_x = -0.46f;
            out_box->max_x =  0.46f;
            out_box->min_y =  1.00f;
            out_box->max_y =  1.44f;
            out_box->min_z = -0.105f;
            out_box->max_z =  0.105f;
            out_box->shell_offset = 0.024f;
            return GC_OK;
        case GC_CAT_HOODIE:
            out_box->min_x = -0.46f;
            out_box->max_x =  0.46f;
            out_box->min_y =  1.00f;
            out_box->max_y =  1.78f;
            out_box->min_z = -0.135f;
            out_box->max_z =  0.135f;
            out_box->shell_offset = 0.024f;
            return GC_OK;
        case GC_CAT_PANTS:
            out_box->min_x = -0.17f;
            out_box->max_x =  0.17f;
            out_box->min_y =  0.06f;
            out_box->max_y =  1.02f;
            out_box->min_z = -0.105f;
            out_box->max_z =  0.105f;
            out_box->shell_offset = 0.020f;
            return GC_OK;
        default:
            return GC_ERR_CATEGORY;
    }
}

GC_API GcStatus gc_build_garment_mesh(
    const GcGrid* front,
    const GcGrid* back,
    const GcConfig* cfg,
    GcMesh* out_mesh
) {
    if (!out_mesh) {
        return GC_ERR_NULL;
    }
    gc_zero_mesh(out_mesh);

    if (!front || !back || !cfg || !front->rgba || !back->rgba) {
        return GC_ERR_NULL;
    }
    if (!gc_is_valid_category(cfg->category)) {
        return GC_ERR_CATEGORY;
    }
    if (front->width < GC_MIN_GRID_DIM || front->width > GC_MAX_GRID_DIM ||
        front->height < GC_MIN_GRID_DIM || front->height > GC_MAX_GRID_DIM ||
        back->width < GC_MIN_GRID_DIM || back->width > GC_MAX_GRID_DIM ||
        back->height < GC_MIN_GRID_DIM || back->height > GC_MAX_GRID_DIM) {
        return GC_ERR_DIM;
    }
    if (front->width != back->width || front->height != back->height) {
        return GC_ERR_MISMATCH;
    }

    GcAnchorBox box;
    GcStatus st = gc_get_anchors(cfg->category, &box);
    if (st != GC_OK) {
        return st;
    }

    const uint32_t W = front->width;
    const uint32_t H = front->height;
    const size_t total_cells = (size_t)W * (size_t)H;

    uint8_t* active = (uint8_t*)calloc(total_cells, sizeof(uint8_t));
    float* z_grid = (float*)calloc(total_cells, sizeof(float));
    uint8_t* f_rgb = (uint8_t*)calloc(total_cells * 3u, sizeof(uint8_t));
    uint8_t* b_rgb = (uint8_t*)calloc(total_cells * 3u, sizeof(uint8_t));
    if (!active || !z_grid || !f_rgb || !b_rgb) {
        free(active);
        free(z_grid);
        free(f_rgb);
        free(b_rgb);
        return GC_ERR_OOM;
    }

    const float cell_w = (box.max_x - box.min_x) / (float)W;
    const float cell_h = (box.max_y - box.min_y) / (float)H;
    const uint8_t thresh = cfg->alpha_threshold;

    for (uint32_t r = 0u; r < H; ++r) {
        float y0 = box.max_y - (float)(r + 1u) * cell_h;
        float y1 = box.max_y - (float)r * cell_h;
        float cy = 0.5f * (y0 + y1);

        for (uint32_t wc = 0u; wc < W; ++wc) {
            size_t cell_i = (size_t)r * (size_t)W + (size_t)wc;
            size_t f_off = cell_i * 4u;
            size_t b_off = ((size_t)r * (size_t)W + (size_t)(W - 1u - wc)) * 4u;

            const uint8_t* fp = &front->rgba[f_off];
            const uint8_t* bp = &back->rgba[b_off];
            int f_solid = fp[3] >= thresh;
            int b_solid = bp[3] >= thresh;

            if (!f_solid && !b_solid) {
                continue;
            }

            active[cell_i] = 1u;
            const uint8_t* fc = f_solid ? fp : bp;
            const uint8_t* bc = b_solid ? bp : fp;

            size_t c3 = cell_i * 3u;
            f_rgb[c3 + 0u] = fc[0];
            f_rgb[c3 + 1u] = fc[1];
            f_rgb[c3 + 2u] = fc[2];
            b_rgb[c3 + 0u] = bc[0];
            b_rgb[c3 + 1u] = bc[1];
            b_rgb[c3 + 2u] = bc[2];

            float x0 = box.min_x + (float)wc * cell_w;
            float x1 = box.min_x + (float)(wc + 1u) * cell_w;
            float cx = 0.5f * (x0 + x1);
            z_grid[cell_i] = gc_cell_z_out(cfg->category, &box, cx, cy, cfg->voxel_depth);
        }
    }

    GcMeshBuilder builder;
    memset(&builder, 0, sizeof(builder));

    for (uint32_t r = 0u; r < H; ++r) {
        float y0 = box.max_y - (float)(r + 1u) * cell_h;
        float y1 = box.max_y - (float)r * cell_h;

        for (uint32_t wc = 0u; wc < W; ++wc) {
            size_t cell_i = (size_t)r * (size_t)W + (size_t)wc;
            if (!active[cell_i]) {
                continue;
            }

            float x0 = box.min_x + (float)wc * cell_w;
            float x1 = box.min_x + (float)(wc + 1u) * cell_w;
            float z_out = z_grid[cell_i];
            const uint8_t* fc = &f_rgb[cell_i * 3u];
            const uint8_t* bc = &b_rgb[cell_i * 3u];

            /* Front (+Z) and back (-Z) faces. */
            st = gc_emit_face_pz(&builder, x0, x1, y0, y1, z_out, fc);
            if (st != GC_OK) goto fail;
            st = gc_emit_face_nz(&builder, x0, x1, y0, y1, -z_out, bc);
            if (st != GC_OK) goto fail;

            /* -X neighbor (left) */
            {
                float nz = (wc > 0u && active[cell_i - 1u]) ? z_grid[cell_i - 1u] : 0.0f;
                if (z_out > nz + 1e-6f) {
                    st = gc_emit_face_nx(&builder, x0, y0, y1, nz, z_out, fc);
                    if (st != GC_OK) goto fail;
                    st = gc_emit_face_nx(&builder, x0, y0, y1, -z_out, -nz, bc);
                    if (st != GC_OK) goto fail;
                }
            }
            /* +X neighbor (right) */
            {
                float nz = (wc + 1u < W && active[cell_i + 1u]) ? z_grid[cell_i + 1u] : 0.0f;
                if (z_out > nz + 1e-6f) {
                    st = gc_emit_face_px(&builder, x1, y0, y1, nz, z_out, fc);
                    if (st != GC_OK) goto fail;
                    st = gc_emit_face_px(&builder, x1, y0, y1, -z_out, -nz, bc);
                    if (st != GC_OK) goto fail;
                }
            }
            /* +Y neighbor (up -> row r - 1) */
            {
                float nz = (r > 0u && active[cell_i - (size_t)W]) ? z_grid[cell_i - (size_t)W] : 0.0f;
                if (z_out > nz + 1e-6f) {
                    st = gc_emit_face_py(&builder, x0, x1, y1, nz, z_out, fc);
                    if (st != GC_OK) goto fail;
                    st = gc_emit_face_py(&builder, x0, x1, y1, -z_out, -nz, bc);
                    if (st != GC_OK) goto fail;
                }
            }
            /* -Y neighbor (down -> row r + 1) */
            {
                float nz = (r + 1u < H && active[cell_i + (size_t)W]) ? z_grid[cell_i + (size_t)W] : 0.0f;
                if (z_out > nz + 1e-6f) {
                    st = gc_emit_face_ny(&builder, x0, x1, y0, nz, z_out, fc);
                    if (st != GC_OK) goto fail;
                    st = gc_emit_face_ny(&builder, x0, x1, y0, -z_out, -nz, bc);
                    if (st != GC_OK) goto fail;
                }
            }
        }
    }

    free(active);
    free(z_grid);
    free(f_rgb);
    free(b_rgb);

    out_mesh->positions = builder.positions;
    out_mesh->normals = builder.normals;
    out_mesh->colors = builder.colors;
    out_mesh->indices = builder.indices;
    out_mesh->vertex_count = builder.v_len;
    out_mesh->index_count = builder.i_len;
    return GC_OK;

fail:
    gc_builder_free(&builder);
    free(active);
    free(z_grid);
    free(f_rgb);
    free(b_rgb);
    gc_zero_mesh(out_mesh);
    return st;
}

typedef struct GcMannequinBox {
    float x0, x1;
    float y0, y1;
    float z0, z1;
    uint8_t rgb[3];
} GcMannequinBox;

GC_API GcStatus gc_build_mannequin_mesh(GcMesh* out_mesh) {
    if (!out_mesh) {
        return GC_ERR_NULL;
    }
    gc_zero_mesh(out_mesh);

    static const GcMannequinBox kBoxes[] = {
        /* Head */
        { -0.100f,  0.100f, 1.500f, 1.750f, -0.095f, 0.095f, { 214u, 218u, 224u } },
        /* Neck */
        { -0.045f,  0.045f, 1.430f, 1.500f, -0.045f, 0.045f, { 190u, 196u, 204u } },
        /* Torso */
        { -0.170f,  0.170f, 1.010f, 1.430f, -0.095f, 0.095f, { 198u, 204u, 212u } },
        /* Waistband cue strip */
        { -0.162f,  0.162f, 0.990f, 1.015f, -0.092f, 0.092f, { 164u, 172u, 182u } },
        /* Pelvis */
        { -0.155f,  0.155f, 0.830f, 0.990f, -0.090f, 0.090f, { 186u, 192u, 202u } },
        /* Left Arm */
        { -0.450f, -0.170f, 1.260f, 1.380f, -0.052f, 0.052f, { 198u, 204u, 212u } },
        /* Left Hand */
        { -0.530f, -0.450f, 1.270f, 1.370f, -0.038f, 0.038f, { 214u, 218u, 224u } },
        /* Right Arm */
        {  0.170f,  0.450f, 1.260f, 1.380f, -0.052f, 0.052f, { 198u, 204u, 212u } },
        /* Right Hand */
        {  0.450f,  0.530f, 1.270f, 1.370f, -0.038f, 0.038f, { 214u, 218u, 224u } },
        /* Left Leg */
        { -0.145f, -0.025f, 0.070f, 0.830f, -0.070f, 0.070f, { 186u, 192u, 202u } },
        /* Right Leg */
        {  0.025f,  0.145f, 0.070f, 0.830f, -0.070f, 0.070f, { 186u, 192u, 202u } },
        /* Left Foot */
        { -0.150f, -0.020f, 0.000f, 0.070f, -0.075f, 0.125f, { 148u, 156u, 166u } },
        /* Right Foot */
        {  0.020f,  0.150f, 0.000f, 0.070f, -0.075f, 0.125f, { 148u, 156u, 166u } }
    };

    const size_t num_boxes = sizeof(kBoxes) / sizeof(kBoxes[0]);
    GcMeshBuilder builder;
    memset(&builder, 0, sizeof(builder));

    GcStatus st = gc_builder_reserve_verts(&builder, (uint32_t)(num_boxes * 24u));
    if (st != GC_OK) goto fail;
    st = gc_builder_reserve_indices(&builder, (uint32_t)(num_boxes * 36u));
    if (st != GC_OK) goto fail;

    for (size_t i = 0u; i < num_boxes; ++i) {
        const GcMannequinBox* bx = &kBoxes[i];
        st = gc_emit_box(&builder, bx->x0, bx->x1, bx->y0, bx->y1, bx->z0, bx->z1, bx->rgb);
        if (st != GC_OK) goto fail;
    }

    out_mesh->positions = builder.positions;
    out_mesh->normals = builder.normals;
    out_mesh->colors = builder.colors;
    out_mesh->indices = builder.indices;
    out_mesh->vertex_count = builder.v_len;
    out_mesh->index_count = builder.i_len;
    return GC_OK;

fail:
    gc_builder_free(&builder);
    gc_zero_mesh(out_mesh);
    return st;
}

GC_API void gc_mesh_free(GcMesh* mesh) {
    if (!mesh) {
        return;
    }
    free(mesh->positions);
    free(mesh->normals);
    free(mesh->colors);
    free(mesh->indices);
    gc_zero_mesh(mesh);
}
