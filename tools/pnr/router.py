#!/usr/bin/env python3
"""Phase 2: PathFinder negotiated-congestion router for GW2A-18C (Tang Nano 20K).

Routes a placed Yosys/nextpnr JSON netlist on Apicula's GW2A-18C Routing
Resource Graph (`tools/pnr/rrg.py`), runs C8/I7 Static Timing Analysis
(`tools/pnr/sta.py`), and emits a `routed.json` directly consumable by
`gowin_pack -d GW2A-18C`.
"""

from __future__ import annotations

import argparse
import copy
import heapq
import json
import os
import sys
import time
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Dict, Iterable, List, Optional, Sequence, Set, Tuple

# Ensure sibling imports work whether invoked as script or module
_THIS_DIR = os.path.dirname(os.path.abspath(__file__))
if _THIS_DIR not in sys.path:
    sys.path.insert(0, _THIS_DIR)

from rrg import GW2A18CRRG, PipEdge, ensure_apycula_importable, format_wire, parse_bel  # noqa: E402
from sta import STAReport, TimingGraph, analyze_timing, load_nextpnr_timing  # noqa: E402


@dataclass
class NetSpec:
    net_id: int
    name: str
    src_node: Optional[int]
    sink_nodes: List[int]
    is_clock: bool = False
    const_wire: Optional[str] = None  # "VCC" or "VSS" for local power-rail routing
    bufg_in_node: Optional[int] = None
    hardwired_root: Optional[str] = None  # e.g. "X1Y47/COUT0" for carry-only nets


@dataclass
class NetRoute:
    net_id: int
    root_nodes: Set[int] = field(default_factory=set)
    tree_nodes: Set[int] = field(default_factory=set)
    # dst_node -> (src_node, pip_str, dst_wire_str, delay_ns)
    edges: Dict[int, Tuple[int, str, str, float]] = field(default_factory=dict)


@dataclass
class RouteStats:
    iterations: int
    overflow: int
    routed_nets: int
    failed_sinks: int
    total_pips: int
    elapsed_s: float


