import unittest
from lane_change_controller import LC3Config
from r2_reachability import pursuit, entry_report


class ReachabilityTests(unittest.TestCase):
    def plan(self,e,h,v):
        return pursuit(dict(ego_speed_mps=v,tracking_errors=dict(lateral_error_m=e,heading_error_rad=h)))

    def test_direction(self):
        self.assertEqual(self.plan(0,0,10)["steering"],0)
        self.assertLess(self.plan(0,.1,10)["steering"],0)
        self.assertAlmostEqual(self.plan(1,.1,7)["steering"],-self.plan(-1,-.1,7)["steering"])

    def test_limits(self):
        self.assertEqual(self.plan(3,0,0)["steering"],.35)
        self.assertIsNone(self.plan(3,0,float("nan")))
        self.assertIsNone(self.plan(-3,1.5,0))

    def report(self,entry):
        frames=[]
        for i in range(1,12):
            lane="B" if i>=entry else "A"
            event=dict(reason="maneuver_timeout",target_lane_id="B",to="return")
            event["from"]="change_right"
            frames.append(dict(step=i, ego=dict(x=i,y=0,speed=1),
                lane_change_lc3_candidate=dict(target_lane_id="A" if i==11 else "B",
                                              transitions=[event] if i==11 else []),
                lane_change_observation_v5=dict(ego=dict(lane_id=lane)),
                lane_tracking_errors=dict(current=dict(lane_id=lane,lateral_error_m=1.,heading_error_rad=0.)),
                lc3_pre_step=dict(provenance={})))
        return entry_report(frames,dict(start=1,end=11,outcome="timeout"),LC3Config(max_duration_s=1.),.1)

    def test_timeout_origin_not_counted(self):
        self.assertEqual(self.report(12)["outcome"],"no_entry")

    def test_exact_hold_budget(self):
        self.assertEqual(self.report(5)["outcome"],"late_entry")
        self.assertEqual(self.report(4)["outcome"],"not_settled")
        self.assertEqual(self.report(4)["entry"]["distance_m"],3.)
