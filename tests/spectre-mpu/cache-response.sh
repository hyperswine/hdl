#!/bin/sh
# Use board.il from SPECTRE_CACHE=direct SPECTRE_STORES=2.
set -eu
here=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
tmp=$(mktemp -d)
trap 'rm -f "$tmp/board.il" "$tmp/cache-response.v" "$tmp/check.ys" "$tmp/proof.log"; rmdir "$tmp"' EXIT
cp "${1:?usage: cache-response.sh path/to/board.il}" "$tmp/board.il"
cp "$here/cache-response.v" "$tmp/"
cd "$tmp"
echo 'read_rtlil board.il; hierarchy -top cache; cd cache' >check.ys
for reg in pending queued busy reading strobe fresh side ripe beat held_mask back_mask \
           held_tag seen target held_addr back_addr held_data back_data data; do
    printf 'rename -output $state_%s q_%s\n' "$reg" "$reg" >>check.ys
done
cat >>check.ys <<'YS'
cd ..
read_verilog cache-response.v
hierarchy -check -top cache_response
proc
flatten
opt_clean
setundef -undriven -anyseq
opt_clean
sat -seq 2 -set-at 1 rst 1 -prove-skip 1 -prove invariant 1 -verify
sat -seq 2 -set-at 1 invariant 1 -set-at 1 contract 1 -prove-skip 1 -prove invariant 1 -verify
sat -seq 1 -set invariant 1 -set contract 1 -prove from_fill 0 -falsify
sat -seq 1 -set invariant 1 -set contract 1 -prove from_back 0 -falsify
sat -seq 1 -set invariant 1 -set contract 1 -prove from_shared 0 -falsify
sat -seq 1 -set invariant 1 -set contract 1 -prove correct 1 -verify -show-ports
YS
yosys -Q -s check.ys >proof.log 2>&1 || { tail -50 proof.log; exit 1; }
echo 'PASS: direct cache response, posted stores, fill and shared reads'