class PathFinderRouter:
    """Negotiated-congestion PathFinder router over any RRG implementing:
      - out_edges(nid, occupied_luts=..., allow_xd_passthrough=...) -> Sequence[PipEdge]
      - node_pos(nid) -> (row, col)
      - node_key(nid) -> tuple
      - node_id(r, c, wire) -> int
      - timing.min_delay_per_tile: float
    """

    def __init__(
        self,
        rrg,
        occupied_luts: Optional[Set[Tuple[int, int, int]]] = None,
        max_iters: int = 30,
        init_p_fac: float = 0.5,
        p_fac_mult: float = 1.5,
        h_fac: float = 0.8,
        max_expansions: int = 60000,
    ) -> None:
        self.rrg = rrg
        self.occupied_luts = occupied_luts or set()
        self.max_iters = max_iters
        self.init_p_fac = init_p_fac
        self.p_fac_mult = p_fac_mult
        self.h_fac = h_fac
        self.max_expansions = max_expansions

        self.present_occ: Dict[int, int] = defaultdict(int)
        self.hist_cost: Dict[int, float] = defaultdict(float)
        self.routes: Dict[int, NetRoute] = {}

    def _is_power_rail(self, nid: int) -> bool:
        key = self.rrg.node_key(nid)
        return key[0] == "L" and key[3] in ("VCC", "VSS")

    def _is_global_node(self, nid: int) -> bool:
        return self.rrg.node_key(nid)[0] == "N"

    def _add_route_occ(self, route: NetRoute) -> None:
        for n in route.tree_nodes:
            if not self._is_power_rail(n):
                self.present_occ[n] += 1

    def _remove_route_occ(self, route: NetRoute) -> None:
        for n in route.tree_nodes:
            if not self._is_power_rail(n):
                c = self.present_occ.get(n, 0) - 1
                if c <= 0:
                    self.present_occ.pop(n, None)
                else:
                    self.present_occ[n] = c

    def _heuristic(self, nid: int, dst_r: int, dst_c: int, h_weight: float) -> float:
        if h_weight <= 0.0 or self._is_global_node(nid):
            return 0.0
        r, c = self.rrg.node_pos(nid)
        # Span-2/span-8 effective delay per tile is ~0.08-0.12 ns; scale conservatively
        tile_cost = max(self.rrg.timing.min_delay_per_tile * 2.5, 0.08)
        return (abs(r - dst_r) + abs(c - dst_c)) * tile_cost * h_weight

    def _is_clock_tree_node(self, nid: int) -> bool:
        wk = self.rrg.node_key(nid)
        if wk[0] == "N":
            return True
        w = wk[3]
        return w.startswith(("CLK", "GB", "GT", "SPINE", "HCLK", "PCLK", "TLBD", "TRBD", "BLBD", "BRBD"))

    def _route_clock_tree_dijkstra(
        self,
        start_node: int,
        target_sinks: Set[int],
        p_fac: float,
    ) -> Dict[int, List[Tuple[int, PipEdge]]]:
        """Single-pass multi-target Dijkstra over global clock spine/branch resources."""
        remaining = set(target_sinks)
        remaining.discard(start_node)
        if not remaining:
            return {}

        heap: List[Tuple[float, int]] = [(0.0, start_node)]
        best_g: Dict[int, float] = {start_node: 0.0}
        parent: Dict[int, Tuple[int, PipEdge]] = {}
        found: Dict[int, List[Tuple[int, PipEdge]]] = {}

        expansions = 0
        present_occ = self.present_occ
        hist_cost = self.hist_cost
        rrg = self.rrg

        while heap and remaining and expansions < 15000:
            g, u = heapq.heappop(heap)
            if g > best_g.get(u, float("inf")):
                continue
            if u in remaining:
                remaining.remove(u)
                path: List[Tuple[int, PipEdge]] = []
                cur = u
                while cur in parent:
                    prev, edge = parent[cur]
                    path.append((prev, edge))
                    cur = prev
                path.reverse()
                found[u] = path
                if not remaining:
                    break

            expansions += 1
            for edge in rrg.out_edges(u, occupied_luts=self.occupied_luts, allow_xd_passthrough=False):
                v = edge.dst_node
                if v not in target_sinks and not self._is_clock_tree_node(v):
                    continue
                base = edge.delay_ns if edge.delay_ns > 0.02 else 0.02
                occ = present_occ.get(v, 0)
                h_pen = hist_cost.get(v, 0.0)
                ng = g + base * (1.0 + h_pen) * (1.0 + p_fac * occ)
                if ng < best_g.get(v, float("inf")):
                    best_g[v] = ng
                    parent[v] = (u, edge)
                    heapq.heappush(heap, (ng, v))
        return found

    def _astar_to_sink(
        self,
        start_nodes: Iterable[int],
        sink_node: int,
        p_fac: float,
        h_weight: float = 1.0,
        bbox: Optional[Tuple[int, int, int, int]] = None,
        allow_xd_passthrough: bool = True,
    ) -> Optional[List[Tuple[int, PipEdge]]]:
        """Find minimum-cost path from any node in `start_nodes` to `sink_node`."""
        dst_r, dst_c = self.rrg.node_pos(sink_node)
        heap: List[Tuple[float, float, int]] = []
        best_g: Dict[int, float] = {}
        parent: Dict[int, Tuple[int, PipEdge]] = {}

        for s in start_nodes:
            best_g[s] = 0.0
            h = self._heuristic(s, dst_r, dst_c, h_weight)
            heapq.heappush(heap, (h, 0.0, s))

        expansions = 0
        present_occ = self.present_occ
        hist_cost = self.hist_cost
        rrg = self.rrg
        occ_luts = self.occupied_luts
        min_r, max_r, min_c, max_c = bbox if bbox is not None else (-10**9, 10**9, -10**9, 10**9)

        while heap and expansions < self.max_expansions:
            _f, g, u = heapq.heappop(heap)
            if g > best_g.get(u, float("inf")):
                continue
            if u == sink_node:
                path: List[Tuple[int, PipEdge]] = []
                cur = sink_node
                while cur in parent:
                    prev, edge = parent[cur]
                    path.append((prev, edge))
                    cur = prev
                path.reverse()
                return path

            expansions += 1
            for edge in rrg.out_edges(u, occupied_luts=occ_luts, allow_xd_passthrough=allow_xd_passthrough):
                v = edge.dst_node
                if bbox is not None and v != sink_node and not self._is_global_node(v):
                    vr, vc = rrg.node_pos(v)
                    if vr < min_r or vr > max_r or vc < min_c or vc > max_c:
                        continue
                base = edge.delay_ns if edge.delay_ns > 0.02 else 0.02
                if edge.is_passthrough_xd:
                    base += 0.45

                occ = present_occ.get(v, 0)
                h_pen = hist_cost.get(v, 0.0)
                step = base * (1.0 + h_pen) * (1.0 + p_fac * occ)
                ng = g + step
                if ng < best_g.get(v, float("inf")):
                    best_g[v] = ng
                    parent[v] = (u, edge)
                    nf = ng + self._heuristic(v, dst_r, dst_c, h_weight)
                    heapq.heappush(heap, (nf, ng, v))
        return None

    def _route_const_net(self, net: NetSpec, p_fac: float) -> Tuple[NetRoute, int]:
        """Route VCC/VSS sinks from local tile power rails."""
        route = NetRoute(net_id=net.net_id)
        failed = 0
        const_w = net.const_wire or "VCC"
        rows, cols = self.rrg.rows, self.rrg.cols

        for sink in net.sink_nodes:
            if sink in route.tree_nodes:
                continue
            sr, sc = self.rrg.node_pos(sink)
            seeds: List[int] = []
            for dr in (0, -1, 1):
                for dc in (0, -1, 1):
                    rr, cc = sr + dr, sc + dc
                    if 0 <= rr < rows and 0 <= cc < cols:
                        seeds.append(self.rrg.node_id(rr, cc, const_w))

            bbox = (max(0, sr - 3), min(rows - 1, sr + 3), max(0, sc - 3), min(cols - 1, sc + 3))
            path = self._astar_to_sink(seeds, sink, p_fac=p_fac, h_weight=1.0, bbox=bbox, allow_xd_passthrough=False)
            if path is None:
                for dr in (-2, -1, 0, 1, 2):
                    for dc in (-2, -1, 0, 1, 2):
                        rr, cc = sr + dr, sc + dc
                        if 0 <= rr < rows and 0 <= cc < cols:
                            seeds.append(self.rrg.node_id(rr, cc, const_w))
                path = self._astar_to_sink(seeds, sink, p_fac=p_fac, h_weight=0.6, bbox=None, allow_xd_passthrough=False)

            if path is None:
                failed += 1
                continue

            if path:
                route.root_nodes.add(path[0][0])
                route.tree_nodes.add(path[0][0])
            for prev, edge in path:
                route.tree_nodes.add(prev)
                route.tree_nodes.add(edge.dst_node)
                route.edges.setdefault(
                    edge.dst_node,
                    (prev, edge.pip_str, edge.dst_wire_str, edge.delay_ns),
                )
        return route, failed

    def _route_single_net(self, net: NetSpec, p_fac: float) -> Tuple[NetRoute, int]:
        if net.const_wire is not None:
            return self._route_const_net(net, p_fac)

        route = NetRoute(net_id=net.net_id)
        if net.src_node is None:
            return route, 0

        route.root_nodes.add(net.src_node)
        route.tree_nodes.add(net.src_node)
        failed = 0

        # If this is a clock net with a BUFG, route source -> BUFG input first,
        # then fan out across the global clock spine in ONE multi-target Dijkstra pass.
        if net.is_clock and net.bufg_in_node is not None:
            if net.bufg_in_node not in route.tree_nodes:
                path = self._astar_to_sink(
                    route.tree_nodes,
                    net.bufg_in_node,
                    p_fac=p_fac,
                    h_weight=1.0,
                    allow_xd_passthrough=False,
                )
                if path is not None:
                    for prev, edge in path:
                        route.tree_nodes.add(prev)
                        route.tree_nodes.add(edge.dst_node)
                        route.edges.setdefault(
                            edge.dst_node,
                            (prev, edge.pip_str, edge.dst_wire_str, edge.delay_ns),
                        )
            if net.bufg_in_node in route.tree_nodes:
                clk_paths = self._route_clock_tree_dijkstra(
                    net.bufg_in_node, set(net.sink_nodes), p_fac=p_fac
                )
                for _sink, path in clk_paths.items():
                    for prev, edge in path:
                        route.tree_nodes.add(prev)
                        route.tree_nodes.add(edge.dst_node)
                        route.edges.setdefault(
                            edge.dst_node,
                            (prev, edge.pip_str, edge.dst_wire_str, edge.delay_ns),
                        )

        src_r, src_c = self.rrg.node_pos(net.src_node)
        ordered_sinks = sorted(
            net.sink_nodes,
            key=lambda s: abs(self.rrg.node_pos(s)[0] - src_r) + abs(self.rrg.node_pos(s)[1] - src_c),
        )

        # Compute net bounding box for fast A* pruning on first attempt
        all_r = [src_r] + [self.rrg.node_pos(s)[0] for s in ordered_sinks]
        all_c = [src_c] + [self.rrg.node_pos(s)[1] for s in ordered_sinks]
        margin = 5
        net_bbox = (min(all_r) - margin, max(all_r) + margin, min(all_c) - margin, max(all_c) + margin)

        for sink in ordered_sinks:
            if sink in route.tree_nodes:
                continue
            path = self._astar_to_sink(
                route.tree_nodes,
                sink,
                p_fac=p_fac,
                h_weight=1.0,
                bbox=net_bbox,
                allow_xd_passthrough=not net.is_clock,
            )
            if path is None:
                # Unconstrained fallback
                path = self._astar_to_sink(
                    route.tree_nodes,
                    sink,
                    p_fac=p_fac,
                    h_weight=0.7,
                    bbox=None,
                    allow_xd_passthrough=not net.is_clock,
                )
            if path is None:
                failed += 1
                continue
            for prev, edge in path:
                route.tree_nodes.add(prev)
                route.tree_nodes.add(edge.dst_node)
                route.edges.setdefault(
                    edge.dst_node,
                    (prev, edge.pip_str, edge.dst_wire_str, edge.delay_ns),
                )
        return route, failed

    def route_all(self, nets: Sequence[NetSpec]) -> RouteStats:
        t0 = time.perf_counter()
        # Order: clock nets first, then signal nets (higher fanout first), then VCC/VSS last
        ordered = sorted(
            nets,
            key=lambda n: (
                0 if n.is_clock else (2 if n.const_wire is not None else 1),
                -len(n.sink_nodes),
                n.net_id,
            ),
        )

        p_fac = self.init_p_fac
        failed_by_net: Dict[int, int] = {}
        iterations = 0

        for it in range(1, self.max_iters + 1):
            iterations = it
            if it == 1:
                to_route = ordered
            else:
                overused = {n for n, c in self.present_occ.items() if c > 1}
                if not overused:
                    break
                for n in overused:
                    self.hist_cost[n] += self.h_fac * (self.present_occ[n] - 1)
                p_fac *= self.p_fac_mult
                to_route = [
                    net
                    for net in ordered
                    if net.net_id in self.routes and (self.routes[net.net_id].tree_nodes & overused)
                ]

            for net in to_route:
                old = self.routes.get(net.net_id)
                if old is not None:
                    self._remove_route_occ(old)
                route, failed = self._route_single_net(net, p_fac=p_fac)
                self.routes[net.net_id] = route
                self._add_route_occ(route)
                failed_by_net[net.net_id] = failed

            overflow = sum(c - 1 for c in self.present_occ.values() if c > 1)
            if overflow == 0:
                break

        overflow = sum(c - 1 for c in self.present_occ.values() if c > 1)
        total_pips = sum(len(r.edges) for r in self.routes.values())
        return RouteStats(
            iterations=iterations,
            overflow=overflow,
            routed_nets=len([r for r in self.routes.values() if r.edges or r.root_nodes]),
            failed_sinks=sum(failed_by_net.values()),
            total_pips=total_pips,
            elapsed_s=time.perf_counter() - t0,
        )


