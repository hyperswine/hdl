#!/bin/sh
# Pin the layout and the 12 KiB length used on the board.
set -eu
here=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
cross=${CROSS:-riscv64-unknown-elf-}
out=${1:?usage: heap.sh OUTPUT.bin [plain|detail]}
case ${2:-plain} in
    plain) flag= crc=73bf6459 ;;
    detail) flag=-DDETAIL crc=3f610b06 ;;
    *) echo "expected plain or detail" >&2; exit 1 ;;
esac
tmp=$(mktemp -d)
trap 'rm -f "$tmp/heap.elf" "$tmp/raw.bin"; rmdir "$tmp"' EXIT
"${cross}gcc" $flag -march=rv32imac_zicsr -mabi=ilp32 -nostdlib -nostartfiles -mno-relax \
    -Wl,-Ttext=0x80000000 "$here/heap.S" -o "$tmp/heap.elf"
"${cross}objcopy" -O binary -j .text "$tmp/heap.elf" "$tmp/raw.bin"
python3 - "$tmp/raw.bin" "$out" "$crc" <<'PY'
from pathlib import Path
import sys
import zlib
# Let the host finish the 750000 to 115200 baud transition before
# the SDRAM stage reports CRC. The padding is never executed.
data = Path(sys.argv[1]).read_bytes().ljust(12288, b'\0')
if zlib.crc32(data) != int(sys.argv[3], 16):
    raise ValueError('classifier probe layout or encoding changed')
Path(sys.argv[2]).write_bytes(data)
PY
