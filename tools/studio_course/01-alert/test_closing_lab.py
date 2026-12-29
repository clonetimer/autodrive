"""在本目录运行 python -B -m unittest -v test_closing_lab。"""

import json
import math
import tempfile
import unittest
from pathlib import Path

from closing_lab import closing_time, nearest_front, read_frames, study


def sample(cars, i=0, d=0, v=10):
    return {"i": i, "d": d, "v": v, "cars": cars, "events": []}


class HintTest(unittest.TestCase):
    def test_no_car_behind_or_adjacent(self):
        self.assertIsNone(nearest_front(sample([])))
        self.assertIsNone(nearest_front(sample([[-3, 0, 9], [0, 0, 3], [7, -3.5, 1]])))

    def test_lateral_boundary_and_actual_ego_position(self):
        # 横向带随自车移动，边界距离 2.2 m 恰好排除。
        self.assertIsNone(nearest_front(sample([[20, 2.2, 7]])))
        self.assertEqual(nearest_front(sample([[10, 0, 3], [15, -3, 6]], d=-3.5)), (15, 6, 2))

    def test_nearest_precedes_slowest(self):
        self.assertEqual(closing_time(sample([[23, 0, 0], [15, 0, 6]])), (2.5, 2, 10, 4))

    def test_equal_speed_or_pulling_away(self):
        for front_speed in (10, 11):
            self.assertEqual(closing_time(sample([[10, 0, front_speed]]))[0], math.inf)

    def test_no_estimated_gap(self):
        for ds in (4.8, 5.0):
            self.assertEqual(closing_time(sample([[ds, 0, 11]]))[0], 0)

    def test_exact_threshold_first_frame_and_count(self):
        frames = [sample([[15, 0, 6]], i=i) for i in (0, 1)]
        self.assertEqual(study(frames, 2.49), (None, 0))
        self.assertEqual(study(frames, 2.5), ((0, 2.5, 1, 10, 4), 2))

    def test_invalid_threshold(self):
        for seconds in (0, -1, math.inf, math.nan, True):
            with self.assertRaises(ValueError):
                study([], seconds)


class InputTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "复合 交互.json"
        self.data = {"version": "R2.3-P", "metrics": {"frames": 1}, "frames": [sample([[15, 0, 6]])]}

    def load(self):
        self.path.write_text(json.dumps(self.data), encoding="utf-8-sig")
        return read_frames(self.path)

    def test_accept_full_record_and_utf8_bom(self):
        self.assertEqual(self.load(), self.data["frames"])

    def test_reject_inconsistent_length(self):
        self.data["metrics"]["frames"] = 2
        with self.assertRaises(ValueError):
            self.load()

    def test_reject_missing_or_corrupt_frame_data(self):
        for field, value in (("i", 1), ("v", True), ("d", math.nan), ("cars", [[1, 2]]),
                             ("cars", [[20, 0, -1]]), ("events", "主动制动")):
            with self.subTest(field=field, value=value):
                self.data["frames"][0] = dict(sample([]), **{field: value})
                with self.assertRaises(ValueError):
                    self.load()


if __name__ == "__main__":
    unittest.main()
