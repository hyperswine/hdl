import contextlib
import io
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'tools/spectre-spu'))
import bench
import gowin_timing


class PortTools(unittest.TestCase):
    def test_requested_placement(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            report = root / 'place2' / 'top.tr'
            report.parent.mkdir()
            report.write_text('core setup 0.0 0\ncore hold 0.0 0\n')
            report.with_suffix('.fs').write_bytes(b'current')
            output = root / 'spu.fs'
            for reused in (False, True):
                if reused:
                    stale = root / 'place1/top.fs'
                    stale.parent.mkdir()
                    stale.write_bytes(b'old')
                gowin_timing.publish_image([(2, 55, report)], output, 54, False)
                self.assertEqual(output.read_bytes(), b'current')
            with self.assertRaises(ValueError):
                gowin_timing.publish_image([(2, 53, report)], output, 54, False)

    def run_rows(self, names, last=None):
        want = dict.fromkeys(['mix', 'memory', 'atomics'], 'ff')
        link = Mock()
        link.read.side_effect = [b'SCENE ROM\n'] + [f'{n} ff 20 10\n'.encode() for n in names] + [b'DONE\n']
        with patch.object(bench.termios, 'tcflush'), contextlib.redirect_stdout(io.StringIO()):
            return bench.run(link, b'code', 54, want, last)

    def test_kernel_coverage(self):
        self.assertTrue(self.run_rows(['mix', 'memory', 'atomics']))
        self.assertTrue(self.run_rows(['mix', 'memory'], 'memory'))
        for names in ([], ['mix'], ['mix', 'atomics'], ['mix', 'mix'], ['mix', 'memory', 'atomics', 'atomics']):
            with self.subTest(names=names), self.assertRaises(ValueError):
                self.run_rows(names)
        with self.assertRaises(ValueError):
            self.run_rows(['memory'], 'memory')


if __name__ == '__main__':
    unittest.main()
