# Tang Nano 20K Spectre-SPU

A server processing unit: the Spectre-MPU's best processor and memory system
with nothing else on the chip. No graphics engine, no scanout, no HDMI. Its
only link to a host is the UART, which is built to carry what a network card
would.

State on 30 December 2026: the hardware runs on the board at 54 MHz and has
passed all ten bare-metal benchmark kernels. A QOS server running from
SDRAM returned HTTP 200 after its host relay restarted while the server
still held the first client's descriptor. The tested Gowin placement was
option 2, with a reported core limit of 54.02 MHz.

## What it is made of

| Part | Source | Notes |
|---|---|---|
| Processor | `components/staged-rv32imac`, two cache ports, lean counters (`core.fpr`) | RV32IMAC, machine mode. Stages F1 F2 D R X M1 M2 W, 64 learnt jumps, 16-entry return stack |
| Cache | `../spectre-mpu/cache.fpr`, option `two-keep-hit-ports` or `wide`, sixth argument `headless` | Two ways of 8 KiB (or 16 KiB), 32-byte lines, stores kept in the line and written back |
| SDRAM | `components/tangnano20k/sdram.fpr` | 8 MiB, all four banks cached. Atomics work anywhere in it |
| Fast RAM | 16 KiB at 0x20000000 | eight block RAMs |
| UART | `serial.fpr` | 2,048-byte queue each way, one block RAM each |
| SD, timer, interrupts | `../spectre32` (`spi`, `supervisor`, `plic`) | unchanged |

Address map (`soc.fpr`): the Spectre-MPU's without the three graphics pages.
The boot ROM is the Spectre-MPU's UART ROM, unchanged.

What leaving the graphics out changes for software:

- The top 2 MiB of SDRAM is ordinary cached memory. On the Spectre-MPU most
  of it bypasses the cache because the engines write it.
- LR/SC and the AMOs work in all of fast RAM and SDRAM. On the Spectre-MPU
  they trap above the first 512 KiB.
- An instruction of the scene extension traps: nothing answers it.

## The UART

Registers of the Spectre-MPU's UART keep their place and meaning. The low
byte of STATUS is exactly its three bits, because its boot ROM compares that
byte whole. Added: a full flag in bit 31 of a TXDATA read, an empty flag in
bit 31 of an RXDATA read (so one access both tests and moves a byte),
STATUS bits 8 (everything sent) and 9 (a written byte was lost), CTRL bit 3,
RXCOUNT at 0x14 and TXROOM at 0x18. The header of `serial.fpr` has the list.

A write to DIVIDER takes effect once every queued byte has left, and the
UART reports no room until then: bytes written before a change of rate go
out at the rate they were written for. (QOS's loader prints a line and then
changes the rate; with a 2,048-byte queue the line would otherwise go out
at the new one.)

## Build

```sh
export FPRISC_PIN_DIR=...           # as for the Spectre-MPU firmware
export OSS_CAD_SUITE=...
PNR_FLOW=gowin sh boards/tangnano20k/spectre-spu/build.sh        # build/spectre-spu/build/spu.fs
sh boards/tangnano20k/spectre-spu/build.sh torture               # random programs, traces
sh boards/tangnano20k/spectre-spu/build.sh uart                  # UART queues, looped back
```

`SPECTRE_BUILD` names the output folder, `SPECTRE_CACHE=wide` the larger
cache, `SPECTRE_MHZ` the clock. Do not edit `build.sh` while a build runs:
the shell reads the script as it goes.

## Checks

- **Random programs.** `build.sh torture` runs the Spectre-MPU's six
  programs (`predict`, `device`, `learnt`, seeds 1 to 3). Compared with the
  multicycle core on the Spectre-MPU by `tools/spectre-mpu/trace_compare.py`:
  EQUAL on all six. The three random seeds take 52,933 to 54,106 clocks here
  against 88,211 to 89,452 there.
- **UART.** `build.sh uart` runs `tests/spectre-spu/uart.c` with the output
  looped back: 5,000 bytes in order with none lost, the receive overflow
  (2,049 kept, loss reported), the transmit overflow (loss reported, what
  was accepted arrives in order), counts and flags after draining. Passes.
- **Board.** `tools/spectre-spu/bench.py SERIAL --mhz 54 --sram spu.fs`
  uploads `firmware/bench.c` through the UART ROM. Each kernel prints a
  checksum that must equal the host's, so a wrong answer cannot pass as a
  fast one. All ten pass.

## Measurements (board, 30 December 2026)

54 MHz, Gowin place and route, SDRAM phase 1110, two ways of 8 KiB. The
Spectre-MPU column is the qualified multicycle image at 72 MHz
(`cut5-72`), same program, same board.

