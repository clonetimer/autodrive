import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from transition import command


class TransitionTests(unittest.TestCase):
    def test_cross_zero_without_discontinuity(self):
        p = command(0.08, 0.005, 4.5, 6, 3.8, -7)
        self.assertAlmostEqual(p, -0.025)
        self.assertAlmostEqual(command(p, -0.08, 4.5, 5.8, 2.9, -7), -0.13)

    def test_preserve_harder_braking(self):
        for p in [-0.6, -0.45, -0.4]:
            self.assertEqual(command(0.05, p, 4.5, 6, 3.8, -7), p)

    def test_non_target_motion(self):
        for gap, speed, acc in [(0, 2, -4), (5, 5, -4), (6, 3, -1), (30, 1, -7)]:
            self.assertEqual(command(0.1, 0.05, 4.5, gap, speed, acc), 0.05)

    def test_correction_is_bounded_and_one_sided(self):
        for old in (-0.8, -0.45, -0.36, 0, 0.06, 0.4, 0.7):
            for current in (-0.75, -0.2, 0, 0.7):
                p = command(old, current, 5, 4, 2, -6)
                self.assertLessEqual(p, current)
                self.assertGreaterEqual(p, min(current, max(-0.45, old - 0.105)))
