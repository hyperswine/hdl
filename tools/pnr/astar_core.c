/*
 * Native C99 CSR Routing Resource Graph + PathFinder A* / Clock Dijkstra core
 * for GW2A-18C (Tang Nano 20K).
 *
 * Compiled on demand by tools/pnr/native_router.py via:
 *   clang -O3 -shared -fPIC -o tools/pnr/_astar_core.dylib tools/pnr/astar_core.c
 */

#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include <math.h>

#define NODE_FLAG_GLOBAL     1
#define NODE_FLAG_POWER      2
#define NODE_FLAG_CLOCK      4

#define EDGE_FLAG_PASSTHROUGH_XD 1

typedef struct {
    float f;
    float g;
    int32_t node;
} HeapItem;

typedef struct {
    int32_t rows;
    int32_t cols;
    int32_t num_wires;
    int32_t num_nodes;
    int32_t num_edges;

    /* Wire metadata */
    float   *wire_delay;
    int8_t  *wire_intertile; /* 0=local, 1=src('0'), 2=seg('1'..'8') */
    int8_t  *wire_dir;       /* 0=N, 1=S, 2=E, 3=W */
    int8_t  *wire_len_idx;   /* 0=len1, 1=len2, 2=len8 */
    int8_t  *wire_num;       /* 0..9 */
    int8_t  *wire_seg;       /* 0..8 */
    uint8_t *wire_flags;
    int8_t  *wire_slot;      /* 0..5 for F0..5 / A0..D5, else -1 */
    int32_t  xd_wid[6];
    int32_t  src_wid_lut[4][3][10]; /* [dir][len_idx][num] -> canonical src wid */

    /* Open-addressing hash table: packed key ((r<<20)|(c<<14)|wid) -> node_id */
    uint64_t *ht_keys;
    int32_t  *ht_vals;
    uint32_t  ht_mask;

    /* Per-node metadata */
    int16_t *node_r;
    int16_t *node_c;
    uint8_t *node_flags;
    uint8_t *node_root_r;
    uint8_t *node_root_c;
    uint16_t *node_root_w;

    /* CSR edges */
    int32_t  *offsets;
    int32_t  *edge_dst;
    uint8_t  *edge_r;
    uint8_t  *edge_c;
    uint16_t *edge_src_w;
    uint16_t *edge_dst_w;
    float    *edge_delay;
    uint8_t  *edge_flags;

    /* PathFinder state */
    int32_t  *present_occ;
    float    *hist_cost;

    /* Reusable A* scratch with O(1) epoch reset */
    uint32_t  epoch;
    uint32_t *seen_epoch;
    float    *best_g;
    int32_t  *parent_node;
    int32_t  *parent_edge;

    HeapItem *heap;
    int32_t   heap_cap;
} RRGContext;

static inline uint64_t pack_key(int32_t r, int32_t c, int32_t wid) {
    return (((uint64_t)(uint32_t)r) << 24) | (((uint64_t)(uint32_t)c) << 16) | (uint64_t)(uint32_t)wid | (1ULL << 40);
}

static inline uint32_t hash64(uint64_t x) {
    x ^= x >> 30;
    x *= 0xbf58476d1ce4e5b9ULL;
    x ^= x >> 27;
    x *= 0x94d049bb133111ebULL;
    x ^= x >> 31;
    return (uint32_t)x;
}

static int32_t ht_find(const RRGContext *ctx, uint64_t key) {
    uint32_t idx = hash64(key) & ctx->ht_mask;
    while (1) {
        uint64_t k = ctx->ht_keys[idx];
        if (k == key) return ctx->ht_vals[idx];
        if (k == 0) return -1;
        idx = (idx + 1) & ctx->ht_mask;
    }
}

static void ht_put(RRGContext *ctx, uint64_t key, int32_t val) {
    uint32_t idx = hash64(key) & ctx->ht_mask;
    while (1) {
        uint64_t k = ctx->ht_keys[idx];
        if (k == 0 || k == key) {
            ctx->ht_keys[idx] = key;
            ctx->ht_vals[idx] = val;
            return;
        }
        idx = (idx + 1) & ctx->ht_mask;
    }
}

