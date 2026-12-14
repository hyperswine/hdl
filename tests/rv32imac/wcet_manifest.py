"""Check the WCET timing manifest against mcycle on the generated board model.

Emits the manifest for the selected clock with boards/tangnano20k/rv32imac/
timing27.fpr or timing54.fpr and requires it to equal the committed copy in
boards/tangnano20k/rv32imac/wcet/. It then generates a boot program that times
instructions between two csrr mcycle reads, from BRAM and from SDRAM, for
every instruction class, form (16-bit, 32-bit at pc % 4 == 0 and at
pc % 4 == 2) and data region the manifest lists, plus three long loops, and
runs it on the CXXRTL board model: core, fabric, SDRAM controller and the
SDRAM device model. Each measurement repeats four times. Without SDRAM in the
window every repeat must equal the manifest; with SDRAM the fastest repeat must
equal it and none may exceed it by more than one refresh stall. Each loop must
lie between the stall-free sum and the manifest's refresh-aware bound, and the
loop without SDRAM must equal the sum exactly.
Run boards/tangnano20k/rv32imac/build.sh sim first for the selected clock.
"""
import json
import os
import subprocess

from build_dir import out

here = os.path.dirname(os.path.abspath(__file__))
root = os.path.abspath(os.path.join(here, "..", ".."))
boards = os.path.join(root, "boards", "tangnano20k", "rv32imac")
mhz = os.environ.get("CLOCK_MHZ") or "54"
board = {"27": "system27", "54": "system"}.get(mhz)
if board is None:
    raise SystemExit("CLOCK_MHZ must be 27 or 54")
if not (out / "core.il").exists():
    raise SystemExit(f"{out}/core.il is missing; run build.sh sim first")
fpr = os.environ.get("FPR", "fpr")
yosys = os.environ.get("YOSYS", "yosys")
work = out / "wcet"
work.mkdir(exist_ok=True)


def run(cmd, **kw):
    return subprocess.run(cmd, check=True, cwd=work, **kw)


# ---- The manifest ------------------------------------------------------------

text = run([fpr, "run", os.path.join(boards, f"timing{mhz}.fpr")], capture_output=True, text=True).stdout
(work / "wcet.json").write_text(text)
committed = os.path.join(boards, "wcet", f"rv32imac-{mhz}mhz.json")
with open(committed) as f:
    if f.read() != text:
        raise SystemExit(f"{committed} is stale; regenerate it with: fpr sol project.sol manifest")
print(f"PASS manifest matches {os.path.relpath(committed, root)}")
manifest = json.loads(text)
assert manifest["schema_version"] == 1
classes = {c["name"]: c for c in manifest["instruction_classes"]}
fetches = manifest["cycle_model"]["fetch_transactions"]
refresh = manifest["dynamic_stalls"]["sdram_refresh"]
interval, stall = refresh["interval_cycles"], refresh["max_stall_cycles"]


def cycles(cls, code, data, form):
    for row in classes[cls]["cycles"]:
        if row["code"] == code and row["data"] == data and row[form] is not None:
            return row[form]
    raise SystemExit(f"manifest has no {cls} cycles for code {code}, data {data}, {form}")


def data_transactions(cls):
    return classes[cls]["data_reads"] + classes[cls]["data_writes"]


