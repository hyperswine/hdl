# hdl — Source-Only Embedded HDL Library for FP-RISC

A pure, source-only embedded hardware description language for describing, validating, simulating, and exporting digital circuits in FP-RISC, following `fprisc/docs/2026-11-30-HDL-BUNDLE-PROPOSAL.md`.

## Status: Milestones 1, 2 & 3 Complete

- **Core (`src/`, `hdl.fpr`)**:
  - `src/bits.fpr` — arbitrary-width bit vectors (`1..60` bits) with explicit masking, slicing, concatenation, zero/sign extension, truncation, bitwise, and arithmetic operations.
  - `src/ir.fpr` — canonical immutable circuit graph IR (`Op`, `Node`, `RegSpec`, `OutputPort`, `Circuit`, `Diagnostic`).
  - `src/signal.fpr` — combinational & sequential `Signal` AST, primitives, `regState`, `regDef`, `regWithEn`, and `mealy`.
  - `src/elaborate.fpr` — elaboration (`elaborate`, `elaborateSeq`) into a deduplicated canonical `Circuit` graph with explicit named register identity.
  - `src/validate.fpr` — pure circuit validation returning `Result Circuit (List Diagnostic)`.
  - `src/sim.fpr` — deterministic combinational (`evalCircuit`) and synchronous cycle-based (`initState`, `step`, `runCycles`, `runTrace`) simulation.
  - `src/verilog.fpr` — deterministic, synthesizable Verilog-2001 emitter (combinational and synchronous `always @(posedge clk)`).
  - `src/vcd.fpr` — IEEE 1364 VCD waveform exporter (`emitVcd`).
- **Reusable Components (`components/`)**:
  - `components/decoder.fpr` — `oneHotDecode`, `muxList`, balanced `treeReduce`.
  - `components/alu.fpr` — parameterised W-bit 8-operation ALU (`ADD`, `SUB`, `AND`, `OR`, `XOR`, `SHL`, `SHR`, `ULT`, `zero`, `neg`).
  - `components/pwm.fpr` — parameterised W-bit synchronous PWM generator.
  - `components/memory.fpr` — parameterised synchronous register file (`regFile`).
  - `components/uart.fpr` — synchronous 8N1 UART transmitter (`uartTx`) with configurable baud divider.
- **Examples (`examples/`)**: `fulladder.fpr`, `rippleadder.fpr`, `counter.fpr`, `shiftreg.fpr`, `trafficlight.fpr`, `alu.fpr`, `pwm.fpr`, `uart.fpr`.
- **Sol Workflow (`project.sol`, `tools/`)**:
  - `sol project.sol test` — runs the 33-check `std/test` suite (`tests/run_all.fpr`).
  - `sol project.sol build examples/uart.fpr` — emits Verilog into `build/uart.v`.
  - `sol project.sol verify` — emits Verilog for all 8 examples and cross-checks them with `iverilog -g2001 -Wall` and `yosys` when installed.
