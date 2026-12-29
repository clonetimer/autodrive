"""Checks on waiting for followers during a guided change."""

import unittest
from unittest.mock import patch

from navigation_r23 import NavigationMixin, queue_follower
from planner_q23 import CorridorPlanner


class Planner(NavigationMixin, CorridorPlanner):
    pass


class NavigationTest(unittest.TestCase):
    def setUp(self):
        self.p = Planner.from_map(
            {
                "source": 2,
                "n": 3,
                "origin": [0, 0, 0],
                "zones": [],
                "geometry": [[0, 1500, 0]],
                "finish": 1500,
                "goal_lane": 0,
                "goal_s": 1200,
            }
        )
        self.p.tick = 35
        self.p.pedal = 0.52
        self.p.neighbour = 1
        self.cars = [[], [(18, 8)], [(-12, 5), (-21, 3)]]

    def test_close_follower_needs_faster_available_lane(self):
        source, destination = self.cars[2], self.cars[1]
        self.assertTrue(queue_follower(6, 0.5, source[::-1], destination))
        for speed, pedal, current, next_lane in (
            (6, 0.5, source, destination + [(-23, 5)]),
            (6, 0.5, source + [(21, 8)], destination),
            (6, 0.5, source, [(14, 8)]),
            (6, 0.5, source, [(18, 6)]),
            (6, 0.1, source, destination),
            (3, 0.5, source, destination),
            (6, 0.5, [(-12, 9)], destination),
            (6, 0.5, [(-20, 5)], destination),
            (6, 0.5, [], destination),
        ):
            self.assertFalse(queue_follower(speed, pedal, current, next_lane))

    def test_hold_releases_and_preserves_stricter_caps(self):
        p = self.p
        self.assertTrue(p.contested(1, 6, self.cars, 300))
        p.tick += 15
        p.pedal = 0
        with patch.object(CorridorPlanner, "gap_plan", return_value=(10, True)) as base:
            self.assertEqual(p.gap_plan(310, 6, self.cars, 1), (6, False))
            base.return_value = (3, False)
            self.assertEqual(p.gap_plan(310, 6, self.cars, 1), (3, False))
            base.return_value = (10, True)
            self.assertEqual(p.gap_plan(900, 6, self.cars, 1), (10, True))
            p.tick += 1
            self.assertEqual(p.gap_plan(310, 6, self.cars, 1), (10, True))

    def test_mandatory_crossings_recovery_and_original_veto(self):
        p = self.p
        with patch.object(CorridorPlanner, "contested", return_value=False) as older:
            for name, value in (
                ("target", 1),
                ("recover", True),
                ("required", True),
                ("zones", [{}]),
                ("goal", None),
                ("goal", 2),
                ("lane", 1),
            ):
                with self.subTest(name=name, value=value), patch.object(p, name, value):
                    self.assertFalse(p.contested(1, 6, self.cars, 300))
            self.assertFalse(p.contested(1, 6, self.cars, 890))
            older.return_value = True
            self.assertTrue(p.contested(1, 6, [[], [], []], 890))

    def test_record_limits_only_fresh_acceleration_on_matching_pair(self):
        p = self.p
        self.assertTrue(
            p.contested(1, 8, [[], [(32, 11), (-29, 6.5)], [(18, 8), (-15, 8)]], 300)
        )
        with patch.object(CorridorPlanner, "decide", return_value=None):

            def cap(speed, value, index=36):
                p.nav_cap = value
                p.decide(
                    index, 302, -7, 0, speed, self.cars, [], [], set(), set(), set()
                )
                return p.nav_cap

            self.assertEqual(cap(8, 10), 8)
            self.assertEqual(cap(8, 5), 5)
            p.neighbour = None
            self.assertEqual(cap(8, 10), 10)
            p.neighbour = 1
            self.assertEqual(cap(8, 10, 235), 10)
            self.assertIsNone(p._shared_slot)

    def test_start_clears_wait_without_changing_steering_or_speed(self):
        p = self.p
        p._shared_slot = (2, 1, 200)
        p._launch_hold = (2, 1, 50)
        p.target = 1
        p.nav_cap = 10
        with patch.object(CorridorPlanner, "decide", return_value=None):
            p.decide(37, 310, -7, 0, 7, self.cars, [], [], set(), set(), set())
        self.assertIsNone(p._shared_slot)
        self.assertIsNone(p._launch_hold)
        self.assertEqual((p.target, p.nav_cap), (1, 10))
