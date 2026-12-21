#!/bin/sh
# Run in the profile build directory after generating the system and CPU.
set -eu
here=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
cross=${CROSS:-riscv64-unknown-elf-}
"${cross}gcc" -march=rv32imac_zicsr_zifencei -mabi=ilp32 -nostdlib -Wl,-Ttext=0,--no-relax \
    "$here/probe.S" -o probe.elf
"${cross}objcopy" -O binary -j .text probe.elf probe.bin
python3 - <<'PY' >probe.hex
from pathlib import Path
import struct
data = Path("probe.bin").read_bytes()
assert 0 < len(data) <= 4096
for word, in struct.iter_unpack("<I", data.ljust(4096, b"\0")):
    print(f"{word:08x}")
PY
yosys -q -p 'read_rtlil cpu.il board.il; delete system/c:phy; hierarchy -top system; write_verilog -noattr mpu.v'
iverilog -g2012 -DPIPE -DWIDE -s mpu_tb -o mpu_test mpu.v triangle_stream.v wide_scanout.v \
    "$here/../gpu/scene/video/setup_tb.v" "$here/mpu_tb.v"
vvp mpu_test
