import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from ramp import stopping_distance, tighten


class RampTests(unittest.TestCase):
    def test_brake_already_at_limit(self):
        self.assertAlmostEqual(stopping_distance(4, -0.45), 16 / 5.4)
        self.assertEqual(stopping_distance(0, 0), 0)

    def test_more_initial_throttle_consumes_distance(self):
        paths = [stopping_distance(4, p) for p in [-0.45, -0.1, 0, 0.2, 0.5]]
        self.assertTrue(all(a < b for a, b in zip(paths, paths[1:])))

    def test_only_remove_residual_throttle(self):
        self.assertAlmostEqual(tighten(0.19, 0.11, 4.5, 3, 6.7, 4.4, -7), 0.085)
        self.assertEqual(tighten(0.19, -0.3, 4.5, 3, 6.7, 4.4, -7), -0.3)
        self.assertEqual(tighten(0.19, 0.11, 4.5, 3, 18, 4.4, -7), 0.11)
        self.assertEqual(tighten(0.19, 0.11, 4.5, 3, 6.7, 4.4, -2), 0.11)
