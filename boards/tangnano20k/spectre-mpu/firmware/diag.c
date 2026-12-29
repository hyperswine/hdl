/* Intent: tell a fabric timing failure from an SDRAM one on the board.
 * Each stage uses one more part of the machine than the one before and
 * prints one line, so the first failing line names the part at fault.
 *
 * Runs from fast RAM under the UART ROM. tools/spectre-mpu/diag.py uploads
 * it and knows the expected values. No SD access. Keep all state on the
 * stack: the ROM's link script allows no data or bss. */
#include <stdint.h>
#define REG(a) (*(volatile uint32_t *)(a))
#define UART_TX REG(0x10000000u)
#define UART_STATUS REG(0x10000004u)
/* Scanout block: 0 page select and frame status, 4 start a tile copy or
 * read the last frame signature, 8 missed lines. */
#define SCAN(n) REG(0x10005000u + 4u * (n))
#define FAST ((volatile uint32_t *)0x20003000u) /* above the 12 KiB of code */
#define SDRAM ((volatile uint32_t *)0x80000000u)
/* Word ranges. The cache serves the first; the others go to the chip one
 * word at a time. The scanned page is rows 1024.. of bank 3. */
#define CACHED_WORDS (0x600000u / 4)
#define DIRECT_FROM (0x600000u / 4)
#define DIRECT_TO (0x6b0000u / 4)
#define PAGE_FROM (0x700000u / 4)
#define PAGE_WORDS (600u * 256u)

__asm__(".section .text.entry,\"ax\"\n.globl _start\n_start:\n"
        "  li sp, 0x20004000\n  call diag\n  jr zero\n.text\n");

static void put(char c) {
  while (!(UART_STATUS & 1u)) {
  }
  UART_TX = (uint32_t)c;
}
static void text(const char *s) {
  while (*s)
    put(*s++);
}
static void number(uint32_t n) {
  put(' ');
  for (int i = 28; i >= 0; i -= 4)
    put("0123456789abcdef"[(n >> i) & 15u]);
}
static uint32_t pattern(uint32_t i, uint32_t seed) { return (i * 0x9e3779b1u) ^ seed; }

/* Processor, multiplier, divider and block RAM only. The host computes
 * the same sum. */
static void fabric(void) {
  uint32_t x = 0x12345678u, sum = 0;
  for (uint32_t i = 0; i < 512; i++)
    FAST[i] = 0;
  for (uint32_t i = 0; i < 1000000u; i++) {
    x ^= x << 13;
    x ^= x >> 17;
    x ^= x << 5;
    uint32_t a = x, b = (x >> 7) | 1u;
    sum += a * b;
    sum ^= a / b;
    sum += a % b;
    sum = (sum << 3) | (sum >> 29);
    sum += (uint32_t)(((int64_t)(int32_t)a * (int32_t)b) >> 32);
    FAST[i & 511u] ^= sum;
    sum += FAST[(i * 7u) & 511u];
  }
  text("fabric");
  number(sum);
  put('\n');
}

/* Compressed instructions, each one directly after another: moves, shifts,
 * loads and stores through a pointer, and branches on a register the
 * instruction before wrote or read. On one 81 MHz placement a compressed
 * branch read the wrong register after a compressed move or load, which the
 * rest of this program, built without compressed instructions, never met.
 * a0 seed, a1 rounds; returns the sum the host also computes. */
uint32_t compact_mix(uint32_t seed, uint32_t rounds);
__asm__(".option push\n.option rvc\n.text\n.balign 4\ncompact_mix:\n"
        "  c.addi16sp sp,-16\n  c.li a2,0\n  c.addi4spn a5,sp,8\n"
        "1:\n"
        "  c.mv a3,a0\n  c.slli a3,13\n  c.xor a0,a3\n"
        "  c.mv a3,a0\n  c.srli a3,17\n  c.xor a0,a3\n"
        "  c.mv a3,a0\n  c.slli a3,5\n  c.xor a0,a3\n"
        "  c.mv a4,a0\n  c.andi a4,1\n  c.mv a3,a0\n  c.beqz a4,2f\n"
        "  c.add a2,a3\n  c.j 3f\n"
        "2:\n  c.sub a2,a3\n"
        "3:\n  c.sw a2,0(a5)\n  c.lw a4,0(a5)\n  c.bnez a4,4f\n  c.addi a2,7\n"
        "4:\n  c.srli a4,3\n  c.mv a3,a2\n  c.bnez a4,5f\n  c.addi a2,3\n"
        "5:\n  c.lw a3,0(a5)\n  c.beqz a3,6f\n  c.xor a2,a0\n"
        "6:\n  c.addi a1,-1\n  c.bnez a1,1b\n"
        "  c.mv a0,a2\n  c.addi16sp sp,16\n  c.jr ra\n.option pop\n");
