"""Run upstream riscv-tests assembly programs on the generated Icarus CPU model."""
import argparse
from pathlib import Path
import struct
import subprocess

here = Path(__file__).resolve().parent
out = here.parents[1] / "build/imac"
parser = argparse.ArgumentParser()
parser.add_argument("checkout", type=Path, help="riscv-software-src/riscv-tests checkout")
suite = parser.parse_args().checkout.resolve() / "isa"
tests = sorted(path for group in ("rv32ui", "rv32um", "rv32ua", "rv32uc")
               for path in (suite / group).glob("*.S") if path.stem != "fence_i")
if not all(any(t.parent.name == group for t in tests) for group in ("rv32ui","rv32um","rv32ua","rv32uc")):
    raise SystemExit("incomplete riscv-tests checkout")
work = out / "upstream"
work.mkdir(exist_ok=True)
# Keep text and writable data in the core's single SDRAM region.
link = work / "test.ld"
link.write_text("ENTRY(_start)\nSECTIONS { . = 0x80000000; .text : { *(.text.init) *(.text*) } "
                ".data : { *(.data*) *(.sdata*) } .bss : { *(.bss*) } }\n")
for src in tests:
    elf = work / f"{src.parent.name}-{src.stem}.elf"
    subprocess.run(["riscv64-unknown-elf-gcc", "-march=rv32imac", "-mabi=ilp32", "-nostdlib",
                    "-nostartfiles", "-Wl,--no-relax", "-T", link, "-I", here,
                    "-I", suite / "macros/scalar", src, "-o", elf], check=True)
    subprocess.run(["riscv64-unknown-elf-objcopy","-O","binary",elf,work/"test.bin"],check=True)
    image = (work/"test.bin").read_bytes()
    words = struct.iter_unpack("<I", image + bytes(-len(image) % 4))
    (work/"test.hex").write_text("".join(f"{v:08x}\n" for v, in words))
    cmd = ["vvp", out/"sim.vvp", "+image=upstream/test.hex"]
    # This execution environment traps the first misaligned halfword load.
    if src.stem == "ma_data":
        cmd.append("+cause=4")
    run = subprocess.run(cmd, cwd=out, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    if run.returncode or "PASS" not in run.stdout:
        raise SystemExit(f"{src}: {run.stdout}")
    print(f"PASS {src.parent.name}/{src.stem}", flush=True)
print(f"{len(tests)} programs passed")
