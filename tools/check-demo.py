"""Check the logical LED pattern from an accelerated VCD or the board's USB UART."""
import argparse
import itertools
import os
from pathlib import Path
import select
import termios
import time
import tty


def hardware_samples(port):
    fd = os.open(port, os.O_RDWR | os.O_NOCTTY | os.O_NONBLOCK)
    original = termios.tcgetattr(fd)
    try:
        tty.setraw(fd)
        attrs = termios.tcgetattr(fd)
        attrs[4] = attrs[5] = termios.B115200
        termios.tcsetattr(fd, termios.TCSANOW, attrs)
        # Discard startup bytes still held in the bridge after a host-side flush.
        start = time.monotonic()
        while time.monotonic() - start < 12:
            if select.select([fd], [], [], 0.2)[0]:
                block = os.read(fd, 4096)
                if time.monotonic() - start > .5:
                    yield from (x - 64 for x in block if 64 <= x < 128)
    finally:
        termios.tcsetattr(fd, termios.TCSANOW, original)
        os.close(fd)


def simulation_samples(trace):
    led = None
    for line in trace.read_text().splitlines():
        fields = line.split()
        if line.startswith("$var") and fields[4] == "led":
            led = fields[3]
        if line.startswith("b") and fields[1] == led and "x" not in fields[0]:
            yield int(fields[0][1:], 2) ^ 63


def alu(a):
    r = [a + 3, a - 3, a & 3, a | 3, a ^ 3, a << 3, a >> 3, int(a < 3)][a % 8] & 255
    return ((r >> 7) << 5) | ((r == 0) << 4) | (r & 15)


def sequence(name):
    if name in ("counter", "blinky_tn20k"):
        return list(range(64))
    if name == "gray_tn20k":
        return [n ^ (n >> 1) for n in range(64)]
    if name == "bcd_hours_tn20k":
        return [(n // 10) * 16 + n % 10 for n in range(24)]
    if name in ("johnson_tn20k", "lfsr_tn20k", "rule30_tn20k"):
        q, result = 0, []
        while q not in result:
            result.append(q)
            if name == "johnson_tn20k":
                q = (q * 2 + (1 ^ (q >> 5))) & 63
            elif name == "lfsr_tn20k":
                q = (q * 2 + (1 ^ ((q >> 5 ^ q >> 4) & 1))) & 63
            else:
                left, right = ((q << 1) | q >> 5) & 63, (q >> 1) | ((q & 1) << 5)
                q = (left ^ (q | right)) if q else 1
        return result[result.index(q):]
    if name == "trafficlight":
        return [1, 2, 4]
    if name == "shiftreg":
        return [3, 6, 12, 9]
    if name == "fulladder":
        return [(a << 3) | a.bit_count() for a in range(8)]
    if name == "rippleadder":
        return [(a & 15) + (a >> 4) for a in range(256)]
    if name == "alu":
        return [alu(a) for a in range(256)]
    if name == "uart":
        # Idle, start, eight LSB-first data bits (0x55), then stop with busy set.
        return [1, 2] + [3, 2] * 4 + [3]
    raise ValueError(name)


parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("example")
parser.add_argument("trace", nargs="?", type=Path)
parser.add_argument("--port")
args = parser.parse_args()
if bool(args.port) == bool(args.trace):
    parser.error("specify a VCD trace or --port")
samples = hardware_samples(args.port) if args.port else simulation_samples(args.trace)
changes = []
if args.example not in ("rv32cpu", "pwm"):
    cycle = [v for v, _ in itertools.groupby(sequence(args.example) * 2)]
    length = 65 if args.trace and args.example == "counter" else 8
    if args.example == "uart":
        length = 12
    windows = {tuple((cycle * length)[i:i+length]) for i in range(len(cycle))}
for value in samples:
    if changes and value == changes[-1]:
        continue
    changes.append(value)
    if args.example == "rv32cpu":
        passed = value == 15
    elif args.example == "pwm":
        levels = set(changes)
        passed = any(2*d in levels and 2*d+1 in levels for d in range(1, 16))
    else:
        tail = changes[-length:]
        passed = tuple(tail) in windows
    if passed:
        print(f"PASS {args.example}: logical LED values {changes[-12:]}")
        break
else:
    raise SystemExit(f"{args.example}: expected pattern missing, captured {changes[-32:]}")
