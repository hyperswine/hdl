#!/bin/sh
set -eu
here=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
out="$here/../../../../build/gpu-boxes"
mode=${1:-sim}
profile=${2:-base}
source=boxes
case "$profile" in
  base) set -- ;;
  pipe|ahead|queue)
    out="$out-$profile"
    source=pipeline
    if [ "$mode" != sim ] && [ "$profile" != pipe ]; then
      echo "queue and ahead are simulation comparisons only" >&2
      exit 2
    fi
    set -- -DPIPE
    if [ "$profile" != queue ]; then set -- "$@" -DAHEAD; fi ;;
  *) echo "Expected base, queue, ahead or pipe" >&2; exit 2 ;;
esac
mkdir -p "$out"
cd "$out"
prefix=${CROSS:-riscv64-unknown-elf-}
"${prefix}gcc" -nostdlib -march=rv32im -mabi=ilp32 -Wa,-I"$here" -Wl,-Ttext=0,--no-relax "$here/scene.S" -o demo.elf
"${prefix}objcopy" -O binary -j .text demo.elf boot.bin
python3 "$here/atlas.py" >atlas.bin
case "$mode" in
 sim|bench)
    entry=$mode
    if [ "$profile" != base ]; then entry=${profile}_$mode; fi
    fpr run "$here/$entry.fpr" >sim.il
    yosys -q -p 'read_rtlil sim.il; hierarchy -check -top system; check -assert; write_verilog -noattr sim.v'
    if [ "$profile" = pipe ] || [ "$profile" = ahead ]; then
        iverilog -g2012 -s rom_tb -o rom.vvp sim.v "$here/rom_tb.v"
        vvp rom.vvp
    fi
    if [ "$mode" = bench ]; then
        iverilog -g2012 -I"$here" "$@" -s bench -o bench.vvp sim.v "$here/bench.v"
        vvp bench.vvp
    else
        iverilog -g2012 -I"$here" "$@" -s tb -o sim.vvp sim.v "$here/tb.v"
        vvp sim.vvp
        if [ "$profile" = pipe ]; then
            python3 "$here/check.py" sim.bin --wide
        else
            python3 "$here/check.py" sim.bin
        fi
    fi
    ;;
 build)
    fpr run "$here/$source.fpr" >gpu.il
    yosys -Q -l synth.log -p 'read_rtlil gpu.il; synth_gowin -nodsp -top top -json mapped.json; select -assert-count 28 t:MULT18X18' >/dev/null
    nextpnr-himbaechel --placer-heap-timingweight 20 --placer-heap-critexp 3 \
       --device GW2AR-LV18QN88C8/I7 --vopt family=GW2A-18C \
       --vopt "cst=$here/../pins.cst" --freq 54 --json mapped.json --write routed.json --report timing.json
    gowin_pack -d GW2A-18C -o gpu.fs routed.json
    ;;
 *) echo "Usage: $0 [sim|bench|build] [base|pipe|queue|ahead]" >&2; exit 2 ;;
esac
