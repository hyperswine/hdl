#!/bin/sh
set -eu
here=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
out="$here/../../../../build/gpu-scene"
profile=${2:-base}
entry=system
core=$here/../../rv32imac/hardware.fpr
mhz=27
flags=
case "$profile" in
  base) ;;
  fast) out=$out-fast; entry=fast; core=$here/fast_cpu.fpr; mhz=54; flags=-DFAST ;;
  *) exit 2 ;;
esac
mkdir -p "$out"
cd "$out"
cross=${CROSS:-riscv64-unknown-elf-}
compile() {
    "${cross}gcc" $flags -march=rv32im -mabi=ilp32 -Os -Wall -Wextra -Werror -ffreestanding -nostdlib -msmall-data-limit=0 \
       -Wl,--defsym=ORIGIN_ADDR="$2",--defsym=LIMIT="$3" -T "$here/link.ld" "$here/start.S" "$here/$1.c" -lgcc -o "$1.elf"
    "${cross}objcopy" -O binary -j .text "$1.elf" "$4.bin"
    wc -c "$4.bin"
}
case "${1:-build}" in
    app) compile scene 0x20000000 12288 scene; exit ;;
    build|sim) ;;
    *) echo "Usage: $0 [build|app|sim] [base|fast]" >&2; exit 2 ;;
esac
compile loader 0 8192 boot
grep -v 'radio_' "$here/../../rv32imac/pins.cst" >pins.cst
grep -E '"(sd_clk|sd_cmd|sd_dat0|sd_dat3|uart_rx)"' "$here/../../spectre32/pins.cst" >>pins.cst
fpr run "$here/$entry.fpr" >board.il
if [ "${1:-}" = sim ]; then
    if [ "$profile" = fast ]; then
        yosys -q -p 'read_rtlil board.il; delete system/c:cpu system/c:memory system/c:vertex system/c:bus; hierarchy -top system; write_verilog -noattr raster.v'
        yosys -q -p 'read_rtlil board.il; hierarchy -top fabric; check -assert; write_verilog -noattr fabric.v'
        iverilog -g2012 -s fetch_tb -o fetch fabric.v "$here/fetch_tb.v"
        vvp fetch
        yosys -q -p 'read_rtlil board.il; hierarchy -top shader; write_verilog -noattr vector.v'
        iverilog -g2012 -s shader_tb -o vector vector.v "$here/product_tb.v" "$here/../shader_tb.v"
        vvp vector
        bench=stream_tb
    else
        yosys -q -p 'read_rtlil board.il; hierarchy -top raster; check -assert; write_verilog -noattr raster.v'
        bench=raster_tb
    fi
    iverilog -g2012 -o tb raster.v "$here/$bench.v"
    cc $flags -O2 -Wall -Werror "$here/trace.c" -o trace
    mkdir -p sim
    cd sim
    python3 "$here/castle.py"
    for view in 0 1; do
        ../trace "$view" >trace.txt
        vvp ../tb
        mv rtl.raw "rtl$view.raw"
        python3 "$here/verify.py" "rtl$view.raw"
    done
    exit
fi
fpr run "$core" >cpu.il
yosys -Q -l synth.log -p 'read_rtlil cpu.il board.il; synth_gowin -nodsp -top top -json mapped.json' >/dev/null
set --
if [ "$profile" = fast ]; then set -- --seed 3 --placer-heap-timingweight 20 --placer-heap-critexp 3; fi
nextpnr-himbaechel "$@" --device GW2AR-LV18QN88C8/I7 --vopt family=GW2A-18C --vopt "cst=$out/pins.cst" --freq "$mhz" --json mapped.json --write routed.json --report timing.json >route.log 2>&1
gowin_pack -d GW2A-18C -o scene.fs routed.json
