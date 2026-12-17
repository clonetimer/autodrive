import unittest
from r2_coordination import coordinate
from lane_change_controller import LC3Config
from lane_change_action_adapter import cubic_reference


class CoordinationTests(unittest.TestCase):
    def setUp(self):
        self.r = dict(state="change_right", current_lane_id=["a","b",1], target_lane_id=["a","b",2],
                      tracking_errors=dict(lateral_error_m=-3., heading_error_rad=.05),
                      hazard_clear=True, assist_front_screen=dict(clear=True), elapsed_s=1.,
                      target_gap_acceptable=True, target_gap_measurements_complete=True,
                      ego_speed_mps=.1, target_speed_mps=10.)
        self.ref = cubic_reference(self.r)
        self.meta = dict(longitudinal_assist_applied=True, original_longitudinal=-.5,
                         longitudinal_assist_reason="gap_and_shadow_clear_speed_support")

    def plan(self, pedal=.08):
        return coordinate(self.r, self.ref, pedal, self.meta, LC3Config(max_duration_s=10.), .1)

    def test_cubic_endpoint(self):
        p, pedal = self.plan()
        x = p["length_m"]
        self.assertEqual(x,9.)
        self.assertAlmostEqual(p["slope"]*x+p["quadratic"]*x*x+p["cubic"]*x**3,-3.)
        self.assertAlmostEqual(p["slope"]+2*p["quadratic"]*x+3*p["cubic"]*x*x,0.)
        self.assertLessEqual(abs(p["steering"]),.35)
        self.assertTrue(0 < pedal <= .08)

    def test_braking(self):
        self.meta["longitudinal_assist_applied"] = False
        self.assertEqual(self.plan(-.69)[1],-.69)

    def test_preserve_model_floor(self):
        self.r["ego_speed_mps"] = 6.
        self.meta["original_longitudinal"] = .05
        self.assertEqual(self.plan()[1],.05)

    def test_no_change_after_entry_or_return(self):
        for k,v in (("state","return"),("hazard_clear",False),("elapsed_s",9.5),
                    ("current_lane_id",self.r["target_lane_id"]),("ego_speed_mps",float("nan"))):
            old=self.r[k]
            self.r[k]=v
            self.assertEqual(self.plan(),(self.ref,.08))
            self.r[k]=old
