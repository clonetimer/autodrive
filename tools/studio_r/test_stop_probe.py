import unittest
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from stop_probe import tighten


class StopProbeTests(unittest.TestCase):
    def test_never_adds_throttle_or_relaxes_brake(self):
        for prev in (-0.2, 0.02, 0.4):
            for applied in (-0.6, -0.1, 0, 0.1, 0.4):
                next_p = tighten(prev, applied, 4, 2, 6, 2, -5)
                self.assertLessEqual(next_p, applied)
                if applied <= 0 or prev <= 0:
                    self.assertEqual(next_p, applied)
                else:
                    self.assertGreaterEqual(next_p, 0)
                    self.assertGreaterEqual(next_p, min(prev - 0.105, applied))

    def test_rapid_close_front_braking_only(self):
        self.assertAlmostEqual(tighten(0.31, 0.23, 4.56, 1.78, 7.45, 2.57, -7), 0.205)
        for gap, lead, acc in [(0, 2, -5), (16, 2, -5), (7, 5, -5), (7, 2, -2)]:
            self.assertEqual(tighten(0.31, 0.23, 4.56, 1.78, gap, lead, acc), 0.23)
