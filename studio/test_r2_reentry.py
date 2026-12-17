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
        for expected in (0., .04, .08, .08):
            pedal = self.apply(pedal)
            self.assertAlmostEqual(pedal, expected)

    def test_model_floor_and_support_ceiling(self):
        self.assertEqual(self.apply(-.8, -.2), 0.)
        self.assertEqual(self.apply(.5), .08)
        self.assertAlmostEqual(self.apply(0., dt=.05), .02)

    def test_raw_positive_is_preserved(self):
        self.assertEqual(self.apply(-.6, .06), .06)
        self.assertEqual(self.apply(0., .06), .06)

    def test_veto_interrupts_ramp_and_restarts_at_zero(self):
        pedal = self.apply(0.)
        brake = limit_support_reentry([.2, -.8], dict(longitudinal_assist_applied=False),
                                      pedal, .1)
        self.assertEqual(brake, [.2, -.8])
        self.assertEqual(self.apply(brake[1]), 0.)

    def test_small_request_is_not_amplified(self):
        meta = dict(original_longitudinal=-.3, longitudinal_assist_applied=True)
        self.assertEqual(limit_support_reentry([0, .045], meta, .03, .1), [0, .045])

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
