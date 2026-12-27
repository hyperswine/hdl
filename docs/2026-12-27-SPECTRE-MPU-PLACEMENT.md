# Spectre MPU placement and cache trials

2026-12-27 · HDL 368e894 with local changes · FP-RISC 74b62fa0 · QOS a5fe9d4d

## Decision

Keep the default direct-mapped build. The optional two-way design uses every block RAM. The physical desktop trial below showed mixed gains. The measurements below separate an isolated renderer trace, simulated RTL and post-route timing.

## Instruction placement

`tools/spectre-mpu/issue/placement.cpp` reads the existing one-hart RV32 trace format and simulates 256 rotations of instruction indices while holding data fixed. `place.py` minimizes fills within the caller's padding budget, breaking ties toward smaller images. The link template places `@TEXT_PAD@` after the fixed entry stub and independently anchors the data sections.

The test runs one synthetic 1024×600 solid frame through the QOS software reference rasterizer and signature loop. It deliberately starts from the prior worst-case placement, with 1,216 bytes after the entry stub. It links and executes both the original and selected layouts and checks the sweep against the stock issue replay. Both traces have 43,034,542 measured instructions and zero missing addresses or unknown opcodes.

| Padding budget | Added bytes | Fills | Asymmetric dual cycles | IPC |
|---|---:|---:|---:|---:|
| 0 | 0 | 13,550,192 | 148,368,528 | 0.2901 |
| 512 | 320 | 33,397 | 40,234,168 | 1.0696 |

At eight extra cycles per fill, the fill difference explains the entire modeled cycle change. This recovers an intentionally bad layout. The original unpadded renderer already had 33,397 fills. Do not extrapolate this improvement to a typical scene, a whole desktop or hardware FPS.

Run `sh tools/spectre-mpu/issue/placement-test.sh /path/to/qos` on macOS with the HDL palette built, GNU RV32 tools and QEMU plugin headers. For other workloads, compile `placement.cpp` with C++17 and run it on a complete binary trace. Pass the CSV, linker template, destination and `--budget N` to `place.py`. The model assumes disjoint code and data lines, one uniformly shifted text region, unchanged instruction lengths and static data placement. Verify the linked ELF by replay. Layout-sensitive branches, relaxation and changes in what executes can invalidate the sweep.

## Allocation policy

FP-RISC `tools/rv32_alloc.py` profiles markers in a training ELF, retains hot bump sequences within a measured object-text allowance and leaves cold sites on the existing refill path. See FP-RISC `docs/2026-12-27-RV32-ALLOCATION-BUDGET.md` for the QEMU regression and the 42-unit Main size experiment. Use the selected binary for a new placement trace. A layout trained before site selection may be stale.

## Two-way cache

`SPECTRE_CACHE=two` selects an 8 KiB, 128-set cache with two 32-byte lines per set. Tags and data are read in parallel. Replacement prefers invalid ways, then the least recently used way. The controller locks the victim through a burst, forwards same-set replacement writes, and preserves write-through byte masks and uncached device ordering. The first synthesis needed 47 block RAMs. Moving the second tag bank to distributed RAM reduced demand to 46.

Both configurations passed the existing 60,000-request RTL memory comparison with competing graphics traffic, byte stores and restarts. A separate two-way run used three addresses spaced 4 KiB apart. A B A C A B produced four fills as expected. The ordinary randomized tests share a seed but timing alters traffic and random choices, so their counts are functional checks only.

| RTL configuration | One-clock replies | Two-clock replies | Device launches | Restarts |
|---|---:|---:|---:|---:|
| Direct | 15,713 | 7,403 | 3,784 | 106 |
| Two-way | 20,065 | 10,445 | 3,744 | 98 |

### Route

Used the QOS screen-space GPU sources from the checkout, the same existing boot ROM and palette, fresh CPU and system RTL, direct pins, CAS 2, 72 MHz, Yosys Gowin synthesis and nextpnr-himbaechel seed 3. These are single-seed estimates. The follow-up hardware run used volatile SRAM programming.

