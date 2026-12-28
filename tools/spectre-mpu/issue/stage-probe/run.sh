#!/bin/sh
# Intent: time probe.v with Gowin's own synthesis, placement and timing at
# the slow corner, for each shape and a few placements, and print the
# highest clock and the size of each. nextpnr is not used: it times nothing
# that passes through distributed RAM, and the register file is in this loop.
#
#   sh tools/spectre-mpu/issue/stage-probe/run.sh [WORK]
#
# Needs the Gowin IDE (GOWIN_IDE, default the macOS application). The clock
# asked for is 166 MHz on purpose: Gowin stops improving once a constraint
# is met, so a constraint it can meet hides the real limit.
set -eu
here=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
ide=${GOWIN_IDE:-/Applications/GowinIDE.app/Contents/Resources/Gowin_EDA/IDE}
work=${1:-$(mktemp -d)}
echo "wide early shifts placement: MHz, LUT+ALU, RAM16, registers"
for shape in "0 0 1" "0 1 1" "0 1 0" "1 0 1" "1 1 1" "1 1 0"; do
    set -- $shape
    for place in 0 1 3; do
        d=$work/v$1$2$3-p$place
        mkdir -p "$d"
        sed "s/parameter WIDE = 0, parameter EARLY = 0, parameter SHIFTS = 1/parameter WIDE = $1, parameter EARLY = $2, parameter SHIFTS = $3/" \
            "$here/probe.v" >"$d/probe.v"
        printf 'create_clock -name core -period 6.0 [get_ports {clk}]\nreport_timing -setup -max_paths 60 -max_common_paths 1\n' >"$d/top.sdc"
        printf 'set_device -name GW2AR-18C GW2AR-LV18QN88C8/I7\nadd_file -type verilog probe.v\nadd_file top.sdc\nset_option -top_module top\nset_option -output_base_name top\nset_option -verilog_std sysv2017\nset_option -timing_driven 1\nset_option -place_option %s\nrun all\n' "$place" >"$d/run.tcl"
        (cd "$d" && DYLD_FRAMEWORK_PATH=$ide/lib DYLD_LIBRARY_PATH=$ide/lib LD_LIBRARY_PATH=$ide/lib "$ide/bin/gw_sh" run.tcl >gw.log 2>&1) || true
        mhz=$(grep -E '^[[:space:]]*1[[:space:]]+core[[:space:]]+166' "$d/impl/pnr/top.tr" | awk '{print $4}')
        size=$(grep -E 'LUT,ALU|SSRAM|Logic Register as FF' "$d/impl/pnr/top.rpt.txt" | awk -F'|' '{printf "%s,", $2}' | tr -s ' ')
        echo "$1 $2 $3 $place: ${mhz:-failed}, $size"
    done
done
