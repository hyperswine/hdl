"""Check the compressed decrement/branch dependency on a running MPU UART ROM."""
import argparse
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'tools/spectre-mpu'))
import diag

CASES = {'read': 'READ_BACK', 'spaced': 'SPACED', 'move': 'MOVE_FIRST', 'xor': 'XOR_FIRST'}
COUNTS = (1, 16, 256, 4096, 65536, 200000)


def build(out, define):
    cross = os.environ.get('CROSS', 'riscv64-unknown-elf-')
    elf, raw = out / 'probe.elf', out / 'probe.bin'
    subprocess.run([cross + 'gcc', '-D' + define, '-march=rv32im', '-mabi=ilp32',
                    '-Os', '-ffreestanding', '-nostdlib', '-mno-relax', '-msmall-data-limit=0',
                    '-T', diag.FIRMWARE / 'boot.ld', '-Wl,--defsym=ORIGIN_ADDR=0x20000000,--defsym=LIMIT=12288',
                    Path(__file__).with_suffix('.c'), '-o', elf], check=True)
    subprocess.run([cross + 'objcopy', '-O', 'binary', '-j', '.text', elf, raw], check=True)
    code = raw.read_bytes()
    if code[0x4c:0x4e] != bytes.fromhex('fd15'):
        raise ValueError('decrement moved from 0x2000004c')
    return code


def expected(name):
    lines = []
    for n in COUNTS:
        value = n - 1 if name == 'read' or n == 1 else 0x2545f491
        lines.extend([f'start {n:08x}', f'sum {value:08x}'])
    return lines + ['DONE']


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('serial', help='FTDI serial of a Spectre-MPU board with the UART ROM')
    args = parser.parse_args()
    failed = False
    with tempfile.TemporaryDirectory() as tmp:
        images = {name: build(Path(tmp), define) for name, define in CASES.items()}
    link = diag.Link(args.serial)
    try:
        for name, code in images.items():
            lines = diag.run(link, code)
            ok = lines == expected(name)
            print(name, 'PASS' if ok else 'FAIL', lines, flush=True)
            failed |= not ok
            if 'DONE' not in lines:
                break
            time.sleep(.1)
    finally:
        os.close(link.fd)
    return int(failed)


if __name__ == '__main__':
    sys.exit(main())