/* Exact GW2A-18C intertile source canonicalization (matches apycula.tracing.source_intertile_wire) */
static inline void canonical_tile_wire(
    const RRGContext *ctx, int32_t r, int32_t c, int32_t wid,
    int32_t *out_r, int32_t *out_c, int32_t *out_wid
) {
    if (ctx->wire_intertile[wid] == 2) {
        static const int8_t uturn_dir[4] = {1, 0, 3, 2}; /* N<->S, E<->W */
        static const int8_t dr_dir[4]    = {-1, 1, 0, 0};
        static const int8_t dc_dir[4]    = {0, 0, 1, -1};

        int8_t dir = ctx->wire_dir[wid];
        int8_t rev = uturn_dir[dir];
        int8_t seg = ctx->wire_seg[wid];
        int32_t tr = r + (int32_t)dr_dir[rev] * (int32_t)seg;
        int32_t tc = c + (int32_t)dc_dir[rev] * (int32_t)seg;

        int8_t rdir = rev;
        if (tr < 0) {
            tr = -1 - tr;
            rdir = uturn_dir[rdir];
        }
        if (tc < 0) {
            tc = -1 - tc;
            rdir = uturn_dir[rdir];
        }
        if (tr > ctx->rows - 1) {
            tr = 2 * ctx->rows - 1 - tr;
            rdir = uturn_dir[rdir];
        }
        if (tc > ctx->cols - 1) {
            tc = 2 * ctx->cols - 1 - tc;
            rdir = uturn_dir[rdir];
        }
        int8_t true_dir = uturn_dir[rdir];
        int32_t sw = ctx->src_wid_lut[true_dir][ctx->wire_len_idx[wid]][ctx->wire_num[wid]];
        if (sw >= 0) {
            *out_r = tr;
            *out_c = tc;
            *out_wid = sw;
            return;
        }
    }
    *out_r = r;
    *out_c = c;
    *out_wid = wid;
}

static int32_t get_or_create_node(
    RRGContext *ctx, int32_t r, int32_t c, int32_t wid, int32_t *cap_nodes
) {
    /* First check direct key (handles db.nodes members immediately) */
    uint64_t k0 = pack_key(r, c, wid);
    int32_t nid = ht_find(ctx, k0);
    if (nid >= 0) return nid;

    int32_t cr, cc, cw;
    canonical_tile_wire(ctx, r, c, wid, &cr, &cc, &cw);
    uint64_t ck = pack_key(cr, cc, cw);
    nid = ht_find(ctx, ck);
    if (nid >= 0) return nid;

    if (ctx->num_nodes >= *cap_nodes) {
        int32_t ncap = (*cap_nodes) * 2;
        ctx->node_r      = (int16_t *)realloc(ctx->node_r, (size_t)ncap * sizeof(int16_t));
        ctx->node_c      = (int16_t *)realloc(ctx->node_c, (size_t)ncap * sizeof(int16_t));
        ctx->node_flags  = (uint8_t *)realloc(ctx->node_flags, (size_t)ncap * sizeof(uint8_t));
        ctx->node_root_r = (uint8_t *)realloc(ctx->node_root_r, (size_t)ncap * sizeof(uint8_t));
        ctx->node_root_c = (uint8_t *)realloc(ctx->node_root_c, (size_t)ncap * sizeof(uint8_t));
        ctx->node_root_w = (uint16_t *)realloc(ctx->node_root_w, (size_t)ncap * sizeof(uint16_t));
        *cap_nodes = ncap;
    }

    nid = ctx->num_nodes++;
    ctx->node_r[nid]      = (int16_t)cr;
    ctx->node_c[nid]      = (int16_t)cc;
    ctx->node_flags[nid]  = ctx->wire_flags[cw];
    ctx->node_root_r[nid] = (uint8_t)cr;
    ctx->node_root_c[nid] = (uint8_t)cc;
    ctx->node_root_w[nid] = (uint16_t)cw;
    ht_put(ctx, ck, nid);
    return nid;
}

int32_t rrg_lookup_node(const RRGContext *ctx, int32_t r, int32_t c, int32_t wid) {
    int32_t nid = ht_find(ctx, pack_key(r, c, wid));
    if (nid >= 0) return nid;
    int32_t cr, cc, cw;
    canonical_tile_wire(ctx, r, c, wid, &cr, &cc, &cw);
    return ht_find(ctx, pack_key(cr, cc, cw));
}

