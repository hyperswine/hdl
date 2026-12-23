#!/usr/bin/env python3
"""End-to-end tests for the Phase 3 standalone GW2A-18C P&R pipeline."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "tools" / "pnr"))

from pnr import gw2a18c, packer, pnr as pnr_cli  # noqa: E402
from pnr.rrg import ensure_apycula_importable  # noqa: E402


class TestStandalonePnR(unittest.TestCase):
    def test_parse_cst_full_handles_ports_and_attrs(self) -> None:
        cst = ROOT / "boards" / "tangnano20k" / "spectre-mpu" / "pins.cst"
        if not cst.exists():
            self.skipTest("spectre-mpu pins.cst not found")
        locs, attrs = gw2a18c.parse_cst_full(cst)
        self.assertIn("clk_27m", locs)
        self.assertEqual(locs["clk_27m"], (0, 6, "A"))
        self.assertEqual(attrs["clk_27m"].get("IO_TYPE"), "LVCMOS33")
        self.assertIn("hdmi_p[0]", locs)
        self.assertEqual(attrs["hdmi_p[0]"].get("IO_TYPE"), "LVDS25")

    def test_standalone_blinky_end_to_end_and_pack(self) -> None:
        jpath = ROOT / "build" / "blinky_rtlil_tn20k.json"
        cpath = ROOT / "build" / "blinky_rtlil_tn20k.cst"
        if not (jpath.exists() and cpath.exists()):
            self.skipTest("blinky_rtlil_tn20k build artifacts not present")
        ensure_apycula_importable()
        with tempfile.TemporaryDirectory(prefix="test_pnr_blinky_") as td:
            out_json = Path(td) / "routed.json"
            out_fs = Path(td) / "blinky.fs"
            rc, info = pnr_cli.run_standalone(jpath, cpath, out_json, engine="auto")
            self.assertEqual(rc, 0)
            self.assertEqual(info["route_stats"].overflow, 0)
            self.assertEqual(info["route_stats"].failed_sinks, 0)
            self.assertGreater(info["route_stats"].total_pips, 100)
            pnr_cli.run_gowin_pack(out_json, out_fs)
            self.assertTrue(out_fs.is_file())
            self.assertGreater(out_fs.stat().st_size, 100_000)

    def test_standalone_uart_hello_alu_mux_dff_and_pack(self) -> None:
        jpath = ROOT / "build" / "rtlil_uart_hello.json"
        cpath = ROOT / "build" / "rtlil_uart_hello.cst"
        if not (jpath.exists() and cpath.exists()):
            self.skipTest("rtlil_uart_hello build artifacts not present")
        ensure_apycula_importable()
        with tempfile.TemporaryDirectory(prefix="test_pnr_uart_") as td:
            out_json = Path(td) / "routed.json"
            out_fs = Path(td) / "uart.fs"
            rc, info = pnr_cli.run_standalone(jpath, cpath, out_json, engine="auto")
            self.assertEqual(rc, 0)
            self.assertEqual(info["route_stats"].overflow, 0)
            self.assertEqual(info["route_stats"].failed_sinks, 0)
            self.assertGreater(info["pack_stats"].alu_chains, 0)
            self.assertGreater(info["pack_stats"].mux_count, 0)
            pnr_cli.run_gowin_pack(out_json, out_fs)
            self.assertTrue(out_fs.is_file())
            self.assertGreater(out_fs.stat().st_size, 100_000)

    def test_standalone_pack_and_place_spectre_mpu_qos(self) -> None:
        jpath = ROOT / "build" / "spectre-mpu" / "qos" / "mapped.json"
        cpath = ROOT / "boards" / "tangnano20k" / "spectre-mpu" / "pins.cst"
        if not (jpath.exists() and cpath.exists()):
            self.skipTest("spectre-mpu/qos mapped.json not present")
        with jpath.open() as f:
            nl = json.load(f)
        placed, stats = packer.pack_and_place(nl, cpath)
        self.assertEqual(stats.dsp_count, 13)
        self.assertEqual(stats.bsram_count, 39)
        self.assertEqual(stats.pll_count, 2)
        self.assertEqual(stats.clkdiv_count, 1)
        self.assertEqual(stats.oser_count, 3)
        self.assertGreater(stats.alu_chains, 50)
        self.assertEqual(stats.mux_count, 1431)
        self.assertLess(stats.macro_hpwl_final, stats.macro_hpwl_initial)
        # Verify every cell has a NEXTPNR_BEL attribute
        top = placed["modules"]["top"]
        for cname, cdata in top["cells"].items():
            self.assertIn("NEXTPNR_BEL", cdata.get("attributes", {}), msg=f"Unplaced cell {cname}")


if __name__ == "__main__":
    unittest.main()
