"""Basic Static Timing Analysis (STA) for routed GW2A-18C netlists (C8/I7).

Computes per-sink routed net delays from `ROUTING` trees (or in-memory route
tables), propagates arrival times across the combinational DAG between
sequential endpoints (`DFF*`, `BSRAM`, `IBUF`/`OBUF`), and reports critical
paths, Fmax per clock domain, and total PIP wirelength.
"""

from __future__ import annotations

import json
import re
from collections import defaultdict, deque
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Set, Tuple

from rrg import GW2A18CRRG, TimingModel, parse_bel, wire_delay_class

_WIRE_RE = re.compile(r"^X(\d+)Y(\d+)/([\w_]+)$")
_PIP_RE = re.compile(r"^X(\d+)Y(\d+)/([\w_]+)/([\w_]+)$")

_SEQ_PREFIXES = (
    "DFF", "DFFE", "DFFS", "DFFSE", "DFFR", "DFFRE",
    "DFFP", "DFFPE", "DFFC", "DFFCE",
    "DFFN", "DFFNE", "DFFNS", "DFFNSE", "DFFNR", "DFFNRE",
    "DFFNP", "DFFNPE", "DFFNC", "DFFNCE",
)
_BRAM_TYPES = ("SP", "SDP", "DP", "DPB", "SPX9", "SDPX9", "DPX9", "BSRAM")


@dataclass
class PathHop:
    cell: str
    cell_type: str
    port: str
    net: str
    logic_ns: float
    route_ns: float
    total_ns: float


@dataclass
class CriticalPath:
    clock_domain: str
    launch_cell: str
    capture_cell: str
    arrival_ns: float
    setup_ns: float
    period_ns: float
    fmax_mhz: float
    logic_ns: float
    route_ns: float
    hops: List[PathHop] = field(default_factory=list)


@dataclass
class STAReport:
    speed_grade: str
    total_routed_nets: int
    total_pips: int
    max_fanout: int
    domains: Dict[str, CriticalPath]
    io_path: Optional[CriticalPath] = None

    def summary_lines(self) -> List[str]:
        lines = [
            f"STA ({self.speed_grade}): routed_nets={self.total_routed_nets}, "
            f"total_pips={self.total_pips}, max_fanout={self.max_fanout}"
        ]
        for dom, cp in sorted(self.domains.items()):
            lines.append(
                f"  clk '{dom}': Fmax={cp.fmax_mhz:.2f} MHz "
                f"(period={cp.period_ns:.3f} ns = logic {cp.logic_ns:.3f} ns + "
                f"route {cp.route_ns:.3f} ns + setup {cp.setup_ns:.3f} ns; "
                f"{cp.launch_cell} -> {cp.capture_cell}, {len(cp.hops)} hops)"
            )
        if not self.domains and self.io_path is not None:
            cp = self.io_path
            lines.append(
                f"  comb path: {cp.period_ns:.3f} ns "
                f"(logic {cp.logic_ns:.3f} ns + route {cp.route_ns:.3f} ns; "
                f"{cp.launch_cell} -> {cp.capture_cell})"
            )
        return lines


