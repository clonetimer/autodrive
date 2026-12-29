import tempfile
import unittest
from pathlib import Path
from contract import write, Blocked
import drive_api


class DriveContract(unittest.TestCase):
    def test_allowlist(self):
        trial = dict(scene="mixed", km=0, seed=2026)
        self.assertEqual(drive_api.validate(trial), trial)
        for invalid in (
            dict(seed=True),
            dict(km=False),
            dict(seed=1000000),
            dict(scene=".."),
            dict(km=30),
            dict(extra=1),
        ):
            with self.assertRaises(Blocked):
                drive_api.validate({**trial, **invalid})

    def test_incremental_read(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            write(folder / "request.json", dict(scene="contest", km=5, seed=2026))
            write(folder / "receipt.json", dict(kind="drive", status="running"))
            self.assertEqual(drive_api.snapshot(folder, -1)["frames"], [])
            write(folder / "road.json", dict(length=5000))
            for j in (0, 1):
                write(
                    folder / f"part-{j}.json",
                    [dict(i=i) for i in range(j * 20, j * 20 + 20)],
                )
            self.assertEqual(
                [r["i"] for r in drive_api.snapshot(folder, 18)["frames"]],
                list(range(19, 40)),
            )
            self.assertFalse(drive_api.snapshot(folder, 39)["frames"])
            write(folder / "receipt.json", dict(kind="compare", status="running"))
            with self.assertRaises(Blocked):
                drive_api.snapshot(folder, -1)


class PlannerVersion(unittest.TestCase):
    def test_optional_planner_only(self):
        request = dict(scene="panic", km=0, seed=123)
        for planner in ("P", "Q", "R"):
            qualified = dict(request, planner=planner)
            self.assertEqual(drive_api.validate(qualified), qualified)
        for value in (None, "R2.3-Q", "QQ", "q", True, {}, ["P"]):
            with self.assertRaises(Blocked):
                drive_api.validate(dict(request, planner=value))

    def test_prevent_cross_version_success(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            request = dict(scene="mixed", km=0, seed=123, planner="Q")
            marker = dict(
                request=request,
                version="R2.3-P",
                metrics=dict(ok=True, frames=5, checks={"test": True}),
                chunks=1,
            )
            write(folder / "finished.json", marker)
            write(folder / "drive.json", {})
            with self.assertRaises(Blocked):
                drive_api.finish(folder, request)
            write(folder / "finished.json", dict(marker, version="R2.3-Q"))
            self.assertTrue(drive_api.finish(folder, request)["ok"])
