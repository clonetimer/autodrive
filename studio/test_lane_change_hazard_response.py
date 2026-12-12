import unittest
from lane_change_hazard_response import HazardConfig, HazardResponse, online_hazard_inputs

class HazardResponseTest(unittest.TestCase):
    def test_default_disabled(self):
        self.assertEqual(HazardResponse().update(0.4, conflict=True, rear_clear=True, dt=0.1)[0], 0.4)

    def test_bounded_response_and_release(self):
        r = HazardResponse(HazardConfig(enabled=True))
        values = [r.update(0.4, conflict=True, rear_clear=True, dt=0.1)[0] for _ in range(20)]
        self.assertAlmostEqual(values[0], 0.35)
        self.assertAlmostEqual(values[-1], -0.25)
        self.assertAlmostEqual(r.update(0.4, conflict=False, rear_clear=True, dt=0.1)[0], -0.25)
        for _ in range(30):
            value, _ = r.update(0.4, conflict=False, rear_clear=True, dt=0.1)
        self.assertAlmostEqual(value, 0.4)

    def test_missing_evidence_and_rear_conflict(self):
        r = HazardResponse(HazardConfig(enabled=True))
        for conflict, rear in [(None, True), (True, None), (True, False)]:
            self.assertEqual(r.update(0.4, conflict=conflict, rear_clear=rear, dt=0.1)[0], 0.4)

    def test_online_hazard_inputs_requires_measured_complete_trace(self):
        self.assertEqual(online_hazard_inputs(None), (None, None))
        self.assertEqual(online_hazard_inputs({"schema":"wrong","actors":[]}), (None, None))
        self.assertEqual(online_hazard_inputs({"schema":"r1_dynamic_cut_in_shadow_v1","actors":[
            {"longitudinal_m":10.0,"lateral_clearance_m":0.2,"longitudinal_clearance_m":3.0,
             "adjacent_lane_ordinal":True,"time_to_lateral_overlap_s":0.5,
             "time_to_longitudinal_overlap_s":0.8}
        ]}), (True, True))

    def test_online_hazard_inputs_blocks_close_rear_actor(self):
        self.assertEqual(online_hazard_inputs({"schema":"r1_dynamic_cut_in_shadow_v1","actors":[
            {"longitudinal_m":-4.0,"lateral_clearance_m":0.5,"longitudinal_clearance_m":2.0,
             "adjacent_lane_ordinal":True,"time_to_lateral_overlap_s":0.5,
             "time_to_longitudinal_overlap_s":0.8}
        ]}), (False, False))

    def test_preserves_stronger_original_braking(self):
        r = HazardResponse(HazardConfig(enabled=True))
        self.assertEqual(r.update(-0.8, conflict=True, rear_clear=True, dt=0.1)[0], -0.8)

    def test_experimental_slew_and_release_are_explicitly_configurable(self):
        r = HazardResponse(HazardConfig(enabled=True,pedal_floor=-0.05,
                                        pedal_rate_per_s=0.25,release_s=0.2))
        first,_=r.update(0.4,conflict=True,rear_clear=True,dt=0.1)
        second,_=r.update(0.4,conflict=True,rear_clear=True,dt=0.1)
        self.assertAlmostEqual(first,0.375)
        self.assertAlmostEqual(second,0.35)
        held,_=r.update(0.4,conflict=False,rear_clear=True,dt=0.1)
        self.assertAlmostEqual(held,0.325)
        released,_=r.update(0.4,conflict=False,rear_clear=True,dt=0.1)
        self.assertAlmostEqual(released,0.35)
        with self.assertRaises(ValueError):
            HazardResponse(HazardConfig(enabled=True,pedal_floor=-1.1))

if __name__ == "__main__":
    unittest.main()
