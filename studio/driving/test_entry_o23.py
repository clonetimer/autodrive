"""A temporary incentive adjustment must not override guidance or aborts."""

import unittest

from entry_o23 import EntryMixin, lead_competition
from planner_n23 import StablePlanner
from test_planner_j23 import frame, planner


class Planner(EntryMixin, StablePlanner):
    pass


PLATOON = [(17.5, -7, 8.1), (32, -7, 8.1), (38, -3.5, 11), (22, 0, 11), (-19, -7, 9.4)]


class EntryTests(unittest.TestCase):
    def test_symmetric_and_requires_pressure_on_all_sides(self):
        lane = [(17.5, 8.1), (32, 8.1), (-19, 9.4)]
        passing = [(38, 11)]
        self.assertTrue(lead_competition(0, 1, 8, [lane, passing, []]))
        self.assertTrue(lead_competition(2, 1, 8, [[], passing, lane]))
        self.assertFalse(lead_competition(1, 0, 8, [passing, lane, []]))
        for flow, other in (
            (lane[:-1], passing),
            (lane[::2], passing),
            (lane[:2] + [(-19, 8.4)], passing),
            (lane, [(38, 8.4)]),
            (lane, [(21, 11)]),
            (lane, []),
        ):
            with self.subTest(flow=flow, other=other):
                self.assertFalse(lead_competition(2, 1, 8, [[], other, flow]))

    def test_wait_ends_when_slot_frees_and_abort_is_still_immediate(self):
        p, base = planner(Planner, 2), planner(StablePlanner, 2)
        for tick in range(20, 35):
            for controller in (p, base):
                frame(controller, tick, PLATOON, 2)
        self.assertEqual(base.target, 1)
        self.assertTrue(p.leader_contested)
        self.assertEqual(p.target, 2)
        for tick in range(35, 58):
            frame(p, tick, PLATOON[:-1], 2)
            if p.target == 1:
                break
        self.assertFalse(p.leader_contested)
        self.assertEqual(p.target, 1)
        frame(p, tick + 1, PLATOON[:-1] + [(-7, -3.5, 12)], 2)
        self.assertTrue(p.recover)
        self.assertEqual(p.events[-1][1], "abort")

    def test_guidance_retains_its_own_gap_checks(self):
        p, base = planner(Planner, 2, 1), planner(StablePlanner, 2, 1)
        for tick in range(20, 28):
            for controller in (p, base):
                frame(controller, tick, PLATOON, 2)
        self.assertTrue(p.guided)
        self.assertEqual(p.target, 1)
        self.assertEqual(p.events, base.events)
