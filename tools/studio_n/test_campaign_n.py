"""Audit selection, paired reference and reporting invariants."""

import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from tools.studio_n import campaign as c
from tools.studio_n import paired


class DesignTests(unittest.TestCase):
    def test_replay_and_isolation(self):
        a = c.draw("unit-A")
        b = c.draw("unit-B")
        self.assertEqual(a, c.draw("unit-A"))
        for group in a:
            self.assertTrue(a[group].keys().isdisjoint(c.history()[group]))
            self.assertTrue(all(p != b[group][k] for k, p in a[group].items()))
            self.assertEqual(
                sum(p["lagged"] for p in a[group].values()), len(a[group]) // 2
            )
        self.assertEqual(len(a["roads"]), 12)
        self.assertEqual(len(a["cutins"]), 16)

    def test_paired_inputs_and_reference_isolation(self):
        root = Path(".")
        inputs = c.draw("unit-pairs")
        records = c.tasks(root, inputs, "run")
        ref = c.tasks(root, inputs, "run", True)
        self.assertEqual(len(ref), 12)
        self.assertEqual([t[1:5] for t in records[:12]], [t[1:5] for t in ref])

        def inspect(_):
            return c.simulation.CooperativePlanner, c.simulation.flow_k23

        current = inspect(None)
        with patch.object(c.audit, "job", side_effect=inspect):
            self.assertEqual(
                c.worker(ref[0]), (c.HorizonPlanner, c.simulation.flow_k23)
            )
            self.assertEqual(c.worker(records[0]), current)
        self.assertNotEqual(current, (c.HorizonPlanner, c.simulation.flow_k23))

    def test_previous_roads_retained_and_disclosed(self):
        fixed = c.regression()
        self.assertEqual((len(fixed["roads"]), len(fixed["cutins"])), (26, 24))
        for group, params in fixed.items():
            self.assertTrue(params.items() <= c.history()[group].items())
        self.assertEqual(set(c.audit.read(c.BASELINE)), set(fixed["roads"]))

    def test_coverage_failure_included_in_denominator(self):
        prior = paired.read(c.DOCS.parent / "R23J/supplement-j.json")
        total = paired.aggregate([paired.compact(m) for m in prior.values()])
        self.assertEqual(total["finished"], 4)
        self.assertEqual(total["routes"], 4)
        self.assertEqual(total["passed"], 3)
        self.assertAlmostEqual(total["time_s"], 3505.4)


class SensitivityTests(unittest.TestCase):
    def test_retries_and_successive_forward_moves(self):
        from tools.studio_n.exposure import delays

        events = [
            (0, "complete", 0, 1),
            (123, "start", 1, 0),
            (133, "abort", 1, 0),
            (150, "start", 1, 0),
            (190, "complete", 1, 0),
            (210, "start", 0, 1),
            (250, "complete", 0, 1),
            (271, "start", 1, 2),
        ]
        self.assertEqual(delays(events), [123, 150, 20])

    def test_cut_points_go_into_next_bin_and_distance_is_pooled(self):
        from tools.studio_n.exposure import totals

        route = {"km": 1, "brake_samples": 6, "over_5": 3, "abs_integral": 2.5}
        a = route | {"return_delay_ticks": [149, 150, 240, 300, 599, 600]}
        b = route | {"km": 3, "return_delay_ticks": []}
        result = totals([a, b])
        self.assertEqual(result["return_bins"], [1, 1, 1, 2, 1])
        self.assertEqual(result["over_5_per_km"], 1.5)
        self.assertEqual(result["abs_integral_per_km"], 1.25)


class TrafficReviewTests(unittest.TestCase):
    def test_count_crossing_in_its_own_third_ignore_teleports(self):
        from tools.studio_n.traffic_review import crossings

        def row(s, offsets):
            return [s, *([0] * 8), list(zip((-60, -61, 20), offsets, strict=True))]

        rows = [row(199, [-1.6, -1.5, 0]), row(200, [-1.8, -1.8, -3.5])]
        record = crossings(rows, 300, 2)
        self.assertEqual(record["within_range"], 1)
        self.assertEqual(record["outside_range"], 1)
        self.assertEqual(record["actors"], 2)
        self.assertIsNone(crossings(rows, 300, 1)["nearest_m"])
