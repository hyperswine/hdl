#!/bin/sh
# Build the Spectre-MPU only. Run from any directory.
set -eu
here=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
root=$(cd "$here/../../.." && pwd)
out="$root/build/spectre-mpu"
tools="$root/tools/spectre-mpu"
mkdir -p "$out"
cd "$out"
if [ -n "${OSS_CAD_SUITE:-}" ]; then PATH="$OSS_CAD_SUITE/bin:$PATH"; export PATH; fi
case "${1:-build}" in
    app) exec sh "$here/firmware/build.sh" scene ;;
    quiet)
        grep -E '"(led\[|uart_tx")' "$here/pins.cst" >quiet.cst
        cp "$here/quiet.v" .
        yosys -q -p 'read_verilog quiet.v; synth_gowin -top top -json quiet.json'
        nextpnr-himbaechel --device GW2AR-LV18QN88C8/I7 --vopt family=GW2A-18C --vopt cst=quiet.cst --freq 27 --json quiet.json --write quiet-routed.json >quiet.log 2>&1
        gowin_pack -d GW2A-18C -o quiet.fs quiet-routed.json
        exit ;;
    build|sim) ;;
    *) echo "Usage: $0 [build|app|sim|quiet]" >&2; exit 2 ;;
esac
sh "$here/firmware/build.sh" boot
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH="$tools" python3 -c 'from verify import palette; print("\n".join(c.hex() for c in palette()))' >palette.hex
cp "$here/gpu/output.v" "$here/gpu/wide_scanout.v" "$here/gpu/triangle_stream.v" .
"${FPR:-fpr}" run "$here/system.fpr" >board.il
"${FPR:-fpr}" run "$here/core.fpr" >cpu.il
if [ "${1:-}" = sim ]; then
    sh "$here/firmware/build.sh" scene
    exec sh "$root/tests/spectre-mpu/sim.sh"
fi
yosys -Q -l synth.log -p 'read_rtlil cpu.il board.il; read_verilog -sv output.v wide_scanout.v triangle_stream.v; synth_gowin -nodsp -top top -json mapped.json; select -assert-count 3 t:OSER10; select -assert-count 4 t:TLVDS_OBUF; select -assert-count 45 t:MULT18X18' >/dev/null
if grep -Eq "implicitly declared|used but has no driver" synth.log; then echo "Unconnected net in synth.log" >&2; exit 1; fi
nextpnr-himbaechel --seed 3 --placer-heap-timingweight 20 --placer-heap-critexp 3 \
    --device GW2AR-LV18QN88C8/I7 --vopt family=GW2A-18C --vopt "cst=$here/pins.cst" \
    --freq 54 --json mapped.json --write routed.json --report timing.json >route.log 2>&1
gowin_pack -d GW2A-18C -o scene.fs routed.json
