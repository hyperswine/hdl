"""List the logic that stands before and after block RAMs and multipliers.

nextpnr's timing estimate covers register-to-register paths only. A path that
ends at a block RAM, distributed RAM or multiplier pin, or starts at one, is placed and routed
without a timing goal and is left out of the estimate, so it can be the
slowest path of a build that "passes". This tool counts the logic levels on
those paths in the synthesised netlist. It gives no delays: a deep path here
is a candidate for a register, and a shallow one is safe on any placement.

    python3 tools/spectre-mpu/hidden_paths.py build/spectre-mpu/qos

Reads mapped.json, which build.sh leaves in the build folder. A level is one
LUT, one wide-mux stage or one entry into a carry chain; a step along a carry
chain counts as a tenth.
"""
import argparse
import collections
import json
import re
from pathlib import Path

HARD = {'SP', 'SPX9', 'DPB', 'DPX9B', 'SDPB', 'SDPX9B', 'MULT18X18', 'MULT9X9', 'MULT36X36',
        'MULTALU18X18', 'MULTADDALU18X18', 'ALU54D', 'pROM', 'pROMX9',
        # Distributed RAM too (found 2026-12-27 with a probe design: a
        # register, a RAM16SDP4 read and a LUT in front of a register did
        # not appear in nextpnr's report at all).
        'RAM16SDP1', 'RAM16SDP2', 'RAM16SDP4', 'RAM16S1', 'RAM16S2', 'RAM16S4', 'ROM16'}
CLOCKS = {'CLK', 'CLKA', 'CLKB'}


def owner(name):
    """The part of the design a netlist name belongs to."""
    m = re.match(r'(soc\.[A-Za-z0-9_]+(?:\.[A-Za-z0-9_]+)?)', name)
    text = (m.group(1) if m else name[:28]).replace('soc.', '')
    return re.sub(r'_(DFF|LUT|ALU|MUX|SP|DPX|SDPX|MULT)\w*$', '', text)[:30]


def load(path):
    modules = json.loads(Path(path).read_text())['modules']
    top = max(modules.values(), key=lambda m: len(m.get('cells', {})))
    driver = {}   # net bit -> (cell name, port)
    cells = top['cells']
    for name, cell in cells.items():
        for port, bits in cell.get('connections', {}).items():
            if cell.get('port_directions', {}).get(port) == 'output':
                for bit in bits:
                    if isinstance(bit, int):
                        driver[bit] = (name, port)
    return cells, driver


def census(cells, driver, only_hard=False):
    """Depth of logic behind every net bit, and the register it starts at.
    With only_hard, only paths that start at a block RAM or multiplier count."""
    depth = {}
    open_bits = set()

    def inputs_of(bit):
        name, port = driver[bit]
        cell = cells[name]
        kind = cell['type']
        if not (kind.startswith('LUT') or kind.startswith('MUX2_') or kind == 'ALU'):
            return None, ('RAM ' if kind in HARD else '') + owner(name)
        return [(0.1 if kind == 'ALU' and p == 'CIN' else 1.0, x)
                for p, bits in cell['connections'].items()
                if cell['port_directions'].get(p) == 'input' for x in bits
                if isinstance(x, int) and x in driver], None

    def behind(bit):
        """(levels, start) of the deepest path that ends at this net bit."""
        if not isinstance(bit, int) or bit not in driver:
            return (-1000.0, 'none') if only_hard else (0.0, 'constant or pad')
        stack = [bit]
        while stack:
            b = stack[-1]
            if b in depth:
                stack.pop()
                continue
            inputs, start = inputs_of(b)
            if inputs is None:
                depth[b] = (0.0, start) if start.startswith('RAM ') or not only_hard else (-1000.0, start)
                stack.pop()
                continue
            # A bit met again while still open closes a combinational loop.
            waiting = [x for _, x in inputs if x not in depth and x not in open_bits]
            if waiting and b not in open_bits:
                open_bits.add(b)
                stack.extend(waiting)
                continue
            best = (-1000.0, 'none') if only_hard else (0.0, 'constant or pad')
            for step, x in inputs:
                levels, start = depth.get(x, (-1000.0 if only_hard else 0.0, 'loop'))
                if levels + step > best[0]:
                    best = (levels + step, start)
            depth[b] = best
            open_bits.discard(b)
            stack.pop()
        return depth[bit]

    return behind


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('build', type=Path, help='a build folder holding mapped.json')
    parser.add_argument('--least', type=float, default=2, help='leave out paths shallower than this')
    args = parser.parse_args()
    cells, driver = load(args.build / 'mapped.json')
    behind = census(cells, driver)

    into = collections.defaultdict(lambda: (0.0, '', 0))
    for name, cell in cells.items():
        if cell['type'] not in HARD:
            continue
        for port, bits in cell['connections'].items():
            if cell['port_directions'].get(port) != 'input' or port in CLOCKS:
                continue
            for bit in bits:
                levels, start = behind(bit)
                key = (owner(name), cell['type'], port)
                old = into[key]
                into[key] = (max(old[0], levels), start if levels >= old[0] else old[1], old[2] + 1)
    print('logic before a block RAM or multiplier pin (levels, pins, cell, pin, deepest path starts at):')
    for (who, kind, port), (levels, start, pins) in sorted(into.items(), key=lambda kv: -kv[1][0]):
        if levels >= args.least:
            print(f'  {levels:5.1f}  x{pins:<4} {kind:<10} {who:<30} {port:<8} from {start}')

    out = collections.defaultdict(lambda: (0.0, 0))
    behind = census(cells, driver, only_hard=True)
    for name, cell in cells.items():
        kind = cell['type']
        if not (kind.startswith('DFF') or kind in HARD):
            continue
        for port, bits in cell['connections'].items():
            if cell['port_directions'].get(port) != 'input' or port in CLOCKS:
                continue
            for bit in bits:
                levels, start = behind(bit)
                if start.startswith('RAM ') and levels >= 0:
                    key = (start[4:], owner(name) + (' (RAM)' if kind in HARD else ''))
                    old = out[key]
                    out[key] = (max(old[0], levels), old[1] + 1)
    print('\nlogic after a block RAM or multiplier output (levels, ends, from, to):')
    for (start, end), (levels, ends) in sorted(out.items(), key=lambda kv: -kv[1][0]):
        if levels >= args.least:
            print(f'  {levels:5.1f}  x{ends:<4} {start:<30} -> {end}')


if __name__ == '__main__':
    main()
