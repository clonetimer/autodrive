import unittest

from smoke_directional_scenario_discovery import analyze_episode, SEEDS, SCENARIOS


class DirectionalDiscoveryTests(unittest.TestCase):
    def test_directional_discovery_uses_predeclared_contiguous_seed_window(self):
        self.assertEqual(SEEDS,(58003,58004,58005,58006,58007,58008))
        self.assertEqual(len(SCENARIOS),3)
        self.assertEqual(len(set(SEEDS)),len(SEEDS))

    def test_counts_left_and_right_candidates_without_claiming_execution(self):
        data={"episodes":[{"frames":[
            {"step":10,"lane_change_observation_v5":{
                "status":"measured",
                "left":{"availability":"candidate"},
                "right":{"availability":"candidate"}},
             "lane_change_decision_lc2":{"candidates":{
                "left":{"eligible":True,"reason_codes":[]},
                "right":{"eligible":False,"reason_codes":["rear_gap_below_screening_threshold"]}}},
             "lc3_pre_step":{"applied_before_world_step":False}},
            {"step":11,"lane_change_observation_v5":{
                "status":"measured",
                "left":{"availability":"candidate"},
                "right":{"availability":"candidate"}},
             "lane_change_decision_lc2":{"candidates":{
                "left":{"eligible":False,"reason_codes":["insufficient_speed_gain"]},
                "right":{"eligible":True,"reason_codes":[]}}},
             "lc3_pre_step":{"applied_before_world_step":False}},
        ]}]}
        result=analyze_episode(data)
        self.assertEqual(result["measured_frames"],2)
        self.assertEqual(result["left_candidate_frames"],2)
        self.assertEqual(result["right_candidate_frames"],2)
        self.assertEqual(result["left_eligible_frames"],1)
        self.assertEqual(result["right_eligible_frames"],1)
        self.assertEqual(result["first_left_eligible_step"],10)
        self.assertEqual(result["first_right_eligible_step"],11)
        self.assertEqual(result["lc3_applied_steps"],0)

    def test_unknown_observation_is_not_counted_as_eligible(self):
        data={"episodes":[{"frames":[
            {"step":1,"lane_change_observation_v5":{"status":"unavailable"},
             "lane_change_decision_lc2":{"action":"keep","candidates":{}},
             "lc3_pre_step":{"applied_before_world_step":False}}
        ]}]}
        result=analyze_episode(data)
        self.assertEqual(result["measured_frames"],0)
        self.assertEqual(result["left_eligible_frames"],0)
        self.assertEqual(result["right_eligible_frames"],0)

    def test_missing_episode_or_frames_fails(self):
        for data in ({},{"episodes":[]},{"episodes":[{"frames":[]}]}):
            with self.assertRaises(ValueError):
                analyze_episode(data)


if __name__=="__main__":
    unittest.main()
