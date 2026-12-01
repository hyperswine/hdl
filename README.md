# hdl — Source-Only Embedded HDL Library for FP-RISC (`v0.1.1`)

A pure, source-only embedded hardware description language for describing, validating, optimising, simulating, and exporting digital circuits in FP-RISC, following `fprisc/docs/2026-11-30-HDL-BUNDLE-PROPOSAL.md`.

## Status: All 5 Milestones Complete (`v0.1.1`)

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
  - `sol project.sol test` — runs the core `std/test` suite (`tests/run_all.fpr`).
  - `sol project.sol build examples/rv32cpu.fpr` — emits Verilog into `build/rv32cpu.v`.
  - `sol project.sol verify` — emits Verilog for all 10 examples and cross-checks with `iverilog` and `yosys` when installed.
  - `sol project.sol synthesise` / `sol project.sol flash` — Tang Nano 20K bitstream synthesis and flashing.

## Composing stateful components

Combinational components compose through ordinary functions and records. A full adder returns its sum and carry as signals. A pipelined reduction also returns its latency so callers can align other signals with its result. The same principle applies to feedback: a component should expose the current values its caller needs and own the names, widths and reset values of its registers.

Declare a register once with `H.register`. Its `current` field is a signal that can feed any number of expressions. Calling `bindNext` produces the register definition for `elaborateSeq`. Both operations construct immutable circuit descriptions during elaboration. The circuit updates its registers together on the clock edge.

```haskell
counter en =
  count = H.register "count" 8 0;
  incremented = H.add count.current (H.constBits 8 1);
  next = H.mux en incremented count.current;
  H.elaborateSeq [count.bindNext next] [("count", count.current)].
```

The RV32 core uses one register file for operand reads, writeback and debug outputs. In the excerpt below, `rf.read` takes a hardware address signal and builds a multiplexer. `rf.slot` takes an elaboration-time integer and exposes a fixed slot directly. `rf.write` supplies the write port and returns the bank's register definitions. Slot zero is hardwired when the last argument to `declareRegFile` is `True`.

```haskell
rf = Mem.declareRegFile "{name}_x" 8 32 True;
aVal = rf.read rs1;
bReg = rf.read rs2;
# Compute wbEn and wbData using the operands and instruction.
regs = pcReg.bindNext nextPc :: rf.write wbEn rd wbData;
{ pc = pcReg.current, x1 = rf.slot 1, x2 = rf.slot 2, regs = regs }.
```

Supply one definition for each referenced register when assembling the circuit. Validation reports missing or duplicate definitions and width mismatches. Instance names still identify registers within the circuit, so give independent instances distinct names. Existing callers can continue to use `regState`, `regDef`, `mealy` and the one-call register-file constructors.

## Run an example on the Tang Nano 20K

From the repo root, put FP-RISC and OSS CAD Suite on PATH. On this Mac:

```sh
export PATH="$HOME/Documents/Libs/oss-cad-suite/bin:$PATH"
sh tools/tang-demo.sh trafficlight
fpr sol project.sol load build/tangnano20k/trafficlight/trafficlight.fs
```

Substitute any example filename stem for `trafficlight`. Each demo uses the
27 MHz oscillator and the six onboard LEDs. The upload targets volatile SRAM.
Power cycling reloads the board's stored image.

On 2026-11-30, after loading `blinky_tn20k` into SRAM, the board operator
visually confirmed that the six onboard LEDs counted in the expected binary pattern.

| Example | What the LEDs show |
| --- | --- |
| fulladder | LED0 is sum, LED1 is carry, and LEDs 3–5 display the three input bits. |
| rippleadder | LEDs 0–3 display the sum of two changing four-bit operands. LED4 is carry. |
| counter | The low six bits of a counter advancing about six times per second. |
| shiftreg | LEDs 0–3 show a pattern shifting through four stages. |
| trafficlight | LED0, LED1 and LED2 represent green, yellow and red. |
| alu | LEDs 0–3 show the result nibble. LED4 is zero and LED5 is negative. |
| pwm | LED0 changes brightness. LEDs 1–4 display the duty setting. |
| uart | LED0 shows TX and LED1 shows busy as the transmitter repeats 0x55 at visible speed. |
| rv32cpu | Register x1 accumulates the sum from 5 down to 1 and stops at 15. |
| blinky_tn20k | Six LEDs count in binary, advancing about every 0.155 seconds. |

## Emit a Tang Nano netlist directly

`H.emitRtlil moduleName circuit` returns Yosys RTLIL text or validation diagnostics.
For a board design, `Board.emitRtlilBundle moduleName circuit` includes the
pin constraints generated from its ports. The synthesis command reads RTLIL
directly and uses Yosys to map the generic cells to Gowin primitives.

```sh
fpr sol project.sol synthesise examples/blinky_rtlil_tn20k.fpr
```

In `build/`, this produces `blinky_rtlil_tn20k.il` (direct netlist),
`blinky_rtlil_tn20k.cst` (pin constraints), `blinky_rtlil_tn20k.json`
(mapped netlist), `blinky_rtlil_tn20k_pnr.json` (routed design), and
`blinky_rtlil_tn20k.fs` (bitstream).

## RV32IMAC processor

The [Tang Nano 20K processor](boards/tangnano20k/rv32imac/README.md) adds a multicycle RV32IMAC core with BRAM boot, DSP multiplication and onboard SDRAM.

## Licence

MIT, see [LICENSE](LICENSE).
