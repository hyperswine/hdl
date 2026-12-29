/* Intent: check the Spectre-SPU UART's two queues on the whole system, with
 * the transmit pin looped back to the receive pin (tests/spectre-spu/
 * uart.sh). Ends by writing 0x5555 to the finisher, or the number of the
 * check that failed.
 *
 *  1  the state after reset
 *  2  5,000 bytes sent as fast as the queue takes them and read back while
 *     they arrive: none lost, none repeated, in order
 *  3  2,060 bytes sent and none read: the receiver keeps the first 2,049
 *     (the queue and the register at its front), says so in RXCOUNT, and
 *     reports the loss
 *  4  bytes written without looking at the queue, on a slower line: the
 *     loss is reported and what was accepted arrives in order
 *  5  the counts and flags once everything is drained */
#include <stdint.h>
#define REG(a) (*(volatile uint32_t *)(a))
#define TXDATA REG(0x10000000u)
#define STATUS REG(0x10000004u)
#define RXDATA REG(0x10000008u)
#define CTRL REG(0x1000000cu)
#define DIVIDER REG(0x10000010u)
#define RXCOUNT REG(0x10000014u)
#define TXROOM REG(0x10000018u)
#define EXIT REG(0x00100000u)
enum { ROOM = 1, WAITING = 2, LOST = 4, SENT = 256, SPILLED = 512, FLAGS = 0x307, NONE = 0x80000000u };

__asm__(".section .text.entry,\"ax\"\n.globl _start\n_start:\n"
        "  li sp, 0x80100000\n  la t0, trapped\n  csrw mtvec, t0\n  call test\n1: j 1b\n"
        /* A trap ends the test with 0x1000 + mcause. */
        ".balign 4\ntrapped:\n  csrr t0, mcause\n  li t1, 0x1000\n  add t0, t0, t1\n  li t1, 0x100000\n  sw t0, 0(t1)\n2: j 2b\n.text\n");
static uint8_t pattern(uint32_t i) { return (uint8_t)(i * 37u + (i >> 8) + 5u); }
static void fail(uint32_t n) {
  EXIT = n;
  for (;;) {
  }
}
void test(void) {
  DIVIDER = 16;
  CTRL = 4; /* a 0x03 in the pattern is data here, not a restart */
  if ((STATUS & FLAGS) != (ROOM | SENT) || RXCOUNT != 0 || TXROOM != 2048 || !(RXDATA & NONE) || (TXDATA & NONE))
    fail(1);
  uint32_t got = 0;
  for (uint32_t i = 0; i < 5000; i++) {
    while (TXDATA & NONE) {
      uint32_t r = RXDATA;
      if (!(r & NONE) && (uint8_t)r != pattern(got++))
        fail(0x200 + 1);
    }
    TXDATA = pattern(i);
    uint32_t r = RXDATA;
    if (!(r & NONE) && (uint8_t)r != pattern(got++))
      fail(0x200 + 2);
  }
  while (got < 5000) {
    uint32_t r = RXDATA;
    if (!(r & NONE) && (uint8_t)r != pattern(got++))
      fail(0x200 + 3);
  }
  while (!(STATUS & SENT)) {
  }
  if ((STATUS & FLAGS) != (ROOM | SENT) || RXCOUNT != 0)
    fail(0x200 + 4);

  for (uint32_t i = 0; i < 2060; i++) {
    while (!(STATUS & ROOM)) {
    }
    TXDATA = pattern(i + 9);
  }
  while (!(STATUS & SENT)) {
  }
  for (volatile uint32_t i = 0; i < 400; i++) {
  } /* the last stop bit */
  if (RXCOUNT != 2049 || (STATUS & FLAGS) != (ROOM | WAITING | LOST | SENT))
    fail(3);
  for (uint32_t i = 0; i < 2049; i++) {
    uint32_t r;
    do
      r = RXDATA;
    while (r & NONE);
    if ((uint8_t)r != pattern(i + 9))
      fail(0x300 + 1);
  }
  if (!(RXDATA & NONE) || RXCOUNT != 0)
    fail(0x300 + 2);
  STATUS = LOST;
  if ((STATUS & FLAGS) != (ROOM | SENT))
    fail(0x300 + 3);

  /* Written blind: the queue fills, then bytes are refused. TXROOM before
   * each write says whether this one is taken. The line is slowed to 640
   * clocks a byte, so that few bytes leave while the queue fills and the
   * receiver, which nobody reads meanwhile, cannot overflow. */
  DIVIDER = 64;
  uint32_t taken = 0;
  uint8_t sent[4096];
  for (uint32_t i = 0; i < 4000 && !(STATUS & SPILLED); i++) {
    uint32_t room = TXROOM;
    TXDATA = pattern(i + 77);
    /* A byte may leave between the two accesses, so room 0 can still be
     * taken: the flag decides. */
    if (room || !(STATUS & SPILLED))
      sent[taken++] = pattern(i + 77);
  }
  if (!(STATUS & SPILLED) || taken < 2048 || taken > 2048 + 400)
    fail(4);
  STATUS = SPILLED;
  if (STATUS & SPILLED)
    fail(0x400 + 1);
  for (uint32_t i = 0; i < taken; i++) {
    uint32_t r;
    do
      r = RXDATA;
    while (r & NONE);
    if ((uint8_t)r != sent[i])
      fail(0x400 + 2);
  }
  while (!(STATUS & SENT)) {
  }
  for (volatile uint32_t i = 0; i < 400; i++) {
  }
  if ((STATUS & FLAGS) != (ROOM | SENT) || RXCOUNT != 0 || TXROOM != 2048 || !(RXDATA & NONE))
    fail(5);

  /* A rate change behind queued bytes: they leave at the old rate, the
   * queue reports no room until they have, and what follows uses the new
   * rate. A program that prints, waits for room and changes the rate needs
   * this (the Spectre-MPU's RAM loader). */
  for (uint32_t i = 0; i < 8; i++)
    TXDATA = pattern(i + 500);
  DIVIDER = 32;
  if ((STATUS & ROOM) || TXROOM != 0 || !(TXDATA & NONE) || DIVIDER != 32)
    fail(6);
  while (!(STATUS & ROOM)) {
  }
  if (TXROOM != 2048 || (STATUS & SPILLED))
    fail(0x600 + 1);
  for (uint32_t i = 8; i < 16; i++)
    TXDATA = pattern(i + 500);
  for (uint32_t i = 0; i < 16; i++) {
    uint32_t r;
    do
      r = RXDATA;
    while (r & NONE);
    if ((uint8_t)r != pattern(i + 500))
      fail(0x600 + 2);
  }
  EXIT = 0x5555;
  for (;;) {
  }
}
