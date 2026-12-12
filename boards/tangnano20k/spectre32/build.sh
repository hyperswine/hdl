#!/bin/sh
# Build Spectre-32 in build/spectre32. Run from any directory.
#   build.sh         synthesise and route: spectre32.fs, failing below the clock rate
#   build.sh sim     the board model, the self-test, and the loader checks
# SEED picks the placement seed. FPR, OSS_CAD_SUITE, YOSYS and CXX override the tools.
set -eu
here=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
root=$(cd "$here/../../.." && pwd)
mhz=54
out="$root/build/spectre32"
mkdir -p "$out"
cd "$out"
if [ -n "${OSS_CAD_SUITE:-}" ]; then PATH="$OSS_CAD_SUITE/bin:$PATH"; export PATH; fi
fpr=${FPR:-fpr}
yosys=${YOSYS:-yosys}
sh "$here/rom/build.sh" "$out" "$mhz"
"$fpr" run "$here/system.fpr" > board.il
if [ "${1:-}" = sim ]; then
    "$fpr" run "$here/core.fpr" > core.il
    "$yosys" -Q -q -p "read_rtlil core.il; read_rtlil board.il; hierarchy -check -top system; check -assert; write_cxxrtl system.cc"
    inc=$("${YOSYS_CONFIG:-yosys-config}" --datdir)/include/backends/cxxrtl/runtime
    "${CXX:-c++}" -O2 -std=c++17 -DCLOCK_MHZ="$mhz" -I"$inc" -I. "$root/tests/spectre32/board_sim.cc" -o board-sim
    python3 "$root/tests/spectre32/sim.py" "$out"
    exit
fi
"$fpr" run "$here/hardware.fpr" > hardware.il
"$yosys" -Q -l synth.log -p 'read_rtlil hardware.il; read_rtlil board.il; synth_gowin -nodsp -top top -json mapped.json; select -assert-count 4 t:MULT18X18' > /dev/null
nextpnr-himbaechel --device GW2AR-LV18QN88C8/I7 --vopt family=GW2A-18C --vopt "cst=$here/pins.cst" --freq "$mhz" \
    --seed "${SEED:-1}" --json mapped.json --write routed.json --report timing.json
gowin_pack -d GW2A-18C -o spectre32.fs routed.json
