/* Spectre-32 self-test: machine mode and every device, the same image in simulation
 * and on the board. Prints one line per group and SELFTEST PASS or FAIL.
 *
 * Header pins are tested by reading back what the board itself drives, so nothing
 * may be connected to them. The card is only read. After "ECHO" the host sends a
 * line ending in '.', which comes back through the receive interrupt.
 */
#include "../../boards/tangnano20k/spectre32/spectre32.h"

#define READ(csr) ({ uint32_t v_; __asm__ volatile("csrr %0, " #csr : "=r"(v_)); v_; })
#define WRITE(csr, v) __asm__ volatile("csrw " #csr ", %0" :: "r"((uint32_t)(v)) : "memory")
#define SET(csr, v) __asm__ volatile("csrs " #csr ", %0" :: "r"((uint32_t)(v)) : "memory")
#define CLEAR(csr, v) __asm__ volatile("csrc " #csr ", %0" :: "r"((uint32_t)(v)) : "memory")
enum { SOFTWARE = 0x80000003u, TIMER = 0x80000007u, EXTERNAL = 0x8000000bu };

static void put(char c) { while (!(UART_STATUS & 1u)) {} UART_TX = (uint8_t)c; }
static void say(const char *s) { while (*s) put(*s++); }
static void hex(uint32_t v) { for (int i = 28; i >= 0; i -= 4) put("0123456789abcdef"[v >> i & 15u]); }

static unsigned failures, group;
static void check_at(int ok, unsigned line) {
  if (ok) return;
  failures++; group++;
  say(" line "); hex(line);
}
#define check(x) check_at(!!(x), __LINE__)
static void done(const char *name) { say(group ? " FAIL " : "ok "); say(name); put('\n'); group = 0; }

/* ---- traps ------------------------------------------------------------------ */
static volatile uint32_t stamp, count, cause, value, epc, causes[8], resume, claims[4], claimed;
static volatile uint8_t ring[64];
static volatile uint32_t ringHead;
static void later(uint64_t when) { MTIMECMP_LO = ~0u; MTIMECMP_HI = (uint32_t)(when >> 32); MTIMECMP_LO = (uint32_t)when; }
static uint64_t now(void) { uint32_t h, l; do { h = MTIME_HI; l = MTIME_LO; } while (h != MTIME_HI); return (uint64_t)h << 32 | l; }

__attribute__((interrupt("machine"), aligned(4))) static void trap(void) {
  stamp = MTIME_LO; cause = READ(mcause); value = READ(mtval); epc = READ(mepc);
  if (count < 8) causes[count] = cause;
  count++;
  if (cause == SOFTWARE) MSIP = 0;
  else if (cause == TIMER) later(~0ull);
  else if (cause == EXTERNAL) {
    uint32_t irq = PLIC_CLAIM;
    if (claimed < 4) claims[claimed++] = irq;
    if (irq == IRQ_UART) while (UART_STATUS & 2u) ring[ringHead++ & 63u] = (uint8_t)UART_RX;
    if (irq == IRQ_PINS) PIN_CHANGED = ~0u;
    if (irq == IRQ_SOUND) SOUND_CTRL = 1u << 8 | 1u;
    PLIC_CLAIM = irq;
  } else WRITE(mepc, resume);
}
/* Run one instruction that must trap with this cause and value; the handler resumes
 * after it. */
#define TRAPPED(text, c, v, ...) do { \
    count = 0; \
    __asm__ volatile("la t0, 1f\n sw t0, %0\n la t0, 2f\n sw t0, %1\n .balign 4\n 2: " text "\n .balign 4\n 1:" \
                     : "=m"(resume), "=m"(here) : __VA_ARGS__ : "t0", "t1", "a0", "memory"); \
    check(count == 1 && cause == (c) && value == (uint32_t)(v)); \
  } while (0)
static volatile uint32_t here;