def window_bound(static, sdram_transactions):
    """Least T with T = C + min(n, ceil((T + stall - 1) / interval)) * stall."""
    bound = static
    while True:
        refreshes = -(-(bound + stall - 1) // interval)
        following = static + min(sdram_transactions, refreshes) * stall
        if following == bound:
            return bound
        bound = following


# ---- The program -------------------------------------------------------------

DATA = {"bram": 0x1FFC, "status": 0x10000000, "gpio_out": 0x10000004, "gpio_in": 0x10000008, "sdram": 0x80400000}
RESULTS, DONE, REPS = 0x80700000, 0x807FF000, 4
T0, T1, T4 = 5, 6, 29


def csrr(rd, csr, funct3=2):
    return f".word {(csr << 20) | (funct3 << 12) | (rd << 7) | 0x73:#010x}"


# (class, mnemonic, assembly, extra) for 32-bit and 16-bit instructions. {t} is
# the label of the closing mcycle read. a2 = 7 and a3 = 3 unless a case says otherwise;
# a1 = a5 = 0, so stores and AMOs leave the status register at zero.
WIDE = [
    ("integer", "add", "add t4, a2, a3"), ("integer", "sub", "sub t4, a2, a3"),
    ("integer", "sltu", "sltu t4, a2, a3"), ("integer", "sra", "sra t4, a2, a3"),
    ("integer", "addi", "addi t4, a2, -5"), ("integer", "srai", "srai t4, a2, 3"),
    ("integer", "lui", "lui t4, 0x12345"), ("integer", "auipc", "auipc t4, 1"), ("integer", "fence", "fence"),
    ("multiply", "mul", "mul t4, a2, a3"), ("multiply", "mulh", "mulh t4, a2, a3"),
    ("multiply", "mulhsu", "mulhsu t4, a2, a3"), ("multiply", "mulhu", "mulhu t4, a2, a3"),
    ("counter_read", "csrrs", csrr(T4, 0xB00, 2)), ("counter_read", "csrrc", csrr(T4, 0xC02, 3)),
    ("counter_read", "csrrsi", csrr(T4, 0xC80, 6)), ("counter_read", "csrrci", csrr(T4, 0xB82, 7)),
    ("branch", "beq", "beq a2, a2, {t}"), ("branch", "bne", "bne a2, a2, {t}"),
    ("branch", "blt", "blt a3, a2, {t}"), ("branch", "bgeu", "bgeu a3, a2, {t}"),
    ("jump", "jal", "jal zero, {t}"), ("jump", "jalr", "jalr zero, 0(t3)"),
    ("divide", "div", "div t4, a2, a3"), ("divide", "divu", "divu t4, a2, a3"),
    ("divide", "rem", "rem t4, a2, a3"), ("divide", "remu", "remu t4, a2, a3"),
    ("load", "lw", "lw t4, 0(a0)"), ("load", "lh", "lh t4, 0(a0)"), ("load", "lbu", "lbu t4, 0(a0)"),
    ("store", "sw", "sw a1, 0(a0)"), ("store", "sb", "sb a1, 0(a0)"),
    ("load_reserved", "lr.w", "lr.w t4, (a0)"),
    ("store_conditional", "sc.w", "sc.w t4, a1, (a0)", {"pre": ["lr.w t5, (a0)"]}),
    ("store_conditional_failed", "sc.w", "sc.w t4, a1, (a0)", {"pre": ["sc.w t5, a1, (a0)"]}),
] + [("amo", f"amo{op}.w", f"amo{op}.w t4, a1, (a0)")
     for op in ("swap", "add", "xor", "and", "or", "min", "max", "minu", "maxu")]
NARROW = [
    ("integer", "c.add", "c.add a2, a3"), ("integer", "c.li", "c.li a2, 5"), ("integer", "c.addi", "c.addi a2, 1"),
    ("integer", "c.lui", "c.lui a2, 1"), ("integer", "c.mv", "c.mv a2, a3"), ("integer", "c.sub", "c.sub a2, a3"),
    ("integer", "c.srli", "c.srli a2, 1"), ("integer", "c.nop", "c.nop"),
    ("branch", "c.beqz", "c.beqz a5, {t}"), ("branch", "c.bnez", "c.bnez a5, {t}"),
    ("jump", "c.j", "c.j {t}"), ("jump", "c.jal", "c.jal {t}"), ("jump", "c.jr", "c.jr t3"), ("jump", "c.jalr", "c.jalr t3"),
    ("load", "c.lw", "c.lw a4, 0(a0)"), ("load", "c.lwsp", "c.lwsp t4, 0(sp)"),
    ("store", "c.sw", "c.sw a1, 0(a0)"), ("store", "c.swsp", "c.swsp a1, 0(sp)"),
]
# Division takes the same time for every operand: overflow, division by zero, signs.
DIVIDE_OPERANDS = [(7, 3), (0x80000000, 0xFFFFFFFF), (12345, 0), (0xFFFFFFF9, 2), (0xFFFFFFFF, 0x80000000)]


class Section:
    def __init__(self, name, base):
        self.name, self.base, self.offset = name, base, 0
        self.lines = [f'.section .{name},"ax"', ".option norvc"]

    @property
    def pc(self):
        return self.base + self.offset

    def wide(self, line):
        self.lines.append(f"    {line}")
        self.offset += 4

    def narrow(self, line):
        self.lines += [".option rvc", f"    {line}", ".option norvc"]
        self.offset += 2

    def label(self, name):
        self.lines.append(f"{name}:")

    def li(self, reg, value):
        value &= 0xFFFFFFFF
        low = value & 0xFFF
        low -= 0x1000 if low >= 0x800 else 0
        self.wide(f"lui {reg}, {((value - low) >> 12) & 0xFFFFF:#x}")
        self.wide(f"addi {reg}, {reg}, {low}")

    def align(self, rest):
        if self.offset % 4 != rest:
            self.narrow("c.nop")


def form_at(size, pc):
    return "compressed" if size == 2 else "aligned_32" if pc % 4 == 0 else "unaligned_32"


cases, loops, places = [], [], {}
slots = [0]  # results are stored in execution order


def next_slot():
    slots[0] += 1
    return slots[0] - 1


def measure(sec, code, cls, mnemonic, asm, size, offset, data, operands=(7, 3), pre=()):
    """Time one instruction (or none, when asm is None) REPS times."""
    n = len(cases)
    label = f"case{n}"
    sec.li("a0", DATA[data or "sdram"])
    sec.li("sp", DATA[data or "sdram"])
    sec.li("a2", operands[0])
    sec.li("a3", operands[1])
    sec.wide("addi a1, zero, 0")
    sec.wide("addi a5, zero, 0")
    sec.wide(f"lui t3, %hi({label}t)")
    sec.wide(f"addi t3, t3, %lo({label}t)")
    sec.wide(f"addi s1, zero, {REPS}")
    sec.align(offset)
    sec.label(label)
    for line in pre:
        sec.wide(line)
    sec.wide(csrr(T0, 0xB00))
    places[f"{label}x"] = sec.pc
    sec.label(f"{label}x")
    expected = 0
    if asm is not None:
        form = form_at(size, sec.pc)
        expected += cycles(cls, code, data, form)
        (sec.wide if size == 4 else sec.narrow)(asm.format(t=f"{label}t"))
    else:
        form = "none"
    closing = cycles("counter_read", code, None, form_at(4, sec.pc))
    expected += closing
    sec.label(f"{label}t")
    sec.wide(csrr(T1, 0xB00))
    for line in ("sub t2, t1, t0", "sw t2, 0(s0)", "addi s0, s0, 4", "addi s1, s1, -1", f"bne s1, zero, {label}"):
        sec.wide(line)
    cases.append({"slot": [next_slot() for _ in range(REPS)], "code": code, "cls": cls, "mnemonic": mnemonic,
                  "form": form, "data": data, "operands": operands, "expected": expected, "closing": closing,
                  "sdram": code == "sdram" or data == "sdram"})


def measure_all(sec, code, everything):
    for offset in (0, 2):
        measure(sec, code, "counter_read", "(none)", None, 4, offset, None)
    seen = set()
    for size, table in ((4, WIDE), (2, NARROW)):
        for entry in table:
            cls, mnemonic, asm = entry[:3]
            extra = entry[3] if len(entry) > 3 else {}
            members = classes[cls]["mnemonics" if size == 4 else "compressed_mnemonics"]
            if mnemonic not in members:
                raise SystemExit(f"manifest class {cls} does not list {mnemonic}")
            if not everything and (cls, size) in seen:
                continue
            seen.add((cls, size))
            for data in classes[cls]["data_regions"] or [None]:
                for offset in (0, 2):
                    measure(sec, code, cls, mnemonic, asm, size, offset, data, pre=extra.get("pre", ()))
            if cls == "divide" and (everything or mnemonic == "div"):
                for operands in DIVIDE_OPERANDS[1:]:
                    measure(sec, code, cls, mnemonic, asm, size, 0, None, operands)


def loop(sec, code, name, count, body):
    """Time count iterations of body (class, assembly, data region, size) and the closing read.
    a0 points into SDRAM, a1 at BRAM address 0 and a5 at the status register."""
    label = f"loop{len(loops)}"
    sec.li("a0", DATA["sdram"])
    sec.li("a5", DATA["status"])
    sec.li("a2", 7)
    sec.li("a3", 3)
    sec.wide("addi a1, zero, 0")
    sec.wide(f"addi s1, zero, {count}")
    sec.wide(csrr(T0, 0xB00))
    sec.label(label)
    static = transfers = 0
    for cls, asm, data, size in body + [("integer", "addi s1, s1, -1", None, 4), ("branch", f"bne s1, zero, {label}", None, 4)]:
        form = form_at(size, sec.pc)
        static += cycles(cls, code, data, form) * count
        transfers += ((fetches[form] if code == "sdram" else 0) + (data_transactions(cls) if data == "sdram" else 0)) * count
        (sec.wide if size == 4 else sec.narrow)(asm)
    closing = form_at(4, sec.pc)
    static += cycles("counter_read", code, None, closing)
    transfers += fetches[closing] if code == "sdram" else 0
    sec.wide(csrr(T1, 0xB00))
    sec.wide("sub t2, t1, t0")
    sec.wide("sw t2, 0(s0)")
    sec.wide("addi s0, s0, 4")
    loops.append({"name": name, "slot": next_slot(), "static": static,
                  "transfers": transfers, "bound": window_bound(static, transfers) if transfers else static})


# Emitted in execution order: BRAM cases and loops, then SDRAM cases and loop.
boot = Section("boot", 0)
boot.label("_start")
boot.li("s0", RESULTS)
boot.wide("lw t4, 0(s0)")  # waits until the SDRAM controller has initialised
measure_all(boot, "bram", everything=False)
loop(boot, "bram", "BRAM code, BRAM and status data", 300,
     [("load", "lw t4, 0(a1)", "bram", 4), ("integer", "c.addi a2, 1", None, 2),
      ("load", "lw t5, 0(a5)", "status", 4), ("multiply", "mul t6, a2, a3", None, 4),
      ("store", "sw zero, 0(a5)", "status", 4), ("divide", "div t6, a2, a3", None, 4),
      ("integer", "c.mv a4, a2", None, 2)])
loop(boot, "bram", "BRAM code, SDRAM data", 1500,
     [("load", "lw t4, 0(a0)", "sdram", 4), ("integer", "add t5, t5, t4", None, 4),
      ("store", "sw t5, 4(a0)", "sdram", 4), ("integer", "c.addi a2, 1", None, 2),
      ("amo", "amoadd.w t6, a3, (a0)", "sdram", 4)])
boot.li("t0", 0x80000000)
boot.wide("jalr zero, 0(t0)")
ram = Section("ram", 0x80000000)
measure_all(ram, "sdram", everything=True)
loop(ram, "sdram", "SDRAM code and data", 1200,
     [("load", "lw t4, 0(a0)", "sdram", 4), ("integer", "c.add a2, a3", None, 2),
      ("store", "sw a2, 4(a0)", "sdram", 4), ("multiply", "mul t5, a2, a3", None, 4),
      ("amo", "amoadd.w t6, a3, (a0)", "sdram", 4),
      ("divide", "div t5, a2, a3", None, 4), ("load", "c.lw a4, 8(a0)", "sdram", 2)])
ram.li("t0", DONE)
ram.li("t1", 0x600DCAFE)
ram.wide("sw t1, 0(t0)")
ram.label("finished")
ram.wide("jal zero, finished")
results = slots[0]

source = "\n".join([".option norelax", ".globl _start"] + boot.lines + ram.lines) + "\n"
(work / "wcet.S").write_text(source)
(work / "wcet.ld").write_text("SECTIONS {\n .boot 0 : { *(.boot) }\n .ram 0x80000000 : { *(.ram) }\n}\n")
run(["riscv64-unknown-elf-as", "-march=rv32imac", "-mabi=ilp32", "wcet.S", "-o", "wcet.o"])
run(["riscv64-unknown-elf-ld", "-m", "elf32lriscv", "--no-relax", "-T", "wcet.ld", "-e", "_start", "wcet.o", "-o", "wcet.elf"])
symbols = {}
for line in run(["riscv64-unknown-elf-nm", "wcet.elf"], capture_output=True, text=True).stdout.splitlines():
    value, _, name = line.split()
    symbols[name] = int(value, 16)
for name, pc in places.items():
    if symbols.get(name) != pc:
        raise SystemExit(f"{name} assembled at {symbols.get(name)}, expected {pc:#x}")
run(["riscv64-unknown-elf-objcopy", "-O", "binary", "-j", ".boot", "wcet.elf", "boot.bin"])
run(["riscv64-unknown-elf-objcopy", "-O", "binary", "-j", ".ram", "wcet.elf", "ram.bin"])
if (work / "boot.bin").stat().st_size > 8192:
    raise SystemExit("the BRAM part of the timing program exceeds 8 KiB")

# ---- Simulate --------------------------------------------------------------

with open(work / "board.il", "w") as f:
    run([fpr, "run", os.path.join(boards, f"{board}.fpr")], stdout=f)
run([yosys, "-Q", "-q", "-p", f"read_rtlil {out / 'core.il'}; read_rtlil board.il; hierarchy -check -top system; check -assert; write_cxxrtl system.cc"])
inc = subprocess.run([os.environ.get("YOSYS_CONFIG", "yosys-config"), "--datdir"],
                     check=True, capture_output=True, text=True).stdout.strip() + "/include/backends/cxxrtl/runtime"
run([os.environ.get("CXX", "c++"), "-O2", "-std=c++17", f"-DCLOCK_MHZ={mhz}", "-I", inc, "-I", ".",
     os.path.join(here, "wcet_sim.cc"), "-o", "wcet-sim"])
sim = run(["./wcet-sim", "ram.bin", hex(RESULTS), str(results), hex(DONE)], capture_output=True, text=True).stdout
values = {}
for line in sim.splitlines():
    words = line.split()
    if words[0] == "result":
        values[int(words[1])] = int(words[2])
    else:
        print(line)

# ---- Compare ---------------------------------------------------------------

failures = []
report = []
stalled = 0
for i, case in enumerate(cases):
    got = [values[slot] for slot in case["slot"]]
    want = case["expected"]
    if case["sdram"]:
        ok = min(got) == want and max(got) <= want + stall
        stalled += sum(g != want for g in got)
    else:
        ok = all(g == want for g in got)
    where = f"{case['code']:5} {case['data'] or '-':6}"
    operands = "" if case["operands"] == (7, 3) else f" operands {case['operands'][0]:#x},{case['operands'][1]:#x}"
    line = f"{'PASS' if ok else 'FAIL'} {where} {case['cls']:24} {case['mnemonic']:10} {case['form']:12} " \
           f"window predicted {want:3} measured {','.join(map(str, got))} " \
           f"(instruction {want - case['closing']} + closing read {case['closing']}){operands}"
    report.append(line)
    if not ok:
        failures.append(line)
(work / "wcet-results.txt").write_text("\n".join(report) + "\n")
print(f"{len(cases) - len(failures)}/{len(cases)} measurements match the manifest "
      f"({len(cases) * REPS} timed windows; {stalled} SDRAM windows saw a refresh stall); details in {work / 'wcet-results.txt'}")
for item in loops:
    got = values[item["slot"]]
    exact = item["transfers"] == 0
    ok = got == item["static"] if exact else item["static"] <= got <= item["bound"]
    line = (f"{'PASS' if ok else 'FAIL'} loop {item['name']}: measured {got}, stall-free {item['static']}, "
            f"bound {item['bound']} ({item['transfers']} SDRAM transactions; refresh stall {got - item['static']} "
            f"of at most {item['bound'] - item['static']})")
    print(line)
    if not ok:
        failures.append(line)
for line in failures:
    print(line)
if failures:
    raise SystemExit(f"{len(failures)} WCET manifest checks failed")
print(f"PASS wcet manifest {mhz} MHz")
