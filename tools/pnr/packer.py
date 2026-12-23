#!/usr/bin/env python3
"""Phase 3: Standalone Gowin GW2A-18C packer, cluster legalizer, and full placer.

Transforms a raw Yosys `synth_gowin` JSON netlist + Gowin `.cst` pin file into
a fully packed, legalized, and placed `himbaechel/gowin` JSON netlist ready for
our PathFinder router (`tools/pnr/router.py`) and `gowin_pack -d GW2A-18C` —
with zero `nextpnr-himbaechel` in the loop.
"""

from __future__ import annotations

import copy
import math
import sys
import time
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Set, Tuple

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    from pnr import gw2a18c, placer
else:
    from . import gw2a18c, placer


BSRAM_REMAP: Dict[str, Tuple[str, str]] = {
    "SP": ("SP", ""),
    "SPX9": ("SP", "X9"),
    "DPB": ("DP", ""),
    "DPX9B": ("DP", "X9"),
    "SDPB": ("SDP", ""),
    "SDPX9B": ("SDP", "X9"),
    "pROM": ("ROM", ""),
    "pROMX9": ("ROM", "X9"),
}

LUT_TYPES = frozenset({"LUT1", "LUT2", "LUT3", "LUT4"})
DFF_TYPES = frozenset(
    {
        "DFF", "DFFE", "DFFR", "DFFRE", "DFFS", "DFFSE",
        "DFFP", "DFFPE", "DFFC", "DFFCE",
        "DFFN", "DFFNE", "DFFNR", "DFFNRE", "DFFNS", "DFFNSE",
        "DFFNP", "DFFNPE", "DFFNC", "DFFNCE",
    }
)
MUX_TYPES = frozenset({"MUX2_LUT5", "MUX2_LUT6", "MUX2_LUT7", "MUX2_LUT8"})
IO_TYPES = frozenset({"IBUF", "OBUF", "IOBUF", "TBUF", "TLVDS_OBUF", "TLVDS_IBUF"})

# Legal rPLL sites on GW2A-18C (bottom-left first for bottom-edge HDMI OSER10/HCLK).
PLL_SITES: Tuple[Tuple[int, int, str], ...] = (
    (0, 45, "X0Y45/PLL"),
    (55, 45, "X55Y45/PLL"),
    (0, 9, "X0Y9/PLL"),
    (55, 9, "X55Y9/PLL"),
)

# Legal CLKDIV sites on GW2A-18C.
CLKDIV_SITES: Tuple[Tuple[int, int, str], ...] = (
    (55, 27, "X55Y27/CLKDIV_HCLK1_SECT0"),
    (0, 27, "X0Y27/CLKDIV_HCLK0_SECT0"),
    (55, 27, "X55Y27/CLKDIV_HCLK0_SECT0"),
    (0, 27, "X0Y27/CLKDIV_HCLK1_SECT0"),
)

# Legal BUFG sites on GW2A-18C (use BUFG1..7, BUFG0).
BUFG_SITES: Tuple[str, ...] = (
    "X0Y27/BUFG1",
    "X0Y27/BUFG2",
    "X0Y27/BUFG3",
    "X0Y27/BUFG4",
    "X0Y27/BUFG5",
    "X0Y27/BUFG6",
    "X0Y27/BUFG7",
    "X0Y27/BUFG0",
)


@dataclass
class PackStats:
    total_cells: int
    lut_count: int
    dff_count: int
    alu_count: int
    alu_chains: int
    mux_count: int
    dsp_count: int
    bsram_count: int
    io_count: int
    pll_count: int
    clkdiv_count: int
    oser_count: int
    bufg_count: int
    macro_hpwl_initial: float
    macro_hpwl_final: float
    elapsed_s: float


def _select_top_module(netlist: dict) -> Tuple[str, dict]:
    modules = netlist.get("modules", {})
    for name, mod in modules.items():
        if mod.get("attributes", {}).get("top") in (
            "00000000000000000000000000000001",
            1,
            "1",
        ):
            return name, mod
    if "top" in modules:
        return "top", modules["top"]
    # Skip Yosys blackbox library modules when possible.
    for name, mod in modules.items():
        if not name.startswith("$") and mod.get("cells"):
            return name, mod
    name = next(iter(modules))
    return name, modules[name]


def _max_bit_id(mod: dict) -> int:
    hi = 1
    for pinfo in mod.get("ports", {}).values():
        for b in pinfo.get("bits", []):
            if isinstance(b, int) and b > hi:
                hi = b
    for cell in mod.get("cells", {}).values():
        for bits in cell.get("connections", {}).values():
            for b in bits:
                if isinstance(b, int) and b > hi:
                    hi = b
    for ninfo in mod.get("netnames", {}).values():
        for b in ninfo.get("bits", []):
            if isinstance(b, int) and b > hi:
                hi = b
    return hi


def _normalize_constants(mod: dict, next_bit: List[int]) -> Tuple[int, int]:
    """Normalize GND/VCC cells and '0'/'1' bit literals to GOWIN_GND / GOWIN_VCC."""
    cells = mod["cells"]
    gnd_bits: Set[int] = set()
    vcc_bits: Set[int] = set()
    remove_cells: List[str] = []

    for cname, cell in cells.items():
        ctype = cell.get("type", "")
        if ctype in ("GND", "GOWIN_GND"):
            for b in cell.get("connections", {}).get("G", []):
                if isinstance(b, int):
                    gnd_bits.add(b)
            remove_cells.append(cname)
        elif ctype in ("VCC", "GOWIN_VCC"):
            for b in cell.get("connections", {}).get("V", []):
                if isinstance(b, int):
                    vcc_bits.add(b)
            remove_cells.append(cname)

    for cname in remove_cells:
        del cells[cname]

    def alloc_bit() -> int:
        b = next_bit[0]
        next_bit[0] += 1
        return b

    gnd_bit = min(gnd_bits) if gnd_bits else alloc_bit()
    vcc_bit = min(vcc_bits) if vcc_bits else alloc_bit()

    def remap(b):
        if b == "0" or b == "x" or b == "z" or (isinstance(b, int) and b in gnd_bits):
            return gnd_bit
        if b == "1" or (isinstance(b, int) and b in vcc_bits):
            return vcc_bit
        return b

    for cell in cells.values():
        conns = cell.get("connections", {})
        for p, bits in list(conns.items()):
            conns[p] = [remap(b) for b in bits]

    for ninfo in mod.get("netnames", {}).values():
        ninfo["bits"] = [remap(b) for b in ninfo.get("bits", [])]

    cells["$PACKER_GND_DRV"] = {
        "hide_name": 1,
        "type": "GOWIN_GND",
        "parameters": {},
        "attributes": {"NEXTPNR_BEL": "X0Y0/GND"},
        "port_directions": {"G": "output"},
        "connections": {"G": [gnd_bit]},
    }
    cells["$PACKER_VCC_DRV"] = {
        "hide_name": 1,
        "type": "GOWIN_VCC",
        "parameters": {},
        "attributes": {"NEXTPNR_BEL": "X0Y0/VCC"},
        "port_directions": {"V": "output"},
        "connections": {"V": [vcc_bit]},
    }

    netnames = mod.setdefault("netnames", {})
    netnames["$PACKER_GND"] = {
        "hide_name": 1,
        "bits": [gnd_bit],
        "attributes": {"ROUTING": ""},
    }
    netnames["$PACKER_VCC"] = {
        "hide_name": 1,
        "bits": [vcc_bit],
        "attributes": {"ROUTING": ""},
    }

    if not any(c.get("type") == "GSR" for c in cells.values()):
        cells["GSR"] = {
            "hide_name": 0,
            "type": "GSR",
            "parameters": {},
            "attributes": {"NEXTPNR_BEL": "X50Y27/GSR"},
            "port_directions": {"GSRI": "input"},
            "connections": {"GSRI": [vcc_bit]},
        }

    return gnd_bit, vcc_bit


