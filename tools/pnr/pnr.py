#!/usr/bin/env python3
"""Unified Place-and-Route CLI for GW2A-18C (Tang Nano 20K).

Supports three selectable P&R flows:
  - standalone (default): Yosys JSON + .cst -> custom packer/placer (`packer.py`)
    -> custom PathFinder router (`router.py`) -> optional `gowin_pack` (zero nextpnr).
  - hybrid: custom macro placer (`placer.py`) -> `nextpnr-himbaechel` CLB place
    -> custom PathFinder router (`router.py`) -> optional `gowin_pack`.
  - nextpnr: `nextpnr-himbaechel` -> optional `gowin_pack`.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Dict, Optional, Tuple

_THIS_DIR = Path(__file__).resolve().parent
if str(_THIS_DIR) not in sys.path:
    sys.path.insert(0, str(_THIS_DIR))
if str(_THIS_DIR.parent) not in sys.path:
    sys.path.insert(0, str(_THIS_DIR.parent))

from pnr import gw2a18c, packer, placer  # noqa: E402
from pnr.rrg import GW2A18CRRG, ensure_apycula_importable  # noqa: E402
from pnr.router import route_netlist  # noqa: E402
from pnr.sta import load_nextpnr_timing  # noqa: E402


_HCLK_RE = re.compile(r"HCLK_OUT([0-3])")


def _find_tool(name: str) -> str:
    found = shutil.which(name)
    if found:
        return found
    candidates = [
        os.environ.get("OSS_CAD_SUITE", ""),
        "/Users/jasonqin/Documents/Libs/oss-cad-suite",
    ]
    for base in candidates:
        if not base:
            continue
        p = Path(base) / "bin" / name
        if p.is_file() and os.access(p, os.X_OK):
            return str(p)
    raise FileNotFoundError(f"Could not locate '{name}' in PATH or OSS_CAD_SUITE")


def _update_oser_fclk_attrs(routed: dict) -> None:
    """Sync OSER10 IOLOGIC_FCLK attribute to the exact HCLK_OUT* wire used by the router."""
    top = next(iter(routed.get("modules", {}).values()))
    cells = top.get("cells", {})
    netnames = top.get("netnames", {})

    routing_by_bit: Dict[int, str] = {}
    for ndata in netnames.values():
        rstr = ndata.get("attributes", {}).get("ROUTING", "")
        if not rstr:
            continue
        for b in ndata.get("bits", []):
            if isinstance(b, int):
                routing_by_bit[b] = rstr

    for cell in cells.values():
        if cell.get("type") != "OSER10":
            continue
        fclk_bits = cell.get("connections", {}).get("FCLK", [])
        if not fclk_bits or not isinstance(fclk_bits[0], int):
            continue
        rstr = routing_by_bit.get(fclk_bits[0], "")
        if not rstr:
            continue
        # Prefer the HCLK_OUT* wire in the OSER10's own tile if present.
        bel = cell.get("attributes", {}).get("NEXTPNR_BEL", "")
        tile_prefix = bel.split("/", 1)[0] + "/" if "/" in bel else ""
        chosen: Optional[str] = None
        if tile_prefix:
            m = re.search(re.escape(tile_prefix) + r"(HCLK_OUT[0-3])", rstr)
            if m:
                chosen = m.group(1)
        if chosen is None:
            m = _HCLK_RE.search(rstr)
            if m:
                chosen = f"HCLK_OUT{m.group(1)}"
        if chosen is not None:
            cell.setdefault("attributes", {})["IOLOGIC_FCLK"] = chosen


def run_standalone(
    json_path: Path,
    cst_path: Path,
    out_path: Path,
    *,
    engine: str = "auto",
    max_iters: int = 30,
    placed_out: Optional[Path] = None,
    compare_timing: Optional[Path] = None,
) -> Tuple[int, dict]:
    """Run full standalone pack + place + PathFinder route + C8/I7 STA."""
    ensure_apycula_importable()
    t0 = time.perf_counter()

    with json_path.open() as f:
        yosys_netlist = json.load(f)

    placed, pstats = packer.pack_and_place(yosys_netlist, cst_path)
    if placed_out is not None:
        placed_out.parent.mkdir(parents=True, exist_ok=True)
        with placed_out.open("w") as f:
            json.dump(placed, f)

    print(
        f"Standalone pack+place: {pstats.total_cells} cells "
        f"(LUT={pstats.lut_count}, DFF={pstats.dff_count}, ALU={pstats.alu_count} in {pstats.alu_chains} chains, "
        f"MUX={pstats.mux_count}, DSP={pstats.dsp_count}, BSRAM={pstats.bsram_count}, "
        f"IO={pstats.io_count}, PLL={pstats.pll_count}, CLKDIV={pstats.clkdiv_count}, "
        f"OSER={pstats.oser_count}, BUFG={pstats.bufg_count}) "
        f"in {pstats.elapsed_s:.2f}s"
    )
    if pstats.dsp_count or pstats.bsram_count:
        print(
            f"  Macro HPWL: {pstats.macro_hpwl_initial:.1f} -> {pstats.macro_hpwl_final:.1f}"
        )

    rrg = GW2A18CRRG()
    routed, rstats, sta = route_netlist(
        placed, rrg=rrg, max_iters=max_iters, engine=engine
    )
    _update_oser_fclk_attrs(routed)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    with out_path.open("w") as f:
        json.dump(routed, f)

    print(
        f"PathFinder ({engine}) routed {rstats.routed_nets} nets ({rstats.total_pips} PIPs) "
        f"in {rstats.iterations} iter(s), overflow={rstats.overflow}, "
        f"failed_sinks={rstats.failed_sinks}, time={rstats.elapsed_s:.2f}s "
        f"(total={time.perf_counter() - t0:.2f}s)"
    )
    for line in sta.summary_lines():
        print(line)

    if compare_timing and compare_timing.exists():
        ref = load_nextpnr_timing(str(compare_timing))
        if ref:
            print("Comparison vs nextpnr-himbaechel timing.json:")
            for clk, ref_mhz in sorted(ref.items()):
                ours = sta.domains.get(clk)
                ours_str = f"{ours.fmax_mhz:.2f} MHz" if ours else "n/a"
                print(f"  {clk}: ours={ours_str} vs nextpnr={ref_mhz:.2f} MHz")

    ok = rstats.overflow == 0 and rstats.failed_sinks == 0
    return (0 if ok else 1), {
        "pack_stats": pstats,
        "route_stats": rstats,
        "sta": sta,
    }


def _run_nextpnr(
    in_json: Path,
    cst_path: Path,
    out_json: Path,
    freq: float,
    seed: int,
    timing_report: Optional[Path] = None,
) -> None:
    nextpnr = _find_tool("nextpnr-himbaechel")
    cmd = [
        nextpnr,
        "--seed", str(seed),
        "--placer-heap-timingweight", "20",
        "--placer-heap-critexp", "3",
        "--device", "GW2AR-LV18QN88C8/I7",
        "--vopt", "family=GW2A-18C",
        "--vopt", f"cst={cst_path}",
        "--freq", str(freq),
        "--json", str(in_json),
        "--write", str(out_json),
    ]
    if timing_report is not None:
        cmd.extend(["--report", str(timing_report)])
    subprocess.run(cmd, check=True)


def run_hybrid(
    json_path: Path,
    cst_path: Path,
    out_path: Path,
    *,
    engine: str = "auto",
    max_iters: int = 30,
    freq: float = 54.0,
    seed: int = 3,
    compare_timing: Optional[Path] = None,
) -> int:
    """Phase 1+2 hybrid flow: custom macro placer -> nextpnr CLB place -> custom router."""
    ensure_apycula_importable()
    with tempfile.TemporaryDirectory(prefix="hdl_pnr_hybrid_") as td:
        tmp = Path(td)
        placed_macros = tmp / "placed_macros.json"
        nextpnr_routed = tmp / "nextpnr_routed.json"
        timing_json = compare_timing or (tmp / "timing.json")

        with json_path.open() as f:
            raw_netlist = json.load(f)
        # place_netlist writes the BEL attributes into raw_netlist itself.
        report = placer.place_netlist(raw_netlist, gw2a18c.parse_cst(cst_path), mode="macros")
        with placed_macros.open("w") as f:
            json.dump(raw_netlist, f)
        print(
            f"Custom macro placer: DSP={report.dsp_count}, "
            f"BSRAM={report.bsram_count}, "
            f"HPWL {report.macro_hpwl_initial:.1f} -> {report.macro_hpwl_final:.1f}"
        )

        _run_nextpnr(placed_macros, cst_path, nextpnr_routed, freq=freq, seed=seed, timing_report=timing_json)

        with nextpnr_routed.open() as f:
            np_nl = json.load(f)
        rrg = GW2A18CRRG()
        routed, rstats, sta = route_netlist(np_nl, rrg=rrg, max_iters=max_iters, engine=engine)
        _update_oser_fclk_attrs(routed)

        out_path.parent.mkdir(parents=True, exist_ok=True)
        with out_path.open("w") as f:
            json.dump(routed, f)

        print(
            f"PathFinder ({engine}) routed {rstats.routed_nets} nets ({rstats.total_pips} PIPs) "
            f"in {rstats.iterations} iter(s), overflow={rstats.overflow}, "
            f"failed_sinks={rstats.failed_sinks}, time={rstats.elapsed_s:.2f}s"
        )
        for line in sta.summary_lines():
            print(line)
        if timing_json.exists():
            ref = load_nextpnr_timing(str(timing_json))
            if ref:
                print("Comparison vs nextpnr-himbaechel timing.json:")
                for clk, ref_mhz in sorted(ref.items()):
                    ours = sta.domains.get(clk)
                    ours_str = f"{ours.fmax_mhz:.2f} MHz" if ours else "n/a"
                    print(f"  {clk}: ours={ours_str} vs nextpnr={ref_mhz:.2f} MHz")
        return 0 if (rstats.overflow == 0 and rstats.failed_sinks == 0) else 1


def run_nextpnr_flow(
    json_path: Path,
    cst_path: Path,
    out_path: Path,
    *,
    freq: float = 54.0,
    seed: int = 3,
    timing_report: Optional[Path] = None,
) -> int:
    """Original oracle flow: nextpnr-himbaechel directly."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    _run_nextpnr(json_path, cst_path, out_path, freq=freq, seed=seed, timing_report=timing_report)
    return 0


