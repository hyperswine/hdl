"""Assemble the volatile two-package development volume. No card I/O."""
import argparse
from pathlib import Path
import struct

SAVE = 0x50000
SHELL = 0x68000
GAME = 0x340000
SIZE = SAVE + SHELL + GAME


def package(path, capacity):
    data = path.read_bytes()
    if not data.startswith(b'QAR2\n') or len(data) > capacity - 4092:
        raise ValueError(f'{path} is not a QAR2 package that fits its slot')
    return (struct.pack('<I', len(data)) + bytes(4088) + data).ljust(capacity, b'\0')


def qlog(records):
    data = bytearray(SAVE)
    head = 1
    for key, body in records:
        pages = (len(body) + 4095) // 4096
        if head + 1 + pages > 70:
            raise ValueError('save volume full')
        checksum = 7
        for value in body:
            checksum = (31 * checksum + value) % 1000000007
        header = f'QREC {pages} {len(body)} {key} h{checksum or 1}\n'.encode()
        data[4096*head:4096*head+len(header)] = header
        head += 1
        data[4096*head:4096*head+len(body)] = body
        head += pages
    header = f'QLOG {head} v2 w0 c1 d70 s70 m0\n'.encode()
    data[:len(header)] = header
    return data


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('main', type=Path)
    parser.add_argument('terra', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('--models', type=Path, help='Classic offline mesh directory')
    args = parser.parse_args()
    records = [('apps/index', b'terra\nmain\n')]
    if args.models:
        for i in range(10):
            key = f'units{i}'
            records.append((f'terra/{key}', (args.models/key).read_bytes()))
    saves = qlog(records)
    shell = package(args.main, SHELL)
    game = package(args.terra, GAME)
    with args.output.open('xb') as stream:
        stream.write(saves + shell + game)


if __name__ == '__main__':
    main()
