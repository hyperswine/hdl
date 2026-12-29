# Spectre-MPU staged core and memory system review · 29 December 2026

Kind: review, no hardware or software changed. Written against `hdl`
`main` at `b2ab627` ("Add Spectre RV32IMAC pipeline, prediction, cache
timing cuts and workload qualification") plus the uncommitted working-tree
changes as of 29 December 2026:
[components/staged-rv32imac](../components/staged-rv32imac/control.fpr),
write-back and dual-port cache modes in
[cache.fpr](../boards/tangnano20k/spectre-mpu/cache.fpr),
SDRAM `lineWrites` in [sdram.fpr](../components/tangnano20k/sdram.fpr),
`withDirectDevices` in [fabric.fpr](../boards/tangnano20k/spectre32/fabric.fpr),
the 2 KiB fast RAM / 32 KiB `wide` cache wiring in
[system.fpr](../boards/tangnano20k/spectre-mpu/system.fpr), and
[build.sh](../boards/tangnano20k/spectre-mpu/build.sh).

This is a static RTL and build-script review; no new simulations or board
runs were executed.

## Summary

The staged core (`F1`/`F2`/`D`/`R`/`X`/`M1`/`M2`/`W`) and memory-system
changes are architecturally sound, and the critical synchronization
boundaries check out cleanly. No silent data-corruption bug was found in
the active configurations, though one open question in the
[staged pipeline plan](2026-12-28-SPECTRE-MPU-STAGED-PIPELINE-PLAN.md)
(`data_ahead`) would deadlock if removed, and several timing/area and
build-gating issues should be addressed before pushing for 72 MHz closure.

## Verified boundaries

- **SDRAM writeback timing (`cache.fpr` + `sdram.fpr`)**: In `sdram.fpr`,
  `col = count - (rcd - 1)` with `rcd = 2` asserts `flushPush` for word 0
  on cycle `k + 2` after `flush_ack`. In `cache.fpr`, `flush_step`
  advances from 0 on `flush_ack`, giving one clock for the block RAM read
  and one for `flushOutReg`, so `flush_word` presents word `n` on cycle
  `k + n + 2` even when `flush_ack` asserts on the first cycle of
  `flushing`.
- **Two-port BRAM collision safety (`cache.fpr`)**: In `ports` mode
  (`RD_COLLISION_X_MASK = 2'11` on each `DPX9B` lane), `stale` includes
  both `update` and `land`, preventing Port A or Port B from answering
  from a lookup that overlapped a landing store. During burst fills,
  `sighted` masks `ripe` and `side` on Port A during `strobe`, while Port
  B's `sideB` (different set) and `ripeB` (beat already recorded in `got`)
  cannot collide with the current burst write column.
- **AMO operands and RAS recovery (`components/staged-rv32imac/control.fpr`)**:
  For `serial` instructions, `xLoad` stays low while M1 holds a serial
  instruction, so `xInsn` remains intact through `m1Prep` and `follow srcB`
  captures any in-flight `rs2` into `bReg` before `amo_data` is latched.
  For the return stack, `keptTop` and `keptCount` update on the retiring
  `flush` cycle and restore `stackTop`/`stackCount` one cycle later while
  the fetch queue is guaranteed empty (`pop == 0`).
- **Bank 3 write-through boundary (`cache.fpr`)**: `local` excludes bank
  3 (`addr[22:21] == 3`), so stores to bank 3—including its cached
  320 KiB tail—always take `through` (never `kept`) and drain to SDRAM
  before any device launch (`fabric_valid` gates `device` on
  `inv pending.current`).

## Correctness and edge-case findings

### 1. Do not drop `data_ahead` (`cache.fpr`, `staged-rv32imac/control.fpr`)

The [plan document](2026-12-28-SPECTRE-MPU-STAGED-PIPELINE-PLAN.md)
left open whether `data_ahead` can be removed, because forcing it high
passed the 15 trace programs and `cache_tb.v`.

Keeping it is required for liveness. In `cache.fpr` (`ports` mode):

```text
look = mux (both bus_valid (inv data_ahead)) word data_look
```

If M1 cannot answer on its first clock—for example, because `fresh` is
low from a preceding store's `land` bubble, or because of a cache miss—and
X simultaneously holds a memory instruction to a different address,
forcing `data_ahead = 1` permanently steers `look` to `data_look` instead
of M1's `word`. `seen` then never matches `word`, `settled` stays low,
and M1 deadlocks. The current tests did not trip this because they did
not hold a conflicting X address across a stale M1 lookup.

**Recommendation:** Keep `data_ahead` and add a directed test sequence
(`store A; load B; load C`, where `load B` enters M1 during `A`'s `land`
cycle while `load C` sits in X) to `cache_tb.v` or `torture.py`.

### 2. False stall on immediate CSR instructions (`components/staged-rv32imac/control.fpr` L410)

`xUsesA` is set for every opcode except `LUI` (55), `AUIPC` (23), and
`JAL` (111), which leaves `xUsesA = 1` for `SYSTEM` (115), including
`CSRRWI`, `CSRRSI`, and `CSRRCI`. Those instructions encode a 5-bit
immediate (`zimm`) in bits `[19:15]` rather than `rs1`. Because `serial`
waits for `arrived` (`srcA == 0`), an immediate CSR whose `zimm` happens
to match an in-flight destination register stalls 1–2 cycles
unnecessarily.

This is harmless for correctness. Narrowing `xUsesA` to exclude
`both (is sOp 115) (H.bit 14 staged.current)` removes the false stall.

### 3. `SPECTRE_FAST=cache` (`wide`) is permitted under `build.sh sim`

In [build.sh](../boards/tangnano20k/spectre-mpu/build.sh) (L119–124),
`SPECTRE_FAST=cache` is gated only on `cache_arg = two-keep-hit-ports`,
which is allowed for `qos`, `qos-sd`, `sim`, and `torture`. Running
`build.sh sim` compiles the 12 KiB `scene` firmware into `fast_ram`,
which `wide` shrinks to 2 KiB (`fastBits = 9` in
[system.fpr](../boards/tangnano20k/spectre-mpu/system.fpr), aliased
eight times across the 16 KiB window). Any simulation bench executing
that firmware under `SPECTRE_FAST=cache` will silently overwrite its own
code or stack.

## Timing and area risks

### 1. Distributed-RAM tag growth in `wide` (32 KiB) mode (`cache.fpr` L129, L440)

Raising `lineBits` from 8 to 9 doubles all four distributed-RAM tag
arrays (`cache_tags`, `other_tags`, `fetch_tags`, `fetch_other_tags`)
from `256 × 12` to `512 × 11` (22,528 bits total = 384 `RAM16S4`,
~1,536 LUT4s plus 32:1 output mux trees, roughly 3,000+ LUT4s), in
addition to 512-deep `replacement` and `replacement_b`.

On a part already at 89–90% slice utilization where routing length is
blocking 63/72 MHz closure, this adds substantial congestion on the
tag-read path for a small ceiling: board counters on the desktop scripts
put all cache misses combined at roughly 6% of total clocks.

### 2. LUT multipliers behind forwarding muxes (`components/staged-rv32imac/control.fpr` L457–460)

Because [gowin_map.py](../tools/spectre-mpu/gowin_map.py) runs
`synth_gowin -nodsp`, the four 16×16 partial multipliers (`mulLL`,
`mulLH`, `mulHL`, `mulHH`) synthesize into LUTs directly behind the
4-way forwarding muxes `a` and `b` in X.

In the QOS profile (`dsp=13` in `build.sh`), 35 of the GW2A-18C's 48
`MULT18X18` blocks are unused. Mapping the CPU multiplier onto 4 DSPs
(instead of `-nodsp` LUT fabric) would simultaneously reduce slice
utilization below the routing cliff and shorten X's critical path.

### 3. Single-cycle device decode in `withDirectDevices` (`fabric.fpr` L81–88, `platform.fpr` L27–30)

Eliminating the fabric's request register cuts UART and SPI accesses
from 3 clocks to 2 (high impact given 73% of desktop data accesses are
UART/SPI polls), but chains `bus_valid` → `cache.fabric_valid`
(`pending & device`) → `other`/`deny`/`inRegion` decode → all 7
peripheral `select_*` lines → the 7-way 32-bit `reply` mux → `answer`
register into one clock. Check this path in `gowin_timing.py` when
evaluating `staged-ports` builds so a fabric path is not misattributed
to the core.

## Test and repository hygiene

- **Hardcoded personal path in `build.sh` (L173)**:
  a personal default for `OSS_CAD_SUITE` was still present in the
  working tree on `main` (not only on `pipe-cores`). Removed on
  29 December: the default is now the suite that `yosys` on the PATH
  belongs to.
- **Coverage gaps in `tests/spectre-mpu/pipe-compare.sh`**: The CPU loop
  omits `staged-ports`, and the default `TORTURE_SEEDS` (`predict 1 2 3`)
  omits the new `device` and `learnt` directed seeds.

## Suggested next steps

1. Map `staged-rv32imac`'s multiplier to 4 of the 35 unused QOS
   `MULT18X18` DSPs and re-run the 5-placement Gowin timing sweep to see
   how much LUT relief buys back toward 72 MHz.
2. Benchmark `staged-ports` + `withDirectDevices` with the direct or
   16 KiB two-way cache before committing to `wide` (32 KiB).
3. Keep `data_ahead`, add the `store A; load B; load C` deadlock case,
   and add `staged-ports` plus `device`/`learnt` to `pipe-compare.sh`.
4. Fix the `xUsesA` immediate-CSR stall, guard `SPECTRE_FAST=cache`
   against `scene`/`sim`, and remove the hardcoded `OSS_CAD_SUITE`
   fallback path in `build.sh`.
