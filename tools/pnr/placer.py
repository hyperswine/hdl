#!/usr/bin/env python3
"""Phase 1 domain-aware custom placer for GW2A-18C (Tang Nano 20K).

Ingests a Yosys `mapped.json` netlist + Gowin `.cst` pin file, computes netlist-driven
and hierarchy/domain-clustered coordinates for hard macros (MULT18X18 DSPs and BSRAMs)
and optionally standalone LUT/DFF logic, and emits `"BEL": "X<x>Y<y>/<bel>"` attributes
back into a constrained JSON netlist for nextpnr-himbaechel routing & STA.
"""

from __future__ import annotations

import argparse
import json
import math
import re
import sys
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Sequence, Set, Tuple

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    from pnr import gw2a18c
else:
    from . import gw2a18c

BSRAM_TYPES = frozenset(
    {"SP", "SPX9", "DPB", "DPX9B", "SDPB", "SDPX9B", "pROM", "pROMX9"}
)
DSP_TYPES = frozenset({"MULT18X18"})
IO_TYPES = frozenset({"IBUF", "OBUF", "IOBUF", "TBUF", "TLVDS_OBUF", "TLVDS_IBUF"})
LUT_TYPES = frozenset({"LUT1", "LUT2", "LUT3", "LUT4"})
DFF_TYPES = frozenset(
    {"DFF", "DFFE", "DFFR", "DFFRE", "DFFS", "DFFSE", "DFFP", "DFFPE", "DFFC", "DFFCE"}
)
PROTECTED_CHAIN_TYPES = frozenset(
    {"ALU", "MUX2_LUT5", "MUX2_LUT6", "MUX2_LUT7", "MUX2_LUT8", "OSER10", "rPLL"}
)

_PLANE_RE = re.compile(r"(planes\[\d+\])")
_TEXEL_RE = re.compile(r"(texel\d+)")
_DEPTH_RE = re.compile(r"(depth\d+|colour[01]\d+)")


@dataclass
class PlacementResult:
    bel_map: Dict[str, str]
    coords: Dict[str, Tuple[float, float]]
    domains: Dict[str, str]
    dsp_count: int
    bsram_count: int
    logic_count: int
    macro_hpwl_initial: float
    macro_hpwl_final: float


def classify_domain(cell_name: str) -> str:
    """Extract a semantic hierarchy/datapath domain from a Yosys/HDL cell name."""
    m = _PLANE_RE.search(cell_name)
    if m:
        return f"gpu.{m.group(1)}"
    m = _TEXEL_RE.search(cell_name)
    if m:
        return f"gpu.{m.group(1)}"
    m = _DEPTH_RE.search(cell_name)
    if m:
        return f"gpu.{m.group(1)}"
    if "soc.cpu." in cell_name or cell_name.startswith("cpu."):
        return "cpu"
    if "fast_data" in cell_name:
        return "mem.fast_ram"
    if "boot_data" in cell_name:
        return "mem.boot_rom"
    if "soc.pins." in cell_name or "vertex" in cell_name:
        return "gpu.vertex"
    if "soc.video." in cell_name or "soc.phy." in cell_name or "hdmi" in cell_name:
        return "video"
    if "sdram" in cell_name or "dq_" in cell_name or "soc.memory." in cell_name:
        return "sdram"
    if "soc.bus." in cell_name or "fabric" in cell_name:
        return "bus"
    if "soc.plic." in cell_name:
        return "gpu.stream"
    parts = cell_name.split(".")
    if len(parts) >= 2:
        return ".".join(parts[:2])
    return "top"


def _top_module(netlist: dict) -> Tuple[str, dict]:
    modules = netlist.get("modules", {})
    if "top" in modules:
        return "top", modules["top"]
    for name, mod in modules.items():
        if mod.get("attributes", {}).get("top") in ("00000000000000000000000000000001", 1, "1"):
            return name, mod
    name = next(iter(modules))
    return name, modules[name]


