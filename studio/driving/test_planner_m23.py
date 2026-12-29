"""Horizon utility is subordinate to every existing entry and abort guard."""

import unittest

from planner_m23 import HorizonPlanner, corridor_progress, rear_reserve, rival
from test_planner_j23 import frame, planner


class PreferenceTests(unittest.TestCase):
    def test_bound_by_next_queue(self):
        open_lane = [(65, 11), (-22, 8)]
        queue = open_lane + [(81, 1)]
        self.assertEqual(corridor_progress(open_lane, 10, 16), 160)
        self.assertLess(corridor_progress(queue, 10, 16), 100)
        self.assertEqual(
            corridor_progress(queue, 10, 16), corridor_progress(queue[::-1], 10, 16)
        )

    def test_do_not_depend_on_ego_accelerating_after_merging(self):
        self.assertFalse(rear_reserve([(-26, 10)], 8.8))
        self.assertTrue(rear_reserve([(-24, 9.2)], 9.0))
        self.assertFalse(rear_reserve([(-24, 9.2), (-40, 12)], 9.0))
        self.assertTrue(rear_reserve([(12, 9.2)], 9.0))

    def test_recent_deficit_alone_is_not_recurring_loss(self):
        p = planner(HorizonPlanner)
        for tick in range(260):
            frame(p, tick, [(19, -3.5, 8.7), (7, -7, 8)])
        self.assertGreaterEqual(sum(p.losses), 16)
        self.assertEqual(p.target, 1)
        self.assertFalse(p.preferred)

    def test_no_optional_vote_for_contested_pocket(self):
        shared = [[(30, 10)], [(17, 7), (-15, 7)], []]
        self.assertTrue(rival(1, 0, 7, shared))
        self.assertFalse(rival(1, 0, 7, [shared[0], [(17, 7)], []]))
        self.assertTrue(rival(2, 1, 6, [[(10, 7.5), (25, 7.8)], [(34, 10)], [(16, 6)]]))
        self.assertFalse(rival(2, 1, 6, [[(10, 7.5)], [(34, 10)], [(16, 6)]]))

    def test_credit_requires_sustained_loss(self):
        p = planner(HorizonPlanner)
        for i in range(100):
            frame(p, i, [(19, -3.5, 8.7), (7, -7, 8)])
        self.assertFalse(p.preferred)
        self.assertEqual(p.target, 1)
        p.delay_history.extend([True] * 900)
        for i in range(100, 200):
            frame(p, i, [(19, -3.5, 8.7), (7, -7, 8)])
            if p.target != 1:
                break
        self.assertEqual(p.target, 0)
        self.assertIn(0, p.preferred)
        frame(p, i + 1, [(19, -3.5, 8.7), (-8, 0, 12), (7, -7, 8)])
        self.assertEqual(p.events[-1][1], "abort")
        self.assertTrue(p.recover)
        self.assertFalse(p.preferred)

    def test_danger_or_a_road_cap_cannot_be_bought_with_delay(self):
        p = planner(HorizonPlanner)
        p.losses.extend([0.5] * 240)
        p.delay_history.extend([True] * 1200)
        for i in range(20, 50):
            frame(p, i, [(19, -3.5, 8.7), (-8, 0, 12), (7, -7, 8)])
        self.assertEqual(p.target, 1)
        self.assertTrue(p.adequate_pace(0, 8, 14, 8.7, 80, 12, 9))
        self.assertFalse(p.events)

    def test_queue_discharge_does_not_buy_a_pass(self):
        p = planner(HorizonPlanner)
        for tick in range(180):
            frame(p, tick, [(19, -3.5, 5), (-8, 0, 12), (7, -7, 8)])
        self.assertEqual(sum(p.losses), 0)
        for tick in range(180, 215):
            frame(p, tick, [(19, -3.5, 8.7), (7, -7, 8)])
            self.assertFalse(p.preferred)

    def test_second_hop_wait_is_bounded_by_room_and_time(self):
        def target(deadline, elapsed, follower, goal=0):
            p = planner(HorizonPlanner, goal=goal)
            p.committed = True
            p.deadline = deadline
            p.departed = 2
            p.settled_at = 100 - elapsed
            for tick in range(100, 108):
                frame(p, tick, [(follower, -3.5, 8.2)])
            return p.target

        self.assertEqual(target(1000, 30, -18), 1)
        self.assertEqual(target(1000, 50, -18), 0)
        self.assertEqual(target(420, 30, -18), 0)
        self.assertEqual(target(1000, 30, -40), 0)
        self.assertEqual(target(1000, 30, -18, goal=2), 2)

    def test_completion_resets_delay(self):
        p = planner(HorizonPlanner)
        p.losses.extend([0.5] * 240)
        p.delay_history.extend([True] * 1200)
        p.other = p.target = 0
        p.origin = p.centers[1]
        p.slope = p.start = 0
        p.length = 20
        for tick in range(50, 55):
            p.track(tick, 50, 0, 0, 8)
        self.assertEqual(p.lane, 0)
        self.assertEqual(p.departed, 1)
        self.assertEqual(p.settled_at, 54)
        self.assertFalse(p.losses)
        self.assertFalse(p.delay_history)
