"""ctypes bridge to the native C99 CSR GW2A-18C RRG and PathFinder kernel (`astar_core.c`).

Auto-compiles `_astar_core.dylib` (macOS) / `_astar_core.so` (Linux) with `clang -O3`
when missing or older than `astar_core.c`. Falls back cleanly if no C compiler is present.
"""

from __future__ import annotations

import ctypes
import os
import re
import shutil
import subprocess
import sys
import time
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Set, Tuple

_THIS_DIR = os.path.dirname(os.path.abspath(__file__))
if _THIS_DIR not in sys.path:
    sys.path.insert(0, _THIS_DIR)

from rrg import GW2A18CRRG, format_pip, format_wire  # noqa: E402

_INTERTILE_RE = re.compile(r"^([NSEW])([128])(\d)(\d)$")
_DIR_IDX = {"N": 0, "S": 1, "E": 2, "W": 3}
_LEN_IDX = {"1": 0, "2": 1, "8": 2}
_INTER_ALIASES = {
    "E110": "EW10", "W110": "EW10",
    "E120": "EW20", "W120": "EW20",
    "S110": "SN10", "N110": "SN10",
    "S120": "SN20", "N120": "SN20",
}

_LIB_CACHE: Optional[ctypes.CDLL] = None


def load_native_lib() -> Optional[ctypes.CDLL]:
    """Compile (if needed) and load `_astar_core` shared library, or return None."""
    global _LIB_CACHE
    if _LIB_CACHE is not None:
        return _LIB_CACHE

    c_src = os.path.join(_THIS_DIR, "astar_core.c")
    ext = ".dylib" if sys.platform == "darwin" else ".so"
    lib_path = os.path.join(_THIS_DIR, f"_astar_core{ext}")

    need_build = (not os.path.exists(lib_path)) or (
        os.path.exists(c_src) and os.path.getmtime(c_src) > os.path.getmtime(lib_path)
    )
    if need_build:
        cc = shutil.which("clang") or shutil.which("gcc")
        if not cc or not os.path.exists(c_src):
            return None
        proc = subprocess.run(
            [cc, "-O3", "-shared", "-fPIC", "-o", lib_path, c_src],
            capture_output=True,
            text=True,
        )
        if proc.returncode != 0:
            return None

    lib = ctypes.CDLL(lib_path)
    _bind_signatures(lib)
    _LIB_CACHE = lib
    return lib


def _bind_signatures(lib: ctypes.CDLL) -> None:
    c_i8p = ctypes.POINTER(ctypes.c_int8)
    c_u8p = ctypes.POINTER(ctypes.c_uint8)
    c_u16p = ctypes.POINTER(ctypes.c_uint16)
    c_i32 = ctypes.c_int32
    c_i32p = ctypes.POINTER(ctypes.c_int32)
    c_fp = ctypes.POINTER(ctypes.c_float)
    c_vp = ctypes.c_void_p

    lib.rrg_create.argtypes = [
        c_i32, c_i32, c_i32,
        c_fp, c_i8p, c_i8p, c_i8p, c_i8p, c_i8p, c_u8p, c_i8p,
        c_i32p, c_i32p,
        c_i32, c_i32p, c_u8p, c_u8p, c_u16p,
        c_i32, c_i32p, c_u16p, c_u16p,
        c_i32p, c_u8p, c_u8p,
    ]
    lib.rrg_create.restype = c_vp

    lib.rrg_destroy.argtypes = [c_vp]
    lib.rrg_destroy.restype = None

    lib.rrg_num_nodes.argtypes = [c_vp]
    lib.rrg_num_nodes.restype = c_i32
    lib.rrg_num_edges.argtypes = [c_vp]
    lib.rrg_num_edges.restype = c_i32

    lib.rrg_lookup_node.argtypes = [c_vp, c_i32, c_i32, c_i32]
    lib.rrg_lookup_node.restype = c_i32

    lib.rrg_node_pos.argtypes = [c_vp, c_i32, c_i32p, c_i32p]
    lib.rrg_node_pos.restype = None

    lib.rrg_node_root.argtypes = [c_vp, c_i32, c_i32p, c_i32p, c_i32p]
    lib.rrg_node_root.restype = None

    lib.rrg_edge_info.argtypes = [c_vp, c_i32, c_i32p, c_i32p, c_i32p, c_i32p, c_i32p, c_fp]
    lib.rrg_edge_info.restype = None

    lib.pf_add_occ.argtypes = [c_vp, c_i32p, c_i32]
    lib.pf_add_occ.restype = None
    lib.pf_sub_occ.argtypes = [c_vp, c_i32p, c_i32]
    lib.pf_sub_occ.restype = None
    lib.pf_count_overflow.argtypes = [c_vp]
    lib.pf_count_overflow.restype = c_i32
    lib.pf_update_hist.argtypes = [c_vp, ctypes.c_float]
    lib.pf_update_hist.restype = c_i32
    lib.pf_net_is_congested.argtypes = [c_vp, c_i32p, c_i32]
    lib.pf_net_is_congested.restype = c_i32

    lib.pf_astar_sink.argtypes = [
        c_vp, c_i32p, c_i32, c_i32,
        ctypes.c_float, ctypes.c_float, ctypes.c_float,
        c_i32, c_i32, c_i32, c_i32,
        c_i32, c_i32, c_i32,
        c_i32p, c_i32,
    ]
    lib.pf_astar_sink.restype = c_i32

    lib.pf_dijkstra_clock.argtypes = [
        c_vp, c_i32, c_i32p, c_i32,
        ctypes.c_float, c_i32,
        c_i32p, c_i32,
    ]
    lib.pf_dijkstra_clock.restype = c_i32


