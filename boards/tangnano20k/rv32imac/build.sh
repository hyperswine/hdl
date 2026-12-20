#!/bin/sh
# Run from any directory. "sim" runs the CPU with a wait-state memory model.
# "manifest" writes the WCET timing manifest for the selected clock to wcet.json.
set -eu
here=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
root=$(cd "$here/../../.." && pwd)
mhz=${CLOCK_MHZ:-54}
case "$mhz" in
    27) board=system27; out="$root/build/imac" ;;
    54) board=system; out="$root/build/imac-54" ;;
    *) echo "CLOCK_MHZ must be 27 or 54" >&2; exit 2 ;;
esac
core="$root/components/rv32imac/core.fpr"
hardware="$here/hardware.fpr"
models="cpu board"
case "${1:-}" in
    improved-core|improved-sim)
        out="$root/build/improved-${out##*/}"
        core="$root/components/improved-rv32imac/core.fpr"
        hardware="$root/components/improved-rv32imac/hardware.fpr" ;;
    builtin|builtin-sim|builtin-tcxo|builtin-tcxo-sim)
        [ "$mhz" = 54 ] || { echo "Builtin radio requires 54 MHz" >&2; exit 2; }
        board=builtin/board
        case "$1" in
            builtin-tcxo*) models=tcxo; program=probe ;;
            *) models=lora; program=demo ;;
        esac
        out="$root/build/imac-builtin-$models"
        # Firmware: fprisc.lock's sources and fpr. Hardware: fpr.toml's fpr,
        # which must not see FPR_HOME (it would read that tree's std).
        firmware_home=${FPR_HOME:-$(sh "$root/tools/fprisc-pin.sh")}
        unset FPR_HOME ;;
    lora|lora-sim)
        out="$out-${1}"
        BOOT_ASM="$here/lora.S"
        models=lora ;;
    tcxo|tcxo-sim)
        out="$out-${1}"
        BOOT_ASM="$here/tcxo.S"
        models=tcxo ;;
    radio|radio-sim)
        out="$out-radio"
        BOOT_ASM="$here/getstatus.S"
        models=radio ;;
esac
mkdir -p "$out"
cd "$out"
export XDG_CACHE_HOME="${XDG_CACHE_HOME:-$root/.cache}"
if [ -n "${OSS_CAD_SUITE:-}" ]; then
    PATH="$OSS_CAD_SUITE/bin:$PATH"
    export PATH
fi
fpr=${FPR:-fpr}
yosys=${YOSYS:-yosys}
if [ "${1:-}" = manifest ]; then
    "$fpr" run "$here/timing$mhz.fpr" > wcet.json
    echo "wrote $out/wcet.json"
    exit
fi
if [ "$board" = builtin/board ]; then
    FPR_HOME="$firmware_home" sh "$here/builtin/build.sh" "$program"
else
riscv64-unknown-elf-as -march=rv32imac -mabi=ilp32 "${BOOT_ASM:-$root/tests/rv32imac/boot.S}" -o boot.o
riscv64-unknown-elf-ld -m elf32lriscv -Ttext=0 -e _start boot.o -o boot.elf
riscv64-unknown-elf-objcopy -O binary boot.elf boot.bin
python3 - <<'PY'
from pathlib import Path
import struct
image = Path("boot.bin").read_bytes()
assert len(image) <= 8192, "boot image exceeds BRAM"
Path("boot.hex").write_text("".join(f"{w:08x}\n" for w, in struct.iter_unpack("<I", image.ljust(8192, b"\0"))))
PY
fi
"$fpr" run "$here/$board.fpr" > board.il
case "${1:-}" in
sim|*-sim)
    "$fpr" run "$core" > core.il
    "$yosys" -Q -q -p "read_rtlil core.il; hierarchy -check -top rv32imac; check -assert; write_cxxrtl cpu.cc"
    "$yosys" -Q -q -p "read_rtlil core.il; read_rtlil board.il; hierarchy -check -top system; check -assert; write_cxxrtl system.cc"
    inc=$("${YOSYS_CONFIG:-yosys-config}" --datdir)/include/backends/cxxrtl/runtime
    for model in $models; do
        "${CXX:-c++}" -O2 -std=c++17 -DCLOCK_MHZ="$mhz" -I"$inc" -I. "$root/tests/rv32imac/${model}_sim.cc" -o "$model-sim"
        "./$model-sim"
    done
    exit ;;
esac
"$fpr" run "$hardware" > core.il
# The HDL backend emits each eligible multiplier as a physical cell before synthesis.
"$yosys" -Q -l synth.log -p 'read_rtlil core.il; read_rtlil board.il; synth_gowin -nodsp -top top -json mapped.json; select -assert-count 4 t:MULT18X18; select -assert-any t:SPX9 t:SP t:pROM' > /dev/null
# Optional timing-focused placement for the improved core only.
case "${1:-}:${IMPROVED_PLACEMENT:-default}" in
    improved-core:weighted) set -- --placer-heap-timingweight 20 --placer-heap-critexp 3 ;;
    improved-core:default) set -- ;;
    improved-core:*) echo "IMPROVED_PLACEMENT must be default or weighted" >&2; exit 2 ;;
    *) set -- ;;
esac
nextpnr-himbaechel "$@" --device GW2AR-LV18QN88C8/I7 --vopt family=GW2A-18C \
    --vopt "cst=$here/pins.cst" --freq "$mhz" --json mapped.json --write board-routed.json \
    --report board-timing.json
gowin_pack -d GW2A-18C -o rv32imac.fs board-routed.json
