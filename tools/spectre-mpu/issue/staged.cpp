// Intent: say what a staged pipeline (five or seven stages, one or two
// instructions a clock) would cost on the Spectre-MPU, clock by clock, before
// one is built (docs/2026-12-28-SPECTRE-MPU-STAGED-PIPELINE-PLAN.md).
// replay.cpp charges flat costs and assumes any number of instructions can be
// fetched in a clock; fetch.cpp follows the cache but has no pipeline. This
// has both, as a schedule: every instruction gets the clock its words were
// fetched in and the clock it executes in, and nothing else.
//
// What is modelled, and where each figure comes from:
//
//   fetch     one aligned 32-bit word a clock from the cache (FETCH words a
//             clock in the wide variants), into a buffer of QUEUE words. An
//             instruction can execute FRONT clocks after its last word was
//             fetched (five stages: F D, so 2; seven: F1 F2 D R, so 4).
//   cache     8 KiB direct mapped or two-way, 32-byte lines, as the board's.
//             A missing line is filled by a burst that starts at the wanted
//             word; that word arrives FILL_F clocks after a fetch asked and
//             FILL_D after a data access did (15 and 17: the board's Main
//             figures of 27 December 2026, SDRAM accept wait included), the
//             other seven words one a clock, and each answers as it arrives.
//             One burst or store at a time on SDRAM.
//   ports     "split": fetch and data each have a port of the cache (its
//             block RAM has two). "shared": a data access takes the clock
//             and a fetch due in it moves on a clock.
//   redirect  a taken branch or jump that was guessed costs TAKEN clocks
//             when the guess is made in decode from the instruction's own
//             bits (1 for five stages, 2 for seven), nothing when a target
//             table of BTB entries knew it at fetch. A wrong guess refetches
//             after the execute clock (FRONT clocks lost, plus the fetch).
//             Directions come from PHT two-bit counters, returns from a
//             stack of RAS addresses, other register jumps from the target
//             table or not at all.
//   operands  an ALU result is forwarded to the next clock. A loaded value
//             is ready LOAD clocks later than that (1 with one memory stage,
//             2 with two); a product likewise. A divide holds execute 32
//             clocks.
//   stores    as the board: wait in a buffer of STORES entries; each takes 6
//             clocks on SDRAM, a store that finds the buffer full holds the
//             pipeline, and a store to a missing line does not fill it.
//             "stores stay in the cache": a store marks its line and costs
//             nothing; a missing line is filled first; a marked line that
//             has to make room is written to SDRAM first (14 clocks: a
//             burst of eight words).
//   devices   an access below 0x80000000 holds the pipeline DEVICE clocks.
//   pairs     in the two-wide variants the second instruction of a clock
//             must follow the first in memory, be plain arithmetic, read
//             nothing the first writes and not write what it writes; the
//             first may be arithmetic, a load or a store (replay.cpp's rule).
//
// Not modelled: wrong-path fetches and what they do to the cache, interrupts
// and traps, scanout and the graphics engines beyond the measured accept
// wait, atomics beyond 2 clocks, self-modifying code. So the absolute figures
// are optimistic; the differences between rows are the result.
//
//   staged < trace          rows as trace.c writes them, all rows in one pass
#include "decode.h"
#include <algorithm>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <vector>
using Count = unsigned long long;
using T = long long;
struct Shape {
  const char *name;
  int front, taken, load;       // pipeline depth
  int width, fetch, queue;      // instructions and words a clock, buffer
  bool split;                   // two cache ports
  int ways, stores, pht, btb, ras;
  int memory;                   // 0 as the board, 1 stores stay in the cache, 2 nothing ever waits
};
struct Core {
  Shape s;
  enum { FILL_F = 15, FILL_D = 17, DRAIN = 6, EVICT = 14, DEVICE = 2, DIVIDE = 32 };
  // cache
  U tag[512] = {}; bool valid[512] = {}; bool recent[256] = {}; bool dirty[512] = {};
  Count evictions = 0;
  U filling = ~0u, began = 0; T first = 0;
  T memory = 0;                 // SDRAM is busy until here
  std::vector<T> drains;        // when each buffered store has left
  // predictor
  std::vector<signed char> pht; std::vector<U> btbTag, btbTo; U ras[64]; int top = 0, held = 0;
  // schedule
  T ready[32] = {}; T x = 0;    // execute clock of the last instruction
  int inClock = 0;              // instructions already in clock x
  Op last{Row{0, 0x13, 0}};
  U word = ~0u; T wordAt = 0;   // the last word fetched and when
  T fetchFree = 0;              // earliest clock of the next fetch
  std::vector<T> used;          // execute clocks of the last QUEUE words' first instructions
  std::vector<T> dataClocks;    // recent clocks the shared port served data
  Count n = 0, pairs = 0;
  // where clocks went (each added when it delays execute; a fetch that
  // missed shows as "fetch" when execute then has nothing to run)
  Count cFetchMiss = 0, cDataMiss = 0, cRedirect = 0, cTaken = 0, cLoadUse = 0, cStore = 0, cDiv = 0,
        cPort = 0, cDevice = 0, cStarve = 0;
  Count fillsF = 0, fillsD = 0, wrong = 0, guessedTaken = 0, takenAll = 0;
  explicit Core(Shape sh) : s(sh), pht(sh.pht, 1), btbTag(std::max(sh.btb, 1), ~0u), btbTo(std::max(sh.btb, 1), 0) {}
  int where(U line) {
    if (s.ways == 1) { U i = line & 255; return valid[i] && tag[i] == line ? (int)i : -1; }
    U set = line & 127;
    for (U w = 0; w < 2; w++) if (valid[set * 2 + w] && tag[set * 2 + w] == line) { recent[set] = w; return set * 2 + w; }
    return -1;
  }
  bool present(U line) { return where(line) >= 0; }
  // Puts the line in the cache; true when a line with stores in it had to
  // be written back to SDRAM first.
  bool place(U line) {
    U i;
    if (s.ways == 1) i = line & 255;
    else { U set = line & 127, w = !valid[set * 2] ? 0 : !valid[set * 2 + 1] ? 1 : !recent[set]; i = set * 2 + w; recent[set] = w; }
    bool out = valid[i] && dirty[i];
    valid[i] = true; tag[i] = line; dirty[i] = false;
    return out;
  }
  // When the word at addr can be read by a request made at clock t.
  T read(U addr, T t, bool data) {
    U line = addr >> 5, w = (addr >> 2) & 7;
    if (s.memory == 2) return t;
    if (line == filling && present(line)) return std::max(t, first + ((w - began) & 7));
    if (present(line)) return t;
    T start = std::max(t, memory);
    if (place(line)) { start += EVICT; evictions++; }
    first = start + (data ? FILL_D : FILL_F);
    memory = first + 8;
    filling = line; began = w;
    (data ? fillsD : fillsF)++;
    return first;
  }
  T fetchWord(U w, T earliest) {
    T t = std::max(earliest, fetchFree);
    // the buffer: the word QUEUE places back must have been used
    if ((int)used.size() >= s.queue) t = std::max(t, used[used.size() - s.queue] - s.front);
    if (!s.split) while (std::find(dataClocks.begin(), dataClocks.end(), t) != dataClocks.end()) { t++; cPort++; }
    T got = read(w << 2, t, false);
    cFetchMiss += got - t;
    fetchFree = got + (s.fetch == 2 && !(w & 1) ? 0 : 1);
    word = w; wordAt = got;
    return got;
  }
  void step(const Op &i, const Op &next) {
    n++;
    // ---- fetch: the words of this instruction
    U w0 = i.pc >> 2, w1 = (i.pc + i.len - 1) >> 2;
    // "sequential" is what the fetch unit did, not where the program went:
    // after a wrong guess of "taken" the next instruction follows in memory
    // and still has to be fetched again.
    bool sequential = !refetch;
    T redirectAt = sequential ? -1 : pendingRedirect;
    T got;
    if (!sequential || w0 != word) {
      if (!sequential) { fetchFree = std::max(fetchFree, redirectAt); used.clear(); word = ~0u; }
      got = (w0 == word) ? wordAt : fetchWord(w0, sequential ? 0 : redirectAt);
      if (!sequential && w0 == word) got = std::max(got, redirectAt);
    } else got = wordAt;
    if (w1 != w0) got = fetchWord(w1, 0);
    // ---- execute clock
    T want = x + 1;
    bool pair = false;
    if (s.width == 2 && inClock == 1 && sequential && i.k == ALU &&
        (last.k == ALU || last.k == LD || last.k == ST) && !i.reads(last.d) && !(last.d && last.d == i.d) &&
        got + s.front <= x && ready[i.a] <= x && ready[i.b] <= x && hold <= x) pair = true;
    T e = pair ? x : std::max(want, hold);
    if (!pair) {
      T f = got + s.front;
      if (f > e) { (sequential ? cStarve : (lastWrong ? cRedirect : cTaken)) += f - e; e = f; }
      T r = std::max(ready[i.a], ready[i.b]);
      if (r > e) { cLoadUse += r - e; e = r; }
    }
    if (pair) pairs++;
    inClock = pair ? 2 : 1;
    x = e;
    if ((int)used.size() < 64) used.push_back(e); else { used.erase(used.begin()); used.push_back(e); }
    hold = 0;
    // ---- what it does
    T out = e + 1;                                 // result forwarded to the next clock
    if (i.k == LD || i.k == ST || i.k == AMO) {
      T m = e + 1;                                 // the memory clock
      if (!s.split) { dataClocks.push_back(m); if (dataClocks.size() > 16) dataClocks.erase(dataClocks.begin()); }
      if (i.addr < 0x80000000u) { hold = m + DEVICE; cDevice += DEVICE; }
      else if (i.k == ST && s.memory == 2) {}
      else if (i.k == ST && s.memory == 1) {
        // the store goes into the cache line; a missing line is filled first
        T d = read(i.addr, m, true);
        if (d > m) { cDataMiss += d - m; hold = d; }
        dirty[where(i.addr >> 5)] = true;
      } else if (i.k == ST) {
        while (!drains.empty() && drains.front() <= m) drains.erase(drains.begin());
        if ((int)drains.size() >= s.stores) { T freeAt = drains.front(); cStore += freeAt - m; hold = freeAt; m = freeAt; drains.erase(drains.begin()); }
        T start = std::max(std::max(m, memory), drains.empty() ? 0 : drains.back());
        drains.push_back(start + DRAIN); memory = start + DRAIN;
      } else {
        T d = read(i.addr, m, true);
        if (d > m) { cDataMiss += d - m; hold = d; }
        out = d + s.load;
        if (i.k == AMO) hold = std::max(hold, d + 2);
      }
    } else if (i.k == MUL) out = e + 1 + s.load;
    else if (i.k == DIV) { hold = e + DIVIDE; out = hold; cDiv += DIVIDE; }
    else if (i.k == SYS) hold = e + 1;
    if (i.d) ready[i.d] = out;
    // ---- where the next instruction comes from
    bool taken = next.pc != i.pc + i.len;
    lastWrong = false; refetch = false;
    if (i.k == BR || i.k == J || i.k == JR || taken) {
      bool guess = false, target = false;          // guessed taken; the target was known
      U slot = s.btb ? (i.pc >> 1) % s.btb : 0;
      bool inTable = s.btb && btbTag[slot] == i.pc;
      bool isReturn = i.k == JR && (i.a == 1 || i.a == 5) && i.d == 0;
      bool isCall = (i.k == J || i.k == JR) && i.d == 1;
      if (i.k == BR) { guess = pht[(i.pc >> 1) % s.pht] >= 2; target = true; }
      else if (i.k == J) { guess = true; target = true; }
      else if (isReturn && s.ras && held) { guess = true; target = ras[(top - 1) & 63] == next.pc; }
      else if (i.k == JR) { guess = inTable; target = inTable && btbTo[slot] == next.pc; }
      if (i.k == BR) { signed char &v = pht[(i.pc >> 1) % s.pht]; v = std::clamp(v + (taken ? 1 : -1), 0, 3); }
      if (isReturn && s.ras && held) { top--; held--; }
      if (isCall && s.ras) { ras[top & 63] = i.pc + i.len; top++; held = std::min(held + 1, s.ras); }
      if (taken) takenAll++;
      // A jump's target is in its own bits, so its guess cannot be wrong.
      // (FP-RISC code has jumps to the next instruction: half of all jumps
      // in the collections trace. They redirect nothing.)
      bool right = i.k == J || (guess == taken && (!taken || target));
      if (!right) { wrong++; lastWrong = true; refetch = true; pendingRedirect = std::max(e, hold) + 1; }
      else if (taken) {
        guessedTaken++; refetch = true;
        // known at fetch from the table, or found in decode
        bool early = inTable && btbTo[slot] == next.pc;
        pendingRedirect = wordAt + 1 + (early ? 0 : s.taken);
      }
      if (s.btb && taken) { btbTag[slot] = i.pc; btbTo[slot] = next.pc; }
    }
    last = i;
  }
  T hold = 0, pendingRedirect = 0; bool lastWrong = false, refetch = false;
  void report() const {
    double k = double(x) / n;
    auto per = [&](Count c) { return double(c) / n; };
    printf("%-34s %6.3f %6.3f | %5.3f %5.3f %5.3f %5.3f %5.3f %5.3f %5.3f %5.3f | %5.1f %5.1f %5.1f\n", s.name, k, 1 / k,
           per(cStarve), per(cDataMiss), per(cRedirect), per(cTaken), per(cLoadUse),
           per(cStore), per(cPort), per(cDiv) + per(cDevice), 1000.0 * wrong / n, 1000.0 * (fillsF + fillsD) / n,
           100.0 * pairs / n);
  }
};
int main() {
  //   name, front taken load, width fetch queue, split, ways stores pht btb ras, memory
  // A: the pipeline alone. B: the guess. C: the memory system. D: depth. E: width.
  std::vector<Shape> shapes = {
      {"A1 5 stages, shared cache port",      2, 1, 1, 1, 1, 4, false, 1, 2, 64, 0, 8, 0},
      {"A2 5 stages",                         2, 1, 1, 1, 1, 4, true, 1, 2, 64, 0, 8, 0},
      {"B1 A2 without the return stack",      2, 1, 1, 1, 1, 4, true, 1, 2, 64, 0, 0, 0},
      {"B2 A2 with 1024 counters",            2, 1, 1, 1, 1, 4, true, 1, 2, 1024, 0, 8, 0},
      {"B3 B2 with 64 targets",               2, 1, 1, 1, 1, 4, true, 1, 2, 1024, 64, 8, 0},
      {"B4 B2 with 512 targets",              2, 1, 1, 1, 1, 4, true, 1, 2, 1024, 512, 8, 0},
      {"C1 B3 with 4 stores buffered",        2, 1, 1, 1, 1, 4, true, 1, 4, 1024, 64, 8, 0},
      {"C2 B3 two-way",                       2, 1, 1, 1, 1, 4, true, 2, 2, 1024, 64, 8, 0},
      {"C3 B3 stores stay in the cache",      2, 1, 1, 1, 1, 4, true, 1, 2, 1024, 64, 8, 1},
      {"C4 C3 two-way",                       2, 1, 1, 1, 1, 4, true, 2, 2, 1024, 64, 8, 1},
      {"C5 B3 if memory never waited",        2, 1, 1, 1, 1, 4, true, 1, 2, 1024, 64, 8, 2},
      {"D1 7 stages (as A2)",                 4, 2, 2, 1, 1, 4, true, 1, 2, 64, 0, 8, 0},
      {"D2 7 stages (as B3)",                 4, 2, 2, 1, 1, 4, true, 1, 2, 1024, 64, 8, 0},
      {"D3 7 stages (as C4)",                 4, 2, 2, 1, 1, 4, true, 2, 2, 1024, 64, 8, 1},
      {"D4 7 stages if memory never waited",  4, 2, 2, 1, 1, 4, true, 1, 2, 1024, 64, 8, 2},
      {"E1 B3 two wide, one word a clock",    2, 1, 1, 2, 1, 4, true, 1, 2, 1024, 64, 8, 0},
      {"E2 B3 two wide, two words",           2, 1, 1, 2, 2, 8, true, 1, 2, 1024, 64, 8, 0},
      {"E3 C4 two wide, two words",           2, 1, 1, 2, 2, 8, true, 2, 2, 1024, 64, 8, 1},
      {"E4 D3 two wide, two words",           4, 2, 2, 2, 2, 8, true, 2, 2, 1024, 64, 8, 1},
      {"E5 two wide if memory never waited",  2, 1, 1, 2, 2, 8, true, 1, 2, 1024, 64, 8, 2},
  };

  std::vector<Core> cores(shapes.begin(), shapes.end());
  Row r;
  if (fread(&r, 12, 1, stdin) != 1) return 1;
  Op a(r);
  Count kinds[BAD + 1] = {}, n = 0, bytes = 0;
  while (fread(&r, 12, 1, stdin)) {
    Op b(r);
    if (a.pc == b.pc && a.k == J && !a.d) continue;   // the shutdown spin
    n++; kinds[a.k]++; bytes += a.len;
    for (auto &c : cores) c.step(a, b);
    a = b;
  }
  if (!n || kinds[BAD]) { fprintf(stderr, "invalid stream: rows=%llu unknown=%llu\n", n, kinds[BAD]); return 1; }
  printf("n=%llu bytes/instr=%.2f loads/1k=%.0f stores/1k=%.0f branches/1k=%.0f jumps/1k=%.0f register jumps/1k=%.0f div/1k=%.2f\n",
         n, double(bytes) / n, 1000.0 * kinds[LD] / n, 1000.0 * kinds[ST] / n, 1000.0 * kinds[BR] / n,
         1000.0 * kinds[J] / n, 1000.0 * kinds[JR] / n, 1000.0 * kinds[DIV] / n);
  printf("%-34s %6s %6s | %5s %5s %5s %5s %5s %5s %5s %5s | %5s %5s %5s\n", "shape", "clk/in", "in/clk", "fetch", "dmiss",
         "wrong", "taken", "ldUse", "store", "port", "other", "wr/1k", "fl/1k", "pair%");
  for (auto &c : cores) c.report();
}