def _scalarize_cell_ports(cell: dict) -> None:
    """Expand multi-bit bus ports (e.g. AD[13:0], A[17:0]) into scalar ports (AD0..AD13)."""
    conns = cell.get("connections", {})
    dirs = cell.get("port_directions", {})
    new_conns: Dict[str, List] = {}
    new_dirs: Dict[str, str] = {}
    for pname, bits in conns.items():
        pdir = dirs.get(pname, "input")
        if len(bits) <= 1:
            new_conns[pname] = bits
            if pname in dirs:
                new_dirs[pname] = pdir
        else:
            for idx, b in enumerate(bits):
                sp = f"{pname}{idx}"
                new_conns[sp] = [b]
                new_dirs[sp] = pdir
    cell["connections"] = new_conns
    if dirs:
        cell["port_directions"] = new_dirs


def _const_tag(bits: Sequence, gnd_bit: int, vcc_bit: int) -> str:
    if not bits:
        return "GND"
    b = bits[0]
    if b == gnd_bit:
        return "GND"
    if b == vcc_bit:
        return "VCC"
    return "NET"


def _normalize_primitives(
    mod: dict,
    gnd_bit: int,
    vcc_bit: int,
) -> None:
    """Scalarize multi-bit ports and normalize BSRAM/DSP/LUT/ALU attributes."""
    cells = mod["cells"]
    for cname, cell in list(cells.items()):
        ctype = cell.get("type", "")
        if ctype.startswith("$"):
            del cells[cname]
            continue

        _scalarize_cell_ports(cell)
        attrs = cell.setdefault("attributes", {})
        parms = cell.setdefault("parameters", {})
        conns = cell.setdefault("connections", {})
        dirs = cell.setdefault("port_directions", {})

        if ctype in BSRAM_REMAP:
            new_type, subtype = BSRAM_REMAP[ctype]
            cell["type"] = new_type
            attrs["BSRAM_SUBTYPE"] = subtype
            # Ensure SP/DP/SDP have expected port_directions for router.
            for p in conns:
                if p not in dirs:
                    dirs[p] = "output" if p.startswith(("DO", "DOA", "DOB")) else "input"
        elif ctype == "MULT18X18":
            for ctrl in ("CLK", "CE", "RESET"):
                bits = conns.get(ctrl, [])
                if bits and bits[0] not in (gnd_bit, vcc_bit):
                    attrs.setdefault(ctrl, "00000000000000000000000000000001")
                else:
                    attrs.setdefault(ctrl, "00000000000000000000000000000000")
            attrs["NET_ASEL"] = _const_tag(conns.get("ASEL", []), gnd_bit, vcc_bit)
            attrs["NET_BSEL"] = _const_tag(conns.get("BSEL", []), gnd_bit, vcc_bit)
        elif ctype == "ALU":
            # Ensure port_directions are explicit for router and STA.
            for p in conns:
                if p not in dirs:
                    dirs[p] = "output" if p in ("SUM", "COUT") else "input"
        elif ctype in LUT_TYPES:
            for p in conns:
                if p not in dirs:
                    dirs[p] = "output" if p == "F" else "input"
        elif ctype in MUX_TYPES:
            for p in conns:
                if p not in dirs:
                    dirs[p] = "output" if p == "O" else "input"


