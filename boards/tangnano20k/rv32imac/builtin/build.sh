#!/bin/sh
set -eu
here=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
root=$(cd "$here/../../../.." && pwd)
# fprisc.lock's source tree unless FPR_HOME names another one.
home=${FPR_HOME:-$(sh "$root/tools/fprisc-pin.sh")}
home=$(cd "$home" && pwd)
# Invoked in the selected board output directory.
export FPR_HOME="$home"
export XDG_CACHE_HOME="${XDG_CACHE_HOME:-$root/.cache}"
fpr="$home/fpr" # the compiler must match the runtime and machine sources below
m="$home/machine/builtin"
b="$m/rv32imac-hdl"
r="$home/runtime"
"$fpr" compile --system=bare-metal --profile=builtin --target=rv32 "$here/$1.fpr" program.s
set --
while IFS= read -r unit; do
    [ -z "$unit" ] || set -- "$@" "$unit"
done < program.s.units
libgcc=$(riscv64-unknown-elf-gcc -march=rv32im -mabi=ilp32 -print-libgcc-file-name)
riscv64-unknown-elf-gcc -march=rv32imac_zicsr_zifencei -mabi=ilp32 -mcmodel=medany -ffixed-x27 \
    -ffreestanding -nostdlib -nostartfiles -Os -fno-builtin -fno-stack-protector \
    -DFPR_NHARTS=1 -DFPR_BUILTIN -DFPR_BUILTIN_HEAP_MAX_BYTES=8388608 \
    -ffunction-sections -fdata-sections -Wl,--gc-sections -I"$r" -I"$m" -T "$here/rom.ld" \
    "$b/crt0.S" "$b/board.c" "$m/heap.c" "$m/unsafe.c" "$m/tangnano20k/machine.c" \
    "$r/runtime.c" "$r/i32.c" "$r/bits.c" "$home/machine/virt/memshim.c" \
    program.s "$@" "$libgcc" -o program.elf
riscv64-unknown-elf-size program.elf
riscv64-unknown-elf-objcopy -O binary program.elf boot.bin
