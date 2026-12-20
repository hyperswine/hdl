#!/bin/sh
# Print the fprisc source tree that fprisc.lock names, creating and building it
# when it is missing. The tree is a detached worktree of FPRISC_REPO (default
# ../fprisc) at ${FPRISC_PIN_DIR:-../fprisc-pin-<first 8 hex digits>}.
# A tree at another commit, or with tracked changes, is refused, not repaired.
set -eu
root=$(cd "$(dirname "$0")/.." && pwd)
commit=$(sed -n 's/^commit = \([0-9a-f]\{40\}\)$/\1/p' "$root/fprisc.lock")
[ -n "$commit" ] || { echo "fprisc.lock: no 'commit = <40 hex digits>' line" >&2; exit 2; }
short=$(printf %.8s "$commit")
pin=${FPRISC_PIN_DIR:-"$root/../fprisc-pin-$short"}
if [ ! -d "$pin" ]; then
    repo=${FPRISC_REPO:-"$root/../fprisc"}
    [ -d "$repo/.git" ] || [ -f "$repo/.git" ] || {
        echo "fprisc-pin: no fprisc clone at $repo (set FPRISC_REPO)" >&2; exit 2; }
    git -C "$repo" cat-file -e "$commit^{commit}" 2>/dev/null || git -C "$repo" fetch -q origin
    git -C "$repo" worktree add -q --detach "$pin" "$commit" >&2
fi
pin=$(cd "$pin" && pwd)
head=$(git -C "$pin" rev-parse HEAD)
[ "$head" = "$commit" ] || {
    echo "fprisc-pin: $pin is at $head, fprisc.lock asks for $commit" >&2; exit 2; }
git -C "$pin" diff --quiet HEAD -- || {
    echo "fprisc-pin: $pin has tracked changes; firmware would not match the lock" >&2; exit 2; }
if [ ! -x "$pin/fpr" ]; then
    echo "fprisc-pin: building fpr at $short (several minutes the first time)" >&2
    make -C "$pin" fpr >&2
fi
echo "$pin"
