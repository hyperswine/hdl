#!/bin/sh
# Build a flat SDRAM payload for tools/spectre-mpu/ram.py.
set -eu
here=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
cross=${CROSS:-riscv64-unknown-elf-}
out=${1:?usage: split.sh OUTPUT.bin [both|first|second|neither|zero|low|high|readback]}
first=0 second=4 word=0xffffffff readback=
case ${2:-both} in
    both) ;;
    readback) readback=-DREADBACK ;;
    first) second=36 ;;
    second) first=-32 ;;
    neither) first=-32 second=36 ;;
    zero) word=0 ;;
    low) word=0xefffffff ;;
    high) word=0x10000000 ;;
    *) echo "unknown split probe: $2" >&2; exit 1 ;;
esac
tmp=$(mktemp -d)
trap 'rm -f "$tmp/split.elf"; rmdir "$tmp"' EXIT
"${cross}gcc" -march=rv32ic_zicsr -mabi=ilp32 -nostdlib \
    $readback -DFIRST_OFFSET="$first" -DSECOND_OFFSET="$second" -DALIAS_WORD="$word" \
    -Wl,-Ttext=0x80000000,--no-relax "$here/split.S" -o "$tmp/split.elf"
"${cross}objcopy" -O binary -j .text "$tmp/split.elf" "$out"
python3 - "$out" <<'PY'
from pathlib import Path
import sys
data = Path(sys.argv[1]).read_bytes()
if data[0x2636:0x2644] != bytes.fromhex('0100 efe06fb2 8967 93878732 6384'):
    raise ValueError('unexpected split ADDI location or encoding')
PY
