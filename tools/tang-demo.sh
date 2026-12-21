#!/bin/sh
# Build one FPGA demo with the installed OSS CAD Suite on PATH.
set -eu
cd "$(dirname "$0")/.."
example=${1:-}
case "$example" in
    fulladder|rippleadder|counter|shiftreg|trafficlight|alu|pwm|uart|rv32cpu|blinky_tn20k) kind=led ;;
    fir|ram_checksum) kind=framed ;;
    uart_hello_tn20k|rv32_tn20k|gray_tn20k|johnson_tn20k|rule30_tn20k|bcd_hours_tn20k|lfsr_tn20k) kind=board ;;
    *) echo "Usage: sh tools/tang-demo.sh <example name> [sim|build]" >&2; exit 2 ;;
esac
out="build/tangnano20k/$example"
mkdir -p "$out"
export XDG_CACHE_HOME="${XDG_CACHE_HOME:-$PWD/.cache}"
if [ -n "${OSS_CAD_SUITE:-}" ]; then PATH="$OSS_CAD_SUITE/bin:$PATH"; export PATH; fi
mode=${2:-build}
case "$mode" in sim) bit=1; netlist="$out/sim.il" ;; build) bit=21; netlist="$out/demo.il" ;; *) echo "Expected sim or build" >&2; exit 2 ;; esac
case "$kind" in
board)
    if [ "$mode" = build ]; then
        fpr sol project.sol synthesise "examples/$example.fpr"
        cp "build/$example.fs" "$out/$example.fs"
        exit
    fi
    case "$example" in
        uart_hello_tn20k|rv32_tn20k) graph='Example.circuitOf 4 8' ;;
        gray_tn20k) graph='Trace.demoOf 3 Example.advance Example.gray' ;;
        *) graph='Trace.demoOf 3 Example.advance (fn q -> q)' ;;
    esac
    cat > "$out/emit-$mode.fpr" <<EOF
Demo = use "../../../examples/tangnano20k/demo".
Example = use "../../../examples/$example".
Trace = use "../../../examples/led_trace".
T = use "../../../src/structural".
graph = $graph.
top = T.moduleText "demo" [("clk",1)] [("led",6),("uart_tx",1)] Nil Nil
  [Demo.startup "rst" "clk",T.instanceOf "system" "dut" Nil
    (T.pins ["clk","rst","led","uart_tx"] + (if "$example" == "uart_hello_tn20k" or "$example" == "rv32_tn20k" then [("btn_s2","1'0")] else Nil))].
main = print (top + Demo.emit "system" graph).
EOF
    ;;
framed)
    if [ "$mode" = sim ]; then emitter=emitRtlil; baud=4; else emitter=emitGowinRtlil; baud=234; fi
    cat > "$out/emit-$mode.fpr" <<EOF
H = use "../../../hdl".
Example = use "../../../examples/$example".
main = print (Example.board H.$emitter $baud).
EOF
    ;;
led)
    circuit=Example.circuit
    case "$example" in
    rippleadder) circuit='(Example.circuitOf 4)' ;;
    blinky_tn20k) if [ "$mode" = sim ]; then circuit='(Example.circuitOf 8)'; fi ;;
    esac
    cat > "$out/emit-$mode.fpr" <<EOF
Demo = use "../../../examples/tangnano20k/demo".
Example = use "../../../examples/$example".
main = print (Demo.board "$example" $circuit $bit).
EOF
    ;;
esac
fpr run "$out/emit-$mode.fpr" > "$netlist"
if [ "$mode" = sim ]; then
    case "$example" in fir|ram_checksum|uart_hello_tn20k|rv32_tn20k)
        yosys -Q -q -p "read_rtlil $netlist; hierarchy -check -top demo; check -assert; write_cxxrtl $out/model.cc"
        inc=$(yosys-config --datdir)/include/backends/cxxrtl/runtime
        "${CXX:-c++}" -std=c++17 -O2 -I"$inc" -I"$out" tools/demo-uart.cc -o "$out/sim"
        "$out/sim" > "$out/uart.bin"
        python3 tools/check-demo-uart.py "$example" --file "$out/uart.bin"
        exit ;;
    esac
    yosys -Q -q -p "read_rtlil $netlist; hierarchy -check -top demo; flatten; check -assert; sim -clock clk -n 512 -vcd $out/demo.vcd"
    python3 tools/check-demo.py "$example" "$out/demo.vcd"
    exit
fi
check=''
case "$example" in
    fir) check='select -assert-count 4 t:MULT18X18' ;;
    ram_checksum) check='select -assert-any t:SP t:SPX9 t:SDP t:SDPX9 t:DP t:DPX9' ;;
esac
yosys -q -p "read_rtlil $netlist; synth_gowin -nodsp -top demo -json $out/synth.json; $check"
case "$example" in
    fir|ram_checksum) sed -n '/"clk"/p' constraints/tangnano20k.cst > "$out/demo.cst" ;;
    *) sed '/"rst"/d' constraints/tangnano20k.cst > "$out/demo.cst" ;;
esac
sed -n '/"uart_tx"/p' boards/tangnano20k/spectre32/pins.cst >> "$out/demo.cst"
nextpnr-himbaechel --device GW2AR-LV18QN88C8/I7 --vopt family=GW2A-18C \
    --freq 27 --vopt "cst=$out/demo.cst" --json "$out/synth.json" --write "$out/routed.json"
gowin_pack -d GW2A-18C -o "$out/$example.fs" "$out/routed.json"
