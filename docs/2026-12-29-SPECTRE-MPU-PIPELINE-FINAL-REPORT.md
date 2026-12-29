# Spectre-MPU pipeline proposal: final report · 29 December 2026

Kind: report. It closes
[the pipeline and second-core proposal](2026-12-26-SPECTRE-MPU-PIPELINE-PROPOSAL.md)
of 26 December. The work is recorded step by step in that page, in
[the M4–M7 report](2026-12-28-SPECTRE-MPU-M4-M7-REPORT.md),
[the staged pipeline plan](2026-12-28-SPECTRE-MPU-STAGED-PIPELINE-PLAN.md)
and [the review of the staged core](2026-12-29-SPECTRE-MPU-STAGED-REVIEW.md).
This page says what was asked, what exists now, what it is worth, and what
to do next.

## The short answer

The proposal asked whether a pipelined processor, and perhaps a second one,
would make QOS on the Tang Nano 20K faster. A pipelined processor does: the
staged core does the desktop's work in about a third fewer clocks than the
multicycle core. A second processor does not fit beside it.

The gain on screen is smaller than the gain in clocks, because every step
of the architecture cost clock rate. The best build in clocks runs at
54 MHz and is slower in seconds than the three-stage core at 72 MHz. The
chip is nearly full, and the clock, not the architecture, is now the limit.

## What exists

| Build | What it is | Runs the desktop on the board at |
|---|---|---|
| `multicycle` | The qualified core and the default during this study. | 72 MHz |
| `pipe` … `pipe7` | Cores that fetch ahead, one to seven steps. Kept on branch `pipe-cores` as well. | `pipe3`: 72 MHz. `pipe7`: 72 MHz on two of three placements |
| `staged` | Front end F1 F2 D with 64 learnt jumps and a 16-entry return stack; back end R X M1 M2 W. | 63 MHz |
| `staged-ports` | The staged core with two ports into the cache (fetch, data) and devices answered in two clocks. | 54 MHz |
| `SPECTRE_CACHE=two` | Two ways of 8 KiB. With `staged-ports`: | 54 MHz |
| `SPECTRE_STORES=keep-hit` | Stores stay in the cache when their line is there. | with `pipe3` and the staged cores |
| `SPECTRE_FAST=cache` | 32 KiB cache from the fast RAM's block RAM. | does not run |

All of them reproduce the multicycle core's retirement trace on the trace
programs (15 for the staged cores), and pass `build.sh sim`.

## What it is worth

Paint time is the desktop's own figure: clocks from an input event to the
painted frame, summed over the four `retained-test` scripts (34 frames).
Clocks an instruction is not used here: three quarters of the desktop's
data accesses are loops that poll the UART and the card, so a faster build
runs more of them and looks better than it is.

| Build | Clock | Paint clocks | Paint time |
|---|---|---|---|
| `multicycle` | 72 MHz | about 150M | about 2.1 s |
| `pipe3` | 72 MHz | 114M to 126M | 1.6 to 1.75 s |
| `staged`, one port, direct cache | 63 MHz | 102.6M | 1.63 s |
| `staged-ports`, direct cache | 54 MHz | 100.6M | 1.86 s |
| `staged-ports`, two-way 16 KiB | 54 MHz | 98.5M | 1.82 s |

The first two rows are from earlier logs of the same scripts; their clock is
taken from the session's notes, not read from the logs.

In clocks the order is the order of the work: each step helped. In seconds
`pipe3` at 72 MHz and `staged` at 63 MHz are level, and the two-port builds
are behind both until they run faster than about 61 MHz.

## What was learnt

1. **Memory costs more than pipeline shape.** The schedule model said so
   before the staged core was built, and the board agreed: the largest
   single steps were the cache answering words as they arrive, the tag path
   cut, and stores kept in the cache.
2. **The clock is lost to a full chip.** The staged builds use 88 to 98% of
   the logic slices. Gowin's slow corner gives 45 to 59 MHz for the same
   netlist from one placement to the next. The deep paths all pass through
   the shared bus answer, and most of their delay is wire.
