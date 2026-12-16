import unittest
from lane_change_controller import LC3Config
from r2_window import predict, project


class WindowTests(unittest.TestCase):
    def setUp(self):
        self.lane = dict(lane_id="B", status="measured", ego_speed_along_lane_mps=6.,
                         front=None, rear=None)
        self.obs = dict(lane_id="B", connected_next_lane_ids=["C"],
                        field_validity=dict(front=False, rear=False))
        self.actors = []
        self.frame = dict(lane_change_candidates=dict(right=self.lane),
                          lane_change_observation_v5=dict(right=self.obs),
                          dynamic_cut_in_shadow=dict(actors=self.actors),
                          native_traffic_diagnostic=dict(native_traffic_count=0))

    def run_window(self, advice="both_cover"):
        return predict(self.frame, "right", "B", dict(advice=advice, reference_m=18.),
                       LC3Config(max_duration_s=10.), .1)

    def test_gap_boundary(self):
        self.assertFalse(project("front", 25., 2., 5.)["blocked"])
        self.assertTrue(project("front", 25., 2., 5.1)["blocked"])

    def test_rear_ttc_can_bind_before_gap(self):
        item = project("rear", 50., 10., 2.)
        self.assertTrue(item["blocked"])
        self.assertEqual(item["window_s"], 1.)
        self.assertEqual(item["end_ttc_s"], 3.)

    def test_diverging(self):
        self.assertFalse(project("rear", 17., -3., 10.)["blocked"])
        self.assertIsNone(project("front", 20., float("nan"), 10.))

    def test_longitudinal_constraint(self):
        self.lane["front"] = dict(net_gap_m=25., closing_speed_mps=2.)
        self.obs["field_validity"]["front"] = True
        self.assertFalse(self.run_window()["blocked"])
        self.assertTrue(self.run_window("lead_limited")["blocked"])

    def test_successor(self):
        self.actors.append(dict(lane_id="C", longitudinal_m=24., longitudinal_clearance_m=20.,
                                longitudinal_closing_speed_mps=4.))
        self.frame["native_traffic_diagnostic"]["native_traffic_count"] = 1
        self.assertTrue(self.run_window()["blocked"])
        self.obs["connected_next_lane_ids"].append("D")
        self.assertFalse(self.run_window()["blocked"])
        self.assertIn("successor", self.run_window()["missing"])

    def test_rear_and_missing_identity(self):
        self.lane["rear"] = dict(net_gap_m=24., closing_speed_mps=3.)
        self.obs["field_validity"]["rear"] = True
        self.assertTrue(self.run_window()["blocked"])
        self.obs["lane_id"] = "A"
        self.assertTrue(self.run_window()["missing"])
        self.assertFalse(self.run_window()["blocked"])

    def test_numeric_lane_and_crossing(self):
        self.frame["lane_change_observation_v5"]["current_lane"] = dict(lane_id=["A","B","0"])
        self.actors.append(dict(lane_id=["A","B",0], longitudinal_m=17., lateral_m=-.5,
                                lateral_closing_speed_mps=-1., longitudinal_clearance_m=12.,
                                longitudinal_closing_speed_mps=2.))
        self.frame["native_traffic_diagnostic"]["native_traffic_count"] = 1
        def result(offset):
            return predict(self.frame, "right", "B", dict(advice="both_cover",reference_m=18.),
                           LC3Config(max_duration_s=10.), .1, offset)
        self.assertTrue(result(-3.5)["blocked"])
        self.assertFalse(result(3.5)["blocked"])
        self.actors[0]["lateral_closing_speed_mps"] = 1.
        self.assertFalse(result(-3.5)["blocked"])
