import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from tools.studio_o.bursts import count


class BurstTest(unittest.TestCase):
    def test_braking_window_and_grouping(self):
        rows = [
            [0, v, -0.1] + [0] * 11 + ["brake"]
            for v in [10, 10, 9.8, 9.8, 9.8, 9.7, 9.6, 9.5]
        ]
        s = count(rows)
        self.assertEqual((s["over_5"], s["runs"], s["longest"]), (3, 2, 2))
        self.assertEqual(
            s["direction"], {"rising_acceleration": 1, "falling_acceleration": 2}
        )
        for row in rows:
            row[2] = 0
        self.assertEqual(count(rows)["runs"], 0)