static void traps(void) {
  uint32_t bad = 0x40000000u, odd = 0x80000101u, rom = 0;
  check(READ(misa) == 0x40001105u && READ(mhartid) == 0 && READ(mvendorid) == 0);
  WRITE(mscratch, 0x12345678u);
  SET(mscratch, 0x0f000000u); CLEAR(mscratch, 0x78u);
  check(READ(mscratch) == 0x1f345600u);
  uint32_t old; __asm__ volatile("csrrwi %0, mscratch, 21" : "=r"(old));
  check(old == 0x1f345600u && READ(mscratch) == 21);
  WRITE(mepc, 0xffffffffu); check(READ(mepc) == 0xfffffffeu);
  WRITE(mtvec, 0x80000003u); check(READ(mtvec) == 0x80000000u);
  WRITE(mtvec, (uintptr_t)trap);
  WRITE(mie, ~0u); check(READ(mie) == 0x888u); WRITE(mie, 0);
  WRITE(mstatus, ~0u); check(READ(mstatus) == 0x1888u); WRITE(mstatus, 0); check(READ(mstatus) == 0x1800u);
  TRAPPED("ecall", 11, 0, "r"(bad));
  check(epc == here);
  TRAPPED(".option push\n .option norvc\n ebreak\n .option pop", 3, here, "r"(bad));
  TRAPPED(".word 0xffffffff", 2, 0xffffffffu, "r"(bad));
  TRAPPED(".half 0\n c.nop", 2, 0, "r"(bad));
  TRAPPED("csrw mhartid, zero", 2, 0xf1401073u, "r"(bad));
  TRAPPED("csrr a0, 0x7c0", 2, 0x7c002573u, "r"(bad));
  TRAPPED("lw a0, 0(%2)", 5, bad, "r"(bad));
  TRAPPED("sw a0, 4(%2)", 7, bad + 4, "r"(bad));
  TRAPPED("lw a0, 0(%2)", 4, odd, "r"(odd));
  TRAPPED("sh a0, 0(%2)", 6, odd, "r"(odd));
  TRAPPED("sw zero, 0(%2)", 7, rom, "r"(rom));
  TRAPPED("jr %2", 1, bad, "r"(bad));
  TRAPPED("jr %2", 1, 0x10000000u, "r"(0x10000000u)); /* devices are not executable */
  TRAPPED("sb zero, 0(%2)", 7, (uintptr_t)&MTIMECMP_LO, "r"(&MTIMECMP_LO));
  TRAPPED("lw a0, 0(%2)", 5, 0x10000020u, "r"(0x10000020u));
  done("traps");
}

static void counters(void) {
  WRITE(mcycleh, 7); WRITE(mcycle, 0xfffffff0u);
  for (int i = 0; i < 8; i++) __asm__ volatile("nop");
  check(READ(mcycleh) == 8 && READ(mcycle) < 2000 && READ(cycleh) == 8);
  uint32_t a, b;
  __asm__ volatile("csrr %0, minstret\n nop\n nop\n csrr %1, minstret" : "=r"(a), "=r"(b));
  check(b - a == 3);
  __asm__ volatile("csrw minstret, %1\n csrr %0, minstret" : "=r"(a) : "r"(1000));
  check(a == 1000);
  WRITE(minstreth, 0);
  uint64_t t = now();
  uint32_t c = READ(mcycle);
  for (volatile int i = 0; i < 50; i++) {}
  uint32_t dt = (uint32_t)(now() - t), dc = READ(mcycle) - c;
  check(dt > 1000 && dt - dc + 400 < 800);
  done("counters");
}

