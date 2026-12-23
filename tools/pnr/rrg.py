"""GW2A-18C Routing Resource Graph (RRG) and C8/I7 timing model backed by Apicula chipdb.

Provides a canonical electrical-node view over `GW2A-18C.msgpack.xz`:
- Multi-tile global/macro/clock nodes from `db.nodes`
- Regular inter-tile wires (`N/S/E/W` span-1/2/8, `SN10/20`, `EW10/20`) with edge U-turn
- Local tile wires (`A..D`, `F`, `Q`, `X01..08`, `CLK`, `LSR`, `CE`, `XD`, `OF`, `SEL`, `VCC`, `VSS`)
- Lazy per-tile outgoing PIP adjacency (`tile.pips` + `tile.clock_pips` + `XD` LUT-to-DFF edges)
- C8/I7 speed-grade wire and cell timing tables
"""

from __future__ import annotations

import os
import re
import sys
from dataclasses import dataclass
from typing import Dict, Iterable, List, Optional, Sequence, Set, Tuple

DEFAULT_OSS_CAD_PYTHON = "/Users/jasonqin/Documents/Libs/oss-cad-suite/libexec/python3.11"


def ensure_apycula_importable() -> None:
    """Re-exec under oss-cad-suite's Python if `apycula` is not installed in the active interpreter."""
    try:
        import apycula  # noqa: F401
        return
    except ImportError:
        if os.path.exists(DEFAULT_OSS_CAD_PYTHON) and os.path.realpath(sys.executable) != os.path.realpath(DEFAULT_OSS_CAD_PYTHON):
            os.execv(DEFAULT_OSS_CAD_PYTHON, [DEFAULT_OSS_CAD_PYTHON] + sys.argv)
        raise


TileWire = Tuple[int, int, str]  # (row, col, wire_name)

_BEL_RE = re.compile(r"^X(\d+)Y(\d+)/(.+)$")
_INTERTILE_RE = re.compile(r"^([NSEW])([128])(\d)(\d)$")
_DFF_PREFIXES = (
    "DFF", "DFFE", "DFFS", "DFFSE", "DFFR", "DFFRE",
    "DFFP", "DFFPE", "DFFC", "DFFCE",
    "DFFN", "DFFNE", "DFFNS", "DFFNSE", "DFFNR", "DFFNRE",
    "DFFNP", "DFFNPE", "DFFNC", "DFFNCE",
)


def parse_bel(bel_str: str) -> Optional[Tuple[int, int, str]]:
    """Parse 'X<col>Y<row>/<bel>' -> (row, col, bel_name)."""
    if not bel_str:
        return None
    m = _BEL_RE.match(bel_str.strip())
    if not m:
        return None
    col, row, bel = int(m.group(1)), int(m.group(2)), m.group(3)
    return row, col, bel


def format_wire(row: int, col: int, wire: str) -> str:
    return f"X{col}Y{row}/{wire}"


def format_pip(row: int, col: int, dst_wire: str, src_wire: str) -> str:
    return f"X{col}Y{row}/{dst_wire}/{src_wire}"


def wire_delay_class(wire: str) -> str:
    """Map a GW2A-18C wire name to its C8/I7 timing table class."""
    if not wire:
        return "ISB"
    if wire.startswith("X0"):
        return "X0"
    if wire.startswith(("N1", "S1", "E1", "W1", "SN", "EW")):
        return "FX1"
    if wire.startswith(("N2", "S2", "E2", "W2")):
        return "X2"
    if wire.startswith(("N8", "S8", "E8", "W8")):
        return "X8"
    if wire.startswith(("CLK", "GB", "GT", "SPINE", "HCLK", "PCLK", "TLBD", "TRBD", "BLBD", "BRBD")):
        return "X0CLK"
    if wire.startswith(("LSR", "CE", "SEL")):
        return "X0CTL"
    if wire.startswith(("XD", "COUT", "CIN")):
        return "ISB"
    return "X0"


@dataclass(frozen=True)
class PipEdge:
    dst_node: int
    pip_str: str
    dst_wire_str: str
    delay_ns: float
    is_passthrough_xd: bool = False


