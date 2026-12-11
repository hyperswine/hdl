"""Check the read-only Zicntr counters on the generated board model.

Builds the board netlist with tests/rv32imac/counters.S as the boot image and
runs the board CXXRTL simulation, which passes only when the program reports
0x5a. Run boards/tangnano20k/rv32imac/build.sh sim first for the selected clock.
It also builds counter_carry.cc against the core model and checks the carry
from the low half into the high half and the reset values.
"""
import os
import subprocess

from build_dir import out

here = os.path.dirname(os.path.abspath(__file__))
root = os.path.abspath(os.path.join(here, "..", ".."))
mhz = os.environ.get("CLOCK_MHZ") or "54"
board = {"27": "system27", "54": "system"}.get(mhz)
if board is None:
    raise SystemExit("CLOCK_MHZ must be 27 or 54")
if not (out / "core.il").exists():
    raise SystemExit(f"{out}/core.il is missing; run build.sh sim first")

fpr = os.environ.get("FPR", "fpr")
yosys = os.environ.get("YOSYS", "yosys")
work = out / "counters"
work.mkdir(exist_ok=True)
# Adjacent counter reads executed from SDRAM are 10 cycles apart at 27 MHz, 11 at 54 MHz.
cycles = {"27": "10", "54": "11"}[mhz]


def run(cmd, **kw):
    subprocess.run(cmd, check=True, cwd=work, **kw)


run(["riscv64-unknown-elf-as", "-march=rv32imac", "-mabi=ilp32", "--defsym", f"SDRAM_CYCLES={cycles}",
     os.path.join(here, "counters.S"), "-o", "counters.o"])
run(["riscv64-unknown-elf-ld", "-m", "elf32lriscv", "--no-relax", "-T", os.path.join(here, "counters.ld"),
     "-e", "_start", "counters.o", "-o", "counters.elf"])
run(["riscv64-unknown-elf-objcopy", "-O", "binary", "counters.elf", "boot.bin"])
image = (work / "boot.bin").read_bytes()
if len(image) > 8192:
    raise SystemExit("counter image exceeds BRAM")
image = image.ljust(8192, b"\0")
(work / "boot.hex").write_text("".join(f"{w:08x}\n" for w in
                                       (int.from_bytes(image[i:i + 4], "little") for i in range(0, 8192, 4))))
import shutil
shutil.copy(out / "core.il", work / "core.il")
with open(work / "board.il", "w") as f:
    subprocess.run([fpr, "run", os.path.join(root, "boards", "tangnano20k", "rv32imac", f"{board}.fpr")],
                   check=True, cwd=work, stdout=f)
run([yosys, "-Q", "-q", "-p", "read_rtlil core.il; read_rtlil board.il; hierarchy -check -top system; check -assert; write_cxxrtl system.cc"])
inc = subprocess.run([os.environ.get("YOSYS_CONFIG", "yosys-config"), "--datdir"],
                     check=True, capture_output=True, text=True).stdout.strip() + "/include/backends/cxxrtl/runtime"
run([os.environ.get("CXX", "c++"), "-O2", "-std=c++17", f"-DCLOCK_MHZ={mhz}", "-I", inc, "-I", ".",
     os.path.join(here, "board_sim.cc"), "-o", "counters-sim"])
result = subprocess.run(["./counters-sim"], cwd=work, capture_output=True, text=True)
print(result.stdout + result.stderr, end="")
if result.returncode or "PASS" not in result.stdout:
    raise SystemExit("counter check failed")
print(f"PASS counters {mhz} MHz")

# Carry into the high halves and reset, on the core model.
run([yosys, "-Q", "-q", "-p", "read_rtlil core.il; hierarchy -check -top rv32imac; check -assert; write_cxxrtl cpu.cc"])
run([os.environ.get("CXX", "c++"), "-O2", "-std=c++17", "-I", inc, "-I", ".",
     os.path.join(here, "counter_carry.cc"), "-o", "carry-sim"])
result = subprocess.run(["./carry-sim", "boot.hex"], cwd=work, capture_output=True, text=True)
print(result.stdout + result.stderr, end="")
if result.returncode or "PASS" not in result.stdout:
    raise SystemExit("counter carry check failed")
