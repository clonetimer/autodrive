"""Counterfactual policy actions never bypass the production guardrails."""

import unittest
from planner_q23 import ShortPlanner
from release_r23 import EASE, KEEP, Release, release
from test_intent_q23 import scenario


class Faster(Release, ShortPlanner):
    def choose(self, state):
        return EASE


class Hold(Release, ShortPlanner):
    def choose(self, state):
        return KEEP


class Ordinary(Release, ShortPlanner):
    pass


class GuardTests(unittest.TestCase):
    def test_default_equivalence(self):
        for left in [True, False]:
            self.assertEqual(
                scenario(ShortPlanner, left=left), scenario(Ordinary, left=left)
            )

    def test_disallowed_events(self):
        for kw in [
            dict(emergency=True),
            dict(shift=0.45),
            dict(closing=True),
            dict(jump=True),
            dict(opponent=True),
            dict(accelerating=True),
        ]:
            self.assertEqual(scenario(Faster, **kw), scenario(ShortPlanner, **kw))
            self.assertEqual(scenario(Hold, **kw), scenario(ShortPlanner, **kw))

    def test_limited_slew_and_emergency(self):
        self.assertAlmostEqual(release(-0.4, -0.362, False, False), -0.342)
        self.assertEqual(release(-0.4, -0.362, True, False), -0.362)
        self.assertEqual(release(-0.4, -0.362, False, True), -0.362)
        for command in (-0.6, -0.4, -0.378, -0.32):
            self.assertEqual(release(-0.4, command, False, False), command)
        self.assertEqual(release(-0.07, -0.032, False, False), -0.032)

    def test_swept_track_disables_release_choices(self):
        # The last step of this fixture has an active swept crossing.
        class NoVote(Hold):
            def choose(self, state):
                raise AssertionError("Must defer to the original controller")

        self.assertEqual(scenario(NoVote), scenario(Ordinary))

    def test_action_uses_only_isolated_cue(self):
        from unittest.mock import patch
        from intent_q23 import WithdrawalPolicy

        with patch.object(WithdrawalPolicy, "_isolated", return_value=True):
            for cls, expected in [(Hold, False), (Ordinary, True), (Faster, True)]:
                p = cls(1, [0, -3.5, -7])
                p.tick = 40
                p.pedal = -0.36
                self.assertEqual(p._isolated(2, 11.0, 8.0, 7.0), expected)
                self.assertEqual(p._release_vote[1], (0, 1, 1, 0))
                p._isolated(2, 11.0, 8.0, 7.0)
                self.assertEqual(p._release_vote[1][-1], 1)
                p.tick += 7
                p._isolated(2, 11.0, 8.0, 7.0)
                self.assertEqual(p._release_vote[1][-1], 0)
