import unittest
from lane_change_controller import LC3Maneuver, LC3Config
from r2_timing import consider, summarize, CASES


class TimingTests(unittest.TestCase):
    def setUp(self):
        self.control = LC3Maneuver(LC3Config(max_duration_s=10.))
        self.a = dict(status="measured", schema="r1_lane_change_observation_v5",
                      lc2_reference=dict(action="change_right"), current_lane=dict(lane_id="A"),
                      right=dict(availability="candidate", lane_id="B", route_compatible=True),
                      target_lane=dict(lane_id="B", availability="candidate", route_compatible=True,
                                       gap_acceptable=True, gap_measurements_complete=True),
                      target_lateral_error_m=-3.5, target_heading_error_rad=0.)
        self.obs = dict(status="measured", current_lane=dict(lane_id="A", front_gap_m=17., front_speed_mps=1.))

    def choose(self, speed=7.):
        return consider(self.control, self.a, self.obs, speed, True, .1, frame={})

    def test_defer_then_reselect(self):
        a, log = self.choose(1.)
        self.assertEqual(log["advice"], "defer")
        self.assertEqual(self.control.update(a)["state"], "keep")
        self.obs["current_lane"]["front_speed_mps"] = 3.
        a, log = self.choose(1.)
        self.assertFalse(log["deferred"])
        self.assertEqual(self.control.update(a)["state"], "change_right")
        self.assertIsNone(self.choose()[1])

    def test_no_stale_proposals(self):
        self.assertTrue(self.choose(1.)[1]["deferred"])
        self.a["lc2_reference"]["action"] = "keep"
        self.assertIsNone(self.choose()[1])

    def test_pending_return(self):
        self.control.return_available = True
        self.assertIsNone(self.choose()[1])

    def test_slow_start_with_space(self):
        self.obs["current_lane"]["front_speed_mps"] = 3.
        self.assertFalse(self.choose(.4)[1]["deferred"])

    def test_missing_measurement_never_creates_action(self):
        self.obs["current_lane"]["front_speed_mps"] = None
        a, log = self.choose(1.)
        self.assertIs(a, self.a)
        self.assertEqual(log["advice"], "unknown")

    def test_abstention(self):
        result = summarize([dict(step=1, timing_decision=self.choose(1.)[1])], [], self.control.config, .1)
        self.assertEqual(result["completions"], 0)
        self.assertIsNone(result["deferred_frames"][0]["next_same_target"])
        self.assertEqual(len(set(CASES)), 10)
