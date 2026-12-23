#include "garment_core.h"

#include <math.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static int g_failures = 0;

#define CHECK(cond, msg)                                                      \
    do {                                                                      \
        if (!(cond)) {                                                        \
            fprintf(stderr, "FAIL [%s:%d]: %s\n", __FILE__, __LINE__, (msg)); \
            g_failures++;                                                     \
        }                                                                     \
    } while (0)

static int approx(float a, float b, float eps) {
    return fabsf(a - b) <= eps;
}

static void validate_mesh_integrity(const GcMesh* m, const char* label) {
    CHECK(m != NULL, label);
    if (!m) return;
    if (m->vertex_count == 0u) {
        CHECK(m->index_count == 0u, "empty mesh must have 0 indices");
        return;
    }
    CHECK(m->positions != NULL, "positions non-null");
    CHECK(m->normals != NULL, "normals non-null");
    CHECK(m->colors != NULL, "colors non-null");
    CHECK(m->indices != NULL, "indices non-null");
    CHECK((m->index_count % 3u) == 0u, "index_count divisible by 3");

    for (uint32_t i = 0u; i < m->vertex_count; ++i) {
        float nx = m->normals[i * 3u + 0u];
        float ny = m->normals[i * 3u + 1u];
        float nz = m->normals[i * 3u + 2u];
        float len = sqrtf(nx * nx + ny * ny + nz * nz);
        CHECK(approx(len, 1.0f, 1e-4f), "normal must be unit length");
        CHECK(m->colors[i * 4u + 3u] == 255u, "solid vertex alpha must be 255");
    }

    for (uint32_t i = 0u; i < m->index_count; ++i) {
        CHECK(m->indices[i] < m->vertex_count, "index out of range");
    }
}

static void test_version_and_anchors(void) {
    const char* ver = gc_version();
    CHECK(ver != NULL && strlen(ver) > 0u, "gc_version non-empty");

    GcAnchorBox box;
    CHECK(gc_get_anchors(GC_CAT_TSHIRT, NULL) == GC_ERR_NULL, "anchors NULL");
    CHECK(gc_get_anchors(99, &box) == GC_ERR_CATEGORY, "anchors invalid cat");

    CHECK(gc_get_anchors(GC_CAT_TSHIRT, &box) == GC_OK, "tshirt anchors ok");
    CHECK(approx(box.min_x, -0.46f, 1e-5f) && approx(box.max_x, 0.46f, 1e-5f), "tshirt x");
    CHECK(approx(box.min_y, 1.00f, 1e-5f) && approx(box.max_y, 1.44f, 1e-5f), "tshirt y");
    CHECK(approx(box.shell_offset, 0.024f, 1e-5f), "tshirt shell_offset");

    CHECK(gc_get_anchors(GC_CAT_HOODIE, &box) == GC_OK, "hoodie anchors ok");
    CHECK(approx(box.min_y, 1.00f, 1e-5f) && approx(box.max_y, 1.78f, 1e-5f), "hoodie y");
    CHECK(approx(box.max_z, 0.135f, 1e-5f), "hoodie z");

    CHECK(gc_get_anchors(GC_CAT_PANTS, &box) == GC_OK, "pants anchors ok");
    CHECK(approx(box.min_x, -0.17f, 1e-5f) && approx(box.max_x, 0.17f, 1e-5f), "pants x");
    CHECK(approx(box.min_y, 0.06f, 1e-5f) && approx(box.max_y, 1.02f, 1e-5f), "pants y");
    CHECK(approx(box.shell_offset, 0.020f, 1e-5f), "pants shell_offset");
}

