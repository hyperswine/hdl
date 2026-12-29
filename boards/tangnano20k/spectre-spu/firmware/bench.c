/* Intent: measure the Spectre-SPU as a server processor and check it at the
 * same time. Each kernel prints one line:
 *
 *     NAME CHECKSUM CLOCKS INSTRUCTIONS
 *
 * (three hexadecimal words). Clocks and instructions are mcycle and minstret
 * around the kernel, so instructions a second = clock x instructions /
 * clocks. The checksum must equal what the same source gives on the host
 * (tools/spectre-spu/bench.py compiles this file with -DHOST and compares),
 * so a wrong answer from the fabric or the memory shows as a failed line and
 * not as a fast one.
 *
 * The kernels are chosen for what a server does, and each leans on a
 * different part of the machine: small hot loops, calls and returns, byte
 * parsing, sorting in the cache, a hash table and a linked list larger than
 * the cache, and block copies. The last lines check what this board adds to
 * the Spectre-MPU: atomics anywhere in SDRAM and a cached top bank.
 *
 * Runs in SDRAM under the UART ROM (which loads an image over 12 KiB at
 * 0x80040000). No data or bss: state is on the stack or in the arena. */
#include <stdint.h>
#define ARENA_BYTES (6u << 20)
#ifdef HOST
#include <stdio.h>
#include <stdlib.h>
static uint8_t *arena;
static void emit(const char *name, uint32_t sum, uint32_t clocks, uint32_t count) {
  (void)clocks, (void)count;
  printf("%s %08x\n", name, sum);
}
#define START()
#define STOP(name, sum) emit(name, sum, 0, 0)
#else
#define REG(a) (*(volatile uint32_t *)(a))
#define UART_TX REG(0x10000000u)
#define UART_STATUS REG(0x10000004u)
/* The image sits at 0x80040000; the arena is the 6 MiB from 0x80100000 and
 * the stack is at the top of SDRAM, in the bank the Spectre-MPU's cache
 * leaves out. */
#define arena ((uint8_t *)0x80100000u)
__asm__(".section .text.entry,\"ax\"\n.globl _start\n_start:\n"
        "  li sp, 0x80800000\n  call bench\n  jr zero\n.text\n");
static void put(char c) {
  while (!(UART_STATUS & 1u)) {
  }
  UART_TX = (uint32_t)c;
}
static void text(const char *s) {
  while (*s)
    put(*s++);
}
static void number(uint32_t n) {
  put(' ');
  for (int i = 28; i >= 0; i -= 4)
    put("0123456789abcdef"[(n >> i) & 15u]);
}
static inline uint32_t clocks(void) {
  uint32_t v;
  __asm__ volatile("csrr %0, mcycle" : "=r"(v));
  return v;
}
static inline uint32_t retired(void) {
  uint32_t v;
  __asm__ volatile("csrr %0, minstret" : "=r"(v));
  return v;
}
#define START() uint32_t c0 = clocks(), r0 = retired()
#define STOP(name, sum)                                                        \
  do {                                                                         \
    uint32_t c1 = clocks(), r1 = retired();                                    \
    text(name);                                                                \
    number(sum);                                                               \
    number(c1 - c0);                                                           \
    number(r1 - r0);                                                           \
    put('\n');                                                                 \
  } while (0)
#endif

#define NOINLINE __attribute__((noinline))
static inline uint32_t next(uint32_t x) {
  x ^= x << 13;
  x ^= x >> 17;
  x ^= x << 5;
  return x;
}
static inline uint32_t *words(uint32_t byte) { return (uint32_t *)(arena + byte); }

/* A hot loop of shifts, adds and branches the predictor can mostly learn. */
static NOINLINE uint32_t mix(uint32_t rounds) {
  uint32_t x = 0x2545f491u, sum = 0;
  for (uint32_t i = 0; i < rounds; i++) {
    x = next(x);
    if (x & 1u)
      sum += x >> 3;
    else
      sum ^= x << 1;
    if ((x & 0xf0u) == 0x50u)
      sum = (sum << 7) | (sum >> 25);
  }
  return sum;
}

/* Calls and returns: the return stack and the jump table. */
static NOINLINE uint32_t fib(uint32_t n) { return n < 2 ? n : fib(n - 1) + fib(n - 2); }

/* Multiply and divide. */
static NOINLINE uint32_t muldiv(uint32_t rounds) {
  uint32_t x = 0x12345678u, sum = 0;
  for (uint32_t i = 0; i < rounds; i++) {
    x = next(x);
    uint32_t a = x, b = (x >> 9) | 1u;
    sum += a * b;
    sum ^= a / b;
    sum += a % b;
    sum += (uint32_t)(((int64_t)(int32_t)a * (int32_t)b) >> 32);
  }
  return sum;
}

