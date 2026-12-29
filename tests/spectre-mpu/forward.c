/* Fast RAM only. Keep the final three instructions at the same addresses
 * as the tail of compact_mix in the board diagnostic. Branch forward so
 * an incorrect taken decision produces a visible value instead of a hang. */
#include <stdint.h>
#define REG(a) (*(volatile uint32_t *)(a))

__asm__(".section .text.entry,\"ax\"\n.globl _start\n_start:\n"
        "  li sp, 0x20004000\n  call diag\n  jr zero\n.text\n");

uint32_t probe(uint32_t seed, uint32_t rounds);
__asm__(".option push\n.option rvc\n.text\n.balign 4\nprobe:\n"
        "  c.addi16sp sp,-16\n  c.li a2,0\n  c.addi4spn a5,sp,8\n"
        "  .rept 25\n  c.nop\n  .endr\n"
#if defined(SPACED)
        "  c.mv a2,a0\n  c.nop\n"
#elif defined(XOR_FIRST)
        "  c.nop\n  c.xor a2,a0\n"
#else
        "  c.nop\n  c.mv a2,a0\n"
#endif
        "  c.addi a1,-1\n"
#if defined(READ_BACK)
        "  c.nop\n"
#else
        "  c.bnez a1,1f\n"
#endif
        "  c.mv a0,a1\n"
        "1: c.addi16sp sp,16\n  c.jr ra\n.option pop\n");

static void put(char c) {
  while (!(REG(0x10000004u) & 1u)) {}
  REG(0x10000000u) = (uint32_t)c;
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
void diag(void) {
  for (unsigned n = 1; n <= 200000; n = n == 65536 ? 200000 : n * 16) {
    text("start");
    number(n);
    put('\n');
    unsigned v = probe(0x2545f491u, n);
    text("sum");
    number(v);
    put('\n');
  }
  text("DONE\n");
}
