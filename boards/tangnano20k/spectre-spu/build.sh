#!/bin/sh
# Build the Spectre-SPU for the Tang Nano 20K. Run from any directory.
#
#   build.sh [build|synth|torture|uart]
#
#   SPECTRE_MHZ    54 (default), 63, 72, 81, 90, 99, 108, 117, 126
#   SPECTRE_CACHE  two (default; 2 x 8 KiB) or wide (2 x 16 KiB)
#   SPECTRE_PERF   lean (default), perf (all counters) or plain (none)
#   SPECTRE_PSDA, SPECTRE_CAS, SPECTRE_PINS   SDRAM trial settings, as on
#                  the Spectre-MPU
#   SPECTRE_BUILD  output folder under build/spectre-spu (default: build)
#   SPECTRE_SEED   nextpnr placement seed (default 3)
#   PNR_FLOW       nextpnr (default), gowin or synth
#
# The boot ROM is the Spectre-MPU's UART ROM: it uses only the UART, fast
# RAM and SDRAM, which sit at the same addresses here.
set -eu
here=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
root=$(cd "$here/../../.." && pwd)
mpu="$here/../spectre-mpu"
tools="$root/tools/spectre-mpu"
target=${1:-build}
case "$target" in build|synth|torture|uart) ;; *) echo "Usage: $0 [build|synth|torture|uart]" >&2; exit 2 ;; esac
out="$root/build/spectre-spu/${SPECTRE_BUILD:-build}"
mkdir -p "$out"
cd "$out"
if [ -n "${OSS_CAD_SUITE:-}" ]; then PATH="$PATH:$OSS_CAD_SUITE/bin"; export PATH; fi
# 54 MHz is what this core meets at Gowin's slow corner on this chip (30
# December 2026: 59.7 MHz asked for 72, 55.9 at best of five asked for 63).
mhz=${SPECTRE_MHZ:-54}
flow=${PNR_FLOW:-nextpnr}
if [ "$target" = synth ]; then flow=synth; fi
# The SDRAM clock phase that reads correctly depends on where the placer
# puts the data pins' logic. Measured on the board at 54 MHz with a
# read-back test: Gowin's placement fails at 1010 (each word read as itself
# OR the next) and at 0110 (the next word), and is right at 1110; nextpnr's
# is right at 1010. Another clock needs its own measurement.
case "$flow" in gowin) phase=1110 ;; *) phase=1010 ;; esac
psda=${SPECTRE_PSDA:-$phase}
cas=${SPECTRE_CAS:-2}
pins=${SPECTRE_PINS:-direct}
case "${SPECTRE_CACHE:-two}" in
    two) cache=two-keep-hit-ports ;;
    wide) cache=wide ;;
    *) echo "expected SPECTRE_CACHE=two or wide" >&2; exit 2 ;;
esac
# Both tag banks of the other way are kept out of block RAM, as on the MPU:
# tags are read without a clock.
cache_map='setattr -set ram_style "distributed" system/c:other_tags;'
case "${SPECTRE_PERF:-lean}" in
    lean) core_arg= ;;
    perf|plain) core_arg=$SPECTRE_PERF ;;
    *) echo "expected SPECTRE_PERF=lean, perf or plain" >&2; exit 2 ;;
esac
sh "$mpu/firmware/build.sh" boot
"${FPR:-fpr}" run "$here/system.fpr" "$mhz" "$psda" "$cas" "$pins" "$cache" headless >board.il
"${FPR:-fpr}" run "$here/core.fpr" $core_arg >cpu.il
# torture: random programs through this system, their traces left here.
if [ "$target" = torture ]; then
    CAS=$cas PINS=$pins exec sh "$root/tests/spectre-spu/torture.sh"
fi
# uart: the UART's queues, with its output looped back to its input.
if [ "$target" = uart ]; then
    CAS=$cas PINS=$pins exec sh "$root/tests/spectre-spu/uart.sh"
fi
maxlut=${SPECTRE_MAXLUT:-auto}
cuts=${SPECTRE_CUTS:-auto}
mapping=$(python3 -B "$tools/gowin_map.py" "$maxlut" "$cuts")
yosys -Q -l synth.log -p 'read_rtlil cpu.il board.il; '"$cache_map"' '"$mapping"' -json mapped.json; stat' >/dev/null
if grep -Eq "implicitly declared|used but has no driver" synth.log; then echo "Unconnected net in synth.log" >&2; exit 1; fi
printf '%s\n' "$maxlut" >maxlut.txt
printf '%s\n' "$cuts" >cuts.txt
case "$flow" in
    synth) exit 0 ;;
    gowin)
        python3 -B "$tools/gowin_timing.py" . --board spectre-spu --mhz "$mhz" --places "${SPECTRE_PLACES:-1}" --route-option 1 --before "$cache_map" --output-image spu.fs ;;
    nextpnr)
        nextpnr-himbaechel --seed "${SPECTRE_SEED:-3}" --placer-heap-timingweight 20 --placer-heap-critexp 3 \
            --device GW2AR-LV18QN88C8/I7 --vopt family=GW2A-18C --vopt "cst=$here/pins.cst" \
            --freq "$mhz" --json mapped.json --write routed.json --report timing.json >route.log 2>&1
        gowin_pack -d GW2A-18C -o spu.fs routed.json ;;
    *) echo "expected PNR_FLOW=nextpnr, gowin or synth" >&2; exit 2 ;;
esac
