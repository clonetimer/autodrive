"""Only a confirmed weak, parallel correction can shorten a brake preview."""

import unittest

from brake_n23 import BrakeMixin
from planner_m23 import HorizonPlanner
from test_planner_j23 import planner


class Planner(BrakeMixin, HorizonPlanner):
    pass


def sample(p, tick, speed, offset=-7, gap=21, pace=9.9, heading=0):
    return p.frame(
        tick,
        tick,
        -3.5,
        0,
        10,
        [
            [tick + 7, offset, speed, heading],
            [tick + gap, -3.5, pace, 0],
            [tick + 10, 0, 9.55, 0],
        ],
    )


def start(cls=Planner):
    p = planner(cls)
    sample(p, 20, 10.5)
    sample(p, 21, 10.18)
    return p


class BrakeTests(unittest.TestCase):
    def test_shortens_confirmed_parallel_correction_only(self):
        p, base = start(), start(HorizonPlanner)
        previous = p.pedal
        sample(p, 22, 9.9)
        self.assertAlmostEqual(p.pedal, previous - 0.045)
        self.assertEqual(p.preview, 4)
        self.assertAlmostEqual(p.preview_rate, 0.105)
        sample(p, 23, 9.7)
        self.assertEqual(p.preview, 0)
        self.assertAlmostEqual(p.pedal, previous - 0.09)
        sample(base, 22, 9.9)
        sample(base, 23, 9.7)
        self.assertLess(base.pedal, p.pedal)
        self.assertEqual(base.preview, 3)

    def test_renewed_braking_preserves_original_slew(self):
        p = start()
        sample(p, 22, 9.9)
        before = p.pedal
        sample(p, 23, 9.4)
        self.assertAlmostEqual(p.pedal, before - 0.105)
        self.assertEqual(p.preview, 4)

    def test_new_evidence_cancels_shortening(self):
        p = start()
        sample(p, 22, 9.9)
        sample(p, 23, 9.7, heading=0.04)
        self.assertEqual(p.preview, 3)
        self.assertAlmostEqual(p.preview_rate, 0.105)

    def test_no_change_to_protective_braking(self):
        for kwargs in (
            {"speed": 9.6},
            {"speed": 9.9, "gap": 14},
            {"speed": 9.9, "pace": 7},
            {"speed": 9.9, "heading": 0.03},
            {"speed": 9.9, "gap": 7, "pace": 1},
        ):
            with self.subTest(**kwargs):
                p = start()
                base = start(HorizonPlanner)
                sample(p, 22, **kwargs)
                sample(base, 22, **kwargs)
                self.assertEqual(p.pedal, base.pedal)
                self.assertEqual(p.preview, base.preview)
                self.assertEqual(p.confirm_at, -1)

    def test_emergency_during_confirmation(self):
        p = start()
        sample(p, 22, 9.9)
        sample(p, 23, 9.7, gap=8, pace=0)
        self.assertLessEqual(p.pedal, -0.6)

    def test_strong_throttle_keeps_original_preview(self):
        p, base = start(), start(HorizonPlanner)
        for controller in (p, base):
            controller.pedal = 0.09
            sample(controller, 22, 9.9)
        self.assertEqual(p.pedal, base.pedal)
        self.assertLess(p.pedal, 0)
        self.assertEqual(p.confirm_at, -1)
