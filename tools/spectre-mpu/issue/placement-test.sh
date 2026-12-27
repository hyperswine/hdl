#!/bin/sh
# Intent: isolate placement with fixed data and a deliberately conflicting
# link. Requires the macOS QEMU plugin build and an HDL palette.
set -eu
I=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
H=$(cd "$I/../../.." && pwd)
Q=$(cd "$1" && pwd)
dir=$(mktemp -d)
trap 'rm -rf "$dir"' EXIT
cd "$dir"
awk '{print "0x"$1","}' "$H/build/spectre-mpu/palette.hex" > hud-palette.h
cat >probe.c <<'C'
#include <stdint.h>
#include "font.h"
#define MPU_SCAN_BASE 0x80700000
enum { TILE_W=128, TILE_H=60 };
static uint32_t directory_words[256*32];
C
sed -n '/^static uint8_t \*const pixels=/,/^\/\* Cross both/{ /^#endif/d; /^\/\* Cross both/d; p; }' $Q/tests/mpuhud.c >>probe.c
cat >>probe.c <<'C'
static volatile unsigned output;
void __attribute__((noinline)) fpr_fn_main(void) {
  directory_words[0]=6;
  directory_words[1]=(127u<<16)|(59u<<24);
  directory_words[11]=256;
  directory_words[14]=3*256;
  for(int y=0;y<600;y+=60) for(int x=0;x<1024;x+=128)
    if(!raster(x,y,1)) __builtin_trap();
C
grep 'for (int i=0;i<614400;i++) signature=' "$Q/tests/mpuhud.c" >>probe.c
cat >>probe.c <<'C'
  output=signature;
  *(volatile unsigned*)0x100000=0x5555;
  for(;;){}
}
asm(".section .text.start,\"ax\"\n.global _start\n_start: li sp,0x80600000\ncall fpr_fn_main\n.previous");
C
cat >link.ld <<'L'
ENTRY(_start)
SECTIONS { . = 0x80000000; .text : { *(.text.start) . += 1216; *(.text*) }
. = 0x80020000; .rodata : { *(.rodata*) } .data : { *(.data*) } .bss : { *(.bss*) } }
L
riscv64-unknown-elf-gcc -O2 -march=rv32imac -mabi=ilp32 -mcmodel=medany -msmall-data-limit=0 -fno-builtin -nostdlib -I$Q/bsp/spectre-mpu -Tlink.ld probe.c -o probe.elf
cc -O3 -dynamiclib -undefined dynamic_lookup -I$(brew --prefix)/include $(pkg-config --cflags glib-2.0) "$I/trace.c" -o plugin.so $(pkg-config --libs glib-2.0)
start=$(riscv64-unknown-elf-nm probe.elf|awk '$3=="fpr_fn_main"{print $1}')
test -n "$start"
qemu-system-riscv32 -M virt -bios none -kernel probe.elf -m 8M -smp 1 -nographic -monitor none -plugin "$PWD/plugin.so,o=$PWD/trace,s=$start,n=80000000"

c++ -O3 -std=c++17 "$I/placement.cpp" -o placement
./placement <trace >sweep.csv
sed 's/\. += 1216;/& . += @TEXT_PAD@;/' link.ld >template.ld
for budget in 0 512; do
    python3 "$I/place.py" sweep.csv template.ld trial.ld --budget "$budget" >prediction
    cat prediction
    riscv64-unknown-elf-gcc -O2 -march=rv32imac -mabi=ilp32 -mcmodel=medany -msmall-data-limit=0 -fno-builtin -nostdlib -I"$Q/bsp/spectre-mpu" -Ttrial.ld probe.c -o trial.elf
    ROWS=80000000 sh "$I/run.sh" trial.elf -m 8M >result
    cat result
    grep -q " fills=$(sed 's/.*=//' prediction) " result
done
