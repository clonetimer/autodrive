import unittest
from r2_coordination import recovery_weight, coordinate
from lane_change_controller import LC3Config


class ConditionalTests(unittest.TestCase):
    def setUp(self):
        self.frames = [dict(action=[0.,.08], ego=dict(speed=i*.05),
                            hazard_response_pre_step=dict(applied=False),
                            lane_change_lc3_candidate=dict(state="change_left",target_lane_id=["B"]))
                       for i in range(6)]

    def test_history(self):
        self.assertEqual(recovery_weight(self.frames[1:],.1),0.)
        self.assertAlmostEqual(recovery_weight(self.frames,.1),.5)

    def test_braking(self):
        self.frames[3]["action"][1]=-.1
        self.assertEqual(recovery_weight(self.frames,.1),0.)

    def test_hazard(self):
        self.frames[2]["hazard_response_pre_step"]["applied"]=True
        self.assertEqual(recovery_weight(self.frames,.1),0.)

    def test_deceleration(self):
        self.frames[-1]["ego"]["speed"]=.12
        self.assertEqual(recovery_weight(self.frames,.1),0.)

    def test_boundary(self):
        self.frames[0]["lane_change_lc3_candidate"]["target_lane_id"]=["A"]
        self.assertEqual(recovery_weight(self.frames,.1),0.)

    def test_blend(self):
        r=dict(state="change_left",current_lane_id=["A"],target_lane_id=["B"],hazard_clear=True,
               ego_speed_mps=.25,elapsed_s=2.,target_speed_mps=10.,tracking_errors=dict(lateral_error_m=3.))
        for w,expected in [(0.,16.5),(.5,12.75),(1.,9.)]:
            r["recovery_weight"]=w
            result,pedal=coordinate(r,dict(length_m=16.5,slope=0.,steering=.2),.08,
                                    {},LC3Config(max_duration_s=10.),.1,"conditional")
            self.assertEqual(result["length_m"],expected)
            self.assertEqual(pedal,.08)
