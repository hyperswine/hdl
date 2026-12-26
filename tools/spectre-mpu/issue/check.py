"""Small hand-counted traces for the issue estimator, including RVC."""
from pathlib import Path
from tempfile import TemporaryDirectory
import struct
import subprocess

def check(binary, words, pairs, waits=0):
    pc = 0x80000000
    rows = bytearray()
    for word in [*words, 0x13]:  # trailing PC resolves the last branch
        rows.extend(struct.pack("=III", pc, word, 0x80001000))
        pc += 4 if word & 3 == 3 else 2
    out = subprocess.check_output([binary], input=rows).decode().splitlines()
    modes = [dict(field.split("=") for field in row.split()) for row in out[1:]]
    assert [int(m["pairs"]) for m in modes] == [0, *pairs], out
    assert int(modes[1]["waits"]) == waits, out
    # These tiny traces have no redirects or long ops. Each cold line
    # costs eight cycles and each successful pair saves one issue cycle.
    fills = int(dict(t.split("=") for t in out[0].split())["fills"])
    for m in modes:
        cycles = len(words) - int(m["pairs"]) + int(m["waits"]) + 8 * fills
        assert int(m["cycles8"]) == cycles, out

with TemporaryDirectory() as root:
    binary = Path(root) / "replay"
    subprocess.run(["c++", "-std=c++17", Path(__file__).with_name("replay.cpp"),
                    "-o", binary], check=True)
    a, b, use, load = 0x00100093, 0x00200113, 0x00108113, 0x00012083
    check(binary, [a, b], (1, 1))
    check(binary, [a, use], (0, 0))
    check(binary, [a, a], (0, 0))
    check(binary, [load, b], (1, 1))  # older reads x2, younger replaces it
    check(binary, [load, use], (0, 0), 1)
    check(binary, [a, 0x00012303], (0, 1))
    check(binary, [0x4085, 0x0105], (1, 1))  # c.li x1,1 and c.addi x2,1
    check(binary, [0x4085, 0x0085], (0, 0))
    check(binary, [0x63, b], (0, 0))
    check(binary, [0x13, a], (1, 1))

    # Poll snapshots preserve the trace and include the first cold fill.
    import os
    rows = b"".join(struct.pack("=III", 0x80000000 + i*4, word, 0x80001000)
                    for i, word in enumerate([a, b, use, 0x13]))
    plain = subprocess.check_output([binary], input=rows).splitlines()
    marked = subprocess.check_output([binary], input=rows,
        env=dict(os.environ, IPC_POLL_PC="80000008")).splitlines()
    assert marked[0] == b"poll=0 n=2 10 9 9", marked
    assert marked[1:] == plain, marked