/* Parse a request-shaped text: find line ends, split on separators, turn
 * digits into numbers. Bytes in a 64 KiB buffer. */
static NOINLINE uint32_t parse(uint32_t passes) {
  uint8_t *buf = arena;
  const uint32_t size = 65536;
  uint32_t x = 0x9e3779b9u;
  for (uint32_t i = 0; i < size; i++) {
    x = next(x);
    uint32_t k = x % 40u;
    buf[i] = k < 10 ? (uint8_t)('0' + k) : k < 36 ? (uint8_t)('a' + k - 10) : k == 36 ? ' ' : k == 37 ? '=' : k == 38 ? '&' : '\n';
  }
  uint32_t sum = 0;
  for (uint32_t p = 0; p < passes; p++) {
    uint32_t value = 0, fields = 0, lines = 0, hash = 5381;
    for (uint32_t i = 0; i < size; i++) {
      uint8_t ch = buf[i];
      if (ch >= '0' && ch <= '9')
        value = value * 10u + (ch - '0');
      else if (ch == '\n') {
        lines++;
        sum += value + hash;
        value = 0;
        hash = 5381;
      } else if (ch == '&' || ch == '=' || ch == ' ') {
        fields++;
        sum ^= value;
        value = 0;
      } else
        hash = hash * 33u + ch;
    }
    sum += fields * 31u + lines;
  }
  return sum;
}

/* Sort 4,096 words (16 KiB) with a shell sort, several times. */
static NOINLINE uint32_t sort(uint32_t passes) {
  uint32_t *v = words(0);
  const uint32_t n = 4096;
  uint32_t sum = 0, x = 0xdeadbeefu;
  for (uint32_t p = 0; p < passes; p++) {
    for (uint32_t i = 0; i < n; i++)
      v[i] = x = next(x);
    for (uint32_t gap = n / 2; gap > 0; gap /= 2)
      for (uint32_t i = gap; i < n; i++) {
        uint32_t t = v[i], j = i;
        for (; j >= gap && v[j - gap] > t; j -= gap)
          v[j] = v[j - gap];
        v[j] = t;
      }
    for (uint32_t i = 0; i < n; i += 97)
      sum = sum * 31u + v[i];
  }
  return sum;
}

/* An open-addressed hash table of 2^17 slots of two words (1 MiB): insert
 * 60,000 keys, then look up 120,000, half of them present. */
static NOINLINE uint32_t hash(void) {
  uint32_t *t = words(0);
  const uint32_t slots = 1u << 17;
  for (uint32_t i = 0; i < 2 * slots; i++)
    t[i] = 0;
  uint32_t x = 0x1badb002u, sum = 0;
  for (uint32_t i = 0; i < 60000; i++) {
    x = next(x);
    uint32_t key = x | 1u, s = (key * 0x9e3779b1u) >> 15;
    while (t[2 * s] && t[2 * s] != key)
      s = (s + 1) & (slots - 1);
    t[2 * s] = key;
    t[2 * s + 1] += i;
  }
  uint32_t y = 0x1badb002u, z = 0x7f4a7c15u;
  for (uint32_t i = 0; i < 120000; i++) {
    uint32_t key;
    if (i & 1u) {
      y = next(y);
      key = y | 1u;
    } else {
      z = next(z);
      key = z | 1u;
    }
    uint32_t s = (key * 0x9e3779b1u) >> 15;
    while (t[2 * s] && t[2 * s] != key)
      s = (s + 1) & (slots - 1);
    sum += t[2 * s] ? t[2 * s + 1] : 1u;
  }
  return sum;
}

/* A linked list of 2^16 nodes of four words (1 MiB) in a shuffled order,
 * walked eight times: every step is a load whose address the last load
 * gave. Links are node numbers, so the host gives the same answer. */
static NOINLINE uint32_t list(void) {
  uint32_t *node = words(0);
  const uint32_t n = 1u << 16;
  uint32_t *order = words(2u << 20);
  for (uint32_t i = 0; i < n; i++)
    order[i] = i;
  uint32_t x = 0xc0ffee11u;
  for (uint32_t i = n - 1; i > 0; i--) {
    x = next(x);
    uint32_t j = x % (i + 1), t = order[i];
    order[i] = order[j];
    order[j] = t;
  }
  for (uint32_t i = 0; i < n; i++) {
    uint32_t at = order[i];
    node[4 * at] = order[(i + 1) & (n - 1)];
    node[4 * at + 1] = at * 2654435761u;
  }
  uint32_t sum = 0, at = order[0];
  for (uint32_t i = 0; i < 8 * n; i++) {
    sum += node[4 * at + 1];
    at = node[4 * at];
  }
  return sum + at;
}

