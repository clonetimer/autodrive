"""Risk checks use measured observations only. Tick period is 100 ms."""

import unittest

from planner_j23 import RiskPlanner, ShortPlanner


def planner(cls=RiskPlanner, source=1, goal=None):
    return cls.from_map(
        {
            "source": source,
            "n": 3,
            "origin": [0, 0, 0],
            "zones": [],
            "geometry": [[0, 2500, 0]],
            "finish": 2200,
            "goal_lane": goal,
            "goal_s": 420 if goal is not None else None,
        }
    )


def frame(p, tick, traffic, source=1):
    s = tick * 0.8
    return p.frame(
        tick, s, -3.5 * source, 0, 8, [[s + dx, off, v, 0] for dx, off, v in traffic]
    )


class RiskChecks(unittest.TestCase):
    def test_dual_flanking_vehicles_reduce_acceleration_before_heading_changes(self):
        for cls in (RiskPlanner, ShortPlanner):
            for side in (0, -7):
                near = (10, side, 7)
                far = (31, -7 - side, 9)
                p, control = planner(cls), planner(cls)
                for tick in range(20, 26):
                    q = frame(p, tick, [near, far])
                    baseline = frame(control, tick, [near])
                self.assertLess(q[2], baseline[2])
                self.assertGreaterEqual(q[2], 0)
                self.assertFalse(p.events)

    def test_emergency_remains_immediate(self):
        p = planner()
        for tick in range(20, 25):
            frame(p, tick, [(10, 0, 7), (30, -7, 8)])
        q = frame(p, 25, [(10, 0, 7), (30, -7, 8), (7, -3.5, 0)])
        self.assertLessEqual(q[2], -0.60)

    def test_no_false_second_lane_jump_when_centering(self):
        p = planner(source=0)
        frame(p, 20, [(6, -3.767, 6.3)], 0)
        q = frame(p, 21, [(6, -3.705, 6.3)], 0)
        self.assertAlmostEqual(p.tracks[0][1], -3.705)
        self.assertAlmostEqual(p.tracks[0][3], 0.62)
        self.assertGreater(q[2], -0.6)
        # A real continuation toward the observer must still be detected.
        frame(p, 22, [(6, -3.43, 6.3)], 0)
        q = frame(p, 23, [(6, -3.08, 6.3)], 0)
        self.assertLessEqual(q[2], -0.6)

    def test_required_merge_waits_for_rear_then_accepts_clear_lane(self):
        p = planner(source=0, goal=1)
        for i in range(20, 36):
            frame(p, i, [(-12, -3.5, 8)], 0)
        self.assertFalse(p.events)
        for i in range(36, 40):
            frame(p, i, [], 0)
        self.assertTrue(p.guided)
        self.assertEqual(p.events[0][:4], [39, "start", 0, 1])

    def test_hazard_during_change_can_still_abort(self):
        p = planner(source=0, goal=1)
        for i in range(20, 24):
            frame(p, i, [], 0)
        frame(p, 24, [(-7, -3.5, 12)], 0)
        self.assertEqual([e[1] for e in p.events], ["start", "abort"])

    def test_no_vote_for_an_open_lane_contested_from_far_side(self):
        p = planner(source=0)
        for i in range(20, 40):
            frame(p, i, [(24, 0, 7), (8, -7, 7), (22, -7, 7)], 0)
        self.assertFalse(p.events)
        for i in range(40, 61):
            frame(p, i, [(24, 0, 7)], 0)
        self.assertEqual(p.target, 1)
