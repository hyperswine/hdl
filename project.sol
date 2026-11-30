#!/usr/bin/env sol
# project.sol -- Top-level Sol workflow for the FP-RISC HDL bundle.
#
# Usage:
#   sol project.sol test
#   sol project.sol build examples/counter.fpr [build/counter.v]
#   sol project.sol verify
#   sol project.sol synthesise [examples/blinky_tn20k.fpr blinky_tn20k constraints/tangnano20k.cst]
#   sol project.sol flash [build/blinky_tn20k.fs]

unsafe program.

C = use "sol/lib/project".

>! case args Unit of
    ["test"] -> _ = C.live ["sol", "tools/test.sol"]; Unit
  | ["verify"] -> _ = C.live ["sol", "tools/verify.sol"]; Unit
  | ["build", src] -> _ = C.live ["sol", "tools/build.sol", src]; Unit
  | ["build", src, dst] -> _ = C.live ["sol", "tools/build.sol", src, dst]; Unit
  | ["synthesise"] -> _ = C.live ["sol", "tools/synthesise.sol"]; Unit
  | ["synthesise", src, top, cst] -> _ = C.live ["sol", "tools/synthesise.sol", src, top, cst]; Unit
  | ["flash"] -> _ = C.live ["sol", "tools/flash.sol"]; Unit
  | ["flash", fs] -> _ = C.live ["sol", "tools/flash.sol", fs]; Unit
  | _ -> print "Usage: sol project.sol test | build <example.fpr> [out.v] | verify | synthesise | flash".
