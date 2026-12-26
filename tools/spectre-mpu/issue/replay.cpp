#include "decode.h"
#include <algorithm>
#include <cstdio>
#include <cstdlib>
using Count = unsigned long long;
// One correct-path reference stream, direct mapped, no allocation on store
// miss.
struct Cache {
  U tags[256] = {};
  Count misses = 0;
  void touch(U addr, bool store = false) {
    U line = addr >> 5;
    U &tag = tags[line % 256];
    if (tag != line && !store) {
      tag = line;
      misses++;
    }
  }
};
struct Issue {
  Count groups = 0, pairs = 0, waits = 0;
  U late = 0;
  // Mode 1 is single issue, 2 adds an ALU lane, 3 also permits ALU then memory.
  // A paired second instruction is still counted by the cache and predictor.
  bool skip = false;
  void step(Op x, Op y, int mode) {
    if (skip) {
      skip = false;
      return;
    }
    groups++;
    if (x.reads(late)) {
      waits++;
      late = 0;
    }
    bool legal = (x.k == ALU || x.k == LD || x.k == ST) && y.k == ALU;
    if (mode == 3 && x.k == ALU && (y.k == LD || y.k == ST))
      legal = true;
    skip = mode > 1 && legal && y.pc == x.pc + x.len && !y.reads(x.d) &&
           !(x.d && x.d == y.d) && !y.reads(late);
    if (skip)
      pairs++;
    late = (x.k == LD || x.k == MUL) ? x.d : (skip && y.k == LD ? y.d : 0);
  }
};
int main() {
  Row r;
  if (fread(&r, 12, 1, stdin) != 1)
    return 1;
  Op x(r);
  Cache cache;
  Issue pipelines[3];
  int hist[64];
  std::fill_n(hist, 64, 1);
  Count n = 0, kinds[BAD + 1] = {}, misp = 0, nonseq = 0, mmio = 0, missing = 0;
  // Optional non-resetting snapshots at entry to a scripted input poll.
  const char *marker = std::getenv("IPC_POLL_PC");
  const U poll = marker ? std::strtoul(marker,nullptr,16) : 0;
  unsigned event = 0;
  while (fread(&r, 12, 1, stdin)) {
    Op y(r);
    // Ignore the bare-metal shutdown spin while QEMU handles the exit write.
    if (x.pc == y.pc && x.k == J && !x.d)
      continue;
    if (poll && x.pc == poll) {
      Count fixed = 2 * (misp + kinds[JR] + nonseq) + 31 * kinds[DIV] +
                    2 * kinds[AMO] + kinds[SYS] + 8 * cache.misses;
      printf("poll=%u n=%llu",event++,n);
      for (auto p : pipelines) printf(" %llu",p.groups+p.waits+fixed);
      printf("\n");
      fflush(stdout);
    }
    n++;
    kinds[x.k]++;
    cache.touch(x.pc);
    if ((x.pc & 31) + x.len > 32)
      cache.touch(x.pc + x.len - 1);
    if (x.k == LD || x.k == ST || x.k == AMO) {
      if (!x.addr)
        missing++;
      else if (x.addr < 0x80000000)
        mmio++;
      else
        cache.touch(x.addr, x.k == ST);
    }
    bool taken = y.pc != x.pc + x.len;
    if (x.k == BR) {
      int &v = hist[(x.pc >> 1) & 63];
      misp += taken != (v >= 2);
      v = std::clamp(v + (taken ? 1 : -1), 0, 3);
    } else if (taken && x.k != JR && x.k != J)
      nonseq++;
    for (int i = 0; i < 3; i++)
      pipelines[i].step(x, y, i + 1);
    x = y;
  }
  // Last row only provides next PC. Account for any provisional final pair.
  if (!n || ferror(stdin) || kinds[BAD] || missing) {
    fprintf(stderr,
            "invalid stream: rows=%llu unknown=%llu missing_addresses=%llu\n",
            n, kinds[BAD], missing);
    return 1;
  }
  Count fixed = 2 * (misp + kinds[JR] + nonseq) + 31 * kinds[DIV] +
                2 * kinds[AMO] + kinds[SYS];
  printf("n=%llu br=%llu misses=%llu indirect=%llu mem=%llu io=%llu "
         "absent=%llu other_redirect=%llu unknown=%llu fills=%llu div=%llu\n",
         n, kinds[BR], misp, kinds[JR], kinds[LD] + kinds[ST], mmio, missing,
         nonseq, kinds[BAD], cache.misses, kinds[DIV]);
  for (auto p : pipelines) {
    if (p.skip)
      p.pairs--;
    if (n != p.pairs + p.groups)
      abort();
    auto cycles = p.groups + p.waits + fixed;
    auto ipc = [&](Count c) { return double(n) / c; };
    printf("pairs=%llu waits=%llu ceiling=%.4f hot=%.4f cache4=%.4f "
           "cache8=%.4f cache16=%.4f shared=%.4f cycles8=%llu\n",
           p.pairs, p.waits, ipc(p.groups), ipc(cycles),
           ipc(cycles + 4 * cache.misses), ipc(cycles + 8 * cache.misses),
           ipc(cycles + 16 * cache.misses),
           ipc(cycles + 8 * cache.misses + kinds[LD] + kinds[ST]),
           cycles + 8 * cache.misses);
  }
}
