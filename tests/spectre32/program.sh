#!/bin/sh
# program.sh NAME OUT: build tests/spectre32/NAME.c as a Spectre-32 image, OUT/NAME.bin.
set -eu
here=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
cross=${CROSS:-riscv64-unknown-elf-}
"${cross}gcc" -march=rv32imac_zicsr_zifencei -mabi=ilp32 -Os -Wall -Wextra -Werror -ffreestanding -nostdlib -nostartfiles \
    -Wl,--no-warn-rwx-segments -T "$here/program.ld" "$here/start.S" "$here/$1.c" -lgcc -o "$2/$1.elf"
"${cross}objcopy" -O binary "$2/$1.elf" "$2/$1.bin"
