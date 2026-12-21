#!/bin/sh
# Request a single view from an already running board. Never writes the card.
set -eu
case "${1:-}" in
  [0-7]) out=gpu-scene ;;
  pipe=[0-7]|cpu=[0-7]|train=[0-7]|cache=[0-7]|again|serial|flips) out=gpu-scene-pipe ;;
  wide=[0-7]|scalar=[0-7]|repeat|dump) out=gpu-scene-wide ;;
  *) echo "Usage: sh view.sh VIEW|wide=VIEW|pipe=VIEW|train=VIEW|cache=VIEW|flips|repeat|dump [DEBUGGER_SERIAL]" >&2; exit 2 ;;
esac
here=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
mkdir -p "$here/../../../../build/$out"
cd "$here/../../../../build/$out"
python3 "$here/client.py" "${2:-2025030317}" "$1"
