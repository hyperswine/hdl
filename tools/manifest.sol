#!/usr/bin/env sol
# tools/manifest.sol -- Regenerate the committed RV32IMAC WCET timing manifests
# (boards/tangnano20k/rv32imac/wcet/) for the 27 MHz and 54 MHz board builds.


C = use "sol/lib/project".

emitOne mhz =
  path = "boards/tangnano20k/rv32imac/wcet/rv32imac-{mhz}mhz.json";
  _ = C.setupDirs ["boards/tangnano20k/rv32imac/wcet"];
  _ = C.writeText path (C.command ["fpr", "run", "boards/tangnano20k/rv32imac/timing{mhz}.fpr"]);
  _ = C.passed "wrote {path}";
  Unit.

>! _ = emitOne "27";
   _ = emitOne "54";
   Unit.
