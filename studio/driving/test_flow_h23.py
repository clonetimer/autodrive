"""Negotiation contracts with measured, synthetic traffic snapshots."""

import unittest
from types import SimpleNamespace

from flow_h23 import CLEAR, DURATION, START, STEP, adapt, opportunity
from route_e23 import WIDTH


class Driver:
    def __init__(self, blocked=0):
        self.script = {"moves": [], "pace": 10.0, "patience": STEP}
        self.blocked = blocked
        self.free_after = self.yield_until = 0
        self.offer = None


def state(x, lane, speed=9.0):
    return x, -WIDTH * lane, 0.0, speed


def traffic(*pairs):
    return SimpleNamespace(
        _traffic_vehicles=[car for car, _ in pairs],
        observed=dict(pairs),
        flow_events=[],
    )


class FlowTests(unittest.TestCase):
    def test_front_and_rear_must_remain_clear(self):
        car, other = Driver(), Driver()
        for offset, speed, accepted in (
            (13, 11, False),  # opening, but initially too close
            (22, 7, False),  # closing on a slower leader
            (25, 7, True),
            (-11, 8, False),  # pulling away, but initially too close
            (-20, 12, False),  # follower closes before the move finishes
            (-20, 10, True),
            (-30, 18, False),  # would cross the bidder's trajectory
        ):
            with self.subTest(offset=offset, speed=speed):
                states = {car: state(0, 0), other: state(offset, 1, speed)}
                bid = opportunity(car, states, 0, 1, 6, 6)
                self.assertEqual(bid is not None, accepted)
                if accepted and offset < 0:
                    self.assertIs(bid.follower, other)
                    self.assertGreaterEqual(bid.reserve, CLEAR)

    def test_crossing_into_target_lane_is_considered_before_boundary(self):
        car, other = Driver(), Driver()
        states = {car: state(0, 0), other: state(3, 2)}
        self.assertIsNotNone(opportunity(car, states, 0, 1, 16, 6))
        states[other] = (3, -2 * WIDTH, 0.22, 9)
        self.assertIsNone(opportunity(car, states, 0, 1, 16, 6))

    def test_overlapping_bids_use_utility_not_insertion_order(self):
        for reverse in (False, True):
            with self.subTest(reverse=reverse):
                patient, urgent = Driver(), Driver(blocked=150)
                pairs = [
                    (patient, state(0, 0)),
                    (urgent, state(0, 2)),
                    (Driver(), state(18, 0, 4)),
                    (Driver(), state(18, 2, 4)),
                ]
                tm = traffic(*(pairs[::-1] if reverse else pairs))
                adapt(tm, START)
                self.assertIsNone(patient.offer)
                self.assertEqual(urgent.offer, (1, START))
                self.assertEqual(tm.flow_events, [])
                adapt(tm, START + STEP)
                self.assertEqual(urgent.script["moves"], [[START + STEP, 1, DURATION]])
                self.assertEqual(patient.script["moves"], [])
                self.assertEqual(len(tm.flow_events), 1)
                self.assertEqual(tm.flow_events[0][1], "start")
                self.assertIs(tm._traffic_vehicles[tm.flow_events[0][2]], urgent)
                # The active movement continues to reserve the contested area.
                adapt(tm, START + 2 * STEP)
                self.assertIsNone(patient.offer)

    def test_interrupted_offer_requires_two_new_decisions_and_cooldown(self):
        car, leader = Driver(), Driver()
        tm = traffic((car, state(0, 0)), (leader, state(17, 0, 4)))
        obstacle = object()
        adapt(tm, START)
        self.assertEqual(car.offer, (1, START))
        tm.observed[obstacle] = state(4, 1)
        adapt(tm, START + STEP)
        self.assertIsNone(car.offer)
        del tm.observed[obstacle]
        adapt(tm, START + 2 * STEP)
        self.assertFalse(car.script["moves"])
        start = START + 3 * STEP
        adapt(tm, start)
        self.assertEqual(car.script["moves"], [[start, 1, DURATION]])
        self.assertEqual(car.blocked, 0)
        self.assertGreater(car.free_after, start + DURATION + 6 + STEP)
        # Model completed lane change, then block the new lane again.
        tm.observed[car], tm.observed[leader] = state(80, 1), state(97, 1, 4)
        adapt(tm, car.free_after - STEP)
        self.assertIsNone(car.offer)
        adapt(tm, car.free_after)
        self.assertIsNotNone(car.offer)
        self.assertEqual(len(car.script["moves"]), 1)

    def test_tight_rear_gap_can_request_yield_but_never_command_ego(self):
        for is_ego in (False, True):
            with self.subTest(ego_follower=is_ego):
                bidder, follower = Driver(), Driver()
                tm = traffic((bidder, state(0, 0)), (Driver(), state(17, 0, 4)))
                tm.observed[follower] = state(-13, 1)
                if not is_ego:
                    tm._traffic_vehicles.append(follower)
                before = dict(tm.observed)
                adapt(tm, START)
                self.assertEqual(tm.observed, before)
                self.assertFalse(bidder.script["moves"])
                self.assertIsNone(bidder.offer)
                if is_ego:
                    self.assertEqual(follower.yield_until, 0)
                    self.assertFalse(hasattr(follower, "soft_cap"))
                    self.assertEqual(tm.flow_events, [])
                else:
                    self.assertGreater(follower.yield_until, START)
                    self.assertLess(follower.soft_cap, tm.observed[follower][3])
                    self.assertEqual(tm.flow_events, [[START, "yield", 2, 0]])
                    adapt(tm, START + STEP)
                    self.assertEqual(len(tm.flow_events), 1)
                    self.assertFalse(bidder.script["moves"])

    def test_follower_cannot_yield_when_pressured_from_behind(self):
        car, follower = Driver(), Driver()
        tm = traffic(
            (car, state(0, 0)),
            (Driver(), state(17, 0, 4)),
            (follower, state(-13, 1)),
        )
        tm.observed[object()] = state(-24, 1, 10)
        adapt(tm, START)
        self.assertEqual(follower.yield_until, 0)
        self.assertIsNone(car.offer)
        self.assertFalse(tm.flow_events)