def parse_routing_delays(
    routing_str: str,
    rrg: Optional[GW2A18CRRG],
    timing: TimingModel,
) -> Tuple[Dict[Tuple[int, int, str], float], int]:
    """Compute delay from net root to every reached (row, col, wire) in a `ROUTING` string.

    Returns `(wire_delay_map, pip_count)`.
    """
    s = routing_str.strip()
    if not s:
        return {}, 0

    parts = s.split(";")
    roots: List[Tuple[int, int, str]] = []
    # Build adjacency on canonical node IDs if rrg is available, else on raw (r, c, w)
    adj: Dict[object, List[Tuple[object, float]]] = defaultdict(list)
    node_of_wire: Dict[Tuple[int, int, str], object] = {}
    pip_count = 0

    def canon(r: int, c: int, w: str) -> object:
        tw = (r, c, w)
        if rrg is not None:
            nid = rrg.node_id(r, c, w)
            node_of_wire[tw] = nid
            return nid
        node_of_wire[tw] = tw
        return tw

    for i in range(0, len(parts) - 2, 3):
        w_str, p_str = parts[i], parts[i + 1]
        if not p_str:
            mw = _WIRE_RE.match(w_str)
            if mw:
                c, r, w = int(mw.group(1)), int(mw.group(2)), mw.group(3)
                roots.append((r, c, w))
                canon(r, c, w)
            continue

        mp = _PIP_RE.match(p_str)
        if not mp:
            continue
        pip_count += 1
        pc, pr, dst_w, src_w = int(mp.group(1)), int(mp.group(2)), mp.group(3), mp.group(4)
        u = canon(pr, pc, src_w)
        v = canon(pr, pc, dst_w)
        dly = timing.wire_delay(dst_w)
        adj[u].append((v, dly))

    # BFS / shortest-path from all roots (also treat nodes with in-degree 0 as roots for VCC/VSS)
    dist: Dict[object, float] = {}
    q: deque = deque()
    for tw in roots:
        u = node_of_wire[tw]
        if u not in dist:
            dist[u] = 0.0
            q.append(u)

    if not q and adj:
        dsts = {v for edges in adj.values() for v, _ in edges}
        for u in adj.keys():
            if u not in dsts:
                dist[u] = 0.0
                q.append(u)

    while q:
        u = q.popleft()
        du = dist[u]
        for v, w_dly in adj.get(u, ()):
            nd = du + w_dly
            if v not in dist or nd < dist[v]:
                dist[v] = nd
                q.append(v)

    # Map back to (r, c, w) -> delay_ns
    out: Dict[Tuple[int, int, str], float] = {}
    for tw, nid in node_of_wire.items():
        if nid in dist:
            out[tw] = dist[nid]
    return out, pip_count


def _is_seq_cell(cell_type: str) -> bool:
    return cell_type.startswith(_SEQ_PREFIXES) or cell_type in _BRAM_TYPES


def _cell_output_ports(cell_type: str, dirs: Dict[str, str], conns: Dict[str, list]) -> Set[str]:
    outs = {p for p, d in dirs.items() if d == "output"}
    if outs:
        return outs
    # Fallback when port_directions is omitted
    if cell_type == "ALU":
        return {p for p in ("SUM", "COUT") if p in conns}
    if cell_type.startswith("LUT"):
        return {"F"} & set(conns.keys())
    if cell_type.startswith(_SEQ_PREFIXES):
        return {"Q"} & set(conns.keys())
    if cell_type.startswith("MUX2_LUT"):
        return {"O"} & set(conns.keys())
    return set()


