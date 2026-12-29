"""The disclosed-only trial must never change the Studio selection."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from tools.studio_p.weak_intent import WeakIntentTrial, c


def straight(cls):
    return cls.from_map(
        {
            "source": 1,
            "n": 3,
            "origin": [0, 0, 0],
            "geometry": [[0, 500, 0]],
            "zones": [],
            "finish": 400,
        }
    )


def frame(p, tick, yaw, *, emergency=False):
    near = [11 + tick * 0.8, 0, 8, 0]
    far = [30 + tick * 0.8, -7, 8, yaw]
    cars = [near, far] + ([[8 + tick, -3.5, 1, 0]] if emergency else [])
    return p.frame(tick, tick, -3.5, 0, 10, cars)


class TrialTests(unittest.TestCase):
    def test_isolation(self):
        self.assertIs(c.simulation.CooperativePlanner, c.CorridorPlanner)
        self.assertNotIn(WeakIntentTrial, c.CorridorPlanner.mro())

    def test_first_weak_cue_only(self):
        p = straight(WeakIntentTrial)
        ref = straight(c.CorridorPlanner)
        frame(p, 0, 0.03)
        frame(ref, 0, 0.03)
        self.assertLess(p.prebrake, ref.prebrake)
        self.assertEqual(p.eased, 1)
        frame(p, 1, 0.03)
        frame(ref, 1, 0.03)
        self.assertEqual(p.eased, 1)
        self.assertEqual(p.prebrake, ref.prebrake)

    def test_strong_intent_and_emergency(self):
        for yaw, emergency in [(0.06, False), (0.06, True), (0.03, True)]:
            p = straight(WeakIntentTrial)
            ref = straight(c.CorridorPlanner)
            pedal = frame(p, 0, yaw, emergency=emergency)[2]
            self.assertEqual(pedal, frame(ref, 0, yaw, emergency=emergency)[2])
            if emergency:
                self.assertLessEqual(pedal, -0.60)
