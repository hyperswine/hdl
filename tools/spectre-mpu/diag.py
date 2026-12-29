"""Run the Spectre-MPU board diagnostic and say which part fails first.

Intent: one pass/fail line per part of the machine, so a clock trial shows
whether the fabric, the SDRAM pins or the display bursts give out. Builds
firmware/diag.c, uploads it through the UART ROM and checks each line
against values computed here. No SD access.
"""
import argparse
import os
from pathlib import Path
import subprocess
import tempfile
import termios
import time
import zlib

from client import Link
from verify import palette

HERE = Path(__file__).resolve().parent
FIRMWARE = HERE.parent.parent / 'boards/tangnano20k/spectre-mpu/firmware'
M = 0xffffffff


def build(out, soak=0):
    cross = os.environ.get('CROSS', 'riscv64-unknown-elf-')
    elf = out / 'diag.elf'
    subprocess.run([cross + 'gcc', f'-DSOAK_BLOCKS={soak}', '-march=rv32im', '-mabi=ilp32', '-Os', '-ffreestanding',
                    '-nostdlib', '-mno-relax', '-msmall-data-limit=0', '-T', str(FIRMWARE / 'boot.ld'),
                    '-Wl,--defsym=ORIGIN_ADDR=0x20000000,--defsym=LIMIT=12288',
                    str(FIRMWARE / 'diag.c'), '-lgcc', '-o', str(elf)], check=True)
    subprocess.run([cross + 'objcopy', '-O', 'binary', '-j', '.text', str(elf), str(out / 'diag.bin')],
                   check=True)
    return (out / 'diag.bin').read_bytes()


def fabric_sum():
    """The sum firmware/diag.c prints for its fabric stage."""
    def signed(v):
        return v - (1 << 32) if v >> 31 else v
    x, total, ram = 0x12345678, 0, [0] * 512
    for i in range(1000000):
        x ^= (x << 13) & M
        x ^= x >> 17
        x ^= (x << 5) & M
        a, b = x, (x >> 7) | 1
        total = (total + a * b) & M
        total ^= a // b
        total = (total + a % b) & M
        total = ((total << 3) | (total >> 29)) & M
        total = (total + ((signed(a) * signed(b)) >> 32)) & M
        ram[i & 511] ^= total
        total = (total + ram[(i * 7) & 511]) & M
    return total


def compact_sum():
    """The sum firmware/diag.c prints for its compact stage."""
    x, total = 0x2545f491, 0
    for _ in range(200000):
        x ^= (x << 13) & M
        x ^= x >> 17
        x ^= (x << 5) & M
        total = (total + x) & M if x & 1 else (total - x) & M
        stored = total
        if not stored:
            total = (total + 7) & M
        if not stored >> 3:
            total = (total + 3) & M
        if stored:
            total ^= x
    return total


def page_signature():
    """The frame signature of the page the firmware leaves on screen."""
    colors = [int.from_bytes(c, 'big') for c in palette()]
    first = 0x700000 // 4
    sig = 0
    for i in range(first, first + 600 * 256):
        word = (i * 0x9e3779b1) & M
        for lane in range(4):
            sig = ((((sig << 5) | (sig >> 27)) & M) + colors[(word >> (8 * lane)) & 255]) & M
    return sig


def run(link, code):
    termios.tcflush(link.fd, termios.TCIFLUSH)
    link.send(b'Q')
    if link.read() != b'SCENE ROM\n':
        raise ValueError('expected Spectre-MPU UART ROM')
    link.send(f'U{len(code):08x}{zlib.crc32(code):08x}'.encode() + code.hex().encode())
    lines = []
    try:
        while True:
            line = link.read(timeout=90).decode('ascii', 'replace').strip()
            lines.append(line)
            if line == 'DONE':
                break
    except TimeoutError:
        # A stage can print its name before hanging inside the test.
        # Preserve the fragment as evidence, never as a complete result.
        if link.buf:
            lines.append(f'PARTIAL {bytes(link.buf[:100])!r}')
        lines.append('TIMEOUT')
    return lines


