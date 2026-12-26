// Integer RV32IMAC dependency decoder. Serialized CSR/fence ops need no pairing
// metadata.
#include <cstdint>
using U = uint32_t;
struct Row {
  U pc, raw, addr;
};
static_assert(sizeof(Row) == 12);
enum Kind { ALU, LD, ST, BR, J, JR, MUL, DIV, SYS, AMO, BAD };
struct Op {
  U pc, addr, len, a = 0, b = 0, d = 0;
  Kind k = BAD;
  bool reads(U r) const { return r && (r == a || r == b); }
  explicit Op(Row r) : pc(r.pc), addr(r.addr), len((r.raw & 3) == 3 ? 4 : 2) {
    U w = r.raw, rd = w >> 7 & 31, s = w >> 15 & 31, t = w >> 20 & 31,
      f = w >> 12 & 7;
    if (len == 4) {
      switch (w & 127) {
      case 0x37:
      case 0x17:
        k = ALU;
        d = rd;
        break;
      case 0x13:
        k = ALU;
        a = s;
        d = rd;
        break;
      case 0x33:
        k = (w >> 25) == 1 ? (f >= 4 ? DIV : MUL) : ALU;
        a = s;
        b = t;
        d = rd;
        break;
      case 3:
        k = LD;
        a = s;
        d = rd;
        break;
      case 35:
        k = ST;
        a = s;
        b = t;
        break;
      case 99:
        k = BR;
        a = s;
        b = t;
        break;
      case 111:
        k = J;
        d = rd;
        break;
      case 103:
        k = JR;
        a = s;
        d = rd;
        break;
      case 47:
        k = AMO;
        a = s;
        b = t;
        d = rd;
        break;
      case 115:
      case 15:
        k = SYS;
        break;
      }
      return;
    }
    U x = 8 + (rd & 7), y = 8 + ((w >> 2) & 7), z = w >> 2 & 31;
    switch ((w & 3) * 8 + (w >> 13)) {
    case 0:
      k = ALU;
      a = 2;
      d = y;
      break;
    case 2:
      k = LD;
      a = x;
      d = y;
      break;
    case 6:
      k = ST;
      a = x;
      b = y;
      break;
    case 8:
    case 16:
      k = ALU;
      a = d = rd;
      break;
    case 9:
    case 13:
      k = J;
      d = (w >> 13) == 1;
      break;
    case 10:
      k = ALU;
      d = rd;
      break;
    case 11:
      k = ALU;
      d = rd;
      if (rd == 2)
        a = 2;
      break;
    case 12:
      k = ALU;
      a = d = x;
      if (((w >> 10) & 3) == 3)
        b = y;
      break;
    case 14:
    case 15:
      k = BR;
      a = x;
      break;
    case 18:
      k = LD;
      a = 2;
      d = rd;
      break;
    case 20:
      if (z) {
        k = ALU;
        d = rd;
        b = z;
        if (w & 4096)
          a = rd;
      } else if (rd) {
        k = JR;
        a = rd;
        d = (w >> 12) & 1;
      } else
        k = SYS;
      break;
    case 22:
      k = ST;
      a = 2;
      b = z;
      break;
    }
  }
};
