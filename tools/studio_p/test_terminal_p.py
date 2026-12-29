"""Late-traffic schedules and trajectory-level effects of the guard."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from tools.studio_p import encounters as e, terminal_effects as t
from route_f23 import reference


class Encounters(unittest.TestCase):
    def test_trajectories_are_distinct_and_other_cars_unchanged(self):
        base = e.c.regression()["cutins"][e.KEY]
        schedules = set()
        for name, onset, params in e.variants():
            for i, actor in enumerate(params["traffic"]):
                if i != e.ACTOR:
                    self.assertEqual(actor, base["traffic"][i])
            modified = params["traffic"][e.ACTOR]
            self.assertEqual(
                reference(modified, onset - 1),
                reference(base["traffic"][e.ACTOR], onset - 1),
            )
            offset, _, _, speed = reference(modified, onset + 34)
            if name.endswith("withdraw"):
                self.assertTrue(-1.75 < offset < 0)
                self.assertEqual(reference(modified, onset + 46)[0], 0)
            else:
                self.assertEqual(offset, -3.5)
                self.assertEqual(speed, 6.5 if name.endswith("slow") else modified["v"])
            schedules.add((onset, offset, speed))
        self.assertEqual(len(schedules), 6)

    def test_missing_interaction_is_not_a_return(self):
        self.assertFalse(
            e.measure({"rows": [[0] * 9 + [[]]], "route": {"finish": 500}}, 400)[
                "returned"
            ]
        )


class RunoutEffects(unittest.TestCase):
    def test_exact_limit_is_allowed(self):
        old = dict(
            ok=True,
            completed=1,
            frames=9,
            starts=[dict(frame=3, remaining_m=62, limit_m=62)],
            sha256="a",
        )
        cur = dict(ok=True, completed=0, frames=11, starts=[], sha256="b")
        result = t.compare({"O": old, "P": cur})
        self.assertFalse(result["blocked"])
        self.assertTrue(result["changed"])

    def test_lost_opportunity_and_unsettled_finish_are_separate(self):
        old = dict(
            ok=True,
            completed=1,
            frames=9,
            starts=[dict(frame=3, remaining_m=55, limit_m=62)],
            sha256="a",
        )
        cur = dict(ok=True, completed=0, frames=11, starts=[], sha256="b")
        pairs = t.tally(
            {
                "first": t.compare({"O": old, "P": cur}),
                "second": t.compare({"O": dict(old, ok=False, completed=0), "P": cur}),
            }
        )
        self.assertEqual(pairs["recovered"], ["second"])
        self.assertEqual(pairs["possible_cost"], ["first"])
        self.assertEqual(pairs["blocked_routes"], ["first", "second"])
