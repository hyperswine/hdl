#!/bin/sh
# Build the Spectre-MPU only. Run from any directory.
set -eu
here=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
root=$(cd "$here/../../.." && pwd)
out="$root/build/spectre-mpu"
tools="$root/tools/spectre-mpu"
mkdir -p "$out"
cd "$out"
host_yosys=$(command -v yosys || true)
if [ -n "${OSS_CAD_SUITE:-}" ]; then PATH="$OSS_CAD_SUITE/bin:$PATH"; export PATH; fi
# Only the QOS screen-space profile has been qualified at 72 MHz.
# SPECTRE_MHZ above 72, SPECTRE_PSDA (SDRAM clock phase), SPECTRE_CAS
# (SDRAM CAS latency, 2 or 3) and SPECTRE_PINS=registered (a register at the
# SDRAM data pins each way) are for clock trials: not proven on a board.
# SPECTRE_SEED picks another placement. The README records the trials.
mhz=54
cpu=${SPECTRE_CPU:-multicycle}
stores=${SPECTRE_STORES:-1}
registered_desktop=0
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
    qos|qos-sd)
        # Full counter requests without a CPU retain the multicycle profiling build.
        if [ -z "${SPECTRE_CPU:-}" ] && [ "${SPECTRE_PERF:-0}" = 0 ]; then
            cpu=staged-registered
        fi
        if [ "$cpu" = staged-registered ]; then
            registered_desktop=1
            # The measured Gowin route used host Yosys 0.72+post. The OSS CAD
            # Suite can supply other board tools but bundles a different mapper.
            if [ -n "$host_yosys" ]; then PATH="${host_yosys%/*}:$PATH"; fi
            case "$(yosys -V)" in
                *ce77108c5*) ;;
                *) echo "Spectre-MPU: the verified QOS route used Yosys ce77108c5; recheck this build on hardware" >&2 ;;
            esac
            stores=${SPECTRE_STORES:-keep-hit}
        fi
        mhz=${SPECTRE_MHZ:-72}
        case "$mhz" in
            54|72|81|90|99) ;;
            *) echo "Spectre-MPU QOS requires SPECTRE_MHZ=54, 72, 81, 90 or 99" >&2; exit 2 ;;
        esac
        if [ "$mhz" -gt 72 ]; then echo "SPECTRE_MHZ=$mhz is a clock trial: not proven on a board" >&2; fi
        # SPECTRE_BUILD names the output folder, so trials can sit side by side.
        dir=${SPECTRE_BUILD:-$1}
        mkdir -p "$dir"; cd "$dir"
        if [ "$1" = qos-sd ]; then
            rom=${SPECTRE_SD_ROM:?Set SPECTRE_SD_ROM to the matching QOS ROM}
            test -s "$rom" && test "$(wc -c <"$rom")" -le 4096 || exit 1
            cp "$rom" boot.bin
        fi ;;
    build|sim|torture) mhz=${SPECTRE_MHZ:-54} ;;
    *) echo "Usage: $0 [build|app|sim|torture|sd|qos|qos-sd|quiet]" >&2; exit 2 ;;
esac
if [ "${1:-}" != sd ] && [ "${1:-}" != qos-sd ]; then sh "$here/firmware/build.sh" boot; fi
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH="$tools" python3 -c 'from verify import palette; print("\n".join(c.hex() for c in palette()))' >palette.hex
cp "$here/gpu/output.v" "$here/gpu/wide_scanout.v" .
cp "$here/gpu/scene_mul.v" .
dsp=45
if [ "${1:-}" = qos ] || [ "${1:-}" = qos-sd ]; then
    cp "$here/gpu/qos_stream.v" triangle_stream.v
    dsp=13
else
    cp "$here/gpu/triangle_stream.v" .
fi
psda=${SPECTRE_PSDA:-1010}
cas=${SPECTRE_CAS:-2}
pins=${SPECTRE_PINS:-direct}
case "${SPECTRE_CACHE:-direct}" in
    direct) cache_arg=; cache_map= ;;
    # Both tag banks in BSRAM would require 47 blocks on a 46-block part.
    two) cache_arg=two; cache_map='setattr -set ram_style "distributed" system/c:other_tags;' ;;
    *) echo "expected SPECTRE_CACHE=direct or two" >&2; exit 1 ;;
esac
case "$stores" in
    1) ;;
    2) cache_arg=${cache_arg:+two-}queue ;;
    # keep: stores to banks 0 to 2 stay in the cache and a line is written
    # to SDRAM when it has to make room (cache.fpr). A trial. The scene
    # profile's geometry engine reads its vertices from bank 0 behind the
    # cache, so only the QOS profile may be built with it; `sim` and
    # `torture` run it for the tests that do not depend on that.
    # keep-hit: only a store that finds its line stays; one that does not
    # goes to SDRAM as before and the line stays absent.
    keep|keep-hit)
        case "${1:-build}" in
            qos|qos-sd|sim|torture) cache_arg=${cache_arg:+two-}$stores ;;
            *) echo "SPECTRE_STORES=keep is for the QOS profile: the scene profile reads vertices behind the cache" >&2; exit 2 ;;
        esac ;;
    *) echo "expected SPECTRE_STORES=1, 2, keep or keep-hit" >&2; exit 2 ;;
