"""GW2A-18C (GW2AR-LV18QN88C8/I7) device grid, BEL sites, and .cst pin resolver.

Coordinates match Apicula's GW2A-18C chipdb and nextpnr-himbaechel's X<col>Y<row>/<BEL>
naming convention (56 columns x 55 rows, 0-indexed).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Tuple

ROWS = 55
COLS = 56

# Exact 48 MULT18X18 DSP BELs on GW2A-18C (6 columns x 2 rows x 4 sub-BELs).
DSP_COLS: Tuple[int, ...] = (1, 10, 19, 28, 37, 46)
DSP_ROWS: Tuple[int, ...] = (18, 36)
DSP_SUBS: Tuple[str, ...] = (
    "MULT18X1800",
    "MULT18X1801",
    "MULT18X1810",
    "MULT18X1811",
)

# Exact 46 legal BSRAM tiles on GW2A-18C (excluding BSRAM_AUX tiles).
BSRAM_ROW_COLS: Dict[int, Tuple[int, ...]] = {
    9: (4, 7, 10, 13, 16, 19, 22, 25, 28, 31, 34, 37, 40, 43, 46, 49),
    27: (1, 4, 7, 10, 13, 16, 19, 22, 31, 34, 37, 40, 43, 46),
    45: (4, 7, 10, 13, 16, 19, 22, 25, 28, 31, 34, 37, 40, 43, 46, 49),
}

# Rows occupied by BSRAM or DSP strips (not regular CLB logic tiles).
NON_CLB_ROWS = frozenset({0, 9, 18, 27, 36, 45, 54})
NON_CLB_COLS = frozenset({0, 55})

LUT_SUBS: Tuple[str, ...] = tuple(f"LUT{i}" for i in range(8))
DFF_SUBS: Tuple[str, ...] = tuple(f"DFF{i}" for i in range(6))

# QFN88 package pin -> Gowin I/O site mapping from Apicula GW2A-18C.msgpack.xz.
QFN88_PINS: Dict[str, str] = {
    "4": "IOL7A", "5": "IOR25B", "6": "IOR26A", "7": "IOR26B",
    "8": "IOR25A", "9": "IOR31B", "10": "IOL29A", "11": "IOL29B",
    "13": "IOL45A", "15": "IOL47A", "16": "IOL47B", "17": "IOL49A",
    "18": "IOL49B", "19": "IOL51A", "20": "IOL51B", "25": "IOB6A",
    "26": "IOB6B", "27": "IOB8A", "28": "IOB8B", "29": "IOB14A",
    "30": "IOB14B", "31": "IOB18A", "32": "IOB18B", "33": "IOB24A",
    "34": "IOB24B", "35": "IOB30A", "36": "IOB30B", "37": "IOB34A",
    "38": "IOB34B", "39": "IOB40A", "40": "IOB40B", "41": "IOB43A",
    "42": "IOB42B", "48": "IOR49B", "49": "IOR49A", "51": "IOR45A",
    "52": "IOR39A", "53": "IOR38B", "54": "IOR38A", "55": "IOR36B",
    "56": "IOR36A", "57": "IOR35A", "59": "IOR34B", "60": "IOR34A",
    "61": "IOR33B", "62": "IOR33A", "63": "IOR29A", "69": "IOT50A",
    "70": "IOT44B", "71": "IOT44A", "72": "IOT40B", "73": "IOT40A",
    "74": "IOT34B", "75": "IOT34A", "76": "IOT30B", "77": "IOT30A",
    "79": "IOT27B", "80": "IOT27A", "81": "IOT17B", "82": "IOT17A",
    "83": "IOT6B", "84": "IOT6A", "85": "IOT4B", "86": "IOT4A",
    "87": "IOR30B", "88": "IOR30A",
}

_IO_SITE_RE = re.compile(r"^IO([LRTB])(\d+)([AB])$")
_IO_LOC_RE = re.compile(r'IO_LOC\s+"([^"]+)"\s+([A-Za-z0-9_]+)\s*;')
_IO_PORT_RE = re.compile(r'IO_PORT\s+"([^"]+)"\s+([^;]+);')
_KV_RE = re.compile(r"([A-Za-z0-9_]+)\s*=\s*([A-Za-z0-9_.+-]+)")


@dataclass(frozen=True)
class BelSite:
    x: int
    y: int
    bel: str

    @property
    def name(self) -> str:
        return f"X{self.x}Y{self.y}/{self.bel}"


def dsp_sites() -> List[BelSite]:
    """Return all 48 legal MULT18X18 BEL sites on GW2A-18C."""
    sites: List[BelSite] = []
    for y in DSP_ROWS:
        for x in DSP_COLS:
            for sub in DSP_SUBS:
                sites.append(BelSite(x=x, y=y, bel=sub))
    return sites


def bsram_sites() -> List[BelSite]:
    """Return all 46 legal BSRAM BEL sites on GW2A-18C."""
    sites: List[BelSite] = []
    for y, xs in BSRAM_ROW_COLS.items():
        for x in xs:
            sites.append(BelSite(x=x, y=y, bel="BSRAM"))
    return sites


def clb_tiles() -> List[Tuple[int, int]]:
    """Return all legal (x, y) CLB logic tile coordinates on GW2A-18C."""
    tiles: List[Tuple[int, int]] = []
    for y in range(1, ROWS - 1):
        if y in NON_CLB_ROWS:
            continue
        for x in range(1, COLS - 1):
            if x in NON_CLB_COLS:
                continue
            tiles.append((x, y))
    return tiles


def site_to_xys(site_or_pin: str) -> Optional[Tuple[int, int, str]]:
    """Resolve a QFN88 pin number or Gowin I/O site (e.g. IOL7A, IOB30A) to (x, y, 'A'|'B')."""
    site = QFN88_PINS.get(site_or_pin, site_or_pin)
    m = _IO_SITE_RE.match(site)
    if not m:
        return None
    edge, idx_s, side = m.groups()
    idx = int(idx_s) - 1
    if edge == "L":
        return (0, idx, side)
    if edge == "R":
        return (COLS - 1, idx, side)
    if edge == "T":
        return (idx, 0, side)
    if edge == "B":
        return (idx, ROWS - 1, side)
    return None


def site_to_xy(site_or_pin: str) -> Optional[Tuple[int, int]]:
    """Resolve a QFN88 pin number or Gowin I/O site (e.g. IOL7A, IOB30A) to (x, y)."""
    xys = site_to_xys(site_or_pin)
    return (xys[0], xys[1]) if xys is not None else None


def parse_cst_full(
    cst_path: Path,
) -> Tuple[Dict[str, Tuple[int, int, str]], Dict[str, Dict[str, str]]]:
    """Parse Gowin .cst IO_LOC and IO_PORT statements.

    Returns:
      - locs: port_name -> (x, y, 'A'|'B')
      - port_attrs: port_name -> {attr_name: attr_val}
    """
    locs: Dict[str, Tuple[int, int, str]] = {}
    port_attrs: Dict[str, Dict[str, str]] = {}
    text = cst_path.read_text(encoding="utf-8")
    for line in text.splitlines():
        line = line.split("//", 1)[0].strip()
        if not line:
            continue
        m_loc = _IO_LOC_RE.search(line)
        if m_loc:
            port, loc = m_loc.groups()
            xys = site_to_xys(loc)
            if xys is not None:
                locs[port] = xys
            continue
        m_port = _IO_PORT_RE.search(line)
        if m_port:
            port, rest = m_port.groups()
            attrs = port_attrs.setdefault(port, {})
            for k, v in _KV_RE.findall(rest):
                attrs[k.upper()] = v.upper()
    return locs, port_attrs


def parse_cst(cst_path: Path) -> Dict[str, Tuple[int, int]]:
    """Parse Gowin .cst IO_LOC statements into a port_name -> (x, y) map."""
    locs, _ = parse_cst_full(cst_path)
    return {p: (x, y) for p, (x, y, _s) in locs.items()}