def _extract_raw_nets_and_occupied(
    netlist: dict, rrg: GW2A18CRRG
) -> Tuple[List["NativeNetSpec"], Set[Tuple[int, int, int]], Dict[int, str]]:
    """Extract routable nets as raw (row, col, wire) tuples, occupied LUTs, and bit->netname."""
    from native_router import NativeNetSpec

    top = next(iter(netlist["modules"].values()))
    cells = top.get("cells", {})
    netnames = top.get("netnames", {})

    bit_to_name: Dict[int, str] = {}
    for nname, ndata in netnames.items():
        for b in ndata.get("bits", []):
            if isinstance(b, int):
                bit_to_name.setdefault(b, nname)

    occupied_luts: Set[Tuple[int, int, int]] = set()
    bufg_bel_by_name: Dict[str, str] = {}
    drivers: Dict[int, Tuple[str, str, str]] = {}
    sinks: Dict[int, List[Tuple[str, str, str]]] = defaultdict(list)

    for cname, cdata in cells.items():
        ctype = cdata.get("type", "")
        attrs = cdata.get("attributes", {})
        bel_str = attrs.get("NEXTPNR_BEL") or attrs.get("BEL", "")
        parsed = parse_bel(bel_str)
        if parsed is not None:
            r, c, bel = parsed
            if bel.startswith(("LUT", "ALU")) and bel[-1].isdigit():
                occupied_luts.add((r, c, int(bel[-1])))
        if ctype == "BUFG" and bel_str:
            bufg_bel_by_name[cname] = bel_str

        dirs = cdata.get("port_directions", {})
        conns = cdata.get("connections", {})
        out_ports = {p for p, d in dirs.items() if d == "output"}
        if not out_ports:
            if ctype == "ALU":
                out_ports = {p for p in ("SUM", "COUT") if p in conns}
            elif ctype.startswith("LUT"):
                out_ports = {"F"} & set(conns.keys())
            elif ctype.startswith("MUX2_LUT"):
                out_ports = {"O"} & set(conns.keys())

        for port, bits in conns.items():
            for b in bits:
                if not isinstance(b, int):
                    continue
                if port in out_ports:
                    drivers[b] = (cname, ctype, port)
                else:
                    sinks[b].append((cname, ctype, port))

    bufg_for_bit: Dict[int, str] = {}
    for b in drivers:
        nname = bit_to_name.get(b, "")
        for bc, bbel in bufg_bel_by_name.items():
            if nname and (bc == f"{nname}_BUFG" or bc.startswith(f"{nname}_BUFG")):
                bufg_for_bit[b] = bbel
                break

    specs: List[NativeNetSpec] = []
    all_bits = sorted(set(drivers.keys()) | set(sinks.keys()))
    for b in all_bits:
        nname = bit_to_name.get(b, f"net_{b}")
        drv = drivers.get(b)
        snk_list = sinks.get(b, [])
        if drv is None:
            continue

        drv_c, drv_t, drv_p = drv
        drv_bel = cells[drv_c].get("attributes", {}).get("NEXTPNR_BEL") or cells[drv_c].get("attributes", {}).get("BEL", "")

        if drv_t in ("GOWIN_VCC", "GOWIN_GND"):
            const_w = "VCC" if drv_t == "GOWIN_VCC" else "VSS"
            sink_tws = []
            for sc, st, sp in snk_list:
                sbel = cells[sc].get("attributes", {}).get("NEXTPNR_BEL") or cells[sc].get("attributes", {}).get("BEL", "")
                tw = rrg.cell_pin_wire(st, sbel, sp)
                if tw is not None:
                    sink_tws.append(tw)
            if sink_tws:
                specs.append(
                    NativeNetSpec(
                        net_id=b, name=nname, src_tw=None,
                        sink_tws=sorted(set(sink_tws)), const_wire=const_w,
                    )
                )
            continue

        src_tw = rrg.cell_pin_wire(drv_t, drv_bel, drv_p)
        if src_tw is None:
            if drv_t == "ALU" and drv_p == "COUT":
                parsed = parse_bel(drv_bel)
                if parsed is not None:
                    r, c, bel = parsed
                    idx = bel[3:] if bel.startswith("ALU") else "0"
                    specs.append(
                        NativeNetSpec(
                            net_id=b, name=nname, src_tw=None, sink_tws=[],
                            hardwired_root=format_wire(r, c, f"COUT{idx}"),
                        )
                    )
            continue

        sink_tws = []
        is_clock = False
        for sc, st, sp in snk_list:
            if sp in ("CLK", "CLKA", "CLKB"):
                is_clock = True
            sbel = cells[sc].get("attributes", {}).get("NEXTPNR_BEL") or cells[sc].get("attributes", {}).get("BEL", "")
            tw = rrg.cell_pin_wire(st, sbel, sp)
            if tw is not None:
                sink_tws.append(tw)

        bufg_in_tw = None
        if is_clock and b in bufg_for_bit:
            bufg_in_tw = rrg.cell_pin_wire("BUFG", bufg_for_bit[b], "I")

        if not sink_tws:
            specs.append(
                NativeNetSpec(
                    net_id=b, name=nname, src_tw=None, sink_tws=[],
                    hardwired_root=format_wire(*src_tw),
                )
            )
            continue

        specs.append(
            NativeNetSpec(
                net_id=b, name=nname, src_tw=src_tw,
                sink_tws=sorted(set(sink_tws)),
                is_clock=is_clock, bufg_in_tw=bufg_in_tw,
            )
        )

    return specs, occupied_luts, bit_to_name


