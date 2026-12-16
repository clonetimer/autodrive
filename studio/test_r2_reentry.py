import unittest
from contract import Blocked
from scene_record import limit_support_reentry
from smoke_directional_paired_replay import run_candidate


class ReentryTests(unittest.TestCase):
    def apply(self, previous, base=-.69, dt=.1):
        meta = dict(original_longitudinal=base, longitudinal_assist_applied=True)
        action = limit_support_reentry([.2, .08], meta, previous, dt)
        self.assertEqual(action, meta["final_action"])
        self.assertEqual(action[0], .2)
        return action[1]

    def test_recovery(self):
        pedal = -.69
        for i in range(1, 10):
            pedal = self.apply(pedal)
            self.assertAlmostEqual(pedal, min(.08, -.69 + .1*i))

    def test_model_floor_and_support_ceiling(self):
        self.assertEqual(self.apply(-.8, -.2), -.2)
        self.assertEqual(self.apply(.5), .08)
        self.assertAlmostEqual(self.apply(-.5, dt=.05), -.45)

    def test_episode_boundary(self):
        self.assertEqual(self.apply(None), -.69)

    def test_veto_and_unassisted_actions_are_untouched(self):
        for pedal in (-1., -.69, 0., .6):
            original = [.1, pedal]
            self.assertIs(limit_support_reentry(original, {}, .08, .1), original)

    def test_invalid_mode(self):
        with self.assertRaises(Blocked):
            run_candidate(None, {}, "left", {}, {}, .45, reentry_probe=True)

    def test_invalid_history(self):
        for previous, dt in [(float("nan"), .1), (0, 0), (0, .2)]:
            with self.assertRaises(Blocked):
                self.apply(previous, dt=dt)
