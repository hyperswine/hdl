#!/usr/bin/env sol
# tools/synthesise.sol -- Synthesise an HDL example to a Tang Nano 20K bitstream (.fs).
#
# Toolchain: yosys + nextpnr-himbaechel + gowin_pack (OSS CAD Suite)
#
# Usage:
#   sol tools/synthesise.sol [examples/blinky_tn20k.fpr] [blinky_tn20k] [constraints/tangnano20k.cst]

unsafe program.

C = use "sol/lib/project".

hasTool name =
  r = C.observe ["/usr/bin/which", name];
  case r of ProcessResult code _ _ -> code == 0.

needTool name =
  if hasTool name then Unit
  else error "missing required FPGA tool '{name}' on PATH (install OSS CAD Suite)".

synthesise src top cst =
  _ = needTool "yosys";
  _ = needTool "nextpnr-himbaechel";
  _ = needTool "gowin_pack";
  _ = C.setupDirs ["build"];
  vPath = "build/{top}.v";
  jPath = "build/{top}.json";
  pnrPath = "build/{top}_pnr.json";
  fsPath = "build/{top}.fs";
  v = C.command ["fpr", "run", src];
  _ = C.writeText vPath v;
  _ = C.passed "emit {vPath}";
  _ = C.live ["yosys", "-q", "-p", "read_verilog {vPath}; synth_gowin -top {top} -json {jPath}"];
  _ = C.passed "yosys synth_gowin {jPath}";
  _ = C.live ["nextpnr-himbaechel", "--json", jPath, "--write", pnrPath,
              "--freq", "27", "--device", "GW2AR-LV18QN88C8/I7",
              "--vopt", "family=GW2A-18C",
              "--vopt", "cst={cst}"];
  _ = C.passed "nextpnr-himbaechel {pnrPath}";
  _ = C.live ["gowin_pack", "-d", "GW2A-18C", "-o", fsPath, pnrPath];
  _ = C.passed "gowin_pack {fsPath}";
  Unit.

>! case args Unit of
    Nil -> synthesise "examples/blinky_tn20k.fpr" "blinky_tn20k" "constraints/tangnano20k.cst"
  | [src, top, cst] -> synthesise src top cst
  | _ -> print "Usage: sol tools/synthesise.sol [<example.fpr> <top_module> <constraints.cst>]".