def _serialize_routing(spec: NetSpec, route: Optional[NetRoute], rrg: GW2A18CRRG) -> str:
    if spec.hardwired_root is not None:
        return f"{spec.hardwired_root};;1"
    if route is None:
        return ""

    triples: List[str] = []
    strength = "5" if spec.is_clock else "1"
    if spec.const_wire is None:
        for rn in sorted(route.root_nodes):
            triples.append(f"{rrg.node_root_wire_str(rn)};;{strength}")
    for _dst, (_src, pip_str, dst_wire_str, _dly) in route.edges.items():
        triples.append(f"{dst_wire_str};{pip_str};{strength}")
    return ";".join(triples)


def _serialize_native_routing(spec, route, nrouter) -> str:
    if spec.hardwired_root is not None:
        return f"{spec.hardwired_root};;1"
    if route is None:
        return ""

    triples: List[str] = []
    strength = "5" if spec.is_clock else "1"
    if spec.const_wire is None:
        for rn in sorted(route.root_nodes):
            triples.append(f"{nrouter.node_root_wire_str(rn)};;{strength}")
    for _dst, eid in route.edge_ids.items():
        triples.append(nrouter.format_edge_triple(eid, strength))
    return ";".join(triples)


def route_netlist(
    netlist: dict,
    rrg: Optional[GW2A18CRRG] = None,
    max_iters: int = 30,
    engine: str = "auto",
) -> Tuple[dict, RouteStats, STAReport]:
    """Strip existing ROUTING, route all nets with PathFinder, emit routed JSON, and run STA."""
    if rrg is None:
        rrg = GW2A18CRRG()

    out = copy.deepcopy(netlist)
    top = next(iter(out["modules"].values()))

    # Strip all pre-existing ROUTING attributes so every route is freshly computed
    for ndata in top.get("netnames", {}).values():
        attrs = ndata.setdefault("attributes", {})
        attrs["ROUTING"] = ""

    use_native = engine in ("auto", "native")
    nlib = None
    if use_native:
        from native_router import NativeGW2A18CRouter, load_native_lib
        nlib = load_native_lib()
        if nlib is None and engine == "native":
            raise RuntimeError("Native C99 router requested but clang/gcc is unavailable")

    raw_specs, occupied_luts, _bit_to_name = _extract_raw_nets_and_occupied(out, rrg)

    if nlib is not None and use_native:
        timing_graph = TimingGraph(out, rrg)
        nrouter = NativeGW2A18CRouter(rrg, occupied_luts=occupied_luts, max_iters=max_iters)
        try:
            iters, overflow, routed_nets, failed_sinks, total_pips, elapsed_s = nrouter.route_all(
                raw_specs, timing_graph=timing_graph
            )
            stats = RouteStats(
                iterations=iters,
                overflow=overflow,
                routed_nets=routed_nets,
                failed_sinks=failed_sinks,
                total_pips=total_pips,
                elapsed_s=elapsed_s,
            )
            spec_by_bit = {s.net_id: s for s in raw_specs}
            emitted_bits: Set[int] = set()
            for nname, ndata in top.get("netnames", {}).items():
                bits = ndata.get("bits", [])
                if len(bits) == 1 and isinstance(bits[0], int):
                    b = bits[0]
                    if b in spec_by_bit and b not in emitted_bits:
                        spec = spec_by_bit[b]
                        ndata["attributes"]["ROUTING"] = _serialize_native_routing(
                            spec, nrouter.routes.get(b), nrouter
                        )
                        emitted_bits.add(b)
                else:
                    chunks: List[str] = []
                    for b in bits:
                        if isinstance(b, int) and b in spec_by_bit and b not in emitted_bits:
                            rstr = _serialize_native_routing(spec_by_bit[b], nrouter.routes.get(b), nrouter)
                            if rstr:
                                chunks.append(rstr)
                            emitted_bits.add(b)
                    if chunks:
                        ndata["attributes"]["ROUTING"] = ";".join(chunks)
        finally:
            nrouter.close()
    else:
        # Pure-Python PathFinder fallback
        py_specs: List[NetSpec] = []
        for s in raw_specs:
            if s.hardwired_root is not None:
                py_specs.append(NetSpec(net_id=s.net_id, name=s.name, src_node=None, sink_nodes=[], hardwired_root=s.hardwired_root))
            elif s.const_wire is not None:
                py_specs.append(
                    NetSpec(
                        net_id=s.net_id, name=s.name, src_node=None,
                        sink_nodes=sorted({rrg.node_id(*tw) for tw in s.sink_tws}),
                        const_wire=s.const_wire,
                    )
                )
            elif s.src_tw is not None:
                py_specs.append(
                    NetSpec(
                        net_id=s.net_id, name=s.name,
                        src_node=rrg.node_id(*s.src_tw),
                        sink_nodes=sorted({rrg.node_id(*tw) for tw in s.sink_tws}),
                        is_clock=s.is_clock,
                        bufg_in_node=rrg.node_id(*s.bufg_in_tw) if s.bufg_in_tw is not None else None,
                    )
                )

        routable = [s for s in py_specs if s.hardwired_root is None]
        spec_by_bit = {s.net_id: s for s in py_specs}

        pf = PathFinderRouter(rrg, occupied_luts=occupied_luts, max_iters=max_iters)
        stats = pf.route_all(routable)

        emitted_bits = set()
        for nname, ndata in top.get("netnames", {}).items():
            bits = ndata.get("bits", [])
            if len(bits) == 1 and isinstance(bits[0], int):
                b = bits[0]
                if b in spec_by_bit and b not in emitted_bits:
                    spec = spec_by_bit[b]
                    ndata["attributes"]["ROUTING"] = _serialize_routing(spec, pf.routes.get(b), rrg)
                    emitted_bits.add(b)
            else:
                chunks = []
                for b in bits:
                    if isinstance(b, int) and b in spec_by_bit and b not in emitted_bits:
                        rstr = _serialize_routing(spec_by_bit[b], pf.routes.get(b), rrg)
                        if rstr:
                            chunks.append(rstr)
                        emitted_bits.add(b)
                if chunks:
                    ndata["attributes"]["ROUTING"] = ";".join(chunks)

    sta_report = analyze_timing(out, rrg=rrg)
    return out, stats, sta_report