3. **nextpnr does not time paths through memories.** Several builds that
   passed simulation failed on the board for this reason. Gowin's slow
   corner is the judge; every board run used a Gowin-made bitstream.
4. **A second processor does not fit.** Two multicycle cores exceed the
   part before any pipelining.
5. **Two a clock is not worth building yet.** The study gave 5 to 6% with
   the present memory system.
6. **Devices are polled.** 41% of the desktop's data accesses are UART
   register reads and 32% SPI. Answering them a clock sooner changed no
   paint time. The fix is in the kernel.
7. **A bigger cache has little left to win.** Miss waits are about 1.2% of
   clocks on the desktop. Two ways halve the misses and take 2.5% off paint
   time; 32 KiB fills the chip and loses the clock.
8. **Counters are not free.** Sixteen 32-bit counters are about 1,300 LUTs.
   The test kernel reads them, so a build without them does not start it;
   `staged-ports lean` keeps four and answers zero for the rest.

## Known faults and gaps

- `SPECTRE_FAST=cache`: placed for 54 MHz the best result is 50.7 MHz; on
  the board the kernel starts and then reports an SD card error. Taken for
  timing, not proven. Its 2 KiB of fast RAM repeat through the old 16 KiB
  window, and nothing checks that the boot stack stays clear of the
  uploaded stage.
- The `data_ahead` hint: forcing it true is caught by no test. The review
  argues that it is needed for liveness and names the missing case
  (`store A; load B; load C`).
- `staged-ports` does not start at 63 MHz, `staged` not at 72.
- Terra II has not been run on any staged build. Its last board run was on
  the multicycle build on 22 December.
- `pipe-compare.sh` does not yet run `staged-ports` or the `device` and
  `learnt` programs.
- 45 MHz is not a usable clock: SDRAM fails its test there on a build that
  is good at 54.

## Suggested next steps

In order. The first three aim at the clock, which is where the screen time
is.

1. **DSP mapping checked.** The four CPU partial products already occupy
   four of the 13 DSP multipliers used by QOS. The [follow-up trial](2026-12-29-SPECTRE-MPU-REGISTERED.md)
   packed their output registers and registered the shared bus response.
   One route passed hardware probes at 72 MHz. Slow-corner timing and
   desktop performance remain open.
2. **Take `staged`, one port, back to 72 MHz.** It is the simplest staged
   build and already level with `pipe3`. At unchanged cycle count it would paint in about
   1.43 s at 72 MHz. Registering bus replies adds cycles. Work on the bus-answer paths and
   on area, not on new features.
3. **Then decide on two ports.** Two ports are worth 2% of paint clocks
   over one port at the same clock rate (100.6M against 102.6M), and two
   ways another 2%. Keep them only if they hold the clock that step 2
   reaches.
4. **Stop polling in the kernel.** Wait for the UART and the card on an
   interrupt. This removes work, which no processor change does, and it
   makes clocks an instruction a usable measure again.
5. **Run Terra II.** The handoff scripts and `terra-preview` on `pipe3` and
   on `staged`. Its package is far larger than the cache, so its numbers
   may differ from the desktop's; nothing here says how.
6. **Close the test gaps:** the `data_ahead` case, `staged-ports` in
   `pipe-compare.sh`, the immediate-CSR stall the review found, and a guard
   so that `SPECTRE_FAST=cache` cannot be built for the scene profile.
7. **Leave the 32 KiB cache** until tags can be stored more cheaply (for
   example 64-byte lines, which keep 256 tags a way). It is a redesign of
   the lookup, for about 1% of clocks.
8. **Make a staged build the default** only after it has passed the
   diagnostic, the desktop scripts and the soak on three placements at
   72 MHz, as `multicycle` and `pipe3` did.

Subsequent desktop decision: the [registered one-port build](2026-12-29-SPECTRE-MPU-REGISTERED.md)
became the QOS build default after two full desktop benchmark runs on placement 1,
route option 1 at 72 MHz. The three-placement qualification above remains open.
