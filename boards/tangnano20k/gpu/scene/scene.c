#include "card.h"
#include "console.h"
#define GPU ((volatile uint32_t *)0x10002000u)
#define TICKS GPU[4]
#ifdef PIPE72
#define DEVICE_MHZ 36
#elif defined(SPLIT)
#define DEVICE_MHZ 48
#else
#define DEVICE_MHZ 54
#endif
#define DATA ((volatile uint8_t *)SDRAM)
#define POSITIONS ((volatile int8_t *)0x80080000u)
#define MAGIC 0x314c5453u
#define LIMIT (512 * MAX_SECTORS)
#include "render.h"

static void field(unsigned x) {
  sendbyte(' ');
  hex(x);
}
#ifdef HDMI
#define DISPLAY ((volatile uint32_t *)0x10003000u)
// The snapshot starts in blanking. The next blank latches its RGB hash.
static int snapshot(unsigned *epoch) {
  unsigned start = TICKS;
  DISPLAY[0] = 1;
  unsigned status;
  do {
    if (TICKS - start > 5400000u)
      return 0;
    status = DISPLAY[0];
  } while ((status & 3) != 2);
  *epoch = status >> 16;
  return 1;
}

static int wait_scan(unsigned *epoch) {
  unsigned start = TICKS, prior = *epoch;
  do {
    if (TICKS - start > 5400000u)
      return 0;
    *epoch = DISPLAY[0] >> 16;
  } while (*epoch == prior);
  return 1;
}
#endif

// Table in fast RAM for the long scene checksum. Boot ROM keeps its tiny loop.
static unsigned scene_crc(Bytes p, unsigned n) {
  unsigned table[256], crc = ~0u;
  for (unsigned i = 0; i < 256; i++) {
    unsigned v = i;
    for (unsigned bit = 0; bit < 8; bit++)
      v = (v >> 1) ^ ((0u - (v & 1)) & 0xedb88320u);
    table[i] = v;
  }
  while (n--)
    crc = table[(crc ^ *p++) & 255] ^ (crc >> 8);
  return ~crc;
}
static int valid(unsigned n) {
  return n >= 512 + 8192 && n <= LIMIT && !(n & 511) && SDRAM[0] == MAGIC &&
         SDRAM[1] == n && SDRAM[2] == scene_crc(DATA + 12, n - 12) &&
         validate(DATA, n, POSITIONS);
}
static int load(void) {
  unsigned cid, count, t0 = TICKS;
  if (identify(&cid, &count))
    return 0;
  // Destroy the previous in-memory copy, then fetch every sector anew.
  for (unsigned i = 0; i < LIMIT / 4; i++)
    SDRAM[i] = 0;
  unsigned t1 = TICKS;
  if (!read_block(SLOT, SDRAM))
    return 0;
  unsigned n = SDRAM[1];
  if (SDRAM[0] != MAGIC || n > LIMIT || n < 512 || n % 512)
    return 0;
  for (unsigned i = 1; i < n / 512; i++)
    if (!read_block(SLOT + i, SDRAM + i * 128))
      return 0;
  unsigned t2 = TICKS;
  if (!valid(n))
    return 0;
  for (unsigned i = 0; i < 8192; i++) {
    GPU[2] = i;
    GPU[3] = DATA[512 + i];
  }
#ifdef PIPE
  cache_materials(DATA, POSITIONS);
#endif
  unsigned t3 = TICKS;
  say("LOADED");
  field(n);
  field(SDRAM[2]);
  field(t2 - t1);
  field(t3 - t0);
#ifdef FAST
  field(DEVICE_MHZ);
#endif
  sendbyte('\n');
  return 1;
}
static int install(void) {
  unsigned expected, cid, blocks, n, x;
  if (!readhex(&expected, 8) || !readhex(&n, 8) || n > LIMIT || n < 512 ||
      n % 512)
    return 0;
  if (identify(&cid, &blocks) || expected != cid)
    return 0;
  say("READY\n");
  for (unsigned i = 0; i < n; i++) {
    if (!readhex(&x, 2))
      return 0;
    DATA[i] = x;
    if ((i & 511) == 511)
      sendbyte('+');
  }
  if (!valid(n) || identify(&cid, &blocks) || expected != cid)
    return 0;
  // Commit header last. The boot ROM never boots these bytes.
  for (unsigned i = 1; i < n / 512; i++)
    if (!write_sector(i, SDRAM + i * 128))
      return 0;
  return write_sector(0, SDRAM);
}
#ifdef HDMI
// Prepare any missing command lists, then render into the GPU banks while
// the previous snapshot is being sent to the display. Hold each angle for
// eight refreshes. The last blank reports the final snapshot's signature.
static void play(unsigned cache[8]) {
  unsigned signatures[8], epoch = 0, first = 0, start = 0, elapsed = 0;
  for (unsigned v = 0; v < 8; v++)
    if (!cache[v])
      render(DATA, POSITIONS, v, SDRAM + 0x40000 + v * 0x20000, &cache[v]);
  for (unsigned i = 0; i <= 64; i++) {
    if (i < 64) {
      unsigned v = i / 8;
      render(DATA, POSITIONS, v, SDRAM + 0x40000 + v * 0x20000, &cache[v]);
      if (!snapshot(&epoch))
        goto timeout;
    } else if (!wait_scan(&epoch)) {
      goto timeout;
    }
    // Measure 63 intervals between 64 copy completions. The final
    // signature arrives in blanking without another copy.
    unsigned now = TICKS;
    if (i == 63)
      elapsed = now - start;
    if (!i) {
      first = epoch;
      start = now;
    } else {
      unsigned v = (i - 1) / 8, hash = DISPLAY[1];
      if ((i - 1) % 8 == 0)
        signatures[v] = hash;
      else if (hash != signatures[v]) {
        say("ERR VIDEO UNSTABLE\n");
        return;
      }
    }
  }
  say("PLAY");
  field((epoch - first) & 65535u);
  field(elapsed);
  field(DEVICE_MHZ);
  for (unsigned v = 0; v < 8; v++)
    field(signatures[v]);
  sendbyte('\n');
  return;
timeout:
  say("ERR VIDEO TIMEOUT\n");
}
#endif

