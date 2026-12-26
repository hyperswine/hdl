#!/bin/sh
# Run in the profile build directory after generating the system and CPU.
set -eu
here=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
# CAS selects the chip model's latency and MHZ the start-up time allowed.
casdef=
if [ "${CAS:-2}" = 3 ]; then casdef=-DCAS3; fi
# PINS=registered: the design samples the data pins through its own register.
if [ "${PINS:-direct}" = registered ]; then casdef="$casdef -DPINS_REGISTERED"; fi
iverilog -g2012 -s hdmi_tb -o hdmitest wide_scanout.v output.v "$here/hdmi_tb.v"
vvp hdmitest
python3 "$here/check_buses.py"
cross=${CROSS:-riscv64-unknown-elf-}
# PERF=1: the core has the clock and miss counters; the probe reads them and
# the bench checks them against its own tallies.
perfdef=
if [ "${PERF:-0}" = 1 ]; then perfdef=-DPERF; fi
"${cross}gcc" -march=rv32imac_zicsr_zifencei -mabi=ilp32 -nostdlib -Wl,-Ttext=0,--no-relax \
    $perfdef "$here/probe.S" -o probe.elf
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
iverilog -g2012 $casdef $perfdef -s mpu_tb -o mpu_test mpu.v scene_mul.v triangle_stream.v wide_scanout.v \
    "$here/mult18x18.v" "$here/mpu_tb.v"
vvp mpu_test

tools=$here/../../tools/spectre-mpu
python3 "$here/upload.py" >upload.hex
yosys -q -p 'read_rtlil board.il; delete system/c:cpu system/c:phy system/c:vertex; hierarchy -top system; write_verilog -noattr cachesys.v'
iverilog -g2012 $casdef -P "cache_tb.CLOCK_MHZ=${MHZ:-54}" -s cache_tb -o cachetest cachesys.v scene_mul.v triangle_stream.v wide_scanout.v \
    "$here/mult18x18.v" "$here/cache_tb.v"
vvp cachetest
yosys -q -p 'read_rtlil cpu.il board.il; delete system/c:uart system/c:memory system/c:phy system/c:video system/c:walker system/c:pixel* system/c:plic system/c:pins system/c:spi; hierarchy -top system; write_verilog -noattr processor.v'
iverilog -g2012 $casdef -s boot_tb -o romtest processor.v "$here/mult18x18.v" "$here/boot_tb.v"
vvp romtest
yosys -q -p 'read_rtlil board.il; hierarchy -top sdram; check -assert; write_verilog -noattr mem.v'
iverilog -g2012 $casdef -P "arbiter_tb.CLOCK_MHZ=${MHZ:-54}" -s arbiter_tb -o arbiter mem.v "$here/arbiter_tb.v"
vvp arbiter
python3 "$tools/castle.py"
cc -O2 -Wall -Werror "$here/golden.c" -o golden
./golden
iverilog -g2012 -s stream_tb -o stream "$here/mult18x18.v" scene_mul.v triangle_stream.v "$here/stream_tb.v"
vvp stream

# Full frames take millions of clocks. Verilator runs them in seconds.
if command -v verilator >/dev/null; then
    rm -rf obj_dir
    yosys -q -p 'read_rtlil board.il; delete system/c:cpu system/c:vertex system/c:bus system/c:phy; hierarchy -top system; write_verilog -noattr gpu.v'
    python3 -c 'from pathlib import Path; print("\n".join(f"{x:02x}" for x in Path("castle.pack").read_bytes()[512:8704]))' >atlas.hex
    # Half a system clock in the frame bench's units: 3888 / MHz, rounded.
    half=$(( (3888 + ${MHZ:-54} / 2) / ${MHZ:-54} ))
    verilator --binary --timing -j 2 $casdef -DCLK_HALF=$half -Wno-PINMISSING -Wno-WIDTHEXPAND -Wno-WIDTHTRUNC \
        --top-module frame_tb gpu.v scene_mul.v triangle_stream.v wide_scanout.v \
        "$here/mult18x18.v" "$here/frame_tb.v"
    ./obj_dir/Vframe_tb
    PYTHONDONTWRITEBYTECODE=1 PYTHONPATH="$tools" python3 - <<'PY'
from pathlib import Path
from verify import reference
for view in (0, 1):
    expected, _ = reference(Path("castle.pack").read_bytes(), view)
    if Path(f"frame{view}.raw").read_bytes() != expected:
        raise SystemExit(f"view {view} framebuffer differs")
    print(f"PASS view {view}, all {len(expected)} indices")
PY
else
    echo "Verilator unavailable, skipping two full frames" >&2
fi
