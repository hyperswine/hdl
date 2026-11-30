#!/usr/bin/env sol
# tools/build.sol -- Elaborate an HDL example and write its Verilog output.
#
# Usage:
#   sol tools/build.sol examples/counter.fpr [build/counter.v]

unsafe program.

C = use "sol/lib/project".

outPathOf src =
  parts = Str.split "/" src;
  base = case List.rev parts of f :: _ -> f | Nil -> "out.fpr";
  stem = Str.replace ".fpr" "" base;
  "build/{stem}.v".

buildOne src outPath =
  _ = C.setupDirs ["build"];
  verilog = C.command ["fpr", "run", src];
  _ = C.writeText outPath verilog;
  _ = print "wrote {outPath}";
  Unit.

>! case args Unit of
    [src] -> buildOne src (outPathOf src)
  | [src, outPath] -> buildOne src outPath
  | _ -> print "Usage: sol tools/build.sol <example.fpr> [output.v]".
