#!/bin/sh
# Usage: sh run.sh ELF [extra QEMU options]. One hart, QEMU plugin API 7.
set -eu
elf=$1; shift
start=$(riscv64-unknown-elf-nm "$elf" | awk '$3=="fpr_fn_main"{print $1}')
test -n "$start" || { echo "missing fpr_fn_main" >&2; exit 1; }
dir=$(dirname "$0")
tmp=$(mktemp -d)
trap 'rm -f "$tmp/plugin.so" "$tmp/replay" "$tmp/stream"; rmdir "$tmp"' EXIT
case $(uname) in
 Darwin) flags="-dynamiclib -undefined dynamic_lookup -I$(brew --prefix)/include";;
 *) flags="-shared -fPIC";;
esac
cc -O3 $flags $(pkg-config --cflags glib-2.0) "$dir/trace.c" -o "$tmp/plugin.so" $(pkg-config --libs glib-2.0)
c++ -std=c++17 -O3 "$dir/replay.cpp" -o "$tmp/replay"
mkfifo "$tmp/stream"
"$tmp/replay" <"$tmp/stream" &
pid=$!
if ! qemu-system-riscv32 -M virt -bios none -kernel "$elf" -m 256M -smp 1 -nographic -monitor none \
  -plugin "$tmp/plugin.so,o=$tmp/stream,s=$start,n=${ROWS:-2000000001}" "$@" >&2; then
  kill "$pid" 2>/dev/null || :
  exit 1
fi
wait "$pid"