def analyze_timing(
    netlist: dict,
    rrg: Optional[GW2A18CRRG] = None,
    timing: Optional[TimingModel] = None,
    route_delays_override: Optional[Dict[int, Dict[Tuple[int, int, str], float]]] = None,
    total_pips_override: Optional[int] = None,
) -> STAReport:
    """Run static timing analysis on a routed Yosys/nextpnr JSON netlist."""
    if timing is None:
        if rrg is None:
            rrg = GW2A18CRRG()
        timing = rrg.timing

    top = next(iter(netlist["modules"].values()))
    cells = top.get("cells", {})
    netnames = top.get("netnames", {})

    # Map bit_id -> net_name & parsed route delays
    bit_to_net: Dict[int, str] = {}
    net_wire_delays: Dict[int, Dict[Tuple[int, int, str], float]] = {}
    total_pips = 0
    total_routed_nets = 0

    for nname, ndata in netnames.items():
        bits = ndata.get("bits", [])
        routing = ndata.get("attributes", {}).get("ROUTING", "").strip()
        if routing:
            total_routed_nets += 1
        dmap, pc = parse_routing_delays(routing, rrg, timing) if routing else ({}, 0)
        total_pips += pc
        for b in bits:
            if isinstance(b, int):
                bit_to_net.setdefault(b, nname)
                if dmap and b not in net_wire_delays:
                    net_wire_delays[b] = dmap

    if route_delays_override is not None:
        net_wire_delays.update(route_delays_override)
    if total_pips_override is not None:
        total_pips = total_pips_override

    # Build net driver -> sinks map
    bit_driver: Dict[int, Tuple[str, str]] = {}
    bit_sinks: Dict[int, List[Tuple[str, str]]] = defaultdict(list)
    cell_clock_bit: Dict[str, int] = {}

    for cname, cdata in cells.items():
        ctype = cdata.get("type", "")
        dirs = cdata.get("port_directions", {})
        conns = cdata.get("connections", {})
        out_ports = _cell_output_ports(ctype, dirs, conns)
        for port, bits in conns.items():
            if not bits:
                continue
            for b in bits:
                if not isinstance(b, int):
                    continue
                if port in out_ports:
                    bit_driver[b] = (cname, port)
                else:
                    bit_sinks[b].append((cname, port))
                    if _is_seq_cell(ctype) and port in ("CLK", "CLKA", "CLKB"):
                        cell_clock_bit[cname] = b

    max_fanout = max((len(s) for s in bit_sinks.values()), default=0)

    def net_sink_delay(bit: int, sink_cell: str, sink_port: str) -> float:
        dmap = net_wire_delays.get(bit)
        if not dmap:
            return 0.0
        bel_str = cells[sink_cell].get("attributes", {}).get("NEXTPNR_BEL", "")
        if rrg is not None and bel_str:
            tw = rrg.cell_pin_wire(cells[sink_cell]["type"], bel_str, sink_port)
            if tw is not None:
                if tw in dmap:
                    return dmap[tw]
                # Try canonical node match
                snid = rrg.node_id(*tw)
                for k_tw, val in dmap.items():
                    if rrg.node_id(*k_tw) == snid:
                        return val
        # Fallback: median/max delay of the net if exact sink pin wasn't matched
        return max(dmap.values()) if dmap else 0.0

    # Combinational DAG propagation from sequential outputs & IBUFs
    # Node in timing graph: (cell_name, out_port)
    # Arrival state: (total_ns, logic_ns, route_ns, launch_cell, launch_clk_bit, hops)
    arr: Dict[Tuple[str, str], Tuple[float, float, float, str, Optional[int], List[PathHop]]] = {}

    # Seed sequential launch outputs and primary inputs
    for cname, cdata in cells.items():
        ctype = cdata.get("type", "")
        if _is_seq_cell(ctype):
            clk_q = timing.bram_clk_q if ctype in _BRAM_TYPES else timing.dff_clk_q
            clk_bit = cell_clock_bit.get(cname)
            out_ports = _cell_output_ports(ctype, cdata.get("port_directions", {}), cdata.get("connections", {}))
            for op in out_ports:
                arr[(cname, op)] = (
                    clk_q,
                    clk_q,
                    0.0,
                    cname,
                    clk_bit,
                    [PathHop(cname, ctype, op, "", clk_q, 0.0, clk_q)],
                )
        elif ctype == "IBUF":
            arr[(cname, "O")] = (
                timing.io_delay,
                timing.io_delay,
                0.0,
                cname,
                None,
                [PathHop(cname, ctype, "O", "", timing.io_delay, 0.0, timing.io_delay)],
            )

    # Build combinational cell dependencies (cell -> downstream comb cells)
    comb_cells = {
        cname
        for cname, cdata in cells.items()
        if not _is_seq_cell(cdata.get("type", ""))
        and cdata.get("type", "") not in ("IBUF", "OBUF", "GOWIN_VCC", "GOWIN_GND", "BUFG", "GSR")
    }

    # Bellman-Ford / topological relaxation over combinational cells (bounded by |comb_cells| passes, converges in depth passes)
    # Build per-comb-cell incoming edges: (src_cell, src_port, bit, dst_port)
    comb_in: Dict[str, List[Tuple[str, str, int, str]]] = defaultdict(list)
    for b, (drv_c, drv_p) in bit_driver.items():
        for snk_c, snk_p in bit_sinks.get(b, ()):
            if snk_c in comb_cells:
                comb_in[snk_c].append((drv_c, drv_p, b, snk_p))

    # Topological sort of comb_cells
    indeg: Dict[str, int] = {c: 0 for c in comb_cells}
    adj_comb: Dict[str, List[str]] = defaultdict(list)
    for dst_c, edges in comb_in.items():
        seen_src: Set[str] = set()
        for src_c, _, _, _ in edges:
            if src_c in comb_cells and src_c != dst_c and src_c not in seen_src:
                seen_src.add(src_c)
                adj_comb[src_c].append(dst_c)
                indeg[dst_c] += 1

    topo: List[str] = []
    q = deque(c for c, d in indeg.items() if d == 0)
    while q:
        u = q.popleft()
        topo.append(u)
        for v in adj_comb.get(u, ()):
            indeg[v] -= 1
            if indeg[v] == 0:
                q.append(v)
    # Include any cyclic/remaining comb cells at the end safely
    if len(topo) < len(comb_cells):
        topo_set = set(topo)
        topo.extend(c for c in comb_cells if c not in topo_set)

    for cname in topo:
        cdata = cells[cname]
        ctype = cdata.get("type", "")
        out_ports = _cell_output_ports(ctype, cdata.get("port_directions", {}), cdata.get("connections", {}))
        for op in out_ports:
            best = arr.get((cname, op))
            for src_c, src_p, b, in_p in comb_in.get(cname, ()):
                src_state = arr.get((src_c, src_p))
                if src_state is None:
                    continue
                s_tot, s_log, s_rte, launch_c, launch_clk, s_hops = src_state
                r_dly = net_sink_delay(b, cname, in_p)
                c_dly = timing.cell_comb_delay(ctype, in_p, op)
                tot = s_tot + r_dly + c_dly
                if best is None or tot > best[0]:
                    nname = bit_to_net.get(b, str(b))
                    hop = PathHop(cname, ctype, f"{in_p}->{op}", nname, c_dly, r_dly, tot)
                    best = (tot, s_log + c_dly, s_rte + r_dly, launch_c, launch_clk, s_hops + [hop])
            if best is not None:
                arr[(cname, op)] = best

    # Evaluate sequential capture endpoints (same clock domain) & IO paths
    domains: Dict[str, CriticalPath] = {}
    worst_io: Optional[CriticalPath] = None

    for b, (drv_c, drv_p) in bit_driver.items():
        src_state = arr.get((drv_c, drv_p))
        if src_state is None:
            continue
        s_tot, s_log, s_rte, launch_c, launch_clk, s_hops = src_state
        nname = bit_to_net.get(b, str(b))

        for snk_c, snk_p in bit_sinks.get(b, ()):
            snk_type = cells[snk_c].get("type", "")
            if _is_seq_cell(snk_type) and snk_p not in ("CLK", "CLKA", "CLKB"):
                cap_clk = cell_clock_bit.get(snk_c)
                if launch_clk is None or cap_clk is None or launch_clk != cap_clk:
                    continue
                r_dly = net_sink_delay(b, snk_c, snk_p)
                setup = timing.bram_setup if snk_type in _BRAM_TYPES else timing.dff_setup
                arrival = s_tot + r_dly
                period = arrival + setup
                fmax = 1000.0 / period if period > 0 else 0.0
                dom_name = bit_to_net.get(cap_clk, f"clk_{cap_clk}")
                prev = domains.get(dom_name)
                if prev is None or period > prev.period_ns:
                    hop = PathHop(snk_c, snk_type, snk_p, nname, 0.0, r_dly, arrival)
                    domains[dom_name] = CriticalPath(
                        clock_domain=dom_name,
                        launch_cell=launch_c,
                        capture_cell=snk_c,
                        arrival_ns=arrival,
                        setup_ns=setup,
                        period_ns=period,
                        fmax_mhz=fmax,
                        logic_ns=s_log,
                        route_ns=s_rte + r_dly,
                        hops=s_hops + [hop],
                    )
            elif snk_type == "OBUF" and snk_p == "I":
                r_dly = net_sink_delay(b, snk_c, snk_p)
                tot = s_tot + r_dly + timing.io_delay
                if worst_io is None or tot > worst_io.period_ns:
                    hop = PathHop(snk_c, snk_type, snk_p, nname, timing.io_delay, r_dly, tot)
                    worst_io = CriticalPath(
                        clock_domain="IO",
                        launch_cell=launch_c,
                        capture_cell=snk_c,
                        arrival_ns=tot,
                        setup_ns=0.0,
                        period_ns=tot,
                        fmax_mhz=1000.0 / tot if tot > 0 else 0.0,
                        logic_ns=s_log + timing.io_delay,
                        route_ns=s_rte + r_dly,
                        hops=s_hops + [hop],
                    )

    return STAReport(
        speed_grade=timing.speed_grade,
        total_routed_nets=total_routed_nets,
        total_pips=total_pips,
        max_fanout=max_fanout,
        domains=domains,
        io_path=worst_io,
    )


def load_nextpnr_timing(timing_json_path: str) -> Dict[str, float]:
    """Extract per-clock achieved Fmax (MHz) from a nextpnr-himbaechel `timing.json`."""
    with open(timing_json_path) as f:
        data = json.load(f)
    out: Dict[str, float] = {}
    for clk, info in data.get("fmax", {}).items():
        if isinstance(info, dict) and "achieved" in info:
            out[clk] = float(info["achieved"])
    return out
