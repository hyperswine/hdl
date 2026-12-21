"""Create original meshes and tiled palette textures and pack verbatim STLs.

Facets of closed solids carry attribute 1 and are drawn from the front only.
"""
from pathlib import Path
from math import pi, cos, sin
import struct
import zlib

NAMES = ['stone', 'roof', 'grass', 'wood', 'forest', 'water', 'gold', 'rock']


def cross(u, v):
    return [u[i] * v[i - 2] - u[i - 2] * v[i] for i in (1, 2, 0)]


def closed(triangles):
    """True for a watertight surface wound counter-clockwise seen from outside.

    Every directed edge must be matched by exactly one opposite edge, and
    the enclosed volume must be positive. Only then can a triangle facing
    away from the camera never be the visible one.
    """
    edges = {}
    volume = 0
    for a, b, c in triangles:
        for u, v in ((a, b), (b, c), (c, a)):
            edges[u, v] = edges.get((u, v), 0) + 1
        volume += sum(x * y for x, y in zip(a, cross(b, c)))
    return volume > 0 and all(n == 1 and edges.get((v, u)) == 1 for (u, v), n in edges.items())


def write_meshes(build, two_sided=False):
    meshes = {name: [] for name in NAMES}

    def triangles(points):
        for i in range(1, len(points) - 1):
            a, b, c = points[0], points[i], points[i + 1]
            n = cross([y - x for x, y in zip(a, b)], [y - x for x, y in zip(a, c)])
            if any(n):
                yield a, b, c

    # The attribute word of a facet is 1 when the setup engine may skip
    # it while it faces away from the camera, and 0 when both sides show.
    def emit(mat, items, single):
        for a, b, c in items:
            n = cross([y - x for x, y in zip(a, b)], [y - x for x, y in zip(a, c)])
            length = sum(k * k for k in n)**0.5
            meshes[mat].append(
                struct.pack('<12fH', *(k / length for k in n), *a, *b, *c, single))

    def face(mat, *points):
        emit(mat, triangles(points), 0)

    def solid(mat, lo, hi):
        items = [*triangles(lo[::-1]), *triangles(hi)]
        for i in range(len(lo)):
            items += triangles([lo[i - 1], lo[i], hi[i], hi[i - 1]])
        emit(mat, items, int(not two_sided and closed(items)))

    def box(mat, x, y, z, w, d, h):

        def layer(k):
            return [(x + u, y + v, k) for u, v in [(0, 0), (w, 0), (w, d), (0, d)]]

        solid(mat, layer(z), layer(z + h))

    def ring(mat, x, y, z, r, s, h, n=8):

        def layer(k, d):
            return [(x + round(d * cos(i * 2 * pi / n)), y + round(d * sin(i * 2 * pi / n)), k)
                    for i in range(n)]

        solid(mat, layer(z, r), layer(z + h, s))

    build(face, box, ring)
    for mat, faces in meshes.items():
        Path(mat + '.stl').write_bytes(mat.encode().ljust(80, b'\0') +
                                       struct.pack('<I', len(faces)) + b''.join(faces))


def fortress(face, box, ring):
    ring('water', 0, 0, -6, 54, 54, 2, 24)
    ring('rock', 0, 0, -4, 44, 40, 6, 16)
    ring('grass', 0, 0, 2, 40, 40, 2, 16)
    for side in [-1, 1]:
        box('stone', side * 19 - 2, -16, 4, 4, 33, 12)
        box('stone', -19, side * 16 - 2, 4, 38, 4, 12)
        for i in range(-12, 13, 6):
            box('stone', side * 19 - 2, i - 1, 16, 4, 3, 3)
            box('stone', i - 1, side * 16 - 2, 16, 3, 4, 3)
        for y in [-16, 16]:
            x = 19 * side
            ring('stone', x, y, 4, 6, 6, 22)
            ring('stone', x, y, 25, 7, 7, 3)
            ring('roof', x, y, 28, 9, 0, 15)
            ring('gold', x, y, 42, 1, 1, 3, 4)
            for j in [-1, 1]:
                box('wood', x - 1, y + 6 * j - 1, 19, 2, 2, 5)
    box('stone', -9, -5, 4, 18, 18, 31)
    ring('roof', 0, 4, 35, 16, 0, 18, 4)
    box('gold', 0, 4, 51, 1, 1, 10)
    face('gold', (0, 4, 61), (10, 4, 58), (0, 4, 56))
    for x in [-6, 0, 6]:
        box('wood', x - 1, -6, 23, 2, 2, 8)
    box('wood', -5, -20, 4, 10, 3, 10)
    box('wood', -5, -48, 4, 10, 29, 1)
    for x in (-5, 5):
        for y in (-45, -36, -27):
            box('wood', x, y, -4, 1, 1, 11)
    for x, y, h in [(-24, -25, 14), (-15, -31, 11), (11, -31, 16), (19, -27, 12), (31, -7, 15),
                    (30, 5, 11), (-31, 1, 18), (-29, 9, 12), (2, 30, 14), (-8, 29, 18)]:
        box('wood', x - 1, y - 1, 4, 2, 2, 6)
        ring('forest', x, y, 7, 6, 0, h, 6)
        ring('forest', x, y, 12, 5, 0, h, 6)


def castle(two_sided=False):
    write_meshes(fortress, two_sided)


def textures():
    for k, name in enumerate(NAMES):
        pixels = bytearray()
        for y in range(32):
            for x in range(32):
                noise = ((x * 283 + y * 91 + x * y * 13) ^ (y * 113 + x * 27)) % 7
                i = [
                    0 if y % 6 == 0 or (x + 6 * (y // 6)) % 12 == 0 else 3 + noise % 3,
                    1 if y % 5 == 0 else 2 + (x + y // 5 * 3) % 6 // 2 + noise % 2,
                    5 if noise == 1 and x % 2 else 2 + noise % 2,
                    0 if x % 5 == 0 or y % 16 == 0 else 2 + noise % 3, 1 + noise % 4, 6 if
                    (x + 3 * y) % 19 < 5 and y % 5 == 1 else 2 + noise % 2, 3 + noise % 3,
                    1 + noise % 4
                ][k]
                pixels.append(1 + 7 * k + i)
        Path(name + '.tex').write_bytes(pixels)


def pack():
    header = bytearray(512)
    data = bytearray()
    for name in NAMES:
        page = Path(name + '.tex').read_bytes()
        if len(page) != 1024 or max(page) > 63: raise ValueError(name)
        data += page
    for i, name in enumerate(NAMES):
        mesh = Path(name + '.stl').read_bytes()
        n = struct.unpack_from('<I', mesh, 80)[0]
        if len(mesh) != 84 + 50 * n: raise ValueError(name)
        print(name, n)
        struct.pack_into('<III12s', header, 16 + 24 * i, 512 + len(data), len(mesh), i,
                         (name + '.stl').encode())
        data += mesh
    data.extend(bytes(-len(data) % 512))
    struct.pack_into('<4sIII', header, 0, b'STL1', len(data) + 512, 0, len(NAMES))
    image = header + data
    if len(image) > 262144: raise ValueError('scene too large')
    struct.pack_into('<I', image, 8, zlib.crc32(image[12:]))
    Path('castle.pack').write_bytes(image)
    print(len(image), 'bytes', len(image) // 512, 'sectors', hex(zlib.crc32(image[12:])))


if __name__ == '__main__':
    import sys
    # --two-sided writes the pack of the releases before back-face culling.
    if '--pack-only' not in sys.argv:
        castle('--two-sided' in sys.argv)
        textures()
    pack()
