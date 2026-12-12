import unittest

from lane_change_policy import decide_lane_change, decide_return_to_origin


def observation(left=None, right=None):
    return {
        "schema":"r1_lane_change_observation_v5",
        "status":"measured",
        "current_lane":{"front_gap_m":8.0,"front_ttc_s":5.0,"front_speed_mps":4.0},
        "left":left or {"availability":"none"},
        "right":right or {"availability":"none"},
    }


def candidate(lane_id, gain=4.0, front_gap=30.0, front_ttc=8.0,
              rear_gap=None, rear_ttc=None, front_present=True,
              rear_present=False, route=True):
    return {
        "availability":"candidate","lane_id":lane_id,
        "route_compatible":route,
        "front_speed_gain_vs_current_mps":gain,
        "front_gap_m":front_gap,"front_ttc_s":front_ttc,
        "rear_gap_m":rear_gap,"rear_ttc_s":rear_ttc,
        "field_validity":{"front":front_present,"rear":rear_present},
    }


class LaneChangePolicyEvidenceTests(unittest.TestCase):
    def test_left_candidate_selected_with_explicit_empty_rear_lane(self):
        result=decide_lane_change(observation(left=candidate("L1")))
        self.assertEqual(result["action"],"change_left")
        self.assertEqual(result["selected_lane_id"],"L1")

    def test_right_candidate_selected_when_right_has_higher_gain(self):
        result=decide_lane_change(observation(
            left=candidate("L1",gain=2.5),
            right=candidate("R1",gain=4.0)))
        self.assertEqual(result["action"],"change_right")
        self.assertEqual(result["selected_lane_id"],"R1")

    def test_unknown_actor_presence_fails_closed(self):
        item=candidate("L1")
        item.pop("field_validity")
        result=decide_lane_change(observation(left=item))
        self.assertEqual(result["action"],"keep")
        self.assertIn("actor_presence_unknown",result["candidates"]["left"]["reason_codes"])

    def test_reported_rear_actor_requires_measured_gap(self):
        item=candidate("L1",rear_present=True,rear_gap=None)
        result=decide_lane_change(observation(left=item))
        self.assertEqual(result["action"],"keep")
        self.assertIn("rear_gap_measurement_unavailable",result["candidates"]["left"]["reason_codes"])

    def test_explicitly_absent_rear_actor_is_not_treated_as_missing(self):
        item=candidate("L1",rear_present=False,rear_gap=None,rear_ttc=None)
        result=decide_lane_change(observation(left=item))
        self.assertEqual(result["action"],"change_left")

    def test_close_rear_actor_rejects_candidate(self):
        item=candidate("L1",rear_present=True,rear_gap=8.0,rear_ttc=2.0)
        result=decide_lane_change(observation(left=item))
        self.assertEqual(result["action"],"keep")
        self.assertIn("rear_gap_below_screening_threshold",result["candidates"]["left"]["reason_codes"])
        self.assertIn("rear_ttc_below_screening_threshold",result["candidates"]["left"]["reason_codes"])

    def test_front_presence_metadata_cannot_contradict_measurement(self):
        item=candidate("L1",front_present=False,front_gap=30.0,front_ttc=8.0)
        result=decide_lane_change(observation(left=item))
        self.assertEqual(result["action"],"keep")
        self.assertIn("front_presence_measurement_inconsistent",result["candidates"]["left"]["reason_codes"])

    def test_route_unknown_or_incompatible_rejects_candidate(self):
        result=decide_lane_change(observation(left=candidate("L1",route=False)))
        self.assertEqual(result["action"],"keep")
        self.assertIn("route_continuity_not_confirmed",result["candidates"]["left"]["reason_codes"])

    def test_equal_gain_keeps_current_lane(self):
        result=decide_lane_change(observation(
            left=candidate("L1",gain=3.0),
            right=candidate("R1",gain=3.0)))
        self.assertEqual(result["action"],"keep")
        self.assertIn("candidate_gains_tied_keep_current_lane",result["reason_codes"])

    def test_non_finite_actor_measurement_is_rejected(self):
        item=candidate("L1",rear_present=True,rear_gap=float("nan"))
        result=decide_lane_change(observation(left=item))
        self.assertEqual(result["action"],"keep")
        self.assertIn("rear_gap_measurement_unavailable",result["candidates"]["left"]["reason_codes"])

    def test_non_finite_ttc_and_speed_gain_are_rejected(self):
        item=candidate("L1",rear_present=True,rear_gap=20.0,rear_ttc=float("nan"),
                       gain=float("inf"))
        result=decide_lane_change(observation(left=item))
        self.assertEqual(result["action"],"keep")
        reasons=result["candidates"]["left"]["reason_codes"]
        self.assertIn("rear_ttc_measurement_invalid",reasons)
        self.assertIn("speed_gain_invalid",reasons)

    def test_invalid_current_lane_lead_measurement_fails_closed(self):
        data=observation(left=candidate("L1"))
        data["current_lane"]["front_speed_mps"]=float("nan")
        result=decide_lane_change(data)
        self.assertEqual(result["action"],"keep")
        self.assertIn("current_lane_front_measurement_invalid",result["reason_codes"])

    def test_non_finite_screening_threshold_is_rejected(self):
        with self.assertRaises(ValueError):
            decide_lane_change(observation(left=candidate("L1")),
                               screening={"min_rear_ttc_s":float("nan")})

    def test_negative_screening_threshold_is_rejected(self):
        with self.assertRaises(ValueError):
            decide_lane_change(observation(left=candidate("L1")),
                               screening={"min_front_gap_m":-1.0})