| Cache | LUT4 | DFF | BSRAM | DSP | Routed core estimate |
|---|---:|---:|---:|---:|---:|
| Direct | 10856 | 4976 | 42 | 13 | 93.96 MHz |
| Two-way | 11432 | 4999 | 46 | 13 | 110.46 MHz |

The core constraint was 72 MHz. Both runs warned that the pixel clock could not use dedicated routing. The estimate omits paths to and from memory and multiplier pins. `hidden_paths.py` found paths after block RAM outputs up to 15 logic levels on direct and 18 on two-way. Check the tag-to-CPU path explicitly before relying on nominal slack. No clock change is justified from this run. [Counters and route summaries](../tools/spectre-mpu/issue/placement-results.json) include both clocks and warnings.

To reproduce, set `SPECTRE_CACHE=two` for `boards/tangnano20k/spectre-mpu/build.sh qos`. Leave it unset for direct. For an isolated cache test, follow the cache block of `tests/spectre-mpu/sim.sh` using the generated board and matching GPU sources. Define `CACHE_TWO_WAY` for the directed prefix. The ordinary cache test also runs unchanged against either design.

## Tang Nano 20K desktop validation, 2026-12-27

Both 72 MHz designs passed all nine slot 2 QOS desktop scripts on the physical board. Keep direct as the default. Two-way consumed four additional block RAMs and delivered mixed event latency in this run.

| Input to completed flip, ms | Direct | Two-way |
|---|---:|---:|
| Launch Clock | 4,646.7 | 4,597.6 |
| Launch Files | 5,934.3 | 5,876.8 |
| End/Home median, 20 inputs | 211.8 | 200.1 |
| Move Clock | 153.5 | 155.1 |
| Widen Clock | 200.1 | 170.1 |
| Drag Files outward | 312.0 | 319.5 |
| Drag Files back | 356.5 | 330.8 |

One run per design, direct first. Each included four additional navigation replays. End/Home ranged from 200.0 to 239.1 ms on direct and 192.9 to 235.1 ms on two-way. Other rows are individual events. The kernel reports cycles after consuming input through the first completed flip showing the target state. Divide by 72,000 for milliseconds. These times exclude UART transport and queueing.

Both probes completed 2,001 timer interrupts and 128 serial claims, completions and bytes, with zero errors. Direct and two-way respectively produced 74 and 75 presentation reports with zero scan misses. Both passed row, stopwatch, file preview, focus, drag, resize, minimize and restore assertions. Both ended at live 127, geometry 63 with matching final frame signatures. Two-way emitted an extra launch frame. Only 42 of 75 positionally paired signatures matched overall. Clock contents and event timing can vary. This validates scripted behavior and board counters without asserting pixel identity or physical panel readability.

The FPGA builds used seed 3 and direct pins. The same retained-test and handoff-test binaries ran on both designs with QOS 22ee7447, FP-RISC d6419f04 and installed slot 2 CRC b2b8629e. The older kernel matches the on-card scene types. No SD installer or persistent FPGA programming ran. The desktop can update its journal. This isolates cache changes. It does not measure the new allocation selector or text placement on the desktop. Those still need a matched rebuild of the application pack.

## Profile-guided desktop rebuild on the Tang Nano 20K

The test used the same 72 MHz direct and two-way bitstreams as the preceding trial. Both ran the same pair of RAM-loaded kernels and the same four SD apps. The normal slot 2 kernel and FPGA flash were left intact.

### Build and training

The desktop required the compatible QOS cfe45e57 sources and FP-RISC d6419f04 with the Native P1 compiler changes from 74b62fa0 backported in a scratch tree. Main, Clock, Files and Terra II Classic were linked as RV32 process images at two addresses to check relocation. Clock and Files used the paging adapters. The test did not use a published SDK. The test manifests identify the local compiler and runtime object by digest.

A single-hart RV32 QEMU handoff run counted executed allocation labels with all bump fast paths initially omitted. The profiler separated the game and desktop epochs because their process windows overlap. The two board kernels inherited counts for matching function names with equal site counts, in assembly order. Board-only sites without a match stayed on the refill path. This approximation can misassign counts if sites change order. Budgets are upper bounds on the added fast paths, relative to refill-only code.

