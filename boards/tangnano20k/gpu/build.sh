#!/bin/sh
set -eu
here=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
checker=check.py
case "${2:-single}" in
  single) target=gpu; program=demo; rtl=system; sim=sim; mhz=27; dsp=13; bench=tb; unit=shader_tb ;;
  dual) target=gpu-dual; program=dual; rtl=dual; sim=dual_sim; mhz=54; dsp=22; bench=dual_tb; unit=wide_tb ;;
  quad) target=gpu-quad; program=quad; rtl=quad; sim=quad_sim; mhz=54; dsp=48; bench=quad_tb; unit=quad_vertex_tb; checker=quad_check.py ;;
  max) target=gpu-max; program=quad; rtl=max; sim=max_sim; mhz=54; dsp=48; bench=quad_tb; unit=quad_vertex_tb; checker=quad_check.py ;;
  *) echo "Expected single, dual, quad or max" >&2; exit 2 ;;
esac
out="$here/../../../build/$target"
mkdir -p "$out"
cd "$out"
prefix=${CROSS:-riscv64-unknown-elf-}
"${prefix}gcc" -nostdlib -march=rv32im_zve32x -mabi=ilp32 -Wl,-Ttext=0,--no-relax "$here/$program.S" -o demo.elf
"${prefix}objcopy" -O binary -j .text demo.elf boot.bin
case "${1:-sim}" in
  sim)
    fpr run "$here/$sim.fpr" > sim.il
    yosys -q -p 'read_rtlil sim.il; hierarchy -check -top system; check -assert; write_verilog -noattr sim.v'
    iverilog -g2012 -s "$unit" -o shader.vvp sim.v "$here/$unit.v"
    vvp shader.vvp
    iverilog -g2012 -D"PROFILE_$rtl" -s tb -o sim.vvp sim.v "$here/$bench.v"
    vvp sim.vvp
    if [ "$rtl" = max ]; then
      python3 "$here/$checker" frames.bin --extra
    else
      python3 "$here/$checker" frames.bin
    fi
    ;;
  build)
    fpr run "$here/$rtl.fpr" > gpu.il
    yosys -Q -l synth.log -p "read_rtlil gpu.il; synth_gowin -nodsp -top top -json mapped.json; select -assert-count $dsp t:MULT18X18" >/dev/null
    nextpnr-himbaechel --device GW2AR-LV18QN88C8/I7 --vopt family=GW2A-18C \
      --vopt "cst=$here/pins.cst" --freq "$mhz" --json mapped.json --write routed.json --report timing.json
    gowin_pack -d GW2A-18C -o gpu.fs routed.json
    ;;
  *) echo "Usage: $0 [sim|build] [single|dual|quad|max]" >&2; exit 2 ;;
esac
