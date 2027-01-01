#!/usr/bin/env sol
# tools/test.sol -- Run the HDL library test suite (core, Tang Nano 20K and Arty S7 board tests).


C = use "sol/lib/project".

>! _ = C.live ["fpr", "run", "tests/run_all.fpr"];
   C.live ["fpr", "run", "tests/test_boards.fpr"] >>
   C.live ["fpr", "run", "tests/test_artys7.fpr"] >>
   C.live ["fpr", "run", "tests/elaborate_equivalence.fpr"] >>
   C.live ["fpr", "run", "tests/interfaces.fpr"] >>
   C.live ["fpr", "run", "tests/soc.fpr"] >>
   C.live ["fpr", "run", "tests/clock_domains.fpr"] >>
   C.live ["fpr", "run", "tests/validate_diagnostics.fpr"] >>
   C.live ["fpr", "run", "tests/sim_regression.fpr"] >>
   C.live ["fpr", "run", "tests/sim_slots.fpr"] >>
   Unit.
