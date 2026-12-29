"""Metric regressions for J. These tests do not start a native world."""

import unittest
from unittest.mock import patch

import campaign


class QualityTests(unittest.TestCase):
    def test_brake_release_is_included(self):
        data = {"rows": [[0, 4, -0.55], [0, 3.9, 0], [0, 3.9, 0], [0, 4.2, 0]]}
        q = campaign.quality(data)
        self.assertEqual(q["hard_brake_frames"], 1)
        self.assertEqual(q["brake_frames"], 1)
        self.assertAlmostEqual(q["brake_jerk_mean"], 10.0)
        self.assertAlmostEqual(q["peak_deceleration"], 1.0)

    def test_no_braking(self):
        data = {"rows": [[0, 2, 0], [0, 2, 0], [0, 3, 0.3]]}
        q = campaign.quality(data)
        self.assertEqual(q["brake_jerk_peak"], 0)
        self.assertEqual(q["brake_frames"], 0)

    def test_clearance_and_actor_are_both_required(self):
        for gap, j, dx, expected in [
            (1.99, 1, 9, False),
            (2, 1, 9, True),
            (4, 0, 9, False),
            (4, 1, 20, False),
        ]:
            with self.subTest(gap=gap, actor=j, dx=dx):
                baseline = {
                    "ok": True,
                    "gap_m": gap,
                    "cutins": [[17, j, dx]],
                    "checks": {"gap": True},
                }
                d = {"rows": [], "metrics": baseline}
                with patch.object(
                    campaign,
                    "evaluate",
                    return_value={**baseline, "checks": baseline["checks"].copy()},
                ):
                    self.assertEqual(campaign.score(d, True)["ok"], expected)
                self.assertEqual(d["metrics"]["checks"], {"gap": True})

    def test_sealed_draw_is_stable(self):
        a = campaign.generate("unit-test-A")
        b = campaign.generate("unit-test-B")
        self.assertEqual(a, campaign.generate("unit-test-A"))
        self.assertEqual(a["roads"]["86004"], b["roads"]["86004"])
        self.assertNotEqual(a["roads"]["88000"], b["roads"]["88000"])
        self.assertNotEqual(a["cutins"]["89000"], b["cutins"]["89000"])
