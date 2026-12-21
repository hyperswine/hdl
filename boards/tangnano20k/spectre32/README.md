# Spectre-32

Spectre-32 is the [RV32IMAC core](../../../components/rv32imac/core.fpr) made into a complete
computer on the Sipeed Tang Nano 20K: machine-mode traps and interrupts, a timer,
an interrupt controller, the serial port, the microSD slot, the LEDs, eleven
header pins with PWM, and the I2S amplifier. A boot ROM loads programs over USB
serial or from the card.

Its device registers and its upload protocol follow the Simple-Risc Spectre
boards, so software for those needs the clock rate changed and little else.

It is slower than Spectre-84. The core runs one instruction at a time at 54 MHz
with no cache: about 5 clocks for an instruction fetched from fast RAM and 11 or
more from SDRAM. In exchange, each instruction takes a known number of clocks.

## Build and run

```sh
sh boards/tangnano20k/spectre32/build.sh sim     # board model, self-test, loader checks
sh boards/tangnano20k/spectre32/build.sh         # build/spectre32/spectre32.fs
openFPGALoader -b tangnano20k build/spectre32/spectre32.fs    # volatile; a power cycle undoes it
sh tests/spectre32/board.sh path/to/spectre-uart /dev/cu.usbserial-...   # self-test on the board
python3 tests/spectre32/upstream.py path/to/riscv-tests build/spectre32  # after "sim"
```

`tests/spectre32/hello.c` and `selftest.c` show how to write a program, and
`spectre32.h` names the registers. A program is linked at `0x80000000` and starts
with every register zero, interrupts off and `mtvec` 0.

## Memory map

| Address | Size | Use |
| --- | --- | --- |
| `0x00000000` | 8 KiB | boot ROM, read only |
| `0x00100000` | | finisher and boot cause |
| `0x02000000` | 64 KiB | software interrupt and timer (CLINT layout) |
| `0x0c000000` | 16 MiB | interrupt controller (PLIC layout, one context) |
| `0x10000000` | 4 KiB | serial port |
| `0x10001000` | 4 KiB | SPI for the microSD slot |
| `0x10002000` | 4 KiB | LEDs, button, header pins, PWM, RGB LED |
| `0x10003000` | 4 KiB | I2S sound |
| `0x20000000` | 64 KiB | fast RAM |
| `0x80000000` | 8 MiB | SDRAM |

Device registers are 32 bits wide: a narrower access, a store to a read-only
register, an unused offset and an unmapped address all raise an access fault.
Code runs from the ROM, fast RAM and SDRAM only.

The header comment of each module describes its registers:
[supervisor](supervisor.fpr), [plic](plic.fpr), [serial](serial.fpr), [spi](spi.fpr),
[pins](pins.fpr), [sound](sound.fpr). [fabric.fpr](fabric.fpr) gives the length of every
bus transaction.

## Machine mode

The hart has M mode only. [machine.fpr](../../../components/rv32imac/machine.fpr) holds
`mstatus`, `misa`, `mie`, `mtvec`, `mscratch`, `mepc`, `mcause`, `mtval`, `mip`,
writable `mcycle` and `minstret`, and the identity registers. `mtvec` is direct mode
only. `WFI` waits for an enabled interrupt. `FENCE.I` does nothing, because there is
no instruction cache.

There is no U or S mode, physical memory protection, debug module or misaligned
access support; a misaligned load or store traps.

`mtime` counts processor clocks.

| Interrupt | Source |
| --- | --- |
| `mcause` 3, 7 | software, timer |
| `mcause` 11, number 10 | serial port |
| `mcause` 11, number 11 | header pin or S2 changed |
| `mcause` 11, number 12 | sound queue low |

## Starting and stopping

S1 restarts the board. After power-on or S1, the ROM starts the image on the card if
there is one; hold S2 to prevent that. Otherwise it waits for an upload. A received
Ctrl-C restarts into the ROM unless the program has set `CTRL` bit 2 of the serial
port. Writing `0x5555` to the finisher, or trapping with `mtvec` 0, also returns to the
ROM, which then prints `DONE`.

The serial port starts at 868 clocks a bit, about 62,212 baud, as on the other Spectre
boards.

A card image starts at block 143360: one block holding `SBT1`, the byte count (a
multiple of four, at most 2 MiB) and its CRC-32, then the image. This is past the slots
of Spectre-54 and Spectre-84. Only SDHC and SDXC cards are supported.

## Pins

[pins.cst](pins.cst) lists them. The header lines are bits 0 to 10 of `IN`, `OUT` and
`ENABLE`:

| Bit | 0 | 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 | 9 | 10 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| FPGA pin | 42 | 41 | 48 | 77 | 27 | 28 | 25 | 26 | 29 | 30 | 31 |

They are 3.3 V, start as inputs with a pull-down, and share their traces with the RGB
LCD connector, so use one or the other.

## Not connected

HDMI, the RGB LCD connector, and the SPI flash that holds the bitstream.