class TimingModel:
    """C8/I7 speed-grade timing table extracted from Apicula chipdb."""

    def __init__(self, db, speed_grade: str = "C8/I7") -> None:
        self.speed_grade = speed_grade
        t = db.timing.get(speed_grade, {})
        self._wire_delays: Dict[str, float] = {}
        for k, vals in t.get("wire", {}).items():
            self._wire_delays[k] = float(max(vals)) if isinstance(vals, (list, tuple)) and vals else 0.15

        lut_t = t.get("lut", {})
        self.lut_delays: Dict[str, float] = {
            "I0": self._max_val(lut_t.get("a_f"), 0.55),
            "I1": self._max_val(lut_t.get("b_f"), 0.57),
            "I2": self._max_val(lut_t.get("c_f"), 0.58),
            "I3": self._max_val(lut_t.get("d_f"), 0.60),
        }
        alu_t = t.get("alu", {})
        self.alu_delays: Dict[str, float] = {
            "I0": self._max_val(alu_t.get("a_f"), 0.55),
            "I1": self._max_val(alu_t.get("b_f"), 0.57),
            "I3": self._max_val(alu_t.get("d_f"), 0.60),
            "CIN": self._max_val(alu_t.get("cin_f"), 0.25),
            "CIN_COUT": self._max_val(alu_t.get("cin_cout"), 0.05),
        }
        dff_t = t.get("dff", {})
        self.dff_clk_q: float = self._max_val(dff_t.get("clk_qpos"), 0.232)
        self.dff_setup: float = self._max_val(dff_t.get("di_clksetpos"), 0.035)
        self.mux_delay: float = self._max_val(lut_t.get("m0_f"), 0.25)
        bram_t = t.get("bram", {})
        self.bram_clk_q: float = self._max_val(bram_t.get("clka_doa"), 0.31)
        self.bram_setup: float = self._max_val(bram_t.get("ad_clksetpos"), 0.15)
        self.dsp_delay: float = 1.20
        self.io_delay: float = 0.50
        self.min_delay_per_tile: float = min(
            self._wire_delays.get("X8", 0.266) / 8.0,
            self._wire_delays.get("X2", 0.237) / 2.0,
            self._wire_delays.get("FX1", 0.168),
        )

    @staticmethod
    def _max_val(vals, default: float) -> float:
        if isinstance(vals, (list, tuple)) and vals:
            return float(max(vals))
        return default

    def wire_delay(self, wire: str) -> float:
        cls = wire_delay_class(wire)
        return self._wire_delays.get(cls, 0.15)

    def cell_comb_delay(self, cell_type: str, in_port: str, out_port: str) -> float:
        if cell_type.startswith("LUT"):
            return self.lut_delays.get(in_port, 0.58)
        if cell_type == "ALU":
            if out_port == "COUT":
                return self.alu_delays["CIN_COUT"] if in_port == "CIN" else 0.45
            return self.alu_delays.get(in_port, 0.55)
        if cell_type.startswith("MUX2_LUT"):
            return self.mux_delay
        if cell_type in ("IBUF", "OBUF", "TBUF", "IOBUF"):
            return self.io_delay
        if cell_type.startswith(("MULT", "ALU54", "PADD")):
            return self.dsp_delay
        return 0.30


