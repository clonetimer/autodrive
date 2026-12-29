"""Limits on the additional queue-braking ramp, 10 Hz simulation."""

import unittest

from comfort_o23 import BrakeComfortMixin
from planner_n23 import StablePlanner
from test_planner_j23 import planner


class Planner(BrakeComfortMixin, StablePlanner):
    pass


def follow(p, tick, *, gap=16.4, speed=9.05, ego=9.84, extra=()):
    lead = [tick + gap + 5, -3.5, speed, 0]
    traffic = [lead] + [[tick + x, y, u, h] for x, y, u, h in extra]
    p.frame(tick, tick, -3.5, 0, ego, traffic)


def approach(cls=Planner, initial_speed=9.875):
    p = planner(cls)
    follow(p, 50, speed=9.5, ego=initial_speed)
    p.pedal = -0.029
    return p


class ComfortTests(unittest.TestCase):
    def test_follow_ramp_and_unchanged_n_baseline(self):
        p, base = approach(), approach(StablePlanner)
        follow(p, 51)
        follow(base, 51)
        self.assertAlmostEqual(base.pedal, -0.029 - 0.115)
        self.assertAlmostEqual(p.pedal, -0.029 - 0.10)
        self.assertEqual(base.hard_until, p.hard_until)
        self.assertEqual(p.flags, "brake")

    def test_insufficient_observed_brake_gain_keeps_full_step(self):
        p = approach(initial_speed=9.86)
        follow(p, 51)
        self.assertAlmostEqual(p.pedal, -0.029 - 0.115)
        self.assertLess(p.measured_gain, 8)

    def test_close_gap_hard_stop_and_incursion_keep_the_original_ramp(self):
        for kwargs in (
            {"gap": 11},
            {"speed": 8.8},
            {"speed": 7.75},
            {"extra": [(7, -7, 7, 0.15)]},
        ):
            with self.subTest(**kwargs):
                p, base = approach(), approach(StablePlanner)
                follow(p, 51, **kwargs)
                follow(base, 51, **kwargs)
                self.assertEqual(p.pedal, base.pedal)
                self.assertLessEqual(p.pedal, -0.144)

    def test_loss_of_reserve_reinstates_hard_ramp_immediately(self):
        p = approach()
        follow(p, 51)
        previous = p.pedal
        follow(p, 52, gap=10, speed=8.75)
        self.assertAlmostEqual(p.pedal, previous - 0.115)
        follow(p, 53, gap=2, speed=0)
        self.assertLessEqual(p.pedal, -0.6)

    def test_ambiguous_traffic_does_not_get_comfort_discount(self):
        p = approach()
        p.measured_gain = 12
        self.assertEqual(p.queue_brake_step(-0.03, 9.84, 16.4, 9.5, set()), 0.10)
        for attr, value in (
            ("target", 2),
            ("required", True),
            ("recover", True),
            ("prebrake", 0.2),
            ("switches", [(1, 10, 5, -3)]),
            ("sweep_until", 80),
            ("launch_until", 80),
            ("nav_cap", 8.0),
            ("standstill", True),
        ):
            with self.subTest(attr=attr):
                p = approach()
                p.measured_gain = 12
                setattr(p, attr, value)
                self.assertEqual(
                    p.queue_brake_step(-0.03, 9.84, 16.4, 9.5, set()), 0.115
                )

    def test_missing_or_departing_leader_must_not_be_assumed_straight(self):
        p = approach()
        p.measured_gain = 12
        for tracks in ([], [(21.4, -3.5, 9.5, 0.2, -4)], [(21.4, -3, 9.5, 0, -4)]):
            p.tracks = tracks
            self.assertEqual(p.queue_brake_step(-0.03, 9.84, 16.4, 9.5, set()), 0.115)
