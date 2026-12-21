---
name: hdl
description: >-
  Describe, validate, simulate and export digital circuits with the FP-RISC `hdl`
  library (package `hdl`, 0.1.1), and develop that library. Use when an `.fpr` file
  has `use "hdl"` or `use "hdl/components/..."`, when the user wants hardware
  written in FP-RISC (Signals, registers, Verilog, VCD or JSON netlist output,
  Tang Nano 20K bitstreams from FP-RISC), or when working in the hyperswine/hdl
  repository. Do NOT use for hand-written Verilog, VHDL, Chisel, Amaranth or Clash,
  for SimpleRisc RTL, for FP-RISC software running on a board, or for general
  FP-RISC questions that involve no circuit (use the fp-risc skill).
---

# hdl: hardware description in FP-RISC

A pure, source-only embedded HDL. Functions build `Signal` values; `elaborate` turns named outputs into an immutable
`Circuit` graph; validation, optimisation, simulation, Verilog, VCD and JSON netlists all work on that graph. One clock
(`clk`), one synchronous active-high reset (`rst`), widths 1..60.

Read: [README.md](README.md), [hdl.fpr](hdl.fpr) (the whole public API on one page), [src/](src), [components/](components),
[examples/](examples), [tests/run_all.fpr](tests/run_all.fpr). Design and package manager: [HDL
proposal](https://github.com/hyperswine/fprisc/blob/main/docs/2026-11-30-HDL-BUNDLE-PROPOSAL.md), [fpr
pkg](https://github.com/hyperswine/fprisc/blob/main/docs/2026-11-30-FPR-PKG.md).

## Install
`fpr pkg` and package imports need fpr **0.19.0 or later** (or fprisc main). The library source imports `std/sortedmap` and uses `Vector.Lin.*`, so 0.18.0 and
older compilers cannot build it (commit 64542f9 is the last that does). Checked on 0.19.0 to 0.22.0 and fprisc main (0.23.0-dev). The released 0.17.0 answers ``unknown
subcommand `pkg` `` and cannot resolve `use "hdl"` either.
```sh
fpr new blink && cd blink       # a project, or use any directory
fpr pkg add hdl                 # or hdl@0.1.1; writes fpr-pkg.lock and .fpr/deps/hdl
fpr pkg list                    # hdl  0.1.1  sha256:bac37c5fbd63  entry=hdl.fpr  [installed]
fpr pkg install                 # restore .fpr/deps from the lock (after a clone)
fpr pkg remove hdl
```

Commit `fpr-pkg.lock`; ignore `.fpr/deps/` (`fpr new` does). Registry: `--registry=R`, else `$FPR_REGISTRY`, else
`github:hyperswine/fpr-registry`. To use a checkout instead, give a relative path such as `use "../hdl/hdl"` (inside this
repository, `use "../hdl"`). `fpr new` pins `fpr` to the version that created the project, so other tools on PATH (the released `fpr` or `sol`
launchers) refuse to run inside that project.

Imports:
```haskell
H   = use "hdl".                      # the API
Alu = use "hdl/components/alu".       # a component
B   = use "hdl/boards/tangnano20k".   # board support (or "hdl/boards/artys7")
Sg  = use "hdl/src/signal".           # only for type names: Sg.Signal, Sg.RegDef
```

## Model
| step | API |
| --- | --- |
| inputs, constants | `inputBool n`, `inputBits n w`, `input32 n`, `constBool b`, `constBits w v`, `const32 v` |
| logic | `andGate orGate xorGate notGate` (aliases `bitAnd bitOr bitXor bitNot`), `mux sel t f` |
| arithmetic | `add sub mul eq ult shl shr` (unsigned; wraps; shifting by `w` or more gives 0) |
| wiring | `slice hi lo s`, `bit i s`, `concat hi lo`, `zext w s`, `sext w s`, `trunc w s`, `sigWidth s` |
| state | `register name w init`, `regState`, `regDef`, `regWithEn name w init en next`, `mealy` |
| clock domains | `clockDomain clock reset`, `fallingEdge d`, `syncReset`/`asyncReset`/`syncResetLow`/`asyncResetLow name`, `noReset`, `registerIn d name w init` (also gives `bindNextEn en next`: a clock enable), `synchronise d name sig` -> `{out, regs}`, `clockPorts regs`, `stepClock c clock resets inputs st` |
| build | `elaborate [(name, sig)]`, `elaborateSeq [regDef] [(name, sig)]` |
| check | `validate c : Result Circuit [Diagnostic]`, `formatDiag d` |
| improve | `optimise c` (constant folding, dead nodes), `stats c` (comb, regs, maxDepth, ...) |
| simulate | `evalCircuit c ins`, `getOutput name outs`, `initState c`, `step c rst ins st`, `runCycles c stim`, `runTrace c stim` |
| export | `emitVerilog mod c`, `emitNetlist mod c` (both `Result`), `emitVcd mod c rows` (String) |

Simulation values are `Bits`, not Signals: `H.bits w v`, `H.bitsBool b`, read with `H.bitsValue`, `H.bitsWidth`,
`H.bitsToBool`.

Width rules, all explicit:

- Binary operators, shifts (the shift amount too) and `mux` branches need equal widths; `eq` and `ult` need equal operands
  and give 1 bit; `mux` select is 1 bit.
- Nothing widens or narrows implicitly: use `zext`, `sext`, `trunc`, `slice`, `concat`.
- For a carry, zero-extend both operands before `add`.
- Constants must be non-negative and fit: `constBits 2 9` and `constBits 8 (0 - 1)` are diagnostics. Nothing checks while you
  build; errors appear at `validate`, which `evalCircuit`, `initState`, `runCycles`, `runTrace`, `emitVerilog` and
  `emitNetlist` call. `step` does not.

## Combinational example (run with `fpr run src/maj.fpr`)
```haskell
# src/maj.fpr -- 3-input majority vote, and a 4-bit maximum.
H = use "hdl".

majority a b c =
  H.orGate (H.andGate a b) (H.orGate (H.andGate a c) (H.andGate b c)).
max2 x y = H.mux (H.ult x y) y x.

circuit =
  a = H.inputBool "a";
  b = H.inputBool "b";
  c = H.inputBool "c";
  x = H.inputBits "x" 4;
  y = H.inputBits "y" 4;
  H.elaborate [("maj", majority a b c), ("hi", max2 x y)].
show outs name = case H.getOutput name outs of
    Ok v -> "{name}={H.bitsValue v}"
  | Err e -> e.
simulate =
  ins = [("a", H.bitsBool True), ("b", H.bitsBool False), ("c", H.bitsBool True),
         ("x", H.bits 4 9), ("y", H.bits 4 12)];
  case H.evalCircuit circuit ins of
      Err e -> "error: {e}"
    | Ok outs -> "{show outs "maj"} {show outs "hi"}".

main =
  _ = print simulate;
  case H.emitVerilog "maj" circuit of
      Ok v -> print v
    | Err ds -> error (strJoin "\n" (List.map H.formatDiag ds)).
```

Prints `maj=1 hi=12`, then a Verilog-2001 module.

## Sequential example
`H.register` (0.1.1) returns `{ current, bindNext }` (and `bindNextEn en next`, a clock enable; `H.registerIn domain` is the same in another clock domain, and `validate` refuses a register that reads another clock except through `H.synchronise`): read `current` anywhere, and call `bindNext next` exactly once. A
component returns its outputs plus its register definitions; the caller collects them for `elaborateSeq`. Name instances
apart.
```haskell
# src/updown.fpr -- saturating 4-bit up/down counter.
H = use "hdl".

updown name up en =
  r = H.register name 4 0;
  cur = r.current;
  one = H.constBits 4 1;
  atTop = H.eq cur (H.constBits 4 15);
  atZero = H.eq cur (H.constBits 4 0);
  inc = H.mux atTop cur (H.add cur one);
  dec = H.mux atZero cur (H.sub cur one);
  next = H.mux en (H.mux up inc dec) cur;
  { count = cur, reg = r.bindNext next }.

circuit =
  u = updown "count" (H.inputBool "up") (H.inputBool "en");
  H.elaborateSeq [u.reg] [("q", u.count)].
cycle rst up en = (rst, [("up", H.bitsBool up), ("en", H.bitsBool en)]).
stimulus = [cycle True True True, cycle False True True, cycle False True True,
            cycle False True False, cycle False False True, cycle False False True,
            cycle False False True].
qOf outs = case H.getOutput "q" outs of
    Ok v -> H.bitsValue v
  | Err _ -> 0 - 1.
trace = case H.runCycles circuit stimulus of
    Ok rows -> List.map qOf rows
  | Err e -> error e.

main =
  _ = print trace;                      # [0, 0, 1, 2, 2, 1, 0]
  case H.emitVerilog "updown" (H.optimise circuit) of
      Ok v -> print v
    | Err ds -> error (strJoin "\n" (List.map H.formatDiag ds)).
```

Each cycle reports outputs **before** the edge, then all registers update together. Every cycle must supply every input (`Err
missing value: d` otherwise).

Test it (`tests/updown.fpr`, run with `fpr test`):
```haskell
Test = use "std/test".
H = use "hdl".
U = use "../src/updown".

main = Test.run [
  Test.that "counts, saturates and holds" (U.trace == [0, 0, 1, 2, 2, 1, 0]),
  Test.that "validates" (case H.validate U.circuit of Ok _ -> True | Err _ -> False)
].
```

Waveform (`fpr run src/wave.fpr > updown.vcd`):
```haskell
H = use "hdl".
U = use "updown".
main = case H.runTrace U.circuit U.stimulus of
    Ok rows -> print (H.emitVcd "updown" U.circuit rows)
  | Err e -> error e.
```

## Components
- `alu`: `Alu.alu w op a b` gives `{ result, zero, neg }`; `op` 3 bits (`Alu.opAdd`, `opSub`, `opAnd`, `opOr`, `opXor`,
  `opShl`, `opShr`, `opUlt`).
- `memory`: `Mem.declareRegFile name depth w zeroReg0` gives `read addrSig`, `slot i` (an elaboration-time Int), `slots`, and
  `write we addr data` (the register definitions). Also `regFile`, `regFile2R1W`, `rom aw w addr words`. Built from
  flip-flops and muxes, not BRAM.
- `decoder`: `oneHotDecode n sel`, `muxList selW idx default items`, `treeReduce op z xs`.
- `pipeline`: `stage name w x`, `pipelineReduce name w op z xs` gives `{ out, regs, latency }`.
- `pwm`: `pwm name w duty` gives `{ out, reg }`. `uart`: `uartTx name clkDiv start data` gives `{ tx, busy, regs }` (transmit
  only).
- `rv32core`: `rv32Core name words` plus `encAddi` and similar encoders: 8 registers, 16-word ROM, no loads/stores. Read its
  source before relying on an instruction (see gotchas).

## Tang Nano 20K
Synthesis needs yosys, `nextpnr-himbaechel` and `gowin_pack` (OSS CAD Suite; set `OSS_CAD_SUITE` to its root) and `fpr` on
PATH (or `FPR`); inside this repository the `fprmeta` launcher picks `fpr.toml`'s pin. `B.emitRtlilBundle top circuit` emits RTLIL and constraints for the used ports. `B.emitBundle` supplies Verilog for callers that need it. Port names are
fixed: `clk`, `rst`, `btn_s1`, `btn_s2`, `led` (6 bits), `uart_tx`, `uart_rx`, `sd_*`. LEDs are active low
(`B.ledsActiveLow`); the clock is 27 MHz (`B.baudDiv 115200`).
```haskell
H = use "hdl".
B = use "hdl/boards/tangnano20k".

circuit =
  t = H.register "t" 26 0;
  H.elaborateSeq [t.bindNext (H.add t.current (H.constBits 26 1))]
    [("led", B.ledsActiveLow (H.slice 25 20 t.current))].

main = case B.emitRtlilBundle "blink" circuit of Ok s -> print s | Err e -> error e.
```
```sh
fpr sol .fpr/deps/hdl/tools/synthesise.sol src/blink.fpr   # build/blink.{v,cst,json,fs}
```

The blink above, saved as `src/blink.fpr`, was run through to a `.fs` bitstream here. Loading was **not** run, and needs the user's explicit go-ahead because it
touches hardware:

- `fpr sol tools/flash.sol build/blink.fs` or `project.sol load FILE` loads volatile SRAM.
- `project.sol flash FILE` or `flash.sol --flash` writes **persistent SPI flash**. The README calls its `project.sol flash`
  line volatile; the source passes `-f`. Use `load`.

## Arty S7-50
`boards/artys7.fpr` has the same shape as the Tang module: `emitXdc`, `emitBundle`, `emitRtlilBundle`, `clkHz` (12 MHz),
`baudDiv` (115200 is 104). Ports: `clk`, `rst` (BTN0), `led` (4, active high: no inversion), `rgb` (6), `btn` (4), `sw` (3),
`uart_tx`, `uart_rx`. Build, load and check with `fpr sol project.sol artys7 synthesise|demo|load|flash|check` (openXC7 in
`$OPENXC7` or `~/Documents/Libs/openxc7`). `demo <name>` runs a Tang example at 27 MHz through an MMCM shell. `check` loads the blank
image (LEDs off) afterwards unless `--keep`. `flash` writes persistent SPI flash; `load` is SRAM.

## Gotchas
- `H.Signal` in a type annotation is not this library's type (`cannot unify Signal@...`). Leave helpers unannotated, write
  `_`, or import `hdl/src/signal` and use `Sg.Signal`.
- Recursive elaboration helpers must be total: give a measure, `chain : (n : Int | measure n) -> _ -> _ .` or `orAll : (xs :
  List _ | measure xs) -> _ .` Otherwise `is unsafe (recursive)`. The escape, `chain : unsafe Int -> _ -> _ .`, spreads to
  every caller including `main : unsafe _.`
- Records use `=` in values (`{ count = cur }`), `:` in types, and `.field` to read. FP-RISC definitions end in `.`, local
  bindings in `;`.
- Put a nested `case` in parentheses when another alternative follows it.
- Validate **before** `optimise`: folding can erase a width error between constants, and the optimised circuit then
  validates.
- Port names are weakly checked: an output named like an input, or an input named `clk`/`rst` in a sequential circuit,
  validates but emits invalid Verilog with a duplicate port. Verilog keywords are not checked either.
- The same input name with two widths, duplicate registers, a register without a definition (`undefined register q`) and a
  next-state width mismatch are all reported.
- Elaboration walks the expression *tree* before deduplicating, so heavy sharing is exponential: 18 levels of `add s s` took
  0.2 s, 22 took 2.9 s. Put registers or fresh inputs between levels, or keep shared values shallow.
- `rv32core` treats SLT as unsigned and SRL/SRA alike, and lists JAL without implementing it.

## Development
The repository is an `fpr.toml` project (`kind = "sol"`, entry `project.sol`) pinned to exactly fpr 0.23.0: run
`fprmeta install 0.23.0` once and the `fpr` launcher picks it here; another `fpr` refuses the project. Bare-metal FP-RISC
firmware (`boards/tangnano20k/spectre-mpu/firmware`) is built from the fprisc commit in `fprisc.lock` by `tools/fprisc-pin.sh`,
which keeps a worktree at `../fprisc-pin-<commit>`. Change either pin on purpose, then rerun the checks below.
```sh
fpr run -- test               # the same as fpr sol project.sol test
fpr sol project.sol test      # 41 core + 11 Tang + 7 Arty board tests
fpr sol project.sol verify    # emits 10 examples, then iverilog and yosys if installed
fpr run examples/counter.fpr > build/counter.v      # Verilog for one example
sh boards/tangnano20k/spectre32/build.sh sim
sh boards/tangnano20k/spectre-mpu/build.sh sim
sh tools/tang-demo.sh counter sim   # accelerated RTLIL simulation and LED sequence check
sh tools/tang-demo.sh counter build # direct RTLIL bitstream (OSS CAD Suite on PATH)
```

`project.sol build` currently fails to type-check `tools/build.sol` (`Str.split` argument); use `fpr run FILE > OUT` instead.
A new example needs a `main` that prints Verilog (or a bundle), plus an entry in `tools/verify.sol` and, if it has expected
behaviour, a check in `tests/run_all.fpr`. Bump `bundleVersion` in `hdl.fpr` with a release. Packing (`fpr pkg pack hdl
VERSION hdl.fpr --min-fpr=0.19.0 --out=DIR`) is deterministic: packing 0.1.1 reproduced the registry's SHA-256. Publishing to
the registry is the owner's step; a published version's contents can never change. The 0.1.1 package omits
`constraints/*.cst` and `tools/*.sh` (pack takes them only with `--include`).