static void test_error_codes(void) {
    uint8_t buf8[8 * 8 * 4];
    uint8_t buf12[12 * 12 * 4];
    uint8_t buf7[7 * 7 * 4];
    memset(buf8, 0, sizeof(buf8));
    memset(buf12, 0, sizeof(buf12));
    memset(buf7, 0, sizeof(buf7));

    GcGrid g8 = { 8u, 8u, buf8 };
    GcGrid g12 = { 12u, 12u, buf12 };
    GcGrid g7 = { 7u, 7u, buf7 };
    GcGrid gnull = { 8u, 8u, NULL };
    GcGrid g65 = { 65u, 65u, buf8 };
    GcConfig cfg = { GC_CAT_TSHIRT, 0.024f, 128u, { 0, 0, 0 } };
    GcMesh mesh;

    CHECK(gc_build_garment_mesh(NULL, &g8, &cfg, &mesh) == GC_ERR_NULL, "null front");
    CHECK(gc_build_garment_mesh(&g8, NULL, &cfg, &mesh) == GC_ERR_NULL, "null back");
    CHECK(gc_build_garment_mesh(&g8, &g8, NULL, &mesh) == GC_ERR_NULL, "null cfg");
    CHECK(gc_build_garment_mesh(&g8, &g8, &cfg, NULL) == GC_ERR_NULL, "null out");
    CHECK(gc_build_garment_mesh(&gnull, &g8, &cfg, &mesh) == GC_ERR_NULL, "null rgba");
    CHECK(gc_build_mannequin_mesh(NULL) == GC_ERR_NULL, "mannequin null out");

    CHECK(gc_build_garment_mesh(&g7, &g7, &cfg, &mesh) == GC_ERR_DIM, "dim < 8");
    CHECK(gc_build_garment_mesh(&g65, &g65, &cfg, &mesh) == GC_ERR_DIM, "dim > 64");
    CHECK(gc_build_garment_mesh(&g8, &g12, &cfg, &mesh) == GC_ERR_MISMATCH, "mismatch");

    GcConfig bad_cfg = { -1, 0.024f, 128u, { 0, 0, 0 } };
    CHECK(gc_build_garment_mesh(&g8, &g8, &bad_cfg, &mesh) == GC_ERR_CATEGORY, "bad cat");
}

static void test_empty_and_solid_grids(void) {
    const uint32_t N = 16u;
    uint8_t front[16u * 16u * 4u];
    uint8_t back[16u * 16u * 4u];
    memset(front, 0, sizeof(front));
    memset(back, 0, sizeof(back));

    GcGrid gf = { N, N, front };
    GcGrid gb = { N, N, back };
    GcConfig cfg = { GC_CAT_TSHIRT, 0.024f, 128u, { 0, 0, 0 } };
    GcMesh mesh;

    CHECK(gc_build_garment_mesh(&gf, &gb, &cfg, &mesh) == GC_OK, "empty grid ok");
    CHECK(mesh.vertex_count == 0u && mesh.index_count == 0u, "empty grid zero mesh");
    gc_mesh_free(&mesh);
    gc_mesh_free(&mesh); /* double free safety */
    gc_mesh_free(NULL);  /* null free safety */

    /* Solid grid across all 3 categories */
    for (uint32_t i = 0u; i < N * N; ++i) {
        front[i * 4u + 0u] = 40u;
        front[i * 4u + 1u] = 100u;
        front[i * 4u + 2u] = 220u;
        front[i * 4u + 3u] = 255u;

        back[i * 4u + 0u] = 220u;
        back[i * 4u + 1u] = 80u;
        back[i * 4u + 2u] = 40u;
        back[i * 4u + 3u] = 255u;
    }

    int32_t cats[3] = { GC_CAT_TSHIRT, GC_CAT_HOODIE, GC_CAT_PANTS };
    for (int c = 0; c < 3; ++c) {
        cfg.category = cats[c];
        CHECK(gc_build_garment_mesh(&gf, &gb, &cfg, &mesh) == GC_OK, "solid grid ok");
        CHECK(mesh.vertex_count > 0u && mesh.index_count > 0u, "solid grid non-empty");
        validate_mesh_integrity(&mesh, "solid garment");

        GcAnchorBox box;
        gc_get_anchors(cats[c], &box);
        float min_x = 1e9f, max_x = -1e9f, min_y = 1e9f, max_y = -1e9f;
        for (uint32_t v = 0u; v < mesh.vertex_count; ++v) {
            float x = mesh.positions[v * 3u + 0u];
            float y = mesh.positions[v * 3u + 1u];
            if (x < min_x) min_x = x;
            if (x > max_x) max_x = x;
            if (y < min_y) min_y = y;
            if (y > max_y) max_y = y;
        }
        CHECK(approx(min_x, box.min_x, 1e-4f) && approx(max_x, box.max_x, 1e-4f), "solid x bounds");
        CHECK(approx(min_y, box.min_y, 1e-4f) && approx(max_y, box.max_y, 1e-4f), "solid y bounds");
        gc_mesh_free(&mesh);
    }
}

