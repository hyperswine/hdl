"""Check that a failed or partial board report cannot pass qualification."""
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools/spectre-mpu"))
import diag


@patch.object(diag, 'page_signature', return_value=1)
@patch.object(diag, 'compact_sum', return_value=2)
@patch.object(diag, 'fabric_sum', return_value=3)
class DiagnosticChecks(unittest.TestCase):
    def test_sequence(self, *_):
        scan = 'scan 1 0 0'
        lines = ['DIAG 1', 'fabric 3', 'compact 2'] + [
            name + ' 0 0 0 0' for name in ('cached', 'cached', 'direct', 'page', 'page')
        ] + [scan, 'shared 0 0 0 0', 'shared 0 0 0 0', scan, 'tile 0 0 0', scan,
             'soak 0 1 0 0', 'DONE']
        self.assertTrue(all(ok for _, ok, _ in diag.judge(lines, 1)))
        for bad in (lines[2:], lines[:3] + lines[2:], [''] + lines, ['DONE']):
            self.assertIn(('sequence', False), [(s, ok) for s, ok, _ in diag.judge(bad, 1)])

    def test_partial(self, *_):
        link = Mock(buf=bytearray(b'compact'))
        link.read.side_effect = [b'SCENE ROM\n', b'DIAG 1\n', b'fabric 3\n', TimeoutError()]
        with patch.object(diag.termios, 'tcflush'):
            results = diag.judge(diag.run(link, b'code'))
        self.assertIn(('uart', False, "PARTIAL b'compact'"), results)
        self.assertEqual(results[-1][:2], ('finish', False))


if __name__ == '__main__':
    unittest.main()
