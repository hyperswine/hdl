/* Spectre-32 boot ROM: the Spectre boards' serial upload protocol, and microSD boot.
 *
 *   I                       identity line: SRID1 isa= cpu= mem= ram= max= cap= id=
 *   U "SRU1" n hcrc w.. crc load n words at 0x80000000; CRC-32 over header and
 *                           payload; OK <crc>, or ERR HDR|LEN|TMO|CRC
 *   C                       CRC-32 of the loaded image, read back from SDRAM
 *   G                       run the image if one was loaded, else ERR NOIMG
 *   P n16 w..  Q n32 w..    load without a check; V answers the XOR of the words
 *   R, H                    run from 0x80000000
 *   M                       clear the first 64 KiB of SDRAM
 *   S                       boot from microSD; ERR SD<n> when that fails
 *   T                       answer DONE
 *   X                       nothing
 * Words and counts are little-endian.
 *
 * After power-on or S1 the ROM boots the card by itself when the slot holds an
 * image with a matching CRC. Holding S2, having no card or having no image leaves
 * the serial protocol waiting. A program that ends, by the finisher or by a trap
 * while mtvec is 0, comes back here and the ROM says DONE.
 *
 * The ROM's stack is the top of the fast RAM, so it never uses the SDRAM it loads. */
#include "../spectre32.h"

#define MAGIC_UPLOAD 0x31555253u /* "SRU1" */
#define MAGIC_SLOT 0x31544253u   /* "SBT1" */
#define SLOT_BLOCK 143360u
#define MAX_BYTES 0x200000u
#define WAIT_POLLS 1000000u
#define QUIET_POLLS 8192u

void run(void) __attribute__((noreturn));

static void put(char c) {
  while (!(UART_STATUS & 1u)) {}
  UART_TX = (uint8_t)c;
}
static void say(const char *s) { while (*s) put(*s++); }
static void hex(uint32_t v) {
  for (int i = 28; i >= 0; i -= 4) put("0123456789abcdef"[(v >> i) & 15u]);
}

/* One byte, or -1 after about `polls` looks at an empty queue. */
static int get(uint32_t polls) {
  while (!(UART_STATUS & 2u)) if (--polls == 0) return -1;
  return (int)(UART_RX & 255u);
}
static int get_le(uint32_t *out, int bytes) {
  uint32_t v = 0;
  for (int i = 0; i < bytes; i++) {
    int c = get(WAIT_POLLS);
    if (c < 0) return 0;
    v |= (uint32_t)c << (8 * i);
  }
  *out = v;
  return 1;
}

/* CRC-32 (reflected 0xedb88320), a word at a time, four bits a step. */
static uint32_t crc_word(uint32_t crc, uint32_t w) {
  static const uint32_t table[16] = {
    0x00000000, 0x1db71064, 0x3b6e20c8, 0x26d930ac, 0x76dc4190, 0x6b6b51f4, 0x4db26158, 0x5005713c,
    0xedb88320, 0xf00f9344, 0xd6d6a3e8, 0xcb61b38c, 0x9b64c2b0, 0x86d3d2d4, 0xa00ae278, 0xbdbdf21c};
  crc ^= w;
  for (int i = 0; i < 8; i++) crc = (crc >> 4) ^ table[crc & 15u];
  return crc;
}

/* Discard the rest of a refused upload so its bytes are not read as commands. */
static void refuse(const char *why) {
  while (get(QUIET_POLLS) >= 0) {}
  say(why);
}

static uint32_t loaded; /* words */

static void load(int kind) {
  uint32_t n = 0, crc = ~0u, w, first = 0;
  loaded = 0;
  SDRAM[0] = 0;
  if (kind == 'U') {
    uint32_t magic, check;
    if (!get_le(&magic, 4) || !get_le(&n, 4) || !get_le(&check, 4)) { say("ERR TMO\n"); return; }
    if (magic != MAGIC_UPLOAD || check != ~crc_word(crc_word(~0u, magic), n)) { refuse("ERR HDR\n"); return; }
    if (n == 0) { refuse("ERR LEN\n"); return; }
  } else if (!get_le(&n, kind == 'P' ? 2 : 4)) { say("ERR TMO\n"); return; }
  if (n > MAX_BYTES / 4u) { refuse("ERR LEN\n"); return; }
  for (uint32_t i = 0; i < n; i++) {
    if (!get_le(&w, 4)) { say("ERR TMO\n"); return; }
    if (i) SDRAM[i] = w; else first = w; /* word 0 last: a partial image cannot run */
    crc = crc_word(crc, w);
  }
  if (kind == 'U') {
    if (!get_le(&w, 4)) { say("ERR TMO\n"); return; }
    if (w != ~crc) { refuse("ERR CRC\n"); return; }
  }
  if (n) { SDRAM[n] = 0; SDRAM[0] = first; } /* running off the end is an illegal instruction */
  loaded = n;
  if (kind == 'U') { say("OK "); hex(~crc); put('\n'); }
}

