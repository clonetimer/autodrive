"""Stateful navigation regressions in measured road coordinates."""

import unittest

from planner_i23 import CorridorPlanner


def make(goal=2, deadline=900):
    return CorridorPlanner.from_map(
        {
            "source": 0,
            "n": 3,
            "origin": [0, 0, 0],
            "zones": [],
            "geometry": [[0, 2500, 0]],
            "finish": 2200,
            "goal_lane": goal,
            "goal_s": deadline,
        }
    )


class Navigation(unittest.TestCase):
    def test_second_lane_closure_advances_preparation(self):
        clear, busy = make(), make()
        clear.frame(20, 15, 0, 0, 8, [])
        busy.frame(20, 15, 0, 0, 8, [[15, -7, 8, 0]])
        self.assertFalse(clear.committed)
        self.assertTrue(busy.committed)
        self.assertEqual(busy.neighbour, 1)
        for i in range(21, 24):
            busy.frame(i, 15 + (i - 20) * 0.8, 0, 0, 8, [])
        self.assertTrue(busy.guided)
        self.assertEqual(busy.target, 1)
        self.assertEqual(busy.deadline, 900)

    def test_busy_first_lane_stays_blocked(self):
        p = make(deadline=700)
        for i in range(20, 40):
            p.frame(i, i * 0.8, 0, 0, 8, [[i * 0.8, -3.5, 8, 0]])
        self.assertTrue(p.committed)
        self.assertFalse(p.events)

    def test_missed_exit_does_not_retry_or_disable_braking(self):
        p = make(goal=1, deadline=100)
        for i in range(20, 80):
            q = p.frame(i, 65 + i * 0.8, 0, 0, 8, [])
        self.assertTrue(p.missed)
        self.assertIsNone(p.nav_cap)
        self.assertFalse(p.events)
        q = p.frame(80, 129, 0, 0, 8, [[137, 0, 0, 0]])
        self.assertLess(q[2], 0)
        self.assertFalse(p.events)
        self.assertEqual(p.deadline, 100)

    def test_state_does_not_leak(self):
        p = make(deadline=50)
        p.frame(10, 20, 0, 0, 8, [])
        self.assertTrue(p.missed)
        self.assertFalse(make().missed)


if __name__ == "__main__":
    unittest.main()
