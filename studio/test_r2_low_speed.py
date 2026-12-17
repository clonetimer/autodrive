import unittest
from lane_change_controller import LC3Config
from lane_change_action_adapter import cubic_reference
from r2_coordination import coordinate
from r2_low_speed import audit_low_speed


class LowSpeedTests(unittest.TestCase):
    def plan(self, mode, speed):
        r = dict(state="change_left", current_lane_id=["a","b",1], target_lane_id=["a","b",0],
                 tracking_errors=dict(lateral_error_m=3., heading_error_rad=.02),
                 hazard_clear=True, assist_front_screen=dict(clear=True), elapsed_s=1.,
                 target_gap_acceptable=True, target_gap_measurements_complete=True,
                 ego_speed_mps=speed, target_speed_mps=10.)
        meta = dict(original_longitudinal=-.5, longitudinal_assist_applied=True,
                    longitudinal_assist_reason="gap_and_shadow_clear_speed_support")
        ref = cubic_reference(r)
        return ref, coordinate(r, ref, .08, meta, LC3Config(max_duration_s=10.), .1, mode)

    def test_steering_only(self):
        ref, (plan, pedal) = self.plan("steering_only", 1.)
        self.assertLess(plan["length_m"], ref["length_m"])
        self.assertEqual(pedal,.08)

    def test_support_only(self):
        ref, (plan, pedal) = self.plan("support_only", 1.)
        self.assertIs(ref, plan)
        self.assertLess(pedal,.08)

    def test_joint(self):
        self.assertEqual(self.plan("coordinate",1.)[1],
                         (self.plan("steering_only",1.)[1][0],self.plan("support_only",1.)[1][1]))

    def test_previous_frame_speed_and_hazard_priority(self):
        a=dict(time=0,ego=dict(speed=.49),lane_change_lc3_candidate=dict(state="change_left"))
        b=dict(time=.1,ego=dict(speed=.52),action=[0,.08],hazard_response_pre_step=dict(applied=False),
               lc3_pre_step=dict(provenance=dict(longitudinal_assist_applied=True)))
        self.assertAlmostEqual(audit_low_speed([a,b])["mean_dv_dt_mps2"]["support_ceiling"],.3)
        b["hazard_response_pre_step"]["applied"]=True
        self.assertEqual(audit_low_speed([a,b])["counts"],{"hazard_override":1})
