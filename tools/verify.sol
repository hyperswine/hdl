#!/usr/bin/env sol
# tools/verify.sol -- Emit Verilog for all examples and cross-check with
# iverilog / yosys when installed on PATH.

C = use "sol/lib/project".

examples = [
  ("examples/fulladder.fpr", "build/fulladder.v"),
  ("examples/rippleadder.fpr", "build/rippleadder.v"),
  ("examples/counter.fpr", "build/counter.v"),
  ("examples/shiftreg.fpr", "build/shiftreg.v"),
  ("examples/trafficlight.fpr", "build/trafficlight.v"),
  ("examples/alu.fpr", "build/alu.v"),
  ("examples/pwm.fpr", "build/pwm.v"),
  ("examples/uart.fpr", "build/uart.v"),
  ("examples/blinky_tn20k.fpr", "build/blinky_tn20k.v"),
  ("examples/rv32cpu.fpr", "build/rv32cpu.v")
].

hasTool name =
  r = C.observe ["/usr/bin/which", name];
  case r of ProcessResult code _ _ -> code == 0.

emitAll : (xs : List (String, String) | measure xs) -> Unit .
emitAll xs = case xs of
    Nil -> Unit
  | (src, dst) :: rest ->
      v = C.command ["fpr", "run", src];
      _ = C.writeText dst v;
      _ = C.passed "emit {dst}";
      emitAll rest.

checkIverilog : (xs : List (String, String) | measure xs) -> Unit .
checkIverilog xs = case xs of
    Nil -> Unit
  | (_, dst) :: rest ->
      _ = C.live ["iverilog", "-g2001", "-Wall", "-o", "build/check.vvp", dst];
      _ = C.passed "iverilog {dst}";
      checkIverilog rest.

checkYosys : (xs : List (String, String) | measure xs) -> Unit .
checkYosys xs = case xs of
    Nil -> Unit
  | (_, dst) :: rest ->
      _ = C.live ["yosys", "-q", "-p", "read_verilog {dst}; hierarchy -check; proc; check -assert"];
      _ = C.passed "yosys {dst}";
      checkYosys rest.

checkRtlil =
  raw = C.command ["fpr", "run", "tests/rtlil_equivalence.fpr"];
  mark = "=== RTLIL ===";
  i = String.indexOf mark raw;
  _ = C.check "missing RTLIL equivalence fixture" (i >= 0);
  gold = String.slice raw 0 i;
  gate = String.slice raw (i + String.len mark) (String.len raw);
  _ = C.writeText "build/rtlil_gold.v" gold;
  _ = C.writeText "build/rtlil_gate.il" gate;
  _ = C.live ["yosys", "-q", "-p", "read_verilog build/rtlil_gold.v; read_rtlil build/rtlil_gate.il; proc; check -assert; miter -equiv -flatten gold gate miter; hierarchy -top miter; opt; sat -verify -seq 4 -set-at 1 in_rst 1 -prove-skip 1 -prove trigger 0"];
  _ = C.passed "RTLIL matches Verilog for all operators and four clock steps from reset";
  Unit.

# Clock domains: two clocks, a falling edge, synchronous and asynchronous
# resets, a clock enable and a register with no reset. clk2fflogic models the
# clocks and resets as free inputs, so the proof covers every interleaving of
# them over eight steps.
checkDomains =
  raw = C.command ["fpr", "run", "tests/domain_equivalence.fpr"];
  mark = "=== RTLIL ===";
  i = String.indexOf mark raw;
  _ = C.check "missing clock-domain equivalence fixture" (i >= 0);
  _ = C.writeText "build/domain_gold.v" (String.slice raw 0 i);
  _ = C.writeText "build/domain_gate.il" (String.slice raw (i + String.len mark) (String.len raw));
  _ = C.live ["yosys", "-q", "-p", "read_verilog build/domain_gold.v; read_rtlil build/domain_gate.il; proc; check -assert; clk2fflogic; miter -equiv -flatten gold gate miter; hierarchy -top miter; opt; sat -verify -seq 8 -set-init-zero -prove trigger 0"];
  _ = C.passed "RTLIL matches Verilog across clock domains, resets and enables for eight steps";
  Unit.

>! _ = C.setupDirs ["build"];
   _ = emitAll examples;
   _ = if hasTool "iverilog"
     then checkIverilog examples
     else _ = print "SKIP  iverilog not found (install with: brew install icarus-verilog)"; Unit;
   _ = if hasTool "yosys"
     then _ = checkYosys examples; _ = checkRtlil; checkDomains
     else _ = print "SKIP  yosys not found (install with: brew install yosys)"; Unit;
   Unit.
