"""Stage B audit evaluates the enhanced candidate and preserves the LC-3-only negative control."""
import unittest
from audit_lc3_completion import audit


def event(to, reason):
    return {"to": to, "reason": reason, "from": "keep", "step": 10}


def run(seed=58001, events=None, collisions=0, out=0, hazard_steps=0):
    return {
        "seed": seed,
        "applied_lc3_steps": 43,
        "applied_hazard_response_steps": hazard_steps,
        "collisions": collisions,
        "out_of_road": out,
        "lc3_transitions": events or [],
    }


def pair(negative_events=None, enhanced_events=None, *,
         negative_collisions=0, enhanced_collisions=0,
         baseline_collisions=0, enhanced_out=0, hazard_steps=43):
    return {
        "request": {"scene": "dense_progress"},
        "baseline": {"collisions": baseline_collisions, "out_of_road": 0},
        "lc3_enabled": run(events=negative_events, collisions=negative_collisions),
        "hazard_response": run(events=enhanced_events, collisions=enhanced_collisions,
                               out=enhanced_out, hazard_steps=hazard_steps),
    }


class CompletionAuditTests(unittest.TestCase):
    def test_enhanced_candidate_passes_while_lc3_only_negative_control_regresses(self):
        report = audit({"schema": "r1_studio_lc3_pre_step_paired_smoke_v2", "pairs": [pair(
            negative_events=[event("change_left", "lc2_candidate_selected"),
                             event("keep", "target_lane_stable_completion")],
            enhanced_events=[event("change_left", "lc2_candidate_selected"),
                             event("keep", "target_lane_stable_completion")],
            negative_collisions=1, enhanced_collisions=0, baseline_collisions=0,
        )]})
        self.assertTrue(report["passed"])
        self.assertEqual(report["negative_control_safety_regressions"], 1)
        self.assertFalse(report["candidate_safety_regression"])
        self.assertEqual(report["evaluated_arm"], "lc3_plus_hazard")

    def test_missing_enhanced_arm_fails_closed(self):
        value = pair(enhanced_events=[event("change_left", "lc2_candidate_selected"),
                                      event("keep", "target_lane_stable_completion")])
        value.pop("hazard_response")
        report = audit({"schema": "r1_studio_lc3_pre_step_paired_smoke_v2", "pairs": [value]})
        self.assertFalse(report["passed"])
        self.assertEqual(report["missing_enhanced_arms"], 1)

    def test_lane_entry_without_stable_completion_fails(self):
        report = audit({"schema": "r1_studio_lc3_pre_step_paired_smoke_v2", "pairs": [pair(
            enhanced_events=[event("change_left", "lc2_candidate_selected"),
                             event("keep", "target_lane_no_longer_available")],
        )]})
        self.assertFalse(report["passed"])
        self.assertEqual(report["stable_completions"], 0)
        self.assertEqual(report["tracking_drops"], 1)

    def test_candidate_collision_regression_fails(self):
        report = audit({"schema": "r1_studio_lc3_pre_step_paired_smoke_v2", "pairs": [pair(
            enhanced_events=[event("change_left", "lc2_candidate_selected"),
                             event("keep", "target_lane_stable_completion")],
            enhanced_collisions=1,
        )]})
        self.assertFalse(report["passed"])
        self.assertTrue(report["candidate_safety_regression"])

    def test_offroad_regression_fails_despite_completion(self):
        report = audit({"schema": "r1_studio_lc3_pre_step_paired_smoke_v2", "pairs": [pair(
            enhanced_events=[event("change_left", "lc2_candidate_selected"),
                             event("keep", "target_lane_stable_completion")],
            enhanced_out=1,
        )]})
        self.assertFalse(report["passed"])
        self.assertTrue(report["candidate_safety_regression"])

    def test_safe_return_does_not_count_as_target_completion(self):
        report = audit({"schema": "r1_studio_lc3_pre_step_paired_smoke_v2", "pairs": [pair(
            enhanced_events=[event("change_right", "lc2_candidate_selected"),
                             event("return", "maneuver_timeout"),
                             event("keep", "returned_to_origin_lane")],
        )]})
        self.assertFalse(report["passed"])
        self.assertEqual(report["safe_returns"], 1)

    def test_zero_hazard_steps_fails(self):
        report = audit({"schema": "r1_studio_lc3_pre_step_paired_smoke_v2", "pairs": [pair(
            enhanced_events=[event("change_left", "lc2_candidate_selected"),
                             event("keep", "target_lane_stable_completion")],
            hazard_steps=0,
        )]})
        self.assertFalse(report["passed"])


if __name__ == "__main__":
    unittest.main()
