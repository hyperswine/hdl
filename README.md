# hdl — Source-Only Embedded HDL Library for FP-RISC

A pure, source-only embedded hardware description language for describing, validating, optimising, simulating, and exporting digital circuits in FP-RISC, following `fprisc/docs/2026-11-30-HDL-BUNDLE-PROPOSAL.md`.

## Status: Milestones 1–4 Complete (`v0.4.0`)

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
- **Reusable Components (`components/`)**: `decoder.fpr`, `alu.fpr`, `pwm.fpr`, `memory.fpr`, `uart.fpr`.
- **Examples (`examples/`) & FPGA Constraints (`constraints/`)**:
  - `fulladder.fpr`, `rippleadder.fpr`, `counter.fpr`, `shiftreg.fpr`, `trafficlight.fpr`, `alu.fpr`, `pwm.fpr`, `uart.fpr`, `blinky_tn20k.fpr`.
  - `constraints/tangnano20k.cst` — pin constraints for Sipeed Tang Nano 20K (27 MHz clock, S1 reset, 6 active-low onboard LEDs).
- **Sol Workflow (`project.sol`, `tools/`)**:
  - `sol project.sol test` — runs the 37-check `std/test` suite (`tests/run_all.fpr`).
  - `sol project.sol build examples/uart.fpr` — emits Verilog into `build/uart.v`.
  - `sol project.sol verify` — emits Verilog for all examples and cross-checks with `iverilog` and `yosys` when installed.
  - `sol project.sol synthesise` — builds a Tang Nano 20K `.fs` bitstream via `yosys` + `nextpnr-himbaechel` + `gowin_pack`.
  - `sol project.sol flash` — flashes `build/blinky_tn20k.fs` via `openFPGALoader -b tangnano20k`.
