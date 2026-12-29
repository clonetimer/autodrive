"""Regression tests for transient preview release and final brake retention."""

import unittest

from planner_l23 import PredictivePlanner
from stop_m23 import ApproachMixin
from test_planner_j23 import planner


class Planner(ApproachMixin, PredictivePlanner):
    pass


def approach(cls=Planner):
    p = planner(cls)
    p.tick = 10
    p.pedal = -0.36
    p.preview = 0
    p.last_speed = 2.785
    p.tracks = []
    return p


def follow(p, v, u, gap=11.6, entering=False):
    p.tracks = [(gap + 5, -3.5, u, 0, -5.9)]
    return p.control(8, v, [[], [(gap + 5, u)], []], [1], {1} if entering else set())


class StopTests(unittest.TestCase):
    def test_retrigger_does_not_interrupt_release(self):
        p = approach()
        baseline = approach(PredictivePlanner)
        for q in (p, baseline):
            follow(q, 2.330, 2.887)
            self.assertAlmostEqual(q.pedal, -0.322)
            q.tick += 1
            q.preview = 5
            follow(q, 1.922, 2.3)
        self.assertAlmostEqual(p.pedal, -0.284)
        self.assertEqual(p.preview, 0)
        self.assertAlmostEqual(baseline.pedal, -0.36)

    def test_protect_repeated_braking_when_space_or_intent_changes(self):
        for gap, entering in [(4, False), (11.6, True)]:
            p = approach()
            follow(p, 2.33, 2.887)
            p.tick += 1
            p.preview = 5
            follow(p, 1.922, 2.30, gap, entering)
            self.assertEqual(p.preview, 4)

    def test_approach_preserves_brake_without_new_acceleration(self):
        p = approach()
        p.stop_coast_until = p.tick + 15
        p.pedal = -0.05
        for v, u in ((0.8, 0.7), (0.45, 0.3), (0.21, 0.1)):
            goal, _ = follow(p, v, u, 9.6)
            self.assertEqual(goal, 0)
            self.assertLessEqual(p.pedal, -0.06)
            self.assertTrue(p.finishing)
            p.tick += 1
        self.assertLess(p.stop_coast_until, p.tick)
        follow(p, 0.17, 0, 9.5)
        self.assertTrue(p.held)
        for speed, held in ((0.8, True), (0.9, False)):
            p.tick += 1
            follow(p, 0, speed, 9.5)
            self.assertEqual(p.held, held)
            self.assertFalse(p.finishing)

    def test_never_catch_ordinary_crawl_or_active_launch(self):
        for remaining, speed in ((-1, 0.1), (10, 1.2)):
            p = approach()
            p.pedal = -0.03
            p.stop_coast_until = p.tick + remaining
            follow(p, 0.5, speed, 9.6)
            self.assertFalse(p.finishing)
            self.assertGreater(p.pedal, -0.06)

    def test_coast_when_leader_stops_as_preview_expires(self):
        p = approach()
        p.previous_pedal = -0.056
        p.pedal = -0.018
        for v, u in ((1.45, 0.15), (1.44, 0.1), (1.43, 0)):
            goal, _ = follow(p, v, u, 10.2)
            self.assertLessEqual(goal, v)
            self.assertEqual(p.pedal, 0)
            p.tick += 1
        follow(p, 1.4, 1.5, 10.1)
        self.assertGreater(p.pedal, 0)
        self.assertEqual(p.no_creep_until, -1)

    def test_emergency_keeps_precedence(self):
        p = approach()
        p.finishing = True
        p.pedal = -0.06
        _, urgent = follow(p, 0.8, 0, 0.5)
        self.assertTrue(urgent)
        self.assertLessEqual(p.pedal, -0.6)
