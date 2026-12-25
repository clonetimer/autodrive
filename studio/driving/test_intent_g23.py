"""Synthetic observation tests. No stored route, simulator, or scenario seed."""

import unittest

from planner_f231 import QueuePlanner
from planner_g23 import IntentPlanner


def controller(curved=False):
    return IntentPlanner.from_map(
        {
            "source": 1,
            "n": 3,
            "origin": [0, 0, 0],
            "zones": [],
            "geometry": [[0.0, 500.0, 0.01 if curved else 0]],
        }
    )


class IntentTests(unittest.TestCase):
    def test_persistent_signal_and_identity_reset(self):
        c = controller()
        values = []
        for i in range(4):
            c.observe_road(i, -3.5, 0, 10, [[15 + 0.8 * i, -0.04 * i, 8, -0.06]])
            self.assertEqual(c.intents[0].destination, 1)
            values.append(c.intents[0].evidence)
        self.assertGreater(values[-1], values[0])
        c.observe_road(4, -3.5, 0, 10, [[70, 0, 8, -0.06]])
        self.assertEqual(c.intents[0].evidence, values[0])
        c.observe_road(5, -3.5, 0, 10, [])
        self.assertFalse(c.intents)

    def test_curved_lane_heading_is_not_an_intrusion(self):
        c = controller(True)
        for i in range(10):
            x, y, h, _ = c.road.pose(i * 0.9, -3.5)
            a, b, yaw, _ = c.road.pose(16 + i * 0.8, 0)
            c.frame(i, x, y, h, 9, [[a, b, 8, yaw]])
            self.assertAlmostEqual(c.intents[0].lateral, 0)
            self.assertEqual(c.intents[0].evidence, 0)
            self.assertEqual(c.prebrake, 0)

    def test_two_sided_exposure_changes_prebraking(self):
        quiet = controller()
        active = controller()
        for c, heading in [(quiet, 0.0), (active, 0.06)]:
            c.frame(0, 0, -3.5, 0, 10, [[11, 0, 8, 0], [30, -7, 8, heading]])
        self.assertEqual(quiet.prebrake, 0)
        self.assertGreater(active.prebrake, 0)
        self.assertLess(active.pedal, quiet.pedal)

    def test_emergency_has_priority(self):
        c = controller()
        c.frame(0, 0, -3.5, 0, 10, [[11, 0, 8, 0], [30, -7, 8, 0.06], [8, -3.5, 1, 0]])
        self.assertGreater(c.prebrake, 0)
        self.assertTrue(c.audit[-1][-2] & 8)
        self.assertLessEqual(c.pedal, -0.60)

    def test_incoming_rear_track_protects_next_lane(self):
        c = controller()
        c.frame(0, 0, -3.5, 0, 9, [])
        *_, cars = c.observe_road(0, -3.5, 0, 9, [[-14, -3.5, 11, 0.07]])
        *_, rear, block, _ = c.assess(9, -3.5, 0, cars, c.predict(9))
        self.assertIn(0, rear)
        self.assertIn(0, block)
        self.assertEqual(c.prebrake, 0)

    def test_parallel_legacy_caller_is_preserved(self):
        first = QueuePlanner(1, [0, -3.5, -7])
        other = IntentPlanner(1, [0, -3.5, -7])
        for i in range(8):
            args = (i, i * 0.8, -3.5, 0, 8, [[], [(16, 7)], []])
            self.assertEqual(first.step(*args), other.step(*args))


if __name__ == "__main__":
    unittest.main()