RRGContext *rrg_create(
    int32_t rows, int32_t cols, int32_t num_wires,
    const float *wire_delay,
    const int8_t *wire_intertile,
    const int8_t *wire_dir,
    const int8_t *wire_len_idx,
    const int8_t *wire_num,
    const int8_t *wire_seg,
    const uint8_t *wire_flags,
    const int8_t *wire_slot,
    const int32_t *xd_wid,
    const int32_t *src_wid_lut_flat, /* 4*3*10 = 120 */
    int32_t num_dbnodes,
    const int32_t *dbnode_offsets,   /* num_dbnodes + 1 */
    const uint8_t *dbnode_r,
    const uint8_t *dbnode_c,
    const uint16_t *dbnode_w,
    int32_t num_templates,
    const int32_t *tpl_offsets,      /* num_templates + 1 */
    const uint16_t *tpl_src_w,
    const uint16_t *tpl_dst_w,
    const int32_t *grid_tpl,         /* rows * cols */
    const uint8_t *occupied_luts,    /* rows * cols bitmask (bits 0..5) */
    const uint8_t *has_clb_xd        /* rows * cols (1 if tile has DFF0..5) */
) {
    (void)num_templates;
    RRGContext *ctx = (RRGContext *)calloc(1, sizeof(RRGContext));
    ctx->rows = rows;
    ctx->cols = cols;
    ctx->num_wires = num_wires;

    ctx->wire_delay     = (float *)malloc((size_t)num_wires * sizeof(float));
    ctx->wire_intertile = (int8_t *)malloc((size_t)num_wires * sizeof(int8_t));
    ctx->wire_dir       = (int8_t *)malloc((size_t)num_wires * sizeof(int8_t));
    ctx->wire_len_idx   = (int8_t *)malloc((size_t)num_wires * sizeof(int8_t));
    ctx->wire_num       = (int8_t *)malloc((size_t)num_wires * sizeof(int8_t));
    ctx->wire_seg       = (int8_t *)malloc((size_t)num_wires * sizeof(int8_t));
    ctx->wire_flags     = (uint8_t *)malloc((size_t)num_wires * sizeof(uint8_t));
    ctx->wire_slot      = (int8_t *)malloc((size_t)num_wires * sizeof(int8_t));

    memcpy(ctx->wire_delay, wire_delay, (size_t)num_wires * sizeof(float));
    memcpy(ctx->wire_intertile, wire_intertile, (size_t)num_wires * sizeof(int8_t));
    memcpy(ctx->wire_dir, wire_dir, (size_t)num_wires * sizeof(int8_t));
    memcpy(ctx->wire_len_idx, wire_len_idx, (size_t)num_wires * sizeof(int8_t));
    memcpy(ctx->wire_num, wire_num, (size_t)num_wires * sizeof(int8_t));
    memcpy(ctx->wire_seg, wire_seg, (size_t)num_wires * sizeof(int8_t));
    memcpy(ctx->wire_flags, wire_flags, (size_t)num_wires * sizeof(uint8_t));
    memcpy(ctx->wire_slot, wire_slot, (size_t)num_wires * sizeof(int8_t));
    memcpy(ctx->xd_wid, xd_wid, 6 * sizeof(int32_t));
    memcpy(ctx->src_wid_lut, src_wid_lut_flat, 120 * sizeof(int32_t));

    /* Hash table sized for ~1M entries (2^21 = 2,097,152 slots, ~24 MB) */
    uint32_t ht_size = 1U << 21;
    ctx->ht_mask = ht_size - 1;
    ctx->ht_keys = (uint64_t *)calloc(ht_size, sizeof(uint64_t));
    ctx->ht_vals = (int32_t *)malloc(ht_size * sizeof(int32_t));

    int32_t cap_nodes = 400000;
    ctx->node_r      = (int16_t *)malloc((size_t)cap_nodes * sizeof(int16_t));
    ctx->node_c      = (int16_t *)malloc((size_t)cap_nodes * sizeof(int16_t));
    ctx->node_flags  = (uint8_t *)malloc((size_t)cap_nodes * sizeof(uint8_t));
    ctx->node_root_r = (uint8_t *)malloc((size_t)cap_nodes * sizeof(uint8_t));
    ctx->node_root_c = (uint8_t *)malloc((size_t)cap_nodes * sizeof(uint8_t));
    ctx->node_root_w = (uint16_t *)malloc((size_t)cap_nodes * sizeof(uint16_t));

    /* 1. Register db.nodes first */
    for (int32_t i = 0; i < num_dbnodes; i++) {
        int32_t s = dbnode_offsets[i];
        int32_t e = dbnode_offsets[i + 1];
        if (s >= e) continue;
        int32_t nid = ctx->num_nodes++;
        int32_t sr = 0, sc = 0;
        for (int32_t k = s; k < e; k++) {
            sr += dbnode_r[k];
            sc += dbnode_c[k];
            ht_put(ctx, pack_key(dbnode_r[k], dbnode_c[k], dbnode_w[k]), nid);
        }
        ctx->node_r[nid]      = (int16_t)(sr / (e - s));
        ctx->node_c[nid]      = (int16_t)(sc / (e - s));
        ctx->node_flags[nid]  = NODE_FLAG_GLOBAL | NODE_FLAG_CLOCK;
        ctx->node_root_r[nid] = dbnode_r[s];
        ctx->node_root_c[nid] = dbnode_c[s];
        ctx->node_root_w[nid] = dbnode_w[s];
    }

    /* 2. Pass 1: discover all canonical nodes and count outgoing edges per node */
    int32_t *deg_cap = (int32_t *)calloc((size_t)cap_nodes, sizeof(int32_t));
    int32_t deg_size = cap_nodes;

    #define ENSURE_DEG(N) do { \
        if ((N) >= deg_size) { \
            int32_t old = deg_size; \
            while (deg_size <= (N)) deg_size *= 2; \
            deg_cap = (int32_t *)realloc(deg_cap, (size_t)deg_size * sizeof(int32_t)); \
            memset(deg_cap + old, 0, (size_t)(deg_size - old) * sizeof(int32_t)); \
        } \
    } while (0)

    for (int32_t r = 0; r < rows; r++) {
        for (int32_t c = 0; c < cols; c++) {
            int32_t tidx = r * cols + c;
            int32_t tpl = grid_tpl[tidx];
            int32_t s = tpl_offsets[tpl];
            int32_t e = tpl_offsets[tpl + 1];
            for (int32_t k = s; k < e; k++) {
                int32_t sw = tpl_src_w[k];
                int32_t dw = tpl_dst_w[k];
                int32_t u = get_or_create_node(ctx, r, c, sw, &cap_nodes);
                int32_t v = get_or_create_node(ctx, r, c, dw, &cap_nodes);
                if (u != v) {
                    ENSURE_DEG(u);
                    deg_cap[u]++;
                }
            }
            /* Direct F0..F5 -> XD0..XD5 and free-LUT A..D -> XD0..XD5 */
            if (has_clb_xd[tidx]) {
                uint8_t occ_mask = occupied_luts[tidx];
                for (int32_t w = 0; w < num_wires; w++) {
                    int8_t sl = ctx->wire_slot[w];
                    if (sl < 0 || sl > 5) continue;
                    uint8_t wf = ctx->wire_flags[w];
                    int is_f = (wf & 8) != 0;
                    int is_ad = (wf & 16) != 0;
                    if (is_f || (is_ad && ((occ_mask & (1U << sl)) == 0))) {
                        int32_t u = get_or_create_node(ctx, r, c, w, &cap_nodes);
                        int32_t v = get_or_create_node(ctx, r, c, ctx->xd_wid[sl], &cap_nodes);
                        if (u != v) {
                            ENSURE_DEG(u);
                            deg_cap[u]++;
                        }
                    }
                }
            }
        }
    }
    #undef ENSURE_DEG

    int32_t N = ctx->num_nodes;
    ctx->offsets = (int32_t *)malloc((size_t)(N + 1) * sizeof(int32_t));
    int32_t total_edges = 0;
    for (int32_t i = 0; i < N; i++) {
        ctx->offsets[i] = total_edges;
        total_edges += (i < deg_size) ? deg_cap[i] : 0;
    }
    ctx->offsets[N] = total_edges;
    ctx->num_edges = total_edges;

    ctx->edge_dst   = (int32_t *)malloc((size_t)total_edges * sizeof(int32_t));
    ctx->edge_r     = (uint8_t *)malloc((size_t)total_edges * sizeof(uint8_t));
    ctx->edge_c     = (uint8_t *)malloc((size_t)total_edges * sizeof(uint8_t));
    ctx->edge_src_w = (uint16_t *)malloc((size_t)total_edges * sizeof(uint16_t));
    ctx->edge_dst_w = (uint16_t *)malloc((size_t)total_edges * sizeof(uint16_t));
    ctx->edge_delay = (float *)malloc((size_t)total_edges * sizeof(float));
    ctx->edge_flags = (uint8_t *)malloc((size_t)total_edges * sizeof(uint8_t));

    int32_t *cursor = (int32_t *)malloc((size_t)N * sizeof(int32_t));
    memcpy(cursor, ctx->offsets, (size_t)N * sizeof(int32_t));

    /* 3. Pass 2: fill CSR arrays */
    for (int32_t r = 0; r < rows; r++) {
        for (int32_t c = 0; c < cols; c++) {
            int32_t tidx = r * cols + c;
            int32_t tpl = grid_tpl[tidx];
            int32_t s = tpl_offsets[tpl];
            int32_t e = tpl_offsets[tpl + 1];
            for (int32_t k = s; k < e; k++) {
                int32_t sw = tpl_src_w[k];
                int32_t dw = tpl_dst_w[k];
                int32_t u = rrg_lookup_node(ctx, r, c, sw);
                int32_t v = rrg_lookup_node(ctx, r, c, dw);
                if (u >= 0 && v >= 0 && u != v) {
                    int32_t pos = cursor[u]++;
                    ctx->edge_dst[pos]   = v;
                    ctx->edge_r[pos]     = (uint8_t)r;
                    ctx->edge_c[pos]     = (uint8_t)c;
                    ctx->edge_src_w[pos] = (uint16_t)sw;
                    ctx->edge_dst_w[pos] = (uint16_t)dw;
                    ctx->edge_delay[pos] = ctx->wire_delay[dw];
                    ctx->edge_flags[pos] = 0;
                }
            }
            if (has_clb_xd[tidx]) {
                uint8_t occ_mask = occupied_luts[tidx];
                for (int32_t w = 0; w < num_wires; w++) {
                    int8_t sl = ctx->wire_slot[w];
                    if (sl < 0 || sl > 5) continue;
                    uint8_t wf = ctx->wire_flags[w];
                    int is_f = (wf & 8) != 0;
                    int is_ad = (wf & 16) != 0;
                    if (is_f || (is_ad && ((occ_mask & (1U << sl)) == 0))) {
                        int32_t xdw = ctx->xd_wid[sl];
                        int32_t u = rrg_lookup_node(ctx, r, c, w);
                        int32_t v = rrg_lookup_node(ctx, r, c, xdw);
                        if (u >= 0 && v >= 0 && u != v) {
                            int32_t pos = cursor[u]++;
                            ctx->edge_dst[pos]   = v;
                            ctx->edge_r[pos]     = (uint8_t)r;
                            ctx->edge_c[pos]     = (uint8_t)c;
                            ctx->edge_src_w[pos] = (uint16_t)w;
                            ctx->edge_dst_w[pos] = (uint16_t)xdw;
                            ctx->edge_delay[pos] = is_f ? 0.0f : 0.58f;
                            ctx->edge_flags[pos] = is_f ? 0 : EDGE_FLAG_PASSTHROUGH_XD;
                        }
                    }
                }
            }
        }
    }

    free(deg_cap);
    free(cursor);

    /* Allocate PathFinder & A* scratch arrays */
    ctx->present_occ = (int32_t *)calloc((size_t)N, sizeof(int32_t));
    ctx->hist_cost   = (float *)calloc((size_t)N, sizeof(float));
    ctx->epoch       = 1;
    ctx->seen_epoch  = (uint32_t *)calloc((size_t)N, sizeof(uint32_t));
    ctx->best_g      = (float *)malloc((size_t)N * sizeof(float));
    ctx->parent_node = (int32_t *)malloc((size_t)N * sizeof(int32_t));
    ctx->parent_edge = (int32_t *)malloc((size_t)N * sizeof(int32_t));
    ctx->heap_cap    = 65536;
    ctx->heap        = (HeapItem *)malloc((size_t)ctx->heap_cap * sizeof(HeapItem));
    return ctx;
}