def _pack_ios_and_iologic(
    mod: dict,
    cst_locs: Dict[str, Tuple[int, int, str]],
    cst_attrs: Dict[str, Dict[str, str]],
    gnd_bit: int,
    vcc_bit: int,
) -> Tuple[Dict[str, Tuple[int, int]], int, int]:
    """Place IOBs from .cst, split TLVDS_OBUF, and bind OSER10 + IOLOGIC_DUMMY."""
    cells = mod["cells"]

    # Map top-level port bit -> (port_name, (x, y, side), io_attrs).
    port_bit_info: Dict[int, Tuple[str, Tuple[int, int, str], Dict[str, str]]] = {}
    for pname, pinfo in mod.get("ports", {}).items():
        bits = pinfo.get("bits", [])
        if len(bits) == 1:
            b = bits[0]
            if isinstance(b, int) and pname in cst_locs:
                port_bit_info[b] = (pname, cst_locs[pname], cst_attrs.get(pname, {}))
        else:
            for idx, b in enumerate(bits):
                if not isinstance(b, int):
                    continue
                key = f"{pname}[{idx}]"
                if key in cst_locs:
                    port_bit_info[b] = (key, cst_locs[key], cst_attrs.get(key, {}))

    # Absorb redundant Yosys-inserted OBUFs sitting between TLVDS_OBUF.{O,OB} and top pads.
    obuf_by_ibit: Dict[int, str] = {}
    for cname, cell in cells.items():
        if cell.get("type") == "OBUF":
            ibits = cell.get("connections", {}).get("I", [])
            obits = cell.get("connections", {}).get("O", [])
            if ibits and obits and isinstance(ibits[0], int) and obits[0] in port_bit_info:
                obuf_by_ibit[ibits[0]] = cname
    absorbed_obufs: Set[str] = set()
    for cname, cell in cells.items():
        if cell.get("type") != "TLVDS_OBUF":
            continue
        conns = cell.get("connections", {})
        for p in ("O", "OB"):
            bits = conns.get(p, [])
            if bits and isinstance(bits[0], int) and bits[0] in obuf_by_ibit:
                ob_name = obuf_by_ibit[bits[0]]
                conns[p] = list(cells[ob_name]["connections"]["O"])
                absorbed_obufs.add(ob_name)
    for ob_name in absorbed_obufs:
        del cells[ob_name]

    # Track OSER10 Q outputs -> oser cell name.
    oser_by_qbit: Dict[int, str] = {}
    for cname, cell in cells.items():
        if cell.get("type") == "OSER10":
            qbits = cell.get("connections", {}).get("Q", [])
            if qbits and isinstance(qbits[0], int):
                oser_by_qbit[qbits[0]] = cname

    fixed_xy: Dict[str, Tuple[int, int]] = {}
    io_count = 0
    oser_count = 0
    new_cells: Dict[str, dict] = {}
    del_cells: List[str] = []

    for cname, cell in list(cells.items()):
        ctype = cell.get("type", "")
        if ctype not in IO_TYPES:
            continue

        conns = cell.get("connections", {})
        attrs = cell.setdefault("attributes", {})
        parms = cell.setdefault("parameters", {})

        # Find the top-level pad bit.
        pad_port = "O" if ctype in ("OBUF", "TBUF", "TLVDS_OBUF") else ("IO" if ctype == "IOBUF" else "I")
        pad_bits = conns.get(pad_port, [])
        if not pad_bits or pad_bits[0] not in port_bit_info:
            raise ValueError(f"I/O cell {cname} ({ctype}) has no matching IO_LOC in .cst")
        pname, (x, y, side), io_port_attrs = port_bit_info[pad_bits[0]]

        # Encode IO_PORT attributes with Gowin '&' prefix.
        for ak, av in io_port_attrs.items():
            attrs[f"&{ak}={av}"] = "00000000000000000000000000000001"
        attrs.setdefault("keep", "00000000000000000000000000000001")

        if ctype == "TLVDS_OBUF":
            # Split into P (IOBA) and N (IOBB) OBUF cells for gowin_pack.
            in_bits = conns.get("I", [])
            ob_bits = conns.get("OB", [])
            driven_by_oser = bool(in_bits and in_bits[0] in oser_by_qbit)

            p_parms = {
                "DIFF": "P",
                "DIFF_TYPE": "TLVDS_OBUF",
                "NET_I": _const_tag(in_bits, gnd_bit, vcc_bit),
                "NET_O": "NET",
            }
            p_conns = {"O": list(pad_bits), "I": [] if driven_by_oser else list(in_bits)}
            if driven_by_oser:
                p_parms["IOLOGIC_IOB"] = "00000000000000000000000000000001"
                oser_name = oser_by_qbit[in_bits[0]]
                oser_cell = cells[oser_name]
                oser_cell.setdefault("attributes", {})["NEXTPNR_BEL"] = f"X{x}Y{y}/IOLOGICAO"
                oser_cell["attributes"]["IOLOGIC_FCLK"] = "HCLK_OUT3"
                oser_cell.setdefault("parameters", {})["OUTMODE"] = "ODDRX5"
                fixed_xy[oser_name] = (x, y)
                oser_count += 1

                # Companion IOLOGIC_DUMMY on IOLOGICBO.
                dummy_name = f"{oser_name}_aux$"
                oser_conns = oser_cell.get("connections", {})
                new_cells[dummy_name] = {
                    "hide_name": 1,
                    "type": "IOLOGIC_DUMMY",
                    "parameters": {"OUTMODE": "DDRENABLE"},
                    "attributes": {
                        "NEXTPNR_BEL": f"X{x}Y{y}/IOLOGICBO",
                        "MAIN_CELL": oser_name,
                        "IOLOGIC_TYPE": "DUMMY",
                    },
                    "port_directions": {"RESET": "input", "PCLK": "input"},
                    "connections": {
                        "RESET": list(oser_conns.get("RESET", [])),
                        "PCLK": list(oser_conns.get("PCLK", [])),
                    },
                }
                fixed_xy[dummy_name] = (x, y)

            p_attrs = dict(attrs)
            p_attrs["NEXTPNR_BEL"] = f"X{x}Y{y}/IOBA"
            p_attrs["DIFF"] = "1"
            p_name = f"{cname}_P"
            new_cells[p_name] = {
                "hide_name": cell.get("hide_name", 0),
                "type": "OBUF",
                "parameters": p_parms,
                "attributes": p_attrs,
                "port_directions": {"I": "input", "O": "output"},
                "connections": p_conns,
            }
            fixed_xy[p_name] = (x, y)

            n_attrs = dict(attrs)
            n_attrs["NEXTPNR_BEL"] = f"X{x}Y{y}/IOBB"
            n_attrs["DIFF"] = "1"
            n_name = f"{cname}_N"
            new_cells[n_name] = {
                "hide_name": 1,
                "type": "OBUF",
                "parameters": {
                    "DIFF": "N",
                    "DIFF_TYPE": "TLVDS_OBUF",
                    "NET_O": "NET",
                },
                "attributes": n_attrs,
                "port_directions": {"I": "input", "O": "output"},
                "connections": {"O": list(ob_bits), "I": []},
            }
            fixed_xy[n_name] = (x, y)
            del_cells.append(cname)
            io_count += 2
        else:
            attrs["NEXTPNR_BEL"] = f"X{x}Y{y}/IOB{side}"
            if ctype == "IBUF":
                parms["NET_I"] = "NET"
                parms["NET_O"] = "NET"
            elif ctype == "OBUF":
                in_bits = conns.get("I", [])
                parms["NET_I"] = _const_tag(in_bits, gnd_bit, vcc_bit)
                parms["NET_O"] = "NET"
                if in_bits and in_bits[0] in oser_by_qbit:
                    parms["IOLOGIC_IOB"] = "00000000000000000000000000000001"
                    conns["I"] = []
                    oser_name = oser_by_qbit[in_bits[0]]
                    oser_cell = cells[oser_name]
                    oser_cell.setdefault("attributes", {})["NEXTPNR_BEL"] = f"X{x}Y{y}/IOLOGIC{side}O"
                    oser_cell["attributes"]["IOLOGIC_FCLK"] = "HCLK_OUT3"
                    oser_cell.setdefault("parameters", {})["OUTMODE"] = "ODDRX5"
                    fixed_xy[oser_name] = (x, y)
                    oser_count += 1
            elif ctype == "IOBUF":
                parms["NET_I"] = _const_tag(conns.get("I", []), gnd_bit, vcc_bit)
                parms["NET_O"] = "NET"
                parms["NET_IO"] = "NET"
                parms["NET_OEN"] = _const_tag(conns.get("OEN", []), gnd_bit, vcc_bit)
            elif ctype == "TBUF":
                parms["NET_I"] = _const_tag(conns.get("I", []), gnd_bit, vcc_bit)
                parms["NET_O"] = "NET"
                parms["NET_OEN"] = _const_tag(conns.get("OEN", []), gnd_bit, vcc_bit)
            fixed_xy[cname] = (x, y)
            io_count += 1

    for cname in del_cells:
        del cells[cname]
    cells.update(new_cells)
    return fixed_xy, io_count, oser_count


def _pack_clocks(
    mod: dict,
    fixed_xy: Dict[str, Tuple[int, int]],
) -> Tuple[int, int, int]:
    """Place rPLL, CLKDIV, and insert BUFG cells on high-fanout clock nets."""
    cells = mod["cells"]
    netnames = mod.setdefault("netnames", {})

    # Map bit -> netname.
    bit_to_name: Dict[int, str] = {}
    for nname, ndata in netnames.items():
        for b in ndata.get("bits", []):
            if isinstance(b, int):
                bit_to_name.setdefault(b, nname)

    # Identify which rPLL drives OSER10/CLKDIV (place on bottom-left X0Y45/PLL first).
    hclk_bits: Set[int] = set()
    for cell in cells.values():
        if cell.get("type") in ("OSER10", "CLKDIV"):
            for p in ("FCLK", "HCLKIN"):
                for b in cell.get("connections", {}).get(p, []):
                    if isinstance(b, int):
                        hclk_bits.add(b)

    plls = sorted(c for c, d in cells.items() if d.get("type") == "rPLL")
    # Put HCLK-driving PLL first so it gets X0Y45/PLL.
    plls.sort(
        key=lambda c: (
            0
            if any(
                b in hclk_bits
                for p in ("CLKOUT", "CLKOUTP", "CLKOUTD")
                for b in cells[c].get("connections", {}).get(p, [])
            )
            else 1,
            c,
        )
    )
    if len(plls) > len(PLL_SITES):
        raise ValueError(f"Design needs {len(plls)} rPLLs, GW2A-18C has {len(PLL_SITES)}")
    for cname, (px, py, pbel) in zip(plls, PLL_SITES):
        cells[cname].setdefault("attributes", {})["NEXTPNR_BEL"] = pbel
        fixed_xy[cname] = (px, py)

    clkdivs = sorted(c for c, d in cells.items() if d.get("type") in ("CLKDIV", "CLKDIV2"))
    if len(clkdivs) > len(CLKDIV_SITES):
        raise ValueError(f"Design needs {len(clkdivs)} CLKDIVs, max {len(CLKDIV_SITES)}")
    for cname, (cx, cy, cbel) in zip(clkdivs, CLKDIV_SITES):
        cells[cname].setdefault("attributes", {})["NEXTPNR_BEL"] = cbel
        fixed_xy[cname] = (cx, cy)

    # Existing BUFGs
    existing_bufgs = [c for c, d in cells.items() if d.get("type") == "BUFG"]
    used_bufg_idx = 0
    for bc in existing_bufgs:
        cells[bc].setdefault("attributes", {})["NEXTPNR_BEL"] = BUFG_SITES[used_bufg_idx]
        fixed_xy[bc] = (0, 27)
        used_bufg_idx += 1

    # Detect clock nets (driven by IBUF or rPLL or CLKDIV) feeding CLK/CLKA/CLKB pins.
    clk_fanout: Dict[int, int] = defaultdict(int)
    drv_type: Dict[int, str] = {}
    for cname, cell in cells.items():
        ct = cell.get("type", "")
        dirs = cell.get("port_directions", {})
        for p, bits in cell.get("connections", {}).items():
            for b in bits:
                if not isinstance(b, int):
                    continue
                if dirs.get(p) == "output":
                    drv_type[b] = ct
                elif p in ("CLK", "CLKA", "CLKB"):
                    clk_fanout[b] += 1

    # Insert BUFG for IBUF-driven clock nets (matching nextpnr-himbaechel's BUFG naming
    # `{netname}_BUFG` so router.py automatically routes via single-pass global spine Dijkstra).
    bufg_count = len(existing_bufgs)
    for b, fanout in sorted(clk_fanout.items(), key=lambda kv: (-kv[1], kv[0])):
        if used_bufg_idx >= len(BUFG_SITES):
            break
        dt = drv_type.get(b, "")
        if dt != "IBUF" or fanout < 2:
            continue
        nname = bit_to_name.get(b, f"clk_{b}")
        bname = f"{nname}_BUFG"
        if bname in cells:
            continue
        cells[bname] = {
            "hide_name": 1,
            "type": "BUFG",
            "parameters": {},
            "attributes": {"NEXTPNR_BEL": BUFG_SITES[used_bufg_idx]},
            "port_directions": {"I": "input", "O": "output"},
            "connections": {"I": [b], "O": []},
        }
        fixed_xy[bname] = (0, 27)
        used_bufg_idx += 1
        bufg_count += 1

    return len(plls), len(clkdivs), bufg_count


