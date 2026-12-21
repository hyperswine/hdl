# hdl — Source-Only Embedded HDL Library for FP-RISC (`v0.1.1`)

A pure, source-only embedded hardware description language for describing, validating, optimising, simulating, and exporting digital circuits in FP-RISC, following `fprisc/docs/2026-11-30-HDL-BUNDLE-PROPOSAL.md`.

## Toolchain

This repository is an `fpr.toml` project pinned to exactly fpr 0.23.0. Install it once with `fprmeta install 0.23.0`; the `fpr` launcher then picks it inside this directory, and any other `fpr` refuses the project. `fpr run -- test` (or `fpr sol project.sol test`) runs the checks. Bare-metal FP-RISC firmware for the [RV32IMAC board](boards/tangnano20k/rv32imac/README.md) also needs fprisc's machine and runtime sources: `fprisc.lock` names the commit, and `tools/fprisc-pin.sh` builds it in a worktree at `../fprisc-pin-<commit>`. Packages built from this source keep their own `min_fpr` in the registry.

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
  - `sol project.sol manifest` — regenerates the RV32IMAC WCET timing manifests in `boards/tangnano20k/rv32imac/wcet/`.
  - `sol project.sol synthesise` / `sol project.sol flash` — Tang Nano 20K bitstream synthesis and flashing.
  - `sol project.sol artys7 ...` — Arty S7-50 bitstreams, loading and checks (see [Run on the Arty S7](#run-on-the-arty-s7-50)).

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

## Clock domains

A register belongs to a clock domain: a clock, an edge, and a reset. `H.register` uses the default
domain (rising `clk`, synchronous active-high `rst`), so designs written before domains existed emit
exactly what they did. Everything else is `H.registerIn`:

```
fast = H.clockDomain "clk_fast" (H.syncReset "rst_fast").
slow = H.clockDomain "clk_slow" (H.asyncResetLow "rst_slow_n").
free = H.fallingEdge (H.clockDomain "clk_fast" H.noReset).   # falling edge, no reset: starts at its initial value

count = H.registerIn fast "count" 4 3.
countDef = count.bindNextEn go (H.add count.current step).   # a clock enable on the flip-flop

top = H.synchronise slow "top" (H.bit 3 count.current).      # two flip-flops into the slow domain
ones = H.registerIn slow "ones" 5 0.
onesDef = ones.bindNext (H.add ones.current (H.zext 5 top.out)).

circuit = H.elaborateSeq ([countDef, onesDef] + top.regs) [("ones", ones.current)].
```

- **Resets:** `H.syncReset`, `H.asyncReset`, their active-low forms `H.syncResetLow` and
  `H.asyncResetLow`, and `H.noReset`. Reset has priority over the clock enable.
- **Ports:** each clock and reset name becomes a 1-bit input, clocks first (`H.clockPorts c.regs`).
- **Crossings are checked.** `H.validate` refuses a register whose next state or enable reads a
  register of another clock (the other edge of the same clock counts as another). The one
  exception is the first stage of `H.synchronise`. A synchroniser suits single bits and slowly
  changing or Gray-coded values, not a bus whose bits change together.
- **Simulation:** `H.step` advances every clock at once, as before. `H.stepClock c clock resets
  inputs state` advances one clock (`"clk_fast"`, or `"clk_fast (falling)"` for a falling-edge
  domain: `H.clockKey`) with the named resets asserted; other clocks' registers hold, and an
  asserted asynchronous reset acts on any step.
- **Backends:** Verilog gets one `always` block per domain; RTLIL gets `$sdff`, `$adff` or `$dff`
  cells (`e` variants with an enable) and an `init` attribute for a register with no reset.
  `sol project.sol verify` proves the two equal for `tests/domain_equivalence.fpr` in Yosys.

## Shared logic

A Signal is an expression, and using one in several places shares it: elaboration recognises a
sub-expression it has already built by a structural hash and walks it once, so cost follows the
size of the circuit, not of its expression tree. `src/elaborate_exact.fpr` is the previous, exact
elaborator, kept as the reference: `tests/elaborate_equivalence.fpr` checks both give the same
circuit.

## Size and speed

Every stage after elaboration takes time near-linear in the size of the circuit. Validation,
optimisation and both emitters look nodes up through maps. The simulator keeps node values in a
vector indexed by node id, and looks up inputs and register state through maps built once per
step. On a 2048-entry, 32-bit register file (18,434 nodes, 2,047 registers):

| stage | before 2026-12-03 | now |
| --- | --- | --- |
| validate | 0.94 s | 0.05 s |
| one simulated cycle | 637 ms | 5.0 ms |
| optimise | 0.65 s | 0.02 s |
| Verilog / RTLIL (each including validation) | 1.52 s / 1.16 s | 0.07 s / 0.07 s |

Elaboration itself takes about 0.06 s at that size. Results are unchanged: `tests/sim_regression.fpr`
checks full traces of four designs against a hash recorded from the old simulator, and
`tests/validate_diagnostics.fpr` checks every diagnostic for twelve broken circuits, in order.

## Run an example on the Tang Nano 20K

From the repo root, put FP-RISC and OSS CAD Suite on PATH. On this Mac:

```sh
export PATH="$HOME/Documents/Libs/oss-cad-suite/bin:$PATH"
sh tools/tang-demo.sh counter sim
sh tools/tang-demo.sh counter build
fpr sol project.sol load build/tangnano20k/counter/counter.fs
```

Use the same two commands with any name in the table below, or with
`gray_tn20k`, `johnson_tn20k`, `bcd_hours_tn20k`, `lfsr_tn20k`,
`rule30_tn20k`, `uart_hello_tn20k`, `rv32_tn20k`, `ram_checksum`, or `fir`.
`sim` checks the example's expected LED transitions or UART output using
accelerated timing. `build` synthesizes RTLIL and writes a 27 MHz bitstream to
`build/tangnano20k/<name>/<name>.fs`. The project supplies the board wiring in HDL.
The upload targets volatile SRAM. Power cycling reloads the board's stored image.

The ten introductory demos also send the logical LED bits as bytes `0x40..0x7f`
on the onboard USB UART at 115200 baud. To check a loaded counter, run
`python3 tools/check-demo.py counter --port /dev/cu.usbserial-20250303171`
with the serial device path for your board.

If JTAG works but the serial port returns no bytes, see
[Tang Nano USB-UART diagnosis and recovery](boards/tangnano20k/USB-UART.md).
Keep the port open while the FPGA transmits.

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

## Byte-write RAM and signed DSP examples

`H.syncRam name addressBits wordBits clk addr writeData byteEnable readData`
emits a single-port synchronous RAM instance for a structural RTLIL module.
Signal arguments are wire names. The depth is `2^addressBits` words, and the
word width is a positive multiple of eight. At each rising edge the output
takes the **old word** at the address, including on writes. Enable bit 0 writes
bits 7–0. Disabled lanes retain their contents. Initial contents and the
output before the first read are unspecified.

[ram_checksum.fpr](examples/ram_checksum.fpr) fills 512 32-bit words and
replaces alternating byte lanes. During each masked write it checks that the
RAM returned the original word. It then reads every word and sends the 32-bit
sum. The hardware build checks for block RAM after synthesis. This design
uses four BSRAMs, one per byte lane.

`H.signedProduct a b` returns a full-width two's-complement product with width
equal to the sum of the input widths, within the library's 60-bit limit.
The generic backend emits arithmetic. The Gowin backend recognizes the
extended operands, drives the corresponding sign inputs on a `MULT18X18`
when both operands fit 18 bits, and retains generic multiplication for wider
operands. [fir.fpr](examples/fir.fpr) uses four signed 16-bit products and
a 34-bit accumulator. Its test includes both signed extrema, negative taps,
and a zero tail to flush the delay line. Synthesis must retain four DSPs.

After loading either bitstream, compare its output with an independent
software calculation, for example:

```sh
python3 tools/check-demo-uart.py fir --port /dev/cu.usbserial-20250303171
python3 tools/check-demo-uart.py ram_checksum --port /dev/cu.usbserial-20250303171
```

The UART frame contains `0xa5`, a sample index or status tag, and five
little-endian payload bytes. FIR results are sign-extended to 40 bits.
The RAM success tag is `R`. A read-during-write mismatch produces `E`.

### Tang Nano 20K verification, 2026-12-02

All 19 examples listed above were simulated, routed at 27 MHz, loaded into
SRAM, and checked over USB UART. For the LED examples the host checked the
logical LED signals transmitted by the running FPGA. The UART greeter sent
its complete message, and the RV32 board example reported `RV32I x1=0x37`.

| Example | Routed hardware | Physical UART comparison |
| --- | --- | --- |
| `ram_checksum` | 4 BSRAMs | Three consecutive `R` frames with checksum `0xc5621f00`. The controller also checked the pre-write contents on all 512 masked writes. |
| `fir` | 4 MULT18X18s | All 16 signed reference outputs matched in order for three consecutive passes, 336 bytes total. |

The USB bridge briefly stopped forwarding FPGA bytes while JTAG remained
available. A soft reboot of the BL616 debugger restored forwarding. The
previously verified RV32IMAC UART diagnostic served as the control.

## Run on the Arty S7-50

[boards/artys7.fpr](boards/artys7.fpr) is board support for the Digilent Arty S7-50
(Spartan-7 XC7S50, 12 MHz oscillator). Like the Tang Nano module, it generates the
pin constraints (`.xdc`) from a circuit's ports: `clk` (12 MHz), `rst` (BTN0),
`led` (4 green LEDs, active high), `rgb` (both RGB LEDs, r0 g0 b0 r1 g1 b1),
`btn` (4), `sw` (SW0-SW2), `uart_tx` and `uart_rx`. The flow is open source:
yosys, [openXC7](https://github.com/openXC7) (nextpnr-himbaechel for Xilinx and
Project X-Ray) and openFPGALoader. `tools/artys7.sol` finds openXC7 in `$OPENXC7`
or `~/Documents/Libs/openxc7`.

```sh
fpr sol project.sol artys7 synthesise examples/blinky_artys7.fpr   # build/artys7/blinky_artys7.bit
fpr sol project.sol artys7 load build/artys7/blinky_artys7.bit     # SRAM, lost at power-off
fpr sol project.sol artys7 synthesise examples/blank_artys7.fpr
fpr sol project.sol artys7 flash build/artys7/blank_artys7.bit     # the power-on image: all LEDs off
```

`artys7 demo <name>` builds any of the 19 Tang Nano examples above for the Arty
without changing them: an MMCM turns 12 MHz into exactly 27 MHz (x63/28), the
Tang's active-low `led[3:0]` drive the four LEDs, and `uart_tx` is the USB UART.
`artys7 check <name> <uart>` then runs the same host checker, so the board is
compared with the same independent software results:

```sh
fpr sol project.sol artys7 demo fir
fpr sol project.sol artys7 load build/artys7/fir/fir.bit
fpr sol project.sol artys7 check fir /dev/cu.usbserial-<serial>1
```

After the check, passed or failed, `check` loads `blank_artys7` into SRAM so the
LEDs go off; pass `--keep` to leave the demo running. `artys7 blank` does the same
on its own. Set `ARTY_FTDI_SERIAL` when another FTDI device is attached. `fir` and
`ram_checksum` use the generic RTLIL emitter here, so yosys maps them to DSP48E1
and RAMB18E1 itself.

### Arty S7-50 verification, 2026-12-16

All 19 Tang Nano examples were built with `artys7 demo`, loaded into SRAM and
checked over the USB UART with `artys7 check`: every one passed. All met
27 MHz with room to spare; the slowest clock was `ram_checksum` at 188 MHz.
`fir` used 4 DSP48E1 and `ram_checksum` 4 RAMB18E1; no design used more than
1% of the LUTs. `blank_artys7` was flashed as the board's power-on image.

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

The [Tang Nano 20K tile GPU experiment](boards/tangnano20k/gpu/README.md) couples this core to three INT16 vector MAC lanes and an 8×8 tile rasterizer. The optional 54 MHz profile uses six INT16 lanes, 96-bit vertex ROM loads and two independent rasterizers with texture samplers. The quad and max profiles expand to 12 lanes, four 40-bit render targets and an optional fifth indexed view. The simulation checks each stored byte against an independent reference.

The [microSD scene renderer](boards/tangnano20k/gpu/scene/README.md) loads textured STL meshes into SDRAM. Its fast profile combines vector transforms, instruction lookahead, a hardware command reader, four texture lanes and a shared depth buffer. The [box benchmark](boards/tangnano20k/gpu/boxes/README.md) measures the contribution of queuing and wide clears.

[Spectre-MPU](boards/tangnano20k/spectre-mpu/README.md) combines the improved RV32IMAC CPU, machine traps, CLINT and PLIC with the streaming 1024×600 GPU and HDMI on the Tang Nano 20K. The `spectre-mpu` profile builds separately from `stream54`.

The [Tang Nano 20K processor](boards/tangnano20k/rv32imac/README.md) adds a multicycle RV32IMAC core with BRAM boot, DSP multiplication and onboard SDRAM. Its WCET timing manifest (`boards/tangnano20k/rv32imac/wcet/`) gives exact per-instruction cycle counts and the SDRAM refresh bound, measured on the HDL and checked against `mcycle`. [Spectre-32](boards/tangnano20k/spectre32/README.md) extends that core with machine mode, interrupts, a boot ROM, the microSD slot, header pins, PWM and I2S sound.

## Licence

MIT, see [LICENSE](LICENSE).
