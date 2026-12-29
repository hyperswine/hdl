# Spectre MPU M4–M7 qualification report

28 December 2026 · Tang Nano 20K · QOS Native · 72 MHz · 1024 × 600 HDMI

**Keep the 72 MHz multicycle core as the default.** The experimental
pipe7 core ran the desktop at **0.3372 IPC overall** and **0.3660 IPC
after startup** on a working Gowin image. It missed the 0.5 IPC target.
One of three nextpnr seeds repeatedly failed an allocator test. No
single tested mapping passed all five vendor placements.

The starting HDL revision was `b2ab627` on `main`. The subsequent
implementation, tests and this report are local changes. The
[pipeline proposal](2026-12-26-SPECTRE-MPU-PIPELINE-PROPOSAL.md)
contains the full experiment history. Work stopped at the requested
time limit. The goal timer already showed 4 h 52 min when the 4 h
30 min limit was checked.

## What worked

| Milestone | Evidence | Remaining limit |
|---|---|---|
| M4 · Board qualification | The 16-cut Gowin placement 0 passed 39 diagnostics, four forwarding tests, split readback, classifier, nine scripts and an 8,192-frame soak. Its SD counterpart booted successfully. | Open. Placement 4 failed timing and nextpnr seed 1 failed the classifier. |
| M5 · Data access | Two posted stores with youngest matching full-word forwarding ran in the combined design. Cache checks covered response selection and queue invariants. | The combined result does not isolate the queue’s benefit. Data waits still cost 0.895 cycles per instruction overall. |
| M6 · Execution overlap | Selected integer operations retire on the execute edge with operand forwarding. Retirement comparisons included faults and traps. | Loads still serialize consumers. Retiring on memory acknowledgement missed timing. |
| M7 · Prediction and fetch | The two-bit direction predictor and eight-entry return stack ran together. The directed return test fell from 26,631 to 26,462 simulated clocks. | Fetch starvation still cost 0.476 cycles per instruction overall. The directed test does not establish a desktop speedup. |

## Desktop measurements

The counter run used a RAM-loaded instrumentation kernel and installed
SD apps. IPC is the sum of retired instructions divided by the sum of
elapsed clocks. The four-script counter run and the nine-script functional
suite were separate. The rows below overlap and should not be added.

| Counter window | Instructions | Clocks | IPC | Clocks to save for 0.5 IPC at fixed work |
|---|---:|---:|---:|---:|
| All 20 presentations | 1,116,633,615 | 3,311,622,648 | 0.3372 | 1,078,355,418 |
| After first presentation | 214,497,877 | 586,030,153 | 0.3660 | 157,034,399 |
| Main | 23,347,878 | 85,545,795 | 0.2729 | 38,850,039 |

Reaching 0.5 IPC requires **32.6% fewer clocks** across the full run
at fixed work. That would consume 70.4% of the combined data and
fetch wait clocks if all savings came from those states. Moving LW
and store retirement to acknowledgement saved just 951 of 209,923
simulation clocks. That trial reached only 55.52 and 51.62 MHz at
the slow corner. Keep the registered response boundary.

The functional suite produced 60 presentations plus 16 from four
extra Files replays. Median End/Home input-to-flip latency was
109.0 ms across 20 inputs. Eight consecutive 1,024-frame blocks
matched signature `47a4da84` with zero missed lines, wrong frames
or discontinuities. The separate SD image verified CRC `c6a3f346`
and returned three expected frame hashes. These were telemetry
checks. No visual inspection of the panel was recorded for this run.

## Why qualification remains open

Gowin route option 1 with the five-input LUT bound and 16 priority
cuts reached 72.137, 75.238, 75.238, 73.237 and 67.264 MHz on
placements 0 through 4. Options 1 and 2 produced identical configuration
payloads. Placement 4 had 130 core setup violations. Each of the 18
explicit cut budgets missed at least one tested placement. The sweep
stopped early on failing candidates.

The nextpnr images were independently routed. Their frequency estimates
exclude some RAM and multiplier paths. All three matched the reference
I/O sites, passed 39 diagnostics each and received classifier CRC
`a9686417`. The estimates alone did not predict reliable execution.

| Seed | Estimated MHz | Classifier | Desktop scripts | Reduced allocator test |
|---|---:|---|---|---|
| 1 | 99.97 | Failed on three loads | Skipped | Trapped twice with identical detailed output |
| 2 | 93.26 | Both digests matched | 9/9, 61 presentations | Passed |
| 3 | 101.53 | Both digests matched | 9/9, 60 presentations | Passed |

The full classifier trapped once at `0x800003f8` in `insert_free`
on a misaligned store to `0x5b`. Two other loads produced garbled
heap errors. The [reduced probe](../tests/spectre-mpu/heap.S)
preserves the original instruction locations. Seed 1 twice reached
the same store on the first iteration, before explicit cache eviction.
The handler read `s1 = 0xfffffffc` where the probe expected
`0x80004400`. Adding the store offset of 28 gives `0x18`, matching
the reported access fault. The full and reduced failures have different
trap causes. The underlying defect remains unproven.

## Follow-up: seed 1 is a timing fault

Added later on 28 December. Each seed's routed design was packed
again with only the system PLL changed, and the detailed allocator
probe was loaded twice at each clock (MHz).

| Seed | 54 | 63 | 67.5 | 70.2 | 72 | 75.6 | 81 |
|---|---|---|---|---|---|---|---|
| 1 | pass | pass | pass | pass | trap | | |
| 2 | | | | | pass | pass | fail |
| 3 | | | | | pass | pass | no answer |

Seed 1 fails between 70.2 and 72 MHz, so the defect is a slow path
that nextpnr does not report, not logic. Seeds 2 and 3 fail between
75.6 and 81 MHz: they pass at 72 MHz with 5 to 12 percent to spare.
The path was not located. The
[proposal](2026-12-26-SPECTRE-MPU-PIPELINE-PROPOSAL.md) has the
details under "The seed 1 failure is a timing fault".

## Next test and handoff

Steps 1 and 2 below were written before the follow-up above. In their
place: register the memory outputs that feed the control unit, then
repeat the clock sweep and require a pass at 81 MHz on all three seeds.

1. Follow the [board instructions](../boards/tangnano20k/spectre-mpu/README.md)
   for `heap.sh` in detail mode. Require CRC `3f610b06` and `HEAP PASS`.
   Preserve the failing image and instruction layout.
2. Compare incoming a0, the compressed move to x9, its writeback and
   the later x9 read at the store. Establish where the value first
   diverges before changing the allocator or the cache.
3. Repeat the reduced test, classifier and desktop suite on all three
   seeds. Require one mapping to pass the full vendor timing gate before
   considering a default change. Then measure fetch and data overlap
   with the same counter kernel.

The last restore reached `Spectre windows ready` and confirmed HDMI
off. The experiments used volatile FPGA loads and left the SD card
and flash unchanged.
