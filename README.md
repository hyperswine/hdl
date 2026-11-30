# hdl — Source-Only Embedded HDL Library for FP-RISC (`v1.0.0`)

A pure, source-only embedded hardware description language for describing, validating, optimising, simulating, and exporting digital circuits in FP-RISC, following `fprisc/docs/2026-11-30-HDL-BUNDLE-PROPOSAL.md`.

## Status: All 5 Milestones Complete (`v1.0.0`)

- **Core (`src/`, `hdl.fpr`)**:
  - `src/bits.fpr` — arbitrary-width bit vectors (`1..60` bits) with explicit masking, slicing, concatenation, zero/sign extension, truncation, bitwise, and arithmetic operations.
  - `src/ir.fpr` — canonical immutable circuit graph IR (`Op`, `Node`, `RegSpec`, `OutputPort`, `Circuit`, `Diagnostic`).
  - `src/signal.fpr` — combinational & sequential `Signal` AST, primitives, `regState`, `regDef`, `regWithEn`, and `mealy`.
  - `src/elaborate.fpr` — elaboration (`elaborate`, `elaborateSeq`) into a deduplicated canonical `Circuit` graph with explicit named register identity.
  - `src/validate.fpr` — pure circuit validation returning `Result Circuit (List Diagnostic)`.
  - `src/optimise.fpr` — pure constant folding, dead-node elimination (`optimise`), and resource/depth analysis (`stats`).
  - `src/sim.fpr` — deterministic combinational (`evalCircuit`) and synchronous cycle-based (`initState`, `step`, `runCycles`, `runTrace`) simulation.
  - `src/verilog.fpr` — deterministic, synthesizable Verilog-2001 emitter (combinational and synchronous `always @(posedge clk)`).
  - `src/netlist.fpr` — versioned JSON RTL netlist backend (`fprisc-hdl-netlist/v1`).
  - `src/vcd.fpr` — IEEE 1364 VCD waveform exporter (`emitVcd`).
- **Reusable Components (`components/`)**:
  - `decoder.fpr` (`oneHotDecode`, `muxList`, balanced `treeReduce`)
  - `alu.fpr` (parameterised W-bit 8-operation ALU)
  - `pwm.fpr` (parameterised W-bit synchronous PWM generator)
  - `memory.fpr` (`regFile`, `regFile2R1W` with hardwired `x0 = 0`, `rom`)
  - `uart.fpr` (synchronous 8N1 UART transmitter)
  - `pipeline.fpr` (`stage`, `pipelineReduce` with depth-1 stages)
  - `rv32core.fpr` (single-cycle RV32I-subset CPU core + machine-code encoder)
- **Examples (`examples/`) & FPGA Constraints (`constraints/`)**:
  - `fulladder.fpr`, `rippleadder.fpr`, `counter.fpr`, `shiftreg.fpr`, `trafficlight.fpr`, `alu.fpr`, `pwm.fpr`, `uart.fpr`, `blinky_tn20k.fpr`, `rv32cpu.fpr`.
  - `constraints/tangnano20k.cst` — pin constraints for Sipeed Tang Nano 20K.
- **Sol Workflow (`project.sol`, `tools/`)**:
  - `sol project.sol test` — runs the 40-check `std/test` suite (`tests/run_all.fpr`).
  - `sol project.sol build examples/rv32cpu.fpr` — emits Verilog into `build/rv32cpu.v`.
  - `sol project.sol verify` — emits Verilog for all 10 examples and cross-checks with `iverilog` and `yosys` when installed.
  - `sol project.sol synthesise` / `sol project.sol flash` — Tang Nano 20K bitstream synthesis and flashing.
