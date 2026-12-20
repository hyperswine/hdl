#!/bin/sh
# Request a single view from an already running board. Never writes the card.
set -eu
case "${1:-}" in
  [0-7]) ;;
  *) echo "Usage: sh view.sh VIEW [DEBUGGER_SERIAL]" >&2; exit 2 ;;
esac
here=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
mkdir -p "$here/../../../../build/gpu-scene"
cd "$here/../../../../build/gpu-scene"
python3 "$here/client.py" "${2:-2025030317}" "$1"
