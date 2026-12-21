"""Build one original stream54 diorama in the current output directory."""
import argparse
from math import cos, sin, tau
from pathlib import Path

from castle import pack, textures, write_meshes


def pine(box, ring, x, y, z, h, mat='forest'):
    box('wood', x - 1, y - 1, z, 2, 2, 6)
    ring(mat, x, y, z + 4, h // 3, 0, h * 2 // 3, 6)
    ring(mat, x, y, z + h // 2, h // 4, 0, h // 2 + 3, 6)


def forest(face, box, ring):
    # Carve both banks out of the same meandering polyline.
    banks = [(-7, -47, 27), (5, -31, 44), (9, -15, 51), (-5, 2, 54), (-6, 14, 51), (10, 32, 43),
             (3, 47, 26)]
    for (x, y, w), (a, b, d) in zip(banks, banks[1:]):
        face('water', (x - 6, y, 0), (x + 6, y, 0), (a + 6, b, 0), (a - 6, b, 0))
        for s in (-1, 1):
            u, v = x + s * 6, a + s * 6
            face('rock', (u, y, 0), (v, b, 0), (v, b, 3), (u, y, 3))
            face('grass', (u, y, 3), (v, b, 3), (s * d, b, 3), (s * w, y, 3))
            face('wood', (s * w, y, 3), (s * d, b, 3), (s * d, b, -4), (s * w, y, -4))
    for x, y, w in (banks[0], banks[-1]):
        for s in (-1, 1):
            face('wood', (x + s * 6, y, -4), (x + s * 6, y, 3), (s * w, y, 3), (s * w, y, -4))
        face('water', (x - 6, y, 0), (x + 6, y, 0), (x + 6, y, -4), (x - 6, y, -4))
    # Timber footbridge and a tent with a dark entrance.
    box('wood', -15, 1, 4, 21, 8, 1)
    for y in (1, 8):
        for x in (-14, -5, 4):
            box('wood', x, y, 0, 1, 1, 10)
        box('wood', -15, y, 9, 21, 1, 1)
    for s in (-1, 1):
        face('gold', (-22, -22, 16), (-22, -6, 16), (-22 + s * 10, -6, 3), (-22 + s * 10, -22, 3))
    for y in (-22, -6):
        face('roof', (-32, y, 3), (-12, y, 3), (-22, y, 16))
    face('wood', (-28, -23, 3), (-16, -23, 3), (-22, -23, 12))
    for i in range(7):
        ring('stone', -15 + round(5 * cos(tau * i / 7)), -30 + round(5 * sin(tau * i / 7)), 3, 2, 1,
             2, 4)
    ring('roof', -15, -30, 3, 3, 0, 8, 5)
    ring('gold', -15, -32, 3, 2, 0, 5, 4)
    trees = [(-36, -30, 15), (-27, -39, 12), (16, -36, 13), (30, -34, 18), (23, -22, 23),
             (40, -16, 19), (-42, -12, 21), (-30, 1, 24), (-44, 7, 27), (-21, 13, 20),
             (-34, 22, 30), (-17, 26, 36), (-22, 39, 21), (-5, 39, 28), (0, 27, 19), (21, 38, 22),
             (27, 22, 30), (18, 11, 24), (40, 15, 19), (31, 0, 27)]
    for i, (x, y, h) in enumerate(trees):
        pine(box, ring, x, y, 3, h, 'grass' if i % 5 == 0 else 'forest')
    for x, y in [(6, -25), (11, -16), (-3, 17), (3, 28), (-1, -38)]:
        ring('rock', x, y, 0, 3, 2, 2, 5)


def cottage(face, box, x, y, z, roof='roof'):
    box('stone', x - 7, y - 6, z, 14, 12, 10)
    for side in (-1, 1):
        edge = x + side * 9
        face(roof, (edge, y - 8, z + 9), (edge, y + 8, z + 9), (x, y + 8, z + 17),
             (x, y - 8, z + 17))
        wall = y + side * 6
        face('stone', (x - 7, wall, z + 10), (x + 7, wall, z + 10), (x, wall, z + 17))
        box('gold', x + side * 7 - 1, y - 2, z + 4, 2, 4, 4)
    box('wood', x - 2, y - 8, z, 4, 3, 7)
    box('wood', x + 3, y + 2, z + 10, 3, 3, 8)
    for dx in (-5, 5):
        box('water', x + dx - 1, y - 8, z + 4, 2, 3, 3)


def circle(x, y, r, sides):
    return [(x + round(r * cos(tau * i / sides)), y + round(r * sin(tau * i / sides)))
            for i in range(sides)]


def island(face, top, rim, low, high, inner=None):
    # Draw only exposed terrain. On the mountain the lake ends at
    # the shoreline and the meadow ends inside the central peak.
    for i, a in enumerate(rim):
        b = rim[i - 1]
        if inner is None:
            face(top, (0, 0, high), (*a, high), (*b, high))
        else:
            face(top, (*a, high), (*b, high), (*inner[i - 1], high), (*inner[i], high))
        face('rock', (*a, low), (*b, low), (*b, high), (*a, high))


def village(face, box, ring):
    island(face, 'grass', circle(0, 0, 56, 16), -5, 2)
    box('rock', -4, -54, 2, 8, 106, 1)
    box('rock', -52, -6, 2, 104, 7, 1)
    for x, y, roof in [(-34, -20, 'roof'), (-15, -25, 'gold'), (19, -20, 'roof'), (35, 13, 'gold'),
                       (14, 15, 'roof'), (-32, 11, 'roof')]:
        cottage(face, box, x, y, 2, roof)
    # Windmill with four tapered sails, overlooking the village square.
    ring('stone', -13, 25, 2, 10, 6, 28, 8)
    ring('roof', -13, 25, 30, 9, 0, 10, 8)
    box('wood', -15, 15, 2, 4, 3, 9)
    for dx, dz in [(1, 2), (-2, 1), (-1, -2), (2, -1)]:

        def blade(u, v):
            return (-13 + dx * u - dz * v, 14, 25 + dz * u + dx * v)

        face('wood', blade(0, 0), blade(7, 0), blade(7, 1), blade(0, 1))
        face('stone', blade(2, 0), blade(7, 0), blade(7, -2), blade(2, -1))
    box('gold', -15, 13, 23, 4, 3, 4)
    # Planted rows, a stone fountain and a border of orchard trees.
    for i in range(6):
        box('gold', 7 + i * 3, 29, 2, 2, 12, 2)
    ring('stone', 0, -3, 3, 7, 7, 3, 8)
    ring('water', 0, -3, 6, 6, 6, 1, 8)
    ring('stone', 0, -3, 7, 2, 1, 5, 6)
    ring('water', 0, -3, 12, 3, 0, 3, 6)
    for x, y in [(-20, -40), (-39, 22), (-27, 32), (29, 31), (38, -15), (12, -37), (27, -33)]:
        box('wood', x - 1, y - 1, 2, 2, 2, 7)
        ring('forest', x, y, 7, 4, 6, 5, 6)
        ring('forest', x, y, 12, 6, 2, 6, 6)


def mountain(face, box, ring):
    # Irregular ridgelines and alternating snow tongues. Keep every
    # summit within the native frame from all eight camera angles.
    def peak(x, y, r, h, lean):
        layers = []
        for i in range(12):
            a = tau * i / 12
            radius = r - (i * 7 % 5)
            snow = h * (61 + (i * 13 % 25)) // 100

            def point(d, z):
                return (x + round(d * cos(a)) + lean * z // h, y + round(d * sin(a)), z)

            layers.append((
                point(radius, 1),
                point(radius * 0.59, h // 3 + i % 4),
                point(radius * (h - snow) / h, snow),
            ))
        for i, (a, b, c) in enumerate(layers):
            d, e, f = layers[i - 1]
            face('rock', d, a, b, e)
            face('rock', e, b, c, f)
            face('stone', f, c, (x + lean, y, h))

    shore = circle(0, 11, 39, 16)
    island(face, 'water', circle(0, 0, 54, 16), -6, 1, shore)
    island(face, 'grass', shore, 1, 3, circle(0, 12, 19, 16))
    peak(-25, 11, 22, 38, -4)
    peak(22, 15, 24, 43, 5)
    peak(0, 12, 31, 58, -2)
    # Cascade down the near ridge, then a short outflow to the lake.
    for x, y, z, w in [(-2, -7, 24, 4), (0, -12, 17, 5), (1, -16, 10, 6), (1, -20, 4, 7)]:
        box('water', x - w // 2, y, 3, w, 6, z - 3)
    box('water', -2, -29, 3, 7, 10, 1)
    box('stone', -3, -30, 1, 9, 2, 2)
    ring('grass', -24, -25, 1, 15, 14, 3, 10)
    cottage(face, box, -24, -24, 4)
    box('wood', -26, -48, 2, 5, 12, 2)
    box('gold', -25, -47, 4, 2, 2, 4)
    for x, y, h in [(24, -13, 15), (16, -17, 11), (28, -8, 20), (32, -13, 11), (-32, -15, 17),
                    (-15, -12, 13), (-36, -7, 15), (8, 36, 10), (-9, 33, 13)]:
        pine(box, ring, x, y, 3, h)
    for x, y, r in [(15, -40, 4), (24, -32, 3), (38, -26, 5), (-10, -40, 3)]:
        ring('rock', x, y, 1, r, r - 2, r, 6)


if __name__ == '__main__':
    scenes = {f.__name__: f for f in (forest, village, mountain)}
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('scene', choices=scenes)
    parser.add_argument('--two-sided', action='store_true',
                        help='draw every facet from both sides, as before back-face culling')
    args = parser.parse_args()
    name = args.scene
    write_meshes(scenes[name], args.two_sided)
    textures()
    if name == 'mountain':
        # Repurpose the masonry page for snow, with occasional blue shadows.
        Path('stone.tex').write_bytes(
            bytes(55 if (x + 7 * y) % 37 == 0 else 7 for y in range(32) for x in range(32)))
    pack()
