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
# Only the QOS screen-space profile has been qualified at 72 MHz.
mhz=54
case "${1:-build}" in
    app) exec sh "$here/firmware/build.sh" scene ;;
    quiet)
        grep -E '"(led\[|uart_tx")' "$here/pins.cst" >quiet.cst
        cp "$here/quiet.v" .
        yosys -q -p 'read_verilog quiet.v; synth_gowin -top top -json quiet.json'
        nextpnr-himbaechel --device GW2AR-LV18QN88C8/I7 --vopt family=GW2A-18C --vopt cst=quiet.cst --freq 27 --json quiet.json --write quiet-routed.json >quiet.log 2>&1
        gowin_pack -d GW2A-18C -o quiet.fs quiet-routed.json
        exit ;;
    sd)
        # Use the QOS-built, read-only ROM in a separate output directory.
        rom=${SPECTRE_SD_ROM:?Set SPECTRE_SD_ROM to the absolute path of rom.bin}
        test -s "$rom" && test "$(wc -c <"$rom")" -le 4096 || exit 1
        mkdir -p "$out/sd"
        cd "$out/sd"
        cp "$rom" boot.bin ;;
    qos)
        mhz=${SPECTRE_MHZ:-72}
        case "$mhz" in
            54|72) ;;
            *) echo "Spectre-MPU QOS requires SPECTRE_MHZ=54 or 72" >&2; exit 2 ;;
        esac
        mkdir -p qos; cd qos ;;
    build|sim) ;;
    *) echo "Usage: $0 [build|app|sim|sd|qos|quiet]" >&2; exit 2 ;;
esac
if [ "${1:-}" != sd ]; then sh "$here/firmware/build.sh" boot; fi
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH="$tools" python3 -c 'from verify import palette; print("\n".join(c.hex() for c in palette()))' >palette.hex
cp "$here/gpu/output.v" "$here/gpu/wide_scanout.v" .
cp "$here/gpu/scene_mul.v" .
dsp=45
if [ "${1:-}" = qos ]; then
    cp "$here/gpu/qos_stream.v" triangle_stream.v
    dsp=13
else
    cp "$here/gpu/triangle_stream.v" .
fi
"${FPR:-fpr}" run "$here/system.fpr" "$mhz" >board.il
"${FPR:-fpr}" run "$here/core.fpr" >cpu.il
if [ "${1:-}" = sim ]; then
    sh "$here/firmware/build.sh" scene
    exec sh "$root/tests/spectre-mpu/sim.sh"
fi
yosys -Q -l synth.log -p 'read_rtlil cpu.il board.il; read_verilog -sv scene_mul.v output.v wide_scanout.v triangle_stream.v; synth_gowin -nodsp -top top -json mapped.json; select -assert-count 3 t:OSER10; select -assert-count 4 t:TLVDS_OBUF; select -assert-count '"$dsp"' t:MULT18X18' >/dev/null
if grep -Eq "implicitly declared|used but has no driver" synth.log; then echo "Unconnected net in synth.log" >&2; exit 1; fi
apy_py="${OSS_CAD_SUITE:-/Users/jasonqin/Documents/Libs/oss-cad-suite}/libexec/python3.11"
if [ ! -x "$apy_py" ]; then apy_py=python3; fi
pnr_flow="${PNR_FLOW:-}"
if [ -z "$pnr_flow" ]; then
    if [ "${CUSTOM_PLACER:-0}" = "1" ] && [ "${CUSTOM_ROUTER:-0}" = "1" ]; then
        pnr_flow=hybrid
    else
        pnr_flow=nextpnr
    fi
fi
case "$pnr_flow" in
    standalone)
        "$apy_py" "$root/tools/pnr/pnr.py" --flow standalone \
            --json mapped.json --cst "$here/pins.cst" \
            -o custom_routed.json --pack scene.fs
        ;;
    hybrid)
        "$apy_py" "$root/tools/pnr/pnr.py" --flow hybrid \
            --json mapped.json --cst "$here/pins.cst" \
            --freq "$mhz" --seed 3 \
            -o custom_routed.json --pack scene.fs
        ;;
    nextpnr)
        pnr_json=mapped.json
        if [ "${CUSTOM_PLACER:-0}" = "1" ]; then
            python3 "$root/tools/pnr/placer.py" --json mapped.json --cst "$here/pins.cst" \
                --out placed.json --report place_report.json
            pnr_json=placed.json
        fi
        nextpnr-himbaechel --seed 3 --placer-heap-timingweight 20 --placer-heap-critexp 3 \
            --device GW2AR-LV18QN88C8/I7 --vopt family=GW2A-18C --vopt "cst=$here/pins.cst" \
            --freq "$mhz" --json "$pnr_json" --write routed.json --report timing.json >route.log 2>&1
        pack_json=routed.json
        if [ "${CUSTOM_ROUTER:-0}" = "1" ]; then
            "$apy_py" "$root/tools/pnr/router.py" --engine auto --compare-timing timing.json \
                routed.json -o custom_routed.json
            pack_json=custom_routed.json
        fi
        gowin_pack -d GW2A-18C -o scene.fs "$pack_json"
        ;;
    *)
        echo "Unknown PNR_FLOW='$pnr_flow' (expected standalone, hybrid, or nextpnr)" >&2
        exit 2
        ;;
esac