@dataclass
class NativeNetSpec:
    net_id: int
    name: str
    src_tw: Optional[Tuple[int, int, str]]
    sink_tws: List[Tuple[int, int, str]]
    is_clock: bool = False
    const_wire: Optional[str] = None
    bufg_in_tw: Optional[Tuple[int, int, str]] = None
    hardwired_root: Optional[str] = None


@dataclass
class NativeRoute:
    net_id: int
    root_nodes: Set[int] = field(default_factory=set)
    tree_nodes: Set[int] = field(default_factory=set)
    edge_ids: Dict[int, int] = field(default_factory=dict)  # dst_node -> edge_id


class NativeGW2A18CRouter:
    """Native C99 CSR PathFinder router over the full GW2A-18C fabric."""

    def __init__(
        self,
        rrg: GW2A18CRRG,
        occupied_luts: Set[Tuple[int, int, int]],
        max_iters: int = 30,
        init_p_fac: float = 0.5,
        p_fac_mult: float = 1.5,
        h_fac: float = 0.8,
        max_expansions: int = 300000,
    ) -> None:
        lib = load_native_lib()
        if lib is None:
            raise RuntimeError("Native C99 A* library unavailable")
        self.lib = lib
        self.rrg = rrg
        self.db = rrg.db
        self.rows = rrg.rows
        self.cols = rrg.cols
        self.max_iters = max_iters
        self.init_p_fac = init_p_fac
        self.p_fac_mult = p_fac_mult
        self.h_fac = h_fac
        self.max_expansions = max_expansions
        self.tile_cost = max(rrg.timing.min_delay_per_tile * 2.5, 0.08)

        self.wire_to_id: Dict[str, int] = {}
        self.id_to_wire: List[str] = []
        self.ctx = self._build_native_rrg(occupied_luts)
        self.num_nodes = int(self.lib.rrg_num_nodes(self.ctx))
        self.num_edges = int(self.lib.rrg_num_edges(self.ctx))
        self.routes: Dict[int, NativeRoute] = {}

        # Reusable output buffer for A* / clock Dijkstra
        self._out_buf_cap = 16384
        self._out_buf = (ctypes.c_int32 * self._out_buf_cap)()

    def close(self) -> None:
        if getattr(self, "ctx", None):
            self.lib.rrg_destroy(self.ctx)
            self.ctx = None

    def __del__(self) -> None:
        self.close()

    def _intern_wire(self, w: str) -> int:
        wid = self.wire_to_id.get(w)
        if wid is None:
            wid = len(self.id_to_wire)
            self.wire_to_id[w] = wid
            self.id_to_wire.append(w)
        return wid

    def _build_native_rrg(self, occupied_luts: Set[Tuple[int, int, int]]) -> ctypes.c_void_p:
        db = self.db
        rows, cols = self.rows, self.cols

        # Ensure XD0..5, VCC, VSS, and all intertile sources are interned
        for i in range(6):
            self._intern_wire(f"XD{i}")
        self._intern_wire("VCC")
        self._intern_wire("VSS")

        # 1. Deduplicate tile templates (including per-tile db.hclk_pips where present)
        hclk_pips = getattr(db, "hclk_pips", {}) or {}
        tpl_id_by_key: Dict[tuple, int] = {}
        tpl_offsets = [0]
        tpl_src_w: List[int] = []
        tpl_dst_w: List[int] = []
        grid_tpl = [0] * (rows * cols)
        has_clb_xd = [0] * (rows * cols)

        for r in range(rows):
            for c in range(cols):
                t = db[r, c]
                tidx = r * cols + c
                if "DFF0" in t.bels:
                    has_clb_xd[tidx] = 1
                hclk_tile = hclk_pips.get((r, c))
                tkey = (id(t), (r, c) if hclk_tile else None)
                tid = tpl_id_by_key.get(tkey)
                if tid is None:
                    tid = len(tpl_id_by_key)
                    tpl_id_by_key[tkey] = tid
                    for dst_w, srcs in t.pips.items():
                        dw = self._intern_wire(dst_w)
                        for src_w in srcs.keys():
                            tpl_src_w.append(self._intern_wire(src_w))
                            tpl_dst_w.append(dw)
                    for dst_w, srcs in t.clock_pips.items():
                        dw = self._intern_wire(dst_w)
                        for src_w in srcs.keys():
                            tpl_src_w.append(self._intern_wire(src_w))
                            tpl_dst_w.append(dw)
                    if hclk_tile:
                        for dst_w, srcs in hclk_tile.items():
                            dw = self._intern_wire(dst_w)
                            for src_w in srcs.keys():
                                tpl_src_w.append(self._intern_wire(src_w))
                                tpl_dst_w.append(dw)
                    tpl_offsets.append(len(tpl_src_w))
                grid_tpl[tidx] = tid

        # 2. Pack db.nodes
        dbnode_offsets = [0]
        dbnode_r: List[int] = []
        dbnode_c: List[int] = []
        dbnode_w: List[int] = []
        for _name, (_wtype, members) in db.nodes.items():
            for r, c, w in sorted(members):
                dbnode_r.append(r)
                dbnode_c.append(c)
                dbnode_w.append(self._intern_wire(w))
            dbnode_offsets.append(len(dbnode_r))

        # 3. Build wire metadata tables
        num_wires = len(self.id_to_wire)
        wire_delay = (ctypes.c_float * num_wires)()
        wire_intertile = (ctypes.c_int8 * num_wires)()
        wire_dir = (ctypes.c_int8 * num_wires)()
        wire_len_idx = (ctypes.c_int8 * num_wires)()
        wire_num = (ctypes.c_int8 * num_wires)()
        wire_seg = (ctypes.c_int8 * num_wires)()
        wire_flags = (ctypes.c_uint8 * num_wires)()
        wire_slot = (ctypes.c_int8 * num_wires)()

        for wid, w in enumerate(self.id_to_wire):
            wire_delay[wid] = self.rrg.timing.wire_delay(w)
            wire_slot[wid] = -1
            flags = 0
            if w in ("VCC", "VSS"):
                flags |= 2  # NODE_FLAG_POWER
            if w.startswith(("CLK", "GB", "GT", "SPINE", "HCLK", "PCLK", "FCLK", "TLBD", "TRBD", "BLBD", "BRBD", "BBDHCLK", "TBDHCLK", "LBDHCLK", "RBDHCLK", "BLPLL", "BRPLL", "TLPLL", "TRPLL")):
                flags |= 4  # NODE_FLAG_CLOCK
            if len(w) == 2 and w[1] in "012345":
                if w[0] == "F":
                    flags |= 8
                    wire_slot[wid] = int(w[1])
                elif w[0] in "ABCD":
                    flags |= 16
                    wire_slot[wid] = int(w[1])
            wire_flags[wid] = flags

            if w.startswith(("SN", "EW")):
                wire_intertile[wid] = 1
            else:
                m = _INTERTILE_RE.match(w)
                if m:
                    d, l, n, s = m.groups()
                    wire_dir[wid] = _DIR_IDX[d]
                    wire_len_idx[wid] = _LEN_IDX[l]
                    wire_num[wid] = int(n)
                    wire_seg[wid] = int(s)
                    wire_intertile[wid] = 1 if s == "0" else 2

        xd_wid = (ctypes.c_int32 * 6)(*[self.wire_to_id[f"XD{i}"] for i in range(6)])
        src_lut = (ctypes.c_int32 * 120)(*([-1] * 120))
        for d_ch, d_i in _DIR_IDX.items():
            for l_ch, l_i in _LEN_IDX.items():
                for n_i in range(10):
                    raw = f"{d_ch}{l_ch}{n_i}0"
                    alias = _INTER_ALIASES.get(raw, raw)
                    wid = self.wire_to_id.get(alias, -1)
                    src_lut[(d_i * 3 + l_i) * 10 + n_i] = wid

        # 4. Occupied LUT bitmask per tile
        occ_arr = (ctypes.c_uint8 * (rows * cols))()
        for r, c, slot in occupied_luts:
            if 0 <= r < rows and 0 <= c < cols and 0 <= slot <= 5:
                occ_arr[r * cols + c] |= 1 << slot

        has_xd_arr = (ctypes.c_uint8 * (rows * cols))(*has_clb_xd)
        grid_tpl_arr = (ctypes.c_int32 * (rows * cols))(*grid_tpl)
        tpl_off_arr = (ctypes.c_int32 * len(tpl_offsets))(*tpl_offsets)
        tpl_src_arr = (ctypes.c_uint16 * len(tpl_src_w))(*tpl_src_w)
        tpl_dst_arr = (ctypes.c_uint16 * len(tpl_dst_w))(*tpl_dst_w)
        dbn_off_arr = (ctypes.c_int32 * len(dbnode_offsets))(*dbnode_offsets)
        dbn_r_arr = (ctypes.c_uint8 * len(dbnode_r))(*dbnode_r)
        dbn_c_arr = (ctypes.c_uint8 * len(dbnode_c))(*dbnode_c)
        dbn_w_arr = (ctypes.c_uint16 * len(dbnode_w))(*dbnode_w)

        return self.lib.rrg_create(
            rows, cols, num_wires,
            wire_delay, wire_intertile, wire_dir, wire_len_idx, wire_num, wire_seg, wire_flags, wire_slot,
            xd_wid, src_lut,
            len(dbnode_offsets) - 1, dbn_off_arr, dbn_r_arr, dbn_c_arr, dbn_w_arr,
            len(tpl_offsets) - 1, tpl_off_arr, tpl_src_arr, tpl_dst_arr,
            grid_tpl_arr, occ_arr, has_xd_arr,
        )

    def lookup_node(self, r: int, c: int, wire: str) -> int:
        wid = self.wire_to_id.get(wire)
        if wid is None:
            return -1
        return int(self.lib.rrg_lookup_node(self.ctx, r, c, wid))

    def node_pos(self, nid: int) -> Tuple[int, int]:
        r = ctypes.c_int32()
        c = ctypes.c_int32()
        self.lib.rrg_node_pos(self.ctx, nid, ctypes.byref(r), ctypes.byref(c))
        return int(r.value), int(c.value)

    def node_root_wire_str(self, nid: int) -> str:
        r = ctypes.c_int32()
        c = ctypes.c_int32()
        w = ctypes.c_int32()
        self.lib.rrg_node_root(self.ctx, nid, ctypes.byref(r), ctypes.byref(c), ctypes.byref(w))
        return format_wire(int(r.value), int(c.value), self.id_to_wire[int(w.value)])

    def edge_dst(self, eid: int) -> int:
        dst = ctypes.c_int32()
        r = ctypes.c_int32()
        c = ctypes.c_int32()
        sw = ctypes.c_int32()
        dw = ctypes.c_int32()
        dly = ctypes.c_float()
        self.lib.rrg_edge_info(
            self.ctx, eid,
            ctypes.byref(dst), ctypes.byref(r), ctypes.byref(c),
            ctypes.byref(sw), ctypes.byref(dw), ctypes.byref(dly),
        )
        return int(dst.value)

    def format_edge_triple(self, eid: int, strength: str) -> str:
        dst = ctypes.c_int32()
        r = ctypes.c_int32()
        c = ctypes.c_int32()
        sw = ctypes.c_int32()
        dw = ctypes.c_int32()
        dly = ctypes.c_float()
        self.lib.rrg_edge_info(
            self.ctx, eid,
            ctypes.byref(dst), ctypes.byref(r), ctypes.byref(c),
            ctypes.byref(sw), ctypes.byref(dw), ctypes.byref(dly),
        )
        rr, cc = int(r.value), int(c.value)
        sw_s = self.id_to_wire[int(sw.value)]
        dw_s = self.id_to_wire[int(dw.value)]
        return f"{format_wire(rr, cc, dw_s)};{format_pip(rr, cc, dw_s, sw_s)};{strength}"

    def _add_occ(self, nodes: Set[int]) -> None:
        if not nodes:
            return
        arr = (ctypes.c_int32 * len(nodes))(*nodes)
        self.lib.pf_add_occ(self.ctx, arr, len(nodes))

    def _sub_occ(self, nodes: Set[int]) -> None:
        if not nodes:
            return
        arr = (ctypes.c_int32 * len(nodes))(*nodes)
        self.lib.pf_sub_occ(self.ctx, arr, len(nodes))

    def _is_congested(self, nodes: Set[int]) -> bool:
        if not nodes:
            return False
        arr = (ctypes.c_int32 * len(nodes))(*nodes)
        return bool(self.lib.pf_net_is_congested(self.ctx, arr, len(nodes)))

    def _astar(
        self,
        starts: Sequence[int],
        sink: int,
        p_fac: float,
        h_weight: float,
        bbox: Optional[Tuple[int, int, int, int]],
        allow_xd: bool,
    ) -> Optional[List[int]]:
        n_s = len(starts)
        if n_s == 0:
            return None
        s_arr = (ctypes.c_int32 * n_s)(*starts)
        min_r, max_r, min_c, max_c = bbox if bbox is not None else (0, 0, 0, 0)
        n = int(
            self.lib.pf_astar_sink(
                self.ctx, s_arr, n_s, sink,
                ctypes.c_float(p_fac), ctypes.c_float(h_weight), ctypes.c_float(self.tile_cost),
                min_r, max_r, min_c, max_c,
                1 if bbox is not None else 0,
                1 if allow_xd else 0,
                self.max_expansions,
                self._out_buf, self._out_buf_cap,
            )
        )
        if n < 0:
            return None
        return [int(self._out_buf[i]) for i in range(n)]

    def _route_const_net(self, net_id: int, const_w: str, sink_nids: List[int], p_fac: float) -> Tuple[NativeRoute, int]:
        route = NativeRoute(net_id=net_id)
        failed = 0
        for sink in sink_nids:
            if sink in route.tree_nodes:
                continue
            sr, sc = self.node_pos(sink)
            seeds: List[int] = []
            for dr in (0, -1, 1):
                for dc in (0, -1, 1):
                    rr, cc = sr + dr, sc + dc
                    if 0 <= rr < self.rows and 0 <= cc < self.cols:
                        nid = self.lookup_node(rr, cc, const_w)
                        if nid >= 0:
                            seeds.append(nid)
            bbox = (max(0, sr - 3), min(self.rows - 1, sr + 3), max(0, sc - 3), min(self.cols - 1, sc + 3))
            edges = self._astar(seeds, sink, p_fac, 1.0, bbox, allow_xd=False)
            if edges is None:
                for dr in (-2, -1, 0, 1, 2):
                    for dc in (-2, -1, 0, 1, 2):
                        rr, cc = sr + dr, sc + dc
                        if 0 <= rr < self.rows and 0 <= cc < self.cols:
                            nid = self.lookup_node(rr, cc, const_w)
                            if nid >= 0:
                                seeds.append(nid)
                edges = self._astar(seeds, sink, p_fac, 0.7, None, allow_xd=False)
            if edges is None:
                failed += 1
                continue
            for eid in edges:
                dn = self.edge_dst(eid)
                route.tree_nodes.add(dn)
                route.edge_ids.setdefault(dn, eid)
        return route, failed

    def _route_single_net(
        self,
        net_id: int,
        src_nid: Optional[int],
        sink_nids: List[int],
        is_clock: bool,
        const_wire: Optional[str],
        bufg_in_nid: Optional[int],
        p_fac: float,
    ) -> Tuple[NativeRoute, int]:
        if const_wire is not None:
            return self._route_const_net(net_id, const_wire, sink_nids, p_fac)

        route = NativeRoute(net_id=net_id)
        if src_nid is None or src_nid < 0:
            return route, 0

        route.root_nodes.add(src_nid)
        route.tree_nodes.add(src_nid)
        failed = 0

        # Clock net with BUFG: route src -> BUFG input, then single-pass clock Dijkstra
        if is_clock and bufg_in_nid is not None and bufg_in_nid >= 0:
            if bufg_in_nid not in route.tree_nodes:
                edges = self._astar([src_nid], bufg_in_nid, p_fac, 1.0, None, allow_xd=False)
                if edges is not None:
                    for eid in edges:
                        dn = self.edge_dst(eid)
                        route.tree_nodes.add(dn)
                        route.edge_ids.setdefault(dn, eid)
            if bufg_in_nid in route.tree_nodes and sink_nids:
                s_arr = (ctypes.c_int32 * len(sink_nids))(*sink_nids)
                n_clk = int(
                    self.lib.pf_dijkstra_clock(
                        self.ctx, bufg_in_nid, s_arr, len(sink_nids),
                        ctypes.c_float(p_fac), 60000,
                        self._out_buf, self._out_buf_cap,
                    )
                )
                for i in range(max(0, n_clk)):
                    eid = int(self._out_buf[i])
                    dn = self.edge_dst(eid)
                    route.tree_nodes.add(dn)
                    route.edge_ids.setdefault(dn, eid)

        src_r, src_c = self.node_pos(src_nid)
        ordered_sinks = sorted(
            sink_nids,
            key=lambda s: abs(self.node_pos(s)[0] - src_r) + abs(self.node_pos(s)[1] - src_c),
        )

        # Net bounding box for fast A* pruning
        all_r = [src_r] + [self.node_pos(s)[0] for s in ordered_sinks]
        all_c = [src_c] + [self.node_pos(s)[1] for s in ordered_sinks]
        margin = 5
        net_bbox = (
            max(0, min(all_r) - margin),
            min(self.rows - 1, max(all_r) + margin),
            max(0, min(all_c) - margin),
            min(self.cols - 1, max(all_c) + margin),
        )

        for sink in ordered_sinks:
            if sink in route.tree_nodes:
                continue
            starts = list(route.tree_nodes)
            edges = self._astar(starts, sink, p_fac, 1.0, net_bbox, allow_xd=not is_clock)
            if edges is None:
                edges = self._astar(starts, sink, p_fac, 0.7, None, allow_xd=not is_clock)
            if edges is None:
                failed += 1
                continue
            for eid in edges:
                dn = self.edge_dst(eid)
                route.tree_nodes.add(dn)
                route.edge_ids.setdefault(dn, eid)
        return route, failed

    def route_all(self, specs: Sequence[NativeNetSpec]) -> Tuple[int, int, int, int, int, float]:
        """Run PathFinder negotiated congestion over all specs.

        Returns `(iterations, overflow, routed_nets, failed_sinks, total_pips, elapsed_s)`.
        """
        t0 = time.perf_counter()

        # Resolve (r, c, wire) -> native node_id once per net
        resolved = []
        for s in specs:
            if s.hardwired_root is not None:
                continue
            src_nid = self.lookup_node(*s.src_tw) if s.src_tw is not None else None
            sink_nids = sorted({nid for tw in s.sink_tws if (nid := self.lookup_node(*tw)) >= 0})
            bufg_nid = self.lookup_node(*s.bufg_in_tw) if s.bufg_in_tw is not None else None
            if s.const_wire is None and (src_nid is None or src_nid < 0 or not sink_nids):
                continue
            if s.const_wire is not None and not sink_nids:
                continue
            resolved.append((s.net_id, src_nid, sink_nids, s.is_clock, s.const_wire, bufg_nid))

        resolved.sort(
            key=lambda x: (
                0 if x[3] else (2 if x[4] is not None else 1),
                -len(x[2]),
                x[0],
            )
        )

        p_fac = self.init_p_fac
        failed_by_net: Dict[int, int] = {}
        iterations = 0

        for it in range(1, self.max_iters + 1):
            iterations = it
            if it == 1:
                to_route = resolved
            else:
                ov = int(self.lib.pf_update_hist(self.ctx, ctypes.c_float(self.h_fac)))
                if ov == 0:
                    break
                p_fac *= self.p_fac_mult
                to_route = [
                    item
                    for item in resolved
                    if item[0] in self.routes and self._is_congested(self.routes[item[0]].tree_nodes)
                ]

            for net_id, src_nid, sink_nids, is_clock, const_w, bufg_nid in to_route:
                old = self.routes.get(net_id)
                if old is not None:
                    self._sub_occ(old.tree_nodes)
                route, failed = self._route_single_net(
                    net_id, src_nid, sink_nids, is_clock, const_w, bufg_nid, p_fac
                )
                self.routes[net_id] = route
                self._add_occ(route.tree_nodes)
                failed_by_net[net_id] = failed

            overflow = int(self.lib.pf_count_overflow(self.ctx))
            if overflow == 0:
                break

        overflow = int(self.lib.pf_count_overflow(self.ctx))
        total_pips = sum(len(r.edge_ids) for r in self.routes.values())
        routed_nets = len([r for r in self.routes.values() if r.edge_ids or r.root_nodes])
        return iterations, overflow, routed_nets, sum(failed_by_net.values()), total_pips, time.perf_counter() - t0
