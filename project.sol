#!/usr/bin/env sol
# project.sol -- Top-level Sol workflow for the FP-RISC HDL bundle.
#
# Usage:
#   sol project.sol test
#   sol project.sol build examples/counter.fpr [build/counter.v]
#   sol project.sol verify

unsafe program.

C = use "sol/lib/project".

>! case args Unit of
    ["test"] -> _ = C.live ["sol", "tools/test.sol"]; Unit
  | ["verify"] -> _ = C.live ["sol", "tools/verify.sol"]; Unit
  | ["build", src] -> _ = C.live ["sol", "tools/build.sol", src]; Unit
  | ["build", src, dst] -> _ = C.live ["sol", "tools/build.sol", src, dst]; Unit
  | _ -> print "Usage: sol project.sol test | build <example.fpr> [out.v] | verify".
