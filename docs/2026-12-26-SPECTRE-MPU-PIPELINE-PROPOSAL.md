# Spectre-MPU on Tang Nano 20K • pipeline and second-core proposal

26 December 2026 · Proposed · QOS at 72 MHz, 1024 × 600 HDMI active

**Build one in-order RV32IMAC pipeline first.** Keep the current CPU selectable. Measure a sequential front end and a 64-entry two-bit direction predictor on the same pipeline. Try an independent worker core after the primary CPU routes. A second full QOS hart would also need shared-memory correctness, interrupt routing and OS work.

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
