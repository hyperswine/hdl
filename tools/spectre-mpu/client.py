"""UART client for the Spectre-MPU scene monitor. Run in build/spectre-mpu."""
import argparse
import csv
import os
import random
import select
import struct
import subprocess
import termios
import time
import zlib
from pathlib import Path
from verify import reference, wide_image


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
        self.spinning = False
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
        self.signatures = {}
        self.wide = None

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

    def check_native(self, view, sig, draws=None):
        if not Path('castle.pack').exists():
            print('No local castle.pack for reference verification')
            return
        if view not in self.signatures:
            expected, count = reference(checked_pack(Path('castle.pack')), view)
            if draws is not None and draws != count:
                raise ValueError('draw count mismatch')
            self.signatures[view] = wide_image(expected, Path(f'expected{view}.png'))
        if sig != self.signatures[view]:
            raise ValueError(f'wide RGB mismatch, expected {self.signatures[view]:08x}')
        print('Full scan signature matches software', flush=True)

    def pipeline(self, op):
        angle = op.split('=', 1)[1]
        if angle not in list('01234567'):
            raise ValueError('angle must be 0..7')
        self.send(b'N' + angle.encode())
        view, draws, count, setup, prep, cycles, overlap, sig, late, epoch, *clock = self.expect(b'PIPE', 30)
        mhz = clock[0] if clock else 54
        if late or view != int(angle) or not cycles or overlap > cycles:
            raise ValueError('scan underrun, bad timer or wrong angle')
        self.wide = view, sig, False
        print(f'{op} view {view}, {draws} faces, {count} commands, setup {setup/(1000*mhz):.3f} ms, '
              f'visibility {prep/(1000*mhz):.3f} ms, work {cycles/(1000*mhz):.3f} ms, '
              f'overlap {overlap/(1000*mhz):.3f} ms, {(mhz*1e6)/cycles:.2f} renders/s excluding setup, '
              f'scan {epoch} RGB {sig:08x}', flush=True)
        self.check_native(view, sig, draws)

    def orbit(self, seed=None):
        """Benchmark the ordered lap or send a permutation of its camera phases."""
        phases = list(range(256))
        if seed is None:
            self.send(b'O')
        else:
            if not Path('orbit.csv').is_file():
                raise ValueError('run orbit first for the current scene')
            with Path('orbit.csv').open() as stream:
                rows = list(csv.DictReader(stream))
            if [int(row['phase']) for row in rows] != phases:
                raise ValueError('run orbit first for the current scene')
            baseline = [int(row['rgb'], 16) for row in rows]
            random.Random(seed).shuffle(phases)
            self.send(b'J')
            if self.read(1) != b'>':
                raise IOError('expected bearing list request')
            self.send(bytes(phases))
        cycles, work, late, *samples = self.expect(b'ORBIT', 30)
        if late or not 0 < work <= cycles or len(samples) != 256:
            raise ValueError('bad orbit timing or scan underrun')
        hashes = [sample >> 8 for sample in samples]
        holds = [sample & 255 for sample in samples]
        scans = sum(holds)
        if not min(holds) or abs(scans * 54000000 / cycles - 59.363) > 0.02:
            raise ValueError('invalid refresh intervals')
        print(f'256 frames, {len(set(hashes))} distinct scans, {scans} refreshes, '
              f'{256*54000000/cycles:.3f} presented FPS, {work/256/54000:.3f} ms work/frame')
        if seed is not None:
            for i, phase in enumerate(phases):
                if hashes[i] != baseline[phase]:
                    raise ValueError(f'frame {i}, phase {phase} differs from orbit')
            path = Path(f'shuffle-{seed}.csv')
            with path.open('w', newline='') as stream:
                writer = csv.writer(stream)
                writer.writerow(['frame', 'phase', 'degrees', 'rgb', 'refreshes'])
                for i, phase in enumerate(phases):
                    writer.writerow([i, phase, phase * 360 / 256, f'{hashes[i]:08x}', holds[i]])
            print(f'{path}: all 256 bearings match orbit')
            self.wide = phases[0], hashes[0], True
            return
        if Path('castle.pack').exists():
            for view in range(8):
                self.check_native(view, hashes[view * 32])
            blob = checked_pack(Path('castle.pack'))
            for phase in (13, 77, 141, 205):
                expected, _ = reference(blob, phase, orbit=True)
                if wide_image(expected, Path(f'phase{phase}.png')) != hashes[phase]:
                    raise ValueError(f'orbit mismatch at phase {phase}')
            print('Intermediate phases match software in all four quadrants')
        Path('orbit.csv').write_text('phase,rgb,refreshes\n' + ''.join(
            f'{i},{sig:08x},{holds[i]}\n' for i, sig in enumerate(hashes)))
        self.wide = 0, hashes[0], False

    def run(self, op):
        self.spinning = False
        if op == 'boot':
            self.send(b'Q')
            self.expect(b'SCENE ROM')
            code = Path('scene.bin').read_bytes()
            self.send(f'U{len(code):08x}{zlib.crc32(code):08x}'.encode() + code.hex().encode())
            self.expect(b'STL READY', 30 if len(code) > 12288 else 8)
        elif op in ('load', 'upload'):
            self.signatures.clear()
            self.wide = None
            pack = Path('castle.pack')
            if op == 'upload':
                blob = checked_pack(pack)
                self.send(b'A')
                for i in range(0, len(blob), 512):
                    if self.read(1) != b'>':
                        raise IOError('expected scene block request')
                    self.send(blob[i:i+512])
            else:
                self.send(b'L')
            size, crc, read, total, *clock = self.expect(b'LOADED', 20)
            mhz = clock[0] if clock else 27
            if pack.exists():
                blob = checked_pack(pack)
                if size != len(blob) or crc != zlib.crc32(blob[12:]):
                    raise IOError('unexpected scene')
            print(
                f'{size} bytes, CRC {crc:08x}, read {read/(1000*mhz):.2f} ms, total {total/(1000*mhz):.2f} ms'
            )
        elif op in ('spin', 'stop'):
            self.send(b'G' if op == 'spin' else b'!')
            self.expect(b'STL READY')
            self.spinning = op == 'spin'
            self.wide = None
        elif op == 'orbit':
            self.orbit()
        elif op.startswith('shuffle='):
            self.orbit(int(op.split('=', 1)[1]))
        elif op == 'dynamic':
            self.send(b'Y')
            scans, cycles, work, errors, late, *hashes = self.expect(b'DYNAMIC', 30)
            if len(hashes) != 10 or hashes[-2] != 54:
                raise ValueError('incomplete dynamic benchmark or wrong clock')
            overlap = hashes.pop()
            if not overlap or overlap > cycles:
                raise ValueError('missing geometry/raster overlap')
            mhz = hashes.pop()
            if errors or late or len(hashes) != 8 or not work or not cycles or scans < 64:
                raise ValueError('flip timing or signature error')
            print(f'Fresh geometry, {overlap/(64*1000*mhz):.3f} ms setup/raster overlap per frame')
            for view, sig in enumerate(hashes):
                self.check_native(view, sig)
            self.wide = 0, hashes[0], False
            print(f'64 flips in {scans} refreshes, {64*mhz*1e6/cycles:.3f} presented FPS, '
                  f'{scans*mhz*1e6/cycles:.3f} Hz, {work/64/(1000*mhz):.3f} ms work/frame')
        elif op.startswith('pipe='):
            self.pipeline(op)
        elif op == 'dump':
            self.send(b'D')
            self.expect(b'PIXELS')
            data = bytearray()
            while len(data) < 1024 * 600:
                n, index = self.read(2)
                if not n or n + len(data) > 1024 * 600:
                    raise ValueError('bad run length')
                data.extend(bytes([index]) * n)
            self.expect(b'END')
            view, sig, orbit = self.wide or ('dump', None, False)
            stem = f'phase{view}' if orbit else f'wide{view}'
            Path(stem + '.raw').write_bytes(data)
            path = Path(stem + '.png')
            actual = wide_image(data, path)
            print(path.resolve(), f'RGB {actual:08x}', flush=True)
            if self.wide and Path('castle.pack').exists():
                expected, _ = reference(checked_pack(Path('castle.pack')), view, orbit=orbit)
                errors = sum(a != b for a, b in zip(data, expected))
                print(f'{errors} mismatches out of {len(data)} pixels')
                if errors:
                    raise ValueError('wide frame mismatch')
            if sig is not None and actual != sig:
                raise ValueError('scan differs from framebuffer')
        else:
            raise ValueError(op)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('serial')
    parser.add_argument('ops', nargs='+', help='boot load upload pipe=N dump dynamic orbit shuffle=SEED spin stop')
    parser.add_argument('--sram', action='store_true',
                        help='load the FPGA image with the port open, then default to quiet.fs')
    parser.add_argument('--keep-display', action='store_true',
                        help='keep a successful HDMI frame on screen after --sram')
    args = parser.parse_args()
    if args.keep_display and not args.sram:
        parser.error('--keep-display requires --sram')
    image = 'scene.fs'
    if not args.serial.isdigit():
        parser.error('expected numeric FTDI serial')

    def load_sram(path):
        subprocess.run(['openFPGALoader', '-b', 'tangnano20k', '--ftdi-serial',
                        args.serial, '-m', path], check=True)

    if args.sram:
        if not (Path('quiet.fs').is_file() and Path(image).is_file()):
            parser.error('build quiet and scene images first')
        load_sram('quiet.fs')
    link = Link(args.serial)
    keep = False
    try:
        if args.sram:
            load_sram(image)
        for op in args.ops:
            link.run(op)
        if args.keep_display and (link.wide is not None or link.spinning):
            if link.buf or select.select([link.fd], [], [], .5)[0]:
                raise IOError('unexpected UART data after display command')
            keep = True
    finally:
        try:
            # Silence an interrupted dump before close.
            if args.sram and not keep:
                load_sram('quiet.fs')
        finally:
            os.close(link.fd)