void rrg_destroy(RRGContext *ctx) {
    if (!ctx) return;
    free(ctx->wire_delay);
    free(ctx->wire_intertile);
    free(ctx->wire_dir);
    free(ctx->wire_len_idx);
    free(ctx->wire_num);
    free(ctx->wire_seg);
    free(ctx->wire_flags);
    free(ctx->wire_slot);
    free(ctx->ht_keys);
    free(ctx->ht_vals);
    free(ctx->node_r);
    free(ctx->node_c);
    free(ctx->node_flags);
    free(ctx->node_root_r);
    free(ctx->node_root_c);
    free(ctx->node_root_w);
    free(ctx->offsets);
    free(ctx->edge_dst);
    free(ctx->edge_r);
    free(ctx->edge_c);
    free(ctx->edge_src_w);
    free(ctx->edge_dst_w);
    free(ctx->edge_delay);
    free(ctx->edge_flags);
    free(ctx->present_occ);
    free(ctx->hist_cost);
    free(ctx->seen_epoch);
    free(ctx->best_g);
    free(ctx->parent_node);
    free(ctx->parent_edge);
    free(ctx->heap);
    free(ctx);
}

int32_t rrg_num_nodes(const RRGContext *ctx) { return ctx->num_nodes; }
int32_t rrg_num_edges(const RRGContext *ctx) { return ctx->num_edges; }