def _extract_alu_chains(
    mod: dict,
    gnd_bit: int,
    vcc_bit: int,
    next_bit: List[int],
) -> List[List[str]]:
    """Trace ALU carry chains and synthesize HEAD_ALULC / TAIL_ALULC adapters."""
    cells = mod["cells"]
    netnames = mod.setdefault("netnames", {})
    alu_names = sorted(c for c, d in cells.items() if d.get("type") == "ALU")
    if not alu_names:
        return []

    def alloc_bit(label: str) -> int:
        b = next_bit[0]
        next_bit[0] += 1
        netnames[label] = {"hide_name": 1, "bits": [b], "attributes": {"ROUTING": ""}}
        return b

    # Map COUT bit -> ALU cell, and CIN bit -> list of ALU cells.
    alu_by_cout: Dict[int, str] = {}
    alu_by_cin: Dict[int, List[str]] = defaultdict(list)
    non_alu_sinks: Dict[int, int] = defaultdict(int)

    for cname, cell in cells.items():
        ct = cell.get("type", "")
        dirs = cell.get("port_directions", {})
        for p, bits in cell.get("connections", {}).items():
            for b in bits:
                if not isinstance(b, int):
                    continue
                if ct == "ALU":
                    if p == "COUT":
                        alu_by_cout[b] = cname
                    elif p == "CIN":
                        alu_by_cin[b].append(cname)
                    elif dirs.get(p) != "output":
                        non_alu_sinks[b] += 1
                else:
                    if dirs.get(p) != "output":
                        non_alu_sinks[b] += 1

    # Chain heads: ALUs whose CIN is not driven by another ALU's COUT (or fanout > 1).
    visited: Set[str] = set()
    chains: List[List[str]] = []

    def is_chain_head(cname: str) -> bool:
        cin_bits = cells[cname].get("connections", {}).get("CIN", [])
        if not cin_bits:
            return True
        b = cin_bits[0]
        if b not in alu_by_cout:
            return True
        # If multiple ALUs consume the same COUT, break at fanout.
        if len(alu_by_cin.get(b, [])) > 1:
            return True
        return False

    heads = [c for c in alu_names if is_chain_head(c)]
    for head in heads:
        if head in visited:
            continue
        chain: List[str] = []
        cur: Optional[str] = head
        while cur is not None and cur not in visited:
            visited.add(cur)
            chain.append(cur)
            cout_bits = cells[cur].get("connections", {}).get("COUT", [])
            if not cout_bits:
                break
            cb = cout_bits[0]
            nxt_list = alu_by_cin.get(cb, [])
            if len(nxt_list) == 1 and nxt_list[0] not in visited:
                cur = nxt_list[0]
            else:
                break
        if chain:
            chains.append(chain)

    # Catch any cycle leftovers (shouldn't happen in valid RTL).
    for cname in alu_names:
        if cname not in visited:
            visited.add(cname)
            chains.append([cname])

    # Synthesize HEAD_ALULC (for CIN = VCC or fabric signal) and TAIL_ALULC (for COUT -> fabric).
    final_chains: List[List[str]] = []
    for chain in chains:
        first = chain[0]
        first_conns = cells[first].get("connections", {})
        cin_bits = first_conns.get("CIN", [])
        if cin_bits:
            cb = cin_bits[0]
            if cb == vcc_bit:
                head_name = f"{first}_HEAD_ALULC"
                new_cb = alloc_bit(f"$carry_head_{head_name}")
                cells[head_name] = {
                    "hide_name": 1,
                    "type": "ALU",
                    "parameters": {"ALU_MODE": "ONE2C"},
                    "attributes": {},
                    "port_directions": {"I2": "input", "COUT": "output"},
                    "connections": {"I2": [vcc_bit], "COUT": [new_cb]},
                }
                first_conns["CIN"] = [new_cb]
                chain.insert(0, head_name)
            elif cb != gnd_bit:
                # Non-const fabric signal feeding carry-in: use ALU_MODE="0" (ADD) with I0=sig, I1=VCC -> COUT=sig.
                head_name = f"{first}_HEAD_ALULC"
                new_cb = alloc_bit(f"$carry_head_{head_name}")
                cells[head_name] = {
                    "hide_name": 1,
                    "type": "ALU",
                    "parameters": {"ALU_MODE": "0"},
                    "attributes": {},
                    "port_directions": {
                        "I0": "input",
                        "I1": "input",
                        "I3": "input",
                        "COUT": "output",
                    },
                    "connections": {
                        "I0": [cb],
                        "I1": [vcc_bit],
                        "I3": [gnd_bit],
                        "COUT": [new_cb],
                    },
                }
                first_conns["CIN"] = [new_cb]
                chain.insert(0, head_name)
            else:
                # CIN == GND: clear CIN connection so router doesn't try to route GND to hardwired CIN.
                first_conns["CIN"] = []

        last = chain[-1]
        last_conns = cells[last].get("connections", {})
        cout_bits = last_conns.get("COUT", [])
        if cout_bits and non_alu_sinks.get(cout_bits[0], 0) > 0:
            orig_cb = cout_bits[0]
            tail_name = f"{last}_TAIL_ALULC"
            new_cb = alloc_bit(f"$carry_tail_{tail_name}")
            cells[tail_name] = {
                "hide_name": 1,
                "type": "ALU",
                "parameters": {"ALU_MODE": "C2L"},
                "attributes": {},
                "port_directions": {
                    "CIN": "input",
                    "I2": "input",
                    "SUM": "output",
                    "COUT": "output",
                },
                "connections": {
                    "CIN": [new_cb],
                    "I2": [vcc_bit],
                    "SUM": [orig_cb],
                    "COUT": [],
                },
            }
            last_conns["COUT"] = [new_cb]
            chain.append(tail_name)

        final_chains.append(chain)

    return final_chains


@dataclass
class MuxCluster:
    """Atomic MUX2_LUT5..8 + leaf LUT macro with exact relative (dx, bel) slots."""

    root: str
    width_clbs: int  # 1 for MUX5/6/7, 2 for MUX8
    # (dx, bel_name, cell_name)
    members: List[Tuple[int, str, str]]
    # LUT slots used per dx (0 or 1), each in 0..7
    used_lut_slots: Dict[int, Set[int]]


