"""Terra II Blackpine, turn 6. Build a rotating 1024x600 diorama for the scene monitor.

Intent: a Terra II board that exercises the world-space renderer with no
game logic, HUD, weather or animation. Ported from the stream54 experiment
(branch `experiments`, boards/tangnano20k/gpu/scene/terra2.py); the geometry
and textures are unchanged.

Source is the Empire vs Angels position in the sixth saved board snapshot.
The five lanes and the faction rows map to a 16-unit grid. Negative world
Y is the near side. Textures and low-detail models target the 8-page GPU.
Run in a scratch directory. The standard STL packer writes castle.pack,
the name client.py uploads. See "Terra II Blackpine" in
boards/tangnano20k/spectre-mpu/README.md for the board measurements.
"""
from pathlib import Path
from castle import NAMES, write_meshes, pack

# Selected canopy centers and heights from Blackpine at 150 milli-units per
# grid unit. Thin the outer banks by spacing, keeping the central lanes free.
TREES = [
    (57, 39, 12),
    (53, 17, 11),
    (51, -49, 10),
    (57, -16, 9),
    (52, -28, 10),
    (-56, 39, 12),
    (-52, 17, 11),
    (-49, -49, 10),
    (-55, -15, 9),
    (-59, -37, 10),
    (-51, -29, 11),
    (-44, 51, 7),
    (46, 35, 10),
    (-48, -16, 5),
    (-59, 48, 6),
    (52, 30, 11),
    (-43, -43, 5),
    (58, 26, 11),
    (-48, 42, 5),
    (50, 13, 7),
    (57, -49, 10),
    (54, 44, 6),
    (-57, 24, 10),
    (-52, -37, 10),
    (-43, -27, 5),
    (-51, 48, 9),
    (47, -12, 11),
    (49, 54, 6),
    (56, -24, 9),
    (-52, 10, 10),
    (49, 40, 7),
    (51, 23, 9),
    (-56, -30, 9),
    (59, -37, 6),
]
# The eight visible pieces, with zero-based columns from board.fpr.
PIECES = [
    ('emp_levy', 0, 1, 0),
    ('emp_storm', 0, 1, 2),
    ('emp_fwddepot', 0, 2, 0),
    ('emp_fwddepot', 0, 2, 2),
    ('emp_fwddepot', 0, 2, 3),
    ('ang_presordr', 1, 1, 0),
    ('ang_dominion', 1, 1, 1),
    ('ang_vanguard', 1, 2, 2),
]
S, R, TILE, W, F, WATER, G, IRON = NAMES


def bake(detailed):
    # The hardware generates UVs from world coordinates. Each 16x16 slot
    # repeats a 32x32 page. Bake the seams, corner pins and inset into it.
    pages = [bytearray() for _ in NAMES]
    for v in range(32):
        for u in range(32):
            n = (u * 19 + v * 31 + (u ^ (v * 5)) * 13 + u * v) % 17
            x, y = abs(u - 16), abs(v - 16)
            k = max(x, y)
            tile = 30 + (n == 1) + (k < 12)
            if k >= 15: tile = 29
            if k == 14: tile = 34 if u < 3 or v > 29 else 30
            if min(x, y) >= 12 and k <= 14: tile = 35 if detailed else 45
            if x + y == 6 or (k == 10 and min(x, y) < 2): tile = 33
            colors = [
                3 + (n < 5) if v % 8 else 2,
                9 if v % 7 == 0 else 11 + (n < 6),
                tile,
                22 if v % 4 == 0 else 24 + (n < 6),
                16 + (n < 5) if n > 1 else 32,
                42 if (u + 3 * v) % 15 < 5 and v % 4 == 1 else 37 + (n < 6),
                46 + (n < 5),
                51 + (n < 4),
            ]
            if detailed:
                # Reduce high-frequency noise on the smaller features.
                colors[4] = 16 + (n == 3) + (n == 9) if n != 0 else 31
                colors[0] = 4 + (n < 2) - (v % 9 == 0)
                colors[1] = 11 + (n < 2) - (v % 7 == 0)
                colors[6] = 46 + (n < 3)
                colors[7] = 51 + (n == 1)
            for page, color in zip(pages, colors):
                page.append(color)
    for name, page in zip(NAMES, pages):
        Path(name + '.tex').write_bytes(page)


