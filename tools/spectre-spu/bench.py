"""Run the Spectre-SPU benchmark on a board and print instructions a second.

Intent: one number a kernel that can be compared between clocks, caches and
boards, and a check that each answer is right. Builds
boards/tangnano20k/spectre-spu/firmware/bench.c twice: for the host, whose
checksums are the reference, and for the board, where it is uploaded through
the UART ROM into SDRAM. A kernel whose checksum differs is printed as FAIL
and makes the exit status 1.

The same image runs on a Spectre-MPU bitstream up to the `atomics` line,
which traps there (atomics outside the first 512 KiB); pass --mpu to stop
before it and to keep the stack out of the uncached bank.
"""
import argparse
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import termios
import time
import zlib

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / 'spectre-mpu'))
from client import Link  # noqa: E402

ROOT = HERE.parent.parent
SOURCE = ROOT / 'boards/tangnano20k/spectre-spu/firmware/bench.c'
LINK = ROOT / 'boards/tangnano20k/spectre-mpu/firmware/boot.ld'
# The UART ROM takes at most 61,440 bytes and puts an image over 12,288 at
# this address (spectre-mpu/firmware/boot.fpr).
ORIGIN, LIMIT, SMALL = 0x80040000, 61440, 12288


def build(out, march):
    cross = os.environ.get('CROSS', 'riscv64-unknown-elf-')
    subprocess.run(['cc', '-O2', '-DHOST', '-o', str(out / 'host'), str(SOURCE)], check=True)
    want = dict(line.split() for line in subprocess.run([str(out / 'host')], check=True, capture_output=True,
                                                        text=True).stdout.splitlines())
    elf = out / 'bench.elf'
    subprocess.run([cross + 'gcc', f'-march={march}', '-mabi=ilp32', '-O2', '-ffreestanding', '-nostdlib',
                    '-mno-relax', '-msmall-data-limit=0', '-T', str(LINK),
                    f'-Wl,--defsym=ORIGIN_ADDR={ORIGIN:#x},--defsym=LIMIT={LIMIT}',
                    str(SOURCE), '-lgcc', '-o', str(elf)], check=True)
    subprocess.run([cross + 'objcopy', '-O', 'binary', '-j', '.text', str(elf), str(out / 'bench.bin')], check=True)
    code = (out / 'bench.bin').read_bytes()
    # The ROM decides where an image goes by its length alone.
    if len(code) <= SMALL:
        code = code.ljust(SMALL + 4, b'\0')
    return code, want


def run(link, code, mhz, want, last):
    termios.tcflush(link.fd, termios.TCIFLUSH)
    link.send(b'Q')
    if link.read() != b'SCENE ROM\n':
        raise ValueError('expected the UART ROM')
    link.send(f'U{len(code):08x}{zlib.crc32(code):08x}'.encode() + code.hex().encode())
    expected = list(want)
    if last is not None:
        expected = expected[:expected.index(last) + 1]
    rows = []
    while True:
        line = link.read(timeout=300).decode('ascii', 'replace').strip()
        if line == 'DONE':
            break
        parts = line.split()
        if line == 'BAD':
            raise ValueError('the UART ROM refused the upload (length or CRC)')
        if len(parts) != 4:
            if line != 'BENCH':
                print(f'unexpected line: {line!r}', flush=True)
            continue
        name, total, clocks, count = parts[0], parts[1], int(parts[2], 16), int(parts[3], 16)
        if len(rows) >= len(expected) or expected[len(rows)] != name:
            raise ValueError(f"unexpected kernel {name} after {[r[0] for r in rows]}")
        if want[name] != total or not clocks or not count:
            raise ValueError(f"invalid result for {name}: {line}")
        rows.append((name, clocks, count))
        print(f'PASS {name:8} {mhz * count / clocks:6.2f} MIPS  {clocks / count:5.2f} clocks an '
              f'instruction  {count:>10} instructions  {clocks / mhz / 1e6:6.2f} s', flush=True)
        if name == last:
            break
    if len(rows) != len(expected) or not rows:
        raise ValueError(f"incomplete benchmark: missing {expected[len(rows):]}")
    clocks = sum(r[1] for r in rows)
    count = sum(r[2] for r in rows)
    # The mean rate of the kernels, each weighted the same: total work done
    # if each ran for an equal time would favour none of them.
    rates = [mhz * r[2] / r[1] for r in rows]
    geo = 1.0
    for r in rates:
        geo *= r
    print(f'all      {mhz * count / clocks:6.2f} MIPS over the run, geometric mean {geo ** (1 / len(rates)):.2f} MIPS, '
          f'{clocks / mhz / 1e6:.1f} s')
    return True


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('serial', help='numeric FTDI serial of the board')
    ap.add_argument('--mhz', type=float, required=True, help='core clock of the loaded image, to turn clocks into time')
    ap.add_argument('--sram', type=Path, help='load this FPGA image into volatile SRAM first')
    ap.add_argument('--quiet', type=Path, help='load this silent FPGA image afterwards')
    ap.add_argument('--march', default='rv32imac_zicsr', help='instruction set to compile for')
    ap.add_argument('--mpu', action='store_true', help='a Spectre-MPU image: stop before the atomics kernel')
    args = ap.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        code, want = build(Path(tmp), args.march)

    def load(path):
        subprocess.run(['openFPGALoader', '-b', 'tangnano20k', '--ftdi-serial', args.serial, '-m', str(path)],
                       check=True, timeout=45, stdout=subprocess.DEVNULL)

    link = Link(args.serial)
    try:
        if args.sram:
            load(args.sram)
            time.sleep(.35)
        ok = run(link, code, args.mhz, want, 'memory' if args.mpu else None)
    finally:
        try:
            if args.quiet:
                load(args.quiet)
        finally:
            os.close(link.fd)
    raise SystemExit(0 if ok else 1)


if __name__ == '__main__':
    main()
