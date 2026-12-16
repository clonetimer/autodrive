import unittest

from audit_lc3_completion import audit


def pair(events, applied=5, out=0,
         applied_states=("change_left","change_right","return","return"),
         lc3_collisions=0, hazard_collisions=0, hazard_out=None,
         include_hazard=True):
    baseline={"collisions":0,"out_of_road":0}
    lc3={"seed":58001,"applied_lc3_steps":applied,
         "collisions":lc3_collisions,"out_of_road":out,
         "applied_action_trace":[{"lc3_state":state} for state in applied_states],
         "lc3_transitions":events}
    candidate={"seed":58001,"applied_lc3_steps":applied,
               "collisions":hazard_collisions,
               "out_of_road":out if hazard_out is None else hazard_out,
               "applied_action_trace":[{"lc3_state":state} for state in applied_states],
               "lc3_transitions":events}
    result={"request":{"scene":"dense_progress"},"baseline":baseline,"lc3_enabled":lc3}
    if include_hazard:
        result["hazard_response"]=candidate
    return result


def event(to, reason, stable_frames=8, target_lane_id=None, origin_lane_id="L0"):
    if target_lane_id is None:
        target_lane_id=origin_lane_id if reason=="returned_to_origin_lane" else ("R1" if to=="change_right" else "L1")
    from_state="return" if reason=="returned_to_origin_lane" else "keep"
    return {"to":to,"reason":reason,"from":from_state,"step":10,
            "stable_frames":stable_frames,"elapsed_s":0.8,
            "origin_lane_id":origin_lane_id,"target_lane_id":target_lane_id}


def directional_row(side,**overrides):
    result={
        "scene":"dense_progress","seed":58005 if side=="left" else 58006,
        "evaluated_arm":"lc3_plus_hazard_response","applied_hazard_response_steps":5,
        "applied_direction_steps":20,"applied_return_steps":12,
        "verified_stable_completions":1,"verified_stable_returns":1,
        "directional_round_trip_candidate":True,
        "safety_regression_vs_baseline":False,"transitions":[],
    }
    result.update(overrides)
    return result


