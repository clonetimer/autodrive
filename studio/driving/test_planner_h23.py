"""Use measured-style traffic inputs through the whole planner at 10 Hz."""

import unittest

from planner_h23 import InteractionPlanner


def driver(**route):
    return InteractionPlanner.from_map(
        {
            "source": 0,
            "n": 2,
            "origin": [0, 0, 0],
            "zones": [],
            "geometry": [[0, 500, 0]],
            **route,
        }
    )


def observe(car, tick, *, rear=False):
    # Begin after the normal startup delay. Both ego and the current
    # leader cruise at 7 m/s, leaving the adjacent lane more attractive.
    s = tick * 0.7
    seen = [[s + 24, 0, 7, 0]]
    if rear:
        seen.append([s - 6, -3.5, 12, 0])
    car.frame(tick, s, 0, 0, 7, seen)


class InteractionPlannerTests(unittest.TestCase):
    def test_no_discretionary_change_without_runout(self):
        car = driver(finish=62)
        for tick in range(20, 50):
            observe(car, tick)
        self.assertFalse(car.events)

    def test_sustained_progress_gain_precedes_normal_vote(self):
        car = driver()
        for tick in range(20, 31):
            observe(car, tick)
        self.assertEqual(car.persistence[1], 11)
        self.assertEqual(car.votes, 0)
        self.assertFalse(car.events)
        # The 12th clear observation enables the first of three votes.
        observe(car, 31)
        self.assertEqual(car.votes, 1)
        observe(car, 32)
        self.assertEqual(car.target, 0)
        observe(car, 33)
        self.assertEqual(car.target, 1)
        self.assertEqual(car.events[0][:4], [33, "start", 0, 1])

    def test_closing_rear_car_discards_the_partial_confirmation(self):
        car = driver()
        for tick in range(20, 30):
            observe(car, tick)
        self.assertEqual(car.persistence[1], 10)
        observe(car, 30, rear=True)
        self.assertEqual(car.persistence[1], 0)
        for tick in range(31, 44):
            observe(car, tick)
        self.assertFalse(car.events)
        observe(car, 44)
        self.assertEqual(car.events[0][:4], [44, "start", 0, 1])

    def test_early_abort_recovers_but_must_not_immediately_retry(self):
        car = driver()
        for tick in range(20, 34):
            observe(car, tick)
        self.assertEqual(car.target, 1)
        observe(car, 34, rear=True)
        self.assertEqual(car.events[-1][:4], [34, "abort", 0, 1])
        self.assertTrue(car.recover)
        self.assertEqual(car.target, 0)
        self.assertEqual(car.rest_until, 114)
        for tick in range(35, 114):
            observe(car, tick)
        self.assertEqual([e[1] for e in car.events], ["start", "abort", "recovered"])
        self.assertFalse(car.recover)
        self.assertLess(car.cool, 114)
        self.assertEqual(car.votes, 0)
        for tick in range(114, 117):
            observe(car, tick)
        self.assertEqual(car.events[-1][:4], [116, "start", 0, 1])

    def test_look_ahead_does_not_move_the_navigation_deadline(self):
        car = driver(goal_lane=1, goal_s=402)
        for tick in range(20, 24):
            car.frame(tick, tick, 0, 0, 10, [])
        self.assertTrue(car.guided)
        self.assertEqual(car.deadline, 402)

    def test_navigation_uses_its_own_confirmation_and_still_waits_for_a_gap(self):
        car = driver(goal_lane=1, goal_s=130)
        car.rest_until = 100
        for tick in range(20, 26):
            car.frame(tick, tick, 0, 0, 10, [[tick + 1, -3.5, 10, 0]])
        self.assertFalse(car.events)
        for tick in range(26, 30):
            car.frame(tick, tick, 0, 0, 10, [])
        self.assertTrue(car.guided)
        self.assertEqual(car.events[0][:4], [29, "start", 0, 1])

    def test_mandatory_merge_is_not_a_discretionary_retry(self):
        zone = {"source": 0, "target": 1, "start": 0, "end": 170, "kind": "drop"}
        car = driver(zones=[zone])
        car.rest_until = 100
        for tick in range(20, 23):
            car.frame(tick, tick, 0, 0, 10, [])
        self.assertTrue(car.required)
        self.assertEqual(car.events[0][:4], [22, "start", 0, 1])

    def test_emergency_applies_on_first_frame_even_in_cooldown(self):
        car = driver()
        car.rest_until = 100
        q = car.frame(20, 0, 0, 0, 10, [[8, 0, 0, 0]])
        self.assertLessEqual(q[2], -0.6)
        self.assertTrue(car.audit[-1][-2] & 8)
        self.assertFalse(car.events)