#ifdef WIDE
#include "wide_monitor.h"
#endif

int main(void) {
  int resident = 0;
#ifdef PIPE
  Pipeline pipe;
  pipe.batch.lists = SDRAM + 0x38000;
  pipe.batch.draws = pipe.valid = 0;
#elif defined(WIDE)
  Batch batch;
  batch.lists = SDRAM + 0x40000;
  batch.draws = 0;
#else
  unsigned cache[8];
#endif
  UART_CTRL = 4;
  say("STL READY\n");
  for (;;) {
    int cmd = receive();
    if (cmd == 'Q')
      __asm__ volatile("jr zero");
#ifdef SPLIT
    // Compare hardware counters over ~50 ms. Both differences wrap safely.
    if (cmd == 'K') {
      unsigned c0, c1, t0 = TICKS, elapsed;
      __asm__ volatile("rdcycle %0" : "=r"(c0) :: "memory");
      do { elapsed = TICKS - t0; } while (elapsed < DEVICE_MHZ * 50000u);
      __asm__ volatile("rdcycle %0" : "=r"(c1) :: "memory");
      say("CLOCK");
      field(c1 - c0);
      field(elapsed);
      field(DEVICE_MHZ);
      sendbyte('\n');
    }
#endif
    if (cmd == '?') {
      unsigned cid = 0, blocks = 0;
      int err = identify(&cid, &blocks);
      say("CARD");
      field(err);
      field(cid);
      field(blocks);
#ifdef WIDE
      volatile uint32_t *p = SDRAM + 0x30000;
#else
      volatile uint32_t *p = SDRAM + 0x1c0000;
#endif
      unsigned errors = 0;
      for (unsigned i = 0; i < 4096; i++)
        p[i] = i * 0x112233u + 17;
      for (unsigned i = 0; i < 4096; i++)
        errors += p[i] != i * 0x112233u + 17;
      field(errors);
      field(TICKS);
      sendbyte('\n');
    }
    if (cmd == 'W') {
      resident = 0;
      say(install() ? "WRITTEN\n" : "ERR INSTALL\n");
    }
    if (cmd == 'L') {
#ifdef PIPE
      pipe.batch.draws = pipe.valid = 0;
#elif defined(WIDE)
      batch.draws = 0;
#else
      for (int i = 0; i < 8; i++)
        cache[i] = 0;
#endif
      resident = load();
      if (!resident)
        say("ERR LOAD\n");
    }
#ifdef PIPE
    if (cmd == 'N' || cmd == 'S' || cmd == 'V' || cmd == 'R' || cmd == 'T' ||
        cmd == 'C' || cmd == 'P' || cmd == 'D') {
      if (!resident) say("ERR NO SCENE\n");
      else if (cmd == 'P') present_loop(&pipe);
      else if (cmd == 'D') dump_wide();
      else show_pipe(&pipe, cmd);
    }
#elif defined(WIDE)
    if (cmd == 'N' || cmd == 'S' || cmd == 'R') {
      if (resident)
        show_wide(&batch, cmd);
      else
        say("ERR NO SCENE\n");
    }
    if (cmd == 'D')
      dump_wide();
#else
#ifdef HDMI
    if (cmd == 'P') {
      if (resident)
        play(cache);
      else
        say("ERR NO SCENE\n");
    }
#endif
    if (cmd == 'B') {
      // A fixed sequence, with no UART or SD accesses between frames.
      unsigned ready = resident;
      for (unsigned i = 0; i < 8 && ready; i++)
        ready = cache[i] != 0;
      if (!ready) {
        say("ERR CACHE\n");
        continue;
      }
      unsigned draws = 0, t = TICKS;
      for (unsigned i = 0; i < 64; i++) {
        unsigned v = i & 7;
        draws += render(DATA, POSITIONS, v, SDRAM + 0x40000 + v * 0x20000,
                        &cache[v]);
      }
      unsigned clocks = TICKS - t;
      say("BATCH");
      field(64);
      field(draws);
      field(clocks);
#ifdef FAST
      field(DEVICE_MHZ);
#else
      field(27);
#endif
      sendbyte('\n');
    }
    if (cmd >= '0' && cmd <= '7') {
      if (!resident) {
        say("ERR NO SCENE\n");
        continue;
      }
      unsigned t = TICKS;
      unsigned view = cmd - '0';
      unsigned warm = cache[view] != 0;
      unsigned triangles =
          render(DATA, POSITIONS, view, SDRAM + 0x40000 + view * 0x20000,
                 &cache[view]);
      unsigned elapsed = TICKS - t;
#ifdef HDMI
      unsigned epoch;
      if (!snapshot(&epoch) || !wait_scan(&epoch)) {
        say("ERR VIDEO TIMEOUT\n");
        continue;
      }
#endif
      say("FRAME");
      field(cmd - '0');
      field(triangles);
      field(elapsed);
      field(warm);
#ifdef FAST
      field(DEVICE_MHZ);
#endif
#ifdef HDMI
      field(epoch);
      field(DISPLAY[1]);
#endif
      sendbyte('\n');
      for (unsigned i = 0; i < 16384; i++) {
        GPU[2] = i;
        sendbyte(GPU[2] & 255);
      }
      say("END\n");
    }
#endif
  }
}