void rrg_node_pos(const RRGContext *ctx, int32_t nid, int32_t *out_r, int32_t *out_c) {
    *out_r = ctx->node_r[nid];
    *out_c = ctx->node_c[nid];
}

void rrg_node_root(const RRGContext *ctx, int32_t nid, int32_t *out_r, int32_t *out_c, int32_t *out_w) {
    *out_r = ctx->node_root_r[nid];
    *out_c = ctx->node_root_c[nid];
    *out_w = ctx->node_root_w[nid];
}

void rrg_edge_info(
    const RRGContext *ctx, int32_t eid,
    int32_t *out_dst, int32_t *out_r, int32_t *out_c,
    int32_t *out_sw, int32_t *out_dw, float *out_delay
) {
    *out_dst   = ctx->edge_dst[eid];
    *out_r     = ctx->edge_r[eid];
    *out_c     = ctx->edge_c[eid];
    *out_sw    = ctx->edge_src_w[eid];
    *out_dw    = ctx->edge_dst_w[eid];
    *out_delay = ctx->edge_delay[eid];
}

void rrg_edge_dst_delay(const RRGContext *ctx, int32_t eid, int32_t *out_dst, float *out_delay) {
    *out_dst = ctx->edge_dst[eid];
    *out_delay = ctx->edge_delay[eid];
}

