// Regular lists use one 128-byte aligned record per primitive/tile pair.
// Start with 256 records per tile, promote dense bins into the spill area.
// Keep storage above positions and below the eight compact view caches.
#define TILES 80
#define ROWS 60
#define STRIDE 32
#define SMALL_BIN 256
#define LARGE_BIN 512
#define SCRATCH_SLOTS 25600
typedef struct {
  unsigned short counts[TILES];
  Command base[TILES];
  Command lists;
  unsigned next, overflow;
} Batch;

static void init_bins(Batch *batch) {
  batch->next = SMALL_BIN * TILES;
  batch->overflow = 0;
  for (int i = 0; i < TILES; i++) {
    batch->counts[i] = 0;
    batch->base[i] = batch->lists + i * SMALL_BIN * STRIDE;
  }
}

static Command reserve(Batch *batch, int tile) {
  unsigned i = batch->counts[tile];
  if (i == LARGE_BIN || (i == SMALL_BIN && batch->next + LARGE_BIN > SCRATCH_SLOTS)) {
    batch->overflow = 1;
    return 0;
  }
  if (i == SMALL_BIN) {
    Command dest = batch->lists + batch->next * STRIDE;
    for (unsigned j = 0; j < SMALL_BIN; j++)
      for (unsigned k = 0; k < 20; k++)
        dest[j * STRIDE + k] = batch->base[tile][j * STRIDE + k];
    batch->base[tile] = dest;
    batch->next += LARGE_BIN;
  }
  batch->counts[tile] = i + 1;
  return batch->base[tile] + i * STRIDE;
}

// The three signed edge functions are affine. If even the maximizing
// corner is outside, the triangle cannot cover a pixel in this tile.
static int outside(const uint32_t *p, int x0, int x1, int y0, int y1) {
  for (int i = 2; i < 11; i += 3) {
    int dx = (int)p[i+1], dy = (int)p[i+2];
    if ((int)p[i] + dx * (dx < 0 ? x0 : x1) + dy * (dy < 0 ? y0 : y1) < 0)
      return 1;
  }
  return 0;
}

static void distribute(Batch *batch, const uint32_t *p, int l, int r, int t, int b) {
  for (int y = t / ROWS; y <= b / ROWS; y++)
    for (int x = l / 128; x <= r / 128; x++) {
      int left = max2(0, l - x*128), top = max2(0, t - y*ROWS);
      int right = min2(127, r - x*128), bottom = min2(ROWS-1, b - y*ROWS);
      int ox = x*128 - (l & ~3), oy = y*ROWS - t;
      if ((left == 0 || top == 0 || right == 127 || bottom == ROWS-1) &&
          outside(p, ox + left, ox + right, oy + top, oy + bottom))
        continue;
      Command out = reserve(batch, y*8+x);
      if (!out) return;
      out[0] = p[0];
      out[1] = left | (top << 8) | (right << 16) | (bottom << 24);
      ox += left & ~3;
      oy += top;
#pragma GCC unroll 6
      for (int k = 2; k < 20; k += 3) {
        unsigned dx = p[k+1], dy = p[k+2];
        out[k] = p[k] + ox*dx + oy*dy;
        out[k+1] = dx;
        out[k+2] = dy;
      }
    }
}
