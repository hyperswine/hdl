"""UART client for the Tang Nano scene monitor. Run in build/gpu-scene."""
import argparse
import os
import select
import struct
import termios
import time
import zlib
from pathlib import Path
from verify import png


def checked_pack(path):
    payload = path.read_bytes()
    if not (8704 <= len(payload) <= 262144 and len(payload) % 512 == 0):
        raise ValueError('pack size')
    magic, size, crc = struct.unpack_from('<4sII', payload)
    if magic != b'STL1' or size != len(payload) or crc != zlib.crc32(payload[12:]):
        raise ValueError('bad scene header or checksum')
    return payload


class Link:

    def __init__(self, serial):
        if not serial.isdigit(): raise ValueError('expected numeric FTDI serial')
        self.fd = os.open('/dev/cu.usbserial-' + serial + '1',
                          os.O_RDWR | os.O_NOCTTY | os.O_NONBLOCK)
        a = termios.tcgetattr(self.fd)
        a[0] = a[1] = a[3] = 0
        a[2] = termios.CS8 | termios.CREAD | termios.CLOCAL
        a[4] = a[5] = termios.B115200
        termios.tcsetattr(self.fd, termios.TCSANOW, a)
        termios.tcflush(self.fd, termios.TCIFLUSH)
        self.buf = bytearray()

    def send(self, data):
        for i in range(0, len(data), 48):
            chunk = data[i:i + 48]
            if os.write(self.fd, chunk) != len(chunk): raise IOError("short send")
            if len(data) > 48: time.sleep(0.0045)

    def read(self, size=0, timeout=6):
        end = time.monotonic() + timeout
        while (len(self.buf) < size if size else b'\n' not in self.buf):
            if time.monotonic() > end: raise TimeoutError((len(self.buf), bytes(self.buf[:100])))
            if select.select([self.fd], [], [], .1)[0]:
                self.buf.extend(os.read(self.fd, 8192))
        n = size or self.buf.index(10) + 1
        data = bytes(self.buf[:n])
        del self.buf[:n]
        return data

    def expect(self, prefix, timeout=8):
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            line = self.read(timeout=end - time.monotonic()).strip()
            if line.startswith(b'ERR') or line.startswith(b'BAD'): raise IOError(line)
            if line.startswith(prefix):
                print(line.decode(), flush=True)
                return [int(x, 16) for x in line[len(prefix):].split()]
        raise TimeoutError(prefix)

    def card(self):
        self.send(b'?')
        err, cid, count, errors, _ = self.expect(b'CARD')
        if err or errors or not count: raise IOError('SD init or SDRAM failed')
        print(f'SDHC/XC {count/2097152:.2f} GiB, SDRAM test passed', flush=True)
        return cid

    def run(self, op):
        if op == 'boot':
            self.send(b'Q')
            self.expect(b'SCENE ROM')
            code = Path('scene.bin').read_bytes()
            self.send(f'U{len(code):08x}{zlib.crc32(code):08x}'.encode() + code.hex().encode())
            self.expect(b'STL READY')
        elif op == 'probe':
            self.card()
        elif op.startswith('write='):
            cid = int(op[6:], 16)
            if self.card() != cid: raise ValueError('wrong card')
            pack = checked_pack(Path('castle.pack'))
            self.send(f'W{cid:08x}{len(pack):08x}'.encode())
            self.expect(b'READY')
            for i in range(0, len(pack), 512):
                self.send(pack[i:i + 512].hex().encode())
                if self.read(1) != b'+': raise IOError('upload')
            self.expect(b'WRITTEN', 20)
        elif op == 'load':
            self.send(b'L')
            size, crc, read, total, *clock = self.expect(b'LOADED', 20)
            mhz = clock[0] if clock else 27
            pack = Path('castle.pack')
            if pack.exists():
                blob = checked_pack(pack)
                if size != len(blob) or crc != zlib.crc32(blob[12:]):
                    raise IOError('unexpected SD scene')
            print(
                f'{size} bytes, CRC {crc:08x}, read {read/(1000*mhz):.2f} ms, total {total/(1000*mhz):.2f} ms'
            )
        elif op == 'bench':
            self.send(b'B')
            frames, draws, cycles, mhz = self.expect(b'BATCH', 12)
            if frames != 64 or not cycles: raise ValueError('invalid batch')
            print(f'{frames} renders, {draws} draws, {cycles} clocks at {mhz} MHz, '
                  f'{cycles/(1000*mhz*frames):.3f} ms, {frames*mhz*1e6/cycles:.2f} renders/s')
        elif op in list('01234567'):
            self.send(op.encode())
            view, count, cycles, warm, *clock = self.expect(b'FRAME')
            mhz = clock[0] if clock else 27
            if str(view) != op: raise ValueError('wrong view')
            data = self.read(16384)
            self.expect(b'END')
            prefix = 'warm' if warm else 'board'
            Path(f'{prefix}{view}.raw').write_bytes(data)
            preview = Path(f'view{view}.png')
            png(data, preview)
            print(preview.resolve())
            print(
                f'{prefix} view {view}, {count} draws, {cycles} clocks, {cycles/(1000*mhz):.3f} ms, {mhz*1e6/cycles:.2f} renders/s'
            )
        else:
            raise ValueError(op)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('serial')
    parser.add_argument('ops', nargs='+', help='boot probe write=CID load 0..7 bench')
    args = parser.parse_args()
    link = Link(args.serial)
    try:
        for op in args.ops:
            link.run(op)
    finally:
        os.close(link.fd)
