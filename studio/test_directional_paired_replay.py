import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch
import smoke_directional_paired_replay as replay

from smoke_directional_paired_replay import (select_directional_leads, summarize_directional_evidence,
    extend_replay_request, DIRECTIONAL_STEERING_BLEND, DIRECTIONAL_MAX_DURATION_S)


def row(scene,seed,left,right):
    return {"scene":scene,"seed":seed,"request":{"profile":{"seeds":[seed]}},
            "summary":{"left_eligible_frames":left,"right_eligible_frames":right}}


def attempt(side,origin,target):
    return {"to":"change_"+side,"reason":"lc2_candidate_selected",
            "origin_lane_id":origin,"target_lane_id":target}


class DirectionalPairedReplayTests(unittest.TestCase):
    def test_selects_strongest_seed_per_direction_deterministically(self):
        discovery={"schema":"r1_stage_b_directional_scenario_discovery_v1",
                   "runs":[row("ramp_merge",58003,4,2),
                           row("dense_progress",58004,8,0),
                           row("intersection_yield",58005,1,9)]}
        selected=select_directional_leads(discovery)
        self.assertEqual(selected["left"]["scene"],"dense_progress")
        self.assertEqual(selected["right"]["scene"],"intersection_yield")

    def test_tie_breaks_by_scene_then_seed(self):
        discovery={"schema":"r1_stage_b_directional_scenario_discovery_v1",
                   "runs":[row("ramp_merge",58004,5,0),
                           row("dense_progress",58005,5,0),
                           row("dense_progress",58003,5,0)]}
        selected=select_directional_leads(discovery)
        self.assertEqual(selected["left"]["scene"],"dense_progress")
        self.assertEqual(selected["left"]["seed"],58003)
        self.assertNotIn("right",selected)

    def test_directional_sensitivity_blend_is_predeclared_and_bounded(self):
        self.assertEqual(DIRECTIONAL_STEERING_BLEND,0.45)
        self.assertEqual(DIRECTIONAL_MAX_DURATION_S,10.0)
        self.assertGreater(DIRECTIONAL_STEERING_BLEND,0.0)
        self.assertLessEqual(DIRECTIONAL_STEERING_BLEND,1.0)

    def test_paired_replay_extends_horizon_without_changing_seed_or_scene(self):
        from contract import custom_request
        source=custom_request("101","dense_progress",traffic_density=0.28,
            target_speed=10.0,max_steps=300,seed_start=58006,episode_count=1)
        selected={"scene":"dense_progress","seed":58006,"request":source}
        replay=extend_replay_request(selected)
        self.assertEqual(replay["scene"],"dense_progress")
        self.assertEqual(replay["profile"]["seeds"],[58006])
        self.assertEqual(replay["profile"]["steps"],420)
        self.assertEqual(replay["parameters"]["traffic_density"],0.28)
        self.assertEqual(replay["parameters"]["target_speed"],10.0)
        self.assertEqual(replay["evaluation_class"],"exploratory_noncanonical")

    def test_no_eligible_direction_returns_empty_selection(self):
        discovery={"schema":"r1_stage_b_directional_scenario_discovery_v1",
                   "runs":[row("ramp_merge",58003,0,0)]}
        self.assertEqual(select_directional_leads(discovery),{})

    def test_directional_round_trip_requires_applied_actions_and_lane_identity(self):
        events=[
            attempt("right",["A","B",0],["A","B",1]),
            {"reason":"target_lane_stable_completion","stable_frames":8,
             "origin_lane_id":["A","B",0],"target_lane_id":["A","B",1]},
            {"reason":"returned_to_origin_lane","from":"return","stable_frames":8,
             "origin_lane_id":["A","B",0],"target_lane_id":["A","B",0]},
        ]
        applied=[{"lc3_state":"change_right"},{"lc3_state":"return"}]
        base={"collisions":0,"out_of_road":0}
        candidate={"collisions":0,"out_of_road":0}
        result=summarize_directional_evidence("right",events,applied,base,candidate)
        self.assertTrue(result["directional_round_trip_candidate"])
        self.assertEqual(result["applied_direction_steps"],1)
        self.assertEqual(result["verified_stable_returns"],1)

    def test_control_trace_exposes_yaw_speed_and_lateral_progress(self):
        events=[attempt("right","L0","R0")]
        applied=[
            {"lc3_state":"change_right","steering_blend":.65,
             "applied_action":[-.2,.3],"ego":{"yaw":-.1,"speed":6.0},
             "tracking_errors":{"lateral_error_m":-3.0},"lane_offset_m":.5},
            {"lc3_state":"change_right","steering_blend":.65,
             "applied_action":[-.1,.4],"ego":{"yaw":-.2,"speed":4.0},
             "tracking_errors":{"lateral_error_m":-2.0},"lane_offset_m":1.5,
             "longitudinal_assist_applied":True,"longitudinal_assist_reason":"gap_and_shadow_clear_speed_support",
             "original_longitudinal":-.2,"final_longitudinal":.08},
            {"lc3_state":"return","steering_blend":.65,
             "applied_action":[.1,.4],"ego":{"yaw":.05,"speed":5.0},
             "tracking_errors":{"lateral_error_m":.2},"lane_offset_m":.1},
        ]
        base={"collisions":0,"out_of_road":0}
        result=summarize_directional_evidence("right",events,applied,base,base)
        self.assertEqual(result["direction_control_trace"]["frames"],2)
        self.assertEqual(result["direction_control_trace"]["longitudinal_assist_steps"],1)
        self.assertEqual(result["direction_control_trace"]["original_pedal_range"],[-.2,-.2])
        self.assertEqual(result["direction_control_trace"]["final_pedal_range"],[.08,.08])
        self.assertAlmostEqual(result["direction_control_trace"]["max_longitudinal_pedal_uplift"],.28)
        self.assertAlmostEqual(result["direction_control_trace"]["max_abs_yaw_rad"],.2)
        self.assertAlmostEqual(result["direction_control_trace"]["min_speed_mps"],4.0)
        self.assertAlmostEqual(result["direction_control_trace"]["lateral_error_end_m"],-2.0)
        self.assertEqual(result["return_control_trace"]["frames"],1)

    def test_transition_labels_without_applied_steering_do_not_pass(self):
        events=[
            attempt("right","L0","R0"),
            {"reason":"target_lane_stable_completion","stable_frames":8,
             "origin_lane_id":"L0","target_lane_id":"R0"},
            {"reason":"returned_to_origin_lane","from":"return","stable_frames":8,
             "origin_lane_id":"L0","target_lane_id":"L0"},
        ]
        base={"collisions":0,"out_of_road":0}
        result=summarize_directional_evidence("right",events,[],base,base)
        self.assertFalse(result["directional_round_trip_candidate"])

    def test_return_to_wrong_lane_does_not_count(self):
        events=[
            attempt("right","L0","R0"),
            {"reason":"target_lane_stable_completion","stable_frames":8,
             "origin_lane_id":"L0","target_lane_id":"R0"},
            {"reason":"returned_to_origin_lane","from":"return","stable_frames":8,
             "origin_lane_id":"L0","target_lane_id":"L1"},
        ]
        applied=[{"lc3_state":"change_right"},{"lc3_state":"return"}]
        base={"collisions":0,"out_of_road":0}
        result=summarize_directional_evidence("right",events,applied,base,base)
        self.assertFalse(result["directional_round_trip_candidate"])
        self.assertEqual(result["verified_stable_returns"],0)

    def test_directional_completion_and_return_survive_lane_id_change(self):
        events=[
            attempt("left",["A","B",2],["A","B",1]),
            {"reason":"target_lane_stable_completion","stable_frames":8,
             "origin_lane_id":["B","C",2],"target_lane_id":["B","C",1]},
            {"reason":"returned_to_origin_lane","from":"return","stable_frames":8,
             "origin_lane_id":["B","C",2],"target_lane_id":["B","C",2]},
        ]
        applied=[{"lc3_state":"change_left"},{"lc3_state":"return"}]
        base={"collisions":0,"out_of_road":0}
        result=summarize_directional_evidence("left",events,applied,base,base)
        self.assertTrue(result["directional_round_trip_candidate"])
        self.assertEqual(result["verified_stable_completions"],1)
        self.assertEqual(result["verified_stable_returns"],1)

    def test_wrong_direction_completion_does_not_satisfy_requested_side(self):
        events=[
            attempt("left","L0","L1"),
            {"reason":"target_lane_stable_completion","stable_frames":8,
             "origin_lane_id":"L0","target_lane_id":"L1"},
            {"reason":"returned_to_origin_lane","from":"return","stable_frames":8,
             "origin_lane_id":"L0","target_lane_id":"L0"},
        ]
        applied=[{"lc3_state":"change_right"},{"lc3_state":"return"}]
        base={"collisions":0,"out_of_road":0}
        result=summarize_directional_evidence("right",events,applied,base,base)
        self.assertFalse(result["directional_round_trip_candidate"])
        self.assertEqual(result["verified_stable_completions"],0)

    def test_only_verified_lane_pair_links_can_rebind_a_pending_return(self):
        origin,target=["A","B","2"],["A","B","1"]
        next_origin,next_target=["B","C","1"],["B","C","0"]
        events=[attempt("left",origin,target),
                {"reason":"target_lane_stable_completion","step":263,"stable_frames":8,
                 "origin_lane_id":origin,"target_lane_id":target},
                {"reason":"returned_to_origin_lane","step":360,"from":"return","stable_frames":8,
                 "origin_lane_id":next_origin,"target_lane_id":next_origin}]
        applied=[{"lc3_state":"change_left"},{"lc3_state":"return"}]
        link={"step":301,"applied":True,"last_completed_origin_lane_id":next_origin,
              "last_completed_target_lane_id":next_target,"current_native_lane_id":next_target,
              "previous_lane_links":[{"lane_id":origin,"connected_next_lane_ids":[next_origin]},
                                     {"lane_id":target,"connected_next_lane_ids":[next_target]}]}
        base={"collisions":0,"out_of_road":0}
        def matches(links):
            candidate={**base,"lc3_target_continuations":links}
            return summarize_directional_evidence("left",events,applied,base,candidate)["directional_round_trip_candidate"]
        self.assertTrue(matches([link]))
        for invalid in ([],[{**link,"step":260}],[{**link,"step":361}],
                        [{**link,"applied":False}],[{**link,"current_native_lane_id":["wrong"]}],
                        [{**link,"previous_lane_links":link["previous_lane_links"][:1]}],
                        [{**link,"previous_lane_links":[link["previous_lane_links"][1],
                          {"lane_id":origin,"connected_next_lane_ids":[next_origin,next_target]}]}]):
            self.assertFalse(matches(invalid))

    def test_signed_steering_diagnostic_ignores_neutral_or_missing_sign(self):
        base={"collisions":0,"out_of_road":0}
        applied=[{"lc3_state":"change_right","signed_candidate_steering":signed,
                  "model_action":[model,0.],"applied_action":[final,0.]}
                 for signed,model,final in [(-.22,.25,.037),(.1,-.02,.034),(.0,-.2,-.1),(None,.3,-.1)]]
        trace=summarize_directional_evidence("right",[],applied,base,base)["direction_control_trace"]
        self.assertEqual(trace["signed_steering_steps"],2)
        self.assertEqual(trace["model_opposes_candidate_steps"],2)
        self.assertEqual(trace["applied_opposes_candidate_steps"],1)

    def test_sensitivity_is_a_separate_same_request_comparison(self):
        from contract import custom_request
        request=custom_request("101","dense_progress",traffic_density=.28,
                               target_speed=10.,max_steps=420,seed_start=58007,episode_count=1)
        source=row("dense_progress",58007,0,38)
        baseline={"reset_order":{"input":[0.]*62,"tie_slots":[]},"initial_ego":{"speed":.19},"first_model_action":[.0,.6],"lc3_enabled":False,
                  "applied_lc3_steps":0,"scene_sha256":"baseline","collisions":0,"out_of_road":0}
        def arm(blend):
            return {**baseline,"lc3_enabled":True,"applied_hazard_response_steps":0,
                    "scene_sha256":str(blend),"applied_action_trace":[{"lc3_state":"change_right",
                    "steering_blend":blend,"model_action":[.2,.1],"signed_candidate_steering":-.2,
                    "applied_action":[.2-.4*blend,.1]}]}
        with patch.object(replay,"run_one",side_effect=[arm(.45),arm(.55)]) as simulator:
            primary=replay.run_candidate(None,source,"right",request,baseline,.45)
            probe=replay.run_candidate(None,source,"right",request,baseline,.55)
        ref=arm(.45)
        ref["applied_action_trace"][0]["steering_owner"]="cubic_reference"
        with patch.object(replay,"run_one",return_value=ref) as run:
            extra=replay.run_candidate(None,source,"right",request,baseline,.45,reference_probe=True)
            self.assertEqual(extra["reference_steps"],1)
            self.assertTrue(run.call_args.kwargs["reference_probe"])
            self.assertTrue(extra["candidate_label"].startswith("reference-"))
            self.assertEqual(extra["provenance"],primary["provenance"])
            with self.assertRaises(ValueError):
                replay.run_candidate(None,source,"right",request,baseline,.55,reference_probe=True)
        first,second=simulator.call_args_list
        self.assertNotEqual(first.args[0],second.args[0])
        self.assertEqual(first.args[1:],second.args[1:])
        self.assertEqual({**first.kwargs,"steering_blend":.55},second.kwargs)
        self.assertEqual(primary["direction_control_trace"]["applied_opposes_candidate_steps"],1)
        self.assertEqual(probe["direction_control_trace"]["applied_opposes_candidate_steps"],0)
        self.assertEqual(primary["provenance"],probe["provenance"])
        self.assertEqual(primary["arm_scene_sha256"]["baseline"],probe["arm_scene_sha256"]["baseline"])
        with patch.object(replay,"run_one",return_value=arm(.45)):
            with self.assertRaisesRegex(ValueError,"blend"):
                replay.run_candidate(None,source,"right",request,baseline,.55)
        with patch.object(replay,"run_one",return_value={**arm(.55),"first_model_action":[0.,.5]}):
            with self.assertRaisesRegex(ValueError,"initial"):
                replay.run_candidate(None,source,"right",request,baseline,.55)

    def test_probe_receipt_cannot_replace_primary_result(self):
        baseline={"label":"baseline"}
        primary={"candidate_label":"main","directional_round_trip_candidate":False}
        probe={"candidate_label":"probe","directional_round_trip_candidate":True,
               "safety_regression_vs_baseline":True}
        request={"seed":58007}
        lead=row("dense_progress",58007,0,38)
        with TemporaryDirectory() as work:
            args=SimpleNamespace(workspace=Path(work))
            with patch.object(replay,"run_candidate",return_value=probe) as simulate, \
                    patch.object(replay,"arm_dynamics",side_effect=lambda path,label,req: {"name":label}):
                result=replay.run_steering_probe(args,{"right":lead},{"right":(request,baseline)},
                                                 {"right":primary},{"model":"sha"})
            simulate.assert_called_once_with(args,lead,"right",request,baseline,.55)
            saved=json.loads((args.workspace/"steering_sensitivity.json").read_text(encoding="utf-8"))
        self.assertEqual(result,saved)
        arms=saved["directions"]["right"]
        self.assertFalse(arms["primary"]["directional_round_trip_candidate"])
        self.assertTrue(arms["probe"]["safety_regression_vs_baseline"])
        self.assertEqual(arms["labels"],{"baseline":"baseline","primary":"main","probe":"probe"})
        self.assertEqual(arms["dynamics"]["primary"],{"name":"main"})

    def test_opposition_probe_cannot_replace_or_change_fixed_arms(self):
        request=replay.custom_request("101","dense_progress",traffic_density=.28,target_speed=10.,
                                      max_steps=420,seed_start=58007,episode_count=1)
        source=row("dense_progress",58007,0,38)
        base={"reset_order":{"input":[0.]*62,"tie_slots":[]},"initial_ego":{"speed":.19},"first_model_action":[.0,.6],"lc3_enabled":False,
              "applied_lc3_steps":0,"scene_sha256":"base","collisions":0,"out_of_road":0}
        enabled={**base,"lc3_enabled":True,"applied_hazard_response_steps":0,
                 "scene_sha256":"comparison","applied_action_trace":[
                    {"lc3_state":"change_right","steering_blend":.55,"steering_phase":phase,
                     "step":i,"opposition_limited":i==1,"model_action":[.2,.1],
                     "signed_candidate_steering":-.15,"applied_action":[-.02,.1]}
                    for i,phase in enumerate(("approach","settling"),1)]}
        with patch.object(replay,"run_one",return_value=enabled) as simulate:
            r=replay.run_candidate(None,source,"right",request,base,.55,limit_opposition=True)
            self.assertTrue(simulate.call_args.kwargs["limit_opposition"])
            self.assertTrue(r["candidate_label"].startswith("opposition-"))
            self.assertEqual(r["direction_control_trace"]["opposition_limited_steps"],1)
            self.assertEqual(r["direction_control_trace"]["settling_steps"],1)
            with self.assertRaisesRegex(ValueError,"opposition"):
                replay.run_candidate(None,source,"right",request,base,.45,limit_opposition=True)
            enabled["applied_action_trace"][1]["opposition_limited"]=True
            with self.assertRaisesRegex(ValueError,"opposition"):
                replay.run_candidate(None,source,"right",request,base,.55,limit_opposition=True)

    def test_reset_pair_diagnostic_distinguishes_permutation_from_state_change(self):
        row=[0.]*20+[float(i) for i in range(42)]
        swapped=row[:34]+row[41:48]+row[34:41]+row[48:]
        base={"input":row,"tie_slots":[[3,4]]}
        peer={"input":swapped,"tie_slots":[[3,4]]}
        result=replay.compare_reset_inputs(base,peer)
        self.assertEqual(result["changed_neighbor_slots"],[3,4])
        self.assertTrue(result["same_ego_route"])
        self.assertTrue(result["same_neighbor_multiset"])
        self.assertFalse(result["identical"])
        self.assertTrue(replay.compare_reset_inputs(base,base)["identical"])
        swapped[0]=1.
        swapped[41]=-2.
        other=replay.compare_reset_inputs(base,peer)
        self.assertFalse(other["same_ego_route"])
        self.assertFalse(other["same_neighbor_multiset"])

    def test_unpaired_survey_case_is_preserved_without_maneuver_credit(self):
        source=row("ramp_merge",58005,14,0)
        request=replay.custom_request("101","ramp_merge",traffic_density=.08,target_speed=9.,
                                      max_steps=420,seed_start=58005,episode_count=1)
        base={"reset_order":{"input":[0.]*62,"tie_slots":[]},"initial_ego":{"speed":.19},"first_model_action":[.0,.6],"lc3_enabled":False,
              "applied_lc3_steps":0,"scene_sha256":"base","collisions":0,"out_of_road":0}
        enabled={**base,"lc3_enabled":True,"applied_hazard_response_steps":0,
                 "scene_sha256":"candidate","first_model_action":[.0,.5]}
        with patch.object(replay,"run_one",return_value=enabled):
            r=replay.run_candidate(None,source,"left",request,base,.45,survey=True)
        self.assertFalse(r["paired_initial_state"])
        self.assertEqual(r["invalid_reason"],"paired initial state mismatch")
        self.assertNotIn("verified_stable_completions",r)
        self.assertNotIn("clear_return_steps",r)

    def test_equal_actions_cannot_hide_reset_difference(self):
        source=row("dense_progress",58004,7,0)
        request=replay.custom_request("101","dense_progress",traffic_density=.28,target_speed=10.,
                                      max_steps=420,seed_start=58004,episode_count=1)
        base={"initial_ego":{"speed":.19},"first_model_action":[0.,.6],
              "reset_order":{"input":[0.]*62,"tie_slots":[]}}
        peer={**base,"reset_order":{"input":[0.]*61+[.1],"tie_slots":[]}}
        with patch.object(replay,"run_one",return_value=peer):
            with self.assertRaisesRegex(ValueError,"initial state mismatch"):
                replay.run_candidate(None,source,"left",request,base,.45)

    def test_replay_distinguishes_no_entry_from_zero_settling_distance(self):
        from audit_stage_b_replay import attempts
        def frame(step,state,lane):
            return {"step":step,"speed":1.,"ego":{"x":step,"y":0.},
                    "lane_change_lc3_candidate":{"state":state,"target_lane_id":"target","transitions":[]},
                    "lane_change_observation_v5":{"ego":{"lane_id":lane}},
                    "lc3_pre_step":{"provenance":{}}}
        rows=[frame(1,"change_right","origin"),frame(2,"keep","origin"),
              frame(3,"change_right","origin"),frame(4,"keep","target")]
        first,second=attempts(rows)
        self.assertIsNone(first["settling_distance"])
        self.assertEqual(second["entry"],4)
        self.assertEqual(second["settling_distance"],0.)

    def test_left_survey_keeps_all_eligible_leads_including_no_attempts(self):
        rows=[row("dense_progress",58005,4,0),row("dense_progress",58006,40,0),
              row("dense_progress",58007,0,20),row("ramp_merge",58005,1,0)]
        attempt={"scene":"dense_progress","seed":58006,"verified_stable_completions":1,"paired_initial_state":True,
                 "safety_regression_vs_baseline":False}
        with TemporaryDirectory() as work:
            args=SimpleNamespace(workspace=Path(work))
            with patch.object(replay,"extend_replay_request",return_value={}), \
                    patch.object(replay,"run_one",return_value={"label":"baseline"}), \
                    patch.object(replay,"run_candidate",return_value={"verified_stable_completions":0,"paired_initial_state":True,
                      "safety_regression_vs_baseline":False,"candidate_label":"extra"}) as simulate, \
                    patch.object(replay,"arm_dynamics",return_value={}):
                result=replay.run_left_survey(args,{"runs":rows},
                    {"left":{**attempt,"candidate_label":"original"}},{"model":"hash"})
            self.assertEqual(simulate.call_count,2)
            self.assertEqual([c.args[1] for c in simulate.call_args_list],[rows[0],rows[3]])
            self.assertTrue(all(c.args[5]==.45 for c in simulate.call_args_list))
            self.assertEqual(len(result["pairs"]),3)
            self.assertEqual(sum(r["verified_stable_completions"] for r in result["pairs"]),1)
            self.assertEqual(json.loads((args.workspace/"left_return_survey.json").read_text()),result)

    def test_return_window_intersects_both_actors_and_ttc(self):
        from audit_stage_b_replay import gap_window
        limits=dict(min_front_gap_m=15,min_rear_gap_m=15,min_front_ttc_s=2.5,min_rear_ttc_s=4)
        lane=dict(status="measured",lane_id="origin",front=dict(net_gap_m=11,closing_speed_mps=-2),
                  rear=dict(net_gap_m=40,closing_speed_mps=5))
        f={"lc3_return_decision":dict(side="right",target_lane_id="origin",screening=limits),
           "lane_change_candidates":{"right":lane}}
        self.assertEqual(gap_window(f),dict(overlap=True,opens_s=2.,closes_s=4.))
        lane["rear"]["net_gap_m"]=25
        self.assertEqual(gap_window(f),dict(overlap=False))
        lane["front"]["net_gap_m"]=0
        self.assertIsNone(gap_window(f))
        lane["front"]=None
        lane["lane_id"]="other"
        self.assertIsNone(gap_window(f))

    def test_forecast_uses_only_past_and_keeps_successor_veto(self):
        from audit_stage_b_replay import return_forecast
        history=[dict(step=i,route_completion=.8+(i-361)*.01) for i in range(361,372)]
        history[-1]["lc3_return_decision"]=dict(action="keep",reason_codes=["target_successor_gap"])
        result=return_forecast(history)
        self.assertAlmostEqual(result["eta_to_100pct_s"],1.)
        self.assertAlmostEqual(result["horizon_s"],4.9)
        self.assertIsNone(result["margin_for_full_5s"])
        self.assertEqual(result["live_action"],"keep")
        history[-1]["route_completion"]=.8
        self.assertIsNone(return_forecast(history)["eta_to_100pct_s"])

    def test_timeout_recovery_never_counts_as_planned_return(self):
        from audit_stage_b_replay import return_timing
        f=dict(step=1,success=False,truncated=True,terminated=False,
               lane_change_lc3_candidate=dict(transitions=[dict(reason="maneuver_timeout")]))
        self.assertEqual(return_timing([f])["starts"],[])
        f["lane_change_lc3_candidate"]["transitions"][0]["reason"]="lc2_return_candidate_selected"
        self.assertEqual(return_timing([f])["starts"],[dict(step=1,subsequent_frames=0)])

    def test_collision_regression_is_reported(self):
        base={"collisions":0,"out_of_road":0}
        candidate={"collisions":1,"out_of_road":0}
        result=summarize_directional_evidence("left",[],[],base,candidate)
        self.assertTrue(result["safety_regression_vs_baseline"])

    def test_wrong_schema_and_empty_runs_rejected(self):
        with self.assertRaises(ValueError):
            select_directional_leads({"schema":"wrong","runs":[]})
        with self.assertRaises(ValueError):
            select_directional_leads({"schema":"r1_stage_b_directional_scenario_discovery_v1","runs":[]})


if __name__=="__main__":
    unittest.main()
