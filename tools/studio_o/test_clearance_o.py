"""Rear diagnostics use synthetic measured positions only."""

import gzip
import json
import sys
import unittest
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from tools.studio_o import clearance as c


def row(*actors):
    traffic = [(ds, off, speed, ds, 0, 0) for ds, off, speed in actors]
    return [100, 8, 0, 0, 0, 0, 0, 0, 0, traffic, 0, 0, 0, 0, "follow"]


class RearTests(unittest.TestCase):
    def test_different_extrema_and_one_count_per_frame(self):
        metrics = c.measure(
            [
                row((-6, 0, 7), (9, 0, 6)),
                row((-10, 0, 10), (-11, 0, 12)),
                row((-11, 0, 10)),
            ]
        )
        self.assertEqual(metrics["ttc_s"], 2)
        self.assertEqual(metrics["rear_gap_m"], 1)
        self.assertEqual(metrics["rear_gap_event"]["closing_mps"], -1)
        self.assertIsNone(metrics["rear_gap_event"]["ttc_s"])
        self.assertEqual(metrics["rear_ttc_s"], 1.5)
        self.assertEqual(metrics["rear_ttc_event"]["frame"], 1)
        self.assertEqual(metrics["rear_ttc_event"]["actor"], 1)
        self.assertEqual(metrics["ttc_under_3_frames"], 1)
        totals = c.totals({"1": metrics, "2": c.measure([row()])})
        self.assertEqual(totals["affected"], ["1"])
        self.assertEqual(totals["ttc_under_3_routes"], 1)
        self.assertEqual(totals["ttc_under_3_frames"], 1)
        self.assertEqual(totals["frames"], 4)

    def test_strict_thresholds_and_missing_values(self):
        result = c.measure([row((0, 0, 20), (-5, 2.2, 20), (-6, 0, 8.5))])
        self.assertEqual(result["rear_gap_m"], 1)
        self.assertIsNone(result["rear_ttc_s"])
        self.assertEqual(result["ttc_under_3_frames"], 0)
        self.assertIsNone(c.totals({"1": c.measure([row()])})["rear_gap_m"])
        overlap = c.measure([row((-4, 0, 9))])
        self.assertEqual(overlap["rear_gap_m"], -1)
        self.assertEqual(overlap["rear_ttc_s"], 0)

    def test_archived_arms_and_baseline(self):
        with TemporaryDirectory() as tmp:
            self.check_archives(Path(tmp))

    def check_archives(self, root):
        def archive(folder, seed, speed):
            folder.mkdir(parents=True, exist_ok=True)
            data = {"seed": seed, "rows": [row((-9, 0, speed))]}
            raw = gzip.compress(json.dumps(data).encode(), mtime=0)
            (folder / f"{seed}.json.gz").write_bytes(raw)
            records = {
                str(seed): {
                    "frames": 1,
                    "gap_m": 4,
                    "rear_gap_m": 4,
                    "ttc_s": None,
                    "trace_sha256": sha256(raw).hexdigest(),
                }
            }
            (folder / "summary.json").write_text(json.dumps(records))
            return records

        n, o = root / "round_n23", root / "round_o23"
        reg = {"inputs": {"roads": {"1": {}}}, "results": archive(n, 1, 10)}
        path = root / "baseline.json"
        baseline = c.report(root, 1, "baseline")
        path.write_text(json.dumps(baseline))
        (n / "1.json.gz").unlink()
        archive(o, 1, 10)
        (o / "regression.json").write_text(json.dumps(reg))
        archive(o, 2, 10)
        archive(o / "reference", 2, 6)
        archive(o / "matched", 2, 9)
        (o / "manifest.json").write_text('{"inputs":{"roads":{"2":{}}}}')
        result = c.report(root, 1)
        self.assertEqual(result, c.report(root, 1, baseline=path))
        self.assertEqual(result["blind"]["totals"]["o"]["affected"], ["2"])
        self.assertIsNone(result["blind"]["totals"]["n"]["rear_ttc_s"])
        self.assertEqual(result["blind"]["totals"]["matched"]["rear_ttc_s"], 4)

        reg["results"] = archive(o, 1, 7)
        (o / "regression.json").write_text(json.dumps(reg))
        with self.assertRaises(FileNotFoundError):
            c.report(root, 1, "known")
        change = c.report(root, 1, "known", path)["known"]["pairs"]["1"]
        self.assertEqual(change["n"]["rear_ttc_s"], 2)
        self.assertIsNone(change["o"]["rear_ttc_s"])
        baseline["known"]["pairs"]["1"]["n"]["rear_gap_m"] = 9
        path.write_text(json.dumps(baseline))
        with self.assertRaisesRegex(ValueError, "rear_gap_m"):
            c.report(root, 1, "known", path)
        (o / "1.json.gz").write_bytes(b"damaged")
        with self.assertRaisesRegex(ValueError, "SHA-256"):
            c.inspect((o / "1.json.gz", "1", reg["results"]["1"]))