| Kernel | SPU MIPS | clocks an instruction | MPU MIPS | clocks an instruction |
|---|---|---|---|---|
| mix: shifts, adds, branches | 39.82 | 1.36 | 13.36 | 5.39 |
| calls: recursive calls and returns | 21.08 | 2.56 | 9.56 | 7.53 |
| muldiv | 11.17 | 4.83 | 7.62 | 9.44 |
| parse: bytes of a 64 KiB text | 33.13 | 1.63 | 11.57 | 6.22 |
| sort: 16 KiB shell sort | 36.60 | 1.48 | 12.35 | 5.83 |
| hash: 1 MiB open-addressed table | 23.38 | 2.31 | 11.03 | 6.53 |
| list: 1 MiB of shuffled links | 18.33 | 2.95 | 9.57 | 7.52 |
| copy: 2 MiB | 39.57 | 1.36 | 12.52 | 5.75 |
| memory: 6 MiB written, read twice | 38.33 | 1.41 | 12.63 | 5.70 |
| atomics across all banks | 15.47 | 3.49 | traps | |
| **whole run** | **31.33** | **1.72** | **11.86** | **6.07** |

The larger cache (two ways of 16 KiB) gives 31.39 MIPS over the run: the
kernels either fit in 16 KiB or are far larger than 32 KiB, so its size is
not what limits this benchmark.

Resources at this configuration (Gowin): 9,628 LUTs, 1,645 ALUs, 360
RAM16, 3,496 registers, 20 of 46 block RAMs, 4 multipliers. Logic 65%.

## The clock

| Asked for | Gowin slow corner | |
|---|---|---|
| 54 MHz | 54.09 to 54.50 MHz, no violating endpoint | used |
| 63 MHz | 49.70 to 55.92 MHz over five placements | misses |
| 72 MHz | 59.65 MHz (8 KiB ways), 55.96 MHz (16 KiB ways) | misses |

The failing paths all start at the cache's fetch or fill address register,
go through the lookup and reach the processor's control and the jump table
in the same clock (11 to 14 levels). That is the price of answering a hit
in the clock it is asked. A higher clock needs a register on that answer,
which is the `staged-registered` arrangement and costs clocks an
instruction; whether it is worth more MIPS here has not been measured.

## SDRAM clock phase

The phase that reads correctly depends on the place and route, measured on
the board at 54 MHz with a read-back test from fast RAM:

| Place and route | PSDA | Read back |
|---|---|---|
| Gowin | 1010 | each word is itself OR the next |
| Gowin | 0110 | the next word |
| Gowin | 0010 | wrong |
| Gowin | 1110 | correct |
| nextpnr | 1010 | correct |

`build.sh` picks 1110 for Gowin and 1010 for nextpnr. One passing phase is
not a margin: the phases either side of 1110 have not been tried, and
`SPECTRE_PINS=registered` (the data pins sampled in registers at the pads)
has not been tried on this board.

## QOS and server programs (board, 30 December 2026)

QOS for riscv32 runs on this board with the Spectre-MPU's loader and board
layer. The build and the pieces are in the QOS repository
(`tools/build-spectre-spu.sol`, `bsp/spectre-spu/`, `hal/os/`,
`hal/link/qlink_sock.c`, `tools/qhost` mode `serve`).

| Run | Result |
|---|---|
| QOS soak kernel loading `counter.qa` from a 2 MiB volume | `countersoak: 110 replies HOLDS`, free memory constant |
| Logbook as the kernel's program, `rv32im`, 115200 baud | page 91,857 bytes in 10.7 s (the UART's rate) |
| Logbook, `rv32imac`, 1,000,000 baud | first byte 2.42 s, whole page 4.03 s; a 13-byte answer in 35 ms |
| Logbook in a browser | page renders, live socket up ("1 online"), an added entry is stored and shown |
| Inventory, `rv32imac` | starts with its embedded store and listens; the first page runs out of memory |

The 2.4 s before the first byte is the program rendering its page on the
core. Inventory's kernel is 2.5 MiB, start-up leaves 2.5 MiB free of the
board's 8 MiB, and the first page asks for more than that.

`tools/spectre-mpu/ram.py --spu-server` loads these kernels: up to 4 MiB,
where the Spectre-MPU's loader stops at its 2 MiB SD slot size.

## Not done

- A clock above 54 MHz.
- The interrupt line of the new UART on the board (the loopback test polls,
  and so does the QOS server kernel).
- More than one placement at 54 MHz on the board.
- Inventory within 8 MiB.
