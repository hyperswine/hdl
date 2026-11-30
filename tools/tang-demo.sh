#!/bin/sh
# Build one FPGA demo with the installed OSS CAD Suite on PATH.
set -eu
cd "$(dirname "$0")/.."
case "${1:-}" in
    fulladder|rippleadder|counter|shiftreg|trafficlight|alu|pwm|uart|rv32cpu|blinky_tn20k) example=$1 ;;
    *) echo "Usage: sh tools/tang-demo.sh <example name>" >&2; exit 2 ;;
esac
out="build/tangnano20k/$example"
mkdir -p "$out"
fpr run "examples/$example.fpr" > "$out/example.v"
yosys -q -p "read_verilog -Ddemo_$example $out/example.v boards/tangnano20k/demo.v; synth_gowin -top demo -json $out/synth.json"
# These demos reset internally and use only the clock and LED constraints.
sed '/"rst"/d' constraints/tangnano20k.cst > "$out/demo.cst"
nextpnr-himbaechel --device GW2AR-LV18QN88C8/I7 --vopt family=GW2A-18C \
    --freq 27 --vopt "cst=$out/demo.cst" --json "$out/synth.json" --write "$out/routed.json"
gowin_pack -d GW2A-18C -o "$out/$example.fs" "$out/routed.json"
