"""Generate a textured lighthouse harbor with progressively busier quays."""
from math import cos, sin, tau
from pathlib import Path
import argparse
from castle import NAMES, pack, write_meshes


def atlas():
    # Projected wall V is -2*z modulo 32. The two halves of the facade
    # pages hold different treatments for the shopfront and upper storey.
    for material, name in enumerate(NAMES):
        tex = bytearray()
        for v in range(32):
            for u in range(32):
                grain = (u * 19 + v * 73 + (v * u ^ (u + v))) % 11
                light = int(grain < 4)
                pane = u % 12 in (2, 3, 5, 6) and v % 16 in (4, 5, 6, 8, 9, 10)
                glass = (42 if v < 16 else 46) if pane else 0
                colors = [
                    glass or (2 if v % 16 in (0, 15) else (6 if v < 16 else 4) + light),
                    8 if v % 5 == 0 else 10 + (u + (v // 5) * 4) % 8 // 3 + light,
                    (16 if grain < 2 else 18 + light) if v < 16 else
                    (21 if grain == 8 else 17 + light),
                    22 if u % 7 == 0 or v % 16 == 0 else 24 + grain % 3,
                    30 + (u // 3 + v // 4 + grain) % 4,
                    42 if (u + 3 * v) % 17 < 6 and v % 6 == 2 else 38 + light,
                    glass or (43 if v % 16 == 0 else (47 if v < 16 else 45) + light),
                    50 if v % 5 == 0 or (u + 5 * (v // 5)) % 10 == 0 else 52 + grain % 3,
                ]
                tex.append(colors[material])
        Path(name + '.tex').write_bytes(tex)


def harbor(face, box, ring, detail):
    # Triangulate water from the centre to keep triangle bounds local.
    rim = [(round(62 * cos(tau * i / 24)), round(62 * sin(tau * i / 24))) for i in range(24)]
    for i, a in enumerate(rim):
        b = rim[i - 1]
        face('water', (0, 0, 0), (*a, 0), (*b, 0))
        face('water', (*a, 0), (*b, 0), (*b, -4), (*a, -4))
    ring('rock', 0, 0, 0, 22, 19, 5, 12)
    ring('grass', 0, 0, 5, 19, 18, 2, 12)
    for j in range(5):
        ring('roof' if j % 2 else 'stone', 0, 0, 7 + 7 * j, 11 - j, 10 - j, 7, 10)
    ring('wood', 0, 0, 42, 9, 9, 2, 12)
    ring('gold', 0, 0, 44, 6, 6, 7, 10)
    ring('roof', 0, 0, 51, 8, 0, 8, 10)
    box('gold', -1, -1, 58, 2, 2, 5)
    box('wood', -4, -31, 2, 8, 18, 2)
    for x, y in [(-12, -8), (13, -4), (10, 11), (-9, 12)]:
        ring('forest', x, y, 7, 4, 0, 13, 6)
    # Each dock has an island and a two-storey building. Place successive
    # features on opposite sides of the bay to spread work across the bins.
    for k in range(16):
        i = int(f'{k:04b}'[::-1], 2)
        angle = tau * i / 16
        r = 44 if i % 2 else 48
        x, y = round(r * cos(angle)), round(r * sin(angle))
        h = 9 + (i * 7) % 10
        ring('rock', x, y, 0, 10, 9, 4, 8)
        box('stone' if i % 3 else 'gold', x - 6, y - 5, 4, 12, 10, h)
        ring('roof' if i % 4 else 'forest', x, y, h + 4, 11, 0, 8, 4)
        if k < detail:
            box('wood', x - 2, y - 6, 4, 4, 2, 6)
            box('rock', x + 2, y + 1, h + 7, 2, 2, 6)
            box('wood', x - 6, y - 10, 3, 12, 5, 1)
            for dx in (-5, 4):
                box('wood', x + dx, y - 10, 0, 1, 1, 6)
        if k + 16 < detail:
            box('wood', x - 8, y - 1, 4, 2, 2, 6)
            ring('forest', x - 7, y, 8, 4, 0, 12, 6)
            ring('forest', x - 7, y, 13, 3, 0, 11, 6)
            box('gold', x - 1, y - 1, h + 11, 1, 1, 5)
            face('roof', (x, y, h + 16), (x + 6, y, h + 14), (x, y, h + 12))
        if k + 32 < detail:
            # Small sailing boats with two cloth panels and a brass finial.
            bx, by = round(29 * cos(angle)), round(29 * sin(angle))
            box('wood', bx - 5, by - 2, 0, 10, 4, 3)
            box('wood', bx, by, 3, 1, 1, 13)
            box('gold', bx, by, 16, 1, 1, 1)
            face('stone', (bx, by, 5), (bx, by, 16), (bx - 5, by, 5))
            face('roof', (bx + 1, by, 5), (bx + 1, by, 13), (bx + 5, by, 5))
        if k + 48 < detail:
            for dx in (-5, 4):
                box('gold', x + dx, y - 6, h, 1, 2, 3)
                box('wood', x + dx, y - 7, h - 1, 1, 3, 1)
            box('roof', x - 6, y - 8, h + 2, 12, 3, 1)
        if k + 64 < min(detail, 75):
            for dx in (-4, 3):
                box('wood', x + dx, y + 5, 4, 2, 2, h + 1)
                box('gold', x + dx, y + 5, h + 5, 2, 2, 2)

    if detail == 76:
        # Three shipping crates and five signal pennants on the tallest masts.
        for x, y in [(-3, -29), (0, -26), (-3, -22)]:
            box('wood', x, y, 4, 3, 3, 3)
        for j in (0, 3, 6, 9, 12):
            a = tau * j / 16
            x, y = round(29 * cos(a)), round(29 * sin(a))
            face('gold' if j % 2 else 'roof', (x, y, 17), (x - 4, y, 16), (x, y, 15))


if __name__ == '__main__':
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('detail', type=int, choices=range(77), metavar='0..76')
    level = cli.parse_args().detail
    write_meshes(lambda f, b, r: harbor(f, b, r, level))
    atlas()
    pack()
