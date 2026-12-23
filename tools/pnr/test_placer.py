#!/usr/bin/env python3
"""Unit and legality tests for the GW2A-18C Phase 1 custom placer."""

from __future__ import annotations

import copy
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT / "tools"))

from pnr import gw2a18c, placer  # noqa: E402


class TestGw2a18cGrid(unittest.TestCase):
    def test_site_counts(self) -> None:
        dsps = gw2a18c.dsp_sites()
        bsrams = gw2a18c.bsram_sites()
        self.assertEqual(len(dsps), 48)
        self.assertEqual(len(bsrams), 46)
        self.assertEqual(len({s.name for s in dsps}), 48)
        self.assertEqual(len({s.name for s in bsrams}), 46)

    def test_parse_spectre_cst(self) -> None:
        cst = ROOT / "boards" / "tangnano20k" / "spectre-mpu" / "pins.cst"
        anchors = gw2a18c.parse_cst(cst)
        self.assertEqual(anchors["clk_27m"], (0, 6))
        self.assertEqual(anchors["uart_tx"], (49, 0))
        self.assertEqual(anchors["hdmi_p[0]"], (29, 54))
        self.assertEqual(anchors["O_sdram_clk"], (55, 10))
        self.assertEqual(anchors["IO_sdram_dq[0]"], (0, 2))


