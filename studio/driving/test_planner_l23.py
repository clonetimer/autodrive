"""Deterministic predictions and hard vetoes for the L planning path."""

import unittest

from joint_l23 import choose
from planner_g23 import Intent
from planner_l23 import PredictivePlanner, closing_risk
from test_planner_j23 import frame, planner


class ProjectionTests(unittest.TestCase):
    def test_action_before_instantaneous_threshold(self):
        # The current separation passes, but the continuing change would not.
        self.assertGreater(29, 8 + 4 * 1.3 + 6 * 1.4)
        self.assertTrue(closing_risk(-29, 6.75, 1.4, 5.45))
        self.assertFalse(closing_risk(-29, 6.75, -1, 5.45))
        self.assertFalse(closing_risk(-29, 4, 2, 5.45))
        self.assertFalse(closing_risk(18, 9, 1.4, 5.45))

    def test_lateral_intent_competes_for_same_lane_only(self):
        p = planner(PredictivePlanner)
        p.tracks = [(-14, -3.5, 6, 0, 0)]
        p.intents = [Intent(1, 2, 0.27, -0.24, 0, 9)]
        cars = [[], [(-14, 6)], []]
        self.assertTrue(p.contested(2, 6, cars, 0))
        self.assertFalse(p.contested(0, 6, cars, 0))
        p.intents = [Intent(1, 2, 0.18, -0.02, 0, 9)]
        self.assertFalse(p.contested(2, 6, cars, 0))

    def test_feasibility_depends_on_both_corridors(self):
        self.assertEqual(choose(8, 10, [], []).cap, 10)
        self.assertIsNone(choose(8, 10, [(8, 0, 0)], []))
        self.assertIsNone(choose(8, 10, [(-10, 12, 0)], []))
        self.assertIsNone(choose(8, 10, [], [(-16, 12, 1)]))
        self.assertEqual(choose(8, 10, [], [(26, 6, -1)]).cap, 8)
        self.assertLess(
            choose(8, 10, [(18, 5, -1)], []).utility, choose(8, 10, [], []).utility
        )
        self.assertLessEqual(choose(8, 7.2, [], []).cap, 7.2)

    def test_acceleration_feedforward_cannot_turn_braking_into_throttle(self):
        p = planner(PredictivePlanner)
        p.assistance = 1
        self.assertEqual(p.acceleration(6, 8), -2.7)
        self.assertEqual(p.acceleration(8, 8), 0)
        self.assertLessEqual(p.acceleration(9, 8), 1.7)
        self.assertLessEqual(frame(p, 30, [(7, -3.5, 0)])[2], -0.60)

    def test_sudden_intrusion_still_aborts(self):
        p = planner(PredictivePlanner)
        for tick in range(20, 60):
            frame(p, tick, [(24, -3.5, 5), (10, -7, 8)])
            if p.target != p.lane:
                break
        self.assertEqual(p.target, 0)
        frame(p, tick + 1, [(24, -3.5, 5), (-9, 0, 12)])
        self.assertTrue(p.recover)
        self.assertEqual(p.events[-1][1], "abort")
