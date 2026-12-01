#!/bin/sh
# Run from any directory. "sim" runs the CPU with a wait-state memory model.
set -eu
here=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
root=$(cd "$here/../../.." && pwd)
out="$root/build/imac"
mkdir -p "$out"
cd "$out"
export XDG_CACHE_HOME="${XDG_CACHE_HOME:-$root/.cache}"
if [ -n "${OSS_CAD_SUITE:-}" ]; then
    PATH="$OSS_CAD_SUITE/bin:$PATH"
    export PATH
fi
fpr=${FPR:-fpr}
yosys=${YOSYS:-yosys}
"$fpr" run "$root/components/rv32imac/core.fpr" > core.il
"$fpr" run "$here/report.fpr" > report.il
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
if [ "${1:-}" = sim ]; then
    "$yosys" -Q -q -p "read_rtlil core.il; read_rtlil report.il; check -assert; write_verilog -noattr generated.v"
    iverilog -g2012 -s tb -o sim.vvp generated.v "$root/components/rv32imac/core.v" "$root/tests/rv32imac/tb.v"
    vvp sim.vvp
    iverilog -g2012 -s system_tb -o board.vvp generated.v "$root/components/rv32imac/core.v" \
        "$here/top.v" "$here/sdram/memory.v" "$here/sdram/sdram.v" "$root/tests/rv32imac/system_tb.v"
    vvp board.vvp
    exit
fi
# Read the processor directly as RTLIL. Verilog supplies the physical memory
# interface, clocking and structural port connections.
"$yosys" -Q -l synth.log -p "read_rtlil core.il; read_rtlil report.il; read_verilog -sv \"$root/components/rv32imac/core.v\" \"$here/top.v\" \"$here/sdram/sdram.v\" \"$here/sdram/memory.v\" \"$here/sdram/pll.v\"; synth_gowin -top top -json mapped.json" > /dev/null
nextpnr-himbaechel --device GW2AR-LV18QN88C8/I7 --vopt family=GW2A-18C \
    --vopt "cst=$here/pins.cst" --freq 27 --json mapped.json --write board-routed.json \
    --report board-timing.json
gowin_pack -d GW2A-18C -o rv32imac.fs board-routed.json
