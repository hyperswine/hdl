#!/usr/bin/env sol
# tools/verify.sol -- Emit Verilog for all examples and cross-check with
# iverilog / yosys when installed on PATH.

unsafe program.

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

emitAll xs = case xs of
    Nil -> Unit
  | (src, dst) :: rest ->
      v = C.command ["fpr", "run", src];
      _ = C.writeText dst v;
      _ = C.passed "emit {dst}";
      emitAll rest.

checkIverilog xs = case xs of
    Nil -> Unit
  | (_, dst) :: rest ->
      _ = C.live ["iverilog", "-g2001", "-Wall", "-o", "build/check.vvp", dst];
      _ = C.passed "iverilog {dst}";
      checkIverilog rest.

checkYosys xs = case xs of
    Nil -> Unit
  | (_, dst) :: rest ->
      _ = C.live ["yosys", "-q", "-p", "read_verilog {dst}; hierarchy -check; proc; check -assert"];
      _ = C.passed "yosys {dst}";
      checkYosys rest.

>! _ = C.setupDirs ["build"];
   _ = emitAll examples;
   _ = if hasTool "iverilog"
     then checkIverilog examples
     else _ = print "SKIP  iverilog not found (install with: brew install icarus-verilog)"; Unit;
   _ = if hasTool "yosys"
     then checkYosys examples
     else _ = print "SKIP  yosys not found (install with: brew install yosys)"; Unit;
   Unit.