def _extract_graph(
    mod: dict, cst_anchors: Dict[str, Tuple[int, int]]
) -> Tuple[
    Dict[str, dict],
    Dict[int, List[str]],
    Dict[str, Set[int]],
    Dict[str, Tuple[float, float]],
]:
    """Build cell table, net->cells, cell->nets, and I/O anchor coordinates."""
    cells = {
        cname: c
        for cname, c in mod.get("cells", {}).items()
        if not c.get("type", "").startswith("$")
    }

    # Map top-level port bit ids to .cst (x, y) anchors.
    port_bit_xy: Dict[int, Tuple[float, float]] = {}
    for pname, pinfo in mod.get("ports", {}).items():
        bits = pinfo.get("bits", [])
        if len(bits) == 1 and pname in cst_anchors:
            b = bits[0]
            if isinstance(b, int):
                port_bit_xy[b] = (float(cst_anchors[pname][0]), float(cst_anchors[pname][1]))
        else:
            for idx, b in enumerate(bits):
                if not isinstance(b, int):
                    continue
                key = f"{pname}[{idx}]"
                if key in cst_anchors:
                    port_bit_xy[b] = (float(cst_anchors[key][0]), float(cst_anchors[key][1]))

    net_cells: Dict[int, List[str]] = defaultdict(list)
    cell_nets: Dict[str, Set[int]] = defaultdict(set)
    anchors: Dict[str, Tuple[float, float]] = {}

    for cname, cell in cells.items():
        conns = cell.get("connections", {})
        ctype = cell.get("type", "")
        for port_name, bits in conns.items():
            for b in bits:
                if not isinstance(b, int):
                    continue
                net_cells[b].append(cname)
                cell_nets[cname].add(b)
                if ctype in IO_TYPES and b in port_bit_xy and cname not in anchors:
                    anchors[cname] = port_bit_xy[b]

    # Drop degenerate 1-pin nets and high-fanout global nets (clocks/resets > 64 pins).
    filtered_nets: Dict[int, List[str]] = {}
    filtered_cell_nets: Dict[str, Set[int]] = defaultdict(set)
    for nid, clist in net_cells.items():
        uniq = list(dict.fromkeys(clist))
        if 2 <= len(uniq) <= 64:
            filtered_nets[nid] = uniq
            for c in uniq:
                filtered_cell_nets[c].add(nid)

    return cells, filtered_nets, filtered_cell_nets, anchors


def _quadratic_relax(
    cells: Dict[str, dict],
    net_cells: Dict[int, List[str]],
    cell_nets: Dict[str, Set[int]],
    fixed: Dict[str, Tuple[float, float]],
    iterations: int = 24,
) -> Dict[str, Tuple[float, float]]:
    """Fast Gauss-Seidel star-model quadratic placement anchored at fixed cells."""
    cx0, cy0 = (gw2a18c.COLS - 1) / 2.0, (gw2a18c.ROWS - 1) / 2.0
    pos: Dict[str, Tuple[float, float]] = {}
    for cname in cells:
        pos[cname] = fixed[cname] if cname in fixed else (cx0, cy0)

    movable = [c for c in cells if c not in fixed]
    if not movable:
        return pos

    # Precompute net weights: 1 / (degree - 1) for star model.
    net_w = {nid: 1.0 / (len(clist) - 1) for nid, clist in net_cells.items()}

    for _ in range(iterations):
        # Compute net centroids once per sweep.
        net_cx: Dict[int, float] = {}
        net_cy: Dict[int, float] = {}
        for nid, clist in net_cells.items():
            sx = 0.0
            sy = 0.0
            for c in clist:
                px, py = pos[c]
                sx += px
                sy += py
            inv_n = 1.0 / len(clist)
            net_cx[nid] = sx * inv_n
            net_cy[nid] = sy * inv_n

        for cname in movable:
            nids = cell_nets.get(cname)
            if not nids:
                continue
            wx = 0.0
            wy = 0.0
            wt = 0.0
            for nid in nids:
                w = net_w[nid]
                wx += w * net_cx[nid]
                wy += w * net_cy[nid]
                wt += w
            if wt > 0.0:
                nx = max(1.0, min(gw2a18c.COLS - 2.0, wx / wt))
                ny = max(1.0, min(gw2a18c.ROWS - 2.0, wy / wt))
                pos[cname] = (nx, ny)
    return pos


def _macro_hpwl(
    macro_names: Sequence[str],
    pos: Dict[str, Tuple[float, float]],
    net_cells: Dict[int, List[str]],
    domains: Dict[str, str],
    domain_weight: float = 0.35,
) -> float:
    """Compute weighted HPWL over nets touching macros + intra-domain macro spread."""
    macro_set = set(macro_names)
    total = 0.0
    for clist in net_cells.values():
        if not any(c in macro_set for c in clist):
            continue
        xs = [pos[c][0] for c in clist]
        ys = [pos[c][1] for c in clist]
        total += (max(xs) - min(xs)) + (max(ys) - min(ys))

    # Add intra-domain bounding box cohesion penalty so same-domain DSPs/BSRAMs cluster.
    by_dom: Dict[str, List[Tuple[float, float]]] = defaultdict(list)
    for m in macro_names:
        by_dom[domains[m]].append(pos[m])
    for pts in by_dom.values():
        if len(pts) > 1:
            xs = [p[0] for p in pts]
            ys = [p[1] for p in pts]
            total += domain_weight * len(pts) * ((max(xs) - min(xs)) + (max(ys) - min(ys)))
    return total


