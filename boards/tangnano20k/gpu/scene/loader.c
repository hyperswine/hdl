#include "console.h"
// Leave 4 KiB for the stack. Never execute anything from the card.
int main(void) {
  volatile uint8_t *p = (volatile uint8_t *)FAST_RAM;
  for (;;) {
    say("SCENE ROM\n");
    if (receive() != 'U')
      continue;
    unsigned n, check, b, i;
    if (!readhex(&n, 8) || !readhex(&check, 8) || n == 0 || n > 12288)
      continue;
    for (i = 0; i < n && readhex(&b, 2); i++)
      p[i] = b;
    if (i == n && crc32(p, n) == check)
      ((void (*)(void))FAST_RAM)();
    say("BAD UPLOAD\n");
  }
}
