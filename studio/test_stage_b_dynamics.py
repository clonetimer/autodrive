import unittest
from audit_stage_b_dynamics import summarize_frames, summarize_actor_association


def frame(t, x, speed, yaw=0.0, completion=None, pedal=0.2, hazard=False):
    # MetaDrive records a moving local route horizon whose origin follows ego.
    value={"time":t,"ego":{"x":x,"y":0.0,"speed":speed,"yaw":yaw},
           "route":[[x-12.0,0.0],[x+88.0,0.0]],"action":[0.0,pedal],
           "hazard_response_pre_step":{"applied":hazard}}
    if completion is not None:
        value["route_completion"]=completion
    return value


class StageBDynamicsTests(unittest.TestCase):
    def test_world_path_length_speed_acceleration_and_jerk_are_measured(self):
        rows=[frame(0.0,0.0,2.0,completion=0.0),
              frame(0.5,1.25,3.0,completion=0.1),
              frame(1.0,3.0,4.0,completion=0.2,hazard=True)]
        result=summarize_frames(rows)
        self.assertAlmostEqual(result["ego_path_length_m"],3.0)
        self.assertAlmostEqual(result["route_completion_delta"],0.2)
        self.assertAlmostEqual(result["mean_speed_mps"],3.0)
        self.assertAlmostEqual(result["median_speed_mps"],3.0)
        self.assertAlmostEqual(result["mean_acceleration_mps2"],2.0)
        self.assertAlmostEqual(result["rms_longitudinal_jerk_mps3"],0.0)
        self.assertEqual(result["hazard_intervention_steps"],1)

    def test_time_to_ten_metres_uses_world_displacement_not_local_route_station(self):
        rows=[frame(0.0,0.0,5.0),frame(1.0,5.0,5.0),frame(2.0,10.5,5.0)]
        result=summarize_frames(rows)
        self.assertAlmostEqual(result["time_to_10m_travel_s"],2.0)
        self.assertAlmostEqual(result["ego_path_length_m"],10.5)

    def test_normalized_pedal_is_not_acceleration(self):
        rows=[frame(0.0,0.0,2.0,pedal=0.9),frame(1.0,2.0,2.0,pedal=-1.0)]
        result=summarize_frames(rows)
        self.assertAlmostEqual(result["mean_acceleration_mps2"],0.0)
        self.assertIsNone(result["rms_longitudinal_jerk_mps3"])

    def test_missing_route_completion_is_unavailable_not_zero(self):
        result=summarize_frames([frame(0.0,0.0,2.0),frame(1.0,2.0,2.0)])
        self.assertIsNone(result["route_completion_delta"])

    def test_non_monotonic_time_rejected(self):
        with self.assertRaises(ValueError):
            summarize_frames([frame(1.0,0.0,2.0),frame(1.0,1.0,2.0)])


    def test_actor_assignment_coverage_reports_unmatched_exact_lane_actors(self):
        rows=[frame(0.0,0.0,2.0),frame(1.0,1.0,2.0)]
        for row in rows:
            row["lane_topology"]={"status":"available",
                "left":{"lane_id":["road","left",0],"assigned_vehicle_ids":[]},
                "right":None}
            row["native_traffic_diagnostic"]={"native_traffic_lanes":[
                {"vehicle_id":"cut-in-1","lane_id":["road","left",0]}]}
            row["lane_change_observation_v5"]={"left":{"observed_same_lane_actor_count":0}}
        result=summarize_actor_association(rows)
        self.assertEqual(result["left"]["unmatched_raw_actor_samples"],2)
        self.assertEqual(result["left"]["unmatched_actor_frames"],2)
        self.assertEqual(result["right"]["no_adjacent_lane_frames"],2)

    def test_actor_assignment_missing_data_is_unknown_not_empty(self):
        rows=[frame(0.0,0.0,2.0),frame(1.0,1.0,2.0)]
        result=summarize_actor_association(rows)
        self.assertEqual(result["topology_unknown_frames"],2)
        self.assertEqual(result["native_inventory_unknown_frames"],2)
        self.assertEqual(result["left"]["unknown_frames"],2)
        self.assertEqual(result["left"]["no_adjacent_lane_frames"],0)

    def test_missing_nonfinite_speed_rejected(self):
        with self.assertRaises(ValueError):
            summarize_frames([frame(0.0,0.0,2.0),frame(1.0,1.0,float("nan"))])


if __name__=="__main__":
    unittest.main()
