"""Guard the interpretation of trace pairs independently of the planner."""

import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from tools.studio_q.compare import frame
from tools.studio_q.first_change import inspect, isolate, tasks


def sample(speed):
    cars = [[12.0, -3.5, 9.0], [-40.0, 0, 5.0]]
    return [88, speed, -0.2, 0.01, 0, 0.1, 0, 0, 1, cars, 37, 24, -0.2]


class ReviewTest(unittest.TestCase):
    def test_signed_jerk_and_missing_endpoint(self):
        rows = [sample(v) for v in (8.0, 8.0, 7.9)]
        hints = [[], [[0, 0, 0.4]], []]
        f = frame(rows, hints, 1)
        self.assertEqual(f[5], -10.0)
        self.assertEqual(f[6], [[0, 12.0, -3.5, 9.0]])
        self.assertEqual(f[7], hints[1])
        self.assertIsNone(frame(rows, hints, 0)[5])
        self.assertIsNone(frame(rows, hints, 2)[5])

    def test_equal_controls_do_not_imply_causal_change(self):
        run = dict(seed=55, params={}, route={}, rows=[sample(8.0)])
        self.assertEqual(isolate(run, run), {"frame": None, "matches": []})

    def test_different_observations_prevent_attribution(self):
        run = dict(seed=55, params={}, route={}, rows=[sample(8.0)])
        for other in [dict(rows=[sample(7.9)]), dict(seed=54), dict(rows=[])]:
            with self.subTest(other=other), self.assertRaises(AssertionError):
                isolate(run, run | other)

    def test_stale_file_is_rejected_before_decoding(self):
        with TemporaryDirectory() as td:
            path = Path(td) / "55.json.gz"
            path.write_bytes(b"changed")
            with self.assertRaises(AssertionError):
                inspect(("fixed", "55", [(path, "wrong")]))

    def test_fixed_and_blind_sources(self):
        items = {}
        for g in ("fixed", "blind", "fixed_cutins", "cutins", "stops", "approaches"):
            field = "sha256" if g in ("fixed", "blind") else "trace_sha256"
            pair = {k: {field: k} for k in ("P", "Q")}
            items[g] = dict(changed=["55"], pairs={"55": pair})
        jobs = list(tasks(Path("p"), Path("q"), items))
        self.assertEqual(len(jobs), 6)
        for g, _, [(a, p), (b, q)] in jobs:
            self.assertEqual((p, q), ("P", "Q"))
            folder = g.removeprefix("fixed_") if "fixed_" in g else g
            if folder in ("fixed", "blind"):
                folder = ""
            source = Path("p") if g.startswith("fixed") else Path("q/reference")
            self.assertEqual(a, source / folder / "55.json.gz")
            self.assertEqual(b, Path("q") / folder / "55.json.gz")
