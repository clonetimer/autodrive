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

    def test_recorder_includes_latest_unappended_frame(self):
        from scene_record import SceneRecorder
        from unittest.mock import Mock, patch
        recorder = SceneRecorder.__new__(SceneRecorder)
        recorder.world = Mock()
        recorder.current = dict(frames=self.frames[:-1])
        recorder.req = dict(profile=dict(speed=10.))
        recorder.ablation = "conditional"
        recorder.lc3 = Mock(state="change_left",target_lane_id=["B"],origin_lane_id=["A"])
        recorder.lc3.update.return_value = self.frames[-1]["lane_change_lc3_candidate"]
        recorder.lc3_gate = Mock(longitudinal_assist=False)
        recorder.origin_predecessor = None
        recorder.lc3.return_available = False
        recorder.lc3.last_completed_origin_lane_id = None
        recorder.lc3.last_completed_target_lane_id = None
        with patch("scene_record.select_lc3_tracking_reference",return_value=(None,{})):
            recorder._observe_maneuver(self.frames[-1], True)
        self.assertAlmostEqual(recorder.lc3_gate.observe.call_args.args[0]["recovery_weight"],.5)
