"""Isolation, frozen historical inputs and controls for R2.3-P."""

import sys
import unittest
from collections import Counter
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from tools.studio_p import campaign as c


class Cohorts(unittest.TestCase):
    def test_retain_previous_failure_and_study(self):
        fixed = c.regression()
        self.assertEqual((len(fixed["roads"]), len(fixed["cutins"])), (50, 72))
        self.assertFalse(
            c.audit.read(c.DOC / "cutins.json")["101007"]["checks"]["settled"]
        )
        for name in ("regression.json", "manifest.json"):
            for group, items in c.audit.read(c.DOC / name)["inputs"].items():
                self.assertTrue(items.items() <= fixed[group].items())
        study = c.audit.read(c.DOC / "terminal-manifest.json")["inputs"]
        self.assertTrue(study.items() <= fixed["cutins"].items())

    def test_no_overlap_and_balanced_sensing(self):
        draw = c.draw("unit-only")
        self.assertEqual(draw, c.draw("unit-only"))
        other = c.draw("different")
        for group, size in (("roads", 12), ("cutins", 16)):
            self.assertEqual(len(draw[group]), size)
            self.assertTrue(c.regression()[group].keys().isdisjoint(draw[group]))
            self.assertTrue(all(p != other[group][k] for k, p in draw[group].items()))
            self.assertEqual(sum(p["lagged"] for p in draw[group].values()), size // 2)
        cells = Counter(
            (p["family"], p["lagged"], p["expected_m"] >= 7500)
            for p in draw["roads"].values()
        )
        self.assertEqual(len(cells), 12)

    def test_both_controls_fix_traffic_and_restore_studio_on_error(self):
        def policy(job):
            return job[2], (
                c.simulation.CooperativePlanner,
                c.simulation.ShortPlanner,
                c.simulation.flow_k23,
            )

        batch = c.jobs(Path("test"), c.draw("unit-control"), "verify", True)
        self.assertEqual(len(batch), 56)
        with patch.object(c.audit, "job", side_effect=policy):
            for a, b in zip(batch[::2], batch[1::2], strict=True):
                self.assertEqual(a[1:5], b[1:5])
                self.assertEqual(
                    c.worker(b),
                    (c.old.IntegratedPlanner, c.old.LegacyShort, c.old.flow_o23),
                )
                self.assertEqual(
                    c.worker(a), (c.CorridorPlanner, c.ShortPlanner, c.old.flow_o23)
                )
        with (
            patch.object(c.audit, "job", side_effect=ValueError),
            self.assertRaises(ValueError),
        ):
            c.worker(batch[1])
        self.assertIs(c.simulation.ShortPlanner, c.ShortPlanner)
        self.assertIs(c.simulation.CooperativePlanner, c.CorridorPlanner)
