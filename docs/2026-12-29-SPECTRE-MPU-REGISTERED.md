# Spectre-MPU one-port trial at 72 MHz

On a Tang Nano 20K, placement 1 with route option 1 passed eight consecutive
volatile loads at 72 MHz. Gowin reports **67.32 MHz at the slow corner** for
that image, with 228 failing core setup endpoints and worst slack of −0.96 ns.
The QOS desktop now defaults to this core and route at 72 MHz. The earlier probe trial below preceded the desktop benchmark.

## Desktop benchmark and default

Two fresh UART-ROM boots per core used the same instrumented QOS kernel, SD apps
and four input scripts. Mean paint and median input-to-flip were 48.41/121.25 ms
for staged-registered, 47.44/117.42 ms for pipe3 and 58.43/176.74 ms for
multicycle. All runs completed with zero scan misses. The tested registered
image has SHA-256 `93efa50413a3f8111ce9301198e2c6e128b46694357e29ae8cf59660d62d5d14`.

A default `qos` rebuild using Yosys ce77108c5 and Gowin V1.9.12.04
reproduced the board-tested bitstream byte for byte except for the creation
timestamp in its comment header. The SHA-256 of all non-comment lines,
including line endings, is `a0d71de955ec9e247fd04d167a4ab8fff30e8f08466628b218afcf44c1faf0bc`.
The `qos-sd` build with the benchmark fixture’s SD ROM also routed at 67.32 MHz
slow-corner Fmax; this verification did not boot the SD variant on hardware.

## What changed

The original CPU already uses four MULT18X18 blocks. Despite
`synth_gowin -nodsp`, the [Gowin emitter](../src/rtlil.fpr) instantiates
them explicitly. The QOS netlist has 13 in total including those four.

* [pack_products.py](../tools/spectre-mpu/pack_products.py) moves the four
  32-bit product registers into the DSP output stages before simulation
  and synthesis. The script checks the reset, clock, width and exclusive
  use of each product. This saves 128 fabric registers without adding a
  multiply cycle. Recheck the matcher if the RTLIL format changes.
* [Control](../components/staged-rv32imac/control.fpr) captures the shared
  bus acknowledgment, fault and data together. The request remains
  asserted through the external acknowledgment. On the next clock the
  core consumes the reply with bus valid low to avoid repeating the access.
  This costs one cycle per bus response, including fetch.
* This build keeps counters 4, 6, 7 and 8, the direct cache, keep-hit
  stores, 16 KiB fast RAM and the QOS graphics path. The tested route
  used 16,046 logic units, 6,404 registers and 41 of 46 block RAMs.

## Slow-corner measurements

The table gives the best core Fmax with route option 0. Placement options
0, 1, 3 and 4 were tested for each design. Option 2 duplicated option 1
where tested. All builds targeted 72 MHz with the same board RTLIL.

| One-port build | Best MHz |
| --- | ---: |
| Original datapath with lean counters | 59.49 |
| DSP registers alone | 56.11 |
| DSP registers and waiting one cycle after a data answer | 55.39 |
| Registered bus alone | 63.97 |
| Registered bus and DSP registers | 68.24 |
| Both changes without performance counters | 64.74 |

The 68.24 MHz placement failed to start the full probe reliably at 72 MHz.
On placement 1 the other routes gave 67.32 and 65.08 MHz. Route 1 had
fewer failing setup endpoints than route 0 (228 vs 414) and passed the
board checks. The largest reported group involves branch target signals.
Inspect the predictor update and redirect paths next. The timing summary
does not qualify clock crossings, external I/O or environmental margins.

## Tests on the selected route

* Four QOS machine-mode probe runs under the UART ROM each completed
  2,001 timer interrupts, 128 PLIC claims and completions, 128 UART bytes,
  WFI and about 3.64 million SDRAM iterations. Maximum observed timer
  lateness was 259 clocks.
* Three separate uploads each checked MUL, MULH, MULHSU and MULHU against
  host-computed results for all ordered pairs of nine words, repeated
  256 times. The words in hex were 0, 1, ffffffff, 80000000, 7fffffff,
  8000ffff, ffff0000, 12345678 and 9e3779b9. Each upload also wrote and
  verified all 8 MiB twice with different patterns and opposite read order.
* A final soak repeated the same vectors 4,096 times (1,327,104 products)
  and checked 16 full SDRAM sweeps with zero mismatches. The four
  arithmetic runs measured 71.89–72.08 MHz against host timestamps.
  These were SRAM loads with local test payloads. No SD boot, desktop
  benchmark or flash programming was performed.

The RTL simulation matched the multicycle retirement traces for
`device learnt predict` and seeds 1–12 at 1,500 random blocks per seed.
Across 132,438 retired instructions the registered bus took 904,101 clocks
against 785,900 with DSP registers alone (+15.0%). The increase is slightly
larger than the clock gain from 63 to 72 MHz. Measure real desktop time
before choosing this build for performance.

## Reproduce the selected build

From the HDL root with the normal board tools and Gowin installed, run

```sh
SPECTRE_CPU=staged-registered SPECTRE_BUILD=registered72 SPECTRE_MHZ=72 \
  SPECTRE_STORES=keep-hit PNR_FLOW=synth sh boards/tangnano20k/spectre-mpu/build.sh qos
python3 tools/spectre-mpu/gowin_timing.py build/spectre-mpu/registered72 \
  --mhz 72 --places 1 --route-option 1 --show 1
```

The vendor image is under `gowin-route1/place1/impl/pnr/top.fs` in the
build directory. The tested file's SHA-256 was
`93efa50413a3f8111ce9301198e2c6e128b46694357e29ae8cf59660d62d5d14`.
The build script reproduced the tested CPU, board, ROM, palette and Verilog
inputs byte for byte. Recheck timing and the physical board after rebuilding.
Use `--require-timing` for a strict timing gate, which currently fails.
