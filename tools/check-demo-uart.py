"""Compare a captured or live 115200-baud stream with independent software results."""
import argparse
import os
from pathlib import Path
import select
import termios
import time
import tty


def frame(index, value):
    return bytes([0xa5, index]) + (value % (1 << 40)).to_bytes(5, "little")


def reference(example):
    if example == "uart_hello_tn20k":
        return b"Hello from FP-RISC HDL!\r\n"
    if example == "rv32_tn20k":
        return b"RV32I x1=0x37\r\n"
    if example == "ram_checksum":
        total = 0
        for i in range(512):
            lanes = 0xff00ff00 if i % 2 else 0x00ff00ff
            total += (0x12345678 + i) ^ (0xa5a55a5a & lanes)
        return frame(ord("R"), total & 0xffffffff)
    samples = [32767, -32768, -1, 0, 1, -16384, 16384, -32768, 32767] + [0] * 7
    taps = [-32768, 32767, -3, 17]
    return b"".join(frame(i, sum(tap * samples[i-j] for j, tap in enumerate(taps) if i >= j))
                    for i in range(len(samples)))


def capture(port, expected):
    fd = os.open(port, os.O_RDWR | os.O_NOCTTY | os.O_NONBLOCK)
    old = termios.tcgetattr(fd)
    try:
        tty.setraw(fd)
        attrs = termios.tcgetattr(fd)
        attrs[4] = attrs[5] = termios.B115200
        termios.tcsetattr(fd, termios.TCSANOW, attrs)
        termios.tcflush(fd, termios.TCIFLUSH)
        data = bytearray()
        deadline = time.monotonic() + 8
        while time.monotonic() < deadline:
            if select.select([fd], [], [], 0.2)[0]:
                data.extend(os.read(fd, 4096))
                if expected in data:
                    break
        return data
    finally:
        termios.tcsetattr(fd, termios.TCSANOW, old)
        os.close(fd)


parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("example", choices=["ram_checksum", "fir", "uart_hello_tn20k", "rv32_tn20k"])
group = parser.add_mutually_exclusive_group(required=True)
group.add_argument("--file", type=Path)
group.add_argument("--port")
args = parser.parse_args()
expected = reference(args.example) * 3
data = args.file.read_bytes() if args.file else capture(args.port, expected)
if expected not in data:
    raise SystemExit(f"{args.example}: expected {expected[:21].hex(' ')}, captured tail {data[-64:].hex(' ')}")
print(f"PASS {args.example}: three consecutive reference sequences ({len(expected)} bytes)")