class GW2A18CRRG:
    """Lazy, canonicalized Routing Resource Graph for GW2A-18C."""

    def __init__(self, db=None, speed_grade: str = "C8/I7") -> None:
        from apycula import chipdb, tracing

        if db is None:
            db_path = os.path.join(os.path.dirname(chipdb.__file__), "GW2A-18C.msgpack.xz")
            db = chipdb.load_chipdb(db_path)

        self.db = db
        self._tracing = tracing
        self.rows: int = db.rows
        self.cols: int = db.cols
        self.timing = TimingModel(db, speed_grade=speed_grade)

        # Map (r, c, wire) -> db.nodes key for all special/global/macro nodes.
        self._wire_to_dbnode: Dict[TileWire, str] = {}
        for node_name, (_wtype, members) in db.nodes.items():
            for tw in members:
                self._wire_to_dbnode[tw] = node_name

        # Canonical node table
        self._key_to_id: Dict[tuple, int] = {}
        self._id_to_key: List[tuple] = []
        self._id_to_taps: List[Tuple[TileWire, ...]] = []
        self._id_to_pos: List[Tuple[int, int]] = []
        self._id_to_delay: List[float] = []

        # Lazy per-tile outgoing PIP map: (r, c) -> {src_wire: [dst_wire, ...]}
        self._tile_out: Dict[Tuple[int, int], Dict[str, List[str]]] = {}
        # Lazy per-node outgoing PipEdge cache (excluding dynamic XD pass-throughs)
        self._node_edges: Dict[int, Tuple[PipEdge, ...]] = {}

    def _tile_out_pips(self, r: int, c: int) -> Dict[str, List[str]]:
        key = (r, c)
        cached = self._tile_out.get(key)
        if cached is not None:
            return cached
        out: Dict[str, List[str]] = {}
        if 0 <= r < self.rows and 0 <= c < self.cols:
            tile = self.db[r, c]
            for dst_w, srcs in tile.pips.items():
                for src_w in srcs.keys():
                    out.setdefault(src_w, []).append(dst_w)
            for dst_w, srcs in tile.clock_pips.items():
                for src_w in srcs.keys():
                    out.setdefault(src_w, []).append(dst_w)
            hclk_tile = self.db.hclk_pips.get((r, c))
            if hclk_tile:
                for dst_w, srcs in hclk_tile.items():
                    for src_w in srcs.keys():
                        out.setdefault(src_w, []).append(dst_w)
        self._tile_out[key] = out
        return out

    def canonical_key(self, r: int, c: int, wire: str) -> tuple:
        dbn = self._wire_to_dbnode.get((r, c, wire))
        if dbn is not None:
            return ("N", dbn)
        if self._tracing.is_intertile_node(wire):
            if wire.endswith("0"):
                return ("I", r, c, wire)
            src = self._tracing.source_intertile_wire(self.db, (r, c, wire))
            if src is not None:
                return ("I", src[0], src[1], src[2])
        return ("L", r, c, wire)

    def node_id(self, r: int, c: int, wire: str) -> int:
        key = self.canonical_key(r, c, wire)
        nid = self._key_to_id.get(key)
        if nid is not None:
            return nid

        nid = len(self._id_to_key)
        self._key_to_id[key] = nid
        self._id_to_key.append(key)

        kind = key[0]
        if kind == "N":
            node_name = key[1]
            taps = tuple(sorted(self.db.nodes[node_name][1]))
            # Representative position: first tap (or centroid)
            pr = sum(t[0] for t in taps) // len(taps)
            pc = sum(t[1] for t in taps) // len(taps)
            dly = self.timing.wire_delay(taps[0][2])
        elif kind == "I":
            _, sr, sc, sw = key
            nxt = self._tracing.next_intertile_wires(self.db, (sr, sc, sw))
            taps = tuple([(sr, sc, sw)] + list(nxt))
            pr, pc = sr, sc
            dly = self.timing.wire_delay(sw)
        else:
            _, lr, lc, lw = key
            taps = ((lr, lc, lw),)
            pr, pc = lr, lc
            dly = self.timing.wire_delay(lw)

        self._id_to_taps.append(taps)
        self._id_to_pos.append((pr, pc))
        self._id_to_delay.append(dly)
        return nid

    def node_pos(self, nid: int) -> Tuple[int, int]:
        return self._id_to_pos[nid]

    def node_taps(self, nid: int) -> Tuple[TileWire, ...]:
        return self._id_to_taps[nid]

    def node_delay(self, nid: int) -> float:
        return self._id_to_delay[nid]

    def node_key(self, nid: int) -> tuple:
        return self._id_to_key[nid]

    def node_root_wire_str(self, nid: int) -> str:
        r, c, w = self._id_to_taps[nid][0]
        return format_wire(r, c, w)

    def out_edges(
        self,
        nid: int,
        occupied_luts: Optional[Set[Tuple[int, int, int]]] = None,
        allow_xd_passthrough: bool = True,
    ) -> Sequence[PipEdge]:
        """Return outgoing PIP edges from `nid`, plus optional LUT-to-DFF `XD` edges."""
        base = self._node_edges.get(nid)
        if base is None:
            edges: List[PipEdge] = []
            seen_dst: Set[int] = set()
            for r, c, w in self._id_to_taps[nid]:
                dsts = self._tile_out_pips(r, c).get(w)
                if dsts:
                    for dw in dsts:
                        dnid = self.node_id(r, c, dw)
                        if dnid == nid or dnid in seen_dst:
                            continue
                        seen_dst.add(dnid)
                        edges.append(
                            PipEdge(
                                dst_node=dnid,
                                pip_str=format_pip(r, c, dw, w),
                                dst_wire_str=format_wire(r, c, dw),
                                delay_ns=self.timing.wire_delay(dw),
                                is_passthrough_xd=False,
                            )
                        )
                # Direct LUT/ALU output F0..F5 -> XD0..XD5 inside the same CLB tile
                if len(w) == 2 and w[0] == "F" and w[1] in "012345":
                    slot = int(w[1])
                    xd_w = f"XD{slot}"
                    dnid = self.node_id(r, c, xd_w)
                    if dnid != nid and dnid not in seen_dst:
                        seen_dst.add(dnid)
                        edges.append(
                            PipEdge(
                                dst_node=dnid,
                                pip_str=format_pip(r, c, xd_w, w),
                                dst_wire_str=format_wire(r, c, xd_w),
                                delay_ns=0.0,
                                is_passthrough_xd=False,
                            )
                        )
            base = tuple(edges)
            self._node_edges[nid] = base

        if not allow_xd_passthrough:
            return base

        # Check if this local node is A0..D5 in a CLB tile whose LUT slot is free
        key = self._id_to_key[nid]
        if key[0] == "L":
            _, r, c, w = key
            if len(w) == 2 and w[0] in "ABCD" and w[1] in "012345":
                slot = int(w[1])
                if occupied_luts is None or (r, c, slot) not in occupied_luts:
                    xd_w = f"XD{slot}"
                    dnid = self.node_id(r, c, xd_w)
                    extra = PipEdge(
                        dst_node=dnid,
                        pip_str=format_pip(r, c, xd_w, w),
                        dst_wire_str=format_wire(r, c, xd_w),
                        delay_ns=self.timing.lut_delays.get({"A": "I0", "B": "I1", "C": "I2", "D": "I3"}[w[0]], 0.55),
                        is_passthrough_xd=True,
                    )
                    return list(base) + [extra]
        return base

    def cell_pin_wire(self, cell_type: str, bel_str: str, port: str) -> Optional[TileWire]:
        """Map a placed cell's (cell_type, NEXTPNR_BEL, port) to a GW2A-18C (row, col, wire).

        Returns None for hardwired/external pins that do not use switchbox routing
        (e.g. IBUF.I, OBUF.O, ALU.CIN/COUT carry chain, MUX2_LUT*.I0/I1, BUFG.O).
        """
        parsed = parse_bel(bel_str)
        if parsed is None:
            return None
        r, c, bel = parsed

        # External pads
        if cell_type == "IBUF" and port == "I":
            return None
        if cell_type == "OBUF" and port == "O":
            return None
        if cell_type == "IOBUF" and port == "IO":
            return None
        if cell_type == "TBUF" and port == "O":
            return None

        # Dedicated hardwired carry chain, MUX2 inputs, and IOLOGIC serial output
        if cell_type == "ALU" and port in ("CIN", "COUT"):
            return None
        if cell_type.startswith("MUX2_LUT") and port in ("I0", "I1"):
            return None
        if cell_type in ("OSER10", "OSER8", "OSER4") and port == "Q":
            return None
        if cell_type in ("OSER10", "OSER8", "OSER4") and port == "FCLK":
            suffix = "B" if "IOLOGICB" in bel else "A"
            return (r, c, f"FCLK{suffix}")

        # Constants
        if cell_type == "GOWIN_VCC":
            return (r, c, "VCC")
        if cell_type == "GOWIN_GND":
            return (r, c, "VSS")

        # BUFG: clock input pin in GW2A-18C is CLK0/CLK1 on the BUFG tile
        if cell_type == "BUFG":
            if port == "I":
                idx = bel[-1] if bel[-1].isdigit() else "0"
                return (r, c, f"CLK{idx}")
            return None

        # MUX2_LUT5..8 placed at MUX<n> -> O=OF<n>, S0=SEL<n>
        if cell_type.startswith("MUX2_LUT") and bel.startswith("MUX"):
            idx = bel[3:]
            if port == "O":
                return (r, c, f"OF{idx}")
            if port == "S0":
                return (r, c, f"SEL{idx}")
            return None

        # IOBUF / TBUF: OEN -> OE in chipdb portmap
        if cell_type in ("IOBUF", "TBUF") and port == "OEN":
            port = "OE"

        # MULT18X18: RESET/CLK/CE map to RESET0/CLK0/CE0 in chipdb portmap
        if cell_type == "MULT18X18" and port in ("RESET", "CLK", "CE"):
            port = f"{port}0"

        # DFF* placed at DFF<n>: handle D -> XD<n>; map RESET/SET/CLEAR/PRESET -> LSR
        # and delegate CLK/LSR/CE/Q to chipdb BEL portmap (DFF0/1->0, DFF2/3->1, DFF4/5->2).
        if cell_type.startswith(_DFF_PREFIXES) and bel.startswith("DFF"):
            idx = bel[3:]
            if port == "D":
                return (r, c, f"XD{idx}")
            if port in ("RESET", "SET", "CLEAR", "PRESET"):
                port = "LSR"

        # ALU: I2 is unused/constant on GW2A-18C ALU (wired to C<n>)
        if cell_type == "ALU" and bel.startswith("ALU"):
            idx = bel[3:]
            alu_map = {"I0": f"A{idx}", "I1": f"B{idx}", "I2": f"C{idx}", "I3": f"D{idx}", "SUM": f"F{idx}"}
            if port in alu_map:
                return (r, c, alu_map[port])

        # Lookup directly in chipdb BEL portmap (with alias resolution for PLL & IOLOGIC)
        if 0 <= r < self.rows and 0 <= c < self.cols:
            tile = self.db[r, c]
            bel_obj = tile.bels.get(bel)
            if bel_obj is None and bel == "PLL":
                for k, v in tile.bels.items():
                    if k.startswith("RPLL"):
                        bel_obj = v
                        break
            if bel_obj is None and bel.startswith("IOLOGIC") and len(bel) > 8:
                bel_obj = tile.bels.get(bel[:-1])
            if bel_obj is not None:
                pm = bel_obj.portmap
                if isinstance(pm, dict):
                    w = pm.get(port)
                    if w is not None:
                        return (r, c, w)
                else:
                    for p, w in pm:
                        if p == port:
                            return (r, c, w)
        return None
