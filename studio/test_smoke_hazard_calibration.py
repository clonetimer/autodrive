import unittest

from smoke_hazard_calibration import (classify_candidate, calibration_gate_failure,
    pairing_mismatches, exposure_status, SCENE, MAX_STEPS)


class HazardCalibrationScreenTests(unittest.TestCase):
    def test_step_114_exposure_uses_the_exact_smoke_profile(self):
        self.assertEqual(SCENE,{"scene":"intersection_yield","seed":58002,
                               "traffic_density":0.08,"target_speed":8.5})
        self.assertEqual(MAX_STEPS,300)

    def test_first_action_and_ego_pairing_are_both_required(self):
        baseline={"initial_ego":dict(x=5.004458,y=3.5,yaw=0.,speed=.185779),
                  "first_model_action":[.0023,.667656]}
        arms={"frozen_baseline":baseline,"matched":dict(baseline),
              "changed_pedal":{**baseline,"first_model_action":[.0019,.691306]},
              "changed_speed":{**baseline,"initial_ego":{**baseline["initial_ego"],"speed":.192359}}}
        self.assertEqual(pairing_mismatches(arms),["changed_pedal","changed_speed"])
        self.assertTrue(calibration_gate_failure({"same_initial_state":False,
            "hazard_exposure_status":"not_exercised_no_measured_conflict"}))

    def test_measured_conflict_without_action_is_not_an_empty_scene(self):
        status=exposure_status({"candidate":{"conflict_steps":2,"hazard_applied_steps":0}})
        self.assertEqual(status,"measured_conflict_no_intervention")
        self.assertTrue(calibration_gate_failure({"hazard_exposure_status":status}))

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
