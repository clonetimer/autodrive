"""Deterministic free-flow recovery tests using only local station snapshots."""

import unittest

import flow_o23
from flow_r23 import START, STEP, HOLD_TICKS, OPEN_TICKS, adapt, hint, pulling_away
from test_flow_h23 import Driver, state, traffic


def stream():
    driver = Driver()
    driver.script.update(lane=0, v=9.0, offset=0, period=500, slow=6.9)
    tm = traffic((driver, state(0, 0)))
    tm.observed[object()] = state(18, 1, 10.0)
    return driver, tm


class DischargeTest(unittest.TestCase):
    def test_signal_ignores_order_reference_and_lane(self):
        for origin in (0, 1234.5):
            for lane in (0, 1, 2):
                head = state(origin + 20, lane, 10.0)
                tail = state(origin, 2 - lane)
                self.assertTrue(pulling_away([head, tail]))
                self.assertTrue(pulling_away([tail, head]))
                self.assertFalse(pulling_away([head, state(origin + 9, lane), tail]))
                self.assertFalse(pulling_away([tail, state(origin + 20, lane, 8.0)]))
                self.assertFalse(pulling_away([head]))

    def test_original_discharge_until_confirmed(self):
        base, old = stream()
        car, tm = stream()
        for tick in range(START, START + OPEN_TICKS - STEP):
            flow_o23.adapt(old, tick)
            adapt(tm, tick)
            self.assertEqual(hint(car, tick), flow_o23.hint(base, tick))
        self.assertEqual(tm.release_level, 0)
        self.assertEqual(tm.open_ticks, OPEN_TICKS - STEP)
        key = next(k for k in tm.observed if k is not car)
        tm.observed[key] = state(11, 1, 10)
        adapt(tm, START + OPEN_TICKS - STEP)
        self.assertEqual(tm.release_level, 0)
        self.assertEqual(tm.open_ticks, 0)

    def test_persistent_then_decay(self):
        car, tm = stream()
        last_open = START + OPEN_TICKS - STEP
        for tick in range(START, last_open + STEP, STEP):
            adapt(tm, tick)
        self.assertAlmostEqual(tm.release_level, 0.15)
        key = next(k for k in tm.observed if k is not car)
        tm.observed[key] = state(11, 1, 9.0)
        before = tm.observed.copy()
        for tick in range(last_open + STEP, last_open + HOLD_TICKS, STEP):
            adapt(tm, tick)
        self.assertEqual(tm.observed, before)
        self.assertEqual(car.discharge, 1)
        self.assertEqual(tm.discharge, 0)
        self.assertFalse(car.script["moves"])
        for tick in range(last_open + HOLD_TICKS, last_open + HOLD_TICKS + 75, STEP):
            adapt(tm, tick)
        self.assertEqual(tm.release_level, 0)
        self.assertEqual(car.discharge, 0)

    def test_ordinary_yield_keeps_priority_even_at_full_release(self):
        car, tm = stream()
        for tick in range(START, START + OPEN_TICKS + 50, STEP):
            adapt(tm, tick)
        self.assertEqual(car.discharge, 1.0)
        car.soft_cap = 3.5
        car.yield_until = tick + STEP
        self.assertEqual(hint(car, tick)[3], 3.5)
        self.assertLessEqual(hint(car, tick + STEP)[3], 11.5)
