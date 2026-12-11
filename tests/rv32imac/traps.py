"""Check trap cause and faulting PC on the generated RV32IMAC core."""
import subprocess

from build_dir import out
# Start at 0x80000000 via the common simulation boot stub.
cases = [
    ("ecall", [0x00000073], 11, 0),
    ("ebreak", [0x00100073], 3, 0),
    ("compressed ebreak", [0x00009002], 3, 0),
    ("reserved compressed", [0], 2, 0),
    ("reserved RV32 shift", [0x02001013], 2, 0),
    ("misaligned load", [0x00202003], 4, 0),
    ("misaligned store", [0x00002123], 6, 0),
    ("read-only boot store", [0x00002023], 7, 0),
    ("unmapped load", [0x400002b7,0x0002a503], 5, 4),
    ("unmapped fetch", [0x400002b7,0x00028067], 1, 0x40000000 - 0x80000000),
    ("invalid LR rs2", [0x1010202f], 2, 0),
    ("misaligned LR", [0x00200293,0x1002a02f], 4, 4),
    ("misaligned SC", [0x00200293,0x1802a02f], 6, 4),
    ("csrrs mcycle rs1 nonzero", [0xc002a373], 2, 0),
    ("csrrc mcycle rs1 nonzero", [0xc002b373], 2, 0),
    ("csrrsi mcycle uimm nonzero", [0xc000e373], 2, 0),
    ("csrrci mcycle uimm nonzero", [0xc000f373], 2, 0),
    ("csrrw mcycle", [0xc0001373], 2, 0),
    ("csrrw mcycle rs1 nonzero", [0xc0029373], 2, 0),
    ("csrrwi mcycle", [0xc0005373], 2, 0),
    ("csrr mstatus", [0x30002373], 2, 0),
    ("csrr mcycle high unknown 0xB01", [0xb0102373], 2, 0),
    ("csrr minstret unknown 0xC01", [0xc0102373], 2, 0),
]
for name, words, cause, offset in cases:
    (out/"trap.hex").write_text("".join(f"{word:08x}\n" for word in words))
    run = subprocess.run([out/"cpu-sim","trap.hex",str(cause)],
                         cwd=out, capture_output=True,text=True,check=True)
    if f"at {0x80000000 + offset:08x}" not in run.stdout:
        raise SystemExit(f"{name}: {run.stdout}")
    print("PASS",name)
