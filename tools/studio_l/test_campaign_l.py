"""Audit selection, paired reference and reporting invariants."""

import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from tools.studio_l import campaign as c
from tools.studio_l import paired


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
        self.assertEqual(len(a["roads"]), 8)
        self.assertEqual(len(a["cutins"]), 12)

    def test_paired_inputs_and_reference_isolation(self):
        root = Path(".")
        inputs = c.draw("unit-pairs")
        records = c.tasks(root, inputs, "run")
        ref = c.tasks(root, inputs, "run", True)
        self.assertEqual(len(ref), 8)
        self.assertEqual([t[1:5] for t in records[:8]], [t[1:5] for t in ref])

        def inspect(_):
            return c.simulation.CooperativePlanner, c.simulation.flow_k23

        current = inspect(None)
        with patch.object(c.audit, "job", side_effect=inspect):
            self.assertEqual(
                c.worker(ref[0]), (c.CooperativePlanner, c.simulation.flow_k23)
            )
            self.assertEqual(c.worker(records[0]), current)
        self.assertNotEqual(current, (c.CooperativePlanner, c.simulation.flow_k23))

    def test_coverage_failure_included_in_denominator(self):
        prior = paired.read(c.DOCS.parent / "R23J/supplement-j.json")
        total = paired.aggregate([paired.compact(m) for m in prior.values()])
        self.assertEqual(total["finished"], 4)
        self.assertEqual(total["routes"], 4)
        self.assertEqual(total["passed"], 3)
        self.assertAlmostEqual(total["time_s"], 3505.4)
