# Spectre-MPU on Tang Nano 20K • pipeline and second-core proposal

26 December 2026 · Proposed · QOS at 72 MHz, 1024 × 600 HDMI active

**Build one in-order RV32IMAC pipeline first.** Keep the current CPU selectable. Measure a sequential front end and a 64-entry two-bit direction predictor on the same pipeline. Try an independent worker core after the primary CPU routes. A second full QOS hart would also need shared-memory correctness, interrupt routing and OS work.

**28 December board update.** A fourth Gowin image passed the nine
scripts and 8,192-frame check. It reached 0.3372 IPC overall,
0.3660 after startup and 0.2729 on Main. Its SD counterpart booted
and verified the installed card. Changing the mapping closed placement
0 but lost placement 4. M4 remains open. Keep the multicycle default.
See the [mapping sweep](#priority-cuts-and-reproducible-placement-0)
and the [load and store trials](#retiring-on-the-data-acknowledgement).
The 16-cut nextpnr seeds 2 and 3 passed all nine scripts. Seed 1
failed a [reduced allocator test](#a-repeatable-store-failure-at-800003f8)
on the first iteration.

**27 December board update.** Three distinct timing-passing Gowin
images ran the 72 MHz desktop at 0.3371–0.3373 IPC overall and
0.3650–0.3659 after startup. All three passed the nine scripts and
8,192-frame scanout check. The 0.5 goal and M4 remain open. Gowin
placement 0 missed timing. One of the three standard nextpnr pipe7
seeds stalled on desktop input and a different routing recipe failed
on all three seeds. Keep the multicycle default.
[See the board measurements](#distinct-timing-router-configurations)
and [split-instruction test](#trap-readback-with-fixed-routing).

## Where the cycles go today

The board [CPU entry point](../boards/tangnano20k/spectre-mpu/core.fpr) selects `Core.modulesConfigured True True Board.emit`. The [controller](../components/improved-rv32imac/control.fpr) sequences FETCH → DECODE → OPERAND → EXEC → RETIRE for a simple instruction with a one-cycle fetch hit. The operand and multiplier timing cuts help frequency, but only one instruction advances at a time. Five cycles at 72 MHz gives an ideal 14.4 million such instructions per second. This arithmetic excludes split fetches, data accesses, long operations and stalls.

The [unified 8 KiB cache](../boards/tangnano20k/spectre-mpu/cache.fpr) looks up the next PC during retirement. That idle slot disappears with overlap. Other read hits take two clocks. An eight-word fill returns the requested word early, and a one-entry write buffer drains before device access. Reusing the bus without changing fetch scheduling could leave most of a pipeline empty. Measure accepted fetches per cycle before investing in a larger predictor.

### Measured on the board (26 and 27 December)

The paragraphs above argue from the state list. The current CPU now has a build option with twelve counters ([perf.fpr](../components/improved-rv32imac/perf.fpr), `SPECTRE_PERF=1`, [board README](../boards/tangnano20k/spectre-mpu/README.md)), and a QOS desktop was run on it at 72 MHz: four scripts, zero scan misses. The record is in QOS, `docs/2026-12-26-SPECTRE-MPU-WHERE-CLOCKS-GO.md`.

| Code | Clocks an instruction | State machine | Fetch | Data | Multiply, divide |
| --- | ---: | ---: | ---: | ---: | ---: |
| Main (shell app) | 7.09 | 4.00 | 1.87 | 1.20 | 0.02 |
| Files | 7.01 | 4.00 | 1.72 | 1.29 | 0.01 |
| Clock | 7.39 | 4.00 | 1.99 | 1.37 | 0.03 |
| Graphics service | 6.56 | 4.00 | 1.22 | 1.12 | 0.21 |
| Other kernel actors | 5.70 | 4.00 | 1.10 | 0.60 | 0.00 |

* **The premise holds.** Four clocks of every instruction are decode, operand, execute and retire. Waiting on memory is the smaller part: 9 to 12% of an app's clocks wait in fetches and about 10% in data accesses.
* **What a pipeline does not remove.** App code misses the cache on 25 to 39 fetches per 1,000 instructions and waits about 25 clocks each time. A 32-bit instruction straddles two words on 8 to 10% of app instructions and on almost none in the kernel (why was not looked at). A data access takes 4.8 clocks on average in apps against 2 for a hit.
* **The trace model's fill cost is low.** The model below charges eight clocks a fill. The board says about 25 for a fetch fill in app code. Rerun the model with the measured figure before quoting its IPC.

| Code | Conditional branches per 1,000 | Taken | Direct jumps per 1,000 | Indirect jumps per 1,000 | Redirects per 1,000 |
| --- | ---: | ---: | ---: | ---: | ---: |
| Main | 172 | 42% | 48 | 56 | 176 |
| Files | 165 | 45% | 38 | 70 | 183 |
| Clock | 159 | 46% | 36 | 66 | 175 |
| Graphics service | 236 | 53% | 27 | 30 | 182 |
| Paint: compare tiles | 261 | 10% | 24 | 0 | 49 |
| Paint: emit commands | 215 | 78% | 13 | 2 | 181 |

A redirect here is a taken branch or any jump: what a front end that fetches straight on gets wrong.

* **About 0.35 clocks an instruction go to redirects** in a sequential pipeline at this page's two clocks each. Taken branches are 40% of them in apps (72 to 75 per 1,000), so a perfect direction predictor could win back at most 0.15 clocks an instruction there.
* **Indirect jumps cost as much as taken branches in apps**, and the two-bit table does nothing for them. FP-RISC code returns and calls through registers 56 to 70 times per 1,000 instructions. A small return-address stack is worth an A/B run next to the direction predictor.
* **Arithmetic from these figures, not a measurement:** if a hit costs one clock in F and none extra in M, and misses, splits and redirects cost what they cost now, Main would run at about 2.9 clocks an instruction (1 + 0.87 fetch wait + 0.70 data wait + 0.35 redirects) against 7.09. More than half of that remainder is the cache, so the fetch path decides whether the pipeline reaches the 1.5× target with room or far past it.

The counter build's CPU RTLIL is not the one named under "Capacity experiment": the control module has more outputs. The qualified build differs from it by one unused input pin.

Keep 72 MHz fixed. The [clock study and its December 26 follow-up](2026-12-25-SPECTRE-MPU-CLOCK-CEILING.md) record three successful diagnostic runs on `cut5-72` and nine desktop scripts passing across three 81 MHz placements after the register-file change. Only one of three 90 MHz placements passed diagnostics despite all three estimates exceeding 104 MHz. RAM, DSP and pad paths need independent checks. Revisit 81 MHz separately after throughput improves.

## Capacity experiment

Working tree based on `bc85b2e`, including local timing cuts. Regenerating `core.fpr` and `system.fpr 72 1010 2 direct` under [the board directory](../boards/tangnano20k/spectre-mpu/) reproduced the local `build/spectre-mpu/cut5-72` CPU and board RTLIL byte for byte. CPU SHA-256 `5eedda6ebdd491f9b08708fb9d6de85a7605988b66fdfc5cffb71a07bae1a73c`. Use that snapshot when comparing results.

| Resource | Device | Current QOS packed | QOS + worker packed | Increase |
|---|---:|---:|---:|---:|
| LUT4 | 20,736 | 10,983 | 16,600 | 5,617 |
| DFF | 15,552 | 5,168 | 6,425 | 1,257 |
| ALU | 15,552 | 3,264 | 4,114 | 850 |
| RAM16SDP4 | 648 | 32 | 64 | 32 |
| BSRAM | 46 | 42 | 44 | 2 |
| MULT18X18 | 48 | 13 | 17 | 4 |

Compare the same nextpnr utilization table after packing in both `route.log` files. The baseline's final `timing.json` counts 10,472 LUT4s and 4,976 DFFs after routing and reports 91.51 MHz for the main clock.

**Two existing CPUs fit in this reduced experiment.** With Yosys 0.63+49 (95d738edc-dirty), seed 3 routed with 15,312 LUT4s, 6,043 DFFs, 44 BSRAMs and 17 multipliers. The main clock estimate changed from 63.03 MHz at placement to 103.64 MHz after routing. With the baseline Yosys 0.72+post, the same seed routed with 15,558 LUT4s, 6,041 DFFs, 44 BSRAMs and 17 multipliers. Its estimate went from 61.85 to 103.90 MHz. Both passed nextpnr’s 72 MHz check.

Both probes and the original board build warned about partial dedicated routing for the pixel clock. Do not interpret the higher estimated frequency as a speedup. These are separate placements and nextpnr has timing coverage gaps. No worker was executed on silicon.

The optimistic probe adds another **current multicycle CPU** and 4 KiB of private RAM, retaining the primary cache, display and GPU. No pipeline, mailbox, second cache, software boot or shared arbitration is included. Unused ports can optimize away. The nominal 4,136 remaining LUT4s at packing are an upper bound from one resource column. Carry chains, wide muxes and distributed RAM constrain the same fabric. Only two RAM blocks remain. A second 8 KiB cache would require at least four blocks for data alone.

The [build profiles](../boards/tangnano20k/spectre-mpu/build.sh) matter. The full scene build already requires 45 multipliers. Another four would take it to 49 of 48. Use an iterative multiplier or give up a graphics lane before trying that combination. Do not extrapolate the QOS numbers to the scene build.

## Proposed processor boundary

Add `components/pipelined-rv32imac/` alongside the reference. Share instruction expansion, ALU functions, divider and machine semantics where their timing contracts permit. Keep [system composition](../boards/tangnano20k/spectre-mpu/system.fpr), [bus descriptions](../boards/tangnano20k/spectre-mpu/buses.fpr) and [address map](../boards/tangnano20k/spectre-mpu/soc.fpr) authoritative. Select named configurations at elaboration so each build contains only the requested hardware.

| Proposed profile | Primary | Conditional prediction | Worker |
|---|---|---|---|
| `qos` (unchanged default) | Multicycle | None | None |
| `qos-pipe` | In order | Fall through | None |
| `qos-pipe-bht` | Same pipeline | Two-bit | None |
| `qos-worker` | Winning primary | As measured | Private scratchpad |

### One instruction issued per cycle at most

| Stage | Work and registered handoff |
|---|---|
| F | Two aligned word slots with addresses and fault flags. Assemble a 16- or 32-bit instruction, including a word-straddling instruction starting at address 2 mod 4. Keep unused halfwords. |
| D | Expand RVC, retain original bits, PC and length, register decoded register indices, form direct targets and choose the predicted next PC. |
| X | Consume forwarded operands, resolve control flow, compute ALU result or effective address. Hold long operations until ready. |
| M | Own the data request through acknowledgement or fault. Pass non-memory results through. |
| W | Retire once, record the actual next PC, update counters, register writeback and train prediction. |

Use valid bits and local backpressure. Preserve the registered operand boundary from the current design. If RAM read, bypass and ALU form a long path, split operand capture into a sixth stage and measure its redirect penalty. Never chain cache lookup, expansion, target add and a fresh memory request in one clock.

* **Fetch bandwidth.** First multiplex fetch and data through the current registered bus. Give older data priority at transaction boundaries. Hold request fields stable until completion. Use `fetch_pc` to look ahead on available cache cycles. If a hot straight-line loop starves, measure a pipelined hit lookup or a small instruction line buffer before adding a separate cache.
* **Speculation.** Permit early reads only from explicitly side-effect-free executable regions. Block device fetches before issuing them. Mark an outstanding wrong-path response discarded until it arrives, even across repeated redirects. Drop its faults as well. Drain writes and invalidate prefetched words on FENCE.I. Test code replacement across a line fill.
* **Dependencies.** Forward the youngest older matching producer to both sources, including branch operands, store data and JALR. Stall if that producer is unready. Preserve x0. The [register file](../components/improved-rv32imac/registers.fpr) writes one cycle after retirement. Latch rd, enable and value together and bypass that pending write even if the validity bitmap still reads zero.
* **Precise effects.** Oldest fault wins over younger redirects. Flush younger slots on a trap or misprediction. Issue stores, device reads, atomics and graphics commands only when no older instruction can still annul them. Once accepted, complete before taking an interrupt. Hold instruction and operand with the graphics token and pulse `ext_retire` exactly once. Serialize CSR changes, MRET, WFI, fences and LR/SC/AMO initially. Retire neither a fault nor a bubble. Take interrupts at a clean boundary with the next architectural PC.

## Two-bit prediction

Use 64 untagged saturating counters indexed by `PC[6:1]` so compressed branches two bytes apart can differ. States 0–3 mean strongly fall through, weakly fall through, weakly taken and strongly taken. An invalid entry behaves as 1. Predict taken at 2 or 3. Increment on taken, decrement otherwise, clamping at the endpoints.

Read direction alongside decode. Only legal conditional branches use it. Compute PC-relative targets from the expanded immediate and fall-through from the original length. Both pipeline variants predict direct JAL to its target and wait for X on indirect jumps. Start without a target cache or return stack. Record cycles lost to indirect jumps separately.

Carry index, predicted direction and predicted next PC with the instruction. X compares **actual and predicted next PC** to decide recovery. Count direction misses separately even if the target equals fall-through. Update once at retirement using the latest counter at that index, including aliased branches. Forward a simultaneous update to a matching lookup. A stall cannot repeat training. Killed and trapping branches never train.

For a cold loop with nine taken back edges and one exit, a sequential predictor misses nine times. With no aliasing and each update visible before the next lookup, this table misses on the first back edge and the exit. Seven avoided redirects save seven times the measured recovery penalty. Waiting for decode to produce a target can still cost a cycle on every correctly predicted taken branch. Measure that gap before adding a target cache.

A standalone Yosys trial with independent lookup and update indices, a resettable valid bitmap and same-index forwarding used 8 RAM16SDP4, 64 DFFRE, 7 ALUs and 273 LUT1–4 cells before packing (29/4/74/166 respectively). This excludes the target adder and recovery logic. If timing suffers, compare 32 entries or a reset sweep that initializes the counters before fetch. Measure the whole build each time.

## Dual issue on real RV32 traces

The initial measurements below use older binaries and capped traces. See the [fresh RV32 comparison](#rv32-field-worker-experiment) for the compiler experiment.

**Keep single issue as the first implementation.** An extra integer lane saved enough cycles to raise throughput by roughly 8–15% at equal frequency in the eight-cycle refill model. Only Collections reached 1 IPC there. The proposed pairing rules alone limit even stall-free throughput to about 1.10–1.22 IPC on these traces. Budgeting for 1.5 IPC would require a different design or instruction mix.

### Same trace, two issue widths

Both columns include the same cache, prediction and long-operation costs. Gain is dual IPC divided by single IPC minus one. The last column removes all stalls and counts only greedily formed issue groups. It describes this pairing policy.

| Workload | Instructions | Single IPC | Dual IPC | Gain | Dual without stalls |
|---|---:|---:|---:|---:|---:|
| QOS process setup | 5,000,000 | 0.5318 | 0.5791 | 8.9% | 1.186 |
| QOS process test | 2,000,000,000 | 0.7835 | 0.8446 | 7.8% | 1.102 |
| QOS ABI check | 28,643,468 | 0.7214 | 0.8295 | 15.0% | 1.222 |
| FP-RISC classifier | 2,000,000,000 | 0.7383 | 0.8423 | 14.1% | 1.207 |
| FP-RISC collections | 12,402,366 | 0.9130 | 1.0039 | 10.0% | 1.112 |
| FP-RISC numeric | 106,717 | 0.5491 | 0.6036 | 9.9% | 1.204 |

The first two rows overlap. The short window includes QOS file and process setup. The longer window spends much of its time in `slowproc` and `lingerproc` modular sums. The other QOS test checks rejection of an RV64 process on RV32. These kernels exercise actual QOS code under virt32. They do not measure the HDMI desktop. Averaging all instructions together would let two long windows dictate the answer.

### Which changes matter?

* **Memory pressure.** In the first five million QOS instructions the model saw about 85 cache fills per thousand instructions. Dual issue reached 0.958 IPC with all hits, 0.722 at four additional cycles per fill, 0.579 at eight and 0.415 at sixteen. Adding one more stall per ordinary load/store at eight cycles drops it to 0.479. Halving the fill penalty improved single-issue IPC to 0.650, ahead of dual issue at eight cycles.
* **Pairing flexibility.** Allowing ALU then memory as well as memory then ALU gained at most 0.011 IPC beyond asymmetric dual issue. Start with a simple second ALU if the frequency budget allows it. Numeric executed 1,489 divides or remainders, costing 46,159 extra cycles in this model. A second ALU cannot hide that serialized work.
* **Clock tradeoff.** At 72 MHz the classifier projects about 53.2 versus 60.6 million instructions per second. The dual-issue design must sustain about 63.1 MHz to break even there and roughly 66.8 MHz in the long process test. At 72 MHz single issue, improving instruction delivery may be cheaper than a four-read, two-write register file and wider bypass logic. Measure the single-issue stalls and route the register file before committing to dual issue.

### Model and limits

[The replay tool](../tools/spectre-mpu/issue/replay.cpp) reads dynamic PCs, RV32IMAC instruction bits and memory addresses from a [QEMU plugin](../tools/spectre-mpu/issue/trace.c). It estimates issue cycles on the observed path. QEMU execution callbacks approximate retirement. The final record supplies the next PC. The tool skips a repeated self-jump at shutdown. No QEMU host timing is used to calculate IPC.

* Greedily pair adjacent, sequential instructions in order. Lane 0 may pair an ALU op, load or store with an integer ALU op in lane 1. Reject same-pair read-after-write and write-after-write conflicts except x0. Read-before-write is allowed. No pairing across control flow. A dependent use in the next group after a load or multiply waits one cycle or loses its second slot. Other ALU results forward immediately.
* Use 64 two-bit counters initialized weakly not taken, indexed by `PC[6:1]`. Infer direction from the following PC and train immediately. Charge two cycles per wrong direction, indirect jump or unexpected non-branch redirect. Correctly predicted direct targets are ready for free. Add 31 cycles per divide/remainder, two per atomic and one per system instruction or fence.
* Model an initially empty unified 8 KiB direct-mapped cache with 32-byte lines and no write allocation. Touch instruction then data lines in program order. The central estimate charges eight additional cycles per fill, an assumption for sensitivity testing. Hits have sufficient bandwidth to feed both lanes. The `shared` variant adds one cycle per load/store. Neither variant models the current bus cycle by cycle. Device addresses below `0x80000000` bypass the model cache without extra device latency.
* Costs add without overlap. There is no wrong-path cache pollution, delayed predictor training, SDRAM arbitration, GPU traffic, finite fetch queue, store-buffer drain or elapsed WFI time. The estimates can be optimistic about bandwidth and pessimistic about hiding latency. Validate against RTL and hardware counters before forecasting application speed.

### Reproduction and validation

Run [run.sh](../tools/spectre-mpu/issue/run.sh) from the HDL root with a symbol-bearing RV32 ELF. Requires QEMU plugin API 7, GLib headers, pkg-config, C/C++17 compilers and RISC-V nm. [check.py](../tools/spectre-mpu/issue/check.py) checks hand-counted dependencies and compressed pairs. Output order is single, asymmetric dual, then dual with either memory position. [Recorded counters](../tools/spectre-mpu/issue/results.txt) include refill sensitivities. QEMU device scheduling can shift the counts slightly.

~~~sh
python3 tools/spectre-mpu/issue/check.py
sh tools/spectre-mpu/issue/run.sh "$FP_ELF"
ROWS=5000001 sh tools/spectre-mpu/issue/run.sh "$QOS_ELF" -icount shift=2,sleep=off \
  -drive file="$QOS_DISK",if=none,format=raw,snapshot=on,id=hd0 \
  -device virtio-blk-device,drive=hd0
~~~

Start at `fpr_fn_main` on one hart. Default limit is two billion instructions plus one lookahead record. The classifier and long process run hit this limit. The guest continued to completion. Collections, Numeric and the width test fit in the window.

* FP-RISC used existing `build/tangnano20k-examples/qemu/*/base.elf` binaries with manifest revision `b63ab5a2`. Numeric and Collections exited successfully. All ten classifier iterations returned train/test digests 354774 and 434626.
* QOS `cfe45e57` used its pinned FP-RISC `d8fd5d31`, `HARTS=1` and the RV32 build recipes from `tools/native-image-check.sol`. Both `nativeimage` and `nativewidth` reported HOLDS with the virtual clock. An earlier wall-clock run under full tracing timed out reclaiming the lingering process. The virtual clock decouples guest timers from tracing overhead. Its tick rate does not represent the FPGA clock. Two other attempts were excluded. `nativerefusal` stopped at the TimedRpc prototype check. `inboxproc` failed to link its Inbox.address helper.

## RV32 field-worker experiment

**Keep the optimization enabled for RV32 Base and QOS.** A recursive function that passes a fresh record each time can pass its fields as ordinary arguments instead. This removes repeated allocation in the two record tests. It does little for the larger workloads measured here. Keep single issue as the first hardware milestone.

The table compares fresh builds with `FPR_NO_FIELD_WORKERS=1` and the default, in that order. A single number means both builds gave the same value. Dual means the asymmetric ALU lane. All IPC and cycle figures use the eight-cycle refill assumption above. The [full counters](../tools/spectre-mpu/issue/rv32-fields.txt) include instruction counts, issue groups, other refill costs, ELF hashes and the alternate lane policy.

| Workload | Instructions off → on | Single IPC off → on | Dual IPC off → on | Dual cycles off → on |
|---|---:|---:|---:|---:|
| QOS first 5M | 5,000,000 | 0.5318 → 0.5473 | 0.5791 → 0.5976 | 8,633,360 → 8,367,234 |
| QOS process test | 3,125,942,007 → 3,126,172,976 | 0.7805 → 0.7810 | 0.8358 → 0.8364 | 3,740,030,244 → 3,737,850,788 |
| QOS ABI check | 28,630,610 → 28,622,470 | 0.7216 → 0.7246 | 0.8298 → 0.8337 | 34,503,722 → 34,330,016 |
| Classifier ×10 | 2,065,990,563 | 0.7471 | 0.8557 | 2,414,255,155 |
| Collections | 10,849,154 | 0.9006 | 0.9575 | 11,330,702 |
| Numeric | 100,180 | 0.5437 | 0.5973 | 167,723 |
| One-field record | 6,425,262 → 452,737 | 0.8345 → 0.9943 | 0.9582 → 1.0652 | 6,705,321 → 425,033 |
| Three-field record | 6,675,743 → 512,229 | 0.8345 → 0.9955 | 0.9536 → 1.0798 | 7,000,216 → 474,358 |
| Meters constructor | 12,596,644 → 6,464,781 | 0.8240 → 0.8251 | 0.9478 → 0.9451 | 13,290,187 → 6,839,978 |

### What changed

* **Records.** Across 10,000 iterations the one-field loop went from 10,004 allocation requests to two. The three-field loop went from 10,003 to one. Their dual-issue cycle counts fell by 93.7% and 93.2%. The Meters constructor still allocated, going from 20,059 to 10,021 requests. Its IPC fell slightly even though it finished in 48.5% fewer cycles. These are deliberately favorable small tests.
* **FP-RISC applications.** The linked loadable bytes were identical across settings for each of the three applications, verified with `objcopy -O binary`. The compiler generated workers in library code, but none changed those final machine images. The classifier still gains about 14.5% moving from single to dual issue at equal clock. Do not credit changes relative to the earlier compiler or capped traces to this optimization.
* **QOS.** The first 5M instructions took 3.1% fewer dual cycles. Over the complete process test the difference shrank to 0.06%, too small to claim a practical speedup. The long run spent about 806 million penalty cycles on division and remainder alone. The process kernel contains 12 field-worker entry points with the pass enabled and zero with it disabled. Text grew from 694,110 to 695,862 bytes. The ABI test used the same RV64 payload disk for both RV32 kernels. Over three runs each, its dual IPC was about 0.830 off and 0.834 on. The small change includes code layout and cache effects. These runs do not measure the desktop, a physical FPGA, or a frame rate.

### How to repeat the comparison

1. Use FP-RISC `faf57c9b` plus the local `Core/Typed/FieldWorkers.hs` changes and the `Compiler/Compile/Link.hs` gate change. Keep raw ABI and Builtin excluded. RV32 still uses its existing result convention. Run `./fpr sol tests/sol-checks/rv32-field-workers.sol` to check worker generation and opt-out.
2. Rebuild with separate output and cache directories per setting. Use the Tang Nano Base recipe with RV32IMC, QEMU, heap reporting, 48 MHz firmware constant and `FPR_NO_F64_INLINE=1`. Use `tests/base/vecshape.fpr`, `tests/tangnano20k_rv32_numeric.fpr` and the ten-run classifier from `machine/tangnano20k/examples.sol`. For the small tests add `profile base.` and change the trip count from ten million to ten thousand in `docs/perf/2026-11-23-zero-cost/{a14r_newrec,a19i_v3int,a14_newtype}.fpr`.
3. QOS `cfe45e57` pins FP-RISC `d8fd5d31`. Build a temporary compiler at that revision with the same field-worker module and gate change, keeping its language and runtime. Build the one-hart virt32 image and width tests as above. Build the two RV32 processes with the same setting as the kernel. Keep one width-test disk fixed.
4. Run the replay commands above with `-icount shift=2,sleep=off` for every guest and `ROWS=15000000000`. All complete runs stopped at guest exit. The first 5M row alone uses `ROWS=5000001`. It overlaps the process test and fixes instruction count, so it cannot establish time to complete setup. All ten classifier iterations returned the expected digest pair in both builds. Numeric, Collections and the three small outputs matched. Both QOS tests reported HOLDS.

## Compiler optimization replay

The starting point is the **enabled** column of the RV32 field-worker experiment. The second measurement adds the six changes in FP-RISC's `docs/2026-12-26-MISSED-OPTIMIZATIONS-AUDIT.md`. Each arrow shows baseline → updated. A single value is unchanged. Dual issue uses the asymmetric lane and each fill adds eight cycles. [Replay counters and guest checks](../tools/spectre-mpu/issue/rv32-optimizer.txt) include all three issue policies, ELF digests and alternative refill costs.

| Workload | Instructions | Single IPC | Dual IPC | Dual cycles | Cycle change |
|---|---:|---:|---:|---:|---:|
| QOS first 5M | 5,000,000 | 0.5473 → 0.5620 | 0.5976 → 0.6152 | 8,367,234 → 8,127,696 | -2.86% |
| QOS process test | 3,126,172,976 → 3,126,171,153 | 0.7810 → 0.7767 | 0.8364 → 0.8315 | 3,737,850,788 → 3,759,687,751 | +0.58% |
| QOS ABI check | 28,622,470 → 28,620,892 | 0.7246 → 0.7253 | 0.8337 → 0.8347 | 34,330,016 → 34,290,793 | -0.11% |
| Classifier ×10 | 2,065,990,563 | 0.7471 → 0.7511 | 0.8557 → 0.8611 | 2,414,255,155 → 2,399,293,861 | -0.62% |
| Collections | 10,849,154 | 0.9006 | 0.9575 | 11,330,702 | 0% |
| Numeric | 100,180 | 0.5437 → 0.5439 | 0.5973 → 0.5975 | 167,723 → 167,675 | -0.03% |
| One-field record | 452,737 | 0.9943 | 1.0652 | 425,033 | 0% |
| Three-field record | 512,229 | 0.9955 | 1.0798 | 474,358 | 0% |
| Meters constructor | 6,464,781 | 0.8251 | 0.9451 | 6,839,978 | 0% |

The complete QOS process test used 0.58% more modeled dual cycles. It retired 1,823 fewer instructions, but modeled cache fills rose from 4,298,063 to 7,090,250. At eight cycles each, the extra fills cost 22,337,496 cycles, slightly more than the total regression of 21,836,963 cycles. The first five million instructions overlap this run. The width check correctly refused the RV64 process. Both RV32 processes stayed intact and the system reclaimed their memory.

The classifier retired exactly the same number of instructions. Its 1,870,161 fewer fills account for 14,961,288 of the 14,961,294 dual cycles saved. All ten runs produced train/test digests 354774 and 434626. The numeric test passed and saved six fills. Collections and the three existing small tests were unchanged. Changes in code layout can alter cache conflicts even when the program performs the same work.

### Isolated RV32 local product check

Compile the following Base program twice with the same Tang Nano recipe, first with `FPR_NO_LOCAL_PRODUCTS=1` and then with the default. Both runs printed 40000.

```fpr
profile base.
branch c x y = p = if c then (band x 15, y) else (0, y); (a,b) = p; a + b.
loop : unsafe Int -> Int -> Int .
loop i y = if i == 0 then y else loop (i - 1) (branch (band i 1 == 1) i y).
main = print "{loop 10000 0}".
```

Allocation requests fell from 10,019 to one. The modeled asymmetric dual core used 6,649,115 → 529,254 cycles (92.0% fewer), with IPC 0.9678 → 1.0433. This exercise repeatedly constructs the exact conditional pair that the pass can remove. It measures the opportunity when the pattern dominates.

### Reproduction and limits

Repeat the preceding build and replay recipe with the local optimizer edits on FP-RISC `faf57c9b`. Apply equivalent changes to a disposable build of QOS's pinned `d8fd5d31` compiler for QOS `cfe45e57`. Keep the QOS lockfile and runtime unchanged. Rebuild the RV32 apps and the deliberately mismatched RV64 package. Verify the two guest outcomes before comparing counters. Run `python3 tools/spectre-mpu/issue/check.py` for the hand-counted traces.

The RV32 runs exercise the eligible passes together. Private register returns and raw integer loop versioning are W64-only here. Their tests are separate. The replay uses QEMU instruction streams and a modeled cache. Small differences depend on placement, the refill penalty and guest execution. This gives no physical FPGA throughput or desktop frame-rate measurement. Keep single issue as the first hardware milestone.

## QOS Native P1 replay (2026-12-27)

Keep the bundle opt-in. The desktop retired 2,199,229 fewer instructions but took 46,901,742 more asymmetric dual-issue cycles. The model charged 48,703,056 extra cycles for 6,087,882 additional cache fills. This explains the modeled loss without establishing which code placement caused the conflicts.

Baseline → trial at eight cycles per refill. Positive cycle deltas mean slower. [Raw counters, all three pipelines and frame signatures](../tools/spectre-mpu/issue/rv32-qos-native.txt) include the flexible dual model (desktop IPC 1.0927 → 1.0715).

| Workload | Instructions | Single IPC | Asymmetric dual IPC | Dual cycles | Change |
|---|---:|---:|---:|---:|---:|
| image | 3,126,386,839 → 3,126,488,758 | 0.7806 → 0.7810 | 0.8359 → 0.8364 | 3,740,127,242 → 3,737,863,784 | -0.06% |
| width | 28,691,494 → 28,832,615 | 0.7237 → 0.7238 | 0.8325 → 0.8321 | 34,465,828 → 34,652,261 | +0.54% |
| desktop | 2,700,745,955 → 2,698,546,726 | 0.9512 → 0.9351 | 1.0740 → 1.0535 | 2,514,680,608 → 2,561,582,350 | +1.87% |
| Clock | 364,960,130 → 364,947,967 | 0.9626 → 0.9480 | 1.0649 → 1.0470 | 342,721,654 → 348,558,190 | +1.70% |
| Files | 547,832,626 → 547,810,242 | 0.9592 → 0.9451 | 1.0606 → 1.0433 | 516,527,363 → 525,055,193 | +1.65% |
| Drag | 443,304,534 → 443,289,077 | 0.9548 → 0.9380 | 1.0550 → 1.0345 | 420,205,801 → 428,489,349 | +1.97% |
| Resize and key | 609,451,032 → 609,431,167 | 0.9513 → 0.9300 | 1.0506 → 1.0247 | 580,119,927 → 594,733,090 | +2.52% |
| Refocus | 464,684,486 → 464,667,871 | 0.9502 → 0.9323 | 1.0493 → 1.0276 | 442,872,009 → 452,199,328 | +2.11% |
| Idle | 895,302 → 894,722 | 0.6147 → 0.6236 | 0.6626 → 0.6729 | 1,351,289 → 1,329,730 | -1.60% |

The first three rows are whole traces from `fpr_fn_main`. The remaining rows are differences at successive `input_hud` boundaries 0, 5, 10, 14, 19, 23 and 28 in `tests/mpuhud.c`. They exclude startup and teardown and preserve cache and predictor state. Clock and Files include launch and keys. Idle covers five polls. The desktop includes software reference rendering and descriptor checks. These are QEMU instruction traces replayed against proposed pipelines, with no FPGA timing, FPS or panel latency inference.

### Matched fixture

- QOS `cfe45e57`, one RV32 hart on QEMU virt, `-icount shift=2,sleep=off`. Compare the local lock's FP-RISC `d6419f04` to the same revision with the native P1 changes backported. Earlier compiler tables use different builds. Kernel builds use `tools/build-native.sol` with `--system=qos-native`. Trial sets `FPR_QOS_NATIVE_OPT=1` for checked transport, private RV32 results, inline allocation and loop motion. Rechecking the final transport fix gave identical non-comment assembly across the three trial kernels, the no-bump desktop kernel and the three trial apps.
- `tests/nativeimage.fpr` held two processes intact, released their images and returned memory. `tests/nativewidth.fpr` rejected the RV64 image. Both use unchanged process disks between arms. Run `tools/spectre-mpu/issue/run.sh` with the kernel ELF and the same virtio disk options as below, omitting `-m 8M` and the poll marker.
- Desktop uses `bsp/spectre-mpu/windows.fpr`, `tests/mpuhud.c`, the Spectre `system.ld.S` desktop map, `MPU_DESKTOP`, `MPU_HUD`, `MPU_WINDOWS` and `FPR_PROCESS_HANDLES`. Both arms used a temporary 8,184-byte kernel stack setting (normally 16,376), an 8 KiB process log stage (normally 32 KiB) to fit Files, and a 4 MiB disk with Notes and Readme. These changes apply only to the test fixture. Keep the 8 MiB guest map and the loader checks.
- Build Main, Clock and Files with the native RV32 SDK profile, pack with `tools/qa-pack.sol` and `tools/mkdisk.sol`. Full inline Main exceeded the 992 KiB limit at 1,131,884 bytes. The measured trial therefore sets `FPR_NO_BUMP_ALLOC=1` for all three apps only. Sizes in bytes were 976,599 → 987,200, 376,303 → 377,111 and 479,424 → 480,240 respectively.
- All three desktop traces passed 19 matching frame signatures, final masks 127/63 and idle checks. Peak usage rose from 3,395,584 to 3,399,680 bytes. Keeping the trial apps fixed and disabling kernel bump too gave 37,500,228 fills, 2,701,027,293 dual cycles and 0.9990 IPC. Kernel inline allocation saved 5.16% against that control. The large swing warrants a link-layout sweep before attributing gains to a pass or changing defaults.

With a prepared desktop ELF and disk, run from the HDL root.

```sh
export IPC_POLL_PC=$(riscv64-unknown-elf-nm windows.elf | awk '$3=="input_hud"{print $1}')
test -n "$IPC_POLL_PC" || exit 1
ROWS=40000000000 sh tools/spectre-mpu/issue/run.sh windows.elf -m 8M -icount shift=2,sleep=off \
  -drive file=windows.img,if=none,format=raw,snapshot=on,id=hd0 -device virtio-blk-device,drive=hd0
```

## What a cache fill costs, and the tables at that cost (2026-12-27)

The replay tables above charge eight clocks a fill. Four more counters on
the current core ([board README](../boards/tangnano20k/spectre-mpu/README.md))
measured the parts on the board, one run of the four desktop scripts on the
sixteen-counter build at 72 MHz
([QOS page](https://github.com/hyperswine/qos/blob/main/docs/2026-12-26-SPECTRE-MPU-WHERE-CLOCKS-GO.md)).
For Main, per 1,000 instructions (7,100 clocks):

| Main, clocks per 1,000 instructions | Clocks | Share of all clocks |
| --- | ---: | ---: |
| Fetches waiting beyond one clock each (30.0 fills) | 771 | 10.9% |
| of which a fetch fill waiting for SDRAM to accept it (7.5 clocks each) | 225 | 3.2% |
| Data reads waiting beyond two clocks each (18.6 fills) | 317 | 4.5% |
| of which a data fill waiting for SDRAM to accept it (9.0 clocks each) | 167 | 2.4% |
| Data writes waiting beyond two clocks each (97 writes, 5.90 clocks each) | 380 | 5.4% |

What the 25.7 clocks a fetch fill is made of:

* **7.5 clocks before SDRAM accepts the fill.** An idle SDRAM accepts in one
  clock (the simulation counts exactly one). The rest is SDRAM busy with a
  scanout row, a graphics engine, a store on its way out or a refresh. The
  counters do not say which.
* **About 8 clocks from acceptance to the wanted word.** Not counted
  directly: a missing data read costs Main 17 clocks beyond a hit, 9.0 of
  them waiting, and a load ends when its word arrives.
* **The rest, about 10 clocks, is fetches that wait for a burst to end.**
  The cache answers no lookup from the miss until the eight-word burst and
  its two closing clocks are over. After a fetch fill the next fetch comes
  about four clocks later and waits about five. After a data fill the next
  fetch comes at once and waits for nearly the whole tail, and those clocks
  are counted as fetch clocks. This split is read from the RTL and the two
  figures above, not counted.

So for a pipeline, which asks for the next word at once, a fill costs about
**25 clocks as the cache is built** (wait, first word, blocked tail) and
about **16** if the cache answered words as they arrive. The cheapest gain
on the current core is that change: about 0.3 clocks an instruction in Main
(4%), with no pipeline. Writes are the next: a write takes 5.90 clocks
against a two-clock minimum because it waits for the one-entry store buffer.

[requote.py](../tools/spectre-mpu/issue/requote.py) restates every result
file at another fill cost from the fill counts they keep
([all rows](../tools/spectre-mpu/issue/requote-results.txt)). Single issue:

| Workload | Fills per 1,000 | IPC at 8 | IPC at 16 | IPC at 25 |
| --- | ---: | ---: | ---: | ---: |
| QOS first 5M | 85.3 | 0.532 | 0.390 | 0.300 |
| QOS process test | 1.8 | 0.784 | 0.775 | 0.766 |
| QOS ABI check | 38.7 | 0.721 | 0.590 | 0.489 |
| FP-RISC classifier | 30.7 | 0.738 | 0.625 | 0.533 |
| FP-RISC collections | 5.8 | 0.913 | 0.876 | 0.837 |
| FP-RISC numeric | 33.7 | 0.549 | 0.478 | 0.418 |
| QOS desktop, base | 5.2 | 0.951 | 0.915 | 0.878 |
| QOS desktop, optimizer on | 7.4 | 0.935 | 0.886 | 0.836 |
| QOS desktop, small-run | 13.9 | 0.892 | 0.811 | 0.737 |

Dual issue keeps less of its lead as fills cost more: on the classifier it
is 14% ahead at 8 clocks and 10% at 25; on the desktop 13% and 12%. The
ordering of the three desktop builds is unchanged and their gaps widen
(the small-run build is 6% behind base at 8 clocks, 16% at 25).

**Spread over placements.** The fill count of one link is one sample. For
256 rotations of the code against fixed data
([placement.cpp](../tools/spectre-mpu/issue/placement.cpp)), single issue
at 25 clocks a fill:

| Trace | Fills per 1,000: as linked, least, median, most | IPC: as linked, best, median, worst |
| --- | --- | --- |
| numeric | 33.7, 28.8, 34.7, 49.9 | 0.418, 0.440, 0.414, 0.357 |
| collections | 5.8, 4.6, 7.0, 23.0 | 0.837, 0.859, 0.817, 0.616 |
| classifier, first 200M | 30.3, 27.5, 34.1, 65.3 | 0.535, 0.556, 0.509, 0.365 |
| QOS width test | 33.3, 32.3, 33.5, 38.6 | 0.527, 0.535, 0.526, 0.493 |
| QOS image test, first 200M | 7.8, 7.4, 7.7, 16.3 | 0.753, 0.758, 0.753, 0.648 |

Best to median is 1% to 9%; the worst placement is 6% to 28% below the median. A
difference between two builds smaller than that is not evidence. The three
QOS desktop traces were not rebuilt for this sweep: their ELFs from the
earlier session are gone, and the desktop rows above are requoted from
their one link each.

### The cache change, built and measured (2026-12-27)

`cache.fpr` now answers a read of the arriving line as soon as its word has
been written (a bit per word of the line, `got`; the answer comes one clock
after the word, from the cache RAM as for any hit). A read of another set
is answered during a burst as well. Stores, a second miss and other lines
of the arriving set wait for the burst end as before.

Simulation: the suite passes plain, two-way, with counters, at CAS 3 and at
72 MHz. In the cache bench's 60,000 random requests the one-clock answers
went from 15,687 to 21,293, and 7,182 reads were answered while a line was
arriving. The probe's retirement trace is unchanged.

Board, 72 MHz, 16 counters, the four desktop scripts, runs in the order
new, old, old, new (plus one earlier old run), every run 21 reports with no
missed frame:

| | Old cache (3 runs) | Streaming (2 runs) | Change |
|---|---:|---:|---:|
| Main, ms | 2,815 to 2,817 | 2,727 | -3.2% |
| Main, clocks an instruction | 7.10 | 6.85 | |
| Main, clocks a fetch miss | 25.7 | 17.8 | |
| Files, ms | 187.5 to 187.6 | 182.3 to 182.4 | -2.8% |
| Clock, ms | 49.3 to 49.5 | 47.3 to 47.4 | -4.1% |
| Graphics service, clocks an instruction | 6.54 to 6.57 | 6.45 to 6.46 | |
| Graphics service, clocks a fetch miss | 26.7 to 27.3 | 14.8 to 15.0 | |
| Everything, clocks an instruction | 5.98 | 5.94 | |

The fetch miss fell by 8 to 12 clocks, as the split above said it would;
the whole of Main gained 3.2% where 4% was estimated. The cycle model's 9%
was for traces that miss far more often than the desktop does.

Route with counters (`perf16s`): nextpnr 94.35 MHz; Gowin slow corner 64.30,
72.07, 72.07, 72.00 and 72.08 MHz over its five placements, so one placement
misses 72 where the old cache had none below 72.11. Board diagnostic on
that bitstream: 39 PASS in three runs. The default build without counters
has not been routed again with this cache, so `cut5-72` (the old cache) is
still the qualified bitstream.

## Milestone 1 started (2026-12-27)

**Retirement trace and comparator.** `mpu_tb` writes, with `+trace=FILE`,
each retired instruction (PC, length, instruction, register written and
its value), each data read, write and fault, and each trap, in order and
without times. [trace_compare.py](../tools/spectre-mpu/trace_compare.py)
compares two traces after hiding what depends on speed: counter reads,
reads of `mtime`, and values computed from them (the probe sets its timer
to `mtime` plus a constant). The plain probe's trace is kept as
`tests/spectre-mpu/probe.trace` (308 retired, 22 reads, 26 writes, 2
faults, 10 traps, 4 hidden values) and the simulation suite compares
against it. The direct cache, the two-way cache and CAS latency 3 all
reproduce it; a changed register value, a removed store and a malformed
line are each reported.

Not done for milestone 1: the probe's three interrupts are taken out of
WFI, so their place does not depend on speed. A ROM that takes an
interrupt while running needs the bench to raise it at the retirement
index the reference gives (`trace_compare.py --interrupts` lists them);
that driver is not written. No second bare-metal binary has a reference
trace yet.

**Fetch path model.** [fetch.cpp](../tools/spectre-mpu/issue/fetch.cpp)
follows the cache's own timing clock by clock on the replay traces, with
the board's waits, for a front end that wants one instruction a clock and
has no predictor (a taken branch or jump costs two clocks). Clocks an
instruction ([all rows](../tools/spectre-mpu/issue/fetch-results.txt)):

| Trace | As built | Words answered as they arrive | and four stores buffered | and two-way | and SDRAM never busy |
| --- | ---: | ---: | ---: | ---: | ---: |
| numeric | 2.355 | 2.136 | 1.949 | 1.779 | 1.621 |
| collections | 1.413 | 1.371 | 1.317 | 1.276 | 1.249 |
| classifier, first 200M | 2.370 | 2.165 | 1.916 | 1.711 | 1.582 |
| QOS width test | 2.266 | 2.041 | 1.989 | 1.886 | 1.679 |
| QOS image test, first 200M | 1.420 | 1.367 | 1.353 | 1.328 | 1.280 |

On the three miss-heavy traces memory delivers one instruction every 2.3
clocks as built, and about one of those clocks is waiting for memory.
Answering words as they arrive is worth about 9% there, a four-entry
store buffer up to 12% more (classifier), the two-way cache 5% to 11%
more. The last column is the bound if scanout and
the graphics engines never held a fill.

The model is not checked against the RTL cycle for cycle. Its three
timing constants come from the board (the two waits) and from one derived
figure (eight clocks to the first word); a store's six clocks to drain are
read from the RTL. It leaves out wrong-path fetches, interrupts, load-use
and multiply or divide waits, and treats the waits as an average, where on
the board they come in bursts behind a scanout row.

## Milestones 2 and 3 built and measured (2026-12-27)

`components/pipelined-rv32imac` is the sequential pipeline, in three steps
that are three build options of the board (`SPECTRE_CPU`): `pipe` reads
ahead into a queue of four halfwords (three clocks an instruction), `pipe2`
adds a decode slot whose instruction reads its operands while the one
before retires (two clocks), and `pipe3` adds the guess. Its README says
what each does and which bus rules the fetch unit keeps. It is not the
single-issue pipeline with separate D, X and W stages drawn above: execute
and retire are still two clocks of one instruction, so there is no load-use
stall to get wrong and one forwarding path (the value on its way into the
register file).

### Agreement (milestone 2's gate)

* `tests/spectre-mpu/trace_tb.v` runs any program on the whole system with
  a full SDRAM model and writes the retirement trace of milestone 1. It
  raises an interrupt after chosen numbers of retired instructions, so each
  processor takes it after the same instruction. Unwritten SDRAM holds
  noise, as on a board.
* `tests/spectre-mpu/torture.py` writes random programs that do what the
  gate lists (the component's README has the list), and one directed
  program for the predictor: a long taken loop, a short loop entered thirty
  times, alternating outcomes, two branches 128 bytes apart that share a
  counter, compressed branches and jumps, calls and returns, a loop with
  loads, stores, a divide and an atomic before its branch, a learned branch
  replaced by another instruction, and a guessed jump to memory nobody
  wrote.
* `sh tests/spectre-mpu/pipe-compare.sh` compares the multicycle core with
  each step. Ten random programs (10,288 to 17,543 instructions, 103 to 126
  interrupts, 18 to 37 faults and 238 to 423 traps each) and the directed
  program: every trace equal, for all three steps.
* Three deliberate faults in the fetch unit were each reported by the
  comparison: no refill after a store into fetched code, keeping the answer
  of a fetch from before a redirect, and taking a wrong-path fetch fault at
  once.
* The board's whole simulation suite passes on each step, plain and with
  counters, and on `pipe3` with the two-way cache and at CAS 3: boot ROM and
  UART upload, the arbiter and cache bench, the display and the eight GPU
  views. The probe's trace equals the multicycle reference each time.

Not asserted by a bench of its own: "one side effect per accepted
operation". The traces show each device access once, and the bus rules are
kept by construction.

### Speed on the board (milestone 3's A/B)

Same binaries, clock (72 MHz), cache (streaming, direct-mapped) and card
slot; the four `retained-test` scripts; sixteen counters. The baseline is
the multicycle core with the same cache.

| | Multicycle | `pipe` | `pipe2` | `pipe3` |
|---|---:|---:|---:|---:|
| Files: ms for 1.92 million instructions | 182.3 | 140.7 | 123.5 | 121.1 |
| Files: throughput against multicycle | 1.00 | 1.30 | 1.48 | 1.51 |
| Main: clocks an instruction | 6.85 | 5.21 | 4.58 | 4.43 |
| Main: throughput against multicycle | 1.00 | 1.31 | 1.50 | 1.55 |
| Everything: clocks an instruction | 5.94 | 4.47 | 4.22 | 3.86 |
| Instructions a clock (Everything) | 0.168 | 0.224 | 0.237 | 0.259 |
| Main: redirects per 1,000 instructions | 176 | 176 | 177 | 177 |
| Main: fetch unit emptied per 1,000 | | 182 | 182 | 102 |
| Everything: redirects per 1,000 | 196 | 211 | 207 | 216 |
| Everything: fetch unit emptied per 1,000 | | 212 | 208 | 25 |
| Main: clocks with nothing to run, an instruction | | 0.72 | 1.13 | 1.00 |
| Main: data clocks an instruction | 1.19 | 1.47 | 1.43 | 1.41 |

Against the gate:

* **1.5 times baseline throughput on CPU-bound jobs:** met by `pipe3` on
  Files (1.51) and Main (1.55); `pipe2` is at 1.48 and 1.50. Against the
  qualified build with the old cache (Main 7.10) `pipe3` is 1.60.
* **At least 5% fewer cycles with prediction on the branch-heavy
  workload:** Everything is the branch-heavy one (207 redirects per 1,000,
  88% of branches taken, mostly kernel loops): 4.22 to 3.86 clocks an
  instruction, 8.5% fewer. The applications gain 2% (Files) to 3.3% (Main):
  their branches are taken 42 to 45% of the time and 56 to 70 instructions
  per 1,000 are returns and indirect calls, which are not guessed.
* **Drop the predictor if application time regresses:** it does not.
* In simulation the directed program takes 33,854, 29,001, 27,550 and
  26,258 clocks on the four processors (10,800 of each are SDRAM start-up).
* Not run: a classifier and a graphics job as separate workloads.

Where it differs from the "Two-bit prediction" section: the counter is read
when the instruction enters the decode slot, not forwarded from an update in
the same clock, so a guess can be one outcome behind. Direction misses are
not counted on their own: the counter of fetch-unit refills holds them
together with indirect jumps, traps and returns.

What is left in `pipe3` on Main, of 4.43 clocks an instruction: 2.00 in
execute and retire, 1.00 with nothing to run, 1.41 in data accesses. The
fetch unit delivers one word every two clocks at best (request, then the
idle clock the fabric needs), so a run of four-byte instructions keeps it
exactly level and any miss or refill starves it. A data access costs a
clock more than before because it waits for the fetch on the bus. Those two
are the next things to measure, before a target cache or a return stack.

### Board qualification so far (milestone 4)

| | `pipe2` | `pipe3` |
|---|---|---|
| Routes at 72 MHz | seed 3 | seeds 3, 1 and 2 |
| nextpnr estimate, MHz | 87.80 | 85.59, 86.38, 83.30 |
| LUT4 / DFF after packing, with counters | 13,560 / 5,982 | 13,392 / 6,176 |
| Board diagnostic, three runs a placement | 39 PASS | 39 PASS on each |
| Desktop scripts (four) | 2 runs, clean | 1 run a placement, clean |
| Gowin slow corner, five placements, MHz | 70.06, 70.58, 72.01, 72.02, 72.02 | 58.91, 65.15, 65.15, 66.35, 71.99 |

Physical passes and timing closure, separately as the gate asks: every
placement loaded passes on the board at room temperature except one, and
neither core closes 72 MHz on all of Gowin's placements; `pipe3` closes on
none. The one failure was the first `pipe3` bitstream, which failed the
diagnostic's upload step. Its cause was not proven. The next netlist (the
counter read one clock earlier) passes on three seeds and every simulation
passes on both, so it is taken for a timing fault of that placement.

Unconstrained paths: nextpnr does not time what starts at a block RAM. From
the cache's tag RAM through the hit and the acknowledge into the fetch unit
there are 15 to 19 LUT levels ending at 100 to 220 registers in these cores
(14 to 16 levels and about 130 registers in the qualified one). Gowin does
time them, and they are among its worst paths. Cutting that path (the cache
could answer a fetch from a register) is what closure needs first.

Not done: boot from the card's own ROM, the other five desktop scripts, a
long HDMI soak. The old default is kept: nothing here changes which
processor a plain build makes.

### Capacity against the pipeline (milestone 5, size check only)

The capacity experiment above was repeated with `pipe3` as the main
processor and the multicycle core as the worker (same probe: the worker,
4 KiB of private RAM, no mailbox, no boot, no second cache), seed 3,
72 MHz, no counters.

| Resource | Device | Qualified | `pipe3` | `pipe3` + worker |
|---|---:|---:|---:|---:|
| LUT4 | 20,736 | 10,983 | 13,013 | 18,044 |
| ALU | 15,552 | 3,264 | 3,376 | 4,214 |
| DFF | 15,552 | 5,168 | 5,648 | 6,905 |
| nextpnr at 72 MHz | | 91.51 MHz | 106.81 MHz | no legal placement |

**A second existing processor does not fit beside `pipe3`.** nextpnr stops
with "Unable to find legal placement for all cells, design is probably at
utilisation limit": LUT4 and ALU cells share the same sites, and 18,044 +
4,214 is more than the device's 20,736, where the first experiment's
16,600 + 4,114 just fitted. That is one seed, but the count does not depend
on the seed. So by this page's own rule the remaining logic goes to the
measured bottleneck, which is instruction delivery (previous section), and
a worker would first need the pipeline to shrink: the decode slot step costs
about 1,300 LUT4 (12,281 to 13,560 with counters), more than its registers
and muxes explain, and that has not been looked into.

The rest of milestone 5 (real boot, mailbox and data transfer, a job timed
end to end) was not started.


## The tag path cut and fetch starvation reduced (2026-12-27)

Asked for after the section above: its two findings were that nextpnr does
not time the path from the cache's tag RAM into the fetch unit, and that of
Main's 4.43 clocks an instruction 1.00 was the fetch unit having nothing to
deliver.

Built: tags in distributed RAM, read a clock ahead into a register and
compared between registers; in `pipe3`, no idle clock after an answer, a
lookup of the next fetch while the present one is answered, a fetch behind
a fetch, and a word past the queue into the slot. The board README
("Tags out of block RAM, and sooner delivery in `pipe3`") has the table.

* Everything: 3.87 to 3.25 clocks an instruction. Main: 4.43 to 4.16.
  Files: 121.1 to 113.5 ms. Against the multicycle core Main is now 1.65
  times as fast (was 1.55), everything 1.83 times.
* Starvation: 0.97 to 0.25 clocks an instruction over everything, 1.00 to
  0.75 in Main. What is left in Main is mostly cache fills (32.7 fetch
  misses per 1,000 instructions), which no delivery rule removes.
* Data accesses still wait 1.39 clocks an instruction in Main. That is now
  the largest single item and was not attacked.
* Three placements of each core pass the diagnostic three times and the
  four desktop scripts. Before that, three intermediate designs failed on
  the board on most placements, and the multicycle core with them; the
  cause each time was logic beside a memory that nextpnr does not time.
  The final design has a register on both sides of every memory.
* The slow corner is not closed: `pipe3` with counters 61.18 to 67.01 MHz
  over five Gowin placements, about where it was. Milestone 4's gate
  (72 MHz at the slow corner) stays open, and the default stays
  `multicycle`.
* Size: `pipe3` with counters 14,460 LUT4 (was 13,392); the multicycle
  core with the new cache 12,586 (was 11,995), the tags as distributed RAM
  being most of that.

Also new: `tests/spectre-mpu/target_tb.v` checks the guess's decoder
against every halfword and two million words; `trace_tb.v` takes `+uart=1`
and `+clock=1` so that the QOS kernel itself runs in simulation, where both
cores retire the same 1.9 million instructions up to the SD card's
initialisation (the bench has no card).

Not done: the simulation of the kernel past the card, builds without
counters on the board, the two-way cache on the board, boot from the
card's ROM, 81 MHz.

## What to measure before choosing a second CPU

Record `mcycle` and `minstret` deltas around the same useful work, check output digests and separate CPU time from display waits. At 72 MHz, 60 Hz gives 1.2 million clocks per frame and 30 Hz gives 2.4 million. A frame that spends most of its time waiting for SDRAM or the GPU is a poor candidate for another CPU sharing those resources. Compare the fraction of cycles spent preparing commands with the time the GPU is idle waiting for them.

## When a worker makes sense

Try a small multicycle RV32I worker first, with software multiply or an iterative unit as needed. Load a bounded job into private RAM while held in reset. Use a pair of uncached request/completion mailboxes with sequence numbers and explicit ownership. Start with transforming a batch of vertices, timing input copy through output consumption against the primary alone. Keep graphics submission and display ownership on the primary. Avoid sharing cached writable pages. If adding SDRAM later, bound worker bursts and verify scanout deadlines under contention.

A peer QOS hart is a separate milestone. Provide unique `mhartid`, a parked secondary entry, per-hart timer/software interrupts and PLIC contexts. Define cache coherence or an uncached shared region, cross-hart reservation invalidation, atomic arbitration and ordering before running shared code. Two independent LR/SC monitors cannot enforce mutual exclusion on their own.

## Milestones and decision gates

1. **Reference and tracing.** Capture identical bare-metal binaries and expected digests. Compare retirement traces for PC, instruction length, rd/value, memory effects and traps. Drive interrupts at matching retirement boundaries and normalize cycle-dependent reads. Keep the original QOS build reproducible.
2. **Sequential pipeline.** Exercise dependent ALU chains, load-use, split fetches, divide, atomic failure, backpressure, wrong-path faults, simultaneous interrupt/redirect and graphics launches. Assert stable requests and one side effect per accepted operation. Require trace agreement and no regressions in boot, arbiter and display simulations.
3. **Prediction A/B.** Test saturation, reset, a taken loop with exit, alternating outcomes, compressed aliases 128 bytes apart, concurrent reads/writes and flushes while stalled. Collect cycles, retired instructions, conditional branches, direction misses, redirects, fetch starvation, data waits and long-operation stalls. Report redirects per thousand retired instructions and IPC. Use identical binaries, clock and cache across profiles. Include a branch-heavy loop, classifier, desktop scripts and a graphics job. A proposed target is 1.5× baseline throughput on CPU-bound jobs and at least 5% fewer cycles with prediction over sequential on the branch-heavy workload. Drop the predictor if application time regresses.
4. **Board qualification.** Route seeds 1–3 at 72 MHz, retain resource and worst-path reports, cross-check Gowin slow-corner results and flag unconstrained paths. Run three 39-line diagnostics per placement, SD boot, all nine desktop scripts and sustained HDMI scanout. Report physical passes and timing closure separately. Keep the old default on any corruption.
5. **Capacity decision.** Re-run the worker probe against the winning pipeline, then include real boot, mailbox and data transfer logic. Require three routable placements, the same board checks and at least 20% lower end-to-end job time with identical results. If it misses, spend remaining logic on the measured bottleneck, such as instruction delivery or a dedicated transform unit.

Status on 2026-12-27 (section "Milestones 2 and 3 built and measured"): milestones 1 to 3 are done except the workloads named there; milestone 4 has physical passes on three placements and no timing closure; milestone 5 has only the size check. No worker has been run.

These thresholds are proposed engineering decisions. When this list was written no pipeline or worker performance had been measured on the board. Milestone 1 was started (section above): the trace, the comparator and a reference for the probe exist; the interrupt driver and a second binary do not.

## Reproducing the capacity probe

Use Yosys 0.72+post (ce77108c) and nextpnr-himbaechel 0.9-99-g4ace8952. Run in a temporary copy of the QOS output directory containing the original `cpu.il`, `board.il`, Verilog inputs, palette and boot image. Set `B` to the absolute board source directory. The RAM aliases all addresses and starts uninitialized. The keep attribute retains an observable result for synthesis. This harness is only for utilization and routing.

~~~sh
set -eu
python3 - <<'PY'
p='board.il'
s=open(p).read()
i=s.index(r'  cell \rv32imac \cpu')
s=s[:i]+r'''  attribute \keep 1
  wire width 32 \probe_result
  cell \probe \worker
    connect \clk \clk
    connect \rst \cpu_rst
    connect \irq \irq_software
    connect \result \probe_result
  end
'''+s[i:]
open(p,'w').write(s)
PY
cat > probe.v <<'EOF'
module probe(input clk,rst,irq,output [31:0] result);
wire [31:0] addr,data,pc;
wire [3:0] mask;
wire valid,write;
reg [31:0] mem[0:1023];
reg [31:0] q;
reg ack;
always @(posedge clk) begin
  ack <= !rst && valid && !ack;
  q <= mem[addr[11:2]];
  for (integer i=0; i<4; i=i+1)
    if(valid && write && !ack && mask[i]) mem[addr[11:2]][8*i+:8] <= data[8*i+:8];
end
assign result = pc ^ data;
rv32imac cpu(.clk(clk),.rst(rst),.rdata(q),.ack(ack),.fault(1'b0),.irq_external(1'b0),.irq_timer(1'b0),.irq_software(irq),.ext_valid(1'b0),
.bus_valid(valid),.bus_write(write),.bus_addr(addr),.bus_wdata(data),.bus_mask(mask),.pc(pc));
endmodule
EOF
yosys -Q -l synth.log -p 'read_rtlil cpu.il board.il; read_verilog -sv probe.v scene_mul.v output.v wide_scanout.v triangle_stream.v; synth_gowin -nodsp -top top -json mapped.json; select -assert-count 17 t:MULT18X18'
nextpnr-himbaechel --seed 3 --placer-heap-timingweight 20 --placer-heap-critexp 3 --device GW2AR-LV18QN88C8/I7 --vopt family=GW2A-18C --vopt "cst=$B/pins.cst" --freq 72 --json mapped.json --report timing.json
~~~

## Desktop qualification and IPC work, 27 December 2026

The five original gates above are historical. This follow-up keeps M4 for
board qualification and uses M5 for data access, M6 for execution overlap
and M7 for prediction. The original worker experiment remains deferred.
The target is **0.5 retired instructions per cycle at 72 MHz** on the QOS
Native desktop, or 36 million retired instructions per second. Report
the whole four-script counter run and Main separately. Neither a short
integer loop nor the reciprocal of an unweighted average of script CPIs
counts as reaching it.

### M4. Direct cache and pipe3

Baseline HDL b2ab627. QOS a5fe9d4d with the local stage-counters patch,
FP-RISC d6419f04, HANDOFF_SLOT=4, DESKTOP_CRC32=43fc9590,
QOS_PROCESS_HANDLES=1, SPECTRE_MHZ=72. The QOS sources were built in a
scratch checkout. The installed apps were read from SD. The RAM loader
sent the kernel over UART. This is different from testing the card boot ROM.

On the Tang Nano 20K, seed 3 without counters passed 39 checks across
three diagnostic runs. The interrupt probe recorded 2,001 timer interrupts
and 128 claims, completions and bytes. The four retained-test scripts and
five handoff-test scripts passed (59 presentations), plus four more Files
navigation replays (16 presentations). No reported scan misses. The median
of 20 End/Home samples was 116.1 ms (111.0–150.4 ms). Moving Clock took
115.2 ms, resizing 124.5 ms and the two Files drags 205.1 and 206.7 ms.
These are input-to-flip times from QLink. There was no visual panel check.

* The loaded route had a nextpnr estimate of 83.57 MHz. On the same
  generated RTL, independent Gowin placements 0–4 reached 67.89, 69.74,
  69.74, 72.00 and 65.20 MHz. Removing the counters alone is insufficient.
* The instrumented pipe3 seed 3 image passed 39 checks and ran all four
  retained-test scripts. Across 22 reports the sums were 1,140,010,068
  instructions and 3,708,098,201 cycles (0.3074 IPC). Main alone used
  4.15 cycles per instruction (0.241 IPC), including 1.39 data wait cycles
  and 0.75 cycles without an instruction. Kernel work and instrumentation
  contribute to the whole-run figure. The four-script kernel with
  MPU_STAGES=1 and MPU_PERF=1 has SHA256
  ed0dba7d81ebeab062ea6965f957d936e3f09c1b9d674c7836963af63538cbd9.
* Toolchains matter. The counter-free board route used OSS CAD Suite
  Yosys 0.63+49. Timing runs use Homebrew Yosys 0.72+post and Gowin
  rather than the nextpnr placement. The bundled Yosys emitted signed
  decimal parameters that the original Gowin import script did not convert.

### M5. Data access

The baseline reported 181,273,084 write clocks for 29,775,725 writes,
about 6.09 clocks per write. Even eliminating *all* write clocks would
save only 0.159 CPI over the full run. Prioritize reads too. The write
counter includes service time, not just queue contention.

SPECTRE_STORES=2 opts into a two-entry FIFO. The front stays stable
until SDRAM completion. The back is promoted in order. The youngest
matching full-word write can supply a private read. A matching partial
write prevents forwarding an older value. Shared reads and device launches
retain the drain rule. The default is still one entry. The queued direct
cache passed 60,000 randomized requests, including 84 restarts, 3,690
device launches and 7,381 reads during fills. Different timings change the
stimulus, so hit counts are not a speed comparison.

### M6. Integer overlap

SPECTRE_CPU=pipe4 allows ADD/SUB, XOR/OR/AND, their legal immediate
forms and LUI to retire at execute. Classification happens in the decode
slot after expansion. The existing youngest-write bypass supplies both
operands, including on the first write of a register. Memory, CSRs,
branches, shifts, multiply/divide, atomics and invalid instructions keep
their normal completion path. Loads still serialize their consumers.

The directed predictor case and three random programs (160 blocks each)
agreed with the multicycle core on 7,173 retired instructions, including
five data faults and 256 traps. The full simulation also checked two
614,400-pixel views. The first two instrumented slow-corner placements
(0 and 3) reached 63.30 and 63.36 MHz. Passing simulation alone is
insufficient for a default change.

### M7. Return prediction

SPECTRE_CPU=pipe5 adds eight return addresses to pipe4. Calls writing x1
push the link at retirement. Canonical returns (including C.JR ra) pop
at retirement. The decode slot takes a snapshot. Execute compares the
predicted target against the architectural ra with bit zero cleared, so
a stale return, overwritten ra or stack overflow cannot authorize a
wrong-path store merely because JALR is taken.

The new directed program nests ten calls and deliberately changes ra.
With SPECTRE_STORES=2 and identical interrupt schedules, pipe4 and pipe5
each matched the multicycle trace on 7,236 instructions across that
program and seeds 1–3 (160 blocks per seed). The directed program took
26,631 clocks on pipe4 and 26,462 on pipe5 including startup. This small
simulation saving by itself does not justify the return stack on the board.

### Engineering follow-up

The baseline's first counter sample alone includes 2,845,704,059 clocks,
77% of the measured total. Compare both windows. The ratio below is the
sum of retired instructions divided by the sum of clocks. Rows for Main
exclude the graphics service. The write clocks are part of the data column.

| pipe3 sample | IPC | Starved CPI | Data CPI | Write CPI | Clocks/write |
|---|---:|---:|---:|---:|---:|
| Whole run | 0.3074 | 0.249 | 0.936 | 0.159 | 6.09 |
| After the first presentation | 0.2807 | 0.287 | 0.960 | 0.472 | 8.18 |
| Main | 0.2407 | 0.747 | 1.386 | 0.753 | 7.91 |

This distinction changes the priority for the application. Stores occupy
more than half of Main's data clocks. Get these summaries from the raw
logs with [desktop_ipc.py](../tools/spectre-mpu/desktop_ipc.py). The
nine-script run uses different non-instrumented kernels. Do not use the
four-script IPC as a measurement of all nine scripts.

The queued cold-word regression writes two different full words, requires
the younger value in the first clock, then overlays a byte and checks
the merged value and device ordering. The updated cache bench passed
60,000 requests each for direct and two-way, both with and without the
second buffer entry. The two-way runs also passed the A B A C A B
replacement check. The queued profile has not changed the default.

The first pipe4 build at 72 MHz (direct, counters, seed 3) routed at an
estimated 86.90 MHz. The diagnostic received the monitor handshake but no
completion after upload. There is no valid desktop measurement for that
image. While the two initial routes were running, the working tree's
build script changed, so both shells reported errors after packing.
Repacking each saved routed netlist independently reproduced the exact
loaded bytes for counter-free pipe3 seed 3 and instrumented pipe4 seed 3.

The optional SPECTRE_LOCAL_STAGE=1 trial registers local-memory data and
acknowledgement together. The extra cycle does not repeat writes or delay
SDRAM service. The 308-retirement probe trace matched, the cache and boot
tests ran, and both 614,400-index views matched. Gowin placement 3 for
pipe4 improved from 63.36 to 68.14 MHz. Its worst path now goes from the
instruction register to an operand register, 11 levels, slack −0.79 ns.
On pipe5 with two outstanding stores and the original local path,
placement 3 reached 68.85 MHz. Both are short of 72 MHz. These are
single-placement experiments. Neither replaces the five-placement gate.

### What the additional board runs caught

Testing used volatile FPGA configuration on the Tang Nano 20K, leaving
flash and the installed app images alone.

| Counter-free pipe3 at 72 MHz | Seed 1 | Seed 2 | Seed 3 |
|---|---:|---:|---:|
| nextpnr estimate, MHz | 85.31 | 86.83 | 83.57 |
| Diagnostic checks passed across three runs | 39 | 39 | 39 |
| Timer interrupts / UART claims, completions and bytes each | 2,001 / 128 | 2,001 / 128 | 2,001 / 128 |
| Scripts completed in order | 9/9 | 4/9 | 9/9 |
| Extra Files replays | 4 | 4 | 4 |
| Classifier, one iteration per monitored run | 2 passed | 1 passed | 2 fetch faults |

Seed 1 reported 61 standard and 16 extra presentations, no scan misses
and a median 119.5 ms for 20 navigation events. Seed 2 booted both
kernels. The handoff-test stopwatch script timed out waiting for
`live=1 geometry=3`. The remaining four scripts depend on that state
and were skipped. Zero reported scan misses is not proof of CPU correctness.

The existing FP-RISC fprisc-72 classifier binary (source f3802f57,
upload CRC a9686417) ran from SDRAM with a trap-reporting RAM loader.
The passing iterations produced 55 nodes, depth 6, 481/512 training hits
(digest 354774) and 116/128 test hits (434626) in 13.165 s. Seed 3
first hung without a diagnostic trap handler. Retrying with the handler
reported instruction access faults at 0x7ff80f74 and 0x7ff83284, both
outside SDRAM. These checks stop at the first elapsed-time message,
not ten completed classifications. The observed placement sensitivity
and differing PCs warrant investigation. They do not localize a bad
logic path.

The new `qos-sd` target paired the 72 MHz screen-space build and pipe3
with the read-only QOS ROM. Its 82.68 MHz nextpnr route reported
`MPU SD OK 001ef460 c6a3f346`. This is the installed 2,028,640-byte
launcher kernel. Three HDMI reports followed with hashes 2c0a1fde,
53788a78 and 082bd34f, each with zero missed lines. The listener timed
out waiting for a further launcher or ready marker. This confirms the
card read, CRC and transfer to the kernel. It does not confirm a desktop
boot from that slot, pixel correctness or physical readability.

### Longer comparison and timing controls

The 1,500-block run used the default single posted write and the same
interrupt schedule on all six cores. All 20 retirement comparisons passed
(five cores against multicycle, directed case and random seeds 1–3).
Per core this covered 34,927 retirements, 61 faults and 920 traps.
The comparator masked 65 speed-dependent values across the four cases.
This tests architectural agreement in simulation. It cannot expose
placement-dependent errors.

On the board, counter-free pipe3 seed 1 passed eight additional blocks of
1,024 consecutive frames, signature 47a4da84, zero missed lines, zero
sequence or signature errors. For the separate local reply experiment,
combining the counter-free pipe3 CPU with the registered local fabric
gave 62.85, 65.39, 65.39, 68.70 and 66.44 MHz in Gowin placements
0–4. Even the best failed, with a path from operand B into control.
Registering local replies alone does not solve timing.

With pipe5, two posted stores, counters and seed 3, the board passed
39 diagnostics, then completed a monitored classifier iteration in
11.708 s with both reference digests. This is 11.1% less elapsed time
than the passing pipe3 iterations. Counters, placement, overlap, queue
and predictor all differ, so no isolated gain follows from this test.
The nextpnr estimate of 91.52 MHz and the independent Gowin result of
68.85 MHz describe different routes. Neither certifies the loaded
bitstream at the slow corner.

### Matched 72 MHz desktop measurements

Use [desktop-ipc.sh](../tests/spectre-mpu/desktop-ipc.sh) from a fresh
counter-enabled retained-test desktop with the UART path as the argument.
Check the exit status, then run [desktop_ipc.py](../tools/spectre-mpu/desktop_ipc.py)
on the capture. The script keeps QLink open across launch, End/Home twice,
Clock move and resize, and a Files drag out and back. In a separate
four-process pipe5 run one counter header was lost between scripts.
That capture is excluded. The older 22-presentation pipe3 result above
is a separate run and is excluded from this comparison too.

The following runs used the same instrumented kernel, app slot, direct
cache, 72 MHz clock and inputs. Each IPC is the ratio of the two totals
for that window. Interactive starts after the first presentation. Main
counts the pid 1 application rows, excluding the graphics role.
The after-startup window includes other actors, waits and reporting.
These are individual runs and the scheduler can change the instruction mix.

| Profile | Presents | Instructions | Clocks | IPC | Interactive IPC | Main IPC |
|---|---:|---:|---:|---:|---:|---:|
| pipe3 | 20 | 1,112,750,753 | 3,530,251,162 | 0.3152 | 0.3154 | 0.2388 |
| pipe5 + queue | 20 | 1,115,747,789 | 3,308,880,708 | 0.3372 | 0.3664 | 0.2729 |

| Profile | Interactive starved CPI | Data CPI | Of which writes | Flushes / 1k | Main clocks/store |
|---|---:|---:|---:|---:|---:|
| pipe3 | 0.233 | 0.887 | 0.424 | 31.00 | 7.79 |
| pipe5 + queue | 0.368 | 0.782 | 0.312 | 22.93 | 5.43 |

Data and starvation count different processor states. Flushes count
fetch-unit clears (including traps), not all taken branches. The counters
do not distinguish direction misses from wrong targets. The script checks
the sequence of visible state reports, actor counter pairs and missed
lines. It cannot detect a silently lost whole redundant presentation.

Compared with pipe3, pipe5 plus the queue raised weighted IPC by 7.0%
overall, 16.2% after startup and 14.3% for Main. Interactive cycles fell
12.9% with 1.2% more instructions. This does not imply a 16.2% improvement
in input latency. The CPU waits less for stores and flushes less often,
but is more often starved. Overlap consumes the next instruction sooner.
The experiment changes multiple variables and cannot identify a standalone
return-predictor speedup.

**Distance to 0.5 IPC.** The combined interactive sample needs to lose
0.729 cycles per instruction to reach 2.000 CPI at fixed work. Even
eliminating all 0.312 write cycles would leave 2.417 CPI. Losing both
write and fetch-starvation cycles would still leave about 2.049 CPI.
These are accounting bounds with all other costs fixed. Main alone spends
2.028 CPI in data and starvation before counting execution. Changing
only the predictor or only the queue cannot meet the target.

### Resources and qualification decision

| Direct cache build | nextpnr seed | Estimated MHz | LUT4 | DFF | Gowin slow MHz by placement 0–4 |
|---|---:|---:|---:|---:|---|
| pipe3, counters off | 3 | 83.57 | 13,341 | 5,951 | 67.89, 69.74, 69.74, 72.00, 65.20 |
| pipe3, two stores | 3 | 84.40 | 15,058 | 6,535 | 62.80, 66.76, 66.76, 61.94, 50.89 |
| pipe4, local stage | 1 | 88.92 | 14,484 | 6,511 | placement 3 only, 68.14 |
| pipe5, two stores | 3 | 91.52 | 15,456 | 6,823 | 65.64, 65.51, 65.51, 68.85, 57.96 |

The last three rows include counters. All four use 41/46 block RAMs
and 13/48 MULT18X18 units. For comparison, the instrumented pipe3
control uses 14,460 LUT4 and 6,477 DFF. These are mapped counts,
not an isolated area cost for any single change. The tools and mapping
options affect the result.

The best queue-only vendor placement had 185 reported paths in the
bus PC to CPU control group, worst slack −1.09 ns. The combined build
also has this path. The separate structural check found up to eight
logic levels driving the fast RAM write enable on both queue builds.
The nextpnr clock estimate misses paths through memories. These are
risks to investigate, not demonstrated causes of the hardware failures.

Two controls failed on the board and have no admissible IPC result.

* **pipe3 plus queue.** All 39 diagnostic checks passed. Two separate
  SRAM loads accepted the same kernel CRC 194f4a63 and printed the heap
  layout, then timed out without reaching the desktop. That CRC also
  booted on the matched pipe3 and pipe5 runs.
* **pipe4 plus local stage.** The compact check returned 001653d4
  instead of fe8393c4. Run 2 produced a malformed compact message and
  run 3 had no ROM reply. There were 24 passing checks across the first
  two runs. The desktop benchmark was skipped.

On pipe5 with two stores, the interrupt probe completed 3,985,304
SDRAM iterations, 2,001 timer interrupts (maximum lateness 381 cycles)
and 128 UART claims, completions and bytes. WFI accounted for 720,252
clocks. The host estimate was 71.657 MHz for the nominal 72 MHz PLL.

With the same pipe5 bitstream and separate retained-test and handoff-test
kernels, all nine desktop scripts passed. The 60 presentations plus
16 from four extra Files replays reported zero scan misses. The 20
End/Home events took 99.3–124.2 ms from input to flip (median 109.7 ms).
The moves of Clock and Files took 107.7 and 176.0 ms respectively.
Clock resize took 131.0 ms. These QLink observations do not measure
physical panel latency. There was no visual inspection in this run.
The multicycle desktop was restored and reported HDMI off. The tests
used volatile FPGA loads and did not replace the SD boot kernel or flash.

### Decision after the desktop run

Keep the qualified 72 MHz multicycle default. **0.5 IPC remains open.**

* **M4 remains open.** The interrupt, scanout and desktop passes do
  not override a bad checksum, trap, failed boot or timing miss.
  Register the request address and region selects near the fabric,
  separate PC fanout from data acknowledgement, and recheck the RAM
  write-enable paths. Keep a stable request until its matching reply.
  Reproduce the failing classifier seeds and the SD boot with an
  explicitly matched desktop slot before qualifying a replacement.
* **M5 has a working simulation and a failed standalone board control.**
  Recheck the two-entry queue at a timing-safe clock and compare the
  same binary at 72 MHz after closure. Check load hits during a drain
  and instrument read wait separately from fill wait.
* **M6 has verified short integer overlap in simulation.** The combined
  profile runs the desktop. The two isolated pipe4 routes failed board
  checks. Split the result bypass from slow control, repeat the
  retirement comparison and recover a stable pipe4 control.
* **M7 has a verified return-target check and a combined board result.**
  Hold the queue and timing cuts fixed for a pipe4/pipe5 comparison.
  Measure empty-slot clocks on correctly predicted taken branches.
  Prioritize getting a useful instruction into the slot on a cache hit
  before increasing predictor capacity.

For any proposed default, repeat timing, all three seeds, SD boot,
the classifier, the scanout soak and the complete desktop suite on the
same candidate. The successful tests here span several builds.

### Measuring the same route in Gowin and on the board

Earlier nextpnr bitstreams and Gowin timing reports described different
placements. This follow-up instead loaded the actual `top.fs` from the
reported Gowin placement into volatile SRAM. The physical check compared
all 76 entries of the board CST against the package pins or I/O sites in
the placement report, including the SDRAM and negative HDMI pins.
Placement options in Gowin are not nextpnr seeds.

Gowin had warned PA1002 on binary LUT INIT values, including the SDRAM
output enable. The importer now keeps those truth tables as sized hex,
rejects any such warning and defines the 48.6 MHz pixel clock. On the
pipe5 two-store counter build all five core results reproduced to
0.01 MHz without the parameter warnings. The timing tool now reports
negative-slack endpoint counts. With `--require-timing`, a missing
placement, missing setup/hold check, negative slack in the core or
pixel domain, or insufficient core frequency fails the run. This
does not cover external I/O or asynchronous crossings. Gowin still
reports TA1117 for the relationship between pixel and core and PR1014
for generic routing of the 27 MHz input.

The new `pipe6` trial selects the fetch or data address before the
request register. A stalled fetch retains its address through a
redirect. A delayed data request uses the saved effective address.
In the first implementation the selector used the next state. In
the revision it uses the direct conditions for entering a valid data
operation, waiting for a reply or starting the write part of an AMO.
The trace bench now checks address, fetch, atomic and write controls
through a stall, plus write data and byte enables on a store.

Both revisions passed retirement comparison with the multicycle
reference (predict plus 1,500 blocks each on seeds 1–3, two posted
writes on pipe6, 34,927 retirements per profile). The revised run
also passed the new stability assertion. The initial profile moved the
worst path to the request address input, from the instruction register.

| CPU, two stores and counters | Placement 3 core MHz | Core setup endpoints failing | SRAM image SHA-256 prefix |
|---|---:|---:|---|
| pipe3 | 62.845 | 549 | `36ff9ffb6c4086ba` |
| pipe4 | 70.075 | 79 | `53c7bbd6c2f7fcdd` |
| pipe5 | 68.850 | 171 | `25175b87ac46f4eb` |
| pipe6 initial | 66.694 | 190 | `5fa12e7f19f5de88` |
| pipe6 revised | 72.007 | 0 | `0662d9902164e254` |

All five used byte-identical board RTLIL and the same external Verilog.
For the revised pipe6, regenerating the board with the current fabric
matched that RTLIL byte for byte. A disabled local stage now preserves
the original graph, including the ordering of the read-data choices.
The initial pipe6 used `S.anyOf nextStage [dataState,modifyState]`
for dataNext. The revised implementation is the source in the tree.

**One placement meets the reported core timing.** The revised design
reached 65.38, 70.64, 70.64, 72.007 and 63.13 MHz across placements
0–4. At placement 3 the pixel clock reached 113.900 MHz against 48.6.
Neither clock had any negative setup or hold slack endpoints. The
reported core margin is about one picosecond. Placements 1 and 2
each missed on 49 endpoints, and placement 4 missed on 534. These
results do not establish repeatable closure. Disabling counters on the
pipe4 two-store control produced 58.64–63.44 MHz in five placements.

Run the following from a clean output directory using Yosys 0.72+post.
The first command also performs an independent nextpnr route. The
second command should fail the overall timing gate if even one requested
placement misses. For the vendor result use the corresponding report
and **its own** bitstream under `gowin/place3/impl/pnr/`.

```sh
SPECTRE_BUILD=pipe6-trial SPECTRE_MHZ=72 SPECTRE_CPU=pipe6 SPECTRE_PERF=1 SPECTRE_STORES=2 sh boards/tangnano20k/spectre-mpu/build.sh qos
python3 tools/spectre-mpu/gowin_timing.py build/spectre-mpu/pipe6-trial --mhz 72 --require-timing
```

### Matched board runs with the vendor bitstreams

All five placement-3 UART images passed 39 diagnostic checks each.
The pipe3 two-store control verified kernel CRC 194f4a63, then emitted
a malformed heap message and timed out. It contributes no IPC sample.
This reproduces the failure to reach the desktop on another router.
The evidence cannot separate an interaction with pipe3 from marginal
timing. All profiles used the same instrumented binary, slot, nominal
clock, direct cache and two-store setting. Columns after overall IPC
use the after-first-presentation window, except Main which is the
application-only aggregate defined above.

| Profile | Presents | Overall IPC | Interactive instructions | Clocks | IPC | Main IPC | Starved CPI | Data CPI | Flushes / 1k |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| pipe4 | 20 | 0.3355 | 215,365,301 | 594,661,475 | 0.3622 | 0.2670 | 0.398 | 0.780 | 31.58 |
| pipe5 | 20 | 0.3373 | 215,365,620 | 588,581,081 | 0.3659 | 0.2729 | 0.368 | 0.782 | 23.01 |
| pipe6 initial | 20 | 0.3373 | 215,886,193 | 590,688,090 | 0.3655 | 0.2730 | 0.370 | 0.783 | 23.25 |
| pipe6 revised | 20 | 0.3371 | 214,237,645 | 585,882,437 | 0.3657 | 0.2729 | 0.369 | 0.783 | 23.10 |

The pipe4/pipe5 samples differed by 319 interactive instructions in
215 million. Return prediction saved 6,080,394 clocks (1.02%), and
reduced fetch-unit flushes by 27.1%. Total data CPI barely changed.
The registered address is a timing change with effectively flat IPC.
On the passing route the interactive target would require eliminating
157,407,147 of 585,882,437 cycles at constant instruction count.
The 0.5 IPC goal remains unmet.

With a two-store cache on every profile, the full comparison passed
24/24 cases including the stalled-request check, six pipelines against
multicycle across the directed and three seeded programs. The pipe6
nextpnr netlist uses 16,358 LUT4s, 3,952 ALUs, 6,853 DFFs, 41 block
RAMs and 13 multipliers. LUT4 and ALU demand together leaves only 426
of 20,736 shared sites before placement restrictions.

On the same passing image, the classifier returned 55 nodes at depth 6,
481/512 and 116/128 hits, digests 354774 and 434626, and a first elapsed
time of 11,707,933 microseconds. The 2.0098 s probe completed 3,985,313
SDRAM iterations, 2,001 timer interrupts with maximum lateness 106 cycles,
128 UART claims, completions and bytes, and 720,252 WFI cycles. The host
clock estimate including USB overhead was 71.650 MHz.

### Data lookup experiment

An isolated trial used an available lookup in execute to present the
effective address for an upcoming memory operation, still requiring
the full address, tag and permission checks on the real request. It
passed the same four trace comparisons. The four programs took 26,223,
59,871, 60,777 and 60,100 clocks, compared with 26,462, 60,608, 61,452
and 60,794 for revised pipe6. The total saving of about 1.1% came
with 199 setup violations and 66.41 MHz in placement 3. This variant
is excluded from the core. A registered base or a small last-address
predictor would avoid driving tag RAM with a live ALU result.

A second isolated simulation retired BEQ/BNE in execute, using the
decoded branch target and comparing the operands before advancing the
slot. All four comparisons passed. It used 26,163, 60,227, 61,077 and
60,407 clocks, about 0.7% less in total. Placement 3 fell to 65.31 MHz
with 490 core setup violations. The normal two-stage branch stays.

### Physical qualification of the revised pipe6 placement

The same placement-3 UART bitstream that reported 72.007 MHz ran the
diagnostics, classifier, interrupts, IPC, desktop tests and frame soak.
The two desktop test kernels passed all nine scripts (60 presentations)
and four extra Files replays (16 presentations) with no scan misses.
Twenty End/Home samples ranged from 100.9 to 129.9 ms with median
109.5 ms. Clock moved in 107.6 ms and resized in 120.0 ms. The first
Files move took 185.5 ms. The additional scanout soak passed all
eight 1,024-frame blocks with signature 47a4da84, no discontinuities,
wrong frames or missed lines. No panel inspection was performed.

The read-only SD variant used the same CPU and a different boot ROM.
It separately reached 72.007 MHz in placement 3 with zero reported
core or pixel setup and hold violations. All 76 pin assignments matched.
It read 2,028,640 bytes, verified c6a3f346 and transferred control.
Frames 437, 449 and 486 reported 2c0a1fde, 53788a78 and 082bd34f with
zero missed lines and status 1e. These match the three earlier samples.
The QOS source in `bsp/spectre-mpu/display.c` limits this report to the
first three renders. Silence after that is not by itself a fault. This
is the installed older launcher kernel. The current desktop tests still
booted by UART and used the SD app pack. Neither SD nor flash was
reprogrammed. The multicycle desktop was restored with HDMI off.

### Repeatability and disposition

Removing the performance counters from pipe6 did not recover margin.
Across Gowin options 0–4 the same two-store fabric reached 60.69, 66.88,
66.88, 59.91 and 59.31 MHz. Pixel checks passed. The timing command with
`--require-timing` returned a nonzero status.

The independent nextpnr runs used the exact instrumented pipe6 RTLIL,
Yosys 0.72+post, heap timing weight 20 and criticality exponent 3.

* Seed 1 routed with an estimated 86.62 MHz. The structural report still
  shows seven logic levels at fast RAM write enable. On two fresh SRAM
  loads the boot monitor did not answer. Between the attempts and again
  afterwards, multicycle booted through the same UART, reached the
  desktop and acknowledged HDMI off. The failing image has no useful
  classifier or IPC result.
* Seeds 2 and 3 reported no legal placement. The retry used the same
  mapped JSON with `--placer-heap-beta 0.80` and
  `--placer-heap-cell-placement-timeout 128`.
  Both retries also failed to find legal placements. There is no
  bitstream to load for either seed.

**Keep the multicycle default.** M4 now has a specific vendor placement
with a passing synchronous timing report, a tested SD variant and
successful board workloads. The independent three-seed gate and
repeatable timing remain open. M5 has a working combined queue but an
unreliable pipe3 control. M6 has a working overlap control and M7 a
matched return-prediction comparison. No result here reaches 0.5 IPC.
The best next area experiment is to reduce the cost of the counter
bank while preserving the clocks, instructions, data, starvation and
flush measurements. Compare the netlist counts before starting another
seed sweep. Recheck the hold paths and crossings separately.

### Area recovery with the same counter set

The previous results made placement the first constraint. The comparison
below uses the same pipe6 pipeline, store queue, board logic and 72 MHz
configuration. Counts come from nextpnr after packing. The shared-site
column subtracts LUT4 and ALU counts from 20,736. It does not account
for packing restrictions or routing congestion.

| Experiment | LUT4 | ALU | DFF | Spare shared sites |
|---|---:|---:|---:|---:|
| Original full counters | 16,358 | 3,952 | 6,853 | 426 |
| Parallel read selection for all CSRs | 16,147 | 3,956 | 6,853 | 633 |
| Parallel read selection for event counters only | 15,465 | 3,952 | 6,853 | 1,319 |
| Only counters 3, 4, 9, 17 and 18 live | 15,577 | 3,578 | 6,490 | 1,581 |
| Original logic, maximum LUT width 7 | 15,579 | 3,948 | 6,853 | 1,209 |
| Original logic, maximum LUT width 6 | 14,751 | 3,948 | 6,853 | 2,037 |
| Original logic, maximum LUT width 5 | 14,410 | 3,952 | 6,853 | 2,374 |

Parallel selection ORs individually masked CSR data, exploiting unique
addresses. Limiting this to the event counters saved 893 sites but
missed 72 MHz in Gowin option 3 (65.95 MHz). The five-counter trial
is an area control only. The other outputs were tied low, so that
build cannot supply the complete desktop measurements. Neither trial
was added to the processor.

Bounding the LUT width in the ABC9 pass kept every counter, CSR and
memory and required no processor change. A wide LUT can need multiple
physical LUT4s and dedicated multiplexers. The width-5 trial recovered
1,948 shared sites. Width 6 reached 70.88 MHz at placement 3, with 23
setup violations. Width 5 reached 72.006 MHz there. The clock margin
is again very small.

The optional `SPECTRE_MAXLUT` setting accepts `auto` (the default) or
5, 6, 7. The board synthesis and timing commands share the recipe
in [gowin_map.py](../tools/spectre-mpu/gowin_map.py). The build writes
`maxlut.txt` alongside the mapped JSON. Keep that marker when copying
a build for timing. An older folder without the marker uses automatic
mapping. On Yosys 0.72+post the build commands reproduced both original
and width-5 JSON files byte for byte. The timing command with the marker
also reproduced the adapted vendor netlist byte for byte.

```sh
export SPECTRE_CPU=pipe6 SPECTRE_PERF=1 SPECTRE_STORES=2 SPECTRE_MHZ=72
export SPECTRE_MAXLUT=5 SPECTRE_BUILD=pipe6-compact
sh boards/tangnano20k/spectre-mpu/build.sh qos
python3 tools/spectre-mpu/gowin_timing.py build/spectre-mpu/pipe6-compact --mhz 72 --require-timing
```

Gowin placements 0–4 reached 64.263, 68.46, 68.46, 72.006 and 62.85 MHz.
There were 361, 104, 104, 0 and 605 failing core setup endpoints.
Core hold and pixel setup and hold had no reported negative-slack
endpoints. The three-placement check on 1, 2 and 4 returned nonzero
as intended. This still leaves just one passing option.

The placement-3 UART image on the physical Nano passed 39 diagnostics.
The four-script measurement had 20 presentations, 1,116,886,194
instructions and 3,313,327,703 clocks (0.3371 IPC). After the first
presentation, 214,698,825 instructions took 586,522,105 clocks
(0.3661 IPC). Main reached 0.2730 IPC. This is within 0.0004 IPC of
the previous vendor run in each window. The compact mapping makes
room on the FPGA without improving application throughput. The first
classifier iteration took 11,707,920 microseconds and matched both
digests.

### Compact pipe6 on the Tang Nano 20K

On the same width-5 placement-3 image, the interrupt probe counted
3,985,299 SDRAM iterations, 2,001 timer interrupts (maximum lateness
411 cycles), 128 UART claims, completions and bytes, and 720,252
cycles in WFI. The nine desktop scripts passed with 60 presentations.
Four extra Files replays added 16 presentations. No scan misses were
reported. Across all 20 End/Home inputs, the time to the next flip
ranged from 99.2 to 124.3 ms with a median of 107.1 ms. The first
Clock move, Clock resize and Files move took 107.3, 120.2 and 187.9 ms.
These are QLink input-to-flip measurements. The eight 1,024-frame
scanout blocks all returned 47a4da84 with zero discontinuities,
incorrect frames or missed lines. There was no visual panel check.

The separate read-only SD build also reached 72.006 MHz at placement
3 with zero reported core and pixel setup and hold violations.
The loader verified 2,028,640 bytes with CRC c6a3f346. Frames 442,
454 and 486 returned 2c0a1fde, 53788a78 and 082bd34f, all with zero
misses and status 1e. This repeats the installed launcher boot.
The newer desktop kernel still came over UART and used SD apps.
The tests left the card and FPGA flash unchanged.

### Placement sensitivity

Tightening the core constraint to 81 MHz while **keeping the PLL
at 72 MHz** produced a different route. Options 0–4 reported 63.625,
74.584, 74.584, 68.747 and 61.901 MHz. Options 1 and 2 each missed
the 81 MHz constraint at 398 core setup endpoints. Pixel and hold
checks passed. Options 0 and 4 remained below 65 MHz at constraints
of 75, 78 and 84 MHz. The 74.584 MHz estimate implies about 0.48 ns
of setup margin at 72 MHz. Count this separately from a clean timing
report at the requested constraint.

On the Nano, option 1 passed all 39 diagnostics. At 72 MHz, the 20
presentations took 1,114,713,218 instructions and 3,306,916,775 cycles
(0.3371 IPC). After the first presentation, 213,822,041 instructions
took 583,750,792 cycles (0.3663 IPC). Main reached 0.2730 IPC.

Applying width 5 to the two-store pipe3 control produced 65.96 MHz
at placement 3 with 304 core setup violations. It was excluded from
further 72 MHz board tests. There is still no reliable queue-only IPC
measurement for this comparison.

### Independent placement check

The compact build with nextpnr, timing weight 20 and criticality
exponent 3 produced bitstreams for all three seeds. The same mapped
netlist has six logic levels before the fast RAM write enable and up
to ten from a memory output to the bus PC in the structural check.
These counts give no path delay. The simulation passed eight command
views and compared every one of the 614,400 indices in each of two
full frames.

| Seed | Estimated MHz | Hardware result at 72 MHz |
|---|---:|---|
| 1 | 88.64 | 39/39 diagnostics, both classifier digests, interrupt probe, nine desktop scripts and four extra Files replays passed |
| 2 | 85.14 | 39/39 diagnostics, then a classifier trap before the training result |
| 3 | 92.13 | Passed fabric arithmetic, then timed out in the compressed-instruction stage on two loads |

Seed 1 took 11,707,933 microseconds for the classifier. The probe
counted 3,985,315 SDRAM iterations, 2,001 timer interrupts, 106 cycles
maximum lateness, 128 claims, completions and bytes, and 720,252 cycles
in WFI. The nine scripts reported 61 presentations and the four replays
16 more, with zero reported misses. The 20 navigation inputs took
100.8–137.0 ms (median 108.8 ms). The first Clock move, Clock resize and
Files move took 121.6, 120.2 and 183.7 ms respectively.

Seed 2 acknowledged the classifier CRC a9686417 and printed
`TRAP cc656d44 cc656d44 00000001 043fcb27 0e32a4e1`. The first seed-3
run timed out after the complete line `fabric b39579c9`. The diagnostic
now retains incomplete UART output and rejects skipped or reordered
reports. On the second load it captured the bytes `compact` without
a sum. The same diagnostic binary then passed on Gowin placement 3,
including `compact fe8393c4`. This happened before the first cached
SDRAM sweep. It narrows the failure window without identifying a bad
instruction or proving a specific timing path. Neither failing seed
advanced to desktop qualification.

### Decision after the compact sweep

**Keep the 72 MHz multicycle default.** M4 remains open. One vendor
placement passed synchronous timing and the full workload checks,
but just one of three independent seeds passed on hardware and four
of five vendor options missed setup. M5's two-store queue works in the
combined pipeline. M6's short integer overlap and M7's return predictor
passed retirement comparison and board workloads on the working route.
The separate queue-only result remains unresolved.

The compact placement-3 desktop measured 0.3371 IPC overall, 0.3661
after startup and 0.2730 for Main. At fixed instruction count, reaching
0.5 IPC would require removing 1,079,555,315 cycles overall (32.6%)
and 157,124,455 after startup (26.8%). The next timing experiment should
isolate compressed decode, register forwarding and fast RAM writes
with the failing seed-3 program before adding more parallel work.
For throughput, measure load-hit latency and fetch stalls separately.
Keep the classifier in every seed test. Seed 2 passed the entire
diagnostic suite before failing that workload.

### Reproducing the seed-3 failure with three compressed instructions

In fast RAM, the compact pipe6 seed-3 route stopped in the first
iteration even after replacing the memory operations. A loop of NOPs,
decrement and branch completed. Adding just a move or XOR before
the decrement made the one-iteration test hang. Replacing the final
backward branch with a forward branch yielded a finite reproducer.

```asm
# a0 = 0x2545f491, a1 = 1, a2 = 0
# PCs 0x2000004a, 4c, 4e, 50
c.mv   a2,a0
c.addi a1,-1
c.bnez a1,1f
c.mv   a0,a1
1:
```

The expected return value in a0 is zero. With the branch replaced by
a NOP, the decrement read back as zero. With the branch in place seed
3 returned 2545f491. Using `c.xor a2,a0` in place of the first move
also failed. Moving the first move one halfword earlier and putting a
NOP in its place passed this short test. The four binaries passed on
the compact Gowin placement 3. The board reproducer in
[forward.py](../tests/spectre-mpu/forward.py) regenerated all four
binaries byte for byte. The test constrains the symptom to the
instruction sequence. It cannot distinguish an incorrect branch source
from another cause of the incorrect control flow.

Spacing alone is unsafe. Some longer variations which completed on
seed 3 gave incorrect sums. For instance, after removing the last
load, branch and XOR and moving the decrement one halfword earlier,
the two images agreed through 4,096 rounds but returned 88effd19
(seed 3) and 5d8d4691 (vendor) at 65,536. Seed 2 passed the original
compact loop, despite the separate classifier failure.

### Short arithmetic path (pipe7)

Two implementations ran the directed trace and three random traces
against multicycle. Both matched 34,927 retirements, with the existing
mask for speed-dependent CSR values. Moving the newest operand selection
after the operand register and holding the last retired result reached
69.12, 68.85 and 66.97 MHz in Gowin options 1, 3 and 4 respectively.
It was excluded.

Pipe7 uses a smaller expression for the same early write. The legal
opcode check still happens in the decode slot. For this subset only,
bit 2 selects LUI and bit 5 distinguishes register from immediate
arithmetic. The remaining instructions use the original execute unit.
The one-step Yosys check compared the forwarded value with the normal
execute result for arbitrary operands and legal early instructions.
It first requires an eligible retirement to exist. Flipping one result
bit in a scratch copy made the check fail. The comparison does not
prove stage reachability, stall safety or physical timing. Those still
need the retirement tests and board checks.

The generated pipe6 and pipe7 counter-enabled RTLIL each matched the
respective tested version byte for byte. The width-5 pipe7 mapping
used 14,588 LUT4s, 4,020 ALUs, 6,853 DFFs and 41 block RAMs, costing
246 additional shared sites over compact pipe6.

| Gowin placement | 0 | 1 | 2 | 3 | 4 |
|---|---:|---:|---:|---:|---:|
| Slow core MHz | 68.15 | 70.21 | 70.21 | 72.006 | 70.36 |
| Failing setup endpoints | 240 | 92 | 92 | 0 | 85 |

All five reported zero negative-slack endpoints for core hold and
pixel setup and hold. The worst option improved from 62.85 to 68.15
MHz. Only option 3 passes the 72 MHz timing check.

At 72 MHz on the Nano the same vendor placement 3 passed 39 checks
and returned the classifier digests 354774 and 434626 in 11,707,933
microseconds. The timer probe completed 3,985,306 SDRAM iterations,
2,001 timer interrupts with maximum lateness 106 cycles, 128 claims,
completions and bytes, and 720,252 WFI cycles.

| Counter window | Instructions | Clocks | IPC |
|---|---:|---:|---:|
| All 20 presentations | 1,116,986,405 | 3,311,122,212 | 0.3373 |
| After startup | 214,917,284 | 586,742,603 | 0.3663 |
| Main | 23,372,608 | 85,623,276 | 0.2730 |

Interactive data waits still cost 0.781 CPI and fetch starvation 0.368
CPI. The shorter combinational path did not change the cycle schedule.

### Pipe7 hardware and follow-up experiments

The width-5 vendor image passed the read-back, spaced, move and XOR
probes. The nine desktop scripts passed with 60 presentations. Four
extra Files replays added 16. No scan misses were reported. Twenty
End/Home inputs took 100.9–124.6 ms to the next flip (median 107.3 ms).
The first Clock move, Clock resize and Files move took 120.4, 120.0
and 176.7 ms. All eight 1,024-frame soak blocks returned 47a4da84,
zero discontinuities or wrong frames and zero missed lines. This was
an automated scanout test without a visual panel check.

The separate placement-3 SD variant reported 72.006 MHz with zero
negative-slack core and pixel setup and hold endpoints. The first
character of the initial boot banner was garbled. The complete CRC
line verified 001ef460 bytes and c6a3f346. Frames 444, 456 and 485
returned 2c0a1fde, 53788a78 and 082bd34f with zero misses and status
1e. This was again the installed launcher. The desktop scripts booted
the test kernels over UART with SD applications. No SD or flash writes
were needed.

Two scratch changes passed the same four trace comparisons and were
excluded after timing checks.

* Holding the registered bus address with a clock enable during an
  unanswered request moved the acknowledgement off the address data
  input. Placements 1, 3 and 4 reached 66.67, 68.27 and 67.08 MHz.
* Retiring an aligned ordinary word load on a successful response
  saved 43, 87, 67 and 99 cycles in the four programs, 296 out of
  209,316 (0.14%). That put the response on the retirement path.
  The same placements reached 55.51, 58.42 and 52.28 MHz with 1,652,
  1,396 and 2,262 setup violations. No board result is claimed for
  either change.

The common directed program now includes the compressed move,
decrement and forward branch, followed by the XOR countdown. Running
`SPECTRE_STORES=2 SPECTRE_MHZ=72 TORTURE_BLOCKS=1500 sh tests/spectre-mpu/pipe-compare.sh`
gave 28 equal retirement comparisons. Each of seven pipelined profiles
matched multicycle across 3,703 directed and 10,288, 10,559 and 10,408
random-program retirements. The same reference mask for speed-dependent
counter values applies. The separate short-result check rejected a
deliberate one-bit mismatch in a scratch negative control.

### Timing-oriented routing

With the same pipe7 netlist, pin assignments and constraints, the
Gowin timing-oriented router improved the passing count to four of
five. The clock is still 72 MHz. These are independent vendor routes,
not timing reports for the nextpnr seed images.

| Placement | Slow core MHz | Negative core setup endpoints |
|---|---:|---:|
| 0 | 68.903 | 44 |
| 1 | 72.021 | 0 |
| 2 | 72.021 | 0 |
| 3 | 72.031 | 0 |
| 4 | 72.559 | 0 |

All five had zero negative core hold, pixel setup and pixel hold
endpoints. The new CLI reproduced the placement-4 adapted netlist and
Tcl byte for byte and passed its individual synchronous timing check.
The following all-placement gate should still fail because of option 0.

```sh
export SPECTRE_CPU=pipe7 SPECTRE_STORES=2 SPECTRE_MHZ=72
export SPECTRE_PERF=1 SPECTRE_MAXLUT=5 SPECTRE_BUILD=pipe7-compact
sh boards/tangnano20k/spectre-mpu/build.sh qos
sh tests/spectre-mpu/short-alu.sh build/spectre-mpu/pipe7-compact/cpu.il
python3 tools/spectre-mpu/gowin_timing.py build/spectre-mpu/pipe7-compact --route-option 1 --require-timing
```

For placement 0, the routing fanout settings 6, 8, 10, 12, 14 and
16 reached 69.430, 69.985, 69.657, 70.033, 70.025 and 69.396 MHz.
Settings 2 and 4 left 95 and three unrouted nets respectively.
Settings 32, 48, 64 and 90 each returned 68.903 MHz. The separate
retiming options for all resources, block RAM and DSP, and the
replication and clock-order trials also returned 68.903 MHz.
The SD variant using router 1 reproduced the five rounded frequencies
and endpoint counts. Its all-placement command returned nonzero.

### Three independent pipe7 seeds on the Tang Nano

Each width-5 image passed all four forward-branch probes and 39/39
diagnostics. Each classifier returned 481/512 training hits and
116/128 test hits with digests 354774 and 434626. Each interrupt
probe reported 2,001 timer interrupts, 128 UART claims, completions and
bytes, and 720,252 WFI cycles. The nextpnr frequencies in this table
are estimates for the core. Every physical run used the 72 MHz PLL.

| Seed | Estimated MHz | Classifier µs | SDRAM iterations | Max timer lateness, cycles |
|---|---:|---:|---:|---:|
| 1 | 95.96 | 11,707,920 | 3,985,309 | 186 |
| 2 | 93.65 | 11,707,921 | 3,985,304 | 106 |
| 3 | 89.22 | 11,707,920 | 3,985,292 | 215 |

Seeds 2 and 3 passed all nine scripts with 61 and 60 presentations
respectively plus four extra Files replays (16 presentations per seed).
Neither reported missed lines. Across 20 End/Home inputs per seed,
the medians were 110.1 ms and 109.7 ms. Seed 1 booted both the
classifier and retained-test kernel, printed `Spectre windows ready`
and presented the initial HUD at scan 2239 with zero misses.
The first launch script then reported
`qhost: timeout: the board did not acknowledge`. There was no cursor
report or completed window launch. The multicycle desktop booted and
acknowledged HDMI off on the same connection. A successful probe and
a high nextpnr estimate did not predict this failure.

### Placement 4 with route option 1

Both UART and SD builds reported 72.559 MHz. The SD build verified the
same installed CRC and returned the same three hashes at frames 449,
461 and 486, with no misses. The UART build passed 39 diagnostics and
returned both expected classifier digests in 11,707,921 microseconds.
The probe measured 3,985,298 SDRAM iterations, 2,001 timer interrupts
with maximum lateness 108 cycles, 128 UART claims, completions and
bytes, and 720,252 WFI cycles.

| Counter window | Instructions | Clocks | IPC |
|---|---:|---:|---:|
| All 20 presentations | 1,118,555,160 | 3,315,977,788 | 0.3373 |
| After startup | 215,606,871 | 589,172,053 | 0.3659 |
| Main | 23,494,552 | 86,037,530 | 0.2731 |

Keeping the width-5 LUT limit and changing ABC9's wire delay from
500 to 100, 200, 350, 650, 800 or 1,000 produced six distinct mapped
netlists. With the timing-oriented router on placement 0 they reached
59.327, 62.137, 66.511, 64.250, 60.339 and 63.584 MHz respectively.
None improved on 68.903 MHz. These are timing trials only.

The integrated pipe7 simulation checked 60,000 cache requests including
7,394 reads during fills, 3,716 device launches and 85 restarts. It
passed the store ordering and drain checks, jump target enumeration,
ROM recovery, concurrent traffic and eight command views. Two complete
1024×600 views matched all 614,400 indices each.

Placement 4 also passed all nine scripts (60 presentations) and four
extra navigation replays (16 presentations). No missed lines were
reported. Across 20 navigation inputs, median time to flip was 109.7
ms (100.6–132.5 ms). Clock move and resize took 117.3 and 120.2 ms.
The first Files move took 190.2 ms. All eight blocks of 1,024 frames
matched 47a4da84 with zero discontinuities, incorrect frames or misses.

### Pipe7 qualification decision

A second SRAM load of nextpnr seed 1 repeated the same probe, kernel
and launch test. The only script change was increasing the delay before
the first movement from 1,500 to 6,000 ms. The initial HUD appeared in
telemetry at scan 2234 with zero misses, then the board again failed to
acknowledge. No cursor report arrived. The longer start delay did not
resolve the problem. These logs cannot identify whether the failure
occurs before the first input, during handling or on the reply path.
The ordinary multicycle desktop was restored and confirmed HDMI off.

**Keep the multicycle default and M4 open.** Two vendor routes passed
the workload and scanout checks, and the three nextpnr seeds passed
the branch, diagnostic and classifier checks. Only seeds 2 and 3
completed the desktop suite. The five-placement timing gate also
remains open. Placement 4 with route option 1 has the most measured
setup margin among the tested working pipe7 images. The timing reports
do not qualify asynchronous crossings or external I/O.

At the same 72 MHz, pipe7 preserved pipe6 throughput within run-to-run
variation. Reaching 0.5 IPC would require cutting about a third of the
whole-run cycles. Prioritize separating the first-input failure from
the normal wait loop with progress reports before and after receive,
dispatch and reply. Keep the short arithmetic probe, classifier and
nine desktop scripts as independent checks. For speed, isolate the
fetch and data paths before attempting more work on the response edge.

### Isolating the seed 1 desktop failure

On another RAM load of the retained-test kernel (CRC 745aa9f3),
the host saw the clock exchange and HUD. For the first move after
1,500 ms it sent 24 channel 02 frames with sequence 1 in eight
seconds. No bytes came back. Reopening the serial device without
resetting the FPGA and starting a new session also failed. There
was no reply to 24 HELLO attempts in eight seconds.

* Seed 2 completed all three moves and then the fresh session on
  the same loaded desktop. Both HDMI queries and a fourth move
  succeeded. All four cursor reports had zero misses.
* On fresh loads, seed 1 acknowledged an immediate move in 64.8 ms,
  then timed out on the next move after 1,500 ms. An immediate HDMI
  query followed by that delay and a first move also timed out.
* Waiting 1,500 ms, querying HDMI, then moving immediately succeeded
  (53.1 and 69.1 ms). Both seeds also passed a sequence with status
  queries spaced by 100, 250, 500 and 1,000 ms before moving. Each
  reported an 80-tile cursor and zero misses.
* One other seed 1 boot with the same CRC reported an actor pattern
  failure (Some Relay / None) between desktop arena allocation and
  storage readiness, before any movement. The log does not identify
  the failing match or link it to the input stalls.

The host trace cannot establish device receipt. A status poll changes
the workload and cannot serve as a fix. Keep the original scripts
and count a missing acknowledgement as a failure.

### Placement controls with unchanged pipe7 logic

The worst timing-router placement 0 path ran from bus address back
to bus address (10 levels, −0.624 ns). Among the reported failing
paths, 15 ran within CPU control and 11 from bus address to control.
Holding the PLL at 72 MHz and asking the placer for 72.25, 72.5, 73,
75, 78 and 81 MHz gave 68.830, 66.992, 68.503, 69.008, 68.520 and
66.652 MHz. The three accepted reorderings of the same 21,701
primitives peaked at 68.685 MHz. Three more were rejected by the
tool and excluded. Reordering only the 16,301 LUT and flip-flop
instances in six ways peaked at 67.010 MHz. None closed placement 0.

### Cost of adding more execute-stage results

Three isolated changes to counter-enabled pipe7 matched the multicycle
retirement trace on the directed program and all three random programs
(1,500 blocks each). All used the two-store queue, width 5 and Gowin
route option 1. Frequencies are slow-corner estimates in MHz.

| Early result | Total simulation cycles | Saved | Placement 0 | Placement 4 |
|---|---:|---:|---:|---:|
| pipe7 reference | 209,923 | 0 | 68.903 | 72.559 |
| AUIPC | 209,766 | 157 | 63.47 | 67.88 |
| SLT, SLTU and immediate forms | 209,586 | 337 | 68.77 | 68.16 |
| SLLI | 209,847 | 76 | 64.00 | 67.16 |

The largest saving was 0.16% on these programs. None met 72 MHz in
either placement. These changes were discarded before board testing.
The program mix differs from the QOS desktop.

### Cycle budget from the placement 4 desktop capture

Run `python3 tools/spectre-mpu/desktop_ipc.py --budget capture.log`
to repeat this calculation. For 0.5 IPC at fixed work, subtract twice
the retired instruction count from elapsed clocks. The CPU's empty
fetch wait and data states are disjoint. Write clocks are a subset
of data clocks. The last column assumes all savings come from those
two states and no new stalls appear.

| Window | Clocks to save | Fraction of elapsed | Fraction of fetch + data |
|---|---:|---:|---:|
| All 20 presentations | 1,078,867,468 | 32.5% | 70.4% |
| After first presentation | 157,958,311 | 26.8% | 63.7% |
| Main | 39,048,426 | 45.4% | 82.0% |

The whole run had 532,287,063 fetch-starved clocks and 999,858,753
data clocks. Removing all data clocks alone would give 0.4829 IPC.
Even eliminating both fetch starvation and all 125,912,209 write
clocks would give only 0.4209 IPC. These are arithmetic bounds with
everything else fixed. Scheduler activity and device waits can
change on real hardware. Prioritize delivering instructions during
loads and reducing data lookup and response latency together.

### Independent routing and a split instruction regression

Reusing the exact width-5 pipe7 mapped JSON and 72 MHz PLL, change
nextpnr's `--placer-heap-timingweight 20 --placer-heap-critexp 3`
to `--placer-heap-timingweight 30 --placer-heap-critexp 2`. All three
completed routing. None qualified. These frequency estimates belong
to nextpnr and do not establish Gowin slow-corner closure.

| Seed | Estimated MHz | Tang Nano 20K at 72 MHz |
|---|---:|---|
| 1 | 94.20 | Four forwarding probes and 39/39 diagnostics passed. Classifier trapped on all three loads. |
| 2 | 87.08 | Four forwarding probes passed. Diagnostics passed 35/39. |
| 3 | 89.48 | Fast-RAM read-back passed. Spaced branch timed out after printing the count 1. |

The desktop suite was withheld on these images. On seed 2 the first
cached sweep and all three shared sweeps failed at 0x800006e4. Word
441 returned the pattern for word 440 (0x800006e0). For seed zero
this was ef592838 instead of 8d90a1e9. With the shared sweep's
3c3c3c3c mask the pair became d3651404 and b1ac9dd5. This does
not distinguish stale read data from incorrect writes.

All three seed 1 classifier loads reported CRC a9686417, then an
illegal instruction at 0x8000263e with mtval 32879793. The ELF
and raw binary contain 32878793 (ADDI a5,a5,808). Bit 12 differs.
This instruction straddles two 32-byte lines. Retirement counts at
the trap varied. The correct upload CRC does not verify subsequent
instruction fetches.

To isolate the failure, run the following on a UART-ROM bitstream.
Use the 72 MHz RAM upload stage and the specific board serial. The
uploader stops on either outcome. Require the exact line `SPLIT PASS`.

```sh
sh tests/spectre-mpu/split.sh /tmp/split.bin
python3 tools/spectre-mpu/ram.py "$SERIAL" "$RAM_STAGE" /tmp/split.bin \
  --sram "$IMAGE" --until 'SPLIT '
```

The test fixes the call, compressed LUI and ADDI at the classifier's
addresses. It checks 9,000 after every return, first 100,000 times
without conflicting loads, then 100,000 times with two loads 8 KiB
below the code at 0x8000063c and 0x80000640. The trap handler
identifies the specific PC, cause and mtval. With payload CRC
2833f9bb, vendor route 1 placement 4 and the original nextpnr seed 1
passed. The latter still has the desktop failure. New seed 1 reached
`SPLIT FAIL conflict 32879793`. New seed 2 reported a generic failure.
New seed 3 did not reach the SDRAM test. The normal upload failed at
baud negotiation and the monitor retry did not return the RAM banner.

Pass a second argument to `split.sh` to select a control. All seven
rebuilt payloads matched the tested binaries byte for byte.

| New seed 1 mode | Return-site lines targeted by alias loads | Result |
|---|---|---|
| neither | Adjacent sets only | Pass |
| first | Line containing the low half only | Pass |
| second | Line containing the high half only | Pass |
| both (default) | Both, first alias ffffffff | Conflict trap |
| zero | Both, first alias 00000000 | Conflict trap |
| low | Both, first alias efffffff | Conflict trap |
| high | Both, first alias 10000000 | Conflict trap |

Each conflict trap matched 8000263e / cause 2 / 32879793. Changing
bit 28 in the first alias word did not change the bad bit 12 of the
straddling instruction. Each control ran once. Changing the sets can
also change arbitration and timing. This narrows the stimulus without
establishing which register, RAM or external signal is responsible.

**Decision.** Reject this routing configuration. Keep the 72 MHz
multicycle desktop. M4 remains open. Next compare the returned
32-bit words with their queued halfwords during consecutive refills,
preserving the failure case as a control when instrumentation changes
placement. Include the fast-RAM branch test independently because it
does not use SDRAM. No new desktop IPC is claimed for these routes.

### Trap readback with fixed routing

Use `sh tests/spectre-mpu/split.sh /tmp/split.bin readback` with the
same RAM uploader. On entry to the trap handler the first two loads
read 0x8000263c and 0x80002640. The handler checks the complete words
87936789 and 84633287, including the adjacent halfwords. This mode's
CRC is 242ec1d1. The original seven modes retain their exact binaries.

For the 30/2 routing experiment, hold the placed and routed design
fixed and vary only the SDRAM clock phase. In a copy of routed.json
change the clocks rPLL PSDA_SEL from 1010 to the corresponding
four-bit string, retaining the trailing space, then repack with
`gowin_pack -d GW2A-18C`. Repacking at 1010 reproduced the original
bitstream byte for byte for each of the three routes below. The
core ran at 72 MHz throughout.

| Timing weight / exponent | Seed | Phase codes (decimal) | Readback probe |
|---|---:|---|---|
| 30 / 2 | 1 | 8, 9, 10, 11, 12 | Five matching conflict traps. Both words correct on subsequent loads. |
| 30 / 2 | 2 | 9, 10, 11 | Three generic failures, no matching trap signature. |
| 20 / 3 | 1 | 10 | Pass |

The repeated trap and correct later reads disfavor a persistent bad
word. This is a software read **after** trap entry. It cannot sample
the bus on the fetch edge, prove the cause is the queue, or rule out
an intermittent transfer problem. No phase change was adopted.

### Fetch queue transition and timing checks

Run `sh tests/spectre-mpu/queue.sh` from the HDL root. This elaborates
the same pipe7 controller with test-only outputs. With observation off,
the counter-enabled pipe7 CPU RTLIL remained byte-identical to the
measured build.

The check first asks Yosys for an admissible join of 8793 and 3287.
Then it proves one transition of a packed 64-bit reference FIFO
against the controller's four halfwords. Start with at most four
valid halves, at most two while a live fetch is pending, a complete
32-bit instruction for an express drop and zeros in unused data and
fault positions. These invariants hold on reset. For arbitrary data
and acknowledgement, the next count, bounds, halfwords, fault marks
and padding agree, including simultaneous shifts and appends. A scratch
mutation flipping bit 12 of a full incoming word in the reference
model failed the check as expected.

The model takes the controller's move and refill decisions as inputs.
It does not verify those decisions, the incoming bus data, physical
setup or hold, or whether a particular state occurs in a desktop run.

Three isolated alternatives used the same bus and two-store cache.
All four retirement traces matched for each alternative, taking
209,923 cycles in total each, identical to pipe7. Slow-corner results
below use width 5 and timing-oriented router 1.

| Queue insertion trial | Placement 0 MHz | Placement 4 MHz |
|---|---:|---:|
| Explicit selection on acknowledged arrival | 64.52 | 72.00 |
| Preload the vacant position before acknowledgement | 70.41 | 66.59 |
| Preload and omit the upper-only second-half mask | 59.98 | 61.57 |

Preloading changes invalid positions. The zero-padding proof is for
pipe7 only. No alternative closed both timing checks.

### Distinct timing-router configurations

The Gowin timing tool now groups generated bitstreams by SHA-256 of
all non-comment lines. Header metadata can differ even when the
configuration is identical. On both the UART and SD builds of pipe7
(width 5, two stores, route option 1), the groups were **0, 1+2, 3,
4**. Options 1 and 2 are one configuration per build. Four passing
timing reports therefore give three distinct passing payloads per ROM.
Option 0 still fails 44 core setup endpoints. This is separate from
the three nextpnr seeds.

The additional runs below used the physical Tang Nano 20K at 72 MHz.
Each tested pin report matched all 76 assignments. The card image was
read without modification. IPC came from a separate RAM-loaded
counter kernel using the SD apps.

Placement 1 verified SD CRC c6a3f346 and displayed hashes 2c0a1fde,
53788a78 and 082bd34f at frames 452, 464 and 485 with zero misses.
It passed all four forwarding cases, the split readback test and
39/39 diagnostics. The classifier returned 354774 and 434626 in
11,707,932 µs. The interrupt probe recorded 3,985,317 SDRAM
iterations, 2,001 timer interrupts, 106 cycles maximum lateness,
128 claims, completions and bytes, and 720,252 WFI cycles.

| Placement 1 counter window | Instructions | Clocks | IPC |
|---|---:|---:|---:|
| All 20 presentations | 1,120,520,810 | 3,324,350,221 | 0.3371 |
| After startup | 216,307,621 | 592,693,565 | 0.3650 |
| Main | 23,471,541 | 85,955,909 | 0.2731 |

The nine scripts passed with 61 presentations. Four extra navigation
runs added 16. The 20 End/Home inputs took 99.8–132.3 ms to flip
(median 109.5 ms). All eight soak blocks of 1,024 frames matched
47a4da84, without discontinuities, incorrect frames or missed lines.

Placement 3 passed the same four forward probes, the split readback
case and 39/39 diagnostics. Classifier digests matched at 11,707,933
µs. The interrupt probe recorded 3,985,309 SDRAM iterations,
2,001 timer interrupts, 106 cycles maximum lateness, 128 claims,
completions and bytes, and 720,252 WFI cycles.

| Placement 3 counter window | Instructions | Clocks | IPC |
|---|---:|---:|---:|
| All 20 presentations | 1,116,874,454 | 3,312,259,768 | 0.3372 |
| After startup | 215,055,418 | 587,879,791 | 0.3658 |
| Main | 23,471,248 | 85,973,636 | 0.2730 |

All nine scripts passed with 60 presentations. Four extra Files
replays added 16. The 20 End/Home samples took 99.7–133.5 ms
(median 107.9 ms). The 8,192-frame soak matched 47a4da84 in
all eight blocks with zero discontinuities, incorrect frames or
missed lines. No new physical panel observation was requested.

The initial SD load verified 001ef460 bytes and c6a3f346 but
reported 53788a78, 082bd34f and ae717eb3 at frames 461, 490
and 535. All three had zero missed lines and status 1e. This
passes the loader's CRC and scan progress checks. It does not
match the previous three-hash sequence.

Five more volatile loads in order 3, 4, 3, 1, 3 verified the same
card CRC and reproduced the later sequence on **all five** boots,
with zero missed lines and status 1e. The first sample fell between
frames 464 and 475, the second between 486 and 491, the third
between 530 and 536. The change therefore also occurred on two
previously matching configurations. The sample logs do not establish
which earlier update changed or why. The independent known-page
scanout test is the stronger repeatability check here.

The three distinct timing-passing vendor configurations now have
successful 72 MHz desktop and scanout runs. Their measured IPC ranges
are 0.3371–0.3373 overall, 0.3650–0.3659 after startup and
0.2730–0.2731 for Main. These do not clear the separate nextpnr
seed or all-placement timing requirements.

### Execute-stage data lookup trials, 28 December

These scratch builds use a spare instruction lookup to speculate
about the effective address. The real bus transaction still requires
the complete word address, permission and tag checks. Advancing the
hint tells the cache it can look up the next instruction while
answering this request. A page guess uses the base register above
bit 11 and the effective address below bit 12. It can be wrong on
a page crossing.

| Counter-enabled pipe7 trial | Simulation clocks | Placement 0 MHz | Placement 4 MHz |
|---|---:|---:|---:|
| Original | 209,923 | 68.903 | 72.559 |
| Full address, advance hint | 207,594 | 64.21 | 63.38 |
| Zero-offset base only, advance hint | 209,902 | 63.69 | 64.88 |
| Page guess, ordinary lookup schedule | 207,867 | 57.64 | 71.75 |
| Full address, ordinary lookup schedule | 207,867 | 67.41 | 62.69 |

All 16 retirement comparisons passed. The maximum saving on these
programs was 2,329 cycles (1.11%). All eight new slow-corner routes
missed 72 MHz. The closest one still had two setup violations. No
desktop speedup is inferred. Keep the registered lookup source.

### Preloading the vacant fetch queue position on the board

This experiment lets memory data reach vacant halfwords before
acknowledgement. Only the acknowledged count makes the data valid.
It changes the padding contract, so this is a separate experiment
from the symbolic check. Gowin timing router 1 measured 70.409,
71.853, 71.853, 66.951 and 66.594 MHz across placements 0–4.
The corresponding core setup violation counts were 27, 1, 1, 65
and 189. No placement qualified.

For an independent diagnostic, nextpnr seeds 1–3 at weights 20/3
estimated 88.54, 90.59 and 90.56 MHz. All three ran at 72 MHz,
passed the four forwarding probes, the split readback probe and all
39 diagnostic checks per image. Seed 2 verified CRC a9686417 and
announced the start of training, then sent no complete next line
before the 22-second timeout. No desktop test was attempted on
that image. Seeds 1 and 3 returned both expected classifier digests
in 11,707,922 and 11,707,921 µs respectively.

Both remaining images passed all nine scripts (59 presentations
each) and four additional Files replays (16 each). For 20 navigation
inputs per image, seed 1 took 99.3–124.2 ms to flip, median 107.9 ms.
Seed 3 took 101.2–134.7 ms, median 108.7 ms. The identical simulation
cycle totals and relocated hardware failures give no reason to adopt
the preload variant. The multicycle desktop was restored, with HDMI
off confirmed twice. The board runs used SRAM only and left the
installed SD and flash images unchanged.

**Next qualification step.** Keep the verified pipe7 configuration
as a comparison. Target the path from registered bus address through
cache response selection into CPU control, and check the critical
paths from block RAM in the vendor tool. Require a candidate to close
placement 0 as well as the other placements before using it as a
replacement. Repeat the split readback, classifier and independent
desktop runs even when the diagnostic suite passes.

### Separating response selection from cache acknowledgement

On the direct cache, a successful line read and a read from the
already-written portion of a burst both use the same RAM output.
Four experiments removed their tag-hit conditions from the data
multiplexer. Each kept the original acknowledgement and permission
logic. They differ only in what feeds the processor when no read
is acknowledged, under the interface assumptions below.

| Data selection, width 5, timing router 1 | Placement 0 MHz | Placement 4 MHz |
|---|---:|---:|
| pipe7 baseline | 68.903 | 72.559 |
| Select fabric by RAM request, otherwise prefer forwarded, arriving or direct data | 66.331 | 71.617 |
| Same, select forwarded data by pending full-word match | 68.761 | 72.073 |
| Select shared data by address before the pending-word match | 65.094 | 68.14 |
| Same, select fabric by its acknowledgement | 65.658 | 64.609 |

All four passed the four retirement comparisons and 60,000 cache
requests each, including 7,394 reads during fills, 3,716 device
launches and 85 restarts per trial. No option closed both placements.
No board loading or IPC improvement is claimed for these changes.

Run `sh tests/spectre-mpu/cache-response.sh build/spectre-mpu/NAME/board.il`
on the **direct cache with two stores**. This checks the generated
cache against a word-level bus model. It derives the uncached range
from the physical address intervals, requires the youngest matching
full store to win, and checks fill order, accepted stores, shared reads
and fabric responses. The second store cannot exist without the first.
A direct read cannot overlap a pending write, and a fill targets a
private line. Without the state invariants, comparing the alternatives
found counterexamples such as a simultaneous pending store and fill.
The check proves the invariants at reset and across a transition under
two assumptions. RAM requests exclude a fabric acknowledgement, and
fill beats occur only in an active burst without an extra beat after
the last. The arbiter and RAM implementation are outside this proof.

All five generated designs passed. A negative control that returned
the front entry instead of the matching younger back entry failed.
The checks do not establish physical arrival times, RAM contents or
correct behavior of the external device.

### Shorter return stack entries

The compact return prediction trials stored address bits 31, 29
and 22:1 in each 24-bit entry. The reconstructed guess zeroed
the omitted bits and retained the full execution-stage comparison
against ra with bit zero cleared. All four architectural retirement
comparisons passed for each depth.

| Entries | Simulation cycles | Placement 0 MHz | Placement 4 MHz |
|---|---:|---:|---:|
| 8 full words (pipe7) | 209,923 | 68.903 | 72.559 |
| 8 packed | 209,923 | 63.15 | 55.12 |
| 4 packed | 209,935 | 65.64 | 67.31 |

The shallower trial spent the extra 12 cycles in the directed program.
The reduced state did not yield more timing margin. Both trials
remain outside the board design.

### Priority cuts and reproducible placement 0

The priority cut budget controls how many ways ABC considers
covering a logic node. It does not change the pipeline depth.
Use Homebrew Yosys 0.72+post ce77108c5, the instrumented direct
cache pipe7 with two stores, `SPECTRE_MAXLUT=5 SPECTRE_CUTS=16`,
and Gowin route option 1. The board build records both choices.
Run `python3 -B tools/spectre-mpu/gowin_timing.py BUILD --mhz 72 --route-option 1 --places 0,1,2,3,4 --require-timing`
on each ROM separately. The default uses the installed ABC9 script.
An explicit budget pins its mapping sequence and adds `-C` to
`&if`. Regenerating the 16-cut UART netlist from the new helper
matched the exploratory vendor netlist byte for byte.

| UART cuts | Place 0 MHz | 1 and 2 | 3 | 4 | Failed core setup endpoints |
|---|---:|---:|---:|---:|---|
| Installed default | 68.903 | 72.021 | 72.031 | 72.559 | 44 at 0 |
| 4 | 65.763 | | | | 207 at 0 |
| 7 | 64.035 | | | | 379 at 0 |
| 9 | 60.724 | | | | 338 at 0 |
| 10 | 59.676 | | | | 285 at 0 |
| 11 | 61.855 | | | | 219 at 0 |
| 12 | 72.015 | 72.757 | 72.639 | 68.672 | 20 at 4 |
| 13 | 59.539 | | | | 480 at 0 |
| 14 | 67.693 | | | | 76 at 0 |
| 15 | 64.509 | | | | 108 at 0 |
| 16 | 72.137 | 75.238 | 73.237 | 67.264 | 130 at 4 |
| 17 | 62.949 | | | | 304 at 0 |
| 18 | 61.695 | | | | 308 at 0 |
| 20 | 63.291 | | | | 209 at 0 |
| 24 | 68.156 | | | | 26 at 0 |
| 28 | 56.770 | | | | 527 at 0 |
| 32 | 71.398 | | | | 4 at 0 |
| 40 | 61.590 | | | | 463 at 0 |
| 48 | 72.360 | 76.123 | 72.802 | 66.041 | 110 at 4 |

For 12, 16 and 48 cuts, placements 1 and 2 again generated identical
configuration payloads. Blank cells are untested. Combining placement
0 from one netlist with placement 4 from another would conceal
the remaining placement sensitivity.

The Tang Nano ran the 16-cut UART placement 0 at 72 MHz. All four
forwarding cases, split readback and 39 diagnostic cases passed.
The classifier reproduced 354774 and 434626 in 11,707,932 µs.
The interrupt probe reported 3,985,313 SDRAM iterations, 2,001 timer
interrupts, 106 clocks maximum lateness, 128 claims, completions
and bytes and 720,252 WFI clocks.

| Desktop window | Retired | Clocks | IPC | Clocks to save for 0.5 IPC |
|---|---:|---:|---:|---:|
| All 20 presentations | 1,116,633,615 | 3,311,622,648 | 0.3372 | 1,078,355,418 |
| After first presentation | 214,497,877 | 586,030,153 | 0.3660 | 157,034,399 |
| Main | 23,347,878 | 85,545,795 | 0.2729 | 38,850,039 |

The timing change leaves the same cycle budget problem. At fixed
work, saving 32.6% of total clocks would consume 70.4% of the
combined data and fetch starvation clocks if those were the only
sources of improvement.

The same placement passed nine desktop scripts with 60 presentations
and four extra Files replays with 16 more. For 20 End/Home inputs the
minimum, median and maximum were 99.7, 109.0 and 135.2 ms. All eight
1,024-frame blocks matched signature 47a4da84 with zero discontinuities,
wrong frames or missed lines.

The separate 16-cut SD boot ROM closed placement 0 at 72.14 MHz with
zero synchronous violations. Both images passed the 76-pin check.
The board verified 0x001ef460 bytes with CRC c6a3f346. At frames
483, 495 and 536 it returned 53788a78, 082bd34f and ae717eb3 with
zero misses and status 1e. These checks used telemetry. The card
and flash were unchanged. The ordinary desktop was restored with
HDMI off.

### Independent router controls

With the original pipe7 mapping and 20/3 placer parameters, nextpnr
router2 stalled on seeds 1, 2 and 3. The runs stopped at 3,473,
4,314 and 3,932 iterations with 42, 39 and 26 routing resources
still overused. Each count was unchanged for over 2,000 iterations.
None produced a loadable image. These are incomplete routes, not
board failures or frequency measurements.

On the same three UART netlists, changing the vendor router alone
did not rescue placement 4. Values below give slow-corner MHz
followed by the number of failing core setup endpoints.

| Cuts | Route 0 | Route 1 | Route 2 |
|---|---:|---:|---:|
| 12 | 63.322 (416) | 68.672 (20) | 68.429 (83) |
| 16 | 65.457 (435) | 67.264 (130) | 66.978 (235) |
| 48 | 66.775 (379) | 66.041 (110) | 67.562 (212) |

### Retiring on the data acknowledgement

These scratch builds retire an aligned ordinary LW, a normal store,
or both when the data reply succeeds. LW forwards the word from
the bus. The store shortcut excludes writes that could overlap
queued instructions. Faults, subword loads, LR/SC and AMOs keep
the original path. The tests use 5-input mapping with the installed
cut budget and route option 1.

| Eligible operation | Simulation clocks | Saved | Place 0 MHz | Place 4 MHz |
|---|---:|---:|---:|---:|
| Original pipe7 | 209,923 | 0 | 68.903 | 72.559 |
| LW | 209,626 | 297 | 51.68 | 55.35 |
| Store | 209,326 | 597 | 51.27 | 53.09 |
| Both | 208,972 | 951 | 55.52 | 51.62 |

Each variant matched the multicycle reference over the directed
case and three random programs, with 34,958 retired instructions,
61 faults and 920 traps per variant. The combined change saved
0.45% of these test cycles. This workload includes injected stalls
and interrupt handling. Its saving does not predict desktop IPC.

Even on the better placement of each variant, a path from a bus
address register to bus_ahead took 15 or 16 logic levels and missed
setup by 4.12 to 4.95 ns. The six routes had 731 to 1,849 failing
core setup endpoints apiece. No variant went onto the Nano. Keep
retirement isolated from the bus acknowledgement. A new data path
should break that dependency before attempting to use the saved cycle.

### Three 16-cut nextpnr seeds

The standard 20/3 placer and router1 used the same mapped UART design
at 72 MHz. The serial launcher and the desktop both used the physical
Tang Nano 20K. All 76 I/O cells matched the sites and buffer types
of the working pipe7 reference. Each seed passed all four forwarding
cases, the split-instruction test and 39 diagnostics. All three
received the same classifier binary with verified CRC a9686417.

| Seed | nextpnr estimate MHz | Classifier µs | Desktop scripts | Presentations | End/Home median ms |
|---|---:|---:|---:|---:|---:|
| 1 | 99.97 | Failed before training | Skipped | | |
| 2 | 93.26 | 11,707,922 | 9/9 | 61 | 111.4 |
| 3 | 101.53 | 11,707,933 | 9/9 | 60 | 108.9 |

Seeds 2 and 3 matched both classifier digests and added 16 more
presentations per seed on the four navigation replays. For 20
End/Home inputs per seed, ranges were 99.8–134.3 and 99.4–132.4 ms.
Both probes saw 2,001 timer interrupts and 128 claims, completions
and bytes. Maximum lateness was 206 and 106 clocks respectively.

The 16-cut mapping used 14,824 LUT4s and 4,016 ALUs, versus 14,588
and 4,020 for the original. Both used 41 of 46 BSRAMs. The logic
depth report showed ten levels from boot_data to CPU control
instead of twelve. Six levels still preceded fast RAM write enable.
These counts omit routing delay. They do not locate the seed 1 fault.

Seed 1 failed on three separate SRAM loads. The first two printed
garbled heap-size errors followed by an incomplete FPR EXIT 1 line.
The third trapped with mepc 800003f8, mtval 0000005b and mcause 6.
The monitor reports those CSRs in that order. The classifier ELF at
that address contains ccd8, a compressed store of a4 to 28(s1) in
insert_free. The misaligned address would imply s1 = 0x3f if the
expected store executed with an accurate address calculation. The
routine had already loaded a word via a0 at 800003ce, copied a0 to
s1 at 800003d2 and called log2_word, which does not write s1. A
wrong effective address, operand, instruction or corrupted diagnostic
could explain the observation. This is insufficient evidence of a
software allocator defect.

### A repeatable store failure at 800003f8

The [allocator probe](../tests/spectre-mpu/heap.S) preserves the
classifier bytes at 800002b2–800002e3 and 800003ca–800003f9,
including the call to log2_word and the compressed store. It checks
the base register and the stored bin number, alternating input
sizes 16 and 1,024. It first runs 100,000 iterations without explicit
eviction, then another 100,000 with data aliases of three code lines.
The test stops after the first store and checks, without editing any
free list. It uses private SDRAM, not an installed app.

The initial 1,032-byte test gave unreadable loader acknowledgements.
Those runs were discarded. Padding to 12 KiB gave the host more time
to change baud rates. All subsequent transfers verified their CRC.
The plain and detailed builds from the repository matched the
respective test binaries byte for byte.

| CRC | Seed 1 | Seed 2 | Seed 3 |
|---|---|---|---|
| 73bf6459 | HEAP TRAP | HEAP PASS | HEAP PASS |
| 3f610b06 | Identical HEAP TRAP twice | HEAP PASS | HEAP PASS |

Both detailed seed 1 loads printed the following before stopping.

```text
800003f8 00000018 00000007 fffffffc 00000000 000186a0 HEAP TRAP
```

The PC matches the classifier. Here the trap is a store access
fault (7) at address 0x18. The handler read s1 as 0xfffffffc,
which plus 28 wraps to 0x18. Expected s1 was 0x80004400. Phase
zero and 100,000 iterations remaining put this on the very first
iteration, before any explicit eviction. The full classifier's
misaligned store and this access fault have different causes and
addresses. The common PC is useful for localization. It does not
prove the same internal fault.

**Disposition.** Keep M4 open and keep the qualified multicycle
default. All 18 explicit cut budgets missed at least one tested
placement. The 16-cut route that passed the full vendor workload
has a failing nextpnr seed. M5's two-store queue, M6's short ALU
overlap and M7's return predictor have working combined board
measurements, with the seed limitation above. No tested configuration
reached 0.5 IPC. Keep the allocator test ahead of the full classifier.
The next diagnostic should compare the incoming a0, the decoded
compressed move, the x9 write and the later x9 read on this same
route. Preserve instruction positions so the test can distinguish
a bad source operand from a lost register write.

### The seed 1 failure is a timing fault (28 December, later)

Each seed's routed design was packed again with nothing changed but
the system PLL's dividers, so placement and routing are the same and
only the core clock differs. The UART tools were run at the matching
baud rates. Every cell below is two loads of the detailed allocator
probe, each with `MPU RAM OK 3f610b06` first. The 72 MHz results of
seeds 2 and 3 are those of the section above; seed 1 at 72 MHz was
repeated here and trapped twice at the same store with the same s1.

| Seed | 54 | 63 | 67.5 | 70.2 | 72 | 75.6 | 81 |
|---|---|---|---|---|---|---|---|
| 1 | pass | pass | pass | pass | trap | | |
| 2 | | | | | pass | pass | fail |
| 3 | | | | | pass | pass | no answer |

The entries are MHz. At 81 MHz seed 2 printed `HEAP FAIL` and seed 3
did not start the RAM stage. Images for 78.3 MHz did not pack, and
86.4 MHz did not start on either seed.

* Seed 1 fails between 70.2 and 72 MHz. It is a path too slow for
  72 MHz, not a defect in the allocator, the cache logic or the
  compressed move. Its two traps at 72 MHz stopped with different
  iteration counts (1869e and 1869a remaining), which also fits a
  marginal path.
* Seeds 2 and 3 fail between 75.6 and 81 MHz. Their margin at 72 MHz
  is 5 to 12 percent at room temperature. Their passes are weaker
  evidence than they look.
* nextpnr estimated 99.97, 93.26 and 101.53 MHz. The board's limit is
  20 to 40 percent lower, so the slow path is one nextpnr does not
  report: it times nothing that starts or ends at a memory.
* The path itself was not found. The 16-cut mapping has ten levels
  from memory outputs into the control unit at 152 endpoints and six
  before the fast RAM write enable; the register file's write data
  comes from a register. A rough delay estimate from each placement
  (0.5 ns a LUT, 0.2 ns and 0.045 ns a tile for a wire, 3 ns guessed
  for a block RAM's output) puts the longest such paths at 12.4 to
  12.9 ns on all three seeds against a 13.9 ns period. It cannot tell
  the seeds apart, but it agrees that these paths sit near the period
  on every placement.

This replaces the next diagnostic named in the disposition above.
Comparing the move to x9 with its readback would follow a symptom.
The next step is a register behind the memory outputs that feed the
control unit (boot ROM, fast RAM, cache data), as was done for the
cache's tags on 27 December, then this same sweep. Ask for a pass at
81 MHz on all three seeds, a margin of one eighth.