static void interrupts(void) {
  uint64_t t = now();
  count = 0;
  WRITE(mie, 0x80); later(t + 3000); SET(mstatus, 8);
  while (count == 0 && now() < t + 100000) {}
  CLEAR(mstatus, 8);
  check(count == 1 && causes[0] == TIMER && now() - t >= 3000 && now() - t < 5000);
  /* WFI with interrupts off waits and then continues without a trap. */
  count = 0; t = now(); later(t + 3000);
  __asm__ volatile("wfi");
  check(count == 0 && now() - t >= 3000 && now() - t < 4000 && READ(mip) == 0x80);
  /* Both pending: software first, then the timer. */
  WRITE(mie, 0x88); MSIP = 1;
  check(READ(mip) == 0x88 && MSIP == 1);
  SET(mstatus, 8); __asm__ volatile("nop"); CLEAR(mstatus, 8);
  check(count == 2 && causes[0] == SOFTWARE && causes[1] == TIMER && READ(mip) == 0);
  /* Enabling by csrs takes a pending interrupt before the next instruction. */
  count = 0; MSIP = 1; SET(mie, 8);
  uint32_t seen;
  __asm__ volatile("csrsi mstatus, 8\n lw %0, %1" : "=r"(seen) : "m"(count));
  CLEAR(mstatus, 8);
  check(seen == 1);
  /* Many interrupts land on arbitrary instructions and must not disturb them. */
  WRITE(mie, 0x80);
  uint32_t sum = 0, fired = 0, x = 1;
  for (uint32_t i = 0; i < 200; i++) {
    count = 0; later(now() + 60 + i); SET(mstatus, 8);
    for (int k = 0; k < 12; k++) { x = x * 1103515245u + 12345u; sum += x / ((x >> 28) + 1u); }
    CLEAR(mstatus, 8); fired += count; later(~0ull);
  }
  uint32_t want = 0; x = 1;
  for (int k = 0; k < 2400; k++) { x = x * 1103515245u + 12345u; want += x / ((x >> 28) + 1u); }
  check(sum == want && fired == 200);
  done("interrupts");
}

static void memory(void) {
  volatile uint32_t *f = FAST_RAM;
  uint32_t words = FAST_BYTES / 4, x = 1;
  for (uint32_t i = 0; i < words; i++) { x = x * 69069u + 1u; f[i] = x; }
  x = 1; uint32_t bad = 0;
  for (uint32_t i = 0; i < words; i++) { x = x * 69069u + 1u; bad += f[i] != x; }
  check(bad == 0);
  volatile uint8_t *b = (volatile uint8_t *)f;
  f[3] = 0x11223344; b[13] = 0xaa; check(f[3] == 0x1122aa44);
  ((volatile uint16_t *)f)[7] = 0xbeef; check(f[3] == 0xbeefaa44);
  uint32_t old; __asm__ volatile("amoadd.w %0, %2, (%1)" : "=r"(old) : "r"(f + 3), "r"(1) : "memory");
  check(old == 0xbeefaa44 && f[3] == 0xbeefaa45);
  /* Code runs from it: addi a0, a0, 5; ret, at one fetch of two clocks each. */
  f[16] = 0x00550513; f[17] = 0x00008067; __asm__ volatile("fence.i");
  check(((int (*)(int))(f + 16))(37) == 42);
  /* Far corners of the SDRAM. */
  SDRAM[SDRAM_BYTES / 4 - 1] = 0xcafef00d; SDRAM[0x100000] = 0x5a5aa5a5;
  check(SDRAM[SDRAM_BYTES / 4 - 1] == 0xcafef00d && SDRAM[0x100000] == 0x5a5aa5a5);
  done("memory");
}

