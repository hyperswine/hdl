// Feed identical CPU setup results into the RTL test without simulating
// serial traffic. Compile on the host, run where castle.pack resides.
#include "console.h"
#include <assert.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#define TRACE_GPU

static void wait_gpu(void) {}
#ifndef FAST
static unsigned GPU[26];
static void launch(unsigned flags) {
  printf("%08x\n", GPU[1]);
  for (int i = 8; i < 26; i++)
    printf("%08x\n", GPU[i]);
  printf("%08x\n", flags);
}
#endif
#include "render.h"
int main(int argc, char **argv) {
  static int8_t positions[65536];
  static uint8_t data[262145];
  FILE *f = fopen("castle.pack", "rb");
  assert(f && argc == 2);
  int view = atoi(argv[1]);
  assert(view >= 0 && view < 8);
  unsigned n = fread(data, 1, sizeof data, f);
  fclose(f);
  assert(n >= 8704 && n < sizeof data && n == word(data + 4));
  assert(crc32(data + 12, n - 12) == word(data + 8) &&
         validate(data, n, positions));
  assert(!validate(data, 8703, positions));
  uint8_t save = data[24];
  data[24] = 8;
  assert(!validate(data, n, positions));
  data[24] = save;
  save = data[512];
  data[512] = 64;
  assert(!validate(data, n, positions));
  data[512] = save;
  for (int i = 512; i < 8704; i++)
    printf("%02x\n", data[i]);
  static unsigned list[131072];
  unsigned cached = 0;
  unsigned count = render(data, positions, view, list, &cached);
#ifdef FAST
  for (unsigned i = 0; i < count * 20; i++)
    printf("%08x\n", list[i]);
#endif
  fprintf(stderr, "%u draws\n", count);
}
