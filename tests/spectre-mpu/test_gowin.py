"""Fast synthesis recipe and timing report checks. No FPGA tools required."""
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools/spectre-mpu"))
import gowin_map
import gowin_timing


class GowinChecks(unittest.TestCase):
    def test_priority_cuts(self):
        with tempfile.TemporaryDirectory() as folder:
            script = Path(folder) / 'mapping.abc'
            for bound, cuts in [('auto', '16'), ('5', '3'), ('5', '65'), ('5', '4; quit')]:
                with self.assertRaises(ValueError):
                    gowin_map.synthesis(bound, cuts, folder)
            self.assertFalse(script.exists())
            for cuts in ('4', '16', '64'):
                recipe = gowin_map.synthesis('5', cuts, folder)
                self.assertIn('abc9 -maxlut 5 -script mapping.abc;', recipe)
                self.assertIn(f'&if -W 500 -C {cuts} -v;', script.read_text())
            self.assertEqual(gowin_map.synthesis('5', 'auto', folder), gowin_map.synthesis('5'))

    def test_mapping(self):
        normal = 'synth_gowin -nodsp -top top'
        self.assertEqual(gowin_map.synthesis('auto'), normal)
        for n in ('5', '6', '7'):
            recipe = gowin_map.synthesis(n)
            self.assertTrue(recipe.startswith(normal + ' -run :map_luts;'))
            self.assertIn(f'abc9 -maxlut {n} -W 500;', recipe)
            self.assertTrue(recipe.endswith(normal + ' -run map_cells:'))
        for bad in ('', '4', 'eight', '6; clean'):
            with self.assertRaises(ValueError):
                gowin_map.synthesis(bad)

    @patch.object(gowin_timing.subprocess, 'run')
    def test_router_selection(self, run):
        run.return_value.returncode = 1
        run.return_value.stdout = 'no tool invoked'
        with tempfile.TemporaryDirectory() as folder:
            for n in (0, 1, 2):
                _, freq, _ = gowin_timing.place(folder, 72, 3, n)
                self.assertIsNone(freq)
                script = (Path(folder) / 'place3/run.tcl').read_text()
                self.assertIn('set_option -place_option 3', script)
                if n:
                    self.assertIn(f'set_option -route_option {n}\nrun pnr', script)
                else:
                    self.assertNotIn('-route_option', script)

    def test_image_groups(self):
        with tempfile.TemporaryDirectory() as folder:
            rows = []
            for i, bits in enumerate([b'0110', b'0110', b'0111', b'', None]):
                report = Path(folder) / f'{i}.tr'
                if bits is not None:
                    report.with_suffix('.fs').write_bytes(f'//time {i}\n'.encode() + bits)
                rows.append((i, 72, report))
            self.assertEqual(gowin_timing.image_groups(rows), ([[0, 1], [2]], [3, 4]))

    def test_endpoint_counts(self):
        with tempfile.TemporaryDirectory() as folder:
            report = Path(folder) / 'top.tr'
            text = ('2.4 Total Negative Slack Summary\n'
                    ' core setup -14.558 79\n core hold 0.000 0\n'
                    ' pixel setup 0.000 0\n pixel hold 0.000 0\n')
            report.write_text(text + '3. Timing Details\n core setup 0.000 0\n')
            self.assertEqual(gowin_timing.timing_checks(report), (79, 0, 0, 0))
            report.write_text(text.split('pixel hold')[0])
            self.assertEqual(gowin_timing.timing_checks(report), (79, 0, 0, None))
            report.write_text('no timing information')
            self.assertEqual(gowin_timing.timing_checks(report), (None,) * 4)

    @patch.object(gowin_timing, 'primitive_ports', return_value={})
    def test_parameter_import(self, _):
        with tempfile.TemporaryDirectory() as folder:
            net = Path(folder) / 'top.vg'
            net.write_text("  GND g (\n    .G(gnd_wire)\n  );\n"
                           "  defparam a.INIT = 2'b01;\n"
                           "  defparam b.INIT = 8'h02;\n"
                           "  defparam c.INIT = 16'haabb;\n"
                           "  defparam ram.WRITE_MODE = 1;\n"
                           "  defparam pll.FBDIV_SEL = 32'sd8;\n")
            gowin_timing.adapt(str(net))
            result = net.read_text()
            for expected in ("a.INIT = 2'h1;", "b.INIT = 8'h02;", "c.INIT = 16'haabb;",
                             "ram.WRITE_MODE = 2'b01;", "pll.FBDIV_SEL = 8;"):
                self.assertIn(expected, result)


if __name__ == '__main__':
    unittest.main()
