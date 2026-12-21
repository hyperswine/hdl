#!/bin/sh
# rom/build.sh OUT MHZ: compile the boot ROM to OUT/boot.bin. The id in its
# identity line is the start of a digest of the hardware and ROM sources.
set -eu
here=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
board=$(dirname "$here")
root=$(CDPATH= cd -- "$board/../../.." && pwd)
id=$(cat "$board"/*.fpr "$board"/*.h "$board"/pins.cst "$here"/rom.* "$here"/start.S "$root"/components/tangnano20k/*.fpr "$root"/components/rv32imac/*.fpr | shasum -a 256)
cross=${CROSS:-riscv64-unknown-elf-}
"${cross}gcc" -march=rv32imac_zicsr_zifencei -mabi=ilp32 -Os -Wall -Wextra -Werror -ffreestanding -nostdlib -nostartfiles \
    -msmall-data-limit=0 -DCLOCK_MHZ="$2" -DBUILD_HI=0x"$(echo "$id" | cut -c1-8)u" -DBUILD_LO=0x"$(echo "$id" | cut -c9-16)u" \
    -Wl,--no-warn-rwx-segments -T "$here/rom.ld" "$here/start.S" "$here/rom.c" -lgcc -o "$1/rom.elf"
"${cross}objcopy" -O binary -j .text "$1/rom.elf" "$1/boot.bin"
