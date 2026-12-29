#!/bin/sh
# Intent: run the Spectre-MPU's random programs (tests/spectre-mpu/torture.py)
# on the Spectre-SPU just generated and leave one retirement trace a seed,
# `torture-spu-SEED.trace`, to compare with the multicycle core's on the
# Spectre-MPU (tools/spectre-mpu/trace_compare.py). Run by
# `boards/tangnano20k/spectre-spu/build.sh torture` in the build folder.
#   TORTURE_SEEDS   seeds, default "predict 1 2 3" (predict: the directed
#                   program for the branch predictor; device: the one for
#                   interrupts a device access raises; learnt: the one for
#                   a table of learnt jumps)
#   TORTURE_BLOCKS  blocks a program, default 1500
set -eu
here=$(CDPATH= cd -- "$(dirname -- "$0")/../spectre-mpu" && pwd)
cross=${CROSS:-riscv64-unknown-elf-}
casdef=
if [ "${CAS:-2}" = 3 ]; then casdef=-DCAS3; fi
if [ "${PINS:-direct}" = registered ]; then casdef="$casdef -DPINS_REGISTERED"; fi
yosys -q -p 'read_rtlil cpu.il board.il; hierarchy -top system; write_verilog -noattr spu.v'
iverilog -g2012 -I "$here" $casdef -DHEADLESS -s trace_tb -o trace_test spu.v "$here/mult18x18.v" "$here/trace_tb.v"
hex() { python3 -c '
import struct,sys
d=open(sys.argv[1],"rb").read(); d+=b"\0"*(-len(d)%4)
n=int(sys.argv[2])
if n: assert len(d)<=4*n, "too big"; d=d.ljust(4*n,b"\0")
print("\n".join("%08x"%w for w, in struct.iter_unpack("<I",d)))' "$1" "$2"; }
for seed in ${TORTURE_SEEDS:-predict 1 2 3}; do
    mkdir -p "torture-$seed"
    blocks=${TORTURE_BLOCKS:-1500}
    if [ "$seed" = predict ] || [ "$seed" = device ] || [ "$seed" = learnt ]; then blocks=0; fi
    python3 "$here/torture.py" "$seed" "$blocks" "torture-$seed"
    ( cd "torture-$seed"
      "${cross}gcc" -march=rv32imac_zicsr_zifencei -mabi=ilp32 -nostdlib -Wl,-Ttext=0x80000000,--no-relax body.S -o body.elf
      handler=$("${cross}nm" body.elf | awk '$3=="handler"{print "0x"$1}')
      "${cross}gcc" -march=rv32imac_zicsr -mabi=ilp32 -nostdlib -Wl,-Ttext=0,--no-relax,--defsym=HANDLER="$handler" rom.S -o rom.elf
      "${cross}objcopy" -O binary -j .text body.elf body.bin
      "${cross}objcopy" -O binary -j .text rom.elf rom.bin
      hex rom.bin 1024 >rom.hex
      { hex body.bin 0; cat data.hex; } >ram.hex
      vvp ../trace_test "+trace=../torture-spu-$seed.trace" +irq=irq.txt +limit=${TORTURE_LIMIT:-6000000} )
done
