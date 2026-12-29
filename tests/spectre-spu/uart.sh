#!/bin/sh
# Intent: run uart.c on the Spectre-SPU just generated, with the UART's
# output looped back to its input, and fail unless it ends with 0x5555.
# Run by `boards/tangnano20k/spectre-spu/build.sh uart` in the build folder.
set -eu
here=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
mpu="$here/../spectre-mpu"
cross=${CROSS:-riscv64-unknown-elf-}
casdef=
if [ "${CAS:-2}" = 3 ]; then casdef=-DCAS3; fi
if [ "${PINS:-direct}" = registered ]; then casdef="$casdef -DPINS_REGISTERED"; fi
yosys -q -p 'read_rtlil cpu.il board.il; hierarchy -top system; write_verilog -noattr spu.v'
iverilog -g2012 -I "$mpu" $casdef -DHEADLESS -DLOOPBACK -s trace_tb -o uart_test spu.v "$mpu/mult18x18.v" "$mpu/trace_tb.v"
mkdir -p uart
cd uart
"${cross}gcc" -march=rv32imac_zicsr -mabi=ilp32 -O2 -ffreestanding -nostdlib -mno-relax -msmall-data-limit=0 \
    -T "$mpu/../../boards/tangnano20k/spectre-mpu/firmware/boot.ld" \
    -Wl,--defsym=ORIGIN_ADDR=0x80000000,--defsym=LIMIT=65536 "$here/uart.c" -o uart.elf
"${cross}objcopy" -O binary -j .text uart.elf uart.bin
# The boot ROM here is one jump to SDRAM.
printf '.globl _start\n_start: lui t0,0x80000\n jr t0\n' >rom.S
"${cross}gcc" -march=rv32imac -mabi=ilp32 -nostdlib -Wl,-Ttext=0 rom.S -o rom.elf
"${cross}objcopy" -O binary -j .text rom.elf rom.bin
hex() { python3 -c '
import struct,sys
d=open(sys.argv[1],"rb").read(); d+=b"\0"*(-len(d)%4)
n=int(sys.argv[2])
if n: d=d.ljust(4*n,b"\0")
print("\n".join("%08x"%w for w, in struct.iter_unpack("<I",d)))' "$1" "$2"; }
hex rom.bin 1024 >rom.hex
hex uart.bin 0 >ram.hex
vvp ../uart_test +limit=${UART_LIMIT:-12000000} | tee uart.log
grep -q 'exit 00005555' uart.log
