/* Spectre-32 registers. README.md describes each one. */
#ifndef SPECTRE32_H
#define SPECTRE32_H
#include <stdint.h>
#define REG(address) (*(volatile uint32_t *)(address))

#define FINISHER REG(0x00100000u)
#define BOOT_CAUSE REG(0x00100004u) /* a read clears it */
enum { BOOT_NONE, BOOT_POWER_ON, BOOT_BREAK, BOOT_EXIT };

#define MSIP REG(0x02000000u)
#define MTIMECMP_LO REG(0x02004000u)
#define MTIMECMP_HI REG(0x02004004u)
#define MTIME_LO REG(0x0200bff8u)
#define MTIME_HI REG(0x0200bffcu)

#define PLIC_PRIORITY(irq) REG(0x0c000000u + 4u * (irq))
#define PLIC_PENDING REG(0x0c001000u)
#define PLIC_ENABLE REG(0x0c002000u)
#define PLIC_THRESHOLD REG(0x0c200000u)
#define PLIC_CLAIM REG(0x0c200004u)
enum { IRQ_UART = 10, IRQ_PINS = 11, IRQ_SOUND = 12 };

#define UART_TX REG(0x10000000u)
#define UART_STATUS REG(0x10000004u) /* 1 can send, 2 byte waiting, 4 byte lost */
#define UART_RX REG(0x10000008u)
#define UART_CTRL REG(0x1000000cu) /* 1 receive irq, 2 transmit irq, 4 raw Ctrl-C */
#define UART_DIVIDER REG(0x10000010u)

#define SPI_DATA REG(0x10001000u)
#define SPI_STATUS REG(0x10001004u)
#define SPI_CTRL REG(0x10001008u)
#define SPI_ID REG(0x1000100cu)
#define SPI_DATA4 REG(0x10001014u)

#define PIN_LED REG(0x10002000u)
#define PIN_BUTTON REG(0x10002004u)
#define PIN_IN REG(0x10002008u)
#define PIN_OUT REG(0x1000200cu)
#define PIN_ENABLE REG(0x10002010u)
#define PWM_PINS REG(0x10002014u)
#define PWM_PERIOD REG(0x10002018u)
#define PWM0_WIDTH REG(0x1000201cu)
#define PWM1_WIDTH REG(0x10002020u)
#define PIN_RGB REG(0x10002024u)
#define PIN_CHANGE_MASK REG(0x10002028u)
#define PIN_CHANGED REG(0x1000202cu)
#define PIN_ID REG(0x10002030u)

#define SOUND_SAMPLE REG(0x10003000u)
#define SOUND_STATUS REG(0x10003004u)
#define SOUND_CTRL REG(0x10003008u)
#define SOUND_ID REG(0x1000300cu)

#define FAST_RAM ((volatile uint32_t *)0x20000000u)
#define FAST_BYTES 0x10000u
#define SDRAM ((volatile uint32_t *)0x80000000u)
#define SDRAM_BYTES 0x800000u
#endif