void pf_add_occ(RRGContext *ctx, const int32_t *nodes, int32_t count) {
    for (int32_t i = 0; i < count; i++) {
        int32_t n = nodes[i];
        if ((ctx->node_flags[n] & NODE_FLAG_POWER) == 0) {
            ctx->present_occ[n]++;
        }
    }
}

void pf_sub_occ(RRGContext *ctx, const int32_t *nodes, int32_t count) {
    for (int32_t i = 0; i < count; i++) {
        int32_t n = nodes[i];
        if ((ctx->node_flags[n] & NODE_FLAG_POWER) == 0) {
            if (ctx->present_occ[n] > 0) ctx->present_occ[n]--;
        }
    }
}

int32_t pf_count_overflow(const RRGContext *ctx) {
    int32_t ov = 0;
    for (int32_t i = 0; i < ctx->num_nodes; i++) {
        if (ctx->present_occ[i] > 1) ov += (ctx->present_occ[i] - 1);
    }
    return ov;
}

int32_t pf_update_hist(RRGContext *ctx, float h_fac) {
    int32_t ov = 0;
    for (int32_t i = 0; i < ctx->num_nodes; i++) {
        int32_t occ = ctx->present_occ[i];
        if (occ > 1) {
            int32_t ex = occ - 1;
            ctx->hist_cost[i] += h_fac * (float)ex;
            ov += ex;
        }
    }
    return ov;
}

int32_t pf_net_is_congested(const RRGContext *ctx, const int32_t *nodes, int32_t count) {
    for (int32_t i = 0; i < count; i++) {
        if (ctx->present_occ[nodes[i]] > 1) return 1;
    }
    return 0;
}

static inline void heap_push(RRGContext *ctx, int32_t *hsize, float f, float g, int32_t node) {
    int32_t sz = *hsize;
    if (sz >= ctx->heap_cap) {
        ctx->heap_cap *= 2;
        ctx->heap = (HeapItem *)realloc(ctx->heap, (size_t)ctx->heap_cap * sizeof(HeapItem));
    }
    int32_t i = sz++;
    while (i > 0) {
        int32_t p = (i - 1) >> 1;
        if (ctx->heap[p].f <= f) break;
        ctx->heap[i] = ctx->heap[p];
        i = p;
    }
    ctx->heap[i].f = f;
    ctx->heap[i].g = g;
    ctx->heap[i].node = node;
    *hsize = sz;
}

static inline HeapItem heap_pop(RRGContext *ctx, int32_t *hsize) {
    HeapItem top = ctx->heap[0];
    int32_t sz = --(*hsize);
    if (sz > 0) {
        HeapItem last = ctx->heap[sz];
        int32_t i = 0;
        while (1) {
            int32_t l = (i << 1) + 1;
            if (l >= sz) break;
            int32_t r = l + 1;
            int32_t best = (r < sz && ctx->heap[r].f < ctx->heap[l].f) ? r : l;
            if (last.f <= ctx->heap[best].f) break;
            ctx->heap[i] = ctx->heap[best];
            i = best;
        }
        ctx->heap[i] = last;
    }
    return top;
}

static inline void next_epoch(RRGContext *ctx) {
    ctx->epoch++;
    if (ctx->epoch == 0) {
        memset(ctx->seen_epoch, 0, (size_t)ctx->num_nodes * sizeof(uint32_t));
        ctx->epoch = 1;
    }
}