class ReturnToOriginPolicyTests(unittest.TestCase):
    def observation(self,left=None,right=None):
        return {"schema":"r1_lane_change_observation_v5","status":"measured",
                "left":left or {"availability":"none"},
                "right":right or {"availability":"none"}}

    def return_candidate(self,lane_id,front_present=False,rear_present=False,
                         front_gap=None,rear_gap=None,front_ttc=None,rear_ttc=None,
                         route=True):
        return {"availability":"candidate","lane_id":lane_id,"route_compatible":route,
                "front_gap_m":front_gap,"rear_gap_m":rear_gap,
                "front_ttc_s":front_ttc,"rear_ttc_s":rear_ttc,
                "field_validity":{"front":front_present,"rear":rear_present}}

    def test_returns_to_origin_when_original_lane_has_clear_measured_gaps(self):
        result=decide_return_to_origin(
            self.observation(left=self.return_candidate("L0",rear_present=True,rear_gap=25.0,rear_ttc=8.0)),
            "L0")
        self.assertEqual(result["action"],"return_to_origin")
        self.assertEqual(result["side"],"left")

    def test_unknown_original_lane_actor_presence_keeps_current_lane(self):
        item=self.return_candidate("L0")
        item.pop("field_validity")
        result=decide_return_to_origin(self.observation(left=item),"L0")
        self.assertEqual(result["action"],"keep")
        self.assertIn("return_actor_presence_unknown",result["reason_codes"])

    def test_close_rear_vehicle_blocks_return(self):
        result=decide_return_to_origin(
            self.observation(left=self.return_candidate("L0",rear_present=True,
                                                       rear_gap=8.0,rear_ttc=2.0)),
            "L0")
        self.assertEqual(result["action"],"keep")
        self.assertIn("rear_gap_below_return_screen",result["reason_codes"])
        self.assertIn("rear_ttc_below_return_screen",result["reason_codes"])

    def test_original_lane_must_be_adjacent_and_connected(self):
        result=decide_return_to_origin(
            self.observation(left=self.return_candidate("L0",route=False)),"L0")
        self.assertEqual(result["action"],"keep")
        self.assertIn("return_route_continuity_not_confirmed",result["reason_codes"])
        absent=decide_return_to_origin(self.observation(),"L0")
        self.assertIn("origin_lane_not_adjacent",absent["reason_codes"])

    def test_invalid_return_threshold_rejected(self):
        with self.assertRaises(ValueError):
            decide_return_to_origin(self.observation(),"L0",
                                    screening={"min_rear_gap_m":float("nan")})


if __name__=="__main__":
    unittest.main()
