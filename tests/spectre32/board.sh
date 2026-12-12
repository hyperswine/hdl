#!/bin/sh
# board.sh SPECTRE_UART PORT: upload and run the self-test on a Spectre-32 board.
# SPECTRE_UART is QOS's hal/spectre/tools/spectre-uart, built with cc. The card is
# only read. Nothing may be connected to the header pins, which the test drives.
set -eu
here=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
out="$here/../../build/spectre32"
mkdir -p "$out"
sh "$here/program.sh" selftest "$out"
SPECTRE_MHZ=54 "$1" "$2" upload "$out/selftest.bin" 10 2 expect "ECHO" 60 delay 100 \
    send-hex 68656c6c6f2073706563747265203332 send-hex 2e expect "BURST" 10 delay 5 \
    send-hex 3031323334353637383930313233343536373839 expect "SELFTEST PASS" 10 expect "DONE" 5
