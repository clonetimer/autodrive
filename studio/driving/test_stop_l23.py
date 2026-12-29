"""Tests for the measured queue stop and normal override priorities."""

import unittest
from copy import copy

from planner_k23 import CooperativePlanner
from stop_l23 import StoppingMixin
from test_planner_j23 import frame, planner


class StopPlanner(StoppingMixin, CooperativePlanner):
    pass


def approach():
    p = planner(StopPlanner)
    p.tick = 30
    p.preview = 5
    p.preview_rate = 0.105
    p.pedal = -0.36
    p.switches = []
    p.prebrake = 0
    p.tracks = [(14, -3.5, 3, 0, -4)]
    return p


def control(p, v=3, x=14, u=3, enter=None):
    return p.control(8, v, [[], [(x, u)], []], [1], enter or set())


class StopTests(unittest.TestCase):
    def test_predict_remaining_braking_before_releasing(self):
        p = approach()
        p.last_speed = 3.35
        control(p)
        self.assertGreater(p.preview, 0)
        self.assertAlmostEqual(p.pedal, -0.36)
        self.assertFalse(p.release_preview(3))
        self.assertTrue(p.release_preview(1.5))

    def test_release_slew_and_no_reacceleration_into_queue(self):
        p = approach()
        control(p)
        self.assertEqual(p.preview, 0)
        self.assertAlmostEqual(p.pedal, -0.36 + 0.038)
        p.tick += 10
        p.pedal = 0
        control(p, 1.2, 14, 0.1)
        self.assertEqual(p.pedal, 0)
        control(p, 1.2, 14, 2)
        self.assertGreater(p.pedal, 0)

    def test_do_not_release_on_ambiguous_or_unsafe_approach(self):
        for case in (
            "short",
            "lateral",
            "other_lane",
            "steady",
            "enter",
            "merge",
            "recover",
            "hard",
            "switch",
        ):
            with self.subTest(case=case):
                p = approach()
                x = 11 if case == "short" else 14
                p.tracks = [
                    (
                        x,
                        0 if case == "other_lane" else -3.5,
                        3,
                        0.3 if case == "lateral" else 0,
                        0 if case == "steady" else -4,
                    )
                ]
                p.required = case == "merge"
                p.recover = case == "recover"
                if case == "hard":
                    p.hard_until = p.tick
                if case == "switch":
                    p.switches = [(1, 18, 3, 0)]
                entered = {1} if case == "enter" else set()
                baseline = copy(p)
                CooperativePlanner.control(
                    baseline, 8, 3, [[], [(x, 3)], []], [1], entered
                )
                control(p, x=x, enter=entered)
                self.assertEqual(p.preview, 4)
                self.assertEqual(p.pedal, baseline.pedal)

    def test_emergency_and_two_observation_hold(self):
        p = approach()
        control(p)
        self.assertLessEqual(frame(p, 31, [(7, -3.5, 0)])[2], -0.6)
        for tick, speed, held in ((32, 0, True), (33, 0.8, True), (34, 0.8, False)):
            q = p.frame(tick, 25, -3.5, 0, 0, [[36, -3.5, speed, 0]])
            self.assertEqual(p.held, held)
            if held:
                self.assertLessEqual(q[2], -0.06)