def judge(lines, soak=0):
    """Return (stage, ok, detail) for each line the firmware printed."""
    want_fabric, want_compact, want_sig = fabric_sum(), compact_sum(), page_signature()
    results = []
    blocks = 0
    for line in lines:
        if not line.strip() or line.startswith('PARTIAL '):
            results.append(('uart', False, line or 'empty line'))
            continue
        name, *fields = line.split()
        try:
            v = [int(f, 16) for f in fields]
        except ValueError:
            results.append((line, False, 'unreadable line'))
            continue
        if name == 'fabric' and len(v) == 1:
            results.append((name, v[0] == want_fabric, f'sum {v[0]:08x}, expected {want_fabric:08x}'))
        elif name == 'compact' and len(v) == 1:
            results.append((name, v[0] == want_compact, f'sum {v[0]:08x}, expected {want_compact:08x}'))
        elif name in ('cached', 'direct', 'page', 'shared') and len(v) == 4:
            detail = 'no errors' if not v[0] else (
                f'{v[0]} bad words, first at 0x{0x80000000 + 4 * v[1]:08x}: read {v[2]:08x}, wrote {v[3]:08x}, '
                f'bits {v[2] ^ v[3]:08x}')
            results.append((name, not v[0], detail))
        elif name == 'scan' and len(v) == 3:
            ok = v[0] == want_sig and not v[1] and not v[2]
            results.append((name, ok, f'signature {v[0]:08x} (expected {want_sig:08x}), '
                            f'{v[1]} of 15 frames differ, {v[2]} missed lines'))
        elif name == 'soak' and len(v) == 4:
            ok = v == [blocks, want_sig, 0, 0]
            results.append((name, ok, f'block {v[0]}, signature {v[1]:08x}, '
                            f'{v[2]} discontinuities or wrong frames in 1024, {v[3]} missed lines'))
            blocks += 1
        elif name == 'tile' and len(v) == 3:
            results.append((name, not v[0], f'{v[0]} words damaged outside the tile, '
                            f'{v[1]} non-zero words copied, sum {v[2]:08x}'))
        elif line in ('DIAG 1', 'DONE'):
            continue
        elif line == 'BAD':
            results.append(('upload', False, 'the ROM received a damaged program (checksum differs)'))
        elif line == 'TIMEOUT':
            continue
        else:
            results.append((line, False, 'unexpected line'))
    if blocks != soak:
        results.append(('soak', False, f'expected {soak} blocks, got {blocks}'))
    if 'DONE' in lines:
        expected = ['fabric', 'compact', 'cached', 'cached', 'direct', 'page', 'page',
                    'scan', 'shared', 'shared', 'scan', 'tile', 'scan'] + ['soak'] * soak
        if [stage for stage, _, _ in results] != expected:
            results.append(('sequence', False, 'missing, duplicated or out-of-order diagnostic stage'))
    else:
        last = [l for l in lines if l != 'TIMEOUT']
        results.append(('finish', False, 'no answer after ' + (repr(last[-1]) if last else 'the upload')))
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('serial', help='numeric FTDI serial of the board')
    parser.add_argument('--sram', type=Path, help='load this FPGA image into volatile SRAM first')
    parser.add_argument('--quiet', type=Path, help='load this silent FPGA image afterwards')
    parser.add_argument('--runs', type=int, default=1, help='repeat the diagnostic this many times')
    parser.add_argument('--soak', type=int, default=0, help='additional blocks of 1024 consecutive frames per run')
    args = parser.parse_args()
    if args.runs < 1 or not 0 <= args.soak <= 65535:
        parser.error('need positive runs and 0..65535 soak blocks')
    with tempfile.TemporaryDirectory() as tmp:
        code = build(Path(tmp), args.soak)

    def load(path):
        subprocess.run(['openFPGALoader', '-b', 'tangnano20k', '--ftdi-serial', args.serial,
                        '-m', str(path)], check=True, timeout=45, stdout=subprocess.DEVNULL)

    link = Link(args.serial)
    failed = False
    try:
        if args.sram:
            load(args.sram)
            time.sleep(.35)
        for n in range(args.runs):
            try:
                lines = run(link, code)
            except (ValueError, TimeoutError) as err:
                print(f'run {n + 1}: FAIL rom: no answer from the UART ROM ({err})', flush=True)
                failed = True
                break
            for stage, ok, detail in judge(lines, args.soak):
                failed |= not ok
                print(f'run {n + 1}: {"PASS" if ok else "FAIL"} {stage}: {detail}', flush=True)
            if 'DONE' not in lines:
                break
    finally:
        try:
            if args.quiet:
                load(args.quiet)
        finally:
            os.close(link.fd)
    raise SystemExit(1 if failed else 0)


if __name__ == '__main__':
    main()
