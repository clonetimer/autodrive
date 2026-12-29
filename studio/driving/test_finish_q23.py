"""Discretionary passes near the end of a road at 10 Hz."""

import unittest

from finish_q23 import FinishMixin, minimum_runout, arrival_time
from planner_p23 import CorridorPlanner, ShortPlanner


class Local(FinishMixin, ShortPlanner):
    pass


class Long(FinishMixin, CorridorPlanner):
    pass


def planner(cls, length=77, goal=None, drop=False):
    return cls.from_map(
        {
            "source": 0,
            "n": 3,
            "origin": [0, 0, 0],
            "geometry": [[0, 500, 0]],
            "zones": [{"source": 0, "target": 1, "start": 5, "end": length}]
            if drop
            else [],
            "finish": length,
            "goal_lane": goal,
            "goal_s": length - 1 if goal is not None else None,
        }
    )


def frame(p, t, actors=((16, 0, 7),)):
    s = t * 0.7
    return p.frame(t, s, 0, 0, 7, [[s + dx, d, v, 0] for dx, d, v in actors])


class LatePass(unittest.TestCase):
    def test_shared_terminal_decision(self):
        # Initial remaining distance is 61.6 m. The short and long planners
        # have different persistence requirements, but both may now pass.
        for cls in (ShortPlanner, CorridorPlanner, Local, Long):
            with self.subTest(planner=cls):
                p = planner(cls)
                for t in range(22, 37):
                    frame(p, t)
                self.assertEqual(bool(p.events), cls in (Local, Long))
                if p.events:
                    self.assertGreater(77 - 0.7 * p.events[0][0], minimum_runout(7))

    def test_retreat_requires_more_than_just_an_outbound_change(self):
        self.assertGreater(minimum_runout(8), 3.76 * 8 + 1.2 * 8)
        self.assertGreater(minimum_runout(9), minimum_runout(7))
        for cls in (Local, Long):
            p = planner(cls, 52)
            for t in range(22, 37):
                frame(p, t)
            self.assertFalse(p.events)

    def test_clearance_and_benefit_both_required(self):
        p = planner(Local)
        self.assertTrue(p.enough_runout(20, 7, 1, [[(16, 7)], [], []]))
        self.assertFalse(p.enough_runout(20, 7, 1, [[(16, 7)], [(16, 7)], []]))
        self.assertFalse(p.enough_runout(20, 7, 1, [[(16, 7)], [(13, 0)], []]))
        self.assertFalse(p.enough_runout(20, 7, 1, [[(13, 0)], [], []]))
        self.assertFalse(p.enough_runout(20, 7, 1, [[], [], []]))
        p.pedal = 0.25
        self.assertFalse(p.enough_runout(20, 7, 1, [[(16, 7)], [], []]))

    def test_occupancy_limits_early_acceleration(self):
        near = (11, 7)
        clear = (500, 12)
        self.assertGreater(
            arrival_time(7, 10, near, clear, 55), arrival_time(7, 10, clear, clear, 55)
        )

    def test_new_votes_do_not_override_existing_traffic_veto(self):
        for cls in (Local, Long):
            p = planner(cls)
            for t in range(22, 37):
                frame(p, t, ((16, 0, 7), (-8, -3.5, 12)))
            self.assertFalse(p.events)

    def test_required_changes_bypass_elective_gate(self):
        for cls in (Local, Long):
            for drop in (True, False):
                p = planner(cls, 70, goal=None if drop else 1, drop=drop)
                for t in range(20, 24):
                    frame(p, t, ())
                self.assertEqual(p.target, 1)
                self.assertTrue(p.required if drop else p.guided)
