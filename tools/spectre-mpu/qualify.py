"""Run the QOS Spectre-MPU fast-RAM probe using the UART ROM, no SD access."""
import argparse
import os
from pathlib import Path
import subprocess
import termios
import time
import zlib

from client import Link


def measure(link, code, mhz):
    termios.tcflush(link.fd, termios.TCIFLUSH)
    link.send(b'Q')
    if link.read() != b'SCENE ROM\n':
        raise ValueError('expected Spectre-MPU UART ROM')
    link.send(f'U{len(code):08x}{zlib.crc32(code):08x}'.encode() + code.hex().encode())
    line = link.read()
    if line != b'START\n':
        raise ValueError(line)
    start = time.monotonic()
    for i in range(128):
        link.send(bytes([65 + i % 26]))
        time.sleep(0.008)
    line = link.read()
    seconds = time.monotonic() - start
    print(line.decode().strip(), flush=True)
    if not line.startswith(b'DONE '):
        raise ValueError('missing report')
    (elapsed, loops, ticks, late, claims, acks, received, software, exceptions,
     wake, overflow, errors) = [int(x, 16) for x in line.split()[1:]]
    print(f'{seconds:.4f} s, {elapsed / seconds / 1e6:.3f} MHz, {loops} SDRAM iterations, '
          f'{ticks} timer IRQs, max lateness {late} cycles, {claims} claims, '
          f'{acks} completions, {received} bytes, WFI {wake} cycles', flush=True)
    interval = mhz * 1000
    if not (1.95 < seconds < 2.05 and 2000 * interval <= elapsed < 2001 * interval and
            loops > 1000 and 2000 <= ticks <= 2003 and late < interval and
            claims == acks == received == 128 and software == 1 and exceptions == 0xb32
            and 10 * interval <= wake < 11 * interval and not overflow and not errors):
        raise ValueError('machine-mode qualification failed')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('serial')
    parser.add_argument('probe', type=Path)
    parser.add_argument('--sram', type=Path, help='load this UART ROM image into volatile SRAM first')
    parser.add_argument('--mhz', type=int, choices=[54, 72, 81], default=os.environ.get('SPECTRE_MHZ') or '72',
                        help='expected QOS clock in MHz (default: SPECTRE_MHZ or 72)')
    args = parser.parse_args()
    data = args.probe.read_bytes()
    if not 0 < len(data) <= 12288:
        raise ValueError('expected 1..12288 bytes')
    link = Link(args.serial)
    try:
        if args.sram:
            subprocess.run(['openFPGALoader', '-b', 'tangnano20k', '--ftdi-serial',
                            args.serial, '-m', str(args.sram)], check=True, timeout=45)
            time.sleep(.35)
        measure(link, data, args.mhz)
    finally:
        os.close(link.fd)


if __name__ == '__main__':
    main()