class CompletionAuditTests(unittest.TestCase):
    def test_integrated_gate_requires_safe_left_and_right_round_trips(self):
        receipt={"pairs":[pair([])]}
        replay={"schema":"r1_stage_b_directional_paired_replay_v1",
                "directional_results":{
                    "left":directional_row("left"),
                    "right":directional_row("right")}}
        report=audit(receipt,replay)
        self.assertTrue(report["pre_step_safety_passed"])
        self.assertTrue(report["directional_coverage"]["left"]["passed"])
        self.assertTrue(report["directional_coverage"]["right"]["passed"])
        self.assertTrue(report["passed"])
        self.assertEqual(report["classification"],"integrated_stage_b_gate_not_release_acceptance")

    def test_integrated_gate_fails_when_right_direction_was_not_replayed(self):
        receipt={"pairs":[pair([])]}
        replay={"schema":"r1_stage_b_directional_paired_replay_v1",
                "directional_results":{"left":directional_row("left")}}
        report=audit(receipt,replay)
        self.assertFalse(report["passed"])
        self.assertTrue(report["directional_coverage"]["left"]["passed"])
        self.assertFalse(report["directional_coverage"]["right"]["passed"])

    def test_integrated_gate_rejects_lc3_only_directional_receipt(self):
        receipt={"pairs":[pair([])]}
        left=directional_row("left",evaluated_arm="lc3_only")
        replay={"schema":"r1_stage_b_directional_paired_replay_v1",
                "directional_results":{
                    "left":left,"right":directional_row("right")}}
        report=audit(receipt,replay)
        self.assertFalse(report["passed"])
        self.assertFalse(report["directional_coverage"]["left"]["checks"]["integrated_candidate_arm"])
        self.assertTrue(report["directional_coverage"]["right"]["passed"])

    def test_integrated_gate_fails_on_tracking_drop_even_with_round_trip_labels(self):
        receipt={"pairs":[pair([])]}
        transitions=[{"reason":"origin_lane_tracking_unavailable"}]
        replay={"schema":"r1_stage_b_directional_paired_replay_v1",
                "directional_results":{
                    "left":directional_row("left",transitions=transitions),
                    "right":directional_row("right")}}
        report=audit(receipt,replay)
        self.assertFalse(report["passed"])
        self.assertEqual(report["directional_coverage"]["left"]["tracking_drops"],1)

    def test_integrated_gate_uses_enhanced_arm_for_safety_not_negative_control(self):
        safe_pair=pair([],lc3_collisions=1,hazard_collisions=0)
        receipt={"pairs":[safe_pair]}
        replay={"schema":"r1_stage_b_directional_paired_replay_v1",
                "directional_results":{
                    "left":directional_row("left"),
                    "right":directional_row("right")}}
        report=audit(receipt,replay)
        self.assertTrue(report["passed"])
        self.assertTrue(report["negative_control_safety_regression"])
        self.assertFalse(report["safety_regression"])

    def test_lane_entry_without_stable_completion_fails(self):
        report=audit({"pairs":[pair([event("change_left","lc2_candidate_selected"),
                                      event("keep","target_lane_no_longer_available")])]})
        self.assertFalse(report["passed"])
        self.assertEqual(report["stable_completions"],0)
        self.assertEqual(report["tracking_drops"],1)

    def test_stable_completion_passes_when_no_safety_regression(self):
        report=audit({"pairs":[pair([
            event("change_left","lc2_candidate_selected",target_lane_id="L1",origin_lane_id="L0"),
            event("keep","target_lane_stable_completion",target_lane_id="L1",origin_lane_id="L0"),
            event("return","lc2_return_candidate_selected",target_lane_id="L0",origin_lane_id="L0"),
            event("keep","returned_to_origin_lane",target_lane_id="L0",origin_lane_id="L0"),
            event("change_right","lc2_candidate_selected",target_lane_id="R1",origin_lane_id="L0"),
            event("keep","target_lane_stable_completion",target_lane_id="R1",origin_lane_id="L0"),
            event("return","lc2_return_candidate_selected",target_lane_id="L0",origin_lane_id="L0"),
            event("keep","returned_to_origin_lane",target_lane_id="L0",origin_lane_id="L0"),
        ])]})
        self.assertTrue(report["passed"])
        self.assertEqual(report["stable_completions"],2)
        self.assertEqual(report["verified_8_frame_returns"],2)
        self.assertEqual(report["left_stable_completions"],1)
        self.assertEqual(report["right_stable_completions"],1)
        self.assertEqual(report["evaluated_arm"],"hazard_response")

    def test_lc3_only_negative_control_collision_does_not_veto_safe_enhanced_arm(self):
        events=[
            event("change_left","lc2_candidate_selected",target_lane_id="L1",origin_lane_id="L0"),
            event("keep","target_lane_stable_completion",target_lane_id="L1",origin_lane_id="L0"),
            event("return","lc2_return_candidate_selected",target_lane_id="L0",origin_lane_id="L0"),
            event("keep","returned_to_origin_lane",target_lane_id="L0",origin_lane_id="L0"),
            event("change_right","lc2_candidate_selected",target_lane_id="R1",origin_lane_id="L0"),
            event("keep","target_lane_stable_completion",target_lane_id="R1",origin_lane_id="L0"),
            event("return","lc2_return_candidate_selected",target_lane_id="L0",origin_lane_id="L0"),
            event("keep","returned_to_origin_lane",target_lane_id="L0",origin_lane_id="L0"),
        ]
        report=audit({"pairs":[pair(events,lc3_collisions=1,hazard_collisions=0)]})
        self.assertTrue(report["passed"])
        self.assertFalse(report["safety_regression"])
        self.assertTrue(report["negative_control_safety_regression"])
        self.assertEqual(report["scenes"][0]["negative_control_collisions"],1)

    def test_completion_direction_survives_connected_lane_id_change(self):
        events=[
            event("change_left","lc2_candidate_selected",
                  target_lane_id=["A","B","1"],origin_lane_id=["A","B","2"]),
            event("keep","target_lane_stable_completion",
                  target_lane_id=["B","C","1"],origin_lane_id=["B","C","2"]),
        ]
        report=audit({"pairs":[pair(events)]})
        self.assertEqual(report["verified_8_frame_completions"],1)
        self.assertEqual(report["left_stable_completions"],1)
        self.assertEqual(report["right_stable_completions"],0)

    def test_missing_enhanced_arm_fails_closed(self):
        with self.assertRaisesRegex(ValueError,"missing hazard_response"):
            audit({"pairs":[pair([],include_hazard=False)]})

    def test_completion_without_eight_measured_stable_frames_fails(self):
        report=audit({"pairs":[pair([event("change_left","lc2_candidate_selected"),
                                      event("keep","target_lane_stable_completion",stable_frames=7)])]})
        self.assertFalse(report["passed"])
        self.assertEqual(report["stable_completions"],1)
        self.assertEqual(report["verified_8_frame_completions"],0)

    def test_completion_without_stable_return_fails_stage_b_gate(self):
        report=audit({"pairs":[pair([event("change_left","lc2_candidate_selected"),
                                      event("keep","target_lane_stable_completion")])]})
        self.assertFalse(report["passed"])
        self.assertEqual(report["verified_8_frame_completions"],1)
        self.assertEqual(report["verified_8_frame_returns"],0)

    def test_return_to_wrong_lane_id_is_not_verified(self):
        report=audit({"pairs":[pair([event("change_left","lc2_candidate_selected"),
                                      event("keep","target_lane_stable_completion"),
                                      event("return","lc2_return_candidate_selected"),
                                      event("keep","returned_to_origin_lane",target_lane_id="L2")])]})
        self.assertFalse(report["passed"])
        self.assertEqual(report["safe_returns"],1)
        self.assertEqual(report["verified_8_frame_returns"],0)

    def test_shared_origin_lane_return_is_paired_by_direction_and_order(self):
        events=[
            event("change_left","lc2_candidate_selected",target_lane_id="L1",origin_lane_id="L0"),
            event("keep","target_lane_stable_completion",target_lane_id="L1",origin_lane_id="L0"),
            event("return","lc2_return_candidate_selected",target_lane_id="L0",origin_lane_id="L0"),
            event("keep","returned_to_origin_lane",target_lane_id="L0",origin_lane_id="L0"),
            event("change_right","lc2_candidate_selected",target_lane_id="R1",origin_lane_id="L0"),
            event("keep","target_lane_stable_completion",target_lane_id="R1",origin_lane_id="L0"),
            event("return","lc2_return_candidate_selected",target_lane_id="L0",origin_lane_id="L0"),
            event("keep","returned_to_origin_lane",target_lane_id="L0",origin_lane_id="L0"),
        ]
        report=audit({"pairs":[pair(events)]})
        self.assertTrue(report["passed"])
        self.assertEqual(report["left_stable_returns"],1)
        self.assertEqual(report["right_stable_returns"],1)

    def test_single_return_is_consumed_once_after_latest_completion(self):
        events=[
            event("change_left","lc2_candidate_selected",target_lane_id="L1",origin_lane_id="L0"),
            event("keep","target_lane_stable_completion",target_lane_id="L1",origin_lane_id="L0"),
            event("change_right","lc2_candidate_selected",target_lane_id="R1",origin_lane_id="L0"),
            event("keep","target_lane_stable_completion",target_lane_id="R1",origin_lane_id="L0"),
            event("return","lc2_return_candidate_selected",target_lane_id="L0",origin_lane_id="L0"),
            event("keep","returned_to_origin_lane",target_lane_id="L0",origin_lane_id="L0"),
        ]
        report=audit({"pairs":[pair(events)]})
        self.assertFalse(report["passed"])
        self.assertEqual(report["left_stable_returns"],0)
        self.assertEqual(report["right_stable_returns"],1)

    def test_one_shared_origin_return_cannot_satisfy_both_directions(self):
        events=[
            event("change_left","lc2_candidate_selected",target_lane_id="L1",origin_lane_id="L0"),
            event("keep","target_lane_stable_completion",target_lane_id="L1",origin_lane_id="L0"),
            event("return","lc2_return_candidate_selected",target_lane_id="L0",origin_lane_id="L0"),
            event("keep","returned_to_origin_lane",target_lane_id="L0",origin_lane_id="L0"),
            event("change_right","lc2_candidate_selected",target_lane_id="R1",origin_lane_id="L0"),
            event("keep","target_lane_stable_completion",target_lane_id="R1",origin_lane_id="L0"),
        ]
        report=audit({"pairs":[pair(events)]})
        self.assertFalse(report["passed"])
        self.assertEqual(report["left_stable_returns"],1)
        self.assertEqual(report["right_stable_returns"],0)

    def test_two_direction_returns_require_two_applied_return_steps(self):
        events=[
            event("change_left","lc2_candidate_selected",target_lane_id="L1",origin_lane_id="L0"),
            event("keep","target_lane_stable_completion",target_lane_id="L1",origin_lane_id="L0"),
            event("return","lc2_return_candidate_selected",target_lane_id="L0",origin_lane_id="L0"),
            event("keep","returned_to_origin_lane",target_lane_id="L0",origin_lane_id="L0"),
            event("change_right","lc2_candidate_selected",target_lane_id="R1",origin_lane_id="L0"),
            event("keep","target_lane_stable_completion",target_lane_id="R1",origin_lane_id="L0"),
            event("return","lc2_return_candidate_selected",target_lane_id="L0",origin_lane_id="L0"),
            event("keep","returned_to_origin_lane",target_lane_id="L0",origin_lane_id="L0"),
        ]
        report=audit({"pairs":[pair(events,applied_states=("change_left","change_right","return"))]})
        self.assertFalse(report["passed"])
        self.assertEqual(report["left_stable_returns"],1)
        self.assertEqual(report["right_stable_returns"],1)
        self.assertEqual(report["applied_return_steps"],1)

    def test_left_round_trip_without_right_round_trip_fails(self):
        report=audit({"pairs":[pair([
            event("change_left","lc2_candidate_selected",target_lane_id="L1",origin_lane_id="L0"),
            event("keep","target_lane_stable_completion",target_lane_id="L1",origin_lane_id="L0"),
            event("return","lc2_return_candidate_selected",target_lane_id="L0",origin_lane_id="L0"),
            event("keep","returned_to_origin_lane",target_lane_id="L0",origin_lane_id="L0"),
        ])]})
        self.assertFalse(report["passed"])
        self.assertEqual(report["left_stable_completions"],1)
        self.assertEqual(report["right_stable_completions"],0)

    def test_transition_without_applied_return_steering_fails(self):
        report=audit({"pairs":[pair([event("change_left","lc2_candidate_selected"),
                                      event("keep","target_lane_stable_completion"),
                                      event("return","lc2_return_candidate_selected"),
                                      event("keep","returned_to_origin_lane")],
                                     applied_states=("change_left",))]})
        self.assertFalse(report["passed"])
        self.assertEqual(report["verified_8_frame_returns"],1)
        self.assertEqual(report["applied_return_steps"],0)

    def test_safe_return_does_not_count_as_target_completion(self):
        report=audit({"pairs":[pair([event("change_right","lc2_candidate_selected"),
                                      event("return","lc2_return_candidate_selected"),
                                      event("keep","returned_to_origin_lane")])]})
        self.assertFalse(report["passed"])
        self.assertEqual(report["scenes"][0]["safe_returns"],1)

    def test_offroad_regression_fails_despite_completion(self):
        report=audit({"pairs":[pair([event("change_left","lc2_candidate_selected"),
                                      event("keep","target_lane_stable_completion")],out=1)]})
        self.assertFalse(report["passed"])
        self.assertTrue(report["safety_regression"])


if __name__=="__main__":
    unittest.main()
