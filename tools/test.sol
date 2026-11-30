#!/usr/bin/env sol
# tools/test.sol -- Run the HDL library test suite.

unsafe program.

C = use "sol/lib/project".

>! _ = C.live ["fpr", "run", "tests/run_all.fpr"]; Unit.