/*
 * Timing-driven PathFinder A* from `starts[0..n_starts-1]` to `sink`.
 * - `start_g` (optional): initial g-cost for each start node (e.g. crit * tree_delay[s])
 *   to prevent high-criticality sinks from daisy-chaining onto slow Steiner branches.
 * - `crit`: criticality in [0.0, 0.96] blending raw delay vs. congestion-penalized delay.
 * - `out_start_node` (optional): receives the exact start node from which the path branched.
 * Writes edge IDs along the path (in source->sink order) into `out_edges`.
 * Returns number of edges (>= 0), or -1 if unreachable within max_expansions.
 */
int32_t pf_astar_sink(
    RRGContext *ctx,
    const int32_t *starts, const float *start_g, int32_t n_starts,
    int32_t sink,
    float p_fac, float crit, float h_weight, float tile_cost,
    int32_t min_r, int32_t max_r, int32_t min_c, int32_t max_c,
    int32_t use_bbox, int32_t allow_xd, int32_t max_expansions,
    int32_t *out_edges, int32_t max_out,
    int32_t *out_start_node
) {
    next_epoch(ctx);
    uint32_t ep = ctx->epoch;
    int32_t dst_r = ctx->node_r[sink];
    int32_t dst_c = ctx->node_c[sink];
    int32_t hsize = 0;

    if (crit < 0.0f) crit = 0.0f;
    if (crit > 0.96f) crit = 0.96f;
    float one_minus_crit = 1.0f - crit;

    for (int32_t i = 0; i < n_starts; i++) {
        int32_t s = starts[i];
        if (s == sink) {
            if (out_start_node) *out_start_node = s;
            return 0;
        }
        float g0 = start_g ? start_g[i] : 0.0f;
        if (ctx->seen_epoch[s] != ep || g0 < ctx->best_g[s]) {
            ctx->seen_epoch[s] = ep;
            ctx->best_g[s] = g0;
            ctx->parent_node[s] = -1;
            ctx->parent_edge[s] = -1;
            float h = 0.0f;
            if (h_weight > 0.0f && ((ctx->node_flags[s] & NODE_FLAG_GLOBAL) == 0)) {
                int32_t dr = abs((int)ctx->node_r[s] - (int)dst_r);
                int32_t dc = abs((int)ctx->node_c[s] - (int)dst_c);
                h = (float)(dr + dc) * tile_cost * h_weight;
            }
            heap_push(ctx, &hsize, g0 + h, g0, s);
        }
    }

    int32_t exp = 0;
    const int32_t *offsets = ctx->offsets;
    const int32_t *edge_dst = ctx->edge_dst;
    const float *edge_delay = ctx->edge_delay;
    const uint8_t *edge_flags = ctx->edge_flags;
    const int32_t *present_occ = ctx->present_occ;
    const float *hist_cost = ctx->hist_cost;
    const uint8_t *node_flags = ctx->node_flags;
    const int16_t *node_r = ctx->node_r;
    const int16_t *node_c = ctx->node_c;

    while (hsize > 0 && exp < max_expansions) {
        HeapItem cur = heap_pop(ctx, &hsize);
        int32_t u = cur.node;
        if (cur.g > ctx->best_g[u]) continue;
        if (u == sink) {
            /* Backtrack into out_edges */
            int32_t len = 0;
            int32_t n = sink;
            while (ctx->parent_edge[n] >= 0) {
                if (len >= max_out) return -2;
                out_edges[len++] = ctx->parent_edge[n];
                n = ctx->parent_node[n];
            }
            if (out_start_node) *out_start_node = n;
            /* Reverse in place */
            for (int32_t i = 0; i < len / 2; i++) {
                int32_t tmp = out_edges[i];
                out_edges[i] = out_edges[len - 1 - i];
                out_edges[len - 1 - i] = tmp;
            }
            return len;
        }

        exp++;
        int32_t es = offsets[u];
        int32_t ee = offsets[u + 1];
        for (int32_t e = es; e < ee; e++) {
            uint8_t ef = edge_flags[e];
            if (!allow_xd && (ef & EDGE_FLAG_PASSTHROUGH_XD)) continue;
            int32_t v = edge_dst[e];
            if (use_bbox && v != sink && ((node_flags[v] & NODE_FLAG_GLOBAL) == 0)) {
                int32_t vr = node_r[v];
                int32_t vc = node_c[v];
                if (vr < min_r || vr > max_r || vc < min_c || vc > max_c) continue;
            }
            float base = edge_delay[e];
            if (base < 0.02f) base = 0.02f;
            if (ef & EDGE_FLAG_PASSTHROUGH_XD) base += 0.45f;

            float cong = (1.0f + hist_cost[v]) * (1.0f + p_fac * (float)present_occ[v]);
            float step = crit * base + one_minus_crit * base * cong;
            float ng = cur.g + step;
            if (ctx->seen_epoch[v] != ep || ng < ctx->best_g[v]) {
                ctx->seen_epoch[v] = ep;
                ctx->best_g[v] = ng;
                ctx->parent_node[v] = u;
                ctx->parent_edge[v] = e;
                float h = 0.0f;
                if (h_weight > 0.0f && ((node_flags[v] & NODE_FLAG_GLOBAL) == 0)) {
                    int32_t dr = abs((int)node_r[v] - (int)dst_r);
                    int32_t dc = abs((int)node_c[v] - (int)dst_c);
                    h = (float)(dr + dc) * tile_cost * h_weight;
                }
                heap_push(ctx, &hsize, ng + h, ng, v);
            }
        }
    }
    return -1;
}

