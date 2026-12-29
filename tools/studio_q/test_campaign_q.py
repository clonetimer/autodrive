"""Q benchmark separation and P reproducibility."""

from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from tools.studio_q import campaign as c
from tools.studio_q.probes import samples


class CampaignTest(unittest.TestCase):
    def test_no_reuse_and_balanced_delay(self):
        old = c.fixed()
        self.assertEqual(set(c.reference()), set().union(*old.values()))
        self.assertEqual(len(c.reference()), 150)
        fresh = c.draw("unit")
        self.assertEqual(fresh, c.draw("unit"))
        self.assertNotEqual(fresh, c.draw("unit2"))
        self.assertEqual([len(rows) for rows in fresh.values()], [12, 16, 8, 18])
        for group, rows in fresh.items():
            self.assertEqual(sum(p["lagged"] for p in rows.values()), len(rows) // 2)
            self.assertFalse(set(rows) & set(c.reference()))
        self.assertTrue(all(p["stops"] for p in fresh["stops"].values()))

    def test_only_the_continuation_changes(self):
        batch = c.draw("unit")["approaches"]
        for key, scene in batch.items():
            base = batch[key.split("-")[0] + "-enter"]
            self.assertEqual(base["arcs"], scene["arcs"])
            self.assertEqual(base["lagged"], scene["lagged"])
            for i, car in enumerate(base["traffic"]):
                other = scene["traffic"][i]
                if i != 1:
                    self.assertEqual(car, other)
                else:
                    self.assertEqual(car["moves"][0], other["moves"][0])
                    self.assertEqual({**car, "moves": []}, {**other, "moves": []})

    def test_both_arms_use_the_studio_path(self):
        tasks = c.jobs(Path("test"), c.draw("dev"), "verify", True)
        self.assertEqual(len(set(map(c.file, tasks))), 108)
        for a, b in zip(tasks[::2], tasks[1::2], strict=True):
            self.assertEqual(a[1:5], b[1:5])
            self.assertEqual((a[-1], b[-1]), ("Q", "P"))
        for name, classes in c.ARMS.items():
            for idx, cls in enumerate(classes):
                self.assertIs(c.p.simulation.planner_class(not idx, name), cls)
        self.assertIs(c.p.simulation.planner_class(True), c.p.CorridorPlanner)
        with self.assertRaises(ValueError):
            c.p.simulation.planner_class(False, "unknown")
        before = c.audit.drive
        with (
            patch.object(c.audit, "job", side_effect=ValueError),
            self.assertRaises(ValueError),
        ):
            c.job(tasks[0])
        self.assertIs(c.audit.drive, before)

    def test_no_seal_without_verified_fixed_results(self):
        with tempfile.TemporaryDirectory() as root:
            directory = Path(root)
            with self.assertRaises(FileNotFoundError):
                c.execute("seal", directory, 1)
            self.assertFalse((directory / "manifest.json").exists())

    def test_isolated_probes(self):
        trials = list(samples())
        self.assertEqual(len(trials), 15)
        self.assertEqual(len({k for k, _, _ in trials}), 15)
        self.assertEqual(sum(k.endswith("stop") for k, _, _ in trials), 2)
        self.assertTrue(all(p["family"] == "contest" for _, _, p in trials))
