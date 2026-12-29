// Intent: the schedule model of hdl tools/spectre-mpu/issue/staged.cpp (same
// rules and figures; read its header first), extended to price four ideas on
// the five-stage shape before any is built:
//   caches    an instruction cache apart from the data cache (sizes in
//             32-byte lines), and a next-line fetch: when a fetch fills line
//             L, or first uses a line that was fetched ahead, line L+1 is
//             filled too when SDRAM is next free. That burst holds SDRAM
//             like any other, so data fills behind it wait.
//   guess     more counters, counters indexed with branch history, more
//             targets, a deeper return stack, and a perfect guess as a bound.
//   claim     with stores kept in the cache: a store to a missing line takes
//             the line without a fill. "oracle": only when the trace shows
//             that every word of the line is then written (whole-word
//             stores) before any word not yet written is read, counted from
//             the first store to the line after the last such run ended;
//             this is what a compiler could say with cbo.zero at a new frame
//             or allocation. "all": every store miss, a bound that is not
//             safe to build.
//             "go round": a store to a missing line goes to SDRAM through
//             the store buffer (the board's keep-hit variant).
//   joins     an instruction pair that decode could run as one: the second
//             executes in the first's clock when its word was already
//             fetched. fuel: addi x27 then a branch on x27. const: lui then
//             addi on that register. compare: slt/sltu/seqz/snez then a
//             branch on the result against zero. shift: slli then
//             add/or/ori/shift-right that reads it and writes the same
//             register.
// Each cache line keeps when its burst's first word arrived, so several
// lines can be arriving; staged.cpp tracked only the latest. Not modelled,
// as there: wrong-path fetches, interrupts, scanout.
//   study TRACE      rows as trace.c writes them, in a file (read twice)
#include "decode.h"
#include <algorithm>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <string>
#include <unordered_map>
#include <vector>
using Count = unsigned long long;
using T = long long;
static const char *name(U w) {
  U f = w >> 12 & 7, rd = w >> 7 & 31, s = w >> 15 & 31;
  if ((w & 3) == 3) switch (w & 127) {
    case 0x37: return "lui"; case 0x17: return "auipc";
    case 0x13: { static const char *n[] = {"addi","slli","slti","sltiu","xori","srxi","ori","andi"};
      if (f == 3 && (w >> 20) == 1) return "seqz"; return n[f]; }
    case 0x33: { if ((w >> 25) == 1) return "muldiv";
      static const char *n[] = {"add","sll","slt","sltu","xor","srx","or","and"};
      if (f == 0 && (w >> 30 & 1)) return "sub"; if (f == 3 && s == 0) return "snez"; return n[f]; }
    case 3: { static const char *n[] = {"lb","lh","lw","l?","lbu","lhu","l?","l?"}; return n[f]; }
    case 35: { static const char *n[] = {"sb","sh","sw","s?","s?","s?","s?","s?"}; return n[f]; }
    default: return "other"; }
  switch ((w & 3) * 8 + (w >> 13 & 7)) {
    case 0: case 8: return "addi"; case 2: case 18: return "lw"; case 6: case 22: return "sw";
    case 11: return rd == 2 ? "addi" : "lui";
    case 12: { static const char *a[] = {"srxi","srxi","andi"}; static const char *b[] = {"sub","xor","or","and"};
      U q = w >> 10 & 3; return q < 3 ? a[q] : b[w >> 5 & 3]; }
    case 16: return "slli";
    case 20: return (w >> 2 & 31) && (w & 4096) ? "add" : "other";
  }
  return "other";
}
static bool is(const char *a, const char *b) { return !strcmp(a, b); }
enum { FUEL = 1, CONST = 2, COMPARE = 4, SHIFT = 8 };
// Which join class the pair (a then b) is in, 0 for none.
static int joinOf(const Op &a, U rawA, const Op &b, U rawB) {
  const char *na = name(rawA), *nb = name(rawB);
  if (is(na, "addi") && a.d == 27 && a.a == 27 && b.k == BR && b.reads(27)) return FUEL;
  if (is(na, "lui") && is(nb, "addi") && b.a == a.d && b.d == a.d) return CONST;
  if ((is(na, "slt") || is(na, "sltu") || is(na, "slti") || is(na, "sltiu") || is(na, "seqz") || is(na, "snez")) && b.k == BR &&
      a.d && ((b.a == a.d && !b.b) || (b.b == a.d && !b.a))) return COMPARE;
  if (is(na, "slli") && a.d && b.d == a.d && b.reads(a.d) && (is(nb, "add") || is(nb, "or") || is(nb, "ori") || is(nb, "srxi"))) return SHIFT;
  return 0;
}
struct Shape {
  const char *name;
  bool split;                   // fetch and data each have a port
  int ilines, dlines;           // ilines 0: one cache of dlines for both
  int ways; bool ahead;         // data (or the one) cache ways; next-line fetch
  int stores, pht, hist, btb, ras; bool perfect;
  int memory;                   // 0 as the board, 1 stores stay (fill first), 2 nothing waits, 3 stores stay when the line is there
  int claim;                    // 0 none, 1 oracle, 2 all
  int joins;
};
struct Cache {
  int lines, ways;
  std::vector<U> tag, began; std::vector<char> valid, dirty, pf, recent; std::vector<T> first;
  Cache(int l, int w) : lines(l), ways(w), tag(l), began(l), valid(l), dirty(l), pf(l), recent(l), first(l) {}
  int where(U line) {
    if (ways == 1) { U i = line % lines; return valid[i] && tag[i] == line ? (int)i : -1; }
    U set = line % (lines / 2);
    for (U w = 0; w < 2; w++) if (valid[set * 2 + w] && tag[set * 2 + w] == line) { recent[set] = w; return set * 2 + w; }
    return -1;
  }
  int place(U line, bool &out) {
    U i;
    if (ways == 1) i = line % lines;
    else { U set = line % (lines / 2), w = !valid[set * 2] ? 0 : !valid[set * 2 + 1] ? 1 : !recent[set]; i = set * 2 + w; recent[set] = w; }
    out = valid[i] && dirty[i];
    valid[i] = true; tag[i] = line; dirty[i] = false; pf[i] = false; first[i] = 0; began[i] = 0;
    return i;
  }
};
struct Core {
  Shape s;
  enum { FRONT = 2, TAKEN = 1, LOAD = 1, QUEUE = 4, FILL_F = 15, FILL_D = 17, DRAIN = 6, EVICT = 14, DEVICE = 2, DIVIDE = 32 };
  Cache dc, icOwn; Cache *ic;
  Count evictions = 0, claims = 0, joined = 0;
  T memory = 0;
  std::vector<T> drains;
  std::vector<signed char> pht; std::vector<U> btbTag, btbTo; U ras[64]; int top = 0, held = 0; U ghist = 0;
  T ready[32] = {}; T x = 0;
  Op last{Row{0, 0x13, 0}}; U lastRaw = 0x13; bool lastJoined = false;
  U word = ~0u; T wordAt = 0, fetchFree = 0;
  std::vector<T> used, dataClocks;
  Count n = 0;
  Count cFetchMiss = 0, cDataMiss = 0, cRedirect = 0, cTaken = 0, cLoadUse = 0, cStore = 0, cDiv = 0, cPort = 0, cDevice = 0, cStarve = 0;
  Count fillsF = 0, fillsD = 0, fillsA = 0, wrong = 0;
  T hold = 0, pendingRedirect = 0; bool lastWrong = false, refetch = false;
  explicit Core(Shape sh) : s(sh), dc(sh.dlines, sh.ways), icOwn(std::max(sh.ilines, 2), 1), ic(sh.ilines ? &icOwn : &dc),
                            pht(std::max(sh.pht, 1), 1), btbTag(std::max(sh.btb, 1), ~0u), btbTo(std::max(sh.btb, 1), 0) {}
  void fetchAhead(U line, T t) {
    if (ic->where(line) >= 0) return;
    T start = std::max(t, memory); bool out; int i = ic->place(line, out);
    if (out) { start += EVICT; evictions++; }
    ic->first[i] = start + FILL_F; ic->began[i] = 0; ic->pf[i] = true; memory = ic->first[i] + 8; fillsA++;
  }
  T read(Cache &c, U addr, T t, bool data) {
    U line = addr >> 5, w = (addr >> 2) & 7;
    if (s.memory == 2) return t;
    int i = c.where(line);
    if (i >= 0) {
      T r = std::max(t, c.first[i] + ((w - c.began[i]) & 7));
      if (!data && s.ahead && c.pf[i]) { c.pf[i] = false; fetchAhead(line + 1, t); }
      return r;
    }
    T start = std::max(t, memory); bool out; i = c.place(line, out);
    if (out) { start += EVICT; evictions++; }
    T first = start + (data ? FILL_D : FILL_F);
    c.first[i] = first; c.began[i] = w; memory = first + 8;
    (data ? fillsD : fillsF)++;
    if (!data && s.ahead) fetchAhead(line + 1, first);
    return first;
  }
  T fetchWord(U w, T earliest) {
    T t = std::max(earliest, fetchFree);
    if ((int)used.size() >= QUEUE) t = std::max(t, used[used.size() - QUEUE] - FRONT);
    if (!s.split) while (std::find(dataClocks.begin(), dataClocks.end(), t) != dataClocks.end()) { t++; cPort++; }
    T got = read(*ic, w << 2, t, false);
    cFetchMiss += got - t;
    fetchFree = got + 1; word = w; wordAt = got;
    return got;
  }
  void step(const Op &i, U raw, const Op &next, bool claimable) {
    n++;
    U w0 = i.pc >> 2, w1 = (i.pc + i.len - 1) >> 2;
    bool sequential = !refetch;
    T redirectAt = sequential ? -1 : pendingRedirect;
    T got;
    if (!sequential || w0 != word) {
      if (!sequential) { fetchFree = std::max(fetchFree, redirectAt); used.clear(); word = ~0u; }
      got = (w0 == word) ? wordAt : fetchWord(w0, sequential ? 0 : redirectAt);
      if (!sequential && w0 == word) got = std::max(got, redirectAt);
    } else got = wordAt;
    if (w1 != w0) got = fetchWord(w1, 0);
    // a pair that decode joins: the second runs in the first's clock
    bool join = false;
    if (s.joins && sequential && !lastJoined && hold <= x && got + FRONT <= x && (joinOf(last, lastRaw, i, raw) & s.joins)) {
      U other = i.a == last.d ? i.b : i.a;
      join = ready[other] <= x;
    }
    T e = join ? x : std::max(x + 1, hold);
    if (!join) {
      T f = got + FRONT;
      if (f > e) { (sequential ? cStarve : (lastWrong ? cRedirect : cTaken)) += f - e; e = f; }
      T r = std::max(ready[i.a], ready[i.b]);
      if (r > e) { cLoadUse += r - e; e = r; }
    } else joined++;
    lastJoined = join;
    x = e;
    if ((int)used.size() < 64) used.push_back(e); else { used.erase(used.begin()); used.push_back(e); }
    hold = 0;
    T out = e + 1;
    if (i.k == LD || i.k == ST || i.k == AMO) {
      T m = e + 1;
      if (!s.split) { dataClocks.push_back(m); if (dataClocks.size() > 16) dataClocks.erase(dataClocks.begin()); }
      bool kept = false;
      if (i.addr < 0x80000000u) { hold = m + DEVICE; cDevice += DEVICE; kept = true; }
      else if (i.k == ST && s.memory == 2) kept = true;
      else if (i.k == ST && (s.memory == 1 || s.memory == 3)) {
        int at = dc.where(i.addr >> 5);
        if (at >= 0) { dc.dirty[at] = true; kept = true; }
        else if (s.claim == 2 || (s.claim == 1 && claimable)) {
          bool pushed; at = dc.place(i.addr >> 5, pushed); dc.dirty[at] = true; claims++; kept = true;
          if (pushed) { T start = std::max(m, memory); memory = start + EVICT; hold = memory; cDataMiss += memory - m; evictions++; }
        } else if (s.memory == 1) {
          T d = read(dc, i.addr, m, true);
          if (d > m) { cDataMiss += d - m; hold = d; }
          dc.dirty[dc.where(i.addr >> 5)] = true; kept = true;
        }
      }
      if (kept) {}
      else if (i.k == ST) {
        while (!drains.empty() && drains.front() <= m) drains.erase(drains.begin());
        if ((int)drains.size() >= s.stores) { T freeAt = drains.front(); cStore += freeAt - m; hold = freeAt; m = freeAt; drains.erase(drains.begin()); }
        T start = std::max(std::max(m, memory), drains.empty() ? 0 : drains.back());
        drains.push_back(start + DRAIN); memory = start + DRAIN;
      } else {
        T d = read(dc, i.addr, m, true);
        if (d > m) { cDataMiss += d - m; hold = d; }
        out = d + LOAD;
        if (i.k == AMO) hold = std::max(hold, d + 2);
      }
    } else if (i.k == MUL) out = e + 1 + LOAD;
    else if (i.k == DIV) { hold = e + DIVIDE; out = hold; cDiv += DIVIDE; }
    else if (i.k == SYS) hold = e + 1;
    if (i.d) ready[i.d] = out;
    bool taken = next.pc != i.pc + i.len;
    lastWrong = false; refetch = false;
    if (i.k == BR || i.k == J || i.k == JR || taken) {
      bool guess = false, target = false;
      U slot = s.btb ? (i.pc >> 1) % s.btb : 0;
      bool inTable = s.btb && btbTag[slot] == i.pc;
      bool isReturn = i.k == JR && (i.a == 1 || i.a == 5) && i.d == 0;
      bool isCall = (i.k == J || i.k == JR) && i.d == 1;
      U at = ((i.pc >> 1) ^ (s.hist ? (ghist & ((1u << s.hist) - 1)) : 0)) % pht.size();
      if (i.k == BR) { guess = pht[at] >= 2; target = true; }
      else if (i.k == J) { guess = true; target = true; }
      else if (isReturn && s.ras && held) { guess = true; target = ras[(top - 1) & 63] == next.pc; }
      else if (i.k == JR) { guess = inTable; target = inTable && btbTo[slot] == next.pc; }
      if (i.k == BR) { signed char &v = pht[at]; v = std::clamp(v + (taken ? 1 : -1), 0, 3); ghist = ghist << 1 | taken; }
      if (isReturn && s.ras && held) { top--; held--; }
      if (isCall && s.ras) { ras[top & 63] = i.pc + i.len; top++; held = std::min(held + 1, s.ras); }
      bool right = s.perfect || i.k == J || (guess == taken && (!taken || target));
      if (!right) { wrong++; lastWrong = true; refetch = true; pendingRedirect = std::max(e, hold) + 1; }
      else if (taken) {
        refetch = true;
        bool early = s.perfect || (inTable && btbTo[slot] == next.pc);
        pendingRedirect = wordAt + 1 + (early ? 0 : TAKEN);
      }
      if (s.btb && taken) { btbTag[slot] = i.pc; btbTo[slot] = next.pc; }
    }
    last = i; lastRaw = raw;
  }
  void report(double base) const {
    double k = double(x) / n;
    auto per = [&](Count c) { return double(c) / n; };
    printf("%-44s %6.3f %+6.1f%% | %5.3f %5.3f %5.3f %5.3f %5.3f %5.3f %5.3f | %5.1f %5.1f %5.1f %5.1f %5.1f %5.1f\n", s.name, k, 100 * (k / base - 1),
           per(cStarve), per(cDataMiss), per(cRedirect), per(cTaken), per(cLoadUse), per(cStore), per(cPort),
           1000.0 * wrong / n, 1000.0 * fillsF / n, 1000.0 * fillsA / n, 1000.0 * fillsD / n, 1000.0 * claims / n, 100.0 * joined / n);
  }
};
int main(int argc, char **argv) {
  if (argc < 2) return 1;
  // ---- pass 1: which stores start a run that overwrites their whole line
  std::vector<bool> claimable;
  {
    FILE *f = fopen(argv[1], "rb"); if (!f) return 1;
    struct Run { long start = -1; unsigned char mask = 0; };
    std::unordered_map<U, Run> runs; Row r; long ordinal = 0;
    while (fread(&r, 12, 1, f)) {
      Op o(r); if (o.k != LD && o.k != ST && o.k != AMO) continue;
      if (r.addr < 0x80000000u) { if (o.k == ST) { claimable.push_back(false); ordinal++; } continue; }
      U line = r.addr >> 5, w = r.addr >> 2 & 7; Run &run = runs[line];
      if (o.k == ST) {
        claimable.push_back(false);
        if (run.start < 0) { run.start = ordinal; run.mask = 0; }
        if (is(name(r.raw), "sw")) run.mask |= 1 << w;
        if (run.mask == 255) { claimable[run.start] = true; run.start = -1; }
        ordinal++;
      } else if (run.start >= 0 && (o.k == AMO || !(run.mask >> w & 1))) run.start = -1;
    }
    fclose(f);
  }
  //  name, split, ilines dlines, ways ahead, stores pht hist btb ras perfect, memory claim joins
  std::vector<Shape> shapes = {
      {"0  base: 5 stages, pipe3's fetch and guess", false, 0, 256, 1, false, 2, 64, 0, 0, 0, false, 0, 0, 0},
      {"G1 base + 8 return addresses",               false, 0, 256, 1, false, 2, 64, 0, 0, 8, false, 0, 0, 0},
      {"G2 G1 + 1024 counters",                      false, 0, 256, 1, false, 2, 1024, 0, 0, 8, false, 0, 0, 0},
      {"G3 G1 + 4096 counters",                      false, 0, 256, 1, false, 2, 4096, 0, 0, 8, false, 0, 0, 0},
      {"G4 G1 + 4096 counters, 8 bits of history",   false, 0, 256, 1, false, 2, 4096, 8, 0, 8, false, 0, 0, 0},
      {"G5 G2 + 64 targets",                         false, 0, 256, 1, false, 2, 1024, 0, 64, 8, false, 0, 0, 0},
      {"G6 G2 + 512 targets",                        false, 0, 256, 1, false, 2, 1024, 0, 512, 8, false, 0, 0, 0},
      {"G7 G2 + 512 targets, 16 return addresses",   false, 0, 256, 1, false, 2, 1024, 0, 512, 16, false, 0, 0, 0},
      {"G8 a perfect guess (bound)",                 false, 0, 256, 1, false, 2, 64, 0, 0, 8, true, 0, 0, 0},
      {"P  G5: the base for the rows below",         false, 0, 256, 1, false, 2, 1024, 0, 64, 8, false, 0, 0, 0},
      {"I1 P, one cache with two ports",             true, 0, 256, 1, false, 2, 1024, 0, 64, 8, false, 0, 0, 0},
      {"I2 I1 + next-line fetch",                    true, 0, 256, 1, true, 2, 1024, 0, 64, 8, false, 0, 0, 0},
      {"I3 4 KiB instructions + 4 KiB data",         true, 128, 128, 1, false, 2, 1024, 0, 64, 8, false, 0, 0, 0},
      {"I4 I3 + next-line fetch",                    true, 128, 128, 1, true, 2, 1024, 0, 64, 8, false, 0, 0, 0},
      {"I5 2 KiB instructions + 8 KiB data",         true, 64, 256, 1, false, 2, 1024, 0, 64, 8, false, 0, 0, 0},
      {"I6 4 KiB instructions + 8 KiB data",         true, 128, 256, 1, false, 2, 1024, 0, 64, 8, false, 0, 0, 0},
      {"I7 I6 + next-line fetch",                    true, 128, 256, 1, true, 2, 1024, 0, 64, 8, false, 0, 0, 0},
      {"I8 8 KiB instructions + 8 KiB data",         true, 256, 256, 1, false, 2, 1024, 0, 64, 8, false, 0, 0, 0},
      {"I9 I8 + next-line fetch",                    true, 256, 256, 1, true, 2, 1024, 0, 64, 8, false, 0, 0, 0},
      {"S1 P, stores stay, fill first",              false, 0, 256, 1, false, 2, 1024, 0, 64, 8, false, 1, 0, 0},
      {"S2 P, stores stay, missing line goes round", false, 0, 256, 1, false, 2, 1024, 0, 64, 8, false, 3, 0, 0},
      {"S3 S2 + claim (oracle)",                     false, 0, 256, 1, false, 2, 1024, 0, 64, 8, false, 3, 1, 0},
      {"S4 S1 + claim (oracle)",                     false, 0, 256, 1, false, 2, 1024, 0, 64, 8, false, 1, 1, 0},
      {"S5 claim every store miss (bound, unsafe)",  false, 0, 256, 1, false, 2, 1024, 0, 64, 8, false, 1, 2, 0},
      {"J1 P + fuel pair",                           false, 0, 256, 1, false, 2, 1024, 0, 64, 8, false, 0, 0, FUEL},
      {"J2 P + lui/addi pair",                       false, 0, 256, 1, false, 2, 1024, 0, 64, 8, false, 0, 0, CONST},
      {"J3 P + compare/branch pair",                 false, 0, 256, 1, false, 2, 1024, 0, 64, 8, false, 0, 0, COMPARE},
      {"J4 P + shift pair",                          false, 0, 256, 1, false, 2, 1024, 0, 64, 8, false, 0, 0, SHIFT},
      {"J5 P + all four pairs",                      false, 0, 256, 1, false, 2, 1024, 0, 64, 8, false, 0, 0, 15},
      {"A1 I7 + S3 + J5 (12 KiB of cache)",          true, 128, 256, 1, true, 2, 1024, 0, 64, 8, false, 3, 1, 15},
      {"A2 I4 + S3 + J5 (8 KiB of cache)",           true, 128, 128, 1, true, 2, 1024, 0, 64, 8, false, 3, 1, 15},
      {"A3 I2 + S3 + J5 (8 KiB, one cache)",         true, 0, 256, 1, true, 2, 1024, 0, 64, 8, false, 3, 1, 15},
      {"A4 I1 + S3 + J5 (8 KiB, one cache, no ahead)", true, 0, 256, 1, false, 2, 1024, 0, 64, 8, false, 3, 1, 15},
      {"K1 one 16 KiB cache, shared port",           false, 0, 512, 1, false, 2, 1024, 0, 64, 8, false, 0, 0, 0},
      {"K2 one 16 KiB cache, two ports",             true, 0, 512, 1, false, 2, 1024, 0, 64, 8, false, 0, 0, 0},
      {"K3 one 16 KiB cache, two ports, two-way",    true, 0, 512, 2, false, 2, 1024, 0, 64, 8, false, 0, 0, 0},
      {"K4 one 8 KiB cache, two ports, two-way",     true, 0, 256, 2, false, 2, 1024, 0, 64, 8, false, 0, 0, 0},
      {"K5 16 KiB instructions + 16 KiB data",       true, 512, 512, 1, false, 2, 1024, 0, 64, 8, false, 0, 0, 0},
      {"K6 one 32 KiB cache, two ports",             true, 0, 1024, 1, false, 2, 1024, 0, 64, 8, false, 0, 0, 0},
      {"K7 K2 + S3 + J5",                            true, 0, 512, 1, false, 2, 1024, 0, 64, 8, false, 3, 1, 15},
      {"K8 I8 + S3 + J5 (8 KiB + 8 KiB)",            true, 256, 256, 1, false, 2, 1024, 0, 64, 8, false, 3, 1, 15},
      {"Z  P if memory never waited (bound)",        false, 0, 256, 1, false, 2, 1024, 0, 64, 8, false, 2, 0, 0},
  };
  std::vector<Core> cores(shapes.begin(), shapes.end());
  FILE *f = fopen(argv[1], "rb"); Row r;
  if (fread(&r, 12, 1, f) != 1) return 1;
  Op a(r); U rawA = r.raw; Count n = 0, stores = 0, can = 0; long ordinal = 0;
  while (fread(&r, 12, 1, f)) {
    Op b(r);
    bool c = false;
    if (a.k == ST) { c = claimable[ordinal++]; }
    if (a.pc == b.pc && a.k == J && !a.d) continue;
    if (a.k == ST) { stores++; can += c; }
    n++;
    for (auto &core : cores) core.step(a, rawA, b, c);
    a = b; rawA = r.raw;
  }
  printf("%s: n=%llu, stores %.1f%%, of which %.1f%% start a run that overwrites their line\n", argv[1], n, 100.0 * stores / n, stores ? 100.0 * can / stores : 0);
  printf("%-44s %6s %7s | %5s %5s %5s %5s %5s %5s %5s | %5s %5s %5s %5s %5s %5s\n", "shape", "clk/in", "vs", "fetch", "dmiss", "wrong", "taken", "ldUse", "store", "port",
         "wr/1k", "ff/1k", "fa/1k", "fd/1k", "cl/1k", "join%");
  double base = double(cores[0].x) / cores[0].n, p = 0;
  for (auto &c : cores) {
    if (c.s.name[0] == 'P') p = double(c.x) / c.n;
    c.report(p ? p : base);
  }
}
