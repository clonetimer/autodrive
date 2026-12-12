"""Regression cases from Stage B 48845431132, using synthetic lane IDs."""
import unittest

from lane_change_action_adapter import adapt_metadrive_action, assist_front_screen


class AssistFrontScreenTests(unittest.TestCase):
    def setUp(self):
        self.current=["a","b","0"]
        self.target=["a","b","1"]
        self.obs={"status":"measured","route_end":False,
                  "current_lane":{"lane_id":self.current,"connected_next_lane_ids":[["b","c","2"]]},
                  "right":{"lane_id":self.target,"connected_next_lane_ids":[["b","c","3"]]}}
        self.actor={"lane_id":["b","c",3],"longitudinal_m":16.42,
                    "longitudinal_clearance_m":11.672,"longitudinal_closing_speed_mps":1.92}
        self.front={"net_gap_m":17.9066,"closing_speed_mps":6.188,"ttc_s":2.8936}
        self.frame={"lane_change_observation_v5":self.obs,
                    "lane_change_candidates":{"current":{"status":"measured","lane_id":self.current,
                                                         "front":self.front}},
                    "native_traffic_diagnostic":{"native_traffic_count":1},
                    "dynamic_cut_in_shadow":{"actors":[self.actor]}}

    def screen(self):
        return assist_front_screen(self.frame,self.target)

    def test_current_closing_lead_preserves_braking_even_before_gap_threshold(self):
        self.actor["lane_id"]=["b","c",1]  # Same ordinal, different lane successor.
        screen=self.screen()
        self.assertTrue(screen["clear"])
        self.assertTrue(screen["closing_current"])
        r={"schema":"r1_lane_change_lc3_candidate_v1","state":"change_right",
           "steering_candidate":-.35,"actuator_execution":"not_executed","target_lane_id":self.target,
           "current_lane_id":self.current,"target_gap_acceptable":True,
           "target_gap_measurements_complete":True,"ego_speed_mps":7.808,
           "target_speed_mps":10.0,"hazard_clear":True,"assist_front_screen":screen}
        action,meta=adapt_metadrive_action([-.016,-.289],r,enabled=True,steering_sign=1,
            steering_blend=.45,longitudinal_assist=True)
        self.assertEqual(action[1],-.289)
        self.assertNotEqual(action[0],-.016)
        self.assertEqual(meta["longitudinal_assist_reason"],"closing_current_preserve_braking")
        for key,bad in (("net_gap_m",14.84),("ttc_s",2.43),("ttc_s",None),
                        ("net_gap_m",float("nan")),("closing_speed_mps",True)):
            with self.subTest(key=key):
                saved=self.front[key]
                self.front[key]=bad
                self.assertFalse(self.screen()["clear"])
                self.front[key]=saved

    def test_successor_veto_uses_full_verified_lane_identity(self):
        self.assertEqual(self.screen()["reason"],"target_successor_gap")
        self.actor["lane_id"]=["b","c",2]
        self.assertEqual(self.screen()["reason"],"current_successor_gap")
        self.actor.update(longitudinal_m=25.,longitudinal_clearance_m=20.,
                          longitudinal_closing_speed_mps=10.)
        self.assertEqual(self.screen()["reason"],"current_successor_ttc")
        self.actor["longitudinal_closing_speed_mps"]=0.
        self.assertTrue(self.screen()["clear"])

    def test_missing_ambiguous_or_unmeasured_evidence_blocks_support(self):
        self.actor["lane_id"]=["other","road",3]
        self.assertTrue(self.screen()["clear"])
        for ids in (None,[],[["b","c","2"],["b","c","3"]],[None]):
            self.obs["right"]["connected_next_lane_ids"]=ids
            self.assertFalse(self.screen()["clear"])
        self.obs["right"]["connected_next_lane_ids"]=[["b","c","3"]]
        self.frame["native_traffic_diagnostic"]["native_traffic_count"]=2
        self.assertFalse(self.screen()["clear"])
        self.frame["native_traffic_diagnostic"]["native_traffic_count"]=1
        self.actor["lane_id"]=None
        self.assertFalse(self.screen()["clear"])


if __name__=="__main__":
    unittest.main()
