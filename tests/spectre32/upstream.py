"""Run riscv-tests, with its own physical-memory environment, on the Spectre-32 model.

    upstream.py CHECKOUT OUT      OUT holds board-sim and boot.bin

The programs run from SDRAM after the boot ROM starts them, so they also check that
the ROM hands over a clean machine. Skipped, and why:
  rv32ui/ma_data      misaligned accesses trap here; they are not split
  rv32mi/pmpaddr      there is no physical memory protection
  rv32mi/breakpoint   passes only by finding no triggers; there are none
"""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import subprocess
import sys

root, out = (Path(a).resolve() for a in sys.argv[1:3])
isa, env = root / "isa", root / "env/p"
work = out / "upstream"
work.mkdir(exist_ok=True)
skip = {"rv32ui/ma_data", "rv32mi/breakpoint", "rv32mi/pmpaddr"}
tests = [p for g in ("rv32ui", "rv32um", "rv32ua", "rv32uc", "rv32mi") for p in sorted((isa / g).glob("*.S"))
         if f"{g}/{p.stem}" not in skip]


def run(src):
    name = f"{src.parent.name}-{src.stem}"
    elf, image = work / f"{name}.elf", work / f"{name}.bin"
    subprocess.run(["riscv64-unknown-elf-gcc", "-march=rv32imac_zicsr_zifencei", "-mabi=ilp32", "-static",
                    "-mcmodel=medany", "-nostdlib", "-nostartfiles", "-Wl,--no-warn-rwx-segments", "-T", env / "link.ld",
                    "-I", env, "-I", isa / "macros/scalar", src, "-o", elf], check=True)
    subprocess.run(["riscv64-unknown-elf-objcopy", "-O", "binary", elf, image], check=True)
    symbols = subprocess.run(["riscv64-unknown-elf-nm", elf], check=True, capture_output=True, text=True).stdout
    tohost = next(l.split()[0] for l in symbols.splitlines() if l.endswith(" tohost"))
    got = subprocess.run([out / "board-sim", "--image", image, "--s2", "--tohost", tohost, "--clocks", "12000000"],
                         cwd=out, capture_output=True, text=True)
    return f"{src.parent.name}/{src.stem}", got.returncode == 0 and "clock limit" not in got.stderr, got.stdout + got.stderr


with ThreadPoolExecutor(6) as pool:
    results = list(pool.map(run, tests))
bad = [r for r in results if not r[1]]
for name, _, text in bad:
    print(f"FAIL {name}: {text.strip()}")
print(f"{len(results) - len(bad)} of {len(results)} programs passed")
sys.exit(bool(bad) or not tests)
