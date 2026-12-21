// The scratch lists are rebuilt for arbitrary poses. Eight fixed-camera
// caches occupy 256 KiB each at 0x80400000. Invalidate them on every load.
typedef struct {
  Batch batch;
  unsigned valid;
} Pipeline;

static Command slot(unsigned v) { return SDRAM + 0x100000 + v*65536; }

static void tile_draw(Batch *batch, unsigned t, unsigned mode) {
  GPU[1] = (uintptr_t)batch->base[t];
  GPU[0] = batch->counts[t] | mode;
  wait_gpu();
}

// Optional visibility pass for a static camera. Both colour banks hold
// the winning triangle ID, with zero reserved for background. Rebuild
// conservative screen bounds for each winner, preserving submission order.
// No output pixels or depth samples are retained by the cache.
static int compact(Batch *batch) {
  unsigned bounds[LARGE_BIN+1];
  Command header = slot(batch->view);
  unsigned next = 3;
  for (unsigned tile = 0; tile < TILES; tile++) {
    unsigned count = batch->counts[tile];
    header[tile] = 0;
    if (!count) continue;
    tile_draw(batch, tile, 2u << 16);
    for (unsigned i = 1; i <= count; i++)
      bounds[i] = 0x0000ffff;
    for (unsigned y = 0; y < ROWS; y++)
      for (unsigned x = 0; x < 128; x++) {
        GPU[2] = y*128+x;
        unsigned id = GPU[2];
        if (!id) continue;
        if (id > count) return 0;
        unsigned box = bounds[id];
        int l = min2(box & 255, x), t = min2((box >> 8) & 255, y);
        int r = max2((box >> 16) & 255, x), b = max2(box >> 24, y);
        bounds[id] = l | (t << 8) | (r << 16) | (b << 24);
      }
    unsigned start = next;
    for (unsigned i = 0; i < count; i++) {
      unsigned box = bounds[count - i];
      if (box == 0x0000ffff) continue;
      if (next >= 2048) return 0;
      Command in = batch->base[tile] + i*STRIDE;
      Command out = header + next++ * STRIDE;
      unsigned old = in[1];
      unsigned ox = (box & 124) - (old & 124);
      unsigned oy = ((box >> 8) & 255) - ((old >> 8) & 255);
      out[0] = in[0];
      out[1] = box;
      for (int k = 2; k < 20; k += 3) {
        unsigned dx = in[k+1], dy = in[k+2];
        out[k] = in[k] + dx * ox + dy * oy;
        out[k+1] = dx;
        out[k+2] = dy;
      }
    }
    header[tile] = next - start;
  }
  header[TILES] = batch->draws;
  return 1;
}

static void select_cache(Batch *batch, unsigned v) {
  Command header = slot(v), p = header + 3*STRIDE;
  for (unsigned t = 0; t < TILES; t++) {
    batch->counts[t] = header[t];
    batch->base[t] = p;
    p += header[t]*STRIDE;
  }
  batch->draws = header[TILES];
  batch->view = v;
}

// Alternate buffers on every tile. Rendering the next tile can proceed
// immediately after launching the current copy. Queue depth is one, so
// wait for the prior DMA only when handing off a newly finished tile.
static unsigned frame(Batch *batch, unsigned dest, int serial) {
  unsigned commands = 0;
  for (unsigned tile = 0; tile < TILES; tile++) {
    unsigned bank = tile & 1;
    tile_draw(batch, tile, bank << 16);
    commands += batch->counts[tile];
    while (DISPLAY[0] & 1) {}
    DISPLAY[1] = (bank << 14) | (dest << 13) | ((tile/8*ROWS) << 3) | (tile%8);
    if (serial)
      while (DISPLAY[0] & 1) {}
  }
  while (DISPLAY[0] & 1) {}
  return commands;
}

static int wait_page(unsigned shift, unsigned page) {
  unsigned t = TICKS;
  while (((DISPLAY[0] >> shift) & 3) != (2 | page))
    if (TICKS - t > DEVICE_MHZ * 100000u) return 0;
  return 1;
}

static void show_pipe(Pipeline *pipe, int op) {
  Batch *batch = &pipe->batch;
  unsigned setup = 0, train = 0;
  if (op != 'R' && op != 'T') {
    unsigned view = receive() - '0';
    if (view > 7) { say("ERR ANGLE\n"); return; }
    unsigned start = TICKS;
    if (op == 'C') {
      if (!(pipe->valid & (1u<<view))) { say("ERR CACHE\n"); return; }
      select_cache(batch, view);
    } else {
      batch->view = view;
      batch->dsp = op != 'S';
      batch->draws = render(DATA, POSITIONS, view, batch);
      if (batch->overflow) { batch->draws = 0; say("ERR BIN\n"); return; }
    }
    setup = TICKS - start;
    if (op == 'V') {
      start = TICKS;
      pipe->valid &= ~(1u<<view);
      if (!compact(batch)) { say("ERR VISIBILITY\n"); return; }
      pipe->valid |= 1u<<view;
      select_cache(batch, view);
      train = TICKS - start;
    }
  }
  if (!batch->draws) { say("ERR EMPTY\n"); return; }
  unsigned dest = 1u ^ ((DISPLAY[0] >> 3) & 1);
  unsigned start = TICKS, overlap = DISPLAY[3];
  unsigned commands = frame(batch, dest, op == 'T');
  unsigned cycles = TICKS - start;
  overlap = DISPLAY[3] - overlap;
  DISPLAY[0] = 2 | dest;
  if (!wait_page(1, dest)) { say("ERR SCAN\n"); return; }
  unsigned hash = DISPLAY[1];
  say("PIPE");
  field(batch->view); field(batch->draws); field(commands);
  field(setup); field(train); field(cycles); field(overlap);
  field(hash); field(DISPLAY[2]); field(DISPLAY[0] >> 16);
#ifdef SPLIT
  field(DEVICE_MHZ);
#endif
  sendbyte('\n');
}

// Measure 64 actual flips after a priming flip. Read the signature of
// the previous page at each flip, with no UART traffic between frames.
static void present_loop(Pipeline *pipe) {
  if (pipe->valid != 255) { say("ERR CACHE\n"); return; }
  unsigned first = 0, start = 0, work = 0, hashes[8], errors = 0;
  for (unsigned i = 0; i <= 64; i++) {
    unsigned dest = 1u ^ ((DISPLAY[0] >> 3) & 1);
    unsigned t = TICKS;
    select_cache(&pipe->batch, i & 7);
    frame(&pipe->batch, dest, 0);
    if (i) work += TICKS - t;
    DISPLAY[0] = 2 | dest;
    if (!wait_page(3, dest)) { say("ERR FLIP\n"); return; }
    if (!i) {
      first = DISPLAY[0] >> 16;
      start = TICKS;
    } else {
      unsigned v = (i - 1) & 7, hash = DISPLAY[1];
      if (i <= 8) hashes[v] = hash;
      else errors += hashes[v] != hash;
    }
  }
  unsigned cycles = TICKS - start;
  unsigned scans = ((DISPLAY[0] >> 16) - first) & 65535u;
  say("FLIPS");
  field(scans); field(cycles); field(work); field(errors); field(DISPLAY[2]);
  for (unsigned v = 0; v < 8; v++) field(hashes[v]);
#ifdef SPLIT
  field(DEVICE_MHZ);
#endif
  sendbyte('\n');
  if (!wait_page(1, (DISPLAY[0] >> 3) & 1)) say("ERR DRAIN\n");
}