/*
 * Single-pass multi-target Dijkstra over global clock spine/branch nodes.
 * Writes unique edges of the union tree into `out_edges` and returns count.
 */
int32_t pf_dijkstra_clock(
    RRGContext *ctx,
    int32_t start_node,
    const int32_t *sinks, int32_t n_sinks,
    float p_fac, int32_t max_expansions,
    int32_t *out_edges, int32_t max_out
) {
    next_epoch(ctx);
    uint32_t ep = ctx->epoch;

    /* Mark target sinks in a temporary array or bitset? Use seen_epoch + a second pass:
       simpler: allocate a small uint8 target flag array of size num_nodes (calloc ~250KB, <0.1ms) */
    uint8_t *is_target = (uint8_t *)calloc((size_t)ctx->num_nodes, sizeof(uint8_t));
    int32_t remaining = 0;
    for (int32_t i = 0; i < n_sinks; i++) {
        int32_t s = sinks[i];
        if (s != start_node && !is_target[s]) {
            is_target[s] = 1;
            remaining++;
        }
    }
    if (remaining == 0) {
        free(is_target);
        return 0;
    }

    int32_t hsize = 0;
    ctx->seen_epoch[start_node] = ep;
    ctx->best_g[start_node] = 0.0f;
    ctx->parent_node[start_node] = -1;
    ctx->parent_edge[start_node] = -1;
    heap_push(ctx, &hsize, 0.0f, 0.0f, start_node);

    int32_t exp = 0;
    while (hsize > 0 && remaining > 0 && exp < max_expansions) {
        HeapItem cur = heap_pop(ctx, &hsize);
        int32_t u = cur.node;
        if (cur.g > ctx->best_g[u]) continue;
        if (is_target[u] == 1) {
            is_target[u] = 2; /* reached */
            remaining--;
            if (remaining == 0) break;
        }
        exp++;
        int32_t es = ctx->offsets[u];
        int32_t ee = ctx->offsets[u + 1];
        for (int32_t e = es; e < ee; e++) {
            if (ctx->edge_flags[e] & EDGE_FLAG_PASSTHROUGH_XD) continue;
            int32_t v = ctx->edge_dst[e];
            if (!is_target[v] && ((ctx->node_flags[v] & (NODE_FLAG_GLOBAL | NODE_FLAG_CLOCK)) == 0)) {
                continue;
            }
            float base = ctx->edge_delay[e];
            if (base < 0.02f) base = 0.02f;
            float ng = cur.g + base * (1.0f + ctx->hist_cost[v]) * (1.0f + p_fac * (float)ctx->present_occ[v]);
            if (ctx->seen_epoch[v] != ep || ng < ctx->best_g[v]) {
                ctx->seen_epoch[v] = ep;
                ctx->best_g[v] = ng;
                ctx->parent_node[v] = u;
                ctx->parent_edge[v] = e;
                heap_push(ctx, &hsize, ng, ng, v);
            }
        }
    }

    /* Collect unique edges of all reached sinks */
    uint8_t *emitted = (uint8_t *)calloc((size_t)ctx->num_nodes, sizeof(uint8_t));
    int32_t out_len = 0;
    for (int32_t i = 0; i < n_sinks; i++) {
        int32_t s = sinks[i];
        if (is_target[s] != 2) continue;
        int32_t n = s;
        while (ctx->parent_edge[n] >= 0 && !emitted[n]) {
            emitted[n] = 1;
            if (out_len < max_out) {
                out_edges[out_len++] = ctx->parent_edge[n];
            }
            n = ctx->parent_node[n];
        }
    }

    free(emitted);
    free(is_target);
    return out_len;
}
