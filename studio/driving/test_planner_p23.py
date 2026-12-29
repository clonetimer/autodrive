"""Exercise the vote, not just the numerical runout formula."""

import unittest
from unittest.mock import patch

import simulation
from planner_j23 import ShortPlanner as LegacyShort
from planner_o23 import IntegratedPlanner
from planner_p23 import CorridorPlanner, ShortPlanner, braking_wave

POLICIES = (ShortPlanner, CorridorPlanner)


def driver(cls, finish=70, goal=None, merge=False):
    zones = [{"source": 0, "target": 1, "start": 5, "end": finish}] if merge else []
    return cls.from_map(
        {
            "source": 0,
            "n": 3,
            "origin": [0, 0, 0],
            "zones": zones,
            "geometry": [[0, 500, 0]],
            "finish": finish,
            "goal_lane": goal,
            "goal_s": finish - 1 if goal is not None else None,
        }
    )


def observe(p, tick, *, speed=7, cars=((24, 0, 7),)):
    s = tick * speed / 10
    return p.frame(tick, s, 0, 0, speed, [[s + x, d, v, 0] for x, d, v in cars])


class RunoutTest(unittest.TestCase):
    def test_studio_defaults(self):
        self.assertIs(simulation.ShortPlanner, ShortPlanner)
        self.assertIs(simulation.CooperativePlanner, CorridorPlanner)

    def test_sustained_free_lane_before_finish(self):
        # The old local planner initiates the pass. The P drivers remain
        # enabled on the identical approach with room for a full crossing.
        for cls, finish, expected in [(LegacyShort, 70, True)] + [
            (cls, distance, distance > 100)
            for cls in POLICIES
            for distance in (70, 300)
        ]:
            with self.subTest(cls=cls, finish=finish):
                p = driver(cls, finish)
                for i in range(20, 40):
                    observe(p, i)
                self.assertEqual(bool(p.events), expected)
                if expected:
                    self.assertEqual(p.events[0][1:4], ["start", 0, 1])

    def test_no_stale_vote_when_remaining_space_runs_out(self):
        p = driver(ShortPlanner, 77)
        for i in (20, 21):
            observe(p, i)
        self.assertEqual(p.votes, 2)
        observe(p, 22)
        self.assertEqual(p.votes, 0)
        self.assertIsNone(p.ballot)
        self.assertFalse(p.events)

    def test_boundary_and_speed_scaling(self):
        for cls in POLICIES:
            p = driver(cls, 100)
            for speed, threshold in [(5, 62), (10, 80)]:
                self.assertTrue(p.voluntary_room(100 - threshold, speed))
                self.assertFalse(p.voluntary_room(100.01 - threshold, speed))

    def test_navigation_and_lane_drop_still_work(self):
        for cls in POLICIES:
            for merge in (True, False):
                with self.subTest(cls=cls, merge=merge):
                    p = driver(cls, 75, goal=None if merge else 1, merge=merge)
                    for i in range(20, 24):
                        observe(p, i, cars=())
                    self.assertEqual(p.target, 1)
                    self.assertTrue(p.required if merge else p.guided)
                    self.assertFalse(p.voluntary_room(16, 7))

    def test_no_bypass_for_unsafe_navigation(self):
        for cls in POLICIES:
            p = driver(cls, 75, goal=1)
            for i in range(20, 24):
                observe(p, i, cars=((-9, -3.5, 10),))
            self.assertFalse(p.events)

    def test_ongoing_optional_change_can_abort_and_recover(self):
        for cls in POLICIES:
            p = driver(cls, 300)
            for i in range(20, 40):
                observe(p, i)
                if p.events:
                    break
            self.assertEqual(p.target, 1)
            p.road.route["finish"] = 60
            observe(p, i + 1, cars=((24, 0, 7), (-6, -3.5, 12)))
            self.assertEqual(p.events[-1][1], "abort")
            for j in range(i + 2, i + 35):
                observe(p, j)
            self.assertEqual(p.events[-1][1], "recovered")
            self.assertFalse(p.recover)

    def test_terminal_braking_keeps_priority(self):
        for cls in POLICIES:
            p = driver(cls)
            for i in range(20, 25):
                observe(p, i, cars=())
            self.assertLessEqual(observe(p, 25, cars=((7, 0, 0),))[2], -0.60)


class EntryTest(unittest.TestCase):
    def test_restart_pacing_only_after_new_lane_or_timeout(self):
        p = driver(CorridorPlanner)
        p.events = [[40, "recovered", 2, 2, 0], [100, "start", 2, 1, 0]]
        p.tick = 122
        self.assertTrue(p.recent_recovery())
        p.events.append([123, "complete", 2, 1, 0])
        p.tick = 124
        self.assertFalse(p.recent_recovery())
        p.events.append([200, "recovered", 1, 1, 0])
        p.tick = 500
        self.assertFalse(p.recent_recovery())

    def test_two_braking_leaders(self):
        pair = [(33, 10, -2), (57, 7, -2)]
        self.assertTrue(braking_wave(10, pair[::-1]))
        self.assertFalse(braking_wave(10, pair[:1]))
        self.assertFalse(braking_wave(10, [pair[0], (57, 7, 0)]))
        self.assertFalse(braking_wave(10, [pair[0], (57, 12, -2)]))
        self.assertFalse(braking_wave(10, [pair[0], (-5, 8, -3)]))
        self.assertFalse(braking_wave(5, pair))

    def test_wave_does_not_cap_a_queue_launch_below_entry_speed(self):
        p = driver(CorridorPlanner, 900, goal=1)
        p.neighbour = 1
        slots = [(16, 10, -2), (34, 9, -3)]
        self.assertTrue(braking_wave(3.9, slots))
        with (
            patch.object(IntegratedPlanner, "gap_plan", return_value=(10, True)),
            patch.object(p, "slots", return_value=slots),
        ):
            self.assertEqual(p.gap_plan(100, 3.9, [], 1), (10, True))
            self.assertEqual(p.gap_plan(100, 4.5, [], 1), (4.5, False))

    def test_joint_deceleration_can_delay_only_a_new_vote(self):
        p = driver(CorridorPlanner, 900, goal=1)
        p.neighbour = 1
        with (
            patch.object(IntegratedPlanner, "gap_plan", return_value=(11, True)),
            patch.object(p, "slots", return_value=[(33, 10, -2), (57, 7, -2)]),
        ):
            self.assertEqual(p.gap_plan(100, 10, [], 1), (10, False))
            self.assertEqual(p.gap_plan(800, 10, [], 1), (11, True))
            p.target = 1
            self.assertEqual(p.gap_plan(100, 10, [], 1), (11, True))
