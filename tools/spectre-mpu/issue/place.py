"""Intent: choose whole-line text padding from placement.cpp's RV32 sweep.
Anchor the data sections independently. Always replay the linked image.
"""
import argparse
import csv
from pathlib import Path

def choose(rows, budget):
    costs = {int(r["shift_bytes"]): int(r["fills"]) for r in rows}
    if len(rows) != 256 or set(costs) != set(range(0,8192,32)) or min(costs.values()) < 0:
        raise ValueError("expected a complete sweep of 256 cache indices")
    if budget < 0:
        raise ValueError("negative padding budget")
    return min((cost, pad) for pad, cost in costs.items() if pad <= budget)

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sweep",type=Path)
    parser.add_argument("template",type=Path)
    parser.add_argument("output",type=Path)
    parser.add_argument("--budget",type=int,required=True)
    args=parser.parse_args()
    with args.sweep.open() as f:
        fills,pad=choose(list(csv.DictReader(f)),args.budget)
    script=args.template.read_text()
    if script.count("@TEXT_PAD@") != 1:
        parser.error("place one @TEXT_PAD@ after the fixed entry stub")
    args.output.write_text(script.replace("@TEXT_PAD@",str(pad)))
    print(f"pad={pad} predicted_fills={fills}")

if __name__ == "__main__":
    main()
