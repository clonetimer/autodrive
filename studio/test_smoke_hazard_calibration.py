import unittest

from smoke_hazard_calibration import classify_candidate, calibration_gate_failure


class HazardCalibrationScreenTests(unittest.TestCase):
    def test_collision_regression_rejects_candidate_even_with_better_comfort(self):
        result=classify_candidate({
            "hazard_applied_steps":5,
            "collision_delta_vs_frozen_baseline":1,
            "out_of_road_delta_vs_frozen_baseline":0,
            "stopped_time_fraction_delta_vs_frozen_baseline":-0.03,
            "rms_longitudinal_jerk_delta_mps3_vs_frozen_baseline":-1.5,
            "route_completion_delta_vs_frozen_baseline":-0.17,
        })
        self.assertFalse(result["safety_screen_passed"])
        self.assertFalse(result["comfort_screen_passed"])
        self.assertTrue(result["comfort_degradation_detected"])

    def test_collision_free_candidate_can_pass_safety_but_fail_comfort(self):
        result=classify_candidate({
            "hazard_applied_steps":5,
            "collision_delta_vs_frozen_baseline":0,
            "out_of_road_delta_vs_frozen_baseline":0,
            "stopped_time_fraction_delta_vs_frozen_baseline":0.08,
            "rms_longitudinal_jerk_delta_mps3_vs_frozen_baseline":1.9,
            "route_completion_delta_vs_frozen_baseline":-0.04,
        })
        self.assertTrue(result["safety_screen_passed"])
        self.assertFalse(result["comfort_screen_passed"])
        self.assertTrue(result["comfort_degradation_detected"])

    def test_candidate_without_degradation_passes_both_exploratory_screens(self):
        result=classify_candidate({
            "hazard_applied_steps":5,
            "collision_delta_vs_frozen_baseline":0,
            "out_of_road_delta_vs_frozen_baseline":0,
            "stopped_time_fraction_delta_vs_frozen_baseline":0,
            "rms_longitudinal_jerk_delta_mps3_vs_frozen_baseline":-0.1,
            "route_completion_delta_vs_frozen_baseline":0.01,
        })
        self.assertTrue(result["safety_screen_passed"])
        self.assertTrue(result["comfort_screen_passed"])

    def test_missing_comfort_metric_is_not_silently_accepted(self):
        result=classify_candidate({
            "hazard_applied_steps":5,
            "collision_delta_vs_frozen_baseline":0,
            "out_of_road_delta_vs_frozen_baseline":0,
            "stopped_time_fraction_delta_vs_frozen_baseline":0,
            "rms_longitudinal_jerk_delta_mps3_vs_frozen_baseline":0,
            "route_completion_delta_vs_frozen_baseline":None,
        })
        self.assertTrue(result["safety_screen_passed"])
        self.assertFalse(result["comfort_metrics_available"])
        self.assertFalse(result["comfort_screen_passed"])


    def test_no_measured_conflict_is_inconclusive_not_ci_failure(self):
        report={"hazard_exposure_status":"not_exercised_no_measured_conflict",
                "safety_screened_candidates":[]}
        self.assertFalse(calibration_gate_failure(report))

    def test_measured_intervention_without_safe_candidate_fails(self):
        report={"hazard_exposure_status":"intervention_observed",
                "safety_screened_candidates":[]}
        self.assertTrue(calibration_gate_failure(report))

    def test_zero_intervention_is_not_misclassified_as_safe(self):
        result=classify_candidate({
            "hazard_applied_steps":0,
            "collision_delta_vs_frozen_baseline":0,
            "out_of_road_delta_vs_frozen_baseline":0,
            "stopped_time_fraction_delta_vs_frozen_baseline":0,
            "rms_longitudinal_jerk_delta_mps3_vs_frozen_baseline":0,
            "route_completion_delta_vs_frozen_baseline":0,
        })
        self.assertFalse(result["intervention_observed"])
        self.assertFalse(result["safety_screen_passed"])
        self.assertFalse(result["comfort_screen_passed"])


if __name__=="__main__":
    unittest.main()
