#!/usr/bin/env sol
# project.sol -- Top-level Sol workflow for the FP-RISC HDL bundle.
#
# Usage:
#   fpr sol project.sol test
#   fpr sol project.sol build examples/counter.fpr [build/counter.v]
#   fpr sol project.sol verify
#   fpr sol project.sol manifest
#   fpr sol project.sol synthesise [examples/uart_hello_tn20k.fpr]
#   fpr sol project.sol load [build/uart_hello_tn20k.fs]
#   fpr sol project.sol flash [build/uart_hello_tn20k.fs]
#   fpr sol project.sol artys7 <synthesise|demo|load|flash|check> ...   (tools/artys7.sol)


C = use "sol/lib/project".

>! case args Unit of
    ["test"] -> _ = C.live ["fpr", "sol", "tools/test.sol"]; Unit
  | ["verify"] -> _ = C.live ["fpr", "sol", "tools/verify.sol"]; Unit
  | ["manifest"] -> _ = C.live ["fpr", "sol", "tools/manifest.sol"]; Unit
  | ["build", src] -> _ = C.live ["fpr", "sol", "tools/build.sol", src]; Unit
  | ["build", src, dst] -> _ = C.live ["fpr", "sol", "tools/build.sol", src, dst]; Unit
  | ["synthesise"] -> _ = C.live ["fpr", "sol", "tools/synthesise.sol"]; Unit
  | ["synthesise", src] -> _ = C.live ["fpr", "sol", "tools/synthesise.sol", src]; Unit
  | ["synthesise", src, top, cst] -> _ = C.live ["fpr", "sol", "tools/synthesise.sol", src, top, cst]; Unit
  | ["load"] -> _ = C.live ["fpr", "sol", "tools/flash.sol"]; Unit
  | ["load", fs] -> _ = C.live ["fpr", "sol", "tools/flash.sol", fs]; Unit
  | ["flash"] -> _ = C.live ["fpr", "sol", "tools/flash.sol", "--flash", "build/blinky_tn20k.fs"]; Unit
  | ["flash", fs] -> _ = C.live ["fpr", "sol", "tools/flash.sol", "--flash", fs]; Unit
  | "artys7" :: rest -> _ = C.live (["fpr", "sol", "tools/artys7.sol"] + rest); Unit
  | _ -> print "Usage: fpr sol project.sol test | build <example.fpr> [out.v] | verify | manifest | synthesise [<example.fpr>] | load [<bit.fs>] | flash [<bit.fs>] | artys7 <command> ...".
