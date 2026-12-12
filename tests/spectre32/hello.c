/* The smallest useful image: says where it runs, then takes one character.
 * s spins until Ctrl-C, t traps with no handler, anything else ends. */
#include "../../boards/tangnano20k/spectre32/spectre32.h"

static void put(char c) { while (!(UART_STATUS & 1u)) {} UART_TX = (uint8_t)c; }
static void say(const char *s) { while (*s) put(*s++); }

int main(void) {
  uint32_t here;
  __asm__("la %0, _start" : "=r"(here));
  say("hello from ");
  for (int i = 28; i >= 0; i -= 4) put("0123456789abcdef"[here >> i & 15u]);
  put('\n');
  uint32_t start = MTIME_LO;
  while (!(UART_STATUS & 2u) && MTIME_LO - start < 200000u) {}
  uint32_t c = UART_STATUS & 2u ? UART_RX & 255u : 0u;
  if (c == 's') { say("spinning\n"); for (;;) {} }
  if (c == 't') { say("trap\n"); while (!(UART_STATUS & 1u)) {} __asm__ volatile("unimp"); }
  return 0;
}