esac
case "${SPECTRE_LOCAL_STAGE:-0}" in
    0) ;;
    1) test -z "$cache_arg" || { echo "local stage trial requires direct cache and one store" >&2; exit 2; }
       cache_arg=local-stage ;;
    *) echo "expected SPECTRE_LOCAL_STAGE=0 or 1" >&2; exit 2 ;;
esac
# SPECTRE_CPU=pipe3-split, pipe7-split: pipe3 and pipe7 with a fetch port of
# their own into the cache, so a fetch and a data access overlap. The cache
# gets a second copy of its lanes and tags for it (cache.fpr), which leaves
# no block RAM for the two-way cache.
case "$cpu" in
    *-split)
        case "$cache_arg" in
            '') cache_arg=split ;;
            queue) cache_arg=queue-split ;;
            *) echo "the fetch port needs the direct cache (SPECTRE_CACHE=direct, no local stage, no kept stores)" >&2; exit 2 ;;
        esac ;;
    # SPECTRE_CPU=staged-ports: the staged core with two ports into the
    # cache, one for fetch and one for data, on one copy of the lanes
    # (cache.fpr, `ports`). With either cache; stores kept on a hit or not.
    staged-ports)
        case "$cache_arg" in
            ''|two|keep-hit|two-keep-hit) cache_arg=${cache_arg:+$cache_arg-}ports ;;
            *) echo "two ports need SPECTRE_STORES=1 or keep-hit and no local stage" >&2; exit 2 ;;
        esac ;;
esac
# SPECTRE_FAST=cache: seven of the fast RAM's eight block RAMs go to the
# cache, which becomes two ways of 16 KiB (cache.fpr, `wide`); 2 KiB of fast
# RAM stay. Only as SPECTRE_CPU=staged-ports SPECTRE_CACHE=two
# SPECTRE_STORES=keep-hit, and not for the scene profile, whose monitor
# lives in fast RAM.
case "${SPECTRE_FAST:-ram}" in
    ram) ;;
    cache)
        test "$cache_arg" = two-keep-hit-ports || { echo "SPECTRE_FAST=cache needs SPECTRE_CPU=staged-ports SPECTRE_CACHE=two SPECTRE_STORES=keep-hit" >&2; exit 2; }
        cache_arg=wide ;;
    *) echo "expected SPECTRE_FAST=ram or cache" >&2; exit 2 ;;
esac
"${FPR:-fpr}" run "$here/system.fpr" "$mhz" "$psda" "$cas" "$pins" $cache_arg >board.il
# SPECTRE_PERF=1: the core with clock and miss counters, read as
# mhpmcounter3..10 (components/improved-rv32imac/perf.fpr). For measuring,
# not qualified on a board.
perf=${SPECTRE_PERF:-0}
# SPECTRE_CPU=pipe: the core that fetches ahead
# (components/pipelined-rv32imac), three clocks an instruction.
# SPECTRE_CPU=pipe2: the same with a decode slot, two clocks.
# SPECTRE_CPU=pipe3: pipe2 with the branch predictor.
# SPECTRE_CPU=pipe4: experimental integer execute/retire overlap.
# SPECTRE_CPU=pipe5: pipe4 with eight return addresses.
# SPECTRE_CPU=pipe6: pipe5 with a registered request address.
# SPECTRE_CPU=pipe7: pipe6 with a separate short ALU result for forwarding.
# SPECTRE_CPU=staged: pipe3's fetch unit with the back end R X M1 M2 W
# (components/staged-rv32imac). A trial: runs on a board at 63 MHz, not at
# 72 (docs/2026-12-28-SPECTRE-MPU-STAGED-PIPELINE-PLAN.md). Takes SPECTRE_PERF=1.
# staged-registered is an experimental one-port timing target. Capture
# bus replies and pack the four product flops before simulation or mapping.
case "$cpu" in
    multicycle|pipe|pipe2|pipe3|pipe4|pipe5|pipe6|pipe7|pipe3-split|pipe7-split|staged|staged-registered|staged-ports) ;;
    *) echo "expected SPECTRE_CPU=multicycle, pipe, pipe2, pipe3, pipe4, pipe5, pipe6, pipe7, pipe3-split, pipe7-split, staged, staged-registered or staged-ports" >&2; exit 1 ;;
