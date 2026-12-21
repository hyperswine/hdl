// 40 independent, ordered draw lists. Each 128 KiB slot holds up to
// 1,638 descriptors. The display buffers occupy the final two MiB.
#define TILES 40
#define SLOT_WORDS 32768
#define DISPLAY ((volatile uint32_t *)0x10003000u)
#define SETUP ((volatile uint32_t *)0x0c000000u)
typedef struct {
  unsigned counts[TILES], overflow, dsp, view, draws;
  Command lists;
} Batch;

// Shift the plane origin from the global bounding box to the clipped,
// four-pixel aligned tile origin. Quantize gradients only once per face.
static void distribute(Batch *batch, Command source, int l, int r, int t, int b) {
  for (int y = t / 120; y <= b / 120; y++)
    for (int x = l / 128; x <= r / 128; x++) {
      unsigned tile = y * 8 + x;
      unsigned index = batch->counts[tile]++;
      if (index >= SLOT_WORDS / 20) {
        batch->overflow = 1;
        return;
      }
      Command out = batch->lists + tile * SLOT_WORDS + index * 20;
      int left = max2(0, l - 128 * x), top = max2(0, t - 120 * y);
      int right = min2(127, r - 128 * x), bottom = min2(119, b - 120 * y);
      out[0] = source[0];
      out[1] = left | (top << 8) | (right << 16) | (bottom << 24);
      unsigned ox = x * 128 + (left & ~3) - (l & ~3);
      unsigned oy = y * 120 + top - t;
      for (int k = 2; k < 20; k += 3) {
        unsigned dx = source[k + 1], dy = source[k + 2];
        out[k] = source[k] + ox * dx + oy * dy;
        out[k + 1] = dx;
        out[k + 2] = dy;
      }
    }
}
