"""Isolate frozen inputs and verify both controls restore the ordinary Studio path."""

import sys
import unittest
from collections import Counter
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from tools.studio_o import campaign as c
from planner_p23 import CorridorPlanner, ShortPlanner


class DesignTests(unittest.TestCase):
    def test_disclosed_routes_remain_fixed(self):
        fixed = c.regression()
        self.assertEqual([len(fixed[g]) for g in ("roads", "cutins")], [38, 40])
        self.assertIn("98008", fixed["roads"])
        self.assertEqual(set(fixed["roads"]), set(c.audit.read(c.BASELINE)))
        for group in fixed:
            self.assertTrue(fixed[group].items() <= c.history()[group].items())

    def test_replay_and_balance(self):
        draw = c.draw("test-A")
        self.assertEqual(draw, c.draw("test-A"))
        other = c.draw("test-B")
        for group, count in [("roads", 12), ("cutins", 16)]:
            self.assertEqual(len(draw[group]), count)
            self.assertFalse(draw[group].keys() & c.history()[group].keys())
            self.assertTrue(all(p != other[group][k] for k, p in draw[group].items()))
            self.assertEqual(sum(p["lagged"] for p in draw[group].values()), count // 2)
        cells = Counter(
            (p["family"], p["lagged"], p["expected_m"] >= 7500)
            for p in draw["roads"].values()
        )
        self.assertEqual(len(cells), 12)

    def test_frozen_campaign_arms(self):
        inputs = c.draw("test-arms")

        def state(*args):
            return c.simulation.CooperativePlanner, c.simulation.flow_k23

        observed = state()
        self.assertEqual(observed, (CorridorPlanner, c.flow_o23))
        expected = [
            (c.IntegratedPlanner, c.flow_o23),
            (c.StablePlanner, c.flow_k23),
            (c.StablePlanner, c.flow_o23),
        ]
        jobs = [
            c.tasks(Path("."), inputs, "run", arm)
            for arm in ("candidate", "reference", "matched")
        ]
        self.assertEqual([len(j) for j in jobs], [28, 12, 12])
        with patch.object(c.audit, "job", side_effect=state):
            for triple in zip(*(j[:12] for j in jobs), strict=True):
                self.assertEqual([j[1:5] for j in triple], [triple[0][1:5]] * 3)
                self.assertEqual([c.worker(j) for j in triple], expected)
                self.assertEqual(state(), observed)

    def test_failed_reference_cleanup(self):
        job = c.tasks(Path("."), c.draw("unit-error"), "verify", "reference")[0]
        with (
            patch.object(c.audit, "job", side_effect=ValueError("unavailable")),
            self.assertRaises(ValueError),
        ):
            c.worker(job)
        self.assertIs(c.simulation.CooperativePlanner, CorridorPlanner)
        self.assertIs(c.simulation.ShortPlanner, ShortPlanner)
        self.assertIs(c.simulation.flow_k23, c.flow_o23)
