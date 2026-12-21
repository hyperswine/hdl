#ifdef PIPE
#include "pipe_monitor.h"
#else
// Firmware side of the wide display profile. Render and copy each tile
// before reusing its depth banks. Flip only after all 40 copies finish.
static void show_wide(Batch *batch, int op) {
  unsigned setup = 0;
  if (op != 'R') {
    int view = receive() - '0';
    if (view < 0 || view > 7) {
      say("ERR ANGLE\n");
      return;
    }
    batch->view = view;
    batch->dsp = op == 'N';
    unsigned start = TICKS;
    batch->draws = render(DATA, POSITIONS, view, batch);
    setup = TICKS - start;
    if (batch->overflow) {
      batch->draws = 0;
      say("ERR TILE FULL\n");
      return;
    }
  }
  if (!batch->draws) {
    say("ERR NO COMMANDS\n");
    return;
  }
  unsigned target = ((DISPLAY[0] >> 1) ^ 1u) & 1u;
  unsigned start = TICKS, commands = 0, raster = 0;
  for (unsigned tile = 0; tile < TILES; tile++) {
    unsigned t = TICKS;
    GPU[1] = tile;
    GPU[0] = batch->counts[tile];
    wait_gpu();
    raster += TICKS - t;
    commands += batch->counts[tile];
    DISPLAY[1] = (target << 13) | ((tile / 8 * 120) << 3) | (tile % 8);
    while (DISPLAY[0] & 1)
      if (TICKS - t > 54000000u) {
        say("ERR TILE COPY\n");
        return;
      }
  }
  unsigned elapsed = TICKS - start;
  DISPLAY[0] = 2 | target;
  unsigned t = TICKS;
  while (((DISPLAY[0] >> 1) & 3) != (2 | target))
    if (TICKS - t > 5400000u) {
      say("ERR SCAN\n");
      return;
    }
  unsigned hash = DISPLAY[1];
  say("WIDE");
  field(batch->view);
  field(batch->dsp);
  field(batch->draws);
  field(commands);
  field(setup);
  field(raster);
  field(elapsed);
  field(hash);
  field(DISPLAY[2]);
  field(DISPLAY[0] >> 16);
  sendbyte('\n');
}

#endif

// Run length pairs keep a full native readback practical at 115200 baud.
static void dump_wide(void) {
  unsigned status = DISPLAY[0];
  if (!(status & 4)) {
    say("ERR NO FRAME\n");
    return;
  }
  const volatile uint32_t *p = SDRAM + 0x180000 + ((status & 2) << 17);
  unsigned run = 0, prev = 0;
  say("PIXELS\n");
  for (unsigned i = 0; i < 1024 * 600 / 4; i++) {
    unsigned word = p[i];
    for (int j = 0; j < 4; j++, word >>= 8) {
      unsigned index = word & 255;
      if (run && (run == 255 || index != prev)) {
        sendbyte(run);
        sendbyte(prev);
        run = 0;
      }
      prev = index;
      run++;
    }
  }
  sendbyte(run);
  sendbyte(prev);
  say("END\n");
}
