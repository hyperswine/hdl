# spectre-mpu (Main Processing Unit)

The Tang Nano 20K runs an RV32IMAC CPU, the scene
vector extension, tile rasterizer, geometry engine and SDRAM on one clock.
The QOS desktop targets (`qos` and `qos-sd`) default to the 72 MHz staged-registered core, one cache port, direct cache, keep-hit stores and lean counters. The world-space scene
monitor, simulation and separate SD ROM build stay at 54 MHz.
HDMI uses 1024×600 indexed scanout. [system.fpr](system.fpr) wires the
CPU, [devices](platform.fpr), [rasterizer](gpu/pipeline.fpr) and
[geometry engine](gpu/triangle_stream.v) together.

## Build and test

Run from the repository root with fpr 0.24.0, the pinned firmware
compiler (see [fprisc.lock](../../../fprisc.lock)), the RISC-V GNU toolchain,
Python 3, a C compiler, Icarus Verilog and Yosys on PATH. Verilator runs
the two full-frame comparisons. The FPGA build also uses nextpnr-himbaechel
and gowin_pack from OSS CAD Suite. The default QOS route requires Gowin IDE
(`GOWIN_IDE` can name its IDE directory). It builds placement 1, route option 1
and publishes it as `scene.fs`. Put Yosys 0.72+post (ce77108c5) on PATH before
running the build to reproduce the tested mapping. Use `SPECTRE_CPU=multicycle` for the former
desktop configuration. An explicit `SPECTRE_PERF=1` without a CPU selects its
full-counter profiling variant. Explicit router settings still select trial routes.

On the Tang Nano 20K the registered UART-ROM build completed two desktop benchmark
runs at 72 MHz, averaging 48.4 ms per paint with 121.3 ms median input-to-flip.
This route reports 67.32 MHz at the slow corner. The SD-ROM build uses the same
settings and produces a separate placement with its own timing report.

```sh
board=boards/tangnano20k/spectre-mpu
sh "$board/build.sh" sim
sh "$board/build.sh" app
sh "$board/build.sh" build
sh "$board/build.sh" quiet
```

