#!/bin/sh
set -eu
here=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
root=$(cd "$here/../../../.." && pwd)
out="${OUT:-$root/build/improved-lines}"
mkdir -p "$out"
cd "$out"
if [ -n "${OSS_CAD_SUITE:-}" ]; then PATH="$OSS_CAD_SUITE/bin:$PATH"; export PATH; fi
export XDG_CACHE_HOME="${XDG_CACHE_HOME:-$root/.cache}"
for file in bridge.v fabric.v cache.v; do cp "$here/$file" .; done
cp "$here/../improved-split/loader.S" .
cp "$here/../pins.cst" pins.cst
printf 'IO_LOC "uart_rx" 70;\nIO_PORT "uart_rx" IO_TYPE=LVCMOS33 PULL_MODE=UP;\n' >> pins.cst
riscv64-unknown-elf-gcc -nostdlib -march=rv32im -mabi=ilp32 -Ttext=0 -Wl,--no-relax loader.S -o loader.elf
riscv64-unknown-elf-objcopy -O binary loader.elf loader.bin
"${FPR:-fpr}" run "$here/board.fpr" >board.il
"${FPR:-fpr}" run "$root/components/improved-rv32imac/hardware.fpr" >core.il
yosys -q -p 'read_verilog cache.v fabric.v bridge.v; read_rtlil core.il; read_rtlil board.il; synth_gowin -nodsp -top top -json mapped.json; select -assert-count 4 t:MULT18X18; select -assert-count 2 t:rPLL'
mkdir -p default
nextpnr-himbaechel --device GW2AR-LV18QN88C8/I7 --vopt family=GW2A-18C --vopt cst=pins.cst --freq 63 --json mapped.json --write default/routed.json --report default/timing.json >default/log 2>&1
# Keep placement fixed when selecting CLKOUTP. The shared phase tool
# expects a route with the original 225 degree PLL parameter.
python3 "$here/../improved-split/phases.py" 13 "$@"
cp p13.fs default/bench.fs