esac
if [ "$cpu" = staged-registered ]; then
    test "$perf" = 0 || { echo "staged-registered already includes lean counters 4, 6, 7, 8" >&2; exit 2; }
    "${FPR:-fpr}" run "$here/core.fpr" "$cpu" >cpu.il
    python3 "$tools/pack_products.py" cpu.il
elif [ "$cpu" != multicycle ]; then
    if [ "$perf" = 1 ]; then "${FPR:-fpr}" run "$here/core.fpr" "$cpu" perf >cpu.il
    else "${FPR:-fpr}" run "$here/core.fpr" "$cpu" >cpu.il; fi
elif [ "$perf" = 1 ]; then
    "${FPR:-fpr}" run "$here/core.fpr" perf >cpu.il
else
    "${FPR:-fpr}" run "$here/core.fpr" >cpu.il
fi
# torture: random programs through this core, their traces left here for
# tests/spectre-mpu/pipe-compare.sh.
if [ "${1:-}" = torture ]; then
    CAS=$cas PINS=$pins CPU=$cpu exec sh "$root/tests/spectre-mpu/torture.sh"
fi
if [ "${1:-}" = sim ]; then
    sh "$here/firmware/build.sh" scene
    CAS=$cas MHZ=$mhz PINS=$pins PERF=$perf CPU=$cpu exec sh "$root/tests/spectre-mpu/sim.sh"
fi
# Keep the requested LUT bound beside this build for gowin_timing.py.
maxlut=${SPECTRE_MAXLUT:-auto}
cuts=${SPECTRE_CUTS:-auto}
mapping=$(python3 -B "$tools/gowin_map.py" "$maxlut" "$cuts")
yosys -Q -l synth.log -p 'read_rtlil cpu.il board.il; read_verilog -sv scene_mul.v output.v wide_scanout.v triangle_stream.v; '"$cache_map"' '"$mapping"' -json mapped.json; select -assert-count 3 t:OSER10; select -assert-count 4 t:TLVDS_OBUF; select -assert-count '"$dsp"' t:MULT18X18' >/dev/null
if grep -Eq "implicitly declared|used but has no driver" synth.log; then echo "Unconnected net in synth.log" >&2; exit 1; fi
printf '%s\n' "$maxlut" >maxlut.txt
printf '%s\n' "$cuts" >cuts.txt
# OSS_CAD_SUITE, or the suite that yosys on the PATH belongs to.
apy_py="${OSS_CAD_SUITE:-$(dirname "$(dirname "$(command -v yosys)")")}/libexec/python3.11"
if [ ! -x "$apy_py" ]; then apy_py=python3; fi
pnr_flow="${PNR_FLOW:-}"
if [ -z "$pnr_flow" ]; then
    if [ "${CUSTOM_PLACER:-0}" = "1" ] && [ "${CUSTOM_ROUTER:-0}" = "1" ]; then
        pnr_flow=hybrid
    elif [ "$registered_desktop" = 1 ] && [ "${CUSTOM_PLACER:-0}" = 0 ] && [ "${CUSTOM_ROUTER:-0}" = 0 ] && [ -z "${SPECTRE_SEED:-}" ]; then
        pnr_flow=gowin
    else
        pnr_flow=nextpnr
    fi
fi
case "$pnr_flow" in
    # Stop after the resource checks for a separate gowin_timing.py run.
    synth) exit 0 ;;
    gowin)
        python3 -B "$tools/gowin_timing.py" . --mhz "$mhz" --places 1 --route-option 1 --before "$cache_map"
        cp gowin-route1/place1/impl/pnr/top.fs scene.fs.tmp
        mv scene.fs.tmp scene.fs
        ;;
    standalone)
        "$apy_py" "$root/tools/pnr/pnr.py" --flow standalone \
            --json mapped.json --cst "$here/pins.cst" \
            -o custom_routed.json --pack scene.fs
        ;;
    hybrid)
        "$apy_py" "$root/tools/pnr/pnr.py" --flow hybrid \
            --json mapped.json --cst "$here/pins.cst" \
            --freq "$mhz" --seed "${SPECTRE_SEED:-3}" \
            -o custom_routed.json --pack scene.fs
        ;;
    nextpnr)
        pnr_json=mapped.json
        if [ "${CUSTOM_PLACER:-0}" = "1" ]; then
            python3 "$root/tools/pnr/placer.py" --json mapped.json --cst "$here/pins.cst" \
                --out placed.json --report place_report.json
            pnr_json=placed.json
        fi
        nextpnr-himbaechel --seed "${SPECTRE_SEED:-3}" --placer-heap-timingweight 20 --placer-heap-critexp 3 \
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
        echo "Unknown PNR_FLOW='$pnr_flow' (expected synth, gowin, standalone, hybrid, or nextpnr)" >&2
        exit 2
        ;;
esac