def run_gowin_pack(routed_json: Path, fs_out: Path) -> None:
    gowin_pack = _find_tool("gowin_pack")
    fs_out.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        [gowin_pack, "-d", "GW2A-18C", "-o", str(fs_out), str(routed_json)],
        check=True,
    )
    size_kb = fs_out.stat().st_size / 1024.0
    print(f"gowin_pack wrote {fs_out} ({size_kb:.1f} KiB)")


def main(argv: Optional[list] = None) -> int:
    ap = argparse.ArgumentParser(
        description="Unified GW2A-18C (Tang Nano 20K) Place & Route CLI."
    )
    ap.add_argument("--json", required=True, help="Input Yosys synth_gowin JSON netlist")
    ap.add_argument("--cst", required=True, help="Input Gowin .cst pin constraints file")
    ap.add_argument("-o", "--output", required=True, help="Output routed JSON path")
    ap.add_argument("--pack", help="Optional output .fs bitstream path (invokes gowin_pack)")
    ap.add_argument(
        "--flow",
        choices=("standalone", "hybrid", "nextpnr"),
        default="standalone",
        help="P&R flow: standalone (default, zero nextpnr), hybrid (macro+nextpnr+custom router), or nextpnr",
    )
    ap.add_argument(
        "--engine",
        choices=("auto", "native", "python"),
        default="auto",
        help="PathFinder routing engine for standalone/hybrid flows (default: auto)",
    )
    ap.add_argument("--max-iters", type=int, default=30, help="Max PathFinder iterations (default: 30)")
    ap.add_argument("--freq", type=float, default=54.0, help="Target frequency MHz for nextpnr/hybrid (default: 54)")
    ap.add_argument("--seed", type=int, default=3, help="Seed for nextpnr/hybrid flows (default: 3)")
    ap.add_argument("--placed-out", help="Optional path to save intermediate placed JSON (standalone flow)")
    ap.add_argument("--compare-timing", help="Optional nextpnr timing.json for Fmax comparison")
    args = ap.parse_args(argv)

    json_path = Path(args.json)
    cst_path = Path(args.cst)
    out_path = Path(args.output)
    compare_timing = Path(args.compare_timing) if args.compare_timing else None

    if args.flow == "standalone":
        rc, _ = run_standalone(
            json_path,
            cst_path,
            out_path,
            engine=args.engine,
            max_iters=args.max_iters,
            placed_out=Path(args.placed_out) if args.placed_out else None,
            compare_timing=compare_timing,
        )
    elif args.flow == "hybrid":
        rc = run_hybrid(
            json_path,
            cst_path,
            out_path,
            engine=args.engine,
            max_iters=args.max_iters,
            freq=args.freq,
            seed=args.seed,
            compare_timing=compare_timing,
        )
    else:
        rc = run_nextpnr_flow(
            json_path,
            cst_path,
            out_path,
            freq=args.freq,
            seed=args.seed,
            timing_report=compare_timing,
        )

    if rc != 0:
        return rc

    if args.pack:
        run_gowin_pack(out_path, Path(args.pack))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
