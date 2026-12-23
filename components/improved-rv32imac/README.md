# Improved RV32IMAC

This core executes one instruction at a time. It exports the same
`rv32imac` module and bus interface as the original. Select one per design.
It shares the original compressed instruction expander and divider.

* Execute registers the effective address before issuing a memory transaction.
* Registered request controls, byte enables and write data stay stable during waits.
* Decode captures both operands and holds them through execution.
* Two synchronous 32 × 32 RAM copies supply those operands. Retirement writes both
  copies. A validity bitmap makes unwritten registers read as zero after reset.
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
