#include "card.h"
#include "console.h"
#define GPU ((volatile uint32_t *)0x10002000u)
#define TICKS GPU[4]
#define DATA ((volatile uint8_t *)SDRAM)
#define POSITIONS ((volatile int8_t *)0x80080000u)
#define MAGIC 0x314c5453u
#define LIMIT (512 * MAX_SECTORS)
#include "render.h"

static void field(unsigned x) {
  sendbyte(' ');
  hex(x);
}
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
  unsigned t3 = TICKS;
  say("LOADED");
  field(n);
  field(SDRAM[2]);
  field(t2 - t1);
  field(t3 - t0);
#ifdef FAST
  field(54);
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
int main(void) {
  int resident = 0;
  unsigned cache[8];
  UART_CTRL = 4;
  say("STL READY\n");
  for (;;) {
    int cmd = receive();
    if (cmd == 'Q')
      __asm__ volatile("jr zero");
    if (cmd == '?') {
      unsigned cid = 0, blocks = 0;
      int err = identify(&cid, &blocks);
      say("CARD");
      field(err);
      field(cid);
      field(blocks);
      volatile uint32_t *p = SDRAM + 0x1c0000;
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
      for (int i = 0; i < 8; i++)
        cache[i] = 0;
      resident = load();
      if (!resident)
        say("ERR LOAD\n");
    }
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
      field(54);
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
      say("FRAME");
      field(cmd - '0');
      field(triangles);
      field(elapsed);
      field(warm);
#ifdef FAST
      field(54);
#endif
      sendbyte('\n');
      for (unsigned i = 0; i < 16384; i++) {
        GPU[2] = i;
        sendbyte(GPU[2] & 255);
      }
      say("END\n");
    }
  }
}