def _assign_macros_by_domain(
    macro_cells: List[str],
    sites: List[gw2a18c.BelSite],
    target_pos: Dict[str, Tuple[float, float]],
    domains: Dict[str, str],
) -> Dict[str, gw2a18c.BelSite]:
    """Assign macros to legal BEL sites grouped by domain, nearest each domain centroid."""
    if len(macro_cells) > len(sites):
        raise ValueError(
            f"Design needs {len(macro_cells)} macros but device only has {len(sites)} sites"
        )
    by_dom: Dict[str, List[str]] = defaultdict(list)
    for cname in sorted(macro_cells):
        by_dom[domains[cname]].append(cname)

    # Place largest / most constrained domains first so they claim contiguous columns/rows.
    dom_order = sorted(by_dom.keys(), key=lambda d: (-len(by_dom[d]), d))
    free_sites: List[gw2a18c.BelSite] = list(sites)
    assignment: Dict[str, gw2a18c.BelSite] = {}

    for dom in dom_order:
        members = by_dom[dom]
        cx = sum(target_pos[m][0] for m in members) / len(members)
        cy = sum(target_pos[m][1] for m in members) / len(members)

        # Pick an anchor site closest to the domain centroid, then pack domain members nearby.
        best_anchor = min(
            free_sites, key=lambda s: (abs(s.x - cx) + abs(s.y - cy), s.x, s.y, s.bel)
        )
        ax, ay = best_anchor.x, best_anchor.y

        # Sort members by their individual target distance from the anchor.
        members_sorted = sorted(
            members, key=lambda m: (abs(target_pos[m][0] - ax) + abs(target_pos[m][1] - ay), m)
        )
        for m in members_sorted:
            tx, ty = target_pos[m]
            chosen = min(
                free_sites,
                key=lambda s: (
                    0.6 * (abs(s.x - ax) + abs(s.y - ay))
                    + 0.4 * (abs(s.x - tx) + abs(s.y - ty)),
                    s.x,
                    s.y,
                    s.bel,
                ),
            )
            assignment[m] = chosen
            free_sites.remove(chosen)

    return assignment


def _refine_macro_swaps(
    macro_cells: List[str],
    all_sites: List[gw2a18c.BelSite],
    assignment: Dict[str, gw2a18c.BelSite],
    pos: Dict[str, Tuple[float, float]],
    net_cells: Dict[int, List[str]],
    domains: Dict[str, str],
    passes: int = 3,
) -> Dict[str, gw2a18c.BelSite]:
    """Deterministic greedy pairwise swap & relocate refinement for placed macros."""
    if not macro_cells:
        return assignment

    for cname, site in assignment.items():
        pos[cname] = (float(site.x), float(site.y))

    cur_cost = _macro_hpwl(macro_cells, pos, net_cells, domains)
    used_names = {s.name for s in assignment.values()}
    free_sites = [s for s in all_sites if s.name not in used_names]

    for _ in range(passes):
        improved = False
        # 1. Pairwise swaps between placed macros of the same class.
        for i in range(len(macro_cells)):
            a = macro_cells[i]
            sa = assignment[a]
            for j in range(i + 1, len(macro_cells)):
                b = macro_cells[j]
                sb = assignment[b]
                if sa.x == sb.x and sa.y == sb.y:
                    continue
                pos[a], pos[b] = (float(sb.x), float(sb.y)), (float(sa.x), float(sa.y))
                cand = _macro_hpwl(macro_cells, pos, net_cells, domains)
                if cand + 1e-6 < cur_cost:
                    assignment[a], assignment[b] = sb, sa
                    sa = sb
                    cur_cost = cand
                    improved = True
                else:
                    pos[a], pos[b] = (float(sa.x), float(sa.y)), (float(sb.x), float(sb.y))

        # 2. Relocate a macro into a better empty site.
        for a in macro_cells:
            sa = assignment[a]
            best_idx = -1
            best_cost = cur_cost
            for idx, sf in enumerate(free_sites):
                pos[a] = (float(sf.x), float(sf.y))
                cand = _macro_hpwl(macro_cells, pos, net_cells, domains)
                if cand + 1e-6 < best_cost:
                    best_cost = cand
                    best_idx = idx
            if best_idx >= 0:
                sf = free_sites[best_idx]
                free_sites[best_idx] = sa
                assignment[a] = sf
                pos[a] = (float(sf.x), float(sf.y))
                cur_cost = best_cost
                improved = True
            else:
                pos[a] = (float(sa.x), float(sa.y))

        if not improved:
            break

    return assignment