def _extract_mux_clusters(mod: dict) -> Tuple[List[MuxCluster], Set[str]]:
    """Extract maximal MUX2_LUT5..8 trees with exact GW2A-18C hardwired slots."""
    cells = mod["cells"]
    drv_by_bit: Dict[int, str] = {}
    mux_consumers: Dict[int, List[str]] = defaultdict(list)

    for cname, cell in cells.items():
        ct = cell.get("type", "")
        if ct in LUT_TYPES:
            fbits = cell.get("connections", {}).get("F", [])
            if fbits and isinstance(fbits[0], int):
                drv_by_bit[fbits[0]] = cname
        elif ct in MUX_TYPES:
            obits = cell.get("connections", {}).get("O", [])
            if obits and isinstance(obits[0], int):
                drv_by_bit[obits[0]] = cname
            for p in ("I0", "I1"):
                ibits = cell.get("connections", {}).get(p, [])
                if ibits and isinstance(ibits[0], int):
                    mux_consumers[ibits[0]].append(cname)

    claimed: Set[str] = set()
    clusters: List[MuxCluster] = []

    def _collect_mux5(m5: str, dx: int, base_lut: int, out_members: List[Tuple[int, str, str]]) -> None:
        if m5 in claimed:
            return
        claimed.add(m5)
        out_members.append((dx, f"MUX{base_lut}", m5))
        conns = cells[m5].get("connections", {})
        for idx, p in ((0, "I0"), (1, "I1")):
            ib = conns.get(p, [])
            if ib and ib[0] in drv_by_bit:
                leaf = drv_by_bit[ib[0]]
                if cells[leaf]["type"] in LUT_TYPES and leaf not in claimed:
                    claimed.add(leaf)
                    out_members.append((dx, f"LUT{base_lut + idx}", leaf))

    def _collect_mux6(m6: str, dx: int, base_lut: int, out_members: List[Tuple[int, str, str]]) -> None:
        # MUX1: I0 <- MUX2 (base+2), I1 <- MUX0 (base+0)
        # MUX5: I0 <- MUX6 (base+2), I1 <- MUX4 (base+0)
        if m6 in claimed:
            return
        claimed.add(m6)
        out_members.append((dx, f"MUX{base_lut + 1}", m6))
        conns = cells[m6].get("connections", {})
        i0 = conns.get("I0", [])
        i1 = conns.get("I1", [])
        if i0 and i0[0] in drv_by_bit and cells[drv_by_bit[i0[0]]]["type"] == "MUX2_LUT5":
            _collect_mux5(drv_by_bit[i0[0]], dx, base_lut + 2, out_members)
        if i1 and i1[0] in drv_by_bit and cells[drv_by_bit[i1[0]]]["type"] == "MUX2_LUT5":
            _collect_mux5(drv_by_bit[i1[0]], dx, base_lut, out_members)

    def _collect_mux7(m7: str, dx: int, out_members: List[Tuple[int, str, str]]) -> None:
        # MUX3: I0 <- MUX5 (base 4), I1 <- MUX1 (base 0)
        if m7 in claimed:
            return
        claimed.add(m7)
        out_members.append((dx, "MUX3", m7))
        conns = cells[m7].get("connections", {})
        i0 = conns.get("I0", [])
        i1 = conns.get("I1", [])
        if i0 and i0[0] in drv_by_bit and cells[drv_by_bit[i0[0]]]["type"] == "MUX2_LUT6":
            _collect_mux6(drv_by_bit[i0[0]], dx, 4, out_members)
        if i1 and i1[0] in drv_by_bit and cells[drv_by_bit[i1[0]]]["type"] == "MUX2_LUT6":
            _collect_mux6(drv_by_bit[i1[0]], dx, 0, out_members)

    # Process top-down: MUX2_LUT8 -> MUX2_LUT7 -> MUX2_LUT6 -> MUX2_LUT5.
    for m8 in sorted(c for c, d in cells.items() if d.get("type") == "MUX2_LUT8"):
        if m8 in claimed:
            continue
        members: List[Tuple[int, str, str]] = []
        claimed.add(m8)
        members.append((0, "MUX7", m8))
        conns = cells[m8].get("connections", {})
        # MUX7 at (x, y): I0 <- (x+1, y)/MUX3, I1 <- (x, y)/MUX3
        i0 = conns.get("I0", [])
        i1 = conns.get("I1", [])
        if i0 and i0[0] in drv_by_bit and cells[drv_by_bit[i0[0]]]["type"] == "MUX2_LUT7":
            _collect_mux7(drv_by_bit[i0[0]], 1, members)
        if i1 and i1[0] in drv_by_bit and cells[drv_by_bit[i1[0]]]["type"] == "MUX2_LUT7":
            _collect_mux7(drv_by_bit[i1[0]], 0, members)
        used = {0: set(range(8)), 1: set(range(8))}
        clusters.append(MuxCluster(root=m8, width_clbs=2, members=members, used_lut_slots=used))

    for m7 in sorted(c for c, d in cells.items() if d.get("type") == "MUX2_LUT7"):
        if m7 in claimed:
            continue
        members = []
        _collect_mux7(m7, 0, members)
        clusters.append(MuxCluster(root=m7, width_clbs=1, members=members, used_lut_slots={0: set(range(8))}))

    for m6 in sorted(c for c, d in cells.items() if d.get("type") == "MUX2_LUT6"):
        if m6 in claimed:
            continue
        members = []
        _collect_mux6(m6, 0, 0, members)
        clusters.append(MuxCluster(root=m6, width_clbs=1, members=members, used_lut_slots={0: {0, 1, 2, 3}}))

    for m5 in sorted(c for c, d in cells.items() if d.get("type") == "MUX2_LUT5"):
        if m5 in claimed:
            continue
        members = []
        _collect_mux5(m5, 0, 0, members)
        clusters.append(MuxCluster(root=m5, width_clbs=1, members=members, used_lut_slots={0: {0, 1}}))

    return clusters, claimed


def _dff_control_key(cell: dict, gnd_bit: int) -> Tuple:
    """Slice-level control-set compatibility key for GW2A-18C DFFs."""
    ct = cell["type"]
    conns = cell.get("connections", {})
    mode = ct.rstrip("E")
    clk = conns.get("CLK", [None])[0]
    ce = conns.get("CE", [None])[0] if ct.endswith("E") else None
    lsr = None
    for p in ("RESET", "CLEAR", "SET", "PRESET"):
        if p in conns and conns[p]:
            lsr = conns[p][0]
            break
    clk_inv = mode in ("DFFN", "DFFNR", "DFFNC", "DFFNP", "DFFNS")
    is_async = mode in ("DFFNC", "DFFNP", "DFFC", "DFFP")
    has_lsr = mode not in ("DFF", "DFFN")
    return (clk, ce, lsr if has_lsr else None, clk_inv, is_async, has_lsr)


