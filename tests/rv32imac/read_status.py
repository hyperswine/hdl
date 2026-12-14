"""Read the boot diagnostic's repeated 115200 8N1 status byte over USB UART."""
import argparse
import os
import select
import termios
import time
import tty

parser = argparse.ArgumentParser()
parser.add_argument("port")
mode = parser.add_mutually_exclusive_group()
mode.add_argument("--tcxo", action="store_true", help="read two complete TCXO diagnostic frames")
mode.add_argument("--radio", action="store_true", help="decode the GetStatus demo instead of checking boot")
args = parser.parse_args()
port = args.port
fd = os.open(port, os.O_RDWR | os.O_NOCTTY | os.O_NONBLOCK)
original = termios.tcgetattr(fd)
try:
    tty.setraw(fd)
    attrs = termios.tcgetattr(fd)
    attrs[4] = attrs[5] = termios.B115200
    termios.tcsetattr(fd, termios.TCSANOW, attrs)
    termios.tcflush(fd, termios.TCIFLUSH)
    deadline = time.monotonic() + 5
    # The FTDI bridge can still deliver buffered startup bytes after tcflush.
    # Frames are 78 ms apart. Start checking after the first inter-frame gap.
    while select.select([fd], [], [], 0.04)[0]:
        os.read(fd, 8192)
        if time.monotonic() >= deadline:
            raise SystemExit("diagnostic failed, no idle gap between frames")
    data = bytearray()
    target = 60 if args.tcxo else 12
    while len(data) < target and time.monotonic() < deadline:
        if select.select([fd], [], [], 0.2)[0]:
            data.extend(os.read(fd, 128))
    if args.tcxo:
        print("UART:", data.hex(" "))
        frames = []
        digits = []
        for byte in data:
            tag, digit = divmod(byte, 16)
            if tag == 15:
                raise SystemExit(f"BUSY timeout at stage {digit}")
            if digits and tag == len(digits) and digit == digits[-1]:
                continue
            if tag == 1:
                digits = []
            if tag != len(digits) + 1:
                digits = []
                continue
            digits.append(digit)
            if tag == 12:
                frames.append("".join(format(n, "x") for n in digits))
        if len(frames) < 2 or len(set(frames)) != 1:
            raise SystemExit(f"incomplete or unstable TCXO reports: {frames}")
        for label, offset in [("before", 0), ("after", 6)]:
            status = int(frames[0][offset:offset+2], 16)
            errors = frames[0][offset+2:offset+6]
            print(f"{label}: status=0x{status:02x} mode={(status >> 4) & 7} command={(status >> 1) & 7} errors=0x{errors}")
        raise SystemExit(0)
    if args.radio:
        if len(data) < 12 or len(set(data)) != 1:
            raise SystemExit(f"unstable or missing radio reports: {data.hex(' ')}")
        value = data[0]
        errors = {0xfd: "BUSY timeout", 0xfe: "zero reply (check MISO)", 0xff: "MISO stuck high"}
        if value in errors:
            raise SystemExit(f"0x{value:02x}: {errors[value]}")
        print(f"GetStatus 0x{value:02x}, chip mode {(value >> 4) & 7}, command status {(value >> 1) & 7}")
        raise SystemExit(0)
    if len(data) < 12 or any(value != 0x5a for value in data):
        raise SystemExit(f"diagnostic failed, received {data.hex(' ') or 'no bytes'}")
    print(f"PASS {port}: {len(data)} consecutive 0x5a boot diagnostic reports")
finally:
    termios.tcsetattr(fd, termios.TCSANOW, original)
    os.close(fd)
