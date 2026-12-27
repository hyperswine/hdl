// Intent: sweep whole-line instruction placement on one correct-path RV32
// trace. Preserve data indices, keep distinct I/D tags (disjoint text and
// data only), and count which kind of line each incoming miss displaces.
#include "decode.h"
#include <cstdio>
using Count = unsigned long long;
struct Cache {
  U tags[256]{};
  Count fills[2][3]{};
  void touch(U slot, U tag, bool store) {
    U &old = tags[slot & 255];
    if (old == tag || store) return;
    fills[tag & 1][old ? old & 1 : 2]++;
    old = tag;
  }
};
static Cache layouts[256];
int main() {
  Row row;
  Count n = 0;
  while (fread(&row, sizeof row, 1, stdin)) {
    Op op(row);
    bool mem = op.k == LD || op.k == ST || op.k == AMO;
    if (op.k == BAD || (mem && !op.addr)) return 1;
    U line = op.pc >> 5, data = op.addr >> 5;
    bool cross = (op.pc & 31) + op.len > 32;
    for (U i = 0; i < 256; ++i) {
      Cache &c = layouts[i];
      c.touch(line + i, line*2, false);
      if (cross) c.touch(line + i + 1, (line+1)*2, false);
      if (mem && op.addr >= 0x80000000)
        c.touch(data, data*2+1, op.k == ST);
    }
    n++;
  }
  if (!n || ferror(stdin)) return 1;
  puts("shift_bytes,fills,I_evict_I,I_evict_D,D_evict_I,D_evict_D,empty");
  for (U i = 0; i < 256; ++i) {
    auto &f = layouts[i].fills;
    Count empty = f[0][2]+f[1][2];
    printf("%u,%llu,%llu,%llu,%llu,%llu,%llu\n", i*32,
      empty+f[0][0]+f[0][1]+f[1][0]+f[1][1],
      f[0][0],f[0][1],f[1][0],f[1][1],empty);
  }
}