class _CLBGridState:
    """Tracks legal per-CLB LUT/ALU/MUX/DFF slice occupancy on GW2A-18C."""

    def __init__(self) -> None:
        self.clb_set: Set[Tuple[int, int]] = set(gw2a18c.clb_tiles())
        self.clb_list: List[Tuple[int, int]] = sorted(self.clb_set)
        # (x, y) -> set of used LUT/ALU slots (0..7)
        self.lut_used: Dict[Tuple[int, int], Set[int]] = defaultdict(set)
        # (x, y) -> set of slices (0..3) locked to ALU mode or LUT mode
        self.slice_mode: Dict[Tuple[int, int, int], str] = {}
        # (x, y) -> set of used MUX slots (0..7)
        self.mux_used: Dict[Tuple[int, int], Set[int]] = defaultdict(set)
        # (x, y) -> set of used DFF slots (0..5)
        self.dff_used: Dict[Tuple[int, int], Set[int]] = defaultdict(set)
        # (x, y, slice_idx 0..2) -> control_key
        self.dff_ctrl: Dict[Tuple[int, int, int], Tuple] = {}
        # (x, y, slot 0..5) -> output bit driven by LUT/ALU in that slot (for direct Fk->XDk)
        self.lut_out_bit: Dict[Tuple[int, int, int], int] = {}

        # Spatial bucket index by row for fast nearest-tile search
        self.rows = sorted({y for _x, y in self.clb_list})
        self.by_row: Dict[int, List[int]] = defaultdict(list)
        for x, y in self.clb_list:
            self.by_row[y].append(x)

    def _spiral_tiles(self, tx: float, ty: float):
        """Yield CLB (x, y) tiles ordered by Manhattan distance from (tx, ty) without sorting."""
        ix = max(1, min(gw2a18c.COLS - 2, int(round(tx))))
        iy = max(1, min(gw2a18c.ROWS - 2, int(round(ty))))
        clb_set = self.clb_set
        max_rad = gw2a18c.COLS + gw2a18c.ROWS
        if (ix, iy) in clb_set:
            yield (ix, iy)
        for rad in range(1, max_rad):
            any_in_bounds = False
            for dx in range(-rad, rad + 1):
                x = ix + dx
                if x < 1 or x >= gw2a18c.COLS - 1:
                    continue
                rem = rad - abs(dx)
                if rem == 0:
                    if 1 <= iy < gw2a18c.ROWS - 1:
                        any_in_bounds = True
                        if (x, iy) in clb_set:
                            yield (x, iy)
                else:
                    y1 = iy - rem
                    if 1 <= y1 < gw2a18c.ROWS - 1:
                        any_in_bounds = True
                        if (x, y1) in clb_set:
                            yield (x, y1)
                    y2 = iy + rem
                    if 1 <= y2 < gw2a18c.ROWS - 1:
                        any_in_bounds = True
                        if (x, y2) in clb_set:
                            yield (x, y2)
            if not any_in_bounds:
                break

    def place_mux_cluster(self, mc: MuxCluster, tx: float, ty: float) -> List[Tuple[str, str, Tuple[int, int]]]:
        """Place a MUX2_LUT5..8 cluster into legal CLB slot(s)."""
        if mc.width_clbs == 2:
            for x, y in self._spiral_tiles(tx, ty):
                if (x + 1, y) not in self.clb_set:
                    continue
                if self.lut_used[(x, y)] or self.lut_used[(x + 1, y)]:
                    continue
                if self.mux_used[(x, y)] or self.mux_used[(x + 1, y)]:
                    continue
                for dx in (0, 1):
                    self.lut_used[(x + dx, y)].update(range(8))
                    self.mux_used[(x + dx, y)].update(range(8))
                    for s in range(4):
                        self.slice_mode[(x + dx, y, s)] = "LUT"
                return [(cname, f"X{x + dx}Y{y}/{bel}", (x + dx, y)) for dx, bel, cname in mc.members]
            raise RuntimeError(f"Failed to place MUX2_LUT8 cluster {mc.root}")

        # width == 1: determine which base offset (0, 2, 4, 6) or (0, 4) or (0) fits.
        n_slots = len(mc.used_lut_slots[0])
        if n_slots == 8:
            offsets = (0,)
        elif n_slots == 4:
            offsets = (0, 4)
        else:
            offsets = (0, 2, 4, 6)

        for x, y in self._spiral_tiles(tx, ty):
            used_l = self.lut_used[(x, y)]
            used_m = self.mux_used[(x, y)]
            for off in offsets:
                need_l = {s + off for s in mc.used_lut_slots[0]}
                need_slices = {s // 2 for s in need_l}
                if need_l & used_l:
                    continue
                if any(self.slice_mode.get((x, y, sl)) == "ALU" for sl in need_slices):
                    continue
                # Check shifted MUX slots
                shifted_members: List[Tuple[str, str, Tuple[int, int]]] = []
                need_m: Set[int] = set()
                for _dx, bel, cname in mc.members:
                    prefix = bel[:3]
                    slot = int(bel[3:]) + off
                    if prefix == "MUX":
                        need_m.add(slot)
                    shifted_members.append((cname, f"X{x}Y{y}/{prefix}{slot}", (x, y)))
                if need_m & used_m:
                    continue
                used_l.update(need_l)
                used_m.update(need_m)
                for sl in need_slices:
                    self.slice_mode[(x, y, sl)] = "LUT"
                return shifted_members
        raise RuntimeError(f"Failed to place MUX cluster {mc.root}")

    def place_alu_chain(self, chain: List[str], tx: float, ty: float) -> List[Tuple[str, str, Tuple[int, int]]]:
        """Place an ALU carry chain across consecutive CLB columns starting at ALU0."""
        n_clbs = (len(chain) + 5) // 6
        # Search for a horizontal strip of `n_clbs` consecutive CLBs in a single row.
        for x, y in self._spiral_tiles(tx - n_clbs / 2.0, ty):
            if x + n_clbs - 1 > gw2a18c.COLS - 2:
                continue
            ok = True
            for k in range(n_clbs):
                cx = x + k
                if (cx, y) not in self.clb_set:
                    ok = False
                    break
                # Last CLB only needs `rem` ALU slots (slices 0..ceil(rem/2)-1), others need 0..5.
                rem = min(6, len(chain) - 6 * k)
                need_slices = (rem + 1) // 2
                need_slots = set(range(need_slices * 2))
                if need_slots & self.lut_used[(cx, y)]:
                    ok = False
                    break
                if any(self.slice_mode.get((cx, y, sl)) == "LUT" for sl in range(need_slices)):
                    ok = False
                    break
            if not ok:
                continue

            placed: List[Tuple[str, str, Tuple[int, int]]] = []
            for idx, cname in enumerate(chain):
                k = idx // 6
                slot = idx % 6
                cx = x + k
                self.lut_used[(cx, y)].add(slot)
                self.slice_mode[(cx, y, slot // 2)] = "ALU"
                placed.append((cname, f"X{cx}Y{y}/ALU{slot}", (cx, y)))
            return placed
        raise RuntimeError(f"Failed to place ALU chain of length {len(chain)} ({chain[0]})")

    def place_lut(
        self,
        cname: str,
        tx: float,
        ty: float,
        prefer_dff_slots: bool = False,
        soft_cap: int = 8,
    ) -> Tuple[str, Tuple[int, int]]:
        slot_order = (0, 1, 2, 3, 4, 5, 6, 7) if prefer_dff_slots else (6, 7, 0, 1, 2, 3, 4, 5)
        for cap in (soft_cap, 8) if soft_cap < 8 else (8,):
            for x, y in self._spiral_tiles(tx, ty):
                used = self.lut_used[(x, y)]
                if len(used) >= cap:
                    continue
                for slot in slot_order:
                    if slot in used:
                        continue
                    if self.slice_mode.get((x, y, slot // 2)) == "ALU":
                        continue
                    used.add(slot)
                    self.slice_mode[(x, y, slot // 2)] = "LUT"
                    return f"X{x}Y{y}/LUT{slot}", (x, y)
        raise RuntimeError(f"Out of LUT BELs placing {cname}")

    def try_place_dff_at(
        self,
        x: int,
        y: int,
        ctrl_key: Tuple,
        d_bit: Optional[int] = None,
        preferred_slot: Optional[int] = None,
    ) -> Optional[str]:
        if (x, y) not in self.clb_set:
            return None
        used = self.dff_used[(x, y)]
        if len(used) >= 6:
            return None
        slots = (
            [preferred_slot] + [s for s in range(6) if s != preferred_slot]
            if preferred_slot is not None and 0 <= preferred_slot < 6
            else list(range(6))
        )
        lut_u = self.lut_used[(x, y)]
        for slot in slots:
            if slot in used:
                continue
            # GW2A-18C XDk legality: DFFk.D can only be driven directly by LUTk/ALUk
            # in the same slot (Fk->XDk), or via LUTk pass-through when LUTk is free.
            if slot in lut_u:
                if d_bit is None or self.lut_out_bit.get((x, y, slot)) != d_bit:
                    continue
            sl = slot // 2
            existing = self.dff_ctrl.get((x, y, sl))
            if existing is not None and existing != ctrl_key:
                continue
            used.add(slot)
            self.dff_ctrl[(x, y, sl)] = ctrl_key
            return f"X{x}Y{y}/DFF{slot}"
        return None

    def place_dff(
        self,
        cname: str,
        tx: float,
        ty: float,
        ctrl_key: Tuple,
        d_bit: Optional[int] = None,
        hint_xy: Optional[Tuple[int, int]] = None,
        hint_slot: Optional[int] = None,
    ) -> Tuple[str, Tuple[int, int]]:
        if hint_xy is not None:
            bel = self.try_place_dff_at(
                hint_xy[0], hint_xy[1], ctrl_key, d_bit=d_bit, preferred_slot=hint_slot
            )
            if bel is not None:
                return bel, hint_xy
        for x, y in self._spiral_tiles(tx, ty):
            bel = self.try_place_dff_at(x, y, ctrl_key, d_bit=d_bit)
            if bel is not None:
                return bel, (x, y)
        raise RuntimeError(f"Out of DFF BELs placing {cname}")


def pack_and_place(
    yosys_netlist: dict,
    cst_path: Path,
) -> Tuple[dict, PackStats]:
    """Pack, legalize, and fully place a Yosys JSON netlist for GW2A-18C."""
    t0 = time.perf_counter()
    _, raw_top = _select_top_module(yosys_netlist)
    mod = copy.deepcopy(raw_top)
    mod["settings"] = {
        "packer.arch": "himbaechel/gowin",
        "packer.chipdb": "GW2A-18C",
        "packer.partno": "GW2AR-LV18QN88C8/I7",
        "cst.filename": str(cst_path),
    }

    next_bit = [_max_bit_id(mod) + 1]
    gnd_bit, vcc_bit = _normalize_constants(mod, next_bit)
    _normalize_primitives(mod, gnd_bit, vcc_bit)

    cst_locs, cst_attrs = gw2a18c.parse_cst_full(cst_path)
    fixed_xy, io_count, oser_count = _pack_ios_and_iologic(mod, cst_locs, cst_attrs, gnd_bit, vcc_bit)
    pll_count, clkdiv_count, bufg_count = _pack_clocks(mod, fixed_xy)

    alu_chains = _extract_alu_chains(mod, gnd_bit, vcc_bit, next_bit)
    mux_clusters, mux_claimed = _extract_mux_clusters(mod)

    cells = mod["cells"]
    # Build connectivity graph for analytical placement.
    net_cells: Dict[int, List[str]] = defaultdict(list)
    cell_nets: Dict[str, Set[int]] = defaultdict(set)
    for cname, cell in cells.items():
        if cell.get("type") in ("GOWIN_GND", "GOWIN_VCC", "GSR"):
            continue
        for bits in cell.get("connections", {}).values():
            for b in bits:
                if isinstance(b, int) and b not in (gnd_bit, vcc_bit):
                    net_cells[b].append(cname)
                    cell_nets[cname].add(b)

    filtered_nets: Dict[int, List[str]] = {}
    filtered_cell_nets: Dict[str, Set[int]] = defaultdict(set)
    for nid, clist in net_cells.items():
        uniq = list(dict.fromkeys(clist))
        if 2 <= len(uniq) <= 64:
            filtered_nets[nid] = uniq
            for c in uniq:
                filtered_cell_nets[c].add(nid)

    domains = {cname: placer.classify_domain(cname) for cname in cells}
    fixed_float: Dict[str, Tuple[float, float]] = {
        c: (float(x), float(y)) for c, (x, y) in fixed_xy.items()
    }

    # 1. Analytical seed + domain-aware DSP & BSRAM placement (reusing Phase 1 placer).
    dsp_cells = sorted(c for c, d in cells.items() if d.get("type") == "MULT18X18")
    bsram_cells = sorted(c for c, d in cells.items() if d.get("type") in ("SP", "DP", "SDP", "ROM"))
    all_macros = dsp_cells + bsram_cells

    pos = placer._quadratic_relax(cells, filtered_nets, filtered_cell_nets, fixed_float, iterations=20)

    dsp_grid = gw2a18c.dsp_sites()
    bsram_grid = gw2a18c.bsram_sites()
    naive_pos = dict(pos)
    for c, s in zip(dsp_cells, dsp_grid):
        naive_pos[c] = (float(s.x), float(s.y))
    for c, s in zip(bsram_cells, bsram_grid):
        naive_pos[c] = (float(s.x), float(s.y))
    hpwl_initial = placer._macro_hpwl(all_macros, naive_pos, filtered_nets, domains)

    dsp_assign = placer._assign_macros_by_domain(dsp_cells, dsp_grid, pos, domains)
    dsp_assign = placer._refine_macro_swaps(dsp_cells, dsp_grid, dsp_assign, pos, filtered_nets, domains)

    for c, s in dsp_assign.items():
        cells[c].setdefault("attributes", {})["NEXTPNR_BEL"] = s.name
        fixed_float[c] = (float(s.x), float(s.y))
    pos = placer._quadratic_relax(cells, filtered_nets, filtered_cell_nets, fixed_float, iterations=16)

    bsram_assign = placer._assign_macros_by_domain(bsram_cells, bsram_grid, pos, domains)
    bsram_assign = placer._refine_macro_swaps(bsram_cells, bsram_grid, bsram_assign, pos, filtered_nets, domains)

    for c, s in bsram_assign.items():
        cells[c].setdefault("attributes", {})["NEXTPNR_BEL"] = s.name
        fixed_float[c] = (float(s.x), float(s.y))
    pos = placer._quadratic_relax(cells, filtered_nets, filtered_cell_nets, fixed_float, iterations=16)
    hpwl_final = placer._macro_hpwl(all_macros, pos, filtered_nets, domains)

    # 1b. Spread movable logic across the die when design is large enough to congest the center.
    movable = [c for c in cells if c not in fixed_float and cells[c].get("type") not in ("GOWIN_GND", "GOWIN_VCC", "GSR")]
    if len(movable) > 800:
        # Rank-based 2D spreading blended with quadratic coordinates to preserve macro locality
        # while preventing an 8/8 CLB density brick in the middle of the chip.
        by_x = sorted(movable, key=lambda c: (pos[c][0], c))
        by_y = sorted(movable, key=lambda c: (pos[c][1], c))
        nx = max(1, len(by_x) - 1)
        ny = max(1, len(by_y) - 1)
        rx = {c: 2.0 + (gw2a18c.COLS - 5.0) * (i / nx) for i, c in enumerate(by_x)}
        ry = {c: 2.0 + (gw2a18c.ROWS - 5.0) * (i / ny) for i, c in enumerate(by_y)}
        blend = 0.65
        for c in movable:
            ox, oy = pos[c]
            pos[c] = ((1.0 - blend) * ox + blend * rx[c], (1.0 - blend) * oy + blend * ry[c])

    # 2. Legalize CLB clusters & logic: MUX trees -> ALU carry chains -> standalone LUTs -> DFFs.
    grid = _CLBGridState()
    # Track driver (x, y, slot) for LUT/ALU/MUX outputs so DFFs can co-locate on XD0..5 fast wires.
    drv_loc_by_bit: Dict[int, Tuple[int, int, Optional[int]]] = {}

    def record_driver(cname: str, bel_str: str, xy: Tuple[int, int]) -> None:
        cell = cells[cname]
        ct = cell["type"]
        sub = bel_str.split("/", 1)[1]
        slot = int(sub[3:]) if sub.startswith(("LUT", "ALU")) and sub[3:].isdigit() else None
        out_port = "F" if ct in LUT_TYPES else ("SUM" if ct == "ALU" else ("O" if ct in MUX_TYPES else None))
        if out_port:
            bits = cell.get("connections", {}).get(out_port, [])
            if bits and isinstance(bits[0], int):
                drv_loc_by_bit[bits[0]] = (xy[0], xy[1], slot)
                if slot is not None and 0 <= slot < 6:
                    grid.lut_out_bit[(xy[0], xy[1], slot)] = bits[0]

    # 2a. MUX2_LUT5..8 clusters (largest first).
    mux_clusters.sort(key=lambda m: (-m.width_clbs, -len(m.members), m.root))
    mux_count = 0
    for mc in mux_clusters:
        xs = [pos[cname][0] for _dx, _b, cname in mc.members if cname in pos]
        ys = [pos[cname][1] for _dx, _b, cname in mc.members if cname in pos]
        tx = sum(xs) / len(xs) if xs else 27.0
        ty = sum(ys) / len(ys) if ys else 27.0
        for cname, bel_str, xy in grid.place_mux_cluster(mc, tx, ty):
            cells[cname].setdefault("attributes", {})["NEXTPNR_BEL"] = bel_str
            pos[cname] = (float(xy[0]), float(xy[1]))
            record_driver(cname, bel_str, xy)
            if cells[cname]["type"] in MUX_TYPES:
                mux_count += 1

    # 2b. ALU carry chains (longest first so wide adders/counters claim clean horizontal strips).
    alu_chains.sort(key=lambda ch: (-len(ch), ch[0]))
    alu_count = 0
    for ch in alu_chains:
        xs = [pos[c][0] for c in ch if c in pos]
        ys = [pos[c][1] for c in ch if c in pos]
        tx = sum(xs) / len(xs) if xs else 27.0
        ty = sum(ys) / len(ys) if ys else 27.0
        for cname, bel_str, xy in grid.place_alu_chain(ch, tx, ty):
            cells[cname].setdefault("attributes", {})["NEXTPNR_BEL"] = bel_str
            pos[cname] = (float(xy[0]), float(xy[1]))
            record_driver(cname, bel_str, xy)
            alu_count += 1

    # Find bits feeding DFF.D so standalone LUTs driving DFFs prefer slots 0..5.
    dff_d_bits: Set[int] = set()
    for cell in cells.values():
        if cell.get("type") in DFF_TYPES:
            db = cell.get("connections", {}).get("D", [])
            if db and isinstance(db[0], int):
                dff_d_bits.add(db[0])

    # 2c. Standalone LUT1..4 cells with density-aware soft cap to avoid 8/8 congestion bricks.
    standalone_luts = [
        c
        for c, d in cells.items()
        if d.get("type") in LUT_TYPES and "NEXTPNR_BEL" not in d.get("attributes", {})
    ]
    total_lut_equiv = len(standalone_luts) + alu_count + sum(len(m.members) for m in mux_clusters)
    avg_luts = total_lut_equiv / max(1, len(grid.clb_list))
    lut_soft_cap = max(4, min(6, int(math.ceil(avg_luts * 1.35)))) if len(standalone_luts) > 400 else 8
    # Place LUTs closest to macros/anchors first (order by net degree descending).
    standalone_luts.sort(key=lambda c: (-len(filtered_cell_nets.get(c, ())), c))
    for cname in standalone_luts:
        tx, ty = pos[cname]
        fb = cells[cname].get("connections", {}).get("F", [])
        drives_dff = bool(fb and fb[0] in dff_d_bits)
        bel_str, xy = grid.place_lut(cname, tx, ty, prefer_dff_slots=drives_dff, soft_cap=lut_soft_cap)
        cells[cname].setdefault("attributes", {})["NEXTPNR_BEL"] = bel_str
        pos[cname] = (float(xy[0]), float(xy[1]))
        record_driver(cname, bel_str, xy)

    # 2d. DFF* cells (co-locating with their D-pin driver when control set matches).
    dff_cells = [
        c
        for c, d in cells.items()
        if d.get("type") in DFF_TYPES and "NEXTPNR_BEL" not in d.get("attributes", {})
    ]
    # Place DFFs driven by placed LUT/ALU/MUX first so they claim same-tile XD0..5 fast paths.
    dff_cells.sort(
        key=lambda c: (
            0 if (cells[c].get("connections", {}).get("D", [None])[0] in drv_loc_by_bit) else 1,
            c,
        )
    )
    for cname in dff_cells:
        tx, ty = pos[cname]
        ctrl_key = _dff_control_key(cells[cname], gnd_bit)
        db = cells[cname].get("connections", {}).get("D", [])
        d_bit = db[0] if (db and isinstance(db[0], int)) else None
        hint_xy = None
        hint_slot = None
        if d_bit is not None and d_bit in drv_loc_by_bit:
            hx, hy, hslot = drv_loc_by_bit[d_bit]
            hint_xy = (hx, hy)
            hint_slot = hslot
            tx, ty = float(hx), float(hy)
        bel_str, xy = grid.place_dff(
            cname, tx, ty, ctrl_key, d_bit=d_bit, hint_xy=hint_xy, hint_slot=hint_slot
        )
        cells[cname].setdefault("attributes", {})["NEXTPNR_BEL"] = bel_str
        pos[cname] = (float(xy[0]), float(xy[1]))

    # Verify every cell has NEXTPNR_BEL.
    unplaced = [
        (c, d.get("type"))
        for c, d in cells.items()
        if "NEXTPNR_BEL" not in d.get("attributes", {})
    ]
    if unplaced:
        raise RuntimeError(f"Unplaced cells remain ({len(unplaced)}): {unplaced[:8]}")

    # Ensure every integer net bit has a netnames entry (for router ROUTING serialization).
    netnames = mod.setdefault("netnames", {})
    covered_bits: Set[int] = set()
    for ndata in netnames.values():
        ndata.setdefault("attributes", {})["ROUTING"] = ""
        for b in ndata.get("bits", []):
            if isinstance(b, int):
                covered_bits.add(b)
    for cell in cells.values():
        for bits in cell.get("connections", {}).values():
            for b in bits:
                if isinstance(b, int) and b not in covered_bits:
                    netnames[f"$net_{b}"] = {
                        "hide_name": 1,
                        "bits": [b],
                        "attributes": {"ROUTING": ""},
                    }
                    covered_bits.add(b)

    lut_count = sum(1 for d in cells.values() if d.get("type") in LUT_TYPES)
    dff_count = sum(1 for d in cells.values() if d.get("type") in DFF_TYPES)

    out_netlist = {
        "creator": "hdl-pnr standalone packer/placer",
        "modules": {"top": mod},
    }
    stats = PackStats(
        total_cells=len(cells),
        lut_count=lut_count,
        dff_count=dff_count,
        alu_count=alu_count,
        alu_chains=len(alu_chains),
        mux_count=mux_count,
        dsp_count=len(dsp_assign),
        bsram_count=len(bsram_assign),
        io_count=io_count,
        pll_count=pll_count,
        clkdiv_count=clkdiv_count,
        oser_count=oser_count,
        bufg_count=bufg_count,
        macro_hpwl_initial=hpwl_initial,
        macro_hpwl_final=hpwl_final,
        elapsed_s=time.perf_counter() - t0,
    )
    return out_netlist, stats