static void pins(void) {
  check(PIN_ID == 0x50494e31);
  PIN_LED = 0x15; check(PIN_LED == 0x15);
  /* Every pin idles low through its pull-down unless something outside drives it. */
  PIN_ENABLE = 0;
  for (volatile int k = 0; k < 2000; k++) {}
  if (PIN_IN) { check(0); say(" header pins high: "); hex(PIN_IN); say("; not driven"); done("pins"); return; }
  for (uint32_t i = 0; i < 11; i++) {
    PIN_OUT = 1u << i; PIN_ENABLE = 0x7ff;
    for (volatile int k = 0; k < 20; k++) {}
    check(PIN_IN == 1u << i);
  }
  /* Channel 0 on pin 2 and channel 1 on pin 5: 25% and 60% of 1000 clocks. */
  PIN_OUT = 0; PWM_PERIOD = 999; PWM0_WIDTH = 250; PWM1_WIDTH = 600; PWM_PINS = 1u << 2 | 1u << (16 + 5);
  for (volatile int k = 0; k < 100; k++) {}
  uint32_t a = 0, b = 0, other = 0;
  for (int i = 0; i < 4000; i++) { uint32_t v = PIN_IN; a += v >> 2 & 1; b += v >> 5 & 1; other |= v & ~0x24u; }
  check(a > 900 && a < 1100 && b > 2250 && b < 2550 && other == 0);
  PWM_PINS = 0;
  /* A pin change interrupts through the controller. */
  claimed = 0; count = 0;
  PIN_CHANGED = ~0u; PIN_CHANGE_MASK = 1u << 7;
  PLIC_PRIORITY(IRQ_PINS) = 2; PLIC_ENABLE = 1u << IRQ_PINS; PLIC_THRESHOLD = 2;
  WRITE(mie, 0x800); SET(mstatus, 8);
  PIN_OUT = 1u << 7;
  for (volatile int k = 0; k < 20; k++) {}
  check(count == 0 && PLIC_PENDING == 1u << IRQ_PINS); /* held back by the threshold */
  PLIC_THRESHOLD = 1;
  for (volatile int k = 0; k < 20; k++) {}
  CLEAR(mstatus, 8);
  check(count == 1 && causes[0] == EXTERNAL && claims[0] == IRQ_PINS && PLIC_CLAIM == 0 && PIN_CHANGED == 0);
  PIN_CHANGE_MASK = 0; PIN_ENABLE = 0; PLIC_ENABLE = 0;
  PIN_RGB = 0x102040; check(PIN_RGB == 1);
  uint64_t t = now();
  while (PIN_RGB & 1u) {}
  t = now() - t;
  check(t > 88 * 60 && t < 88 * 80);
  done("pins");
}

static void sound(void) {
  check(SOUND_ID == 0x49325331);
  claimed = 0; count = 0;
  for (uint32_t i = 0; i < 64; i++) SOUND_SAMPLE = (0x8001u + i) << 16 | (0x1234u + i);
  check((SOUND_STATUS & 0x3ffu) == 63); /* the player already holds one */
  PLIC_PRIORITY(IRQ_SOUND) = 1; PLIC_THRESHOLD = 0; PLIC_ENABLE = 1u << IRQ_SOUND;
  WRITE(mie, 0x800);
  SOUND_CTRL = 8u << 16 | 1u << 8 | 1u; /* 422 kHz frames, interrupt below 8 */
  SET(mstatus, 8);
  uint64_t t = now();
  while (count == 0 && now() < t + 100000) {}
  CLEAR(mstatus, 8);
  uint32_t took = stamp - (uint32_t)t; /* 55 frames after the first, and the handler's entry */
  check(count == 1 && claims[0] == IRQ_SOUND && took > 55 * 128 - 300 && took < 55 * 128 + 900);
  t = now(); while (!(SOUND_STATUS & 1u << 17) && now() < t + 1000000) {}
  check((SOUND_STATUS & 1u << 17) && (SOUND_STATUS & 0x3ffu) == 0);
  SOUND_CTRL = 17u << 8; SOUND_STATUS = 1u << 17;
  check(!(SOUND_STATUS & 1u << 17));
  for (uint32_t i = 0; i < 600; i++) SOUND_SAMPLE = 0;
  check((SOUND_STATUS & 0x103ffu) == 0x10200u);
  PLIC_ENABLE = 0;
  done("sound");
}