def blackpine(face, box, ring, detailed, balanced, split):
    ground = 12

    def rect(m, x, y, z, w, d):
        face(m, (x, y, z), (x + w, y, z), (x + w, y + d, z), (x, y + d, z))

    # Partition the ground rather than shade multiple overlapping layers.
    # Both banks include a supply road and a raised rear HQ.
    for s in [-1, 1]:
        for x in range(-40, 40, 16):
            for y in (16, 32):
                rect(TILE, x, s * y - 8, ground, 16, 16)
        for x in [-62, 40]:
            for y in (16, 32):
                rect(F, x, s * y - 8, ground, 22, 16)
        for x in (-62, -31, 0, 31):
            rect(F, x, min(s * 40, s * 58), ground, 31, 18)
            rect(F, x, min(s * 5, s * 8), ground, 31, 3)
            rect(WATER, x, -5 if s < 0 else 0, ground, 31, 5)
        if split:
            # Subdivide the same rim and supply road as the long-edge
            # version, with identical dimensions, materials and trees.
            for x in range(-38, 38, 19):
                rect(W, x, s * 42 - 1, ground + 1, 19, 2)
            for x in range(-62, 62, 31):
                box(IRON, x, 58 if s == 1 else -59, 6, 31, 1, 6)
            for y in range(-58, 58, 29):
                box(IRON, 62 if s == 1 else -63, y, 6, 1, 29, 6)
        elif balanced:
            # Keep diagonal bounding boxes local. The old 124-unit rim
            # spent most of its scan time rejecting empty pixels.
            for x in range(-38, 38, 19):
                rect(W, x, s * 42 - 1, ground + 1, 19, 2)
            for a, b in zip([-62, -31, 0, 31], [-31, 0, 31, 62]):
                face(IRON, (a, s * 58, 6), (b, s * 58, 6), (b, s * 58, 12), (a, s * 58, 12))
            for a in range(-58, 58, 29):
                face(IRON, (s * 62, a, 6), (s * 62, a + 29, 6), (s * 62, a + 29, 12),
                     (s * 62, a, 12))
        else:
            rect(W, -38, s * 42 - 1, ground + 1, 76, 2)
            box(IRON, -62, 58 if s == 1 else -59, 6, 124, 1, 6)
            box(IRON, 62 if s == 1 else -63, -58, 6, 1, 116, 6)
        for x in (-31, 30):
            box(W, x - 3, s * 49 - 3, 12, 6, 6, 3)
            ring(F, x, s * 49, 15, 5, 0, 8, 4)
    for x in (-32, 0, 32):
        box(W, x - 5, -8, 13, 10, 16, 1)
        for dx in [-5, 4]:
            box(W, x + dx, -8, 14, 1, 16, 1)
            for y in (-7, 6):
                box(S, x + dx, y, 14, 1, 1, 3)
    for x, y, h in TREES:
        if detailed:
            # Two small closed cones, one triangle for the trunk.
            face(W, (x - 1, y, 12), (x + 1, y, 12), (x, y, 18))
            ring(TILE, x, y, 14, 4, 0, h * 2 // 3, 4 if balanced else 5)
            ring(F, x, y, 14 + h // 3, 3, 0, h * 2 // 3, 4 if balanced else 5)
            continue
        # Crossed silhouettes preserve coverage from the whole orbit.
        for a, b in [(1, 0), (0, 1)]:
            for r, z in [(4, 13), (3, 13 + h // 3)]:
                face(F, (x - r * a, y - r * b, z), (x + r * a, y + r * b, z),
                     (x, y, z + h * 2 // 3))
            face(W, (x - a, y - b, 12), (x + a, y + b, 12), (x, y, 17))

    if detailed:
        for d in [-1, 1]:
            for x, y, r in [(48, 6, 3), (42, 7, 2), (23, 6, 2), (15, 6, 1), (-19, 6, 2),
                            (-57, 6, 3)]:
                ring(IRON, d * x, d * y, 12, r, 0, r + 1, 5)
            for x, y in [(23, 53), (37, 50), (18, 48), (-37, 48), (-21, 51), (-29, 54)]:
                ring(TILE, d * x, d * y, 12, 4, 0, 9, 5)
            for x in [-32, 0, 32]:
                for y in [1, 5]:
                    rect(S, x - 4, d * y, 15, 8, 1)
            for x in ([] if balanced else [-53, -34, -15, 4, 23, 42]):
                box(G, x, d * 58, 11, 7, 1, 1)

    def standard(x, y, z, cloth):
        box(W, x, y, z, 1, 1, 12)
        face(cloth, (x, y, z + 12), (x + 7, y, z + 10), (x, y, z + 7))
        box(G, x, y, z + 12, 1, 1, 1)

    # Imperial camp with two barracks, rolled wire and motor pool.
    box(IRON, -14, -56, 12, 28, 14, 1)
    for x in (-9, -2):
        box(S, x - 3, -55, 13, 6, 9, 4)
        box(R, x - 3, -55, 17, 6, 9, 1)
        box(G, x - 1, -46, 13, 2, 1, 3)
        if detailed:
            for dx in [-2, 2]:
                box(IRON, x + dx, -50, 18, 1, 3, 1)
    for y in (-53, -47):
        box(IRON, 4, y - 2, 13, 8, 4, 2)
        box(W, 4, y - 2, 15, 5, 4, 2)
        box(R, 10, y - 2, 15, 2, 4, 2)
    for x in [-12, 4]:
        box(S, x, -44, 13, 8, 1, 2)
    standard(1, -54, 13, R)

    # Sanctuary gate and the twin ministry towers.
    box(S, -13, 43, 12, 26, 13, 1)
    for x in (-7, 7):
        box(S, x - 3, 45, 13, 6, 8, 9)
        ring(G, x, 49, 22, 5, 0, 7, 4)
        box(G, x - 1, 44, 15, 2, 1, 5)
        if detailed:
            for dx in [-3, 2]:
                box(G, x + dx, 44, 13, 1, 1, 10)
            box(G, x, 49, 28, 1, 1, 4)
    box(S, -5, 46, 19, 10, 5, 3)
    box(G, -2, 45, 20, 4, 1, 3)
    standard(0, 51, 22, G)

    def troop(x, y, coat, trim, direction):
        box(IRON, x - 1, y - 1, 13, 2, 2, 4)
        box(coat, x - 2, y - 1, 17, 4, 3, 4)
        box(trim, x - 1, y - 1, 21, 2, 2, 2)
        box(IRON, x + 2, y - 2, 18, 1, 5, 1)
        box(trim, x - 1, y + direction, 19, 2, 1, 1)
        if detailed:
            box(IRON, x - 2, y - 1, 13, 1, 2, 4)
            box(G, x - 1, y - 2, 21, 2, 1, 1)
            box(coat, x - 2, y - 1, 22, 4, 2, 1)

    for name, side, row, column in PIECES:
        x, y = (column - 2) * 16, (1 if side else -1) * row * 16
        paint = G if side else R
        box(paint, x - 5, y - 5, 12, 10, 10, 1)
        if name == 'emp_fwddepot':
            box(IRON, x - 5, y - 4, 13, 10, 8, 5)
            box(S, x - 4, y - 3, 18, 8, 6, 1)
            box(R, x - 2, y - 2, 19, 4, 3, 2)
            for dx in [-5, 3]:
                box(R, x + dx, y - 5, 13, 2, 10, 5)
            box(W, x - 1, y + 4, 13, 2, 1, 3)
            if detailed:
                for dx in [-4, 3]:
                    box(G, x + dx, y - 3, 18, 1, 6, 1)
                box(IRON, x - 1, y - 5, 14, 2, 1, 3)
        elif name == 'emp_storm':
            for dx in (-3, 3):
                troop(x + dx, y - dx // 2, R, S, 1)
        elif name == 'emp_levy':
            troop(x, y, R, IRON, 1)
        elif name == 'ang_dominion':
            for dx in (-5, 3):
                for dy in (-4, 2):
                    box(S, x + dx, y + dy, 13, 2, 3, 6)
            box(S, x - 4, y - 4, 19, 8, 8, 2)
            box(G, x - 3, y - 3, 21, 6, 6, 3)
            if detailed:
                for dx in (-3, 3):
                    for dy in (-3, 3):
                        ring(G, x + dx, y + dy, 21, 1, 0, 7, 4)
            else:
                box(IRON, x - 1, y - 9, 22, 2, 7, 1)
            ring(S, x, y, 24, 3, 0, 5, 4)
        elif name == 'ang_presordr':
            ring(S, x, y + 1, 13, 4, 2, 7, 6)
            box(G, x - 1, y, 20, 2, 2, 3)
            box(S, x - 2, y - 4, 13, 4, 2, 4)
            ring(G, x, y - 3, 17, 2, 1, 3, 5)
        elif name == 'ang_vanguard':
            troop(x, y, S, G, -1)
            for d in [-1, 1]:
                face(G, (x, y + 1, 17), (x + 6 * d, y + 2, 23), (x, y + 1, 20))
        else:
            raise ValueError(name)


if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument('--compact', action='store_true', help='crossed trees and fewer props')
    modes.add_argument('--long-edges',
                       action='store_true',
                       help='keep the long rim and roads intact')
    modes.add_argument('--split', action='store_true', help='divide long edges with full detail')
    args = parser.parse_args()
    detailed = not args.compact
    balanced = detailed and not args.long_edges and not args.split
    write_meshes(lambda face, box, ring: blackpine(face, box, ring, detailed, balanced, args.split))
    bake(detailed)
    pack()