static void test_back_mirroring(void) {
    const uint32_t N = 8u;
    uint8_t front[8u * 8u * 4u];
    uint8_t back[8u * 8u * 4u];
    memset(front, 0, sizeof(front));
    memset(back, 0, sizeof(back));

    /* Put a single opaque pixel on the right side of the back photo (row 2, col 7).
       When mirrored, it must land at world column wc = 8 - 1 - 7 = 0 (min_x side). */
    size_t back_px = (2u * N + 7u) * 4u;
    back[back_px + 0u] = 250u;
    back[back_px + 1u] = 20u;
    back[back_px + 2u] = 30u;
    back[back_px + 3u] = 255u;

    GcGrid gf = { N, N, front };
    GcGrid gb = { N, N, back };
    GcConfig cfg = { GC_CAT_TSHIRT, 0.024f, 128u, { 0, 0, 0 } };
    GcMesh mesh;
    CHECK(gc_build_garment_mesh(&gf, &gb, &cfg, &mesh) == GC_OK, "mirror test ok");
    validate_mesh_integrity(&mesh, "mirror mesh");

    /* Single active cell: 2 cap faces + 4 * 2 side ridge faces = 10 quads = 40 verts, 60 indices. */
    CHECK(mesh.vertex_count == 40u, "single cell 40 verts");
    CHECK(mesh.index_count == 60u, "single cell 60 indices");

    float min_x = 1e9f, max_x = -1e9f;
    for (uint32_t v = 0u; v < mesh.vertex_count; ++v) {
        float x = mesh.positions[v * 3u + 0u];
        if (x < min_x) min_x = x;
        if (x > max_x) max_x = x;
    }
    CHECK(approx(min_x, -0.46f, 1e-4f), "mirrored back pixel on min_x edge");
    CHECK(max_x < -0.34f, "mirrored back pixel stays in left column");
    CHECK(mesh.colors[0] == 250u && mesh.colors[1] == 20u && mesh.colors[2] == 30u, "back fallback color on front");
    gc_mesh_free(&mesh);
}

static void test_mannequin_and_churn(void) {
    GcMesh mesh;
    for (int iter = 0; iter < 50; ++iter) {
        CHECK(gc_build_mannequin_mesh(&mesh) == GC_OK, "mannequin ok");
        CHECK(mesh.vertex_count == 13u * 24u, "mannequin 13 boxes * 24 verts");
        CHECK(mesh.index_count == 13u * 36u, "mannequin 13 boxes * 36 indices");

        if (iter == 0) {
            validate_mesh_integrity(&mesh, "mannequin");
            float min_y = 1e9f, max_y = -1e9f;
            for (uint32_t v = 0u; v < mesh.vertex_count; ++v) {
                float y = mesh.positions[v * 3u + 1u];
                if (y < min_y) min_y = y;
                if (y > max_y) max_y = y;
            }
            CHECK(approx(min_y, 0.0f, 1e-5f), "mannequin feet on y=0");
            CHECK(approx(max_y, 1.75f, 1e-5f), "mannequin height 1.75m");
        }
        gc_mesh_free(&mesh);
    }
}

int main(void) {
    test_version_and_anchors();
    test_error_codes();
    test_empty_and_solid_grids();
    test_back_mirroring();
    test_mannequin_and_churn();

    if (g_failures == 0) {
        printf("ALL CORE-C TESTS PASSED (version %s)\n", gc_version());
        return 0;
    }
    fprintf(stderr, "CORE-C TESTS FAILED: %d failure(s)\n", g_failures);
    return 1;
}
