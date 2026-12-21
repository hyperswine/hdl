#!/bin/sh
set -eu
here=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
romflags=
if [ "${1:-}" = spectre-mpu ]; then romflags=-DSPECTRE_MPU; fi
python3 "$here/../split_test.py" >upload.hex
yosys -q -p 'read_rtlil cpu.il board.il; delete system/c:uart system/c:memory system/c:phy system/c:video system/c:walker system/c:pixel* system/c:plic system/c:pins system/c:spi; hierarchy -top system; write_verilog -noattr processor.v'
iverilog -g2012 $romflags -s boot_tb -o romtest processor.v "$here/../video/setup_tb.v" "$here/boot_tb.v"
vvp romtest
yosys -q -p 'read_rtlil board.il; hierarchy -top sdram; check -assert; write_verilog -noattr mem.v'
iverilog -g2012 -s arbiter_tb -o arbiter mem.v "$here/arbiter_tb.v"
vvp arbiter
python3 "$here/../castle.py"
cc -O2 -Wall -Werror "$here/golden.c" -o golden
./golden
iverilog -g2012 -s stream_tb -o stream "$here/../video/setup_tb.v" triangle_stream.v "$here/stream_tb.v"
vvp stream

# Full frames take millions of clocks. Verilator runs them in seconds.
if command -v verilator >/dev/null; then
    yosys -q -p 'read_rtlil board.il; delete system/c:cpu system/c:vertex system/c:bus system/c:phy; hierarchy -top system; write_verilog -noattr gpu.v'
    python3 -c 'from pathlib import Path; print("\n".join(f"{x:02x}" for x in Path("castle.pack").read_bytes()[512:8704]))' >atlas.hex
    verilator --binary --timing -j 2 -Wno-PINMISSING -Wno-WIDTHEXPAND -Wno-WIDTHTRUNC \
        --top-module frame_tb -DPIPE -DWIDE gpu.v triangle_stream.v wide_scanout.v \
        "$here/../video/setup_tb.v" "$here/frame_tb.v"
    ./obj_dir/Vframe_tb
    PYTHONDONTWRITEBYTECODE=1 PYTHONPATH="$here/.." python3 - <<'PY'
from pathlib import Path
from verify import reference
for view in (0, 1):
    expected, _ = reference(Path("castle.pack").read_bytes(), view, True)
    if Path(f"frame{view}.raw").read_bytes() != expected:
        raise SystemExit(f"view {view} framebuffer differs")
    print(f"PASS view {view}, all {len(expected)} indices")
PY
else
    echo "Verilator unavailable, skipping two full frames" >&2
fi
