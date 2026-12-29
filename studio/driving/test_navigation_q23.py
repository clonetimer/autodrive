"""New votes only. The old rear, closing and abort guards still apply."""

import unittest
from unittest.mock import patch

from navigation_q23 import NavigationMixin, shared_exit
from planner_p23 import CorridorPlanner


class Planner(NavigationMixin, CorridorPlanner):
    pass


class FollowerTest(unittest.TestCase):
    def test_falling_back_and_shared_opening(self):
        source = [(18, 8), (-15, 8)]
        destination = [(-29, 6.5), (31, 10)]
        self.assertTrue(shared_exit(8, source, destination))
        self.assertTrue(shared_exit(8, source[::-1], destination[::-1]))
        self.assertFalse(shared_exit(8, source, [(31, 10)]))
        self.assertFalse(shared_exit(8, source, [(-29, 8), (31, 10)]))
        self.assertFalse(shared_exit(8, source, [(-29, 6.5), (31, 8)]))
        self.assertFalse(shared_exit(8, source, [(-29, 6.5), (15, 10)]))
        self.assertFalse(shared_exit(8, [(-23, 8)], destination))
        self.assertFalse(shared_exit(8, source, [(-18, 9)] + destination))

    def test_room_to_wait_and_outside_lane(self):
        p = Planner.from_map(
            {
                "source": 0,
                "n": 3,
                "origin": [0, 0, 0],
                "zones": [],
                "geometry": [[0, 1500, 0]],
                "finish": 1500,
                "goal_lane": 2,
                "goal_s": 1200,
            }
        )
        source = [(-15, 8), (18, 8)]
        dest = [(31, 10), (-29, 6.5)]
        with patch.object(CorridorPlanner, "contested", return_value=False):
            self.assertTrue(p.contested(1, 8, [source, dest, []], 200))
            self.assertFalse(p.contested(1, 8, [source, dest, []], 920))
            p.lane = 1
            self.assertFalse(p.contested(2, 8, [[], source, dest], 200))
            p.lane = 2
            p.goal = 0
            self.assertTrue(p.contested(1, 8, [[], dest, source], 200))
            p.goal = None
            self.assertFalse(p.contested(1, 8, [[], dest, source], 200))
        with patch.object(CorridorPlanner, "contested", return_value=True):
            self.assertTrue(p.contested(1, 8, [[], [], []], 200))