/* ---- card, read only -------------------------------------------------------- */
static uint32_t spi(uint32_t b) { SPI_DATA = b; while (SPI_STATUS & 1u) {} return SPI_DATA; }
static uint32_t command(uint32_t n, uint32_t arg, uint32_t crc) {
  spi(255); spi(64 + n);
  for (int i = 24; i >= 0; i -= 8) spi(arg >> i & 255u);
  spi(crc);
  for (int i = 0; i < 16; i++) { uint32_t r = spi(255); if (r < 128) return r; }
  return 255;
}
static uint32_t sum, word0, word127;
static int block(uint32_t command_, uint32_t arg, uint32_t words, uint32_t divider, int wide) {
  uint32_t token = 255;
  SPI_CTRL = divider << 8 | 1u;
  if (command(command_, arg, 1) != 0) return 0;
  for (uint32_t i = 0; i < 100000 && token == 255; i++) token = spi(255);
  if (token != 254) return 0;
  sum = 0;
  for (uint32_t i = 0; i < words; i++) {
    uint32_t w = 0;
    if (wide) { SPI_DATA4 = ~0u; while (SPI_STATUS & 1u) {} w = SPI_DATA4; }
    else for (int k = 0; k < 4; k++) w |= spi(255) << 8 * k;
    if (i == 0) word0 = w;
    word127 = w;
    sum = (sum << 5 | sum >> 27) ^ w;
  }
  spi(255); spi(255); SPI_CTRL = divider << 8; spi(255);
  return 1;
}
static void card(void) {
  uint32_t r = 255, v = 0;
  check(SPI_ID == 0x53445031);
  SPI_CTRL = 255u << 8;
  for (int i = 0; i < 10; i++) spi(255);
  SPI_CTRL = 255u << 8 | 1u;
  for (int i = 0; i < 10 && r != 1; i++) r = command(0, 0, 0x95);
  if (r != 1) { say("no card; skipped\n"); return; }
  check(command(8, 0x1aa, 0x87) == 1);
  for (int i = 0; i < 4; i++) v = v << 8 | spi(255);
  check((v & 0xfff) == 0x1aa);
  for (int i = 0; i < 5000; i++) { command(55, 0, 1); r = command(41, 1u << 30, 1); if (r != 1) break; }
  check(r == 0 && command(58, 0, 1) == 0);
  for (int i = 0; i < 4; i++) v = v << 8 | spi(255);
  check(v >> 30 == 3);
  check(block(10, 0, 4, 15, 0)); say("card id "); hex(word0); put(' ');
  /* The same block by bytes and by words, slow and fast, gives the same data. */
  check(block(17, 0, 128, 15, 0)); uint32_t want = sum; check(word127 >> 16 == 0xaa55);
  static const uint8_t dividers[] = {15, 7, 3, 2};
  for (unsigned i = 0; i < sizeof dividers; i++) for (int n = 0; n < 4; n++) check(block(17, 0, 128, dividers[i], 1) && sum == want);
  uint64_t t = now();
  for (uint32_t i = 0; i < 8; i++) check(block(17, 8192 * (i & 1u), 128, 3, 1));
  say("4 KiB in "); hex((uint32_t)(now() - t)); say(" clocks ");
  done("card");
}

static void serial(void) {
  claimed = 0; count = 0; ringHead = 0;
  PLIC_PRIORITY(IRQ_UART) = 1; PLIC_THRESHOLD = 0; PLIC_ENABLE = 1u << IRQ_UART; UART_CTRL = 1;
  WRITE(mie, 0x800);
  say("ECHO\n");
  SET(mstatus, 8);
  uint64_t t = now();
  while (now() < t + 270000000ull) {
    CLEAR(mstatus, 8);
    if (ringHead && ring[(ringHead - 1) & 63] == '.') break;
    later(now() + 1000000); SET(mie, 0x80); /* a silent host must not hang the test */
    __asm__ volatile("wfi");
    SET(mstatus, 8);
  }
  CLEAR(mstatus, 8);
  UART_CTRL = 0; PLIC_ENABLE = 0;
  check(ringHead && ring[(ringHead - 1) & 63] == '.' && claims[0] == IRQ_UART);
  for (uint32_t i = 0; i < ringHead && i < 64; i++) put((char)ring[i]);
  put('\n');
  /* The queue holds sixteen bytes and reports the seventeenth as lost; the host
   * sends twenty after "BURST", then the program reads them late. */
  say("BURST\n");
  t = now(); while (now() < t + 4u * 1000000u) {}
  uint32_t n = 0, s = UART_STATUS;
  while (UART_STATUS & 2u) { (void)UART_RX; n++; }
  check(n == 16 && (s & 4u)); UART_STATUS = 4; check(!(UART_STATUS & 4u));
  done("serial");
}

int main(void) {
  say("Spectre-32 self-test\n");
  traps(); counters(); interrupts(); memory(); pins(); sound(); card(); serial();
  say(failures ? "SELFTEST FAIL\n" : "SELFTEST PASS\n");
  while (!(UART_STATUS & 1u)) {}
  return failures != 0;
}
