# HDL efficiency review · 15 December 2026

Reviewed [`a18ed38`](https://github.com/hyperswine/hdl/commit/a18ed38c9b93e00275fae520686ce046f9c4a359) using the source, existing Tang Nano 20K build reports and the [board verification record](https://github.com/hyperswine/hdl/blob/a18ed38c9b93e00275fae520686ce046f9c4a359/boards/tangnano20k/rv32imac/README.md). No new synthesis runs or performance benchmarks were conducted for this review.

## Summary

The complete RV32IMAC LoRa system meets its 54 MHz internal clock target and uses 58% of the LUT4 capacity reported by nextpnr. The largest open question is how much area and timing differ from equivalent handwritten RTL. Both builds below use the same HDL library, so their difference cannot answer that question.

The clearest software opportunities are to reuse simulation state across cycles and investigate the cost of general integer arithmetic in RV32 Builtin firmware. Those affect different parts of the system and need separate benchmarks.

## FPGA area and timing

| Resource | RV32IMAC boot diagnostic | Builtin LoRa | Device capacity | LoRa utilization |
|---|---:|---:|---:|---:|
| LUT4 | 9,660 | 12,029 | 20,736 | 58.0% |
| Flip-flops | 1,413 | 1,582 | 15,552 | 10.2% |
| Block RAM | 4 | 15 | 46 | 32.6% |
| MULT18X18 | 4 | 4 | 48 | 8.3% |
| Routed internal Fmax | 56.48 MHz | 56.56 MHz | | |
| Operating clock | 54 MHz | 54 MHz | | |

Values come from the local nextpnr reports `build/imac-54/board-timing.json` and `build/imac-builtin-lora/board-timing.json`. These are separate builds with different firmware and peripherals. The Builtin variant adds a timer and expands the boot ROM from 8 to 32 KiB. It uses 11 additional RAM blocks. The small Fmax difference does not establish a speed improvement.

The physical test recovered five CRC-valid packets in 15 seconds and the UART counter reached 30. That demonstrates end-to-end operation. Internal clock timing alone does not qualify external SDRAM timing across operating conditions.

## What the library generates

[Elaboration](../src/elaborate.fpr) uses structural hashes to share repeated expressions in the circuit graph. The [optimizer](../src/optimise.fpr) folds constant expressions and removes dead nodes. The [RTLIL backend](../src/rtlil.fpr) feeds Yosys directly. The board builds demonstrate block RAM use and mapping of the processor multiplier to four hardware multipliers.

FP-RISC constructs the circuit on the host. Its runtime is present on the FPGA in the Builtin example because the soft CPU executes FP-RISC firmware. A circuit described in FP-RISC does not inherently require that runtime.

## Host simulation

In [`src/sim.fpr`](../src/sim.fpr), `initState` validates the circuit once for `runCycles`. Each call to `advance` then rebuilds name maps, scans for the largest node ID, allocates and zeroes a linear vector, evaluates the entire node list, collects outputs and next register values, and frees the vector.

The linear vector already gives indexed access to intermediate values. The next experiment should resolve names to indices once and reuse the value buffer across cycles. Measure initialization time, steady-state cycles per second and allocation per cycle separately. Compare outputs and register traces against the current simulator before considering event-driven evaluation for low-activity circuits.

This is a source-level assessment. There are no measured host speedups in this review. The [board simulation flow](https://github.com/hyperswine/hdl/blob/a18ed38c9b93e00275fae520686ce046f9c4a359/boards/tangnano20k/rv32imac/build.sh) uses CXXRTL, so its results do not measure the FP-RISC simulator's throughput.

## Processor throughput

The [board cycle model](https://github.com/hyperswine/hdl/blob/a18ed38c9b93e00275fae520686ce046f9c4a359/boards/tangnano20k/rv32imac/README.md) describes a non-pipelined core. For aligned instructions at 54 MHz, the ideal rate for a repeated instruction class is 54 divided by its cycle count, in millions of instructions per second.

| Instruction class | Code location | Cycles | Ideal MIPS |
|---|---|---:|---:|
| Integer ALU or multiply | BRAM | 5 | 10.8 |
| Integer ALU or multiply | SDRAM | 11 | 4.9 |
| Load word from SDRAM | SDRAM | 19 | 2.8 |
| Divide or remainder | BRAM | 38 | 1.4 |

These rates exclude additional stalls such as SDRAM refresh. Application throughput also depends on instruction mix and alignment. The cycle counts follow from the processor and memory architecture.

## Firmware footprint

| LoRa implementation | Local boot image | Bytes |
|---|---|---:|
| [Assembly](https://github.com/hyperswine/hdl/blob/a18ed38c9b93e00275fae520686ce046f9c4a359/boards/tangnano20k/rv32imac/lora.S) | `build/imac-54-lora-sim/boot.bin` | 428 |
| [FP-RISC Builtin](https://github.com/hyperswine/hdl/blob/a18ed38c9b93e00275fae520686ce046f9c4a359/boards/tangnano20k/rv32imac/builtin/demo.fpr) | `build/imac-builtin-lora/boot.bin` | 20,892 |

The Builtin image is **48.8 times as large**. It includes a reusable [driver](https://github.com/hyperswine/hdl/blob/a18ed38c9b93e00275fae520686ce046f9c4a359/boards/tangnano20k/rv32imac/builtin/sx1262.fpr), startup and runtime support. The linked ELF contains allocation routines, arbitrary-precision integer helpers and software 64-bit division and remainder routines. Symbol presence alone cannot establish their execution cost or explain the entire size difference.

The assembly example specializes the packet and command sequence. To isolate compiler costs, compare equally specialized implementations and measure linked bytes and cycles per SPI byte. Keep the reusable driver as a separate workload.

## Priorities

1. **Benchmark the simulator and reuse its working storage.** Start with a small combinational circuit and a larger sequential design. Record both runtime and allocation.
2. **Compare generated and handwritten RTL.** Match register boundaries, reset behavior, memory ports and DSP use. Check equivalence, then compare area and routed timing with the same tools, constraints and placement seeds.
3. **Measure fixed-width arithmetic in RV32 Builtin.** Compare linked symbols, image size and execution cycles while preserving MMIO ordering and timer wraparound.
4. **Target hardware optimizations where the comparisons show a gap.** Inspect mux depth, arithmetic widths and redundant logic remaining after Yosys.
5. **Track regressions.** Retain tool versions, seeds, timing and resource reports for representative circuits. Record failed routes alongside successful ones.
