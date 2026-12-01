"""Read the boot diagnostic's repeated 115200 8N1 status byte over USB UART."""
import argparse
import os
import select
import termios
import time
import tty

parser = argparse.ArgumentParser()
parser.add_argument("port")
port = parser.parse_args().port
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
    while len(data) < 12 and time.monotonic() < deadline:
        if select.select([fd], [], [], 0.2)[0]:
            data.extend(os.read(fd, 128))
    if len(data) < 12 or any(value != 0x5a for value in data):
        raise SystemExit(f"diagnostic failed, received {data.hex(' ') or 'no bytes'}")
    print(f"PASS {port}: {len(data)} consecutive 0x5a boot diagnostic reports")
finally:
    termios.tcsetattr(fd, termios.TCSANOW, original)
    os.close(fd)
