import unittest

from smoke_directional_paired_replay import select_directional_leads, summarize_directional_evidence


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
