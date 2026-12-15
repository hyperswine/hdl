#!/bin/sh
set -eu
here=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
root=$(cd "$here/../../../.." && pwd)
cd "${OUT:-$root/build/improved-lines}"
yosys -q -p 'read_rtlil board.il; hierarchy -top sdram; write_verilog -noattr controller.v'
iverilog -g2012 -s test -o test.vvp controller.v "$here/cache.v" "$here/bridge.v" "$here/test.sv"
vvp test.vvp
