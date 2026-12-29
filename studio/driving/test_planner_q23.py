"""Exercise the assembled candidate on actual controller calls."""

import unittest

import planner_p23 as p
import planner_q23 as q
from test_finish_q23 import frame as advance, planner as driver
from test_intent_q23 import scenario


def first_signal(cls, previous=0.0, yaw=0.03, stopped=False):
    driver = cls.from_map(
        dict(
            source=1,
            n=3,
            origin=[0, 0, 0],
            geometry=[[0, 500, 0]],
            zones=[],
            finish=500,
        )
    )
    driver.pedal = previous
    out = []
    for tick in (0, 1):
        vehicles = [[11 + tick * 0.8, 0, 8, 0], [30 + tick * 0.8, -7, 8, yaw]]
        if stopped:
            vehicles.append([8 + tick, -3.5, 1, 0])
        command = driver.frame(tick, tick, -3.5, 0, 10, vehicles)
        out.append((driver.prebrake, command[2]))
    return out


class FullStack(unittest.TestCase):
    def test_release_requires_no_competing_risk(self):
        self.assertGreater(scenario(q.ShortPlanner)[-1], scenario(p.ShortPlanner)[-1])
        for attrs in [
            dict(shift=0.45),
            dict(emergency=True),
            dict(opponent=True),
            dict(jump=True),
        ]:
            self.assertEqual(
                scenario(q.ShortPlanner, **attrs), scenario(p.ShortPlanner, **attrs)
            )

    def test_time_to_return_and_settle(self):
        for cls in (q.CorridorPlanner, q.ShortPlanner):
            for length, allowed in ((77, True), (52, False)):
                route = driver(cls, length)
                for tick in range(22, 37):
                    advance(route, tick)
                self.assertEqual(bool(route.events), allowed)

    def test_only_initial_weak_cue(self):
        base = first_signal(p.CorridorPlanner)
        trial = first_signal(q.CorridorPlanner)
        self.assertLess(trial[0][0], base[0][0])
        self.assertEqual(trial[1][0], base[1][0])
        for previous in (0.07, 0.28):
            self.assertLessEqual(
                first_signal(q.CorridorPlanner, previous)[0][1], previous
            )

    def test_emergency_and_strong_cue_unchanged(self):
        for kwargs in (dict(stopped=True), dict(yaw=0.06)):
            base = first_signal(p.CorridorPlanner, **kwargs)
            trial = first_signal(q.CorridorPlanner, **kwargs)
            self.assertEqual(base[0][1], trial[0][1])
            if kwargs.get("stopped"):
                self.assertLessEqual(trial[0][1], -0.60)
