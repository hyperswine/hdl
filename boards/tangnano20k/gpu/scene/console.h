#pragma once
#include "../../spectre32/spectre32.h"
static inline void sendbyte(unsigned c) {
  while (!(UART_STATUS & 1)) {
  }
  UART_TX = c;
}
static inline void say(const char *p) {
  while (*p)
    sendbyte(*p++);
}
static inline void hex(unsigned x) {
  for (int i = 28; i >= 0; i -= 4)
    sendbyte("0123456789abcdef"[(x >> i) & 15]);
}
static inline int receive(void) {
  for (unsigned i = 0; i < 2000000; i++)
    if (UART_STATUS & 2)
      return UART_RX & 255;
  return -1;
}
static inline int readhex(unsigned *result, int n) {
  unsigned x = 0;
  while (n--) {
    int c = receive();
    if (c >= '0' && c <= '9')
      c -= '0';
    else if (c >= 'a' && c <= 'f')
      c -= 'a' - 10;
    else
      return 0;
    x = (x << 4) | c;
  }
  *result = x;
  return 1;
}
static inline unsigned crc32(const volatile uint8_t *p, unsigned n) {
  unsigned c = ~0u;
  while (n--) {
    c ^= *p++;
    for (int i = 0; i < 8; i++)
      c = (c >> 1) ^ ((0u - (c & 1)) & 0xedb88320u);
  }
  return ~c;
}
