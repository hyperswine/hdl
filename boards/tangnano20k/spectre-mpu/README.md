# spectre-mpu (Main Processing Unit)

The Tang Nano 20K runs the improved multicycle RV32IMAC CPU, the scene
vector extension, tile rasterizer, geometry engine and SDRAM on one clock.
The QOS screen-space build defaults to 72 MHz. The world-space scene
monitor, simulation and separate SD ROM build stay at 54 MHz.
HDMI uses 1024×600 indexed scanout. [system.fpr](system.fpr) wires the
CPU, [devices](platform.fpr), [rasterizer](gpu/pipeline.fpr) and
[geometry engine](gpu/triangle_stream.v) together.

## Build and test

Run from the repository root with fpr 0.24.0, the pinned firmware
compiler (see [fprisc.lock](../../../fprisc.lock)), the RISC-V GNU toolchain,
Python 3, a C compiler, Icarus Verilog and Yosys on PATH. Verilator runs
the two full-frame comparisons. The FPGA build also uses nextpnr-himbaechel
and gowin_pack from OSS CAD Suite.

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
reads the line in one burst with the wanted word first. Stores go through to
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

`SPECTRE_PERF=1` builds the processor with twelve 32-bit counters that say
where its clocks go ([perf.fpr](../../../components/improved-rv32imac/perf.fpr)).
They exist to settle, by measurement, how much of the 6.4 to 7.3 clocks an
instruction of a QOS desktop is the state machine and how much is waiting for
memory, before a pipeline is built
([proposal](../../../docs/2026-12-26-SPECTRE-MPU-PIPELINE-PROPOSAL.md)).
Without the option the build is the qualified one, with one unused input pin
(`perf_miss`) on the processor.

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

The last four were added on 27 December: they are what a pipeline has to
predict. A taken branch or a jump is a redirect for a front end that
fetches straight on.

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

| QOS profile, 72 MHz, seed 3, yosys 0.72 | Qualified (`cut5-72`) | Eight counters | Twelve (`perf-72`) |
| --- | ---: | ---: | ---: |
| LUT4 after packing | 10,983 | 11,861 | 12,791 |
| ALU | 3,264 | 3,544 | 3,680 |
| Block RAM | 42 | 42 | 42 |
| nextpnr estimate | 91.51 MHz | 104.78 MHz | 109.75 MHz |
| Gowin slow corner, five placements, median | 71.63 MHz | 71.70 MHz | 72.05 MHz |
| Gowin slow corner, worst and best | 65.94, 72.37 | 70.08, 72.35 | 63.77, 72.13 |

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
