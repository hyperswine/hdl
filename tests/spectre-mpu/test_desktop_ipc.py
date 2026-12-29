"""Regression checks for the desktop counter windows and fixed-work estimates."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'tools/spectre-mpu'))
import desktop_ipc as ipc


class DesktopCounters(unittest.TestCase):
    def setUp(self):
        events = 'fetch=10 data=30 wclk=20 split=1'
        self.capture = [
            'trial live=1 geometry=3', 'rows first', 'rows last', 'rows first',
            'rows last', 'rows first', 'headers 148,108,573 164,93,573',
            'headers 148,108,573 164,93,617', 'headers 164,93,617 328,144,573',
            'headers 164,93,617 148,108,573',
            'st where all clocks=900 instr=240 ' + events,
            'st row=1 pid=1 role=3 clocks=240 instr=100', 'st where row=1 ' + events,
            'hud presented misses=0',
            'st where all clocks=200 instr=90 ' + events,
            'st row=2 pid=1 role=1 clocks=150 instr=70', 'st where row=2 ' + events,
            'hud presented misses=0',
        ]

    def test_weighted_windows(self):
        count, whole, interactive, main = ipc.collect(self.capture)
        self.assertEqual(count, 2)
        self.assertIn('0.3000 IPC', ipc.summary(whole))
        self.assertEqual(interactive['instr'], 90)
        self.assertEqual(main['instr'], 70)
        self.assertIn('20 clocks', ipc.budget(interactive))
        self.assertIn('50.0% of fetch', ipc.budget(interactive))
        self.assertIn('0 clocks', ipc.budget(dict(instr=60, clocks=100, fetch=0, data=0)))

    def test_incomplete_or_failed_capture(self):
        for lines in (self.capture[:-1], self.capture[1:], self.capture + ['qhost: timeout'],
                      self.capture[:-1] + ['hud presented misses=1'],
                      self.capture[:-2] + self.capture[-1:]):
            with self.assertRaises(ValueError):
                ipc.collect(lines)
