import unittest
from lane_change_controller import LC3Config
from r2_feasibility import forecast, audit


class FeasibilityTests(unittest.TestCase):
    def setUp(self):
        self.c = dict(state="change_right", current_lane_id=[1], target_lane_id=[2],
                      ego_speed_mps=1., elapsed_s=0., tracking_errors=dict(lateral_error_m=-3.),
                      target_gap_acceptable=True, target_gap_measurements_complete=True, hazard_clear=True)
        self.lane = dict(lane_id=[1], front_gap_m=16., front_speed_mps=1.)
        self.obs = dict(status="measured", current_lane=self.lane)

    def predict(self):
        return forecast(self.c, self.obs, LC3Config(max_duration_s=10.), .1)

    def test_hold_budget(self):
        v = self.predict()
        self.assertAlmostEqual(v["available_s"], 9.2)
        self.assertAlmostEqual(v["lead_space_m"], 10.2)
        self.assertEqual(v["reference_m"], 16.5)
        self.assertEqual(v["advice"], "defer")
        self.c["elapsed_s"] = 9.9
        self.assertEqual(self.predict()["advice"], "shortfall")
        self.assertIsNone(self.predict()["required_mean_mps"])

    def test_disagreement(self):
        self.c["ego_speed_mps"] = 5.
        self.assertEqual(self.predict()["advice"], "lead_limited")
        self.lane["front_speed_mps"] = 3.
        self.assertEqual(self.predict()["advice"], "both_cover")
        self.c["ego_speed_mps"] = .2
        self.assertEqual(self.predict()["advice"], "speed_limited")

    def test_missing_or_invalid(self):
        for v in (None, True, -1., float("nan"), float("inf")):
            self.lane["front_speed_mps"] = v
            self.assertEqual(self.predict()["advice"], "unknown")

    def test_guard(self):
        for k in ("hazard_clear", "target_gap_acceptable", "target_gap_measurements_complete"):
            self.c[k] = False
            self.assertEqual(self.predict()["advice"], "unknown")
            self.c[k] = True
        self.c["target_lane_id"] = [1]
        self.assertEqual(self.predict()["advice"], "unknown")

    def test_future_outcomes_do_not_change_selection(self):
        frame = dict(step=1, lane_change_lc3_candidate=self.c, lane_change_observation_v5=self.obs,
                     lc3_pre_step=dict(provenance=dict(reentry_requested=.08, pre_hazard_longitudinal=.079999999)))
        events = [dict(step=1, reason="lc2_candidate_selected")]
        first = audit([frame], events, 10., .1)
        events.append({"step":2, "reason":"target_gap_screen_failed", "from":"change_right", "to":"keep"})
        later = audit([frame, dict(step=2)], events, 10., .1)
        self.assertEqual(first["attempts"][0]["selection"], later["attempts"][0]["selection"])
        self.assertEqual(later["attempts"][0]["outbound"], "cancelled")
        self.assertEqual(later["effective_support_steps"], [])
        self.assertEqual(later["successful_attempts_flagged"], 0)