/* Fill 2 MiB, copy it to the next 2 MiB a word at a time, and sum the copy:
 * lines written faster than they are read back. */
static NOINLINE uint32_t copy(void) {
  uint32_t *from = words(0), *to = words(2u << 20);
  const uint32_t n = (2u << 20) / 4;
  uint32_t x = 0x0ddba11u, sum = 0;
  for (uint32_t i = 0; i < n; i++)
    from[i] = x = next(x);
  for (uint32_t i = 0; i < n; i++)
    to[i] = from[i];
  for (uint32_t i = 0; i < n; i++)
    sum = (sum << 1 | sum >> 31) ^ to[i];
  return sum;
}

/* All of the arena written with an address pattern and read back twice,
 * bytes and halves included: the memory check. */
static NOINLINE uint32_t memory(void) {
  uint32_t *w = words(0);
  const uint32_t n = ARENA_BYTES / 4;
  uint32_t bad = 0;
  for (uint32_t i = 0; i < n; i++)
    w[i] = (i * 0x9e3779b1u) ^ 0x5a5a5a5au;
  for (uint32_t pass = 0; pass < 2; pass++)
    for (uint32_t i = 0; i < n; i++)
      bad += w[i] != ((i * 0x9e3779b1u) ^ 0x5a5a5a5au);
  uint8_t *b = arena;
  uint16_t *h = (uint16_t *)arena;
  for (uint32_t i = 0; i < 65536; i++)
    b[i * 61u + 1] = (uint8_t)(i * 7u);
  for (uint32_t i = 0; i < 65536; i++)
    bad += b[i * 61u + 1] != (uint8_t)(i * 7u);
  for (uint32_t i = 0; i < 65536; i++)
    h[i * 37u + 1] = (uint16_t)(i * 13u);
  for (uint32_t i = 0; i < 65536; i++)
    bad += h[i * 37u + 1] != (uint16_t)(i * 13u);
  return bad;
}

/* Atomics on words spread through all four SDRAM banks: on the Spectre-MPU
 * they trap above the first 512 KiB. The host does the same sums plainly. */
static NOINLINE uint32_t atomics(void) {
  uint32_t sum = 0;
  for (uint32_t i = 0; i < 4096; i++) {
    uint32_t *p = words((i * 1021u * 4u) % (ARENA_BYTES - 4u) & ~3u);
    *p = i;
#ifdef HOST
    uint32_t old = *p;
    *p = old + 5u;
    sum += old;
    old = *p;
    *p = old ^ 0xffu;
    sum += old;
    *p = *p + 1u;
#else
    uint32_t old, fail;
    __asm__ volatile("amoadd.w %0, %2, (%1)" : "=&r"(old) : "r"(p), "r"(5u) : "memory");
    sum += old;
    __asm__ volatile("amoxor.w %0, %2, (%1)" : "=&r"(old) : "r"(p), "r"(0xffu) : "memory");
    sum += old;
    do {
      __asm__ volatile("lr.w %0, (%2)\n addi %0, %0, 1\n sc.w %1, %0, (%2)" : "=&r"(old), "=&r"(fail) : "r"(p) : "memory");
    } while (fail);
#endif
    sum += *p;
  }
  return sum;
}

#ifdef HOST
int main(void) {
  arena = malloc(ARENA_BYTES);
#else
void bench(void) {
  text("BENCH\n");
#endif
  { START(); uint32_t s = mix(2000000); STOP("mix", s); }
  { START(); uint32_t s = fib(27); STOP("calls", s); }
  { START(); uint32_t s = muldiv(300000); STOP("muldiv", s); }
  { START(); uint32_t s = parse(24); STOP("parse", s); }
  { START(); uint32_t s = sort(12); STOP("sort", s); }
  { START(); uint32_t s = hash(); STOP("hash", s); }
  { START(); uint32_t s = list(); STOP("list", s); }
  { START(); uint32_t s = copy(); STOP("copy", s); }
  { START(); uint32_t s = memory(); STOP("memory", s); }
  { START(); uint32_t s = atomics(); STOP("atomics", s); }
#ifdef HOST
  return 0;
#else
  text("DONE\n");
#endif
}