| Image | Sites kept / total | Profile hits covered | Extra text (bytes) | Placement padding (bytes) |
|---|---:|---:|---:|---:|
| Retained test | 148 / 2,336 | 63,598 / 65,498 | 13,108 | 128 |
| Handoff test | 148 / 2,390 | 63,598 / 65,498 | 13,108 | 128 |
| Main | 144 / 2,260 | 124,951 / 133,885 | 13,160 | 480 |
| Clock | 27 / 1,123 | 1,336 / 1,880 | 2,388 | 32 |
| Files | 147 / 1,388 | 2,224 / 2,403 | 13,084 | 192 |
| Terra II Classic | 147 / 1,293 | 122,388 / 122,410 | 13,192 | 448 |

The budget was 16 KiB per image except Clock, which had 3 KiB to fit its 512 KiB window. On the second QEMU pass the profiler sampled 1,024 instructions per 65,536. The sweep replayed every fourth sample, retaining cache state across gaps. It tested 0 to 512 bytes of padding in 32-byte increments for each image independently, moving modeled data references inside its estimated extent too. It minimized fills on the direct-mapped 256-line cache. The board kernels use the emulator kernel's offset after the entry section. The other offsets precede process text. Small differences in estimated fills, particularly for Clock, could be sampling noise. No independent two-way tuning or optimality claim is implied. All three emulator runs passed the HUD test including Terra save and return. The physical desktop scripts exercise window operations and do not benchmark the game.

### SD layout

All six standard markers were occupied. A read-only scan verified 6,657 erased sectors after slot 5 on this development card. A scratch-only slot 6 uses marker 0x0736c208 and payload from 0x0736c209, outside the partitions and the original marker table. The provisioning stage checked the card layout, base volumes and erased sectors, verified sector writes and published the marker last. The normal repository installer does not enumerate this extension. Preserve this region when allocating more slots. The desktop can still update its normal paging journal.

A separate audit read the full 5,486-sector pack, matched CRC32 2fe3fcf1, listed all four apps and confirmed all six older marker summaries were unchanged.

### Physical input-to-flip latency

The first two columns repeat the earlier slot 2 measurements. Both trials used direct first, one run per design. Each navigation cell shows the median of 20 inputs including four extra replays. Other rows are single actions. Times in milliseconds exclude UART and queueing. Negative percentages mean lower latency.

| Action | Old direct | Old two-way | New direct | New two-way | New two-way vs new direct |
|---|---:|---:|---:|---:|---:|
| Launch Clock | 4,646.7 | 4,597.6 | 4,943.0 | 4,628.5 | -6.4% |
| Launch Files | 5,934.3 | 5,876.8 | 6,514.0 | 6,117.4 | -6.1% |
| End/Home | 211.8 | 200.1 | 178.8 | 177.7 | -0.6% |
| Move Clock | 153.5 | 155.1 | 159.0 | 163.3 | +2.7% |
| Widen Clock | 200.1 | 170.1 | 167.3 | 169.2 | +1.1% |
| Drag Files outward | 312.0 | 319.5 | 280.8 | 277.5 | -1.2% |
| Drag Files back | 356.5 | 330.8 | 329.0 | 299.1 | -9.1% |

72-direct recorded 75 presentations. End/Home ranged from 169.5 to 218.7 ms.

72-two recorded 75 presentations. End/Home ranged from 168.1 to 203.7 ms.

Both designs passed all nine desktop scripts and four extra navigation replays with zero reported scan misses. Each probe completed 2,001 timer interrupts and 128 serial claims, completions and bytes. Window headers, row state and trial flags agreed across the paired captures. Only 50 of 75 ordered frame signatures matched. The Clock and move scripts differed at their last frame. Live timing can change the content. These tests establish scripted behavior without establishing pixel identity or physical panel readability.

Relative to slot 2, median navigation latency fell 15.6% on direct and 11.2% on two-way. Launches took longer on both. These comparisons include changes in application builds, kernel revision, compiler, compression and placement. They cannot isolate the effects of allocation inlining or layout. A controlled follow-up would use the same source and runtime for a factorial test with each optimization enabled independently.

