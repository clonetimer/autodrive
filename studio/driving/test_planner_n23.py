"""Regression checks for repeated optional moves, competition and safety."""

import unittest

from planner_n23 import StablePlanner, return_margin, shared_opening
from test_planner_j23 import frame, planner


class ReturnTests(unittest.TestCase):
    def test_cost_fades_and_a_large_gain_can_justify_an_early_return(self):
        lane = [(20, 8.0)]
        self.assertLess(return_margin(lane, [], 10, 10, 8, 6), 0)
        self.assertGreater(return_margin(lane, [], 10, 10, 8, 22), 0)
        self.assertGreater(return_margin([(16, 4)], [], 10, 10, 4, 7), 0)
        self.assertLess(return_margin(lane, [], 10, 7, 8, 22), 0)

    def test_downstream_queue_can_erase_an_opening(self):
        lane = [(18, 7)]
        self.assertGreater(return_margin(lane, [], 10, 10, 7, 22), 0)
        self.assertLess(return_margin(lane, [(35, 11), (61, 2)], 10, 10, 7, 22), 0)

    def test_contest_is_mirrored_and_needs_a_blocked_driver(self):
        traffic = [[(14, 7), (31, 6.5)], [(34, 10)], [(18, 7.6)]]
        self.assertTrue(shared_opening(2, 1, 7.4, traffic))
        self.assertTrue(shared_opening(0, 1, 7.4, traffic[::-1]))
        self.assertFalse(shared_opening(1, 0, 7.4, traffic))
        traffic[0].pop()
        self.assertFalse(shared_opening(2, 1, 7.4, traffic))

    def test_navigation_beats_optional_cost(self):
        p = planner(StablePlanner, goal=0)
        p.departed = 0
        p.settled_at = 0
        for tick in range(30, 47):
            frame(p, tick, [(20, -3.5, 8)])
        self.assertEqual(p.target, 0)
        self.assertTrue(p.guided)

    def test_detour_cost_only_for_further_moves_away_from_navigation(self):
        for goal, expected in ((0, True), (2, False), (None, False)):
            with self.subTest(goal=goal):
                p = planner(StablePlanner, goal=goal)
                p.departed = 0
                p.settled_at = 20
                frame(p, 43, [(20, -3.5, 7.8), (10, 0, 7.8)])
                self.assertEqual("detour" in p.wait_reasons, expected)

    def test_abort_remains_immediate(self):
        p = planner(StablePlanner)
        for tick in range(50, 110):
            frame(p, tick, [(22, -3.5, 6.5), (5, -7, 8)])
            if p.target == 0:
                break
        self.assertEqual(p.target, 0)
        frame(p, tick + 1, [(22, -3.5, 6.5), (-7, 0, 13), (5, -7, 8)])
        self.assertEqual(p.events[-1][1], "abort")
        self.assertTrue(p.recover)

    def test_repeated_changes_increase_cost_but_do_not_lock_out_a_return(self):
        args = ([(20, 8)], [], 10, 10, 8)
        self.assertGreater(return_margin(*args, 18), 0)
        self.assertLess(return_margin(*args, 18, repeated=True), 0)
        self.assertGreater(return_margin(*args, 22, repeated=True), 0)
        self.assertEqual(return_margin(*args, 24), return_margin(*args, 24, True))


def queue(p, tick, speed, gap=10):
    p.frame(tick, 200, -3.5, 0, 0, [[205 + gap, -3.5, speed, 0]])


class QueueTests(unittest.TestCase):
    def setUp(self):
        self.p = planner(StablePlanner)
        for tick in range(7):
            queue(self.p, tick, 0)
        self.assertTrue(self.p.standstill)
        self.assertAlmostEqual(self.p.pedal, -0.06)

    def test_unconfirmed_motion_reapplies_hold_without_throttle(self):
        p = self.p
        queue(p, 7, 0.23)
        self.assertTrue(p.unloading and p.standstill)
        self.assertAlmostEqual(p.pedal, -0.022)
        queue(p, 8, 0)
        self.assertTrue(p.standstill)
        self.assertFalse(p.unloading)
        self.assertAlmostEqual(p.pedal, -0.06)

    def test_positive_pedal_only_after_confirmed_launch(self):
        p = self.p
        queue(p, 7, 0.55)
        self.assertTrue(p.standstill)
        self.assertLess(p.pedal, 0)
        queue(p, 8, 0.65)
        self.assertFalse(p.standstill)
        self.assertGreater(p.pedal, 0)
        self.assertAlmostEqual(p.pedal, 0.016)

    def test_do_not_unload_at_small_gap_or_after_hard_braking(self):
        p = self.p
        queue(p, 7, 0.23, 8)
        self.assertFalse(p.unloading)
        self.assertLessEqual(p.pedal, -0.06)
        p.hard_until = 10
        queue(p, 8, 0.23)
        self.assertFalse(p.unloading)
        self.assertLessEqual(p.pedal, -0.06)

    def test_creeping_leader_cannot_release_hold(self):
        p = self.p
        for i, speed in enumerate((0.21, 0.29, 0.18, 0.2, 0.34, 0.28, 0.0), 7):
            queue(p, i, speed)
            self.assertTrue(p.standstill and p.held)
            self.assertLess(p.pedal, 0)
        self.assertAlmostEqual(p.pedal, -0.06)
