#!/bin/sh
# Run against the generated pipe7 RTLIL. No board access.
set -eu
here=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
tmp=$(mktemp -d)
trap 'rm -f "$tmp/cpu.il" "$tmp/short_alu.v" "$tmp/proof.log"; rmdir "$tmp"' EXIT
cp "${1:?usage: short-alu.sh path/to/pipe7/cpu.il}" "$tmp/cpu.il"
cp "$here/short_alu.v" "$tmp/"
(
    cd "$tmp"
    # First require a legal early retirement to exist. Then look for any
    # operands or legal early instruction whose forwarded result differs.
    yosys -Q -p '
        read_rtlil cpu.il
        read_verilog short_alu.v
        hierarchy -check -top short_alu
        flatten
        opt_clean
        setundef -undriven -anyseq
        opt_clean
        sat -seq 1 -prove eligible 0 -falsify -show-ports
        sat -seq 1 -set eligible 1 -prove equal 1 -verify -show-ports
    ' >proof.log 2>&1 || { tail -60 proof.log; exit 1; }
)
echo "PASS: early write matches full execute for arbitrary operands"
