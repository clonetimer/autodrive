"""Safety, efficiency and interaction checks on measured synthetic states."""

import unittest
from types import SimpleNamespace
from unittest.mock import patch

import flow_h23
import flow_k23
from planner_j23 import RiskPlanner
from planner_k23 import CooperativePlanner
from test_flow_h23 import Driver, state, traffic
from test_planner_j23 import frame, planner


class RecoveryTests(unittest.TestCase):
    def test_recovery_is_role_independent(self):
        cars = [state(0, 0), state(10, 1), state(36, 1, 10)]
        self.assertEqual(flow_k23.opening(cars), 1)
        self.assertEqual(flow_k23.opening(list(reversed(cars))), 1)
        for lead in (state(36, 1, 7), state(20, 1, 10)):
            self.assertEqual(flow_k23.opening([*cars[:2], lead]), 0)

    def test_ramped_release_followed_by_fade(self):
        a, b = Driver(), Driver()
        tm = traffic((a, state(0, 1, 8)), (b, state(30, 2, 10)))
        flow_k23.adapt(tm, 850)
        self.assertAlmostEqual(tm.discharge, 0.18)
        flow_k23.adapt(tm, 855)
        self.assertAlmostEqual(a.discharge, 0.36)
        tm.observed[b] = state(30, 2, 7)
        flow_k23.adapt(tm, 860)
        self.assertAlmostEqual(b.discharge, 0.27)

    def test_never_defeat_a_yield(self):
        car = SimpleNamespace(
            script={
                "lane": 1,
                "pace": 10.4,
                "v": 7,
                "offset": 0,
                "period": 510,
                "slow": 6.8,
            },
            lag=20,
            soft_cap=6.0,
            yield_until=910,
            discharge=1,
        )
        self.assertEqual(flow_k23.hint(car, 900), flow_h23.hint(car, 900))
        self.assertEqual(flow_k23.hint(car, 900)[3], 6)
        self.assertEqual(flow_k23.hint(car, 911)[3], 11.5)
        self.assertEqual(flow_k23.hint(car, 100), flow_h23.hint(car, 100))


class OpportunityTests(unittest.TestCase):
    def test_extra_rear_reserve_only_when_blocked(self):
        for gap, back, lead_acc, deny in (
            (16, 6.5, 0, True),
            (16, 5, 0, False),
            (40, 6.5, 0, False),
            (16, 9, -2, True),
            (16, 9, 0, False),
        ):
            with self.subTest(gap=gap, rear=back, acc=lead_acc):
                p = planner(CooperativePlanner)
                p.tracks = [(-20, 0, back, 0, 0), (gap, -3.5, 7, 0, lead_acc)]
                values = [8, 2, 0]
                with patch.object(RiskPlanner, "decide"):
                    p.decide(
                        80,
                        64,
                        -3.5,
                        0,
                        8,
                        [[], [(gap, 7)], []],
                        [],
                        values,
                        set(),
                        set(),
                        set(),
                    )
                self.assertEqual(values[0], 2 if deny else 8)

    def test_other_driver_opportunity(self):
        p = planner(CooperativePlanner)
        self.assertFalse(p.contender_gain([(28, 9)], 34, 9))
        self.assertTrue(p.contender_gain([(28, 11)], 34, 9))
        self.assertTrue(p.contender_gain([], 34, 9))

    def test_coasting_is_bounded_and_cannot_authorize_lane_entry(self):
        p = planner(CooperativePlanner, 0, 1)
        p.tracks = [(-26, -3.5, 6, 0, 0)]
        p.neighbour = 1
        cars = [[], [(10, 9), (-26, 6)], []]
        with patch.object(RiskPlanner, "gap_plan", return_value=(6, False)):
            for t, expected in ((100, 8), (259, 8), (260, 6)):
                p.tick = t
                self.assertEqual(p.gap_plan(30, 8, cars, 1), (expected, False))
            p.tick = 265
            self.assertEqual(p.gap_plan(200, 8, cars, 1), (6, False))
            self.assertEqual(p.coast_until, -1)

    def test_two_lane_route_does_not_coast(self):
        p = planner(CooperativePlanner, 0, 2)
        p.neighbour = 1
        p.tick = 20
        p.tracks = []
        with patch.object(RiskPlanner, "gap_plan", return_value=(6, False)):
            self.assertEqual(p.gap_plan(12, 8, [[], [(10, 9)], []], 1), (6, False))

    def test_queue_pulse_only_ends_with_stopping_room(self):
        for x, lat, expected in [(14, 0, 0), (9, 0, 5), (14, 0.3, 5)]:
            with self.subTest(x=x, lat=lat):
                p = planner(CooperativePlanner)
                p.preview = 5
                p.switches = []
                p.tracks = [(8, -7, 1, lat, 0)]
                with patch.object(RiskPlanner, "control", return_value=(0, False)):
                    p.control(8, 3, [[], [(x, 0.1)], []], [1], set())
                self.assertEqual(p.preview, expected)

    def test_emergency_and_abort_remain_available(self):
        p = planner(CooperativePlanner)
        self.assertLessEqual(frame(p, 25, [(7, -3.5, 0)])[2], -0.6)
        p = planner(CooperativePlanner, 0, 1)
        for i in range(20, 24):
            frame(p, i, [], 0)
        frame(p, 24, [(-7, -3.5, 12)], 0)
        self.assertEqual([e[1] for e in p.events], ["start", "abort"])
