"""Read-only 115200 8N1 capture. Align at pose A and verify the next two frames."""
import os
from pathlib import Path
import select
import sys
import termios
import time
import tty
from check import check


def extract_pair(raw):
    # A bridge reconnect can drop bytes inside the first frame. Only
    # consider adjacent markers separated by exactly one frame.
    for i in range(len(raw) - 8194 + 1):
        if raw[i] != 255 or raw[i+4097] != 255:
            continue
        # Pose A covers (8,8), pose B does not.
        if raw[i+1+8*64+8]:
            return raw[i:i+8194]
    raise ValueError(f"No complete pair in {len(raw)} bytes")


def read_stream(port, limit, timeout):
    fd = os.open(port, os.O_RDWR | os.O_NOCTTY | os.O_NONBLOCK)
    old = termios.tcgetattr(fd)
    raw = bytearray()
    try:
        tty.setraw(fd)
        attrs = termios.tcgetattr(fd)
        attrs[4] = attrs[5] = termios.B115200
        termios.tcsetattr(fd, termios.TCSANOW, attrs)
        termios.tcflush(fd, termios.TCIFLUSH)
        end = time.monotonic() + timeout
        while time.monotonic() < end and len(raw) < limit:
            if select.select([fd], [], [], 0.2)[0]:
                raw.extend(os.read(fd, 4096))
    finally:
        termios.tcsetattr(fd, termios.TCSANOW, old)
        os.close(fd)
    return raw


def capture(port):
    return extract_pair(read_stream(port, 5*4097, 5))


if __name__ == "__main__":
    port, dest = sys.argv[1:]
    p = Path(dest)
    p.write_bytes(capture(port))
    check(p)
