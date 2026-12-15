# Improved RV32IMAC

This experimental core executes one instruction at a time. It exports the same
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
* Optional weighted placement increases the timing weight to 20 and uses
  criticality exponent 3. Compare routed reports before selecting it.

From the repository root with the normal Tang Nano 20K toolchain on PATH, run

```sh
sh boards/tangnano20k/rv32imac/build.sh improved-sim
sh boards/tangnano20k/rv32imac/build.sh improved-core
IMPROVED_PLACEMENT=weighted sh boards/tangnano20k/rv32imac/build.sh improved-core
```

The default 54 MHz diagnostic goes into `build/improved-imac-54`.
Set `CLOCK_MHZ=27` for `build/improved-imac`. Both placements use the same
output directory, so save the first timing report before rebuilding.
The cached SDRAM classifier experiment uses a separate test harness.