Outputs go to `build/spectre-mpu/`. Pair its `scene.fs` with its own
`scene.bin`. The monitor and decoder share [gpu_map.fpr](firmware/gpu_map.fpr).
The ROM boots uploaded programs. The monitor reads scene assets from
microSD or UART. For the QOS desktop, use the [QOS profile](#qos-native) below.

## Render the castle over UART

With a Tang Nano 20K connected on macOS, set `serial` to the numeric FTDI
identifier. Read the [USB bridge notes](../USB-UART.md) before loading.
The client below loads volatile SRAM, uploads the scene, renders one
view, verifies the pixels and leaves the board quiet. It does not write the card.

```sh
tools="$PWD/tools/spectre-mpu"
cd build/spectre-mpu
python3 "$tools/castle.py"
python3 "$tools/client.py" --sram "$serial" boot upload pipe=0 dump
```

Use `load` for an existing SD pack at sector 163840, `pipe=0` through
`pipe=7` for individual views, `dynamic` for 64 frames or `orbit` for a
full camera revolution. Run `orbit` before `shuffle=42` for signature
comparison. The client also supports `spin`, `stop` and `--keep-display`.

## Terra II Blackpine

[terra2.py](../../../tools/spectre-mpu/terra2.py) builds a Terra II board
as a scene for the same monitor: a saved turn-six Empire against Angels
position in the Blackpine setting, with the eight occupied slots, both
HQs, three bridges and selected trees. It has no game logic, HUD, weather
or animation. The board rasterizes fresh geometry for every bearing. It
came from the stream54 experiment (branch `experiments`) unchanged.

```sh
tools="$PWD/tools/spectre-mpu"
cd build/spectre-mpu
python3 "$tools/terra2.py"
python3 "$tools/client.py" --sram "$serial" boot upload orbit shuffle=54 orbit pipe=1 dump
```

It writes `castle.pack`, the name the client uploads, so it replaces the
castle's pack in that folder. `--compact`, `--split` and `--long-edges`
give the other three versions of the scene.

Tang Nano 20K, 29 December 2026, 54 MHz, multicycle core, nextpnr seed 3,
default option (1,358 faces drawn in view 1, 137,216-byte pack): three
laps of 256 bearings at 59.363 presented FPS with no missed refresh, 11.75
and 11.74 ms of work a frame on the ordered laps and 12.06 ms shuffled.
All 256 shuffled bearings match the ordered lap, the four checked phases
match the software renderer, and the dumped view has 0 mismatches in
614,400 pixels.

The scene monitor does not fit with a staged core. With
`SPECTRE_CPU=staged-registered` the design needs 20,021 LUT4 and 4,806
ALU cells of 20,736 sites (plain `staged`: 19,995 and 4,658): nextpnr
finds no placement, and Gowin places it at 93% of logic and leaves 5,759
nets unrouted. The multicycle build uses 15,299 LUT4.

## Machine interface

Compile machine code for `rv32imac_zicsr_zifencei`, ABI `ilp32`. The CPU
keeps the registered memory, operand and multiply paths. It also accepts
the [scene OP-V subset](gpu/shader.fpr). Interrupt handlers must leave
that private vector state alone. There is no general RVV context switching.

The [machine CSR file](../../../components/rv32imac/machine.fpr) supports
M mode, direct `mtvec`, `mret`, writable cycle and retirement counters and
the Spectre-32 trap registers. Exceptions save the faulting PC. Interrupts
save the next PC at retirement. Trap entry clears the LR reservation.
`WFI` waits for a locally enabled pending interrupt. Global MIE controls
whether wake-up also takes a trap. Interrupt priority is external, software,
then timer. Stores update the cache, so `fence.i` needs no flush.

| Base | Region |
| --- | --- |
| `0x00000000` | 4 KiB boot ROM |
| `0x00100000` | Finisher and boot cause |
| `0x02000000` | CLINT, with MSIP at +0, mtimecmp at +0x4000 and mtime at +0xbff8 |
| `0x0c000000` | PLIC, one machine context, UART source 10 |
| `0x10000000` | UART, 625 clocks per bit at 72 MHz or 469 at 54 MHz |
| `0x10001000` | SD SPI |
| `0x10004000` | Tile rasterizer and vector results |
| `0x10005000` | Scanout and tile transfers |
| `0x10006000` | Triangle setup and binning |
| `0x20000000` | 16 KiB fast RAM |
| `0x80000000` | 8 MiB SDRAM |

[soc.fpr](soc.fpr) describes each window by its firmware name, responder,
byte address and log2 size. A responder can own several windows. First
appearance sets the decoder mux order. The header lists devices in address
order. Keep the literal bases in [gpu_map.fpr](firmware/gpu_map.fpr) for
the bare-metal scene. Check alignment and overlap before generating either
output. Peripheral register offsets remain local to their implementations.

[buses.fpr](buses.fpr) connects CPU requests, cache replies, fills,
buffered memory transactions and peripheral selects. A link specifies
the system net, width, driver port and receiving port. For example,
the cache drives `mem_req` and SDRAM receives it as `ram_req`.
The fabric's unused RAM reply inputs stay tied low. The cache owns that
return path. Scanline and tile fields use the memory controller's direction.

The 64-bit timer advances once per system clock. Use the [Spectre-32
register offsets](../spectre32/spectre32.h) for CLINT, PLIC, serial and SPI.
GPIO and I2S pages are unmapped and their interrupt lines inactive. The GPU
uses polling. Instruction fetches from devices fault without side effects.
A finisher command or UART break restarts the CPU, fabric, shader, UART,
SPI and PLIC. The timer, graphics engines and SDRAM controller keep running.

[cache.fpr](cache.fpr) puts 8 KiB between the processor and SDRAM, shared by
instructions and data, in 256 direct-mapped lines of eight words. A miss
reads the line in one burst with the wanted word first, and a read of a word
of that line is answered as soon as the word has arrived (since 27 December
2026; before, every lookup waited for the end of the burst). A store, a
second miss and a read of another line of the same set still wait for the
end. Stores go through to
SDRAM from a one-entry buffer that drains before any device access. The GPU
pages and commands in the top 2 MiB are not cached, except 0x806b0000 through
0x806fffff, where nothing is scanned or drawn. Do not let a GPU engine write
SDRAM outside the uncached range that the processor will read back.

Use aligned fast RAM or the first 512 KiB of SDRAM for atomic words.
The rest of SDRAM contains GPU-written command and framebuffer banks.
The fabric rejects atomic bus requests outside the supported ranges before
any peripheral side effects. Keep CPU synchronization words separate from
the scene payload, monitor and vertex data in the low SDRAM region.

### Clock, miss and branch counters (build option, 2026-12-26)

`SPECTRE_PERF=1` builds the processor with sixteen 32-bit counters that say
where its clocks go ([perf.fpr](../../../components/improved-rv32imac/perf.fpr)).
They exist to settle, by measurement, how much of the 6.4 to 7.3 clocks an
instruction of a QOS desktop is the state machine and how much is waiting for
memory, before a pipeline is built
([proposal](../../../docs/2026-12-26-SPECTRE-MPU-PIPELINE-PROPOSAL.md)).
Without the option the build is the qualified one, with one unused input pin
(`perf_miss`, `perf_wait`) on the processor.

| CSR | Also | Counts |
| --- | --- | --- |
| `0xB03` | `0xC03` | clocks in a fetch, both halves of a split one |
| `0xB04` | `0xC04` | clocks in a data access (load, store, both steps of an AMO) |
| `0xB05` | `0xC05` | clocks in multiply or divide |
| `0xB06` | `0xC06` | cache misses on a fetch (a line fill starts) |
| `0xB07` | `0xC07` | cache misses on a data read |
| `0xB08` | `0xC08` | data accesses started |
| `0xB09` | `0xC09` | split fetches |
| `0xB0A` | `0xC0A` | clocks asleep in WFI |
| `0xB0B` | `0xC0B` | conditional branches retired |
| `0xB0C` | `0xC0C` | conditional branches retired that were taken |
| `0xB0D` | `0xC0D` | direct jumps retired (JAL and its compressed forms) |
| `0xB0E` | `0xC0E` | indirect jumps retired (JALR: returns, calls through a register) |
| `0xB0F` | `0xC0F` | clocks a fetch's line fill waited for SDRAM to accept it |
| `0xB10` | `0xC10` | clocks a data read's line fill waited for SDRAM to accept it |
| `0xB11` | `0xC11` | clocks in a data access that writes (part of `0xB04`) |
| `0xB12` | `0xC12` | instructions retired that wrote memory (store, AMO, SC that succeeded) |

The last four were added on 27 December: they are what a pipeline has to
predict. A taken branch or a jump is a redirect for a front end that
fetches straight on. Counters `0xB0F` to `0xB12`, added later that day,
split a fill into waiting for SDRAM (behind scanout, a graphics engine, a
store on its way out or a refresh) and the burst itself, and split data
accesses into reads and writes. An idle SDRAM accepts a fill in one clock.

* They run from reset, wrap, and cannot be written (a write is accepted and
  changes nothing). Software takes differences; at 72 MHz a clock counter
  wraps after 59 seconds.
* The clocks in decode, operand, execute, retire and trap entry are `mcycle`
  less counters 3, 4, 5 and 10. A fetch that hits the looked-up line takes
  one clock, so counter 3 less (`minstret` + counter 9) is what fetches
  waited. Counter 4 less twice counter 8 is what data accesses waited beyond
  a hit.
* A store never counts as a miss: it waits in the one-entry buffer, and that
  wait is in counter 4. Reads of the uncached part of bank 3 are not misses
  either and show only as clocks.
* Each count is one clock late: an event waits in a register before it is
  counted. Without that register the miss signal ran from the cache's tag
  RAM into the counters in one clock, and Gowin's slow-corner median fell
  from 71.6 to 68.2 MHz.

```sh
SPECTRE_PERF=1 sh boards/tangnano20k/spectre-mpu/build.sh sim
SPECTRE_PERF=1 SPECTRE_BUILD=perf-72 sh boards/tangnano20k/spectre-mpu/build.sh qos
```

| QOS profile, 72 MHz, seed 3, yosys 0.72 | Qualified (`cut5-72`) | Eight counters | Twelve (`perf-72`) | Sixteen (`perf16`) |
| --- | ---: | ---: | ---: | ---: |
| LUT4 after packing | 10,983 | 11,861 | 12,791 | 13,178 |
| ALU | 3,264 | 3,544 | 3,680 | not read |
| Block RAM | 42 | 42 | 42 | 42 |
| nextpnr estimate | 91.51 MHz | 104.78 MHz | 109.75 MHz | 99.26 MHz |
| Gowin slow corner, five placements, median | 71.63 MHz | 71.70 MHz | 72.05 MHz | 72.16 MHz |
| Gowin slow corner, worst and best | 65.94, 72.37 | 70.08, 72.35 | 63.77, 72.13 | 72.11, 72.46 |

The sixteen-counter build passed `diag.py` three times (39 PASS lines) and a
four-script desktop run that reads all sixteen. A first version counted
writing accesses from the state machine's next-state choice, the deepest
logic in the core: Gowin's five placements then gave 55.5 to 69.8 MHz. The
count now comes from registers at retirement.

One of the five Gowin placements of the twelve-counter build misses 72 MHz
by a wide margin (63.77); the qualified build has one such placement too
(65.94). The twelve-counter build passed `diag.py` three times and two
four-script desktop runs on the board (27 December), one with a plain
kernel and one that reads the counters.

The simulation suite passes both ways. With the option the probe reads the
counters through both CSR numbers and the bench compares fetch clocks, fills
and sleep clocks with tallies it keeps itself.

On the board (26 December 2026) `perf-72` passed `diag.py` three times and
the four QOS `retained-test` scripts with zero scan misses. The counters
say, over 17.6 s of desktop work at 6.38 clocks an instruction:

| Where | Clocks an instruction | Share |
| --- | ---: | ---: |
| Decode, operand, execute, retire | 4.00 | 63% |
| Fetch | 1.29 | 20% |
| Data access | 0.86 | 13% |
| Multiply, divide | 0.04 | 1% |
| Asleep | 0.19 | 3% |

Waiting on a fetch miss is 4.1% of clocks and waiting in data accesses at
most 7.1%. App code reaches 7.2 to 7.5 clocks an instruction through more
fetch misses (28 to 44 per 1,000 instructions against 5 to 13 in the
kernel) and split fetches (8 to 12% of instructions). The record, with the
per-actor and per-stage tables, is in QOS:
`docs/2026-12-26-SPECTRE-MPU-WHERE-CLOCKS-GO.md`.

What retires (27 December, QOS main, same four scripts): the three apps
run 159 to 172 conditional branches per 1,000 instructions, 42 to 46% of
them taken, with 36 to 48 direct and 56 to 70 indirect jumps. That is 175
to 183 redirects per 1,000 instructions for a front end that fetches
straight on.

### Processors that fetch ahead (build option, 2026-12-27)

`SPECTRE_CPU` picks the processor. The scene monitor defaults to `multicycle`; the QOS desktop defaults to `staged-registered`. `pipe`, `pipe2` and `pipe3` are the three steps of
[pipelined-rv32imac](../../../components/pipelined-rv32imac/README.md): a
fetch queue (three clocks an instruction), a decode slot (two clocks), and a
guess for JAL and branches. They have the same ports, run the same programs
and can be combined with `SPECTRE_PERF=1`, `SPECTRE_CACHE` and the clock
knobs.

```sh
SPECTRE_CPU=pipe3 sh boards/tangnano20k/spectre-mpu/build.sh sim
SPECTRE_CPU=pipe3 SPECTRE_PERF=1 SPECTRE_BUILD=pipe3 sh boards/tangnano20k/spectre-mpu/build.sh qos
sh tests/spectre-mpu/pipe-compare.sh
```

`build.sh torture` runs random programs on the chosen processor and leaves
their retirement traces in the build folder; `pipe-compare.sh` does that for
all four and requires the traces to be equal.

Board, 72 MHz, sixteen counters, the QOS desktop from card slot 4, the four
`retained-test` scripts. Every run: 21 or 22 reports, no missed frame.

| | `multicycle` | `pipe` | `pipe2` | `pipe3` |
| --- | ---: | ---: | ---: | ---: |
| Runs | 2 | 1 | 2 | 3 (seeds 3, 1, 2) |
| Files, ms (1.92 million instructions) | 182.3 | 140.7 | 123.5 | 121.1 |
| Files, clocks an instruction | 6.82 | 5.26 | 4.62 | 4.53 |
| Main, clocks an instruction | 6.85 | 5.21 | 4.58 | 4.43 |
| Clock, clocks an instruction | 7.09 | 5.55 | 4.90 | 4.81 |
| Everything, clocks an instruction | 5.94 | 4.47 | 4.22 | 3.86 |
| Main: clocks with nothing to run, an instruction | (fetch 1.64) | 0.72 | 1.13 | 1.00 |
| Main: fetch unit emptied, per 1,000 instructions | | 182 | 182 | 102 |
| Everything: fetch unit emptied, per 1,000 | | 212 | 208 | 25 |
| Main: clocks a data access | 4.72 | 5.83 | 5.67 | 5.62 |
| Board diagnostic, three runs a placement | 39 PASS | 39 PASS | 39 PASS | 39 PASS on each of 3 |
| LUT4 after packing (seed 3) | 11,995 | 12,281 | 13,560 | 13,392 |
| nextpnr estimate, MHz | 94.35 | 102.28 | 87.80 | 85.59, 86.38, 83.30 |
| Gowin slow corner, five placements, MHz | 64.30 to 72.08, median 72.07 | 71.73 to 72.03, median 72.00 | 70.06 to 72.02, median 72.01 | 58.91 to 71.99, median 65.15 |

Read with care:

* None of these is qualified. `pipe2` and `pipe3` do not close 72 MHz at
  Gowin's slow corner on every placement, and `pipe3` closes on none.
  They pass on the board at room temperature.
* The first `pipe3` bitstream (seed 3, before its counter was read a clock
  early) failed the board diagnostic at the upload step. The cause was not
  proven. The same logic passes every simulation, and the next netlist
  passes on three seeds, so it is taken for a timing fault of that
  placement. nextpnr does not time the path from the cache's tag RAM
  through the hit and the acknowledge into the fetch unit: 15 to 19 LUT
  levels ending at 100 to 220 registers in these cores, against 14 to 16
  levels ending at about 130 in the qualified one
  (`tools/spectre-mpu/hidden_paths.py`).
* The `pipe` column was measured before one late change (the atomic flag
  for the bus comes from a register); its clocks are not affected.
* A data access costs about one clock more than in `multicycle`: it waits
  for a fetch that is on the bus, and then for the idle clock between
  requests.
* Without counters `pipe3` takes 13,013 LUT4 (the qualified build 10,983)
  and nextpnr estimates 106.81 MHz. A second multicycle core no longer fits
  beside it: 18,044 LUT4 and 4,214 ALU, no legal placement.
* Not run on these: boot from the card's own ROM (`build.sh sd`), the other
  five desktop scripts, and a long HDMI soak. The diagnostic's scan-out
  stage is the only display check.

#### Tags out of block RAM, and sooner delivery in `pipe3` (2026-12-27)

Two changes, measured together on three placements each.

The cache's tags are distributed RAM, read without a clock in the clock of
the lookup and kept in a register; the comparison is made in the clock of
the answer between registers. The path that nextpnr did not time (tag RAM,
comparison, acknowledge, fetch unit: 15 to 19 levels) is gone, and the
longest logic behind any memory output is 11 or 12 levels (boot ROM and
cache data into the processor). `hidden_paths.py` now counts distributed
RAM as a memory too: nextpnr times nothing through a `RAM16SDP4` either.

`pipe3` has the delivery rules of the component README ("Delivery"): no idle
clock after an answer, the cache looks up the next fetch while the present
one is answered (`bus_ahead`), a fetch may follow a fetch, and a word may go
past the queue.

| 72 MHz, sixteen counters, seeds 1, 2, 3 | `multicycle` | `pipe3` before | `pipe3` |
| --- | ---: | ---: | ---: |
| Everything, clocks an instruction | 5.94 | 3.87 | 3.22 to 3.25 |
| Main, clocks an instruction | 6.85 | 4.43 | 4.16 |
| Files, clocks an instruction | 6.82 | 4.53 | 4.25 |
| Files, ms | 182.3 | 121.1 | 113.5 |
| Clock, clocks an instruction | 7.09 | 4.80 | 4.53 to 4.56 |
| Main: clocks with nothing to run, an instruction | 1.64 | 1.00 | 0.75 |
| Everything: the same | 1.17 | 0.97 | 0.25 |
| Main: clocks a data access | 4.72 | 5.62 | 5.55 |
| Desktop scripts, each placement | 21 reports, none missed | | 21 or 22, none missed |
| Board diagnostic, three runs a placement | 39 PASS on each | | 39 PASS on each |
| LUT4 after packing | 12,586 (was 11,995) | 13,392 | 14,460 |
| nextpnr estimate, MHz | 119 to 126 (was 94) | 83 to 86 | 95 to 99 |
| Gowin slow corner, five placements, MHz | 69.17 to 72.09, median 72.06 | 58.91 to 71.99, median 65.15 | 61.18 to 67.01, median 65.02 |

Read with care:

* The multicycle core's speed is unchanged, as it should be; its numbers
  are the check that the cache change alone costs nothing.
* Data accesses were not made faster. In Main they still wait 1.39 clocks
  an instruction; over half of what is left of "nothing to run" there is
  cache lines being filled.
* `pipe3` still misses 72 MHz at Gowin's slow corner on every placement,
  now by ordinary register-to-register paths (10 to 12 levels from the
  program counter and inside the control unit), not by a hidden one.
* Three designs on the way passed every simulation and failed on the board
  at 72 MHz on most placements, the multicycle core included, while nextpnr
  estimated 80 to 100 MHz. Two failing placements booted with nothing
  changed but the PLL at 54 MHz. Each had logic nextpnr does not time:
  first the lookup address through the tag RAM and a comparison into a
  one-bit register, then 9 to 11 levels in front of the address pins of the
  tag RAM and the cache's data RAM. The rule that came out: a register on
  both sides of every memory, and at most a multiplexer or two in between.
  Run `hidden_paths.py` on a build before it goes to the board.

## Verification

From the HDL root, run `fpr run tests/interfaces.fpr` and
`fpr run tests/soc.fpr` to check bus contracts and the published address
map. The board simulation also checks module port widths, conflicting
output drivers and peripheral wiring before Yosys can resize connections.

[probe.S](../../../tests/spectre-mpu/probe.S) runs in place of the ROM in [mpu_tb.v](../../../tests/spectre-mpu/mpu_tb.v).
It exercises compressed and crossing fetches, LR/SC, all nine word AMOs,
CSR readback, precise faults, timer sleep, software interrupts, UART PLIC
threshold and claim/complete, then reads the relocated GPU devices.
The probe models one SDRAM word and bypasses the HDMI PHY. [cache_tb.v](../../../tests/spectre-mpu/cache_tb.v) sends random requests and
restarts through the fabric, cache and controller while the display and GPU
readers compete, and compares every answer and the final memory. The regular
scene tests separately check the real loader, DMA arbitration, geometry,
and both full framebuffers against the reference renderer.

The bench also writes what the processor did, in order and without times
(`vvp mpu_test +trace=FILE`): each retired instruction with its PC, length
and register write, each data read, write and fault, and each trap. The
plain probe's trace is kept as [probe.trace](../../../tests/spectre-mpu/probe.trace)
and the suite compares every run against it with
[trace_compare.py](../../../tools/spectre-mpu/trace_compare.py), which hides
the values that depend on speed (counter reads, `mtime`, and what is
computed from them). It is the reference a pipelined processor has to
reproduce on the same ROM. The direct cache, the two-way cache and CAS
latency 3 give the same trace; a changed value, a missing store and a
malformed line are each reported.

### QOS desktop clock trial, 2026-12-24

At 72 MHz, seed 3 routed at an estimated 90.04 MHz with 10,999 LUT4s,
44 BSRAMs and 13 MULT18X18s. The system PLL uses IDIV_SEL 8, FBDIV_SEL 23
and ODIV_SEL 8. ODIV_SEL 12 produced no boot banner on this board.
The SDRAM clock retains the 225-degree phase. The HDMI pixel clock
remains 48.6 MHz.

On the Tang Nano 20K two runs of all nine QOS slot 2 desktop scripts
passed, with zero scan misses across 148 presentations including repeated
End/Home inputs. Each run also passed two full 8 MiB SDRAM patterns.
At 81 MHz two routes passed internal timing but failed on the board.
Reclocking the 72 MHz placement to 81 MHz passed the memory checks and loaded
the kernel, then stalled before the desktop. A clean build of the 72 MHz
default reproduced the tested bitstream byte for byte.

### Clock trials, 2026-12-25

The system PLL now runs its phase detector at 9 MHz (72 MHz: IDIV_SEL 2,
FBDIV_SEL 7, ODIV_SEL 8), in place of the 3 MHz of the trial above. Gowin's
tools give 3 MHz as the lowest legal value. The SDRAM pins are set to
`DRIVE=8`. With these two changes alone the placement was the one qualified
on 2026-12-24, and it passed the diagnostic below. The processor cuts
described at the end of this section came later and change the placement.

[diag.py](../../../tools/spectre-mpu/diag.py) uploads
[firmware/diag.c](firmware/diag.c) through the UART ROM and reports one line
per part: CPU, multiplier and fast RAM without SDRAM; pairs of compressed
instructions; SDRAM patterns through
the cache and past it; the display reading a known page (frame signature and
missed lines); SDRAM patterns while the display runs; and one tile copy. It
does not touch the SD card.

```sh
python3 tools/spectre-mpu/diag.py 2025030317 --sram build/spectre-mpu/qos/scene.fs \
    --quiet build/spectre-mpu/quiet.fs --runs 3
```

Trial settings of `build.sh`, none of them qualified: `SPECTRE_MHZ` 81, 90
or 99; `SPECTRE_CAS=3` (SDRAM CAS latency); `SPECTRE_PSDA` (SDRAM clock
phase); `SPECTRE_PINS=registered` (one register between the SDRAM data pins
and the logic, each way; reads take one more clock); `SPECTRE_SEED`
(placement seed); `SPECTRE_BUILD` (output folder under `build/spectre-mpu`).
`sim` accepts the same settings.

Diagnostic results on the board, three runs each unless noted:

| Build | Clock | nextpnr estimate | Result |
| --- | --- | --- | --- |
| Committed design, seed 3 | 72 MHz | 83.35 MHz | pass (two runs) |
| New PLL dividers, seed 3 | 72 MHz | 83.35 MHz | pass |
| New PLL dividers, seeds 1, 2 | 72 MHz | 82.28, 85.23 MHz | pass (two runs) |
| New PLL dividers and `DRIVE=8`, seed 3 (the default build) | 72 MHz | 83.35 MHz | pass |
| New PLL dividers and registered multiplier outputs, seed 3, with and without `DRIVE=8` | 72 MHz | 87.94 MHz | fails: stops at the first SDRAM pattern with the display on |
| New PLL dividers and registered multiplier outputs, seeds 1, 2 | 72 MHz | 89.62, 85.02 MHz | pass (two runs) |
| Registered pins, `DRIVE=8` and registered multiplier outputs, seed 3 | 72 MHz | 80.76 MHz | pass |
| The same | 81 MHz | 85.84 MHz | fails: the uploaded program prints nothing |
| The same | 90 MHz | 90.81 MHz | fails: the uploaded program prints nothing |
| Direct pins, CAS 3, `DRIVE=8`, registered multiplier outputs | 81 MHz | 100.90 MHz | fails: the ROM rejects the upload |

So a placement, not the logic, decides whether 72 MHz works, the estimate
does not predict which, and at 81 and 90 MHz the machine fails before it
touches SDRAM. Registered multiplier outputs are not in the build: with the
default seed they gave the failing placement.

The estimate leaves these paths out, each checked with a small design:

* Paths that start or end at a block RAM pin. nextpnr reports "no interior
  timing paths" for a block RAM feeding forty levels of logic. The register
  file, boot ROM, fast RAM, cache and line buffers are block RAMs.
* Paths through a MULT18X18. Gowin's figure for one is 3.63 ns.
* Paths to and from pads. With direct pins the SDRAM write data passes three
  levels of logic after its register (6.2 to 7.4 ns to the pad buffer across
  four placements, against about 7.2 ns allowed at 72 MHz and 6.2 ns at
  81 MHz). `SPECTRE_PINS=registered` removes that logic.

Gowin's own place and route of that 72 MHz netlist closes at 59 to 70 MHz
for the core clock at its slow corner, across its five placements.
[gowin_timing.py](../../../tools/spectre-mpu/gowin_timing.py) runs this check
on any build folder:

```sh
python3 tools/spectre-mpu/gowin_timing.py build/spectre-mpu/qos --mhz 81
```

It named three paths in the processor, which were then cut without adding a
clock to any instruction: the bus address now comes from registers, the
register file is written from a registered value in the clock after
retirement, and the store-conditional check no longer passes through the
address adder. With them Gowin closes 72 MHz on all five placements and
reaches about 80 MHz when asked for more. nextpnr estimates 105.46 MHz for
the 72 MHz build (seed 3), 92.11 MHz for an 81 MHz build and 99.93 MHz for
a 90 MHz one.

With the cuts the board passes the diagnostic at 72 MHz (seeds 1, 2, 3),
at 81 MHz and at 90 MHz (13 runs each, direct pins, CAS latency 2), and
fails at 99 MHz before it touches SDRAM. A registered-pins placement passes
at 81 MHz and fails at 90 MHz.

The QOS desktop was then tried at 81 MHz on three placements. The
registered-pins one (seed 1) passed all nine slot 2 scripts twice with zero
scan misses in 192 reports. A second booted to the desktop. The third, which
had passed the diagnostic 13 times, boots the kernel and then refuses the
first app image every time. So 81 MHz works on a tested bitstream but is not
the default: 72 MHz stays.

The third placement's fault was a compressed branch reading the wrong
register after a compressed move or load: the register file's block RAM
address came through the compressed expander, on a path nextpnr does not
time. The register file is now distributed RAM read from the instruction
register, the cache picks its look-ahead address without the address decode,
and the diagnostic has a stage for compressed pairs. Three 81 MHz placements
(seeds 1, 2, 3) then passed the diagnostic and all nine desktop scripts.
Gowin still closes only 60 to 75 MHz on its own placements when asked for
81, so the default has not moved.

The 90 MHz trial was repeated with the distributed register file and the
cache look-ahead change. Seed 2 passes the diagnostic three times; seed 1
fails the first `shared` sweep (the SDRAM pattern with the display
scanning) on all three runs; seed 3 prints nothing after the upload.
nextpnr rates all three at 104.5 to 108.3 MHz. Before those two cuts
`cut2-90` passed the diagnostic 13 times, so the cuts did not extend the
90 MHz ceiling: 90 MHz is still placement-dependent and 72 MHz stays the
default. At 72 MHz the same sources (seed 3, 91.51 MHz) pass the
diagnostic three times, 39 of 39 lines each.

[hidden_paths.py](../../../tools/spectre-mpu/hidden_paths.py) lists the
logic in front of and behind every block RAM and multiplier in a build,
which are the paths nextpnr leaves out. The full record is in
[2026-12-25-SPECTRE-MPU-CLOCK-CEILING.md](../../../docs/2026-12-25-SPECTRE-MPU-CLOCK-CEILING.md).

### QOS profile with the cache, 2026-12-22

11,162/20,736 LUT4s, 44/46 BSRAMs and 13/48 MULT18X18s, with an 87.34 MHz
estimate for the 54 MHz system clock. On the board the QOS desktop ran the
same software 2.4 times as fast as without the cache, with no scan misses.

### Tang Nano 20K routing check, 2026-12-21

Before the cache.

The seed 3 build passed the 54 MHz constraint and packed for GW2A-18C.
It used 14,178/20,736 LUT4s, 7,197/15,552 flip-flops, 38/46 BSRAMs,
45/48 MULT18X18s and both PLLs. The final nextpnr estimates were
99.41 MHz on the system clock and 150.83 MHz on the pixel clock.
These are internal timing estimates. The system remains configured for
54 MHz and the pixel clock for 48.6 MHz. Physical operation is unverified.

The integrated probe returned from seven exceptions and three interrupts.
The MPU and legacy stream54 simulation runs both passed the ROM upload,
SDRAM arbitration, eight geometry views and two 614,400-pixel comparisons.
The MPU scene monitor occupied 60,668 of 61,440 upload bytes.


## HDMI output control

Read bit 5 of `MPU_SCANOUT` (0x10005000) before accessing the switch.
Older images return zero there and fault on the new register.

| Offset | Read | Write |
| --- | --- | --- |
| +0x10 | Bit 0 requested, bit 1 applied | Bit 0 enables HDMI, 1 at reset |

The switch is accessible during a tile copy. The pixel domain samples
the request in vertical blanking. A falling edge stops or starts the
forwarded clock and controls serializer reset. All four differential
pairs are steady while off. The internal pixel clock, scan counter,
SDRAM reads and page flips continue. Wait for both low bits to match
the request before reporting success. Allow at least a frame and use
a bounded wait. The applied bit reports the transmitter setting only.

[hdmi_tb.v](../../../tests/spectre-mpu/hdmi_tb.v) checks the crossings,
page flips, output gating and tile ownership with primitive models.
QOS Native exposes the switch as `qhost hdmi PORT on|off|status`.

## HDMI references

The [Sipeed example](https://github.com/sipeed/TangNano-20K-example/tree/main/hdmi)
documents the board pins. [Apicula DVI](https://github.com/YosysHQ/apicula/tree/master/examples/DVI)
and [TangNanoGPU](https://github.com/pschatzmann/TangNanoGPU) illustrate the
serializer wiring. The [1024×600 modeline](https://forums.raspberrypi.com/viewtopic.php?t=372834)
supplies the porch and sync positions.

### QOS Native

The QOS board build generates mpu.h from [the SoC map](soc.fpr) via [registers.fpr](firmware/registers.fpr).
For the 72 MHz desktop use `sh boards/tangnano20k/spectre-mpu/build.sh qos`.
Build the matching loader and kernel with QOS's `tools/build-spectre-mpu.sol`.
For the fallback export `SPECTRE_MHZ=54` before **both** builds, and use
a new QOS output directory. The clock changes the UART dividers, timer
scale and SD interface. The QOS image path is the same at both speeds.

For the separate SD boot design, build the QOS ROM and kernel at
`SPECTRE_MHZ=54` for its fixed 54 MHz world-space fabric.
From the HDL root, with OUT naming the QOS board build directory, run

```sh
SPECTRE_SD_ROM="$OUT/rom.bin" sh boards/tangnano20k/spectre-mpu/build.sh sd
```

This produces build/spectre-mpu/sd/scene.fs without programming the board.
The SD build needs the separately provisioned QOS development card.

For a bench test with the **UART ROM** on macOS, set SERIAL to the FTDI
serial number. The following commands each replace the running FPGA image
in volatile SRAM. The probe leaves the SD card untouched. The second
command starts System, which uses the configured QLog volume.

```sh
python3 tools/spectre-mpu/qualify.py "$SERIAL" "$OUT/probe.bin" --sram build/spectre-mpu/qos/scene.fs
python3 tools/spectre-mpu/ram.py "$SERIAL" "$OUT/ram.bin" "$OUT/system/fs.bin" --sram build/spectre-mpu/qos/scene.fs
```

Attach QOS qhost after the memory report to use the QLink launcher.

### QOS screen-space profile

Run `sh boards/tangnano20k/spectre-mpu/build.sh qos` in HDL to produce
`build/spectre-mpu/qos/scene.fs` with the UART ROM. Pair it with a
matching QOS desktop kernel or the game kernel and its volatile G volume. The normal build still
implements the world-space camera. Only one front end is synthesized.
The rasterizer, texture atlas, HDMI scanout and SDRAM arbiter are shared.

QGS1 accepts ordered, preprojected faces and rectangles. It tests each
group against the requested tile, clips individual primitives, aligns
the four-lane start, computes edge equations with six DSP multipliers
and emits the rasterizer's 20-word commands in 128-byte slots. Depth is
the emission sequence from 1 through 255. A further hit aborts the tile.

Offsets below are bytes relative to MPU_GEOMETRY. Writes are aligned
full words while idle. Invalid launch ranges set overflow without DMA.

| Offset | Read | Write |
|---|---|---|
| 0 | busy bit 0, overflow bit 1, draws in bits 9..2 | launch with group count in high half, tile in low half |
| 4 | source | 16-byte aligned, 0x80796000 through 0x8079a000 |
| 8 | destination | 0x807a0000 or 0x807a8000 |
| 12, 16, 20 | busy cycles, unacknowledged read/write cycles, busy cycles overlapping raster scan | reserved |
| 28 | 0x51475331 | reserved |
| 2048..4092 | reserved | 512 on-chip group headers |

A header packs triangle flag [31], first record [30:20], length [19:14],
last and first tile row [13:10,9:6], last and first column [5:3,2:0].
The source holds up to 1,536 records of four words each. Each of the
first three words has signed x in the low half and signed y in the high
half. A rectangle uses two inclusive corners. Word four packs scale
bit 15 (half-rate sampling), V [14:10], U [9:5] and raster flags [4:0].
The driver provides already culled front faces and validated coordinates.

MPU_RASTER offsets 32 and 36 count busy cycles and cycles requesting
the next descriptor without a valid beat. Counters are unsigned modulo
2^32. Wait counts include normal transfer latency. They can overlap
useful work. MPU_SCANOUT offset 12 counts copy cycles overlapping scan.

### Experimental desktop profiles (M4–M7)

Use `sh boards/tangnano20k/spectre-mpu/build.sh qos` with a distinct
`SPECTRE_BUILD` directory for each route. The current QOS desktop default is `staged-registered`.

| Setting | Effect |
|---|---|
| `SPECTRE_CPU=pipe4` | pipe3 with execute and retirement on the same edge for simple integer operations |
| `SPECTRE_CPU=pipe5` | pipe4 with eight return addresses for x1 calls and canonical returns |
| `SPECTRE_CPU=pipe6` | pipe5 with a registered request address and direct data-state selection |
| `SPECTRE_CPU=pipe7` | pipe6 with a shorter arithmetic path to the forwarded operand |
| `SPECTRE_CPU=pipe3-split`, `pipe7-split` | The same cores with fetches of cached RAM on a port of their own into the cache (45 of 46 block RAMs; not with the two-way cache). A trial: two of three placements fail at 72 MHz. See [the staged pipeline plan](../../../docs/2026-12-28-SPECTRE-MPU-STAGED-PIPELINE-PLAN.md) |
| `SPECTRE_STORES=keep-hit` (or `keep`) | A trial: stores to cached RAM outside bank 3 stay in the cache, and a line holding them is written to SDRAM as one 8-word write when it is pushed out. `keep-hit` keeps only stores that find their line; `keep` reads the line in first. With `SPECTRE_CACHE=two` too. For `qos`, `qos-sd`, `sim` and `torture`; refused for scene bitstreams, which read vertices behind the cache. On `pipe3` with the direct cache: three placements pass at 72 MHz, 1.8% fewer clocks an instruction on the desktop. See [the staged pipeline plan](../../../docs/2026-12-28-SPECTRE-MPU-STAGED-PIPELINE-PLAN.md) |
| `SPECTRE_CPU=staged` | A trial: a front end F1 F2 D with a table of 64 learnt jumps, and a back end of five stages (R X M1 M2 W, `components/staged-rv32imac`), one instruction a clock out of execute. Retirement traces equal the multicycle core's on 14 programs and the probe. Takes `SPECTRE_PERF=1`. Not for 72 MHz yet: Gowin's slow corner gives 57 to 63 MHz, and on the board it fails at 72 and runs the desktop scripts at 63. See [the staged pipeline plan](../../../docs/2026-12-28-SPECTRE-MPU-STAGED-PIPELINE-PLAN.md) Since 28 December 2026 (night) also a 16-entry return stack: 15 trace programs equal, runs the desktop scripts on a board at 63 MHz with the direct cache; not with the two-way cache, which does not start there. |
| `SPECTRE_CPU=staged-registered` | One port with registered bus replies, DSP output registers and lean counters. [72 MHz trial and build commands](../../../docs/2026-12-29-SPECTRE-MPU-REGISTERED.md). The default desktop route passes the board probes and GUI shell benchmark but misses slow-corner timing. |
| `SPECTRE_CPU=staged-ports` | The staged core with two ports into the cache: fetch on its own port and data on the bus side, which looks up the address X is about to ask for, so a cached load is answered in one clock. No more block RAM (dual-port lanes). Plain or keep-hit stores only. Traces equal on four cache settings; device accesses take two clocks. Desktop scripts pass on the board at 54 MHz with 7% less paint time than one port (9% with the two-way cache); does not start at 63 MHz yet. See docs/2026-12-28-SPECTRE-MPU-STAGED-PIPELINE-PLAN.md. |
| `SPECTRE_FAST=cache` | A trial, QOS only, with `SPECTRE_CPU=staged-ports SPECTRE_CACHE=two SPECTRE_STORES=keep-hit`: seven of the fast RAM's eight block RAMs go to the cache, which becomes two ways of 16 KiB; 2 KiB of fast RAM stay, repeated through the 16 KiB window. All 46 block RAMs in use; fits only with the lean counters. Passes simulation and traces; misses 54 MHz by 1.2 ns and does not run the desktop on the board. |
| `SPECTRE_STORES=2` | Second posted write and full-word forwarding, with either cache |
| `SPECTRE_LOCAL_STAGE=1` | Registered boot ROM and fast RAM replies, direct cache and one store only |
| `SPECTRE_PERF=1` | Instrumented core for QOS stage counters |
| `SPECTRE_CUTS=16` | Experimental ABC9 priority cuts per node (4 through 64). Requires explicit `SPECTRE_MAXLUT`. Default `auto` uses the installed ABC9 script. |
| `SPECTRE_MAXLUT=5` | Limit ABC9 to five inputs per LUT before physical mapping. Also accepts 6, 7 and the default `auto` |

The `qos-sd` target uses the QOS screen-space hardware at 72 MHz and
requires an absolute `SPECTRE_SD_ROM` path to the matching read-only
ROM. Build a matching kernel separately. This target does not install
a kernel or select an app pack. The older `sd` target still builds the
54 MHz scene hardware.

Reproduce checks from the repository root with the RISC-V and FPGA tools
on PATH. The simulation uses the full scene engine. A QOS board route
uses the smaller screen-space engine.

```sh
export SPECTRE_CPU=pipe6 SPECTRE_STORES=2 SPECTRE_MHZ=72
sh boards/tangnano20k/spectre-mpu/build.sh sim
TORTURE_BLOCKS=160 sh tests/spectre-mpu/pipe-compare.sh
SPECTRE_PERF=1 SPECTRE_BUILD=return-queue sh boards/tangnano20k/spectre-mpu/build.sh qos
python3 tools/spectre-mpu/hidden_paths.py build/spectre-mpu/return-queue
python3 tools/spectre-mpu/gowin_timing.py build/spectre-mpu/return-queue --mhz 72 --require-timing
```

Use a fresh build directory for each mapping. On Yosys 0.72+post,
`SPECTRE_MAXLUT=5` with the same pipe6 and counter settings above
freed 1,948 shared LUT/ALU sites. Keep `maxlut.txt` and `cuts.txt` with
the netlist inputs so the timing tool repeats the mapping. Missing
settings default to `auto`. Check the mapping
and report parser with `python3 tests/spectre-mpu/test_gowin.py`.

Use `--route-option 1` to try the timing-oriented vendor router with
the same placements. The default option 0 writes to `gowin`. Explicit
options 1 and 2 write to `gowin-route1` and `gowin-route2` so their
reports stay with their bitstreams and preserve the default run.

The optional `--require-timing` switch rejects incomplete placement sets,
missing setup/hold results and synchronous timing misses. It does not
verify domain crossings or external I/O. Gowin places the design again.
Its timing report applies to the vendor image in the same placement
directory, not the nextpnr image in the build root.

Count identical configuration payloads once when choosing independent
vendor images for board tests. The timing report groups placements
by payload, ignoring the header comments. Each placement still needs
its own timing result.

For the direct cache with `SPECTRE_STORES=2`, run
`sh tests/spectre-mpu/cache-response.sh build/spectre-mpu/NAME/board.il`.
Yosys checks the generated cache's acknowledgement and read data
selection, including forwarded stores, line fills and shared reads.
It assumes exclusive fabric responses and valid fill beats, and
treats the memory inputs as arbitrary values.

Run `sh tests/spectre-mpu/queue.sh` to check the pipe7 fetch queue
against a packed halfword FIFO. The test verifies one transition from
any state satisfying the occupancy and padding invariants, with arbitrary
input data and fault marks. It assumes the controller’s move and refill
decisions. It requires FP-RISC and Yosys.

For a generated pipe7 build, run
`sh tests/spectre-mpu/short-alu.sh build/spectre-mpu/NAME/cpu.il`.
This checks the early write against the ordinary execution result for
arbitrary operands. It requires Yosys. On a board already running the
UART ROM, `python3 tests/spectre-mpu/forward.py SERIAL` uploads four
small fast RAM tests. Each reports the decrement result or the path
taken by the immediately following compressed branch. The test
replaces the RAM program. It does not load a bitstream or use SD.

Also check instruction fetches across an SDRAM line boundary. Use
the matching 72 MHz RAM loader and UART-ROM image on the Tang Nano.

```sh
sh tests/spectre-mpu/split.sh /tmp/split.bin readback
python3 tools/spectre-mpu/ram.py "$SERIAL" "$RAM_STAGE" /tmp/split.bin \
  --sram "$IMAGE" --until 'SPLIT '
```

Require `SPLIT PASS`. The uploader stops on either outcome. The
probe runs 100,000 iterations hot and another 100,000 with both
lines evicted on the direct cache. If the known illegal instruction
trap recurs, it also checks the two words after trap entry.

Check the allocator store separately on the same UART image.

```sh
sh tests/spectre-mpu/heap.sh /tmp/heap.bin detail
python3 tools/spectre-mpu/ram.py "$SERIAL" "$RAM_STAGE" /tmp/heap.bin \
  --sram "$IMAGE" --until 'HEAP '
```

Require `MPU RAM OK 3f610b06` followed by `HEAP PASS`. The uploader
also stops on failures. The detailed trap fields are mepc, mtval,
mcause, s1, phase (0 ordinary, 1 with cache conflicts) and iterations
remaining in hexadecimal. The plain build omits register reporting
and has CRC 73bf6459. Keep the padding for the UART baud change.

Use the UART ROM for `tools/spectre-mpu/diag.py SERIAL --sram IMAGE --soak 8`.
It replaces the running image in volatile SRAM and checks 8,192 additional
consecutive frames of a known page. It does not touch SD. This is a
scanout signature test, separate from checking a physical panel.

For IPC, use a matching counter-enabled QOS retained-test kernel and run
the four scripts in order. From a fresh desktop, capture the full sequence
with `sh tests/spectre-mpu/desktop-ipc.sh "$PORT" >capture.log 2>&1`
and check its exit status before running
`python3 tools/spectre-mpu/desktop_ipc.py capture.log`.
Add `--budget` to show the cycle reduction needed for 0.5 IPC.
Prefer a single open UART connection across
all four actions to avoid losing records at script boundaries. Pass the
continuous log or the ordered individual logs to
`python3 tools/spectre-mpu/desktop_ipc.py` in launch, Files navigation,
Clock, drag order. The tool rejects incomplete or mismatched records and
prints weighted IPC including startup, after first presentation, and
for Main alone. Keep the kernel, app pack, clock and cache identical
when comparing CPU profiles. See the
[pipeline proposal](../../../docs/2026-12-26-SPECTRE-MPU-PIPELINE-PROPOSAL.md)
for measured limits.
