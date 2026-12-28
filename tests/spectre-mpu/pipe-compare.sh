#!/bin/sh
# Intent: milestone 2's agreement check. The same random programs run on the
# multicycle processor, on the seven that fetch ahead (pipe through pipe7) and on
# the staged one; the
# retirement traces of each program must be equal (every register write, data access,
# fault and trap, in order). Interrupts are raised by retirement count, so
# both take them after the same instruction.
#   sh tests/spectre-mpu/pipe-compare.sh        (from the repository root)
# The other build settings (SPECTRE_CACHE, SPECTRE_CAS, ...) apply to both.
set -eu
here=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
root=$(cd "$here/../.." && pwd)
build=$root/boards/tangnano20k/spectre-mpu/build.sh
bad=0
for cpu in multicycle pipe pipe2 pipe3 pipe4 pipe5 pipe6 pipe7 staged; do SPECTRE_CPU=$cpu sh "$build" torture; done
for seed in ${TORTURE_SEEDS:-predict 1 2 3}; do
    for cpu in pipe pipe2 pipe3 pipe4 pipe5 pipe6 pipe7 staged; do
        python3 "$root/tools/spectre-mpu/trace_compare.py" "$root/build/spectre-mpu/torture-multicycle-$seed.trace" \
            "$root/build/spectre-mpu/torture-$cpu-$seed.trace" || bad=1
    done
done
exit $bad
