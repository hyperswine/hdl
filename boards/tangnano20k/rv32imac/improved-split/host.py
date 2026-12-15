"""Talk to the split-clock benchmark ROM over a POSIX serial port."""
import argparse
import os
from pathlib import Path
import select
import struct
import termios
import time
import tty


def read_exact(fd, size, timeout):
    end = time.monotonic() + timeout
    data = bytearray()
    while len(data) < size:
        if not select.select([fd], [], [], max(0, end - time.monotonic()))[0]:
            raise TimeoutError(f"received {len(data)} of {size} bytes")
        chunk = os.read(fd, min(8192, size - len(data)))
        if not chunk:
            raise EOFError("UART disconnected")
        data.extend(chunk)
    return data


def write_all(fd, payload):
    buf = memoryview(payload)
    while buf:
        buf = buf[os.write(fd, buf):]


def check_memory(fd):
    write_all(fd, b'M')
    reply = read_exact(fd, 21, 35)
    if reply[::5] != b'0123B':
        raise ValueError(f"invalid memory report {reply.hex()}")
    errors = [struct.unpack_from('<I', reply, pos)[0] for pos in range(1, 21, 5)]
    print("Word errors (zero, ones, address, inverse)", errors, flush=True)
    if any(errors):
        raise SystemExit(1)


def run(fd, image):
    if not 0 < len(image) <= 8388608 or len(image) % 4:
        raise ValueError("expected a word-aligned image up to 8 MiB")
    write_all(fd, b'U' + struct.pack('<I', len(image)) + image)
    if read_exact(fd, len(image), 5 + len(image) / 9000) != image:
        raise ValueError("upload readback mismatch")
    print("Readback matched", len(image), flush=True)
    write_all(fd, b'G')
    line = bytearray()
    end = time.monotonic() + 60
    while time.monotonic() < end:
        line.extend(read_exact(fd, 1, end - time.monotonic()))
        if line.endswith(b'\n'):
            print(line.decode('ascii', 'replace').rstrip(), flush=True)
            if line.startswith(b'FPR EXIT '):
                raise SystemExit(int(line.split()[-1]))
            line.clear()
    raise TimeoutError("missing FPR EXIT")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('port')
    parser.add_argument('image', nargs='?', type=Path)
    parser.add_argument('--test', action='store_true', help='overwrite all SDRAM before upload')
    args = parser.parse_args()
    if not args.test and not args.image:
        parser.error('supply --test or an image')
    fd = os.open(args.port, os.O_RDWR | os.O_NOCTTY)
    try:
        tty.setraw(fd)
        attr = termios.tcgetattr(fd)
        attr[4] = attr[5] = termios.B115200
        attr[2] |= termios.CLOCAL | termios.CREAD
        termios.tcsetattr(fd, termios.TCSANOW, attr)
        termios.tcflush(fd, termios.TCIFLUSH)
        if args.test:
            check_memory(fd)
        if args.image:
            run(fd, args.image.read_bytes())
    finally:
        os.close(fd)


if __name__ == '__main__':
    main()
