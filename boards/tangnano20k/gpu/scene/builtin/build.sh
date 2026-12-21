#!/bin/sh
set -eu
here=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
root=$(cd "$here/../../../../.." && pwd)
export FPR_HOME=${FPR_HOME:-$(sh "$root/tools/fprisc-pin.sh")}
cross=${CROSS:-riscv64-unknown-elf-}
case "$1" in
    boot) script=$here/../link.ld; flags="-DBOOT -Wl,--defsym=ORIGIN_ADDR=0,--defsym=LIMIT=4096" ;;
    scene) script=$here/scene.ld; flags= ;;
    *) exit 2 ;;
esac
source_file=$here/$1.fpr
if [ "$1" = scene ] && [ "${2:-}" = spectre-mpu ]; then
    # Resolve the monitor's relative gpu_map import against the MPU map.
    cp "$source_file" mpu_scene.fpr
    cp "$here/../../../spectre-mpu/gpu_map.fpr" gpu_map.fpr
    source_file=$PWD/mpu_scene.fpr
fi
"$FPR_HOME/fpr" compile --system=bare-metal --profile=builtin --target=rv32 "$source_file" "$1.s" >"$1.log" 2>&1 || { cat "$1.log" >&2; exit 1; }
input="$1.s"
if [ "$1" = scene ]; then
    # Assign sections only. Keep the compiler's actual RV32 instructions.
    awk '/^# fn / {
        if ($3 ~ /^(camera|rotation|tiles|settle|finish|waitSetup|waitPage|gpu|engine|video|put|ticks|checksum|table|byte|words|waitSpi|spiReg|local|ram|tx|rx|receive|uart|runLength|pixels)$/)
            print ".section .hot,\"ax\""
        else print ".text"
    } {print}' scene.s >placed.s
    input=placed.s
fi
"${cross}gcc" -march=rv32im -mabi=ilp32 -nostdlib -Wl,--gc-sections \
    -T "$script" $flags "$here/rv32.S" "$input" -o "$1.elf"
"${cross}objcopy" -O binary -j .text -j .hot "$1.elf" "$1.bin"
wc -c "$1.bin"
if [ "$1" = scene ] && [ "$(wc -c < scene.bin)" -le 12288 ]; then
    echo "image too small for the SDRAM boot path" >&2
    exit 1
fi
