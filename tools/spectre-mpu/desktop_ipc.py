"""Aggregate the four QOS retained-test QLink logs from a counter build.

Use one capture per script, in launch, Files, Clock, drag order. A single
concatenation also works. Reject incomplete samples and display errors. The
first sample includes boot, so also show the interval after first present.
"""
import argparse
from collections import Counter
from pathlib import Path
import re


def values(line):
    return {k: int(v) for k, v in re.findall(r'(\w+)=(\d+)', line)}


def counters(line):
    record = values(line)
    required = {'fetch', 'data', 'wclk', 'split'}
    if not required.issubset(record):
        raise ValueError('incomplete hardware counters')
    return record


def collect(lines):
    whole, interactive, main = Counter(), Counter(), Counter()
    # An intact prefix is still an invalid benchmark if a script failed.
    expected = iter([
        'trial live=1 geometry=3', 'rows first',
        'rows last', 'rows first', 'rows last', 'rows first',
        'headers 148,108,573 164,93,573', 'headers 148,108,573 164,93,617',
        'headers 164,93,617 328,144,573', 'headers 164,93,617 148,108,573',
    ])
    target = next(expected)
    reports = 0
    sample = row = None
    for line in lines:
        if line.strip() == target:
            target = next(expected, None)
        if re.search(r'misses=[1-9]|PANIC|\[ERR\]|timed out|qhost:', line):
            raise ValueError(line.strip())
        if line.startswith('st where all '):
            if sample is not None:
                raise ValueError('counter record without a presentation')
            sample = counters(line)
            if not sample.get('clocks') or not sample.get('instr'):
                raise ValueError('invalid counter record')
        elif line.startswith('st row='):
            if row is not None or sample is None:
                raise ValueError('unexpected actor row')
            row = values(line)
        elif line.startswith('st where row='):
            detail = counters(line)
            if row is None or row['row'] != detail['row']:
                raise ValueError('mismatched actor counters')
            if row['pid'] == 1 and row['role'] != 3 and row['row'] != 0:
                main.update({k: row[k] for k in ('clocks', 'instr')})
                main.update(detail)
            row = None
        elif line.startswith('hud presented '):
            if sample is None or row is not None or values(line).get('misses') != 0:
                raise ValueError('incomplete presentation')
            whole.update(sample)
            if reports:
                interactive.update(sample)
            reports += 1
            sample = None
    if row is not None or sample is not None or reports < 2 or not main['instr']:
        raise ValueError('missing reports or Main counters')
    if target is not None:
        raise ValueError(f'missing desktop action: {target}')
    return reports, whole, interactive, main


def budget(d):
    """Cycles needed for 0.5 IPC at fixed work. Starve and data are distinct states."""
    gap = max(0, d['clocks'] - 2 * d['instr'])
    # Write clocks already count as data. Never subtract them twice.
    stalls = d['fetch'] + d['data']
    share = f"{gap / stalls:.1%}" if stalls else "n/a"
    return (f"save {gap:,} clocks for 0.5 IPC ({gap / d['clocks']:.1%} of elapsed, "
            f"{share} of fetch starvation + data clocks at fixed work)")


def summary(d):
    n, c = d['instr'], d['clocks']
    return (f"{n} instructions / {c} clocks = {n/c:.4f} IPC, {c/n:.3f} CPI, "
            f"starved {d['fetch']/n:.3f}, data {d['data']/n:.3f}, "
            f"writing {d['wclk']/n:.3f}, flushes/1k {1000*d['split']/n:.2f}")


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--budget', action='store_true',
                        help='show the cycle reduction needed for 0.5 IPC at fixed instruction count')
    parser.add_argument('logs', type=Path, nargs='+')
    args = parser.parse_args()
    reports, whole, interactive, main = collect(
        line for path in args.logs for line in path.read_text().splitlines())
    print(reports, 'presentations')
    for name, totals in [('All', whole), ('After first presentation', interactive), ('Main', main)]:
        print(name, summary(totals))
        if args.budget:
            print('  ', budget(totals))
