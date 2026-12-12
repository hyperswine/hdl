"""Check Spectre-32 in simulation: sim.py OUT, where OUT holds board-sim (build.sh sim)."""
from binascii import crc32
from pathlib import Path
import struct
import subprocess
import sys

here, out = Path(__file__).resolve().parent, Path(sys.argv[1]).resolve()
SLOT, CARD_BLOCKS = 143360, 143360 + 64
failures = 0


def check(name, want, *args, clocks=30000000):
    """Run the model until `want` is printed."""
    global failures
    run = subprocess.run([out / "board-sim", *args, "--until", want, "--clocks", str(clocks)], cwd=out, capture_output=True)
    text = run.stdout.decode(errors="replace")
    ok = run.returncode == 0
    failures += not ok
    print(("ok   " if ok else "FAIL ") + name + ("" if ok else f"\n{text}{run.stderr.decode()}"), flush=True)
    return run.stderr.decode()


def upload(image, spoil=False):
    head = struct.pack("<II", 0x31555253, len(image) // 4)
    return b"U" + head + struct.pack("<I", crc32(head)) + image + struct.pack("<I", crc32(image) ^ spoil)


def slot(image, spoil=False):
    card = bytearray(CARD_BLOCKS * 512)
    card[510:512] = b"\x55\xaa"
    card[SLOT * 512:SLOT * 512 + 12] = struct.pack("<III", 0x31544253, len(image), crc32(image) ^ spoil)
    card[(SLOT + 1) * 512:(SLOT + 1) * 512 + len(image)] = image
    return card


for name in ("selftest", "hello"):
    subprocess.run(["sh", here / "program.sh", name, out], check=True)
hello = (out / "hello.bin").read_bytes()
hello += bytes(-len(hello) % 4)
crc = f"{crc32(hello):08x}"


def file(name, data):
    (out / name).write_bytes(data)
    return str(name)


def sent(name, data):
    return "@" + file(name, data)


card = file("card.img", slot(hello))
state = check("self-test", "SELFTEST PASS\nDONE", "--image", "selftest.bin", "--card", card, "--s2",
              "--reply", "ECHO\n", "hello spectre 32.", "--reply", "BURST\n", "01234567890123456789", clocks=60000000)
for part in ("rgb 201040 after 24 bits", "64 nonzero last 12738040", "0 writes"):
    if part not in state:
        failures += 1
        print(f"FAIL outputs: no '{part}' in {state}")
check("identity", "cap=PMXQVHTUICGS id=", "--send", "I")
check("upload, readback and run", f"OK {crc}\n{crc}\nhello from 80000000\nDONE", "--s2", "--send", sent("up.raw", upload(hello) + b"CG"))
check("a spoilt upload is refused and cannot run", "ERR CRC\nERR NOIMG", "--s2", "--send", sent("bad.raw", upload(hello, True)), "--reply", "CRC\n", "G")
check("run with nothing loaded", "ERR NOIMG", "--send", "G")
check("Ctrl-C stops a program", "spinning\nSRID1 ", "--s2", "--send", sent("spin.raw", upload(hello) + b"G"), "--reply", "hello from 80000000\n", "s",
      "--reply", "spinning\n", "\x03I")
check("a trap with no handler returns to the ROM", "trap\nDONE", "--s2", "--send", sent("trap.raw", upload(hello) + b"G"), "--reply", "hello from 80000000\n", "t")
check("power-on boots the card", "hello from 80000000", "--card", card)
check("S2 skips the card", "SRID1 ", "--card", card, "--s2", "--send", "I")
check("S boots the card", "hello from 80000000", "--card", card, "--s2", "--send", "S")
check("a spoilt card image is not run", "ERR SD9", "--card", file("bad.img", slot(hello, True)), "--send", "S")
check("a card without an image", "ERR SD7", "--card", file("empty.img", bytes(CARD_BLOCKS * 512)), "--send", "S")
check("no card", "ERR SD1", "--send", "S")
print("FAILED" if failures else "all passed")
sys.exit(bool(failures))
