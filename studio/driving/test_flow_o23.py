"""Negotiation tests on measured states, independent of world IDs and seeds."""

import unittest

from flow_h23 import DURATION, START, STEP
from flow_o23 import adapt, headway_bid
from test_flow_h23 import Driver, state, traffic


def queue(origin=0, shift=0):
    car = Driver(blocked=130)
    tm = traffic((car, state(shift, origin, 10.0)))
    for x, lane, speed in (
        (19, origin, 10.4),
        (-18, origin, 10.0),
        (43, 1, 9.6),
        (-20, 1, 9.9),
    ):
        tm.observed[object()] = state(shift + x, lane, speed)
    return car, tm


class RoomTests(unittest.TestCase):
    def test_confirmation_mirroring_and_translation(self):
        for lane, station in ((0, 0), (2, -720)):
            car, tm = queue(lane, station)
            snapshot = tm.observed.copy()
            adapt(tm, START)
            self.assertFalse(tm.flow_events)
            self.assertEqual(car.room_offer, (1, START))
            adapt(tm, START + STEP)
            self.assertEqual(tm.flow_events, [[START + STEP, "start", 0, 1]])
            self.assertEqual(car.script["moves"], [[START + STEP, 1, DURATION]])
            self.assertEqual(car.blocked, 0)
            self.assertEqual(tm.observed, snapshot)
            self.assertGreater(car.free_after, START + DURATION + STEP)

    def test_reject_short_or_closing_slots_on_either_side(self):
        for x, speed in ((31, 10.5), (38, 8), (-15, 8.5), (-20, 11.2)):
            with self.subTest(x=x, speed=speed):
                car, tm = queue()
                tm.observed[object()] = state(x, 1, speed)
                self.assertIsNone(headway_bid(car, tm.observed, 0, 1, 19, 10.4))

    def test_do_not_recommend_short_lived_space_or_chase_speed(self):
        for distance, speed in ((35, 9.6), (60, 9.0), (45, 10.4)):
            with self.subTest(distance=distance, speed=speed):
                car, tm = queue()
                leader = next(k for k, q in tm.observed.items() if q[0] == 43)
                tm.observed[leader] = state(distance, 1, speed)
                self.assertIsNone(headway_bid(car, tm.observed, 0, 1, 19, 10.4))

    def test_new_rear_traffic_invalidates_confirmation(self):
        car, tm = queue()
        adapt(tm, START)
        close = object()
        tm.observed[close] = state(-17, 1, 11)
        adapt(tm, START + STEP)
        del tm.observed[close]
        adapt(tm, START + 2 * STEP)
        self.assertFalse(tm.flow_events)
        self.assertEqual(car.room_offer, (1, START + 2 * STEP))

    def test_unblocked_or_not_boxed_in_stays_on_base_policy(self):
        for mode in ("unblocked", "free_tail", "recovering"):
            with self.subTest(mode=mode):
                car, tm = queue()
                if mode == "unblocked":
                    car.blocked = 0
                elif mode == "free_tail":
                    del tm.observed[
                        next(k for k, q in tm.observed.items() if q[0] == -18)
                    ]
                else:
                    car.script["pace"] = 9.25
                adapt(tm, START)
                adapt(tm, START + STEP)
                self.assertFalse(tm.flow_events)
                self.assertFalse(car.script["moves"])

    def test_base_offer_keeps_priority(self):
        car, tm = queue()
        other = Driver(blocked=100)
        tm._traffic_vehicles.append(other)
        key = next(k for k, q in tm.observed.items() if q[0] == 43)
        tm.observed[other] = tm.observed.pop(key)
        tm.observed[object()] = state(60, 1, 8)
        adapt(tm, START)
        self.assertEqual(other.offer, (0, START))
        self.assertIsNone(getattr(car, "room_offer", None))
        adapt(tm, START + STEP)
        self.assertFalse(car.script["moves"])
        self.assertEqual(tm.flow_events, [[START + STEP, "start", 1, 0]])
