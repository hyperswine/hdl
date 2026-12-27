# Improved RV32IMAC

This core executes one instruction at a time. It exports the same
`rv32imac` module and bus interface as the original. Select one per design.
It shares the original compressed instruction expander and divider.

* The bus address comes from registers. A fetch address is worked out when the
  program counter moves, at retirement or on a trap, and so is the address of
  the second half of a split fetch. Block RAMs and decoders behind the bus
  start a clock with the address.
* Execute registers the effective address before issuing a memory transaction.
* Registered request controls, byte enables and write data stay stable during waits.
* Both operands sit in registers through execution.
* Two 32 × 32 copies in distributed RAM supply those operands. They are read
  without a clock at `rs1` and `rs2` of the instruction register, so the
  read is a register-to-register path. Both copies are written in the clock
  after retirement, from a registered copy of the value. A validity bitmap
  makes unwritten registers read as zero after reset.
* A separate multiply state combines four registered DSP partial products.
  Multiply and read-modify-write AMOs take an extra cycle. The baseline WCET
  manifest does not describe this core.

[Spectre-MPU](../../boards/tangnano20k/spectre-mpu/README.md) uses
`modulesConfigured True True` for machine mode and the scene vector
extension. There `fetch_pc` carries the
address after the current instruction, so its cache can look a fetch up while
that instruction retires. Run `sh boards/tangnano20k/spectre-mpu/build.sh sim` to test
the complete system. The original cache benchmarks and timing records
are in the [experiment index](../../docs/2026-12-21-EXPERIMENTS.md).

## Clock and miss counters

[perf.fpr](perf.fpr) adds sixteen counters that say where the clocks go, what kind
of branch or jump retires, how long a cache fill waits for SDRAM and how reads and writes differ, read as `mhpmcounter3` to `mhpmcounter18`. `Core.modulesMeasured machine scene True`
emits a core with them; `modulesConfigured` is the core without. The board's
[README](../../boards/tangnano20k/spectre-mpu/README.md) lists what each
counts and what they cost.
