#!/usr/bin/env sol
# tools/flash.sol -- Flash a built bitstream (.fs) to a Tang Nano 20K board.
#
# Usage:
#   sol tools/flash.sol [build/blinky_tn20k.fs]

unsafe program.

C = use "sol/lib/project".

hasTool name =
  r = C.observe ["/usr/bin/which", name];
  case r of ProcessResult code _ _ -> code == 0.

flashOne fsPath =
  _ = if hasTool "openFPGALoader" then Unit
      else error "missing 'openFPGALoader' on PATH (install with: brew install openfpgaloader)";
  _ = C.live ["openFPGALoader", "-b", "tangnano20k", fsPath];
  _ = C.passed "flashed {fsPath} to tangnano20k";
  Unit.

>! case args Unit of
    Nil -> flashOne "build/blinky_tn20k.fs"
  | [fsPath] -> flashOne fsPath
  | _ -> print "Usage: sol tools/flash.sol [build/<top>.fs]".