/* ---- microSD in SPI mode ---------------------------------------------------- */
static uint32_t spi(uint32_t b) {
  SPI_DATA = b;
  while (SPI_STATUS & 1u) {}
  return SPI_DATA;
}
static uint32_t command(uint32_t n, uint32_t arg, uint32_t crc) {
  spi(255);
  spi(64u + n);
  for (int i = 24; i >= 0; i -= 8) spi((arg >> i) & 255u);
  spi(crc);
  for (int i = 0; i < 16; i++) { uint32_t r = spi(255); if (r < 128u) return r; }
  return 255;
}
static int read_block(uint32_t block, volatile uint32_t *to) {
  SPI_CTRL = (3u << 8) | 1u; /* 54 MHz / 8 = 6.75 MHz */
  uint32_t token = 255;
  if (command(17, block, 1) == 0)
    for (uint32_t i = 0; i < 200000u && token == 255u; i++) token = spi(255);
  if (token == 254u) {
    for (int i = 0; i < 128; i++) { SPI_DATA4 = ~0u; while (SPI_STATUS & 1u) {} to[i] = SPI_DATA4; }
    spi(255); spi(255);
  }
  SPI_CTRL = 3u << 8;
  spi(255);
  return token == 254u;
}
/* 0 and the image at 0x80000000, or the step that failed. */
static int card(void) {
  uint32_t r = 255, v = 0, tries;
  uint32_t header[128];
  loaded = 0;
  SPI_CTRL = 255u << 8; /* 105 kHz; at least 74 clocks before the card is selected */
  for (int i = 0; i < 10; i++) spi(255);
  SPI_CTRL = (255u << 8) | 1u;
  for (int i = 0; i < 10 && r != 1u; i++) r = command(0, 0, 0x95);
  if (r != 1u) return 1; /* no card */
  if (command(8, 0x1aa, 0x87) != 1u) return 2;
  for (int i = 0; i < 4; i++) v = v << 8 | spi(255);
  if ((v & 0xfffu) != 0x1aau) return 2;
  for (tries = 0; tries < 2000u; tries++) {
    if (command(55, 0, 1) > 1u) return 3;
    r = command(41, 1u << 30, 1);
    if (r == 0u) break;
    if (r != 1u) return 3;
  }
  if (r != 0u || command(58, 0, 1) != 0u) return 4;
  for (int i = 0; i < 4; i++) v = v << 8 | spi(255);
  if (!(v & (1u << 30))) return 5; /* only block-addressed cards */
  if (!read_block(SLOT_BLOCK, header)) return 6;
  if (header[0] != MAGIC_SLOT || header[1] == 0u || header[1] > MAX_BYTES || (header[1] & 3u)) return 7;
  uint32_t words = header[1] / 4u, crc = ~0u;
  for (uint32_t at = 0; at < words; at += 128u)
    if (!read_block(SLOT_BLOCK + 1u + at / 128u, SDRAM + at)) return 8;
  for (uint32_t i = 0; i < words; i++) crc = crc_word(crc, SDRAM[i]);
  if (~crc != header[2]) return 9;
  loaded = words;
  return 0;
}

static void start(void) {
  /* A trap into the ROM is not a reset: quieten what the last program armed. */
  UART_CTRL = 0;
  MSIP = 0;
  MTIMECMP_HI = ~0u;
  MTIMECMP_LO = ~0u;
  PIN_CHANGE_MASK = 0;
  SOUND_CTRL = 17u << 8;
  PLIC_ENABLE = 0;
  while (UART_STATUS & 2u) (void)UART_RX;
  run();
}

void rom_main(void) __attribute__((noreturn));
void rom_main(void) {
  uint32_t cause = BOOT_CAUSE;
  loaded = 0;
  if (cause == BOOT_EXIT || cause == BOOT_NONE) say("DONE");
  if (cause == BOOT_POWER_ON && !(PIN_BUTTON & 1u) && card() == 0) start();
  for (;;) {
    int c;
    while ((c = get(~0u)) < 0) {}
    if (c == 'U' || c == 'Q' || c == 'P') load(c);
    else if (c == 'I') {
      say("SRID1 isa=rv32imac cpu="); hex(CLOCK_MHZ);
      say(" mem="); hex(CLOCK_MHZ);
      say(" ram="); hex(SDRAM_BYTES);
      say(" max="); hex(MAX_BYTES);
      say(" cap=PMXQVHTUICGS id="); hex(BUILD_HI); hex(BUILD_LO); put('\n');
    } else if (c == 'C' || c == 'V') {
      uint32_t sum = c == 'C' ? ~0u : 0u;
      for (uint32_t i = 0; i < loaded; i++) sum = c == 'C' ? crc_word(sum, SDRAM[i]) : sum ^ SDRAM[i];
      hex(c == 'C' ? ~sum : sum); put('\n');
    } else if (c == 'G') { if (loaded) start(); say("ERR NOIMG\n"); }
    else if (c == 'R' || c == 'H') start();
    else if (c == 'T') say("DONE");
    else if (c == 'M') { loaded = 0; for (uint32_t i = 0; i < 16384u; i++) SDRAM[i] = 0; }
    else if (c == 'S') { int e = card(); if (e == 0) start(); say("ERR SD"); put((char)('0' + e)); put('\n'); }
  }
}