On the rebuilt pack, two-way helped both launches and the return drag. End/Home differed by only 1.1 ms with overlapping ranges, and moving and widening Clock were slightly slower on two-way. Keep direct as the default pending repeated, order-balanced trials justifying the four extra block RAMs.

After the trials the board booted the original direct-mapped slot 2 desktop. QLink confirmed HDMI off.

## Miss counters, direct against two-way (2026-12-27)

The latency trials above could not separate the caches: one run each, and differences inside the spread. The processor's counters can ([board README](../boards/tangnano20k/spectre-mpu/README.md), `SPECTRE_PERF=1`). Both caches were built with them and each ran the four `retained-test` scripts twice, in the order direct, two-way, two-way, direct.

**Two-way removes a third of the apps' fetch misses and half of their data-read misses, and app code runs 4.5 to 4.7% fewer clocks an instruction.** The graphics service gains 1%. Repeat runs agree to 0.02 clocks an instruction, so the difference is far outside the noise.

| Code | Clocks an instruction, direct | Two-way | Change | Fetch misses per 1,000, direct | Two-way | Data-read misses per 1,000, direct | Two-way |
|---|---:|---:|---:|---:|---:|---:|---:|
| Main | 7.08 | 6.75 | -4.7% | 29.7 | 19.7 | 18.2 | 9.7 |
| Files | 7.01 | 6.69 | -4.6% | 24.9 | 13.7 | 15.0 | 9.0 |
| Clock | 7.38 | 7.05 | -4.5% | 39.1 | 30.1 | 20.1 | 10.7 |
| Graphics service | 6.57 | 6.50 | -1.1% | 7.1 | 4.8 | 8.9 | 7.3 |
| Paint: compare tiles | 7.24 | 7.06 | -2.5% | 5.9 | 0.4 | 37.1 | 32.3 |
| Paint: emit commands | 6.62 | 6.58 | -0.6% | 3.2 | 2.0 | 6.8 | 5.6 |

Each cell is the mean of two runs; the two differ in the last digit shown at most, except the graphics service's fetch misses on direct (6.7 and 7.4). [All four summaries](../tools/spectre-mpu/issue/cache-counters.txt).

What the counters add to the decision:

* **The gain is real but small on this core**, because four of every seven clocks are the state machine. The same misses are a larger share of a pipeline's time: by the proposal's arithmetic for Main (about 2.9 clocks an instruction on a pipeline with the direct cache), the 0.33 clocks two-way saves would be about 11%.
* **A fetch fill costs the same either way**, 26 clocks of waiting for each miss in Main. Two-way lowers how often, not how long.
* **Most of the data wait is not read misses.** In Main a data access takes 4.75 clocks on direct and 4.40 on two-way against 2 for a hit, yet only 4 to 7% of accesses are read misses. Those explain about 1.0 to 1.8 of the 2.4 to 2.75 extra clocks. The rest is not split further by these counters. Stores waiting on the one-entry buffer and device accesses are the candidates.
* **Timing is no worse.** Gowin's slow corner, five placements: direct 69.36 to 72.14 MHz (median 72.05), two-way 71.86 to 72.49 (median 72.04). `gowin_timing.py` needs `--before 'setattr -set ram_style "distributed" system/c:other_tags;'` for the two-way build, as `build.sh` does, or Gowin counts 47 block RAMs.
* Both counter builds passed `diag.py` three times and all four runs had zero scan misses.

| QOS profile with counters, 72 MHz, seed 3 | Direct | Two-way |
|---|---:|---:|
| LUT4 | 12,679 | 12,987 |
| RAM16SDP4 | 32 | 64 |
| Block RAM | 42 | 46 |
| nextpnr estimate | 102.45 MHz | 100.88 MHz |

This does not change the cost: two-way takes the last four block RAMs. It does change the evidence: the default can stay direct for now, but the choice should be made again when the pipeline's fetch path is designed, with these miss rates and not the latency table.

Not measured: the nine-script set, the profile-guided pack on slot 6, 81 MHz, and any workload but the desktop scripts.
