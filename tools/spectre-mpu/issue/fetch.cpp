// Intent: say how many instructions a clock the Spectre-MPU cache and SDRAM
// could deliver to a pipeline, cycle by cycle, before any pipeline exists
// (docs/2026-12-26-SPECTRE-MPU-PIPELINE-PROPOSAL.md asks to "measure accepted
// fetches per cycle before investing in a larger predictor"). replay.cpp
// charges a flat cost a fill; this follows the cache's own timing instead,
// from boards/tangnano20k/spectre-mpu/cache.fpr and
// components/tangnano20k/sdram.fpr at 72 MHz, CAS latency 2, and the waits
// the board's counters measured on 27 December 2026:
//
//   a present line answers in the clock it is asked (the block RAM is read a
//   clock ahead, at the next address, as the multicycle core does at retire);
//   an absent one starts a burst of eight words: the wanted word comes
//   FIRST clocks after SDRAM accepts the fill (8: activate, two to CAS, two
//   of latency, the pin and cache registers), and SDRAM accepts it after
//   the measured wait (7.5 clocks a fetch fill and 9.0 a data fill in Main
//   on the board; one clock when SDRAM is idle). Together that is the 17
//   clocks a missing data read costs Main on the board. The other seven
//   words follow one a clock;
//   "blocked" (as built): no lookup is answered from the miss until two
//   clocks after the last word; "streaming": the words of the line being
//   filled answer as they arrive and other lines answer throughout;
//   a store waits when BUFFER stores are still on their way to SDRAM, each
//   taking DRAIN clocks (6: accept, two to CAS, write, complete, idle);
//   a taken branch or a jump costs REDIRECT clocks (no predictor).
//
// One instruction a clock otherwise. Not modelled: scanout and the graphics
// engines beyond the measured accept wait, wrong-path fetches, interrupts,
// load-use and multiply or divide waits (replay.cpp counts those).
//
//   fetch [fetch-wait data-wait] < trace     rows as trace.c writes them
#include "decode.h"
#include <algorithm>
#include <cstdio>
#include <cstdlib>
#include <vector>
using Count = unsigned long long;
enum { FIRST = 8, WORDS = 8, DRAIN = 6, REDIRECT = 2 };
struct Model {
  bool streaming;
  int ways, buffer;
  double fetchAccept, dataAccept;
  const char *name;
  // cache
  U tag[256] = {}, valid[256] = {}, recent[128] = {};
  // the burst in flight: its line, the word it began at, when that word came
  U filling = ~0u, began = 0;
  double first = 0, quiet = 0, memory = 0;
  std::vector<double> drains;
  double t = 0, missF = 0, tailF = 0, missD = 0, tailD = 0, full = 0, turn = 0;
  Count fillsF = 0, fillsD = 0;
  bool present(U line, bool touch) {
    if (ways == 1) { U s = line & 255; return valid[s] && tag[s] == line; }
    U s = line & 127;
    for (U w = 0; w < 2; w++)
      if (valid[s * 2 + w] && tag[s * 2 + w] == line) { if (touch) recent[s] = w; return true; }
    return false;
  }
  void place(U line) {
    if (ways == 1) { U s = line & 255; valid[s] = 1; tag[s] = line; return; }
    U s = line & 127, w = !valid[s * 2] ? 0 : !valid[s * 2 + 1] ? 1 : !recent[s];
    valid[s * 2 + w] = 1; tag[s * 2 + w] = line; recent[s] = w;
  }
  // The clock at which a read of `addr`, asked at `t`, is answered.
  void read(U addr, bool fetch) {
    U line = addr >> 5, word = (addr >> 2) & 7;
    double &miss = fetch ? missF : missD, &tail = fetch ? tailF : tailD;
    if (present(line, true)) {
      double ready = t;
      if (streaming && line == filling) ready = first + ((word - began) & 7);
      else if (!streaming) ready = quiet;
      if (ready > t) { tail += ready - t; t = ready; }
      return;
    }
    double start = std::max({t, quiet, memory});
    if (start > t) { tail += start - t; }
    double accept = fetch ? fetchAccept : dataAccept;
    double got = start + FIRST + accept;
    miss += got - start; t = got;
    (fetch ? fillsF : fillsD)++;
    place(line);
    filling = line; began = word; first = got;
    memory = got + WORDS - 1;            // SDRAM is free for the next burst
    quiet = streaming ? 0 : got + WORDS - 1 + 2;
  }
  void store() {
    while (!drains.empty() && drains.front() <= t) drains.erase(drains.begin());
    if ((int)drains.size() >= buffer) { full += drains.front() - t; t = drains.front(); drains.erase(drains.begin()); }
    double begin = drains.empty() ? t : std::max(t, drains.back());
    drains.push_back(begin + DRAIN);
  }
  void step(const Op &x, const Op &y) {
    read(x.pc, true);
    if ((x.pc & 3) + x.len > 4) read(x.pc + x.len - 1, true);
    if ((x.k == LD || x.k == ST || x.k == AMO) && x.addr >= 0x80000000) {
      if (x.k != ST) read(x.addr, false);
      if (x.k != LD) store();
    }
    if (y.pc != x.pc + x.len) { turn += REDIRECT; t += REDIRECT; }
    t += 1;
  }
};
int main(int argc, char **argv) {
  double fa = argc > 1 ? atof(argv[1]) : 7.5, da = argc > 2 ? atof(argv[2]) : 9;
  Model models[] = {
    {false, 1, 1, fa, da, "as built: direct, blocked, 1 store"},
    {true, 1, 1, fa, da, "streaming fills"},
    {true, 1, 4, fa, da, "streaming, 4 stores"},
    {true, 2, 4, fa, da, "streaming, 4 stores, two-way"},
    {true, 2, 4, 1, 1, "the same, SDRAM never busy"},
  };
  Row r;
  if (fread(&r, 12, 1, stdin) != 1) return 1;
  Op x(r);
  Count n = 0;
  while (fread(&r, 12, 1, stdin)) {
    Op y(r);
    if (x.pc == y.pc && x.k == J && !x.d) continue;
    if (x.k == BAD) return 1;
    n++;
    for (auto &m : models) m.step(x, y);
    x = y;
  }
  if (!n || ferror(stdin)) return 1;
  printf("n=%llu accept=%.1f/%.1f\n", n, fa, da);
  puts("clocks/instr | fetch miss | fetch blocked | data miss | data blocked | store full | redirect | fills per 1,000 (fetch+data) | model");
  for (auto &m : models)
    printf("%.3f | %.3f | %.3f | %.3f | %.3f | %.3f | %.3f | %.1f+%.1f | %s\n", m.t / n, m.missF / n, m.tailF / n,
           m.missD / n, m.tailD / n, m.full / n, m.turn / n, 1000.0 * m.fillsF / n, 1000.0 * m.fillsD / n, m.name);
}
