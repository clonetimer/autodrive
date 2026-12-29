"""The comfort report must separate exposure, event counts and location."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from tools.studio_p.quality import archived, interactions, total


class Quality(unittest.TestCase):
    def test_distinguish_front_and_rear(self):
        def row(third, ds, into, flag=None):
            return {"third": third, "ds": ds, "into_ego": into, "brake_frame": flag}

        summary = interactions(
            [
                row(0, 14, True, 6),
                row(2, -22, True),
                row(2, 20, True),
                row(2, 9, True, 88),
                row(2, 5, False),
            ]
        )
        self.assertEqual(
            summary,
            {
                "final_moves": 4,
                "final_ahead": 3,
                "final_forward_entries": 2,
                "final_near_braking": 1,
            },
        )

    def test_match_published_baselines_without_double_counting(self):
        rows = archived()
        self.assertEqual(len(rows), 50)
        totals = total(list(rows.values()))
        self.assertEqual(totals["bursts"], 402 + 132)
        self.assertEqual(totals["high_frames"], 867 + 279)
        self.assertAlmostEqual(totals["km"], 395.15, places=2)
        self.assertEqual(rows["98008"]["final_moves"], 3)
        self.assertEqual(rows["98008"]["final_ahead"], 0)
        self.assertEqual(rows["100003"]["bursts"], 56)
        self.assertAlmostEqual(rows["100003"]["bursts_per_km"], 5.79, places=2)
