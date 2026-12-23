#!/usr/bin/env python3
"""Unit and end-to-end tests for Phase 2 GW2A-18C PathFinder router and C8/I7 STA."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from dataclasses import dataclass
from typing import Dict, List, Optional, Sequence, Set, Tuple

_THIS_DIR = os.path.dirname(os.path.abspath(__file__))
if _THIS_DIR not in sys.path:
    sys.path.insert(0, _THIS_DIR)

from rrg import GW2A18CRRG, PipEdge, ensure_apycula_importable  # noqa: E402
from router import NetSpec, PathFinderRouter, route_netlist  # noqa: E402
from sta import TimingGraph, analyze_timing  # noqa: E402

GOWIN_PACK = "/Users/jasonqin/Documents/Libs/oss-cad-suite/bin/gowin_pack"
REPO_ROOT = os.path.abspath(os.path.join(_THIS_DIR, "..", ".."))


class _DummyTiming:
    min_delay_per_tile = 0.05


class _SyntheticRRG:
    """Small contended routing graph for testing PathFinder congestion negotiation."""

    def __init__(self) -> None:
        self.rows = 4
        self.cols = 4
        self.timing = _DummyTiming()
        # Nodes:
        # 0: src_A (0,0)   1: src_B (1,0)
        # 2: fast_shared (0,1) — cheap bottleneck shared by both A and B
        # 3: detour_A (0,2)    4: detour_B (2,1)
        # 5: dst_A (0,3)   6: dst_B (1,3)
        self._pos = {
            0: (0, 0),
            1: (1, 0),
            2: (0, 1),
            3: (0, 2),
            4: (2, 1),
            5: (0, 3),
            6: (1, 3),
        }
        self._adj: Dict[int, List[PipEdge]] = {
            0: [
                PipEdge(2, "X1Y0/W_FAST/S0", "X1Y0/W_FAST", 0.10),
                PipEdge(3, "X2Y0/W_DETA/S0", "X2Y0/W_DETA", 0.35),
            ],
            1: [
                PipEdge(2, "X1Y0/W_FAST/S1", "X1Y0/W_FAST", 0.10),
                PipEdge(4, "X1Y2/W_DETB/S1", "X1Y2/W_DETB", 0.35),
            ],
            2: [
                PipEdge(5, "X3Y0/D0/W_FAST", "X3Y0/D0", 0.10),
                PipEdge(6, "X3Y1/D1/W_FAST", "X3Y1/D1", 0.10),
            ],
            3: [PipEdge(5, "X3Y0/D0/W_DETA", "X3Y0/D0", 0.35)],
            4: [PipEdge(6, "X3Y1/D1/W_DETB", "X3Y1/D1", 0.35)],
            5: [],
            6: [],
        }

    def node_pos(self, nid: int) -> Tuple[int, int]:
        return self._pos[nid]

    def node_key(self, nid: int) -> tuple:
        r, c = self._pos[nid]
        return ("L", r, c, f"N{nid}")

    def out_edges(
        self,
        nid: int,
        occupied_luts: Optional[Set[Tuple[int, int, int]]] = None,
        allow_xd_passthrough: bool = True,
    ) -> Sequence[PipEdge]:
        return self._adj.get(nid, ())


class TestRouterUnit(unittest.TestCase):
    _rrg: Optional[GW2A18CRRG] = None

    @classmethod
    def setUpClass(cls) -> None:
        cls._rrg = GW2A18CRRG()

    def test_intertile_wire_propagation_and_uturn(self) -> None:
        rrg = self._rrg
        assert rrg is not None
        # Span-2 west wire: X4Y47/W250 == X2Y47/W252
        self.assertEqual(rrg.node_id(47, 4, "W250"), rrg.node_id(47, 2, "W252"))
        # Bidirectional SN20: X4Y47/SN20 == X4Y48/S121 == X4Y46/N121
        self.assertEqual(rrg.node_id(47, 4, "SN20"), rrg.node_id(48, 4, "S121"))
        self.assertEqual(rrg.node_id(47, 4, "SN20"), rrg.node_id(46, 4, "N121"))
        # Edge U-turn bounce: X55Y29/E830 bounces off east edge to X48Y29/W838
        self.assertEqual(rrg.node_id(29, 55, "E830"), rrg.node_id(29, 48, "W838"))
        # DFF3 shares CLK1 / LSR1 with DFF2, and uses XD3 for D
        self.assertEqual(rrg.cell_pin_wire("DFFR", "X4Y47/DFF3", "CLK"), (47, 4, "CLK1"))
        self.assertEqual(rrg.cell_pin_wire("DFFR", "X4Y47/DFF3", "RESET"), (47, 4, "LSR1"))
        self.assertEqual(rrg.cell_pin_wire("DFFR", "X4Y47/DFF3", "D"), (47, 4, "XD3"))

    def test_pathfinder_negotiated_congestion_convergence(self) -> None:
        srrg = _SyntheticRRG()
        nets = [
            NetSpec(net_id=1, name="net_a", src_node=0, sink_nodes=[5]),
            NetSpec(net_id=2, name="net_b", src_node=1, sink_nodes=[6]),
        ]
        pf = PathFinderRouter(srrg, max_iters=15, init_p_fac=0.5, p_fac_mult=1.8, h_fac=1.0)
        stats = pf.route_all(nets)
        self.assertEqual(stats.overflow, 0)
        self.assertEqual(stats.failed_sinks, 0)
        # Exactly one net keeps fast node 2, the other takes its detour (3 or 4)
        used_2 = sum(1 for r in pf.routes.values() if 2 in r.tree_nodes)
        self.assertEqual(used_2, 1)

    def test_sta_synthetic_reg_to_reg_path(self) -> None:
        rrg = self._rrg
        assert rrg is not None
        nl = {
            "modules": {
                "top": {
                    "cells": {
                        "ff0": {
                            "type": "DFFR",
                            "attributes": {"NEXTPNR_BEL": "X4Y47/DFF0"},
                            "port_directions": {"CLK": "input", "D": "input", "Q": "output"},
                            "connections": {"CLK": [1], "D": [4], "Q": [2]},
                        },
                        "lut0": {
                            "type": "LUT4",
                            "attributes": {"NEXTPNR_BEL": "X4Y47/LUT0"},
                            "port_directions": {"I0": "input", "F": "output"},
                            "connections": {"I0": [2], "F": [3]},
                        },
                        "ff1": {
                            "type": "DFFR",
                            "attributes": {"NEXTPNR_BEL": "X4Y47/DFF1"},
                            "port_directions": {"CLK": "input", "D": "input", "Q": "output"},
                            "connections": {"CLK": [1], "D": [3], "Q": [4]},
                        },
                    },
                    "netnames": {
                        "clk": {"bits": [1], "attributes": {"ROUTING": ""}},
                        "q0": {
                            "bits": [2],
                            "attributes": {
                                "ROUTING": "X4Y47/Q0;;1;X4Y47/X01;X4Y47/X01/Q0;1;X4Y47/A0;X4Y47/A0/X01;1"
                            },
                        },
                        "f0": {
                            "bits": [3],
                            "attributes": {
                                "ROUTING": "X4Y47/F0;;1;X4Y47/X02;X4Y47/X02/F0;1;X4Y47/A1;X4Y47/A1/X02;1;X4Y47/XD1;X4Y47/XD1/A1;1"
                            },
                        },
                        "q1": {"bits": [4], "attributes": {"ROUTING": ""}},
                    },
                }
            }
        }
        rep = analyze_timing(nl, rrg=rrg)
        self.assertIn("clk", rep.domains)
        cp = rep.domains["clk"]
        self.assertEqual(cp.launch_cell, "ff0")
        self.assertEqual(cp.capture_cell, "ff1")
        self.assertGreater(cp.logic_ns, 0.5)
        self.assertGreater(cp.route_ns, 0.3)
        self.assertAlmostEqual(cp.fmax_mhz, 1000.0 / cp.period_ns, places=2)

    def _run_e2e_pack(self, rel_json: str, min_routed_nets: int) -> None:
        in_path = os.path.join(REPO_ROOT, rel_json)
        if not os.path.exists(in_path):
            self.skipTest(f"{rel_json} not built yet")
        with open(in_path) as f:
            nl = json.load(f)

        routed, stats, sta = route_netlist(nl, rrg=self._rrg, max_iters=25)
        self.assertEqual(stats.overflow, 0, f"Congestion overflow on {rel_json}")
        self.assertEqual(stats.failed_sinks, 0, f"Unrouted sinks on {rel_json}")
        self.assertGreaterEqual(stats.routed_nets, min_routed_nets)
        self.assertTrue(sta.domains, "Expected at least one clock domain in STA")
        for cp in sta.domains.values():
            self.assertGreater(cp.fmax_mhz, 50.0)

        if os.path.exists(GOWIN_PACK):
            with tempfile.TemporaryDirectory() as td:
                rjson = os.path.join(td, "routed.json")
                fs_out = os.path.join(td, "out.fs")
                with open(rjson, "w") as f:
                    json.dump(routed, f)
                proc = subprocess.run(
                    [GOWIN_PACK, "-d", "GW2A-18C", "-o", fs_out, rjson],
                    capture_output=True,
                    text=True,
                )
                self.assertEqual(proc.returncode, 0, f"gowin_pack failed:\n{proc.stderr}")
                self.assertGreater(os.path.getsize(fs_out), 100_000)

    def test_e2e_blinky_tn20k_route_and_pack(self) -> None:
        self._run_e2e_pack("build/blinky_tn20k_pnr.json", min_routed_nets=60)

    def test_e2e_rtlil_uart_hello_route_and_pack(self) -> None:
        self._run_e2e_pack("build/rtlil_uart_hello_pnr.json", min_routed_nets=130)

    def test_python_fallback_blinky(self) -> None:
        in_path = os.path.join(REPO_ROOT, "build/blinky_tn20k_pnr.json")
        if not os.path.exists(in_path):
            self.skipTest("build/blinky_tn20k_pnr.json not built yet")
        with open(in_path) as f:
            nl = json.load(f)
        _routed, stats, sta = route_netlist(nl, rrg=self._rrg, max_iters=15, engine="python")
        self.assertEqual(stats.overflow, 0)
        self.assertEqual(stats.failed_sinks, 0)
        self.assertTrue(sta.domains)

    def test_timing_graph_criticality_and_tree_seeding(self) -> None:
        rrg = self._rrg
        assert rrg is not None
        # Two parallel reg->reg paths on the same clock: a 3-LUT critical chain vs a 0-LUT direct hop
        nl = {
            "modules": {
                "top": {
                    "cells": {
                        "ff_src": {
                            "type": "DFFR",
                            "attributes": {"NEXTPNR_BEL": "X4Y47/DFF0"},
                            "port_directions": {"CLK": "input", "D": "input", "Q": "output"},
                            "connections": {"CLK": [1], "D": [9], "Q": [2]},
                        },
                        "lut_a": {
                            "type": "LUT4",
                            "attributes": {"NEXTPNR_BEL": "X4Y47/LUT0"},
                            "port_directions": {"I0": "input", "F": "output"},
                            "connections": {"I0": [2], "F": [3]},
                        },
                        "lut_b": {
                            "type": "LUT4",
                            "attributes": {"NEXTPNR_BEL": "X5Y47/LUT0"},
                            "port_directions": {"I0": "input", "F": "output"},
                            "connections": {"I0": [3], "F": [4]},
                        },
                        "lut_c": {
                            "type": "LUT4",
                            "attributes": {"NEXTPNR_BEL": "X6Y47/LUT0"},
                            "port_directions": {"I0": "input", "F": "output"},
                            "connections": {"I0": [4], "F": [5]},
                        },
                        "ff_crit": {
                            "type": "DFFR",
                            "attributes": {"NEXTPNR_BEL": "X7Y47/DFF0"},
                            "port_directions": {"CLK": "input", "D": "input", "Q": "output"},
                            "connections": {"CLK": [1], "D": [5], "Q": [9]},
                        },
                        "ff_fast": {
                            "type": "DFFR",
                            "attributes": {"NEXTPNR_BEL": "X4Y47/DFF1"},
                            "port_directions": {"CLK": "input", "D": "input", "Q": "output"},
                            "connections": {"CLK": [1], "D": [2], "Q": [10]},
                        },
                    },
                    "netnames": {"clk": {"bits": [1], "attributes": {"ROUTING": ""}}},
                }
            }
        }
        tg = TimingGraph(nl, rrg)
        net_crit, sink_crit, t_max = tg.compute_criticalities(None)
        self.assertIn(1, t_max)
        # Nets on the 3-LUT chain (bits 2, 3, 4, 5) have maximal criticality
        for b in (2, 3, 4, 5):
            self.assertGreaterEqual(net_crit.get(b, 0.0), 0.90)
        # On multi-sink net 2, the sink feeding lut_a is critical while ff_fast has large slack
        crit_tw = rrg.cell_pin_wire("LUT4", "X4Y47/LUT0", "I0")
        fast_tw = rrg.cell_pin_wire("DFFR", "X4Y47/DFF1", "D")
        assert crit_tw is not None and fast_tw is not None
        self.assertGreater(sink_crit[(2, crit_tw)], sink_crit[(2, fast_tw)] + 0.35)


if __name__ == "__main__":
    ensure_apycula_importable()
    unittest.main()
