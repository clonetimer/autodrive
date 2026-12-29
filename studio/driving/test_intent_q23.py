"""Sensed-state coverage of virtual-following release and protected checks."""

import math
import unittest
from planner_p23 import ShortPlanner
from intent_q23 import WithdrawalPolicy, easing


class Candidate(WithdrawalPolicy, ShortPlanner):
    pass


def scenario(
    planner,
    *,
    shift=0.0,
    closing=False,
    opponent=False,
    emergency=False,
    left=True,
    accelerating=False,
    jump=False,
):
    p = planner.from_map(
        dict(
            source=1,
            n=3,
            origin=[0, 0, 0],
            zones=[],
            geometry=[[0, 500, 0]],
            finish=500,
        )
    )
    trace = []
    seq = [1.1, 1.2, 1.25, 1.15, 1.0, 0.82, 0.64]
    if accelerating:
        seq[-1] = 1.25
    for i, lat in enumerate(seq):
        speed = 5 if i == 6 and closing else 7.2
        d = 0.40 + 0.11 * i + shift
        x = 0.7 * i
        actors = [
            [
                x + 8.65 + (3 if jump and i < 6 else 0),
                -d if left else -7 + d,
                speed,
                math.asin((-lat if left else lat) / speed),
            ]
        ]
        if opponent:
            actors.append([x + 13, -7 + 0.54 + 0.08 * i, 7, 0.16])
        if emergency:
            actors.append([x + 6.5, -3.5, 0, 0])
        if i == 6:
            p.pedal = -0.36
        trace.append(p.frame(i, x, -3.5, 0, 7, actors)[2])
    return trace


class ReleaseTests(unittest.TestCase):
    def test_lateral_slowdown(self):
        for left in [True, False]:
            base = scenario(ShortPlanner, left=left)
            trial = scenario(Candidate, left=left)
            self.assertEqual(base[:-1], trial[:-1])
            self.assertGreater(trial[-1], base[-1])
            self.assertAlmostEqual(trial[-1], -0.36 + 0.038)

    def test_conflicts_are_preserved(self):
        for attrs in [
            dict(shift=0.45),
            dict(accelerating=True),
            dict(closing=True),
            dict(opponent=True),
            dict(emergency=True),
            dict(jump=True),
        ]:
            with self.subTest(attrs=attrs):
                self.assertEqual(
                    scenario(ShortPlanner, **attrs), scenario(Candidate, **attrs)
                )
        self.assertLessEqual(scenario(Candidate, emergency=True)[-1], -0.60)

    def test_no_single_frame_or_noise_release(self):
        self.assertFalse(easing([1.5], 0.1))
        self.assertFalse(easing([0.5] * 6, 0.12))
        self.assertFalse(easing([1.2] * 5 + [0.25], 0.48))
        self.assertTrue(easing([1.2] * 4 + [1, 0.9], 0.7))
