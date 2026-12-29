"""Cross-side overlap protects the adjacent braking request, not tactical choice."""

import unittest

from planner_g23 import Intent
from planner_p23 import CorridorPlanner as Baseline
from planner_q23 import CorridorPlanner as Onset
from precaution_r23 import Precaution, opposed_cues


class Protected(Precaution, Onset):
    pass


def driver(cls):
    return cls.from_map(
        dict(
            source=1,
            n=3,
            origin=[0, 0, 0],
            geometry=[[0, 500, 0]],
            zones=[],
            finish=500,
        )
    )


def observe(plan, x, tick=0, yaw=0.03, stopped=False):
    actors = [[x + tick, 0, 8, 0], [30 + tick, -7, 8, yaw]]
    if stopped:
        actors.append([8 + tick, -3.5, 1, 0])
    row = plan.frame(tick, tick, -3.5, 0, 10, actors)
    return plan.prebrake, row[2]


class ProtectionTest(unittest.TestCase):
    def test_front_conflict_not_rear_and_sign_boundary(self):
        for side in (0, 2):
            source = Intent(side, 1, 0.2, 0.2, -1, 20)
            key = (0, side, 1)
            for x, gap, expected in [
                (6, -0.001, {key}),
                (-6, -1, set()),
                (6, 0, set()),
            ]:
                conflict = Intent(2 - side, 2 - side, 0, 0, 2, gap)
                self.assertEqual(
                    opposed_cues(1, [source, conflict], [(30,), (x,)]), expected
                )

    def test_same_side_is_not_opposite(self):
        cue = Intent(0, 1, 0.3, -0.2, 0, 25)
        risk = Intent(0, 0, 0, 0, 3, -1)
        self.assertFalse(opposed_cues(1, [cue, risk], [(30,), (6,)]))

    def test_preserve_brake_for_opposite_overlap(self):
        base, onset, protected = [
            observe(driver(cls), 6) for cls in (Baseline, Onset, Protected)
        ]
        self.assertLess(onset[0], base[0])
        self.assertGreater(onset[1], base[1])
        self.assertEqual(protected, base)

    def test_ordinary_first_cue_and_strong_signal_keep_baseline(self):
        for x, yaw in [(11, 0.03), (6, 0), (6, 0.06)]:
            self.assertEqual(
                observe(driver(Protected), x, yaw=yaw),
                observe(driver(Baseline), x, yaw=yaw),
            )

    def test_recurrent_single_cue_allows_relief(self):
        def repeat(cls, x):
            ego = driver(cls)
            observe(ego, 20, 0)
            observe(ego, 20, 1, yaw=0)
            return observe(ego, x, 2)

        self.assertEqual(repeat(Protected, 11), repeat(Onset, 11))
        self.assertLess(repeat(Protected, 11)[0], repeat(Baseline, 11)[0])
        self.assertEqual(repeat(Protected, 6), repeat(Baseline, 6))

    def test_multiple_and_stale_sources_do_not_qualify(self):
        for competing, age in ((True, 3), (False, 31)):
            ego = driver(Protected)
            for i in range(age):
                yaw = 0.03 if i == 0 else 0.0
                actors = [[20 + i, 0, 8, 0], [30 + i, -7, 8, yaw]]
                if competing:
                    actors.append([40 + i, -7, 8, yaw])
                ego.frame(i, i, -3.5, 0, 10, actors)
            self.assertGreater(observe(ego, 11, age)[0], 0.04)

    def test_cue_history_and_emergency_are_preserved(self):
        r = driver(Protected)
        q = driver(Onset)
        for i, yaw in enumerate((0.03, 0.03, 0, 0, 0)):
            for plan in (r, q):
                observe(plan, 6, tick=i, yaw=yaw)
            self.assertEqual(r._last_cues, q._last_cues)
        self.assertFalse(r._last_cues)
        self.assertLessEqual(observe(driver(Protected), 6, stopped=True)[1], -0.60)
