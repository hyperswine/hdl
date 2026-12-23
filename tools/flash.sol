#!/usr/bin/env sol
# tools/flash.sol -- Load (SRAM) or flash (SPI) a bitstream (.fs) to a Tang Nano 20K board.
#
# Usage:
#   fpr sol tools/flash.sol [build/blinky_tn20k.fs]            # SRAM load (non-destructive)
#   fpr sol tools/flash.sol --flash build/blinky_tn20k.fs      # SPI flash (persistent)


C = use "sol/lib/project".

getEnv name =
  case C.observe ["/bin/sh", "-c", "printf '%s' \"${name}\""] of
      ProcessResult 0 out _ -> String.trim out
    | _ -> "".

isExec p =
  case C.observe ["/bin/test", "-x", p] of
      ProcessResult 0 _ _ -> True
    | _ -> False.

pickBin : (cs : List String | measure cs) -> String .
pickBin cs = case cs of
    Nil ->
      (case C.observe ["/usr/bin/which", "openFPGALoader"] of
          ProcessResult 0 out _ -> String.trim out
        | _ -> error "missing 'openFPGALoader' (set OSS_CAD_SUITE or install openfpgaloader)")
  | p :: rest ->
      if isExec p then p else pickBin rest.

findLoader =
  envSuite = getEnv "OSS_CAD_SUITE";
  base = [
    "/Users/jasonqin/Documents/Libs/oss-cad-suite/bin/openFPGALoader",
    "/opt/homebrew/bin/openFPGALoader",
    "/usr/local/bin/openFPGALoader"
  ];
  cs = case envSuite of "" -> base | s -> "{s}/bin/openFPGALoader" :: base;
  pickBin cs.

loadSram fsPath =
  loader = findLoader;
  _ = C.live [loader, "-b", "tangnano20k", fsPath];
  _ = C.passed "loaded {fsPath} into tangnano20k SRAM";
  Unit.

flashSpi fsPath =
  loader = findLoader;
  _ = C.live [loader, "-b", "tangnano20k", "-f", fsPath];
  _ = C.passed "flashed {fsPath} to tangnano20k SPI flash";
  Unit.

>! case args Unit of
    Nil -> loadSram "build/blinky_tn20k.fs"
  | [fsPath] -> loadSram fsPath
  | ["--flash", fsPath] -> flashSpi fsPath
  | _ -> print "Usage: fpr sol tools/flash.sol [--flash] [build/<top>.fs]".
