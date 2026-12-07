import unittest
from lane_change_calibration import infer_steering_sign,validate_probe_trace

class SteeringCalibrationTests(unittest.TestCase):
    def test_positive_steering_positive_lateral_coordinate(self):
        result=infer_steering_sign(.22,-.20)
        self.assertEqual(result["status"],"calibrated")
        self.assertEqual(result["steering_sign"],1)
    def test_positive_steering_negative_lateral_coordinate(self):
        result=infer_steering_sign(-.21,.19)
        self.assertEqual(result["status"],"calibrated")
        self.assertEqual(result["steering_sign"],-1)
    def test_small_response_is_inconclusive(self):
        self.assertEqual(infer_steering_sign(.01,-.02)["status"],"inconclusive")
    def test_same_direction_probes_are_inconclusive(self):
        self.assertEqual(infer_steering_sign(.2,.18)["reason"],"paired_probes_not_opposite")
    def test_asymmetric_probes_are_inconclusive(self):
        self.assertEqual(infer_steering_sign(.3,-.05)["reason"],"probe_asymmetry_exceeds_limit")
    def test_nonfinite_probe_rejected(self):
        with self.assertRaises(ValueError):infer_steering_sign(float("nan"),-.2)
    def test_probe_trace_median_and_missing_rejected(self):
        values=[{"status":"measured","lateral_delta_m":v} for v in (.1,.2,.3,.4,.5,.6,.7,.8)]
        self.assertEqual(validate_probe_trace(values)["median_lateral_delta_m"],.45)
        values[0]["status"]="unavailable"
        with self.assertRaises(ValueError):validate_probe_trace(values)

if __name__=="__main__":unittest.main()
