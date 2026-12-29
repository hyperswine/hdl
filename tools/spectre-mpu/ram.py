"""macOS UART fast stage for QOS Spectre-MPU development kernels.

The stage receives code directly into SDRAM. It never issues SD commands.
The kernel it launches can use the board's normal block device.
"""
import argparse
import fcntl
import os
from pathlib import Path
import select
import struct
import subprocess
import sys
import termios
import time
import zlib

from client import Link
from game import SIZE as GAME_SIZE


def write_all(fd, data):
    while data:
        if not select.select([], [fd], [], 3)[1]:
            raise TimeoutError("UART transmit stalled")
        sent = os.write(fd, data)
        if not sent:
            raise IOError("UART closed")
        data = data[sent:]


def receive(link, stage, data, volume=None, display=False, limit=2097152):
    if display and volume is None:
        raise ValueError('--display requires a volume')
    if not 0 < len(stage) <= 12288 or not 0 < len(data) <= limit:
        raise ValueError(f'expected a 1..12288-byte loader and 1..{limit}-byte kernel')
    if volume is not None and len(volume) not in ((1048576, 2097152, GAME_SIZE) if display else (1048576, 2097152)):
        raise ValueError("the headless counter uses a 1 MiB volume or 2 MiB for soak")
    termios.tcflush(link.fd, termios.TCIFLUSH)
    link.send(b'Q')
    if link.read() != b'SCENE ROM\n':
        raise ValueError('missing UART ROM')
    link.send(f'U{len(stage):08x}{zlib.crc32(stage):08x}'.encode() + stage.hex().encode())
    if link.read() != b'MPU RAM\n':
        raise ValueError('missing RAM stage')
    fd = link.fd
    settings = termios.tcgetattr(fd)
    data += bytes(-len(data) % 4)
    size = len(data)
    if volume is not None:
        used = max(4, (len(volume.rstrip(b'\0')) + 3) & ~3)
        data += volume[:used]
    crc = zlib.crc32(data)
    try:
        fcntl.ioctl(fd, 0x80085402, struct.pack('Q', 750000))
        time.sleep(.04)
        if display:
            link.send({1048576: b'D', 2097152: b'M', GAME_SIZE: b'G'}[len(volume)])
        else:
            link.send(b'?' if volume is None else (b'V' if len(volume) == 1048576 else b'W'))
        if link.read(1) != b'!':
            raise IOError('fast baud negotiation')
        write_all(fd, struct.pack('<II', size, crc))
        if volume is not None:
            write_all(fd, struct.pack('<I', used))
        for pos in range(0, len(data), 4096):
            write_all(fd, data[pos:pos + 4096])
            if link.read(1) != b'+':
                raise IOError(f'UART overrun at {pos}')
    finally:
        termios.tcsetattr(fd, termios.TCSANOW, settings)
    line = link.read(timeout=35)
    if line != f'MPU RAM OK {crc:08x}\n'.encode():
        raise IOError(line)
    print(line.decode().strip(), flush=True)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('serial')
    p.add_argument('stage', type=Path)
    p.add_argument('kernel', type=Path)
    p.add_argument('--volume', type=Path, help='1 or 2 MiB volume, or game.py output with --display')
    p.add_argument('--sram', type=Path)
    p.add_argument('--display', action='store_true', help='use 1 MiB below scanout or the desktop split 2 MiB volume')
    p.add_argument('--until', default='MPU heap', help='last UART line to capture')
    p.add_argument('--spu-server', action='store_true',
                   help='a Spectre-SPU server kernel: up to 4 MiB, as its loader (QOS tools/build-spectre-spu.sol) accepts')
    args = p.parse_args()
    if sys.platform != 'darwin':
        p.error('this uploader uses macOS IOSSIOSPEED')
    stage = args.stage.read_bytes()
    data = args.kernel.read_bytes()
    link = Link(args.serial)
    try:
        if args.sram:
            subprocess.run(['openFPGALoader', '-b', 'tangnano20k', '--ftdi-serial',
                            args.serial, '-m', str(args.sram)], check=True, timeout=45)
            time.sleep(.35)
        receive(link, stage, data, args.volume.read_bytes() if args.volume else None, args.display,
                limit=4194304 if args.spu_server else 2097152)
        end = time.monotonic() + (3600 if args.volume else 180)
        while time.monotonic() < end:
            line = link.read(timeout=min(160, end - time.monotonic()))
            print(line.decode(errors='replace').rstrip(), flush=True)
            if b'PANIC' in line or b'[ERR]' in line:
                raise IOError('kernel reported failure')
            if args.until.encode() in line:
                return
        raise TimeoutError(args.until)
    finally:
        os.close(link.fd)


if __name__ == '__main__':
    main()