def _dff_control_key(cell: dict) -> Tuple:
    """What the two flip-flops of a slice pair must agree on: they share one
    clock, one enable and one set/reset wire."""
    conns = cell.get("connections", {})
    ctype = cell.get("type", "")

    def bit(*names: str):
        for n in names:
            b = conns.get(n)
            if b:
                return b[0]
        return None

    kind = ctype[:-1] if ctype.endswith("E") else ctype
    return (kind, bit("CLK"), bit("CE"), bit("RESET", "SET", "PRESET", "CLEAR"))


def _legalize_standalone_logic(
    cells: Dict[str, dict],
    pos: Dict[str, Tuple[float, float]],
    net_cells: Dict[int, List[str]],
    cell_nets: Dict[str, Set[int]],
) -> Dict[str, gw2a18c.BelSite]:
    """Legalize standalone LUT/DFF cells onto GW2A-18C CLB BELs.

    Leaves cells directly attached to ALU carry chains or MUX2_LUT5..8 F-muxes
    unconstrained so nextpnr-himbaechel keeps hardwired intra-CLB macros legal.

    A slice is LUT i with flip-flop i (i < 6; LUT 6 and 7 have none), and the
    flip-flop's D comes only from that LUT's output.  So:
      - a flip-flop fed by one of these LUTs goes in that LUT's slice;
      - any other flip-flop takes a whole slice, its LUT left free to pass D
        through;
      - a LUT alone takes a slice whose flip-flop then stays empty;
      - flip-flops 0/1, 2/3 and 4/5 share clock, enable and set/reset.

    A LUT that feeds a flip-flop's D is pinned only together with one of those
    flip-flops.  Pinned without one, nextpnr-himbaechel (0.9-99-g4ace8952)
    accepts the constraint and then dies in its placer with an uncaught
    std::out_of_range from dict::at(); such a LUT is left for nextpnr to place.
    """
    protected_nets: Set[int] = set()
    for cname, cell in cells.items():
        if cell.get("type", "") in PROTECTED_CHAIN_TYPES:
            protected_nets.update(cell_nets.get(cname, set()))

    def bits_of(cell: dict) -> Set[int]:
        return {
            b for bl in cell.get("connections", {}).values() for b in bl if isinstance(b, int)
        }

    candidates = [
        cname
        for cname, cell in sorted(cells.items())
        if cell.get("type", "") in (LUT_TYPES | DFF_TYPES)
        and not (bits_of(cell) & protected_nets)
    ]

    # Pair each flip-flop with the candidate LUT that drives its D, one flip-flop per LUT.
    lut_by_out: Dict[int, str] = {}
    for cname in candidates:
        if cells[cname]["type"] in LUT_TYPES:
            fb = cells[cname].get("connections", {}).get("F", [])
            if fb and isinstance(fb[0], int):
                lut_by_out[fb[0]] = cname
    dff_of_lut: Dict[str, str] = {}
    paired_dffs: Set[str] = set()
    for cname in candidates:
        if cells[cname]["type"] in DFF_TYPES:
            db = cells[cname].get("connections", {}).get("D", [])
            lut = lut_by_out.get(db[0]) if db and isinstance(db[0], int) else None
            if lut is not None and lut not in dff_of_lut:
                dff_of_lut[lut] = cname
                paired_dffs.add(cname)

    # LUTs that feed some flip-flop's D but have no flip-flop to be pinned with.
    d_bits: Set[int] = set()
    for cell in cells.values():
        if cell.get("type", "") in DFF_TYPES:
            db = cell.get("connections", {}).get("D", [])
            if db and isinstance(db[0], int):
                d_bits.add(db[0])
    unpinned = {lut for bit, lut in lut_by_out.items() if bit in d_bits and lut not in dff_of_lut}
    candidates = [c for c in candidates if c not in unpinned]

    clbs = gw2a18c.clb_tiles()
    n_dff = len(gw2a18c.DFF_SUBS)
    n_lut = len(gw2a18c.LUT_SUBS)
    slice_used: Dict[Tuple[int, int], Set[int]] = defaultdict(set)
    pair_key: Dict[Tuple[int, int, int], Tuple] = {}
    placed: Dict[str, gw2a18c.BelSite] = {}

    def free_slot(tile: Tuple[int, int], key: Optional[Tuple]) -> Optional[int]:
        used = slice_used[tile]
        if key is None:
            # A LUT alone: the slices without a flip-flop first.
            for i in list(range(n_dff, n_lut)) + list(range(n_dff)):
                if i not in used:
                    return i
            return None
        for i in range(n_dff):
            if i not in used and pair_key.get((tile[0], tile[1], i // 2), key) == key:
                return i
        return None

    def take(cname: str, key: Optional[Tuple]) -> Tuple[Tuple[int, int], int]:
        tx, ty = pos[cname]
        best = None
        for t in clbs:
            if len(slice_used[t]) >= n_lut:
                continue
            d = (abs(t[0] - tx) + abs(t[1] - ty), len(slice_used[t]), t[0], t[1])
            if best is not None and d >= best[0]:
                continue
            i = free_slot(t, key)
            if i is not None:
                best = (d, t, i)
        if best is None:
            raise ValueError(f"No free logic slice left for {cname}")
        _, tile, i = best
        slice_used[tile].add(i)
        if key is not None:
            pair_key[(tile[0], tile[1], i // 2)] = key
        return tile, i

    def put(cname: str, tile: Tuple[int, int], bel: str) -> None:
        placed[cname] = gw2a18c.BelSite(x=tile[0], y=tile[1], bel=bel)
        pos[cname] = (float(tile[0]), float(tile[1]))

    for cname in candidates:
        ctype = cells[cname]["type"]
        if ctype in LUT_TYPES:
            dff = dff_of_lut.get(cname)
            tile, i = take(cname, _dff_control_key(cells[dff]) if dff else None)
            put(cname, tile, gw2a18c.LUT_SUBS[i])
            if dff:
                put(dff, tile, gw2a18c.DFF_SUBS[i])
        elif cname not in paired_dffs:
            tile, i = take(cname, _dff_control_key(cells[cname]))
            put(cname, tile, gw2a18c.DFF_SUBS[i])

    return placed


def place_netlist(
    netlist: dict,
    cst_anchors: Dict[str, Tuple[int, int]],
    mode: str = "macros",
    emit_dsp_bels: bool = False,
) -> PlacementResult:
    """Run domain-aware placement on a Yosys JSON netlist and annotate BEL attributes.

    `nextpnr-himbaechel`'s Gowin packer attaches 4 internal DUMMY_CELL cluster children
    (PADD9/MULT9X9) to each MULT18X18 and leaves them unbound if the MULT18X18 root is
    pre-locked via JSON BEL. Therefore `emit_dsp_bels` defaults to False when targeting
    the nextpnr-himbaechel Phase-1 oracle (locking all BSRAMs while still computing and
    reporting legal MULT18X18 sites for Phase 2).
    """
    _, mod = _top_module(netlist)
    cells, net_cells, cell_nets, anchors = _extract_graph(mod, cst_anchors)
    domains = {cname: classify_domain(cname) for cname in cells}

    dsp_cells = sorted(c for c, d in cells.items() if d.get("type") in DSP_TYPES)
    bsram_cells = sorted(c for c, d in cells.items() if d.get("type") in BSRAM_TYPES)
    all_macros = dsp_cells + bsram_cells

    # 1. Seed initial analytical coordinates from I/O anchors.
    pos = _quadratic_relax(cells, net_cells, cell_nets, anchors, iterations=20)

    # Naive baseline HPWL before domain clustering + swap refinement.
    naive_pos = dict(pos)
    dsp_grid = gw2a18c.dsp_sites()
    bsram_grid = gw2a18c.bsram_sites()
    for c, s in zip(dsp_cells, dsp_grid):
        naive_pos[c] = (float(s.x), float(s.y))
    for c, s in zip(bsram_cells, bsram_grid):
        naive_pos[c] = (float(s.x), float(s.y))
    hpwl_initial = _macro_hpwl(all_macros, naive_pos, net_cells, domains)

    # 2. Place MULT18X18 DSPs clustered by domain into DSP columns.
    dsp_assign = _assign_macros_by_domain(dsp_cells, dsp_grid, pos, domains)
    dsp_assign = _refine_macro_swaps(dsp_cells, dsp_grid, dsp_assign, pos, net_cells, domains)

    # Re-relax logic with DSPs + I/Os anchored so BSRAMs pull directly toward their consumers.
    fixed_after_dsp = dict(anchors)
    for c, s in dsp_assign.items():
        fixed_after_dsp[c] = (float(s.x), float(s.y))
    pos = _quadratic_relax(cells, net_cells, cell_nets, fixed_after_dsp, iterations=16)

    # 3. Place BSRAMs pinned near their owning consumers.
    bsram_assign = _assign_macros_by_domain(bsram_cells, bsram_grid, pos, domains)
    bsram_assign = _refine_macro_swaps(
        bsram_cells, bsram_grid, bsram_assign, pos, net_cells, domains
    )

    fixed_macros = dict(fixed_after_dsp)
    for c, s in bsram_assign.items():
        fixed_macros[c] = (float(s.x), float(s.y))
    pos = _quadratic_relax(cells, net_cells, cell_nets, fixed_macros, iterations=12)

    hpwl_final = _macro_hpwl(all_macros, pos, net_cells, domains)

    bel_map: Dict[str, str] = {}
    for c, s in dsp_assign.items():
        bel_map[c] = s.name
    for c, s in bsram_assign.items():
        bel_map[c] = s.name

    logic_count = 0
    if mode == "all":
        logic_assign = _legalize_standalone_logic(cells, pos, net_cells, cell_nets)
        for c, s in logic_assign.items():
            bel_map[c] = s.name
        logic_count = len(logic_assign)

    # Annotate BEL attributes in-place on the Yosys JSON netlist.
    mod_cells = mod.get("cells", {})
    for cname, bel in bel_map.items():
        if not emit_dsp_bels and mod_cells[cname].get("type") in DSP_TYPES:
            continue
        attrs = mod_cells[cname].setdefault("attributes", {})
        attrs["BEL"] = bel

    return PlacementResult(
        bel_map=bel_map,
        coords=pos,
        domains=domains,
        dsp_count=len(dsp_assign),
        bsram_count=len(bsram_assign),
        logic_count=logic_count,
        macro_hpwl_initial=hpwl_initial,
        macro_hpwl_final=hpwl_final,
    )


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Domain-aware custom placer for Gowin GW2A-18C (Phase 1)"
    )
    parser.add_argument("--json", required=True, type=Path, help="Input Yosys mapped.json")
    parser.add_argument("--cst", required=True, type=Path, help="Input Gowin pins.cst")
    parser.add_argument("--out", required=True, type=Path, help="Output constrained JSON")
    parser.add_argument(
        "--mode",
        choices=("macros", "all"),
        default="macros",
        help="Placement scope: 'macros' (DSP+BSRAM floorplan) or 'all' (+ standalone LUT/DFF)",
    )
    parser.add_argument(
        "--emit-dsp-bels",
        action="store_true",
        help="Also write JSON BEL attributes on MULT18X18 cells (for Phase-2 router; omit for nextpnr-himbaechel)",
    )
    parser.add_argument("--report", type=Path, help="Optional placement summary JSON output")
    args = parser.parse_args(argv)

    with args.json.open("r", encoding="utf-8") as f:
        netlist = json.load(f)
    anchors = gw2a18c.parse_cst(args.cst)
    res = place_netlist(netlist, anchors, mode=args.mode, emit_dsp_bels=args.emit_dsp_bels)

    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("w", encoding="utf-8") as f:
        json.dump(netlist, f)

    by_dom: Dict[str, List[str]] = defaultdict(list)
    for cname, bel in sorted(res.bel_map.items()):
        by_dom[res.domains[cname]].append(f"{bel}")

    print(
        f"GW2A-18C Phase-1 placer ({args.mode}): "
        f"{res.dsp_count} DSPs, {res.bsram_count} BSRAMs, {res.logic_count} LUT/DFFs constrained | "
        f"macro HPWL {res.macro_hpwl_initial:.1f} -> {res.macro_hpwl_final:.1f}"
    )
    if args.report:
        summary = {
            "mode": args.mode,
            "emit_dsp_bels": args.emit_dsp_bels,
            "dsp_count": res.dsp_count,
            "bsram_count": res.bsram_count,
            "logic_count": res.logic_count,
            "macro_hpwl_initial": round(res.macro_hpwl_initial, 2),
            "macro_hpwl_final": round(res.macro_hpwl_final, 2),
            "domains": {k: sorted(v) for k, v in sorted(by_dom.items())},
        }
        args.report.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
