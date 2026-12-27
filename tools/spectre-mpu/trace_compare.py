#!/usr/bin/env python3
"""Compare two retirement traces of the Spectre-MPU processor bench.

Intent: milestone 1 of docs/2026-12-26-SPECTRE-MPU-PIPELINE-PROPOSAL.md. A
new processor (the pipeline) is right when, on the same ROM, it retires the
same instructions with the same register writes, the same data accesses in
the same order and the same traps as the multicycle core. `mpu_tb` writes
the trace with +trace=FILE (tests/spectre-mpu/mpu_tb.v lists the line
kinds). Lines carry no times, so two processors of different speed compare
equal; what does depend on speed is hidden before comparing:

  * a CSR instruction that reads a counter (mcycle, minstret, the hpm
    counters, their high halves and user aliases): its value;
  * a read of the CLINT's mtime: its data;
  * anything computed from those and written to a register or to memory
    (a timer compare value is mtime plus a constant).

minstret is hidden too: it is exact, but a bench that also traces a core
with a different trap or WFI timing would count differently around them.
A program that branches on a hidden value, or uses one as an address, takes
a different path: the tool reports the first line that differs.

An interrupt is taken where it arrives, so its place in the trace depends
on speed unless the processor is asleep in WFI waiting for it. The tool
does not move interrupts: when the first difference is an interrupt trap on
one side, it says so. A pipeline bench has to raise each interrupt at the
retirement index this trace gives (`--interrupts` lists them).

    python3 tools/spectre-mpu/trace_compare.py reference.trace other.trace
    python3 tools/spectre-mpu/trace_compare.py --interrupts reference.trace

Exit 0 when equal, 1 when different, 2 on a malformed trace.
"""
import sys

MTIME = (0x0200BFF8, 0x0200BFFC)


def counter(csr):
    low = csr & 0x7F
    return (csr & 0xF00) in (0xB00, 0xC00) and low < 0x20


def sources(insn):
    """The registers an expanded instruction reads."""
    op, f3, rs1, rs2 = insn & 0x7F, (insn >> 12) & 7, (insn >> 15) & 31, (insn >> 20) & 31
    if op in (0x67, 0x03, 0x13):
        return [rs1]
    if op in (0x63, 0x23, 0x33, 0x2F):
        return [rs1, rs2]
    if op == 0x73 and f3 in (1, 2, 3):
        return [rs1]
    return []


def normal(path):
    """The trace's lines with speed-dependent values hidden.

    A value is speed-dependent when it is read from a counter or from mtime,
    or computed from one: registers and stored words carry that mark until
    something else is written to them. A branch or an address that depends
    on one is not followed: the traces then differ and the tool says where.
    """
    out, held = [], []
    marked, words = set(), set()
    for number, line in enumerate(open(path), 1):
        f = line.split()
        if not f:
            continue
        kind = f[0]
        try:
            if kind in 'LSF' and len(f) == {'L': 3, 'S': 4, 'F': 2}[kind]:
                int(f[1], 16)
                held.append((number, f))        # belongs to the instruction that retires or traps next
                continue
            if kind == 'T' and len(f) == 5:
                out += [(n, ' '.join(g)) for n, g in held]
                held = []
                out.append((number, ' '.join(f)))
                continue
            if kind != 'R' or len(f) != 6:
                raise ValueError
            insn, rd = int(f[3], 16), int(f[4], 16)
        except (ValueError, KeyError):
            print(f'{path}:{number}: not a trace line: {line.strip()}', file=sys.stderr)
            sys.exit(2)
        op = insn & 0x7F
        late = any(r and r in marked for r in sources(insn))
        if op == 0x73 and (insn >> 12) & 7 and counter(insn >> 20):
            late = True
        for n, g in held:
            address = int(g[1], 16) & ~3
            if g[0] == 'L':
                if address in MTIME or address in words:
                    g[2] = '*'
                    late = True
            elif g[0] == 'S':
                value_late = op in (0x23, 0x2F) and ((insn >> 20) & 31) in marked or (op == 0x2F and late)
                if value_late:
                    g[3] = '*'
                    words.add(address)
                else:
                    words.discard(address)
            out.append((n, ' '.join(g)))
        held = []
        if rd:
            if late:
                f[5] = '*'
                marked.add(rd)
            else:
                marked.discard(rd)
        out.append((number, ' '.join(f)))
    out += [(n, ' '.join(g)) for n, g in held]
    return out


def interrupts(path):
    retired = 0
    for _, line in normal(path):
        if line[0] == 'R':
            retired += 1
        elif line.startswith('T 1 '):
            print(f'after {retired} retired: {line}')


def main(argv):
    if len(argv) == 3 and argv[1] == '--interrupts':
        interrupts(argv[2])
        return 0
    if len(argv) != 3:
        print(__doc__, file=sys.stderr)
        return 2
    a, b = normal(argv[1]), normal(argv[2])
    hidden = sum(line.endswith('*') for _, line in a)
    for index, ((na, la), (nb, lb)) in enumerate(zip(a, b)):
        if la != lb:
            retired = sum(1 for _, l in a[:index] if l[0] == 'R')
            print(f'DIFFERENT after {retired} retired instructions')
            print(f'  {argv[1]}:{na}: {la}')
            print(f'  {argv[2]}:{nb}: {lb}')
            if la.startswith('T 1 ') != lb.startswith('T 1 '):
                print('  one side takes an interrupt here: its arrival depends on speed')
            for _, l in a[max(0, index - 3):index]:
                print(f'  before: {l}')
            return 1
    if len(a) != len(b):
        short = argv[1] if len(a) < len(b) else argv[2]
        print(f'DIFFERENT: {short} ends first, after {min(len(a), len(b))} equal lines')
        return 1
    kinds = {k: sum(1 for _, l in a if l[0] == k) for k in 'RLSFT'}
    print(f"EQUAL: {kinds['R']} retired, {kinds['L']} reads, {kinds['S']} writes, {kinds['F']} faults, "
          f"{kinds['T']} traps; {hidden} speed-dependent values hidden")
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