class TestDomainPlacer(unittest.TestCase):
    def _synthetic_netlist(self) -> dict:
        return {
            "modules": {
                "top": {
                    "ports": {
                        "clk_27m": {"direction": "input", "bits": [2]},
                        "hdmi_p": {"direction": "output", "bits": [3]},
                        "uart_tx": {"direction": "output", "bits": [4]},
                    },
                    "cells": {
                        "clk_ibuf": {"type": "IBUF", "connections": {"I": [2], "O": [10]}},
                        "hdmi_obuf": {"type": "OBUF", "connections": {"I": [20], "O": [3]}},
                        "uart_obuf": {"type": "OBUF", "connections": {"I": [30], "O": [4]}},
                        "soc.cpu.mul0": {
                            "type": "MULT18X18",
                            "connections": {"A": [30], "DOUT": [31]},
                        },
                        "soc.cpu.mul1": {
                            "type": "MULT18X18",
                            "connections": {"A": [31], "DOUT": [32]},
                        },
                        "soc.cpu.rs1_q_SPX9_DO": {
                            "type": "SPX9",
                            "connections": {"DI": [31], "DO": [32]},
                        },
                        "soc.plic.planes[0].mx.m": {
                            "type": "MULT18X18",
                            "connections": {"A": [20], "DOUT": [21]},
                        },
                        "soc.plic.planes[0].my.m": {
                            "type": "MULT18X18",
                            "connections": {"A": [21], "DOUT": [22]},
                        },
                        "soc.texel0_SP_DO": {
                            "type": "SP",
                            "connections": {"DI": [21], "DO": [22]},
                        },
                        "soc.video.palette.0.0": {
                            "type": "SPX9",
                            "connections": {"DI": [20], "DO": [22]},
                        },
                        "soc.cpu.lut0": {
                            "type": "LUT4",
                            "connections": {"I0": [31], "F": [30]},
                        },
                        "soc.cpu.dff0": {
                            "type": "DFFR",
                            "connections": {"D": [32], "Q": [30]},
                        },
                    },
                }
            }
        }

    def test_macro_legality_and_hpwl_improvement(self) -> None:
        nl = self._synthetic_netlist()
        anchors = {"clk_27m": (0, 6), "hdmi_p[0]": (29, 54), "uart_tx": (49, 0)}
        res = placer.place_netlist(nl, anchors, mode="macros")

        self.assertEqual(res.dsp_count, 4)
        self.assertEqual(res.bsram_count, 3)
        self.assertEqual(res.logic_count, 0)
        self.assertLessEqual(res.macro_hpwl_final, res.macro_hpwl_initial)

        valid_dsps = {s.name for s in gw2a18c.dsp_sites()}
        valid_bsrams = {s.name for s in gw2a18c.bsram_sites()}
        used = set()
        cells = nl["modules"]["top"]["cells"]
        for cname, bel in res.bel_map.items():
            self.assertNotIn(bel, used)
            used.add(bel)
            if cells[cname]["type"] == "MULT18X18":
                self.assertIn(bel, valid_dsps)
                self.assertNotIn("BEL", cells[cname].get("attributes", {}))
            else:
                self.assertIn(bel, valid_bsrams)
                self.assertEqual(cells[cname]["attributes"]["BEL"], bel)

        # CPU DSPs should cluster closer to uart_tx (top-right, Y=18) than HDMI (bottom, Y=36).
        cpu_y = res.coords["soc.cpu.mul0"][1]
        gpu_y = res.coords["soc.plic.planes[0].mx.m"][1]
        self.assertLessEqual(cpu_y, gpu_y)

    def test_all_mode_places_standalone_logic(self) -> None:
        nl = copy.deepcopy(self._synthetic_netlist())
        anchors = {"clk_27m": (0, 6), "hdmi_p[0]": (29, 54), "uart_tx": (49, 0)}
        res = placer.place_netlist(nl, anchors, mode="all")
        self.assertEqual(res.logic_count, 2)
        self.assertIn("soc.cpu.lut0", res.bel_map)
        self.assertIn("soc.cpu.dff0", res.bel_map)
        self.assertIn("/LUT", res.bel_map["soc.cpu.lut0"])
        self.assertIn("/DFF", res.bel_map["soc.cpu.dff0"])

    def test_all_mode_keeps_slices_legal(self) -> None:
        """A flip-flop sits with the LUT that feeds it, or alone in its slice,
        and the two flip-flops of a pair share clock, enable and reset."""
        cells = {
            "clk_ibuf": {"type": "IBUF", "connections": {"I": [2], "O": [10]}},
            "out_obuf": {"type": "OBUF", "connections": {"I": [3], "O": [4]}},
        }
        bit = 100
        for i in range(40):
            f, q = bit, bit + 1
            bit += 2
            cells[f"l{i}"] = {"type": "LUT2", "connections": {"I0": [q], "I1": [3], "F": [f]}}
            # Every third flip-flop is fed from elsewhere; resets alternate.
            d = f if i % 3 else 3
            cells[f"d{i}"] = {
                "type": "DFFRE",
                "connections": {"D": [d], "CLK": [10], "CE": [50 + i % 2], "RESET": [60 + i % 4 // 2], "Q": [q]},
            }
        nl = {"modules": {"top": {"ports": {"clk": {"direction": "input", "bits": [2]}}, "cells": cells}}}
        # A LUT feeding a flip-flop that cannot be pinned (it sits on a carry
        # chain's net) is left alone: nextpnr crashes on such a LUT pinned by itself.
        cells["carry"] = {"type": "ALU", "connections": {"I0": [901], "SUM": [902]}}
        cells["lone_lut"] = {"type": "LUT2", "connections": {"I0": [3], "I1": [3], "F": [900]}}
        cells["chain_dff"] = {
            "type": "DFFRE",
            "connections": {"D": [900], "CLK": [10], "CE": [50], "RESET": [60], "Q": [901]},
        }
        res = placer.place_netlist(nl, {"clk": (0, 6)}, mode="all")
        self.assertEqual(res.logic_count, 80)
        self.assertNotIn("lone_lut", res.bel_map)
        self.assertNotIn("chain_dff", res.bel_map)
        self.assertEqual(len(set(res.bel_map.values())), len(res.bel_map))

        at = {bel: c for c, bel in res.bel_map.items()}
        pairs = {}
        for c, bel in res.bel_map.items():
            tile, sub = bel.split("/")
            if not sub.startswith("DFF"):
                continue
            i = int(sub[3:])
            conns = cells[c]["connections"]
            lut = at.get(f"{tile}/LUT{i}")
            if lut is not None:
                self.assertEqual(cells[lut]["connections"]["F"], conns["D"], msg=f"{c} shares a slice with {lut}")
            key = (conns["CLK"], conns["CE"], conns["RESET"])
            self.assertEqual(pairs.setdefault((tile, i // 2), key), key, msg=f"{c} at {bel}")


if __name__ == "__main__":
    unittest.main()
