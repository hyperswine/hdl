"""Reference rasterization and RGB display of FPGA palette indices."""
from pathlib import Path
from struct import pack, unpack_from
from zlib import compress, crc32
import sys


def divide(x, d):
    return abs(x) // d * (-1 if x < 0 else 1)


def project(x, y, z, a, b):
    f = b * x - a * y
    return 64 + (a * x + b * y + 128) // 256, 83 + (f - 444 * z + 256) // 512, 128 + (
        222 * f + 32768 * z + 32768) // 65536


def reference(data, view):
    frame = bytearray(16384)
    depth = bytearray(16384)
    sine = [0, 181, 256, 181, 0, -181, -256, -181]
    draws = 0
    assert len(data) == unpack_from('<I', data, 4)[0] and crc32(data[12:]) == unpack_from(
        '<I', data, 8)[0]
    for m in range(unpack_from('<I', data, 12)[0]):
        offset, size, page = unpack_from('<III', data, 16 + 24 * m)
        for pos in range(offset + 96, offset + size, 50):
            world = [
                tuple(
                    int(v + (.5 if v >= 0 else -.5))
                    for v in unpack_from('<fff', data, pos + i * 12)) for i in range(3)
            ]
            p = [project(*xyz, sine[(view + 2) % 8], sine[view]) for xyz in world]
            sx, sy, d = zip(*p)
            x0, y0 = max(0, min(sx)), max(0, min(sy))
            x1, y1 = min(127, max(sx)), min(127, max(sy))

            def weight(i, x, y):
                j, k = (i + 1) % 3, (i + 2) % 3
                return (sx[k] - sx[j]) * (y - sy[j]) - (sy[k] - sy[j]) * (x - sx[j])

            det = weight(0, sx[0], sy[0])
            if not det or x0 > x1 or y0 > y1: continue
            draws += 1

            def weights(x, y):
                return [weight(i, x, y) * (1 if det > 0 else -1) for i in range(3)]

            uvw = zip(*world)
            x, y, z = map(list, uvw)

            def area(a, b):
                return abs((a[1] - a[0]) * (b[2] - b[0]) - (a[2] - a[0]) * (b[1] - b[0]))

            nx, ny, nz = area(y, z), area(z, x), area(x, y)
            if nz >= max(nx, ny): u, v, light = x, y, 3
            else: u, v, light = (y if nx > ny else x), [-h for h in z], (1 if nx > ny else 2)

            def linear(f, scale):

                def at(x, y):
                    return sum(k * w for k, w in zip(f, weights(x, y))) * scale

                start = at(x0, y0)
                return tuple(
                    divide(q, abs(det))
                    for q in (start, at(x0 + 1, y0) - start, at(x0, y0 + 1) - start))

            planes = linear(d, 256), linear(u, 512), linear(v, 512)
            for j in range(y0, y1 + 1):
                for i in range(x0, x1 + 1):
                    if min(weights(i, j)) < 0: continue
                    dep, s, t = ((base + dx * (i - x0) + dy * (j - y0)) // 256
                                 for base, dx, dy in planes)
                    at = j * 128 + i
                    if (dep & 255) > depth[at]:
                        depth[at] = dep & 255
                        frame[at] = (light << 6) | data[512 + page * 1024 +
                                                        (t % 32) * 32 + s % 32]
    return frame, draws


def png(data, path, scale=5):
    colors = ['c6bdb2', 'e54239', '8bc450', '9c5934', '28905b', '279dbf', 'ffd456', '797887']

    def color(index):
        shade, i = divmod(index, 64)
        if not i: return bytes.fromhex('111d32')
        k, j = divmod(i - 1, 7)
        base = bytes.fromhex(colors[k])
        gain = [.48, .65, .84, 1.05][shade] * [.53, .69, .85, .96, 1.07, 1.17, 1.39][j]
        return bytes(min(255, round(c * gain)) for c in base)

    scan = b''.join((b'\0' + b''.join(color(k) * scale for k in data[i:i + 128])) * scale
                    for i in range(0, 16384, 128))

    def chunk(key, body):
        return pack('>I', len(body)) + key + body + pack('>I', crc32(key + body))

    path.write_bytes(b'\x89PNG\r\n\x1a\n' +
                     chunk(b'IHDR', pack('>IIBBBBB', 128 * scale, 128 * scale, 8, 2, 0, 0, 0)) +
                     chunk(b'IDAT', compress(scan, 9)) + chunk(b'IEND', b''))


if __name__ == '__main__':
    for arg in sys.argv[1:]:
        path = Path(arg)
        frame, count = reference(Path('castle.pack').read_bytes(), int(path.stem[-1]))
        data = frame if path.stem.startswith('ref') else path.read_bytes()
        if len(data) != 16384: raise ValueError('frame size')
        png(data, path.with_suffix('.png'))
        errors = sum(a != b for a, b in zip(frame, data))
        print(path, count, 'draws', errors, 'mismatches', hex(crc32(data)))
        if errors: raise ValueError('pixel mismatch')
