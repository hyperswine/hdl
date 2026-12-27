#!/usr/bin/env python3
"""Requote the issue-replay result files at another cost for a cache fill.

Intent: the replay model (replay.cpp) charges eight clocks a fill, an
assumption. The board's counters measured what a fill costs
(boards/tangnano20k/spectre-mpu/README.md). The result files keep the fill
count and the IPC without fills ("hot"), so the IPC at any fill cost follows
without rerunning the traces:

    clocks(cost) = n / hot + cost * fills

`hot` is printed to four digits, so a requoted IPC is good to about three.
Where a line has cycles8, clocks(cost) = cycles8 + (cost - 8) * fills, exact.

    python3 requote.py 8 22 results.txt rv32-qos-native.txt
"""
import re, sys


def blocks(path):
    title = None
    for line in open(path):
        line = line.strip()
        if line.startswith('n='):
            head = dict(re.findall(r'(\w+)=(\d+)', line))
            rows = []
        elif line.startswith('pairs='):
            rows.append(dict(re.findall(r'(\w+)=([\d.]+)', line)))
            if len(rows) == 3:
                yield title, int(head['n']), int(head['fills']), rows
        elif line and not line.startswith(('poll=', 'hi/lo', '[')) and 'HOLDS' not in line:
            title = line


def clocks(n, fills, row, cost):
    if 'cycles8' in row:
        return int(row['cycles8']) + (cost - 8) * fills
    return n / float(row['hot']) + cost * fills


def main(argv):
    costs = [int(x) for x in argv[1:] if x.isdigit()]
    files = [x for x in argv[1:] if not x.isdigit()]
    if not costs or not files:
        sys.exit(__doc__)
    for path in files:
        print(path)
        print('  workload | instructions | fills per 1,000 | ' +
              ' | '.join(f'single IPC at {c}' for c in costs) + ' | ' +
              ' | '.join(f'dual IPC at {c}' for c in costs))
        for title, n, fills, rows in blocks(path):
            name = re.sub(r'\s*ELF SHA256.*', '', title or '?')
            cells = [f'{n / clocks(n, fills, rows[0], c):.3f}' for c in costs] + \
                    [f'{n / clocks(n, fills, rows[1], c):.3f}' for c in costs]
            print(f'  {name} | {n:,} | {1000 * fills / n:.1f} | ' + ' | '.join(cells))


if __name__ == '__main__':
    main(sys.argv)
