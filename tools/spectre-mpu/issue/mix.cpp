// Intent: count, on a retired-instruction trace (Row stream of trace.c), how often the
// code shapes FP-RISC emits occur, to rank microarchitecture ideas before building any.
// Everything is a count of retired instructions; no timing is modelled except one
// 8 KiB direct-mapped, 32-byte-line data cache used to class store misses.
#include "decode.h"
#include <cstdio>
#include <map>
#include <string>
#include <unordered_map>
#include <vector>
#include <algorithm>
using namespace std;
static const char *name(U w) {
  U f = w >> 12 & 7, rd = w >> 7 & 31, s = w >> 15 & 31;
  if ((w & 3) == 3) switch (w & 127) {
    case 0x37: return "lui"; case 0x17: return "auipc";
    case 0x13: { static const char *n[] = {"addi","slli","slti","sltiu","xori","srxi","ori","andi"};
      if (f == 0 && s == 0) return "li"; if (f == 0 && (w >> 20) == 0) return "mv";
      if (f == 3 && (w >> 20) == 1) return "seqz"; return n[f]; }
    case 0x33: { if ((w >> 25) == 1) return f >= 4 ? "div" : "mul";
      static const char *n[] = {"add","sll","slt","sltu","xor","srx","or","and"};
      if (f == 0 && (w >> 30 & 1)) return "sub"; if (f == 3 && s == 0) return "snez"; return n[f]; }
    case 3: { static const char *n[] = {"lb","lh","lw","l?","lbu","lhu","l?","l?"}; return n[f]; }
    case 35: { static const char *n[] = {"sb","sh","sw","s?","s?","s?","s?","s?"}; return n[f]; }
    case 99: { static const char *n[] = {"beq","bne","b?","b?","blt","bge","bltu","bgeu"}; return n[f]; }
    case 111: return rd == 1 ? "call" : "j";
    case 103: return rd == 0 && s == 1 ? "ret" : rd == 1 ? "icall" : "ijump";
    case 47: return "amo"; default: return "sys"; }
  U z = w >> 2 & 31;
  switch ((w & 3) * 8 + (w >> 13 & 7)) {
    case 0: return "addi"; case 2: return "lw"; case 6: return "sw";
    case 8: return "addi"; case 9: return "call"; case 13: return "j"; case 10: return "li";
    case 11: return rd == 2 ? "addi" : "lui";
    case 12: { static const char *a[] = {"srxi","srxi","andi"}; static const char *b[] = {"sub","xor","or","and"};
      U q = w >> 10 & 3; return q < 3 ? a[q] : b[w >> 5 & 3]; }
    case 14: return "beq"; case 15: return "bne"; case 16: return "slli";
    case 18: return "lw"; case 22: return "sw";
    case 20: return z ? ((w & 4096) ? "add" : "mv") : rd ? ((w & 4096) ? "icall" : (rd == 1 ? "ret" : "ijump")) : "sys";
  }
  return "?";
}
struct Line { U tag = ~0u; bool byStore = false, readOld = false; unsigned char written = 0; };
int main(int argc, char **argv) {
  Row r, nx; if (fread(&r, sizeof r, 1, stdin) != 1) return 1;
  unsigned long long n = 0, bytes = 0, c16 = 0;
  map<string, unsigned long long> names, pairs;
  unsigned long long fuel = 0, fuelTaken = 0, stackchk = 0, br = 0, brTaken = 0, brFwd = 0, brFwdTaken = 0;
  unordered_map<U, pair<unsigned, unsigned>> site; // pc -> (seen, taken)
  unsigned long long ld = 0, st = 0, use1 = 0, use2 = 0, chain1 = 0, chain2 = 0, ldBr1 = 0;
  unsigned long long calls = 0, icalls = 0, rets = 0, ijumps = 0, jumps = 0, rasOk = 0, itOk = 0;
  vector<U> ras; unordered_map<U, U> last;
  unsigned long long boolBr = 0, luiAddi = 0, rc = 0, tagAnd = 0;
  unsigned long long dmissL = 0, dmissS = 0, useless = 0, full = 0, stFresh = 0, stSp = 0;
  vector<Line> cache(256); unordered_map<U, char> touched;
  auto retire = [&](Line &l) { if (l.tag != ~0u && l.byStore && !l.readOld) { useless++; full += l.written == 255; } };
  Op p1(r), p2(r); p1.k = p2.k = BAD; p1.d = p2.d = 0; U p1raw = 0; string p1name = "";
  struct Rec { U addr; bool load; }; Rec hist[4] = {}; // recent memory accesses, for load..store on one word
  bool more = true;
  while (more) {
    more = fread(&nx, sizeof nx, 1, stdin) == 1;
    Op o(r); const char *nm = name(r.raw); n++; bytes += o.len; c16 += o.len == 2; names[nm]++;
    if (!p1name.empty()) pairs[p1name + " " + nm]++;
    bool taken = more && nx.pc != r.pc + o.len;
    if (o.k == BR) {
      br++; brTaken += taken; auto &s = site[r.pc]; s.first++; s.second += taken;
      if (o.a == 27 || o.b == 27) { fuel += 2; fuelTaken += taken; }
      if (p1.d && o.reads(p1.d) && (p1name == "seqz" || p1name == "snez" || p1name == "slt" || p1name == "sltu" || p1name == "slti" || p1name == "sltiu")) boolBr++;
      if (p1name == "andi" && o.reads(p1.d)) tagAnd++;
      if (p1.k == LD && o.reads(p1.d)) ldBr1++;
    }
    if (string(nm) == "sub" && o.a == 2) stackchk++;
    if (p1name == "lui" && (string(nm) == "addi") && o.a == p1.d && o.d == p1.d) luiAddi++;
    if (p1.k == LD && o.reads(p1.d)) { use1++; if (o.k == LD && o.a == p1.d) chain1++; }
    else if (p2.k == LD && o.reads(p2.d) && p1.d != p2.d) { use2++; if (o.k == LD && o.a == p2.d) chain2++; }
    string s = nm;
    if (s == "call") { calls++; ras.push_back(r.pc + o.len); }
    else if (s == "icall") { icalls++; ras.push_back(r.pc + o.len); if (more) { itOk += last[r.pc] == nx.pc; last[r.pc] = nx.pc; } }
    else if (s == "ret") { rets++; if (!ras.empty()) { rasOk += more && ras.back() == nx.pc; ras.pop_back(); } }
    else if (s == "ijump") { ijumps++; if (more) { itOk += last[r.pc] == nx.pc; last[r.pc] = nx.pc; } }
    else if (s == "j") jumps++;
    if (ras.size() > 16) ras.erase(ras.begin());
    if (o.k == LD || o.k == ST) {
      bool isSt = o.k == ST; (isSt ? st : ld)++;
      U a = r.addr, lineNo = a >> 5, word = a >> 2 & 7; Line &l = cache[lineNo & 255];
      bool whole = s == "lw" || s == "sw";
      if (isSt) { for (auto &h : hist) if (h.load && h.addr == a) { rc++; break; }
        if (!touched.count(lineNo)) stFresh++; if (o.a == 2 || o.a == 8) stSp++; }
      touched[lineNo] = 1;
      if (l.tag != lineNo) { retire(l); l = Line(); l.tag = lineNo; l.byStore = isSt; (isSt ? dmissS : dmissL)++; }
      if (isSt) { if (whole) l.written |= 1 << word; }
      else if (!(l.written >> word & 1)) l.readOld = true;
      hist[3] = hist[2]; hist[2] = hist[1]; hist[1] = hist[0]; hist[0] = {a, !isSt};
    } else { hist[3] = hist[2]; hist[2] = hist[1]; hist[1] = hist[0]; hist[0] = {0, false}; }
    p2 = p1; p1 = o; p1raw = r.raw; p1name = nm; r = nx;
  }
  for (auto &l : cache) retire(l);
  unsigned long long never = 0, always = 0; 
  for (auto &kv : site) { if (!kv.second.second) never += kv.second.first; if (kv.second.second == kv.second.first) always += kv.second.first; }
  auto pc = [&](unsigned long long x) { return 100.0 * x / n; };
  printf("%s: %llu instructions, %.2f bytes each, %.1f%% 16-bit\n", argc > 1 ? argv[1] : "trace", n, 1.0 * bytes / n, pc(c16));
  printf("percent of instructions:\n");
  printf("  loads %.1f  stores %.1f  branches %.1f (taken %.1f)  calls %.1f  indirect calls %.2f  returns %.1f  other indirect %.2f  plain jumps %.1f\n", pc(ld), pc(st), pc(br), pc(brTaken), pc(calls), pc(icalls), pc(rets), pc(ijumps), pc(jumps));
  printf("  fuel check (addi+branch) %.1f, of which branch falls through to refill %.3f%% of checks\n", pc(fuel), fuel ? 200.0 * (fuel / 2 - fuelTaken) / fuel : 0);
  printf("  stack check starts (sub from sp) %.2f (x about 5 instructions = %.1f)\n", pc(stackchk), 5 * pc(stackchk));
  printf("  branch right after set-less-than/seqz/snez of its operand %.1f   after andi %.1f   lui+addi same register %.1f\n", pc(boolBr), pc(tagAnd), pc(luiAddi));
  printf("  load used by the next instruction %.1f (as an address of a load %.1f, by a branch %.1f)  used one later %.1f (address of a load %.1f)\n", pc(use1), pc(chain1), pc(ldBr1), pc(use2), pc(chain2));
  printf("  store to a word loaded within the 4 instructions before %.1f\n", pc(rc));
  printf("branches: %.1f%% of them at sites never taken in this trace, %.1f%% at sites always taken\n", 100.0 * never / br, 100.0 * always / br);
  printf("returns: %.1f%% match a 16-entry return stack.  indirect calls and jumps: %.1f%% go where that site last went\n", rets ? 100.0 * rasOk / rets : 0, icalls + ijumps ? 100.0 * itOk / (icalls + ijumps) : 0);
  printf("stores: %.1f%% through sp or s0;  %.1f%% are the first touch of their 32-byte line in the trace\n", 100.0 * stSp / st, 100.0 * stFresh / st);
  printf("data cache (8 KiB direct, data only): load misses %.2f per 1000 instructions, store misses %.2f; %.0f%% of store-miss fills were never read (every word read was written first), %.0f%% had all 8 words overwritten\n", 1000.0 * dmissL / n, 1000.0 * dmissS / n, dmissS ? 100.0 * useless / dmissS : 0, dmissS ? 100.0 * full / dmissS : 0);
  vector<pair<unsigned long long, string>> v; for (auto &kv : names) v.push_back({kv.second, kv.first}); sort(v.rbegin(), v.rend());
  printf("top instructions:"); for (size_t i = 0; i < 16 && i < v.size(); i++) printf(" %s %.1f", v[i].second.c_str(), pc(v[i].first)); printf("\n");
  v.clear(); for (auto &kv : pairs) v.push_back({kv.second, kv.first}); sort(v.rbegin(), v.rend());
  printf("top adjacent pairs:"); for (size_t i = 0; i < 16 && i < v.size(); i++) printf(" [%s] %.1f", v[i].second.c_str(), pc(v[i].first)); printf("\n\n");
}
