#include "console.h"
// SPI mode derived from ../../spectre32/rom/rom.c. Only the fixed scene
// slot can be written. All operations require a block-addressed SD card.
#define SLOT 163840u
#define MAX_SECTORS 512u
static uint32_t spi(uint32_t b) {
  SPI_DATA = b;
  while (SPI_STATUS & 1u) {
  }
  return SPI_DATA;
}
static uint32_t command(uint32_t n, uint32_t arg, uint32_t crc) {
  spi(255);
  spi(64u + n);
  for (int i = 24; i >= 0; i -= 8)
    spi((arg >> i) & 255u);
  spi(crc);
  for (int i = 0; i < 16; i++) {
    uint32_t r = spi(255);
    if (r < 128u)
      return r;
  }
  return 255;
}
static int read_block(uint32_t block, volatile uint32_t *to) {
  SPI_CTRL = (3u << 8) | 1u; /* 27 MHz / 8 */
  uint32_t token = 255;
  if (command(17, block, 1) == 0)
    for (uint32_t i = 0; i < 200000u && token == 255u; i++)
      token = spi(255);
  if (token == 254u) {
    for (int i = 0; i < 128; i++) {
      SPI_DATA4 = ~0u;
      while (SPI_STATUS & 1u) {
      }
      to[i] = SPI_DATA4;
    }
    spi(255);
    spi(255);
  }
  SPI_CTRL = 3u << 8;
  spi(255);
  return token == 254u;
}
static int initialize(void) {
  uint32_t r = 255, v = 0, tries;
  SPI_CTRL =
      255u << 8; /* 53 kHz; at least 74 clocks before the card is selected */
  for (int i = 0; i < 10; i++)
    spi(255);
  SPI_CTRL = (255u << 8) | 1u;
  for (int i = 0; i < 10 && r != 1u; i++)
    r = command(0, 0, 0x95);
  if (r != 1u)
    return 1; /* no card */
  if (command(8, 0x1aa, 0x87) != 1u)
    return 2;
  for (int i = 0; i < 4; i++)
    v = v << 8 | spi(255);
  if ((v & 0xfffu) != 0x1aau)
    return 2;
  for (tries = 0; tries < 2000u; tries++) {
    if (command(55, 0, 1) > 1u)
      return 3;
    r = command(41, 1u << 30, 1);
    if (r == 0u)
      break;
    if (r != 1u)
      return 3;
  }
  if (r != 0u || command(58, 0, 1) != 0u)
    return 4;
  for (int i = 0; i < 4; i++)
    v = v << 8 | spi(255);
  if (!(v & (1u << 30)))
    return 5; /* only block-addressed cards */
  SPI_CTRL = 3u << 8;
  spi(255);
  return 0;
}
static void deselect(void) {
  SPI_CTRL = 3u << 8;
  spi(255);
}
static int card_register(unsigned cmd, uint8_t *buf) {
  SPI_CTRL = (3u << 8) | 1;
  unsigned token = 255;
  if (!command(cmd, 0, 1))
    for (int i = 0; i < 10000 && token == 255; i++)
      token = spi(255);
  if (token == 254) {
    for (int i = 0; i < 16; i++)
      buf[i] = spi(255);
    spi(255);
    spi(255);
  }
  deselect();
  return token == 254;
}
static int identify(unsigned *cid, unsigned *blocks) {
  int err = initialize();
  if (err) {
    deselect();
    return err;
  }
  uint8_t info[16];
  if (!card_register(10, info))
    return 6;
  *cid = crc32(info, 16);
  if (!card_register(9, info) || info[0] >> 6 != 1)
    return 7;
  *blocks = (((info[7] & 63u) << 16 | info[8] << 8 | info[9]) + 1) * 1024;
  return *blocks < SLOT + MAX_SECTORS ? 8 : 0;
}
static int write_sector(unsigned index, const volatile uint32_t *src) {
  if (index >= MAX_SECTORS)
    return 0;
  SPI_CTRL = (3u << 8) | 1;
  int ok = 0;
  if (!command(24, SLOT + index, 1)) {
    spi(255);
    spi(254);
    for (int i = 0; i < 128; i++) {
      SPI_DATA4 = src[i];
      while (SPI_STATUS & 1) {
      }
    }
    spi(255);
    spi(255);
    unsigned response = 255;
    for (int i = 0; i < 32 && response == 255; i++)
      response = spi(255);
    if ((response & 31) == 5)
      for (int i = 0; i < 200000; i++)
        if (spi(255) == 255) {
          ok = 1;
          break;
        }
  }
  deselect();
  return ok;
}
