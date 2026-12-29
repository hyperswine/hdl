#!/bin/sh
# Prove one-step preservation of the queue invariant for arbitrary inputs.
set -eu
here=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
tmp=$(mktemp -d)
trap 'rm -f "$tmp/queue.il" "$tmp/queue.v" "$tmp/proof.log"; rmdir "$tmp"' EXIT
"${FPR:-fpr}" run "$here/queue.fpr" >"$tmp/queue.il"
cp "$here/queue.v" "$tmp"
(
    cd "$tmp"
    yosys -Q -p '
        read_rtlil queue.il
        read_verilog queue.v
        hierarchy -check -top queue
        proc
        flatten
        opt_clean
        setundef -undriven -anyseq
        opt_clean
        sat -seq 1 -set legal 1 -prove split 0 -falsify
        sat -seq 2 -set-at 1 legal 1 -prove-skip 1 -prove safe 1 -verify -show-ports
    ' >proof.log 2>&1 || { tail -50 proof.log; exit 1; }
)
echo "PASS: fetch queue preserves valid halfwords, fault positions and bounds"
