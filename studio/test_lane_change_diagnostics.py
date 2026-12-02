import unittest
from lane_change_diagnostics import diagnose_neighbors

class LaneChangeDiagnosticTests(unittest.TestCase):
    def setUp(self):
        self.ego={"id":"ego","x":0.0,"y":0.0,"yaw":0.0,"speed":10.0,"length":4.5}
    def actor(self,id,x,y,speed,length=4.5,yaw=0.0):
        return {"id":id,"x":x,"y":y,"yaw":yaw,"speed":speed,"length":length,"width":1.8}
    def test_left_front_and_rear_gaps_and_ttc(self):
        result=diagnose_neighbors({**self.ego,"lane_offset_m":0.0},
            [self.actor("left-front",18,3.6,5),self.actor("left-rear",-16,3.6,15)],3.6)
        left=result["left"]
        self.assertEqual(left["classification"],"adjacent_lateral_band_proxy")
        self.assertAlmostEqual(left["front_gap_m"],13.5)
        self.assertAlmostEqual(left["rear_gap_m"],11.5)
        self.assertAlmostEqual(left["front_ttc_s"],2.7)
        self.assertAlmostEqual(left["rear_ttc_s"],2.3)
        self.assertIsNone(result["right"]["front_gap_m"])
    def test_right_lane_uses_ego_heading_frame(self):
        ego={**self.ego,"yaw":1.5707963267948966,"lane_offset_m":0.0}
        actor={"id":"right-front","x":3.6,"y":18.0,"yaw":1.5707963267948966,
               "speed":5.0,"length":4.5,"width":1.8}
        result=diagnose_neighbors(ego,[actor],3.6)
        self.assertEqual(result["right"]["front_vehicle_id"],"right-front")
    def test_no_actor_and_no_closing_speed_have_no_ttc(self):
        result=diagnose_neighbors({**self.ego,"lane_offset_m":0.0},
            [self.actor("left-front",20,3.6,12)],3.6)
        self.assertIsNone(result["left"]["front_ttc_s"])
        self.assertIsNone(result["right"]["front_vehicle_id"])
    def test_ttc_uses_ego_frame_velocity_projection_on_heading_mismatch(self):
        # Equal speed magnitudes do not imply zero closing speed when headings differ.
        actor=self.actor("left-front",20.0,3.6,10.0,yaw=0.2)
        result=diagnose_neighbors({**self.ego,"lane_offset_m":0.0},[actor],3.6)
        closing=10.0-10.0*__import__("math").cos(0.2)
        expected_gap=20.0-(4.5+4.5)/2
        self.assertAlmostEqual(result["left"]["front_closing_speed_mps"],closing)
        self.assertAlmostEqual(result["left"]["front_ttc_s"],expected_gap/closing)

    def test_invalid_lane_width_rejected(self):
        with self.assertRaises(ValueError):
            diagnose_neighbors({**self.ego,"lane_offset_m":0.0},[],2.0)

if __name__=="__main__":unittest.main()