def main() -> int:
    ensure_apycula_importable()

    ap = argparse.ArgumentParser(description="PathFinder router + C8/I7 STA for GW2A-18C.")
    ap.add_argument("input_json", help="Placed Yosys/nextpnr JSON netlist")
    ap.add_argument("-o", "--output", required=True, help="Output routed JSON path (for gowin_pack)")
    ap.add_argument("--max-iters", type=int, default=30, help="Max PathFinder iterations (default: 30)")
    ap.add_argument("--engine", choices=("auto", "native", "python"), default="auto", help="Routing engine (default: auto)")
    ap.add_argument("--compare-timing", help="Optional nextpnr timing.json for Fmax comparison")
    args = ap.parse_args()

    with open(args.input_json) as f:
        netlist = json.load(f)

    rrg = GW2A18CRRG()
    routed, stats, sta = route_netlist(netlist, rrg=rrg, max_iters=args.max_iters, engine=args.engine)

    with open(args.output, "w") as f:
        json.dump(routed, f)

    print(
        f"PathFinder ({args.engine}) routed {stats.routed_nets} nets ({stats.total_pips} PIPs) "
        f"in {stats.iterations} iter(s), overflow={stats.overflow}, "
        f"failed_sinks={stats.failed_sinks}, time={stats.elapsed_s:.2f}s"
    )
    for line in sta.summary_lines():
        print(line)

    if args.compare_timing and os.path.exists(args.compare_timing):
        ref = load_nextpnr_timing(args.compare_timing)
        if ref:
            print("Comparison vs nextpnr-himbaechel timing.json:")
            for clk, ref_mhz in sorted(ref.items()):
                ours = sta.domains.get(clk)
                ours_str = f"{ours.fmax_mhz:.2f} MHz" if ours else "n/a"
                print(f"  {clk}: ours={ours_str} vs nextpnr={ref_mhz:.2f} MHz")

    return 0 if (stats.overflow == 0 and stats.failed_sinks == 0) else 1


if __name__ == "__main__":
    raise SystemExit(main())