static void compact(void) {
  text("compact");
  number(compact_mix(0x2545f491u, 200000u));
  put('\n');
}

/* Write a range, then read all of it back. Reports the error count and
 * the first bad word: index, value read, value wanted. */
static uint32_t sweep(const char *name, uint32_t from, uint32_t to, uint32_t seed) {
  uint32_t errors = 0, at = 0, got = 0, want = 0;
  for (uint32_t i = from; i < to; i++)
    SDRAM[i] = pattern(i, seed);
  for (uint32_t i = from; i < to; i++) {
    uint32_t v = SDRAM[i], w = pattern(i, seed);
    if (v != w) {
      if (!errors) {
        at = i;
        got = v;
        want = w;
      }
      errors++;
    }
  }
  text(name);
  number(errors);
  number(at);
  number(got);
  number(want);
  put('\n');
  return errors;
}

static uint32_t frames(void) { return SCAN(0) >> 16; }
static void next_frame(void) {
  uint32_t f = frames();
  while (frames() == f) {
  }
}
/* Sixteen frame signatures of the still page. Reports the first, how
 * many differ from it, and the missed lines. */
static void scan(const char *name) {
  uint32_t first = 0, differ = 0;
  next_frame();
  next_frame();
  for (int i = 0; i < 16; i++) {
    next_frame();
    uint32_t s = SCAN(1);
    if (!i)
      first = s;
    else if (s != first)
      differ++;
  }
  text(name);
  number(first);
  number(differ);
  number(SCAN(2));
  put('\n');
}

/* The scanout engine copies 60 rows of one 32-word tile from the
 * rasterizer's buffer into rows 100..159 of page 0. Reports damaged words
 * outside the tile, non-zero words in it, and their sum. */
static void tile(void) {
  const uint32_t first = DIRECT_FROM + 100u * 256u, words = 60u * 256u;
  uint32_t outside = 0, nonzero = 0, sum = 0;
  for (uint32_t i = 0; i < words; i++)
    SDRAM[first + i] = pattern(i, 0x51a7e000u);
  SCAN(1) = (0u << 13) | (100u << 3) | 2u; /* page 0, row 100, tile 2 */
  while (SCAN(0) & 1u) {
  }
  for (uint32_t i = 0; i < words; i++) {
    uint32_t v = SDRAM[first + i], col = i & 255u;
    if (col >= 64 && col < 96) {
      sum += v;
      if (v)
        nonzero++;
    } else if (v != pattern(i, 0x51a7e000u))
      outside++;
  }
  text("tile");
  number(outside);
  number(nonzero);
  number(sum);
  put('\n');
}

/* Check consecutive frames, including rollover of the 16-bit frame
 * counter. Emit progress before the host's per-line UART deadline. */
#if SOAK_BLOCKS > 0
static void soak(void) {
  next_frame();
  uint32_t previous = frames(), first = SCAN(1);
  for (unsigned block = 0; block < SOAK_BLOCKS; ++block) {
    unsigned errors = 0;
    for (unsigned i = 0; i < 1024; ++i) {
      next_frame();
      uint32_t now = frames();
      if (now != ((previous + 1) & 65535u) || SCAN(1) != first)
        ++errors;
      previous = now;
    }
    text("soak");
    number(block);
    number(first);
    number(errors);
    number(SCAN(2));
    put('\n');
  }
}
#endif

void diag(void) {
  SCAN(0) = 0; /* display off: nothing else uses the chip */
  text("DIAG 1\n");
  fabric();
  compact();
  sweep("cached", 0, CACHED_WORDS, 0);
  sweep("cached", 0, CACHED_WORDS, 0xffffffffu);
  sweep("direct", DIRECT_FROM, DIRECT_TO, 0xa5a5a5a5u);
  sweep("page", PAGE_FROM, PAGE_FROM + PAGE_WORDS, 0x0f0f0f0fu);
  sweep("page", PAGE_FROM, PAGE_FROM + PAGE_WORDS, 0);
  SCAN(0) = 3; /* show page 1: line bursts into the scanout line store */
  scan("scan");
  /* The processor and the display now share the chip. */
  sweep("shared", 0, CACHED_WORDS / 4, 0x3c3c3c3cu);
  sweep("shared", DIRECT_FROM, DIRECT_TO, 0xc3c3c3c3u);
  scan("scan");
  tile();
  scan("scan");
#if SOAK_BLOCKS > 0
  soak();
#endif
  SCAN(0) = 0;
  text("DONE\n");
}
