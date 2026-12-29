"""Navigation must remain subject to the forward and lateral safety layers."""

import unittest
from unittest.mock import patch

from planner_n23 import StablePlanner
from planner_o23 import IntegratedPlanner, closing_follower, pinched_entry
from test_planner_j23 import planner


class RearTests(unittest.TestCase):
    def setUp(self):
        p = self.p = planner(IntegratedPlanner, source=0, goal=2)
        p.tick = 45
        p.neighbour = 1
        p.pedal = -0.07
        p.deadline = 1100
        p.tracks = [(-18, 0, 9.5, 0, 0.6), (-33, -3.5, 10, 0, 0.6)]
        p.switches = []
        self.cars = [[(40, 9), (-18, 9.5)], [(-33, 10)], []]

    def request(self, ready=False, v=7):
        with (
            patch.object(StablePlanner, "gap_plan", return_value=(2.6, ready)),
            patch.object(self.p, "preview_limit", return_value=9),
        ):
            return self.p.gap_plan(100, v, self.cars, 1)

    def test_rear_motion_without_front_or_behind(self):
        self.assertFalse(closing_follower(7, [(4, 4, 0)]))
        self.assertFalse(closing_follower(7, [(-24, 7, 0)]))
        self.assertTrue(closing_follower(7, [(-24, 10, 0)]))

    def test_easing_a_navigation_cap_never_opens_a_slot(self):
        cap, ready = self.request()
        self.assertFalse(ready)
        self.assertTrue(self.p.protect_rear)
        self.assertGreater(cap, 2.6)
        self.assertLessEqual(cap, 7)
        with (
            patch.object(StablePlanner, "gap_plan", return_value=(2.6, False)),
            patch.object(self.p, "preview_limit", return_value=4.1),
        ):
            self.assertEqual(self.p.gap_plan(100, 7, self.cars, 1), (4.1, False))

    def test_existing_constraints_take_precedence(self):
        for field, value in [
            ("deadline", 200),
            ("target", 1),
            ("recover", True),
            ("switches", [(1, 4, 4, 0)]),
            ("preview", 4),
            ("sweep_until", 55),
            ("held", True),
            ("neighbour", None),
        ]:
            with self.subTest(field=field), patch.object(self.p, field, value):
                self.assertEqual(self.request(), (2.6, False))
        self.cars[0] = [(13, 7)]
        self.assertEqual(self.request(), (2.6, False))
        self.cars[0] = [(40, 5)]
        self.assertEqual(self.request(), (2.6, False))

    def test_hold_before_entry_not_during_change(self):
        self.cars[0] = [(17, 6.6)]
        self.assertEqual(self.request(True), (2.6, False))
        self.assertTrue(self.p.hold_entry)
        self.p.target = 1
        self.assertEqual(self.request(True), (2.6, True))
        self.assertFalse(self.p.hold_entry)

    def test_recovery_protects_retry_across_an_intermediate_hop(self):
        self.p.events = [[35, "recovered", 0, 0, 0]]
        self.assertEqual(self.request(), (2.6, False))
        self.p.events += [[85, "start", 0, 1, 0], [135, "complete", 0, 1, 0]]
        self.p.tick = 334
        self.assertEqual(self.request(), (2.6, False))
        self.p.tick += 1
        self.assertGreater(self.request()[0], 2.6)

    def test_recovery_does_not_open_a_pinched_entry(self):
        self.p.events = [[35, "recovered", 0, 0, 0]]
        self.cars[0] = [(17, 6.6)]
        self.assertEqual(self.request(True), (2.6, False))
        self.assertTrue(self.p.hold_entry)

    def test_pressure_needs_both_sides(self):
        self.assertFalse(pinched_entry(7, 12, 6.6, -0.1, [(-34, 7.1, 1)]))
        self.assertFalse(pinched_entry(7, 12, 6.6, 0, [(-34, 10, 1)]))
        self.assertFalse(pinched_entry(7, 25, 6.6, -0.1, [(-34, 10, 1)]))
        self.assertTrue(pinched_entry(7, 12, 6.6, -0.1, [(-34, 10, 1)]))
