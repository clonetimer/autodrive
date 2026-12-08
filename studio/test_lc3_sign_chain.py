"""Deterministic sign-chain contract tests; not a simulator performance test."""
import unittest

from lane_change_controller import LC3Maneuver
from lane_change_action_adapter import adapt_metadrive_action


def observation(action, lateral, heading):
    return {
        "schema": "r1_lane_change_observation_v5",
        "status": "measured",
        "current_lane": {"lane_id": "origin"},
        "lc2_reference": {"action": action},
        "left": {"availability": "candidate", "route_compatible": True, "lane_id": "left"},
        "right": {"availability": "candidate", "route_compatible": True, "lane_id": "right"},
        "target_lane": {"availability": "candidate", "lane_id": "target",
                        "route_compatible": True, "gap_acceptable": True},
        "target_lateral_error_m": lateral,
        "target_heading_error_rad": heading,
    }


class LC3SignChainTests(unittest.TestCase):
    def _candidate_and_action(self, action, lateral, heading):
        maneuver = LC3Maneuver()
        receipt = maneuver.update(observation(action, lateral, heading))
        self.assertIn(receipt["state"], ("change_left", "change_right"))
        self.assertEqual(receipt["actuator_execution"], "not_executed")
        final, provenance = adapt_metadrive_action(
            [0.0, 0.2], receipt, enabled=True, steering_sign=1
        )
        self.assertTrue(provenance["applied"])
        self.assertEqual(final[1], 0.2)
        return receipt["steering_candidate"], final[0]

    def test_positive_target_lane_lateral_offset_maps_to_positive_corrective_steering(self):
        candidate, action = self._candidate_and_action("change_left", +0.5, 0.0)
        self.assertGreater(candidate, 0.0)
        self.assertGreater(action, 0.0)

    def test_negative_target_lane_lateral_offset_maps_to_negative_corrective_steering(self):
        candidate, action = self._candidate_and_action("change_right", -0.5, 0.0)
        self.assertLess(candidate, 0.0)
        self.assertLess(action, 0.0)

    def test_heading_error_contribution_is_explicit_and_signed(self):
        positive, _ = self._candidate_and_action("change_left", 0.0, +0.1)
        negative, _ = self._candidate_and_action("change_right", 0.0, -0.1)
        self.assertLess(positive, 0.0)
        self.assertGreater(negative, 0.0)

    def test_calibration_sign_is_required_for_action_application(self):
        maneuver = LC3Maneuver()
        receipt = maneuver.update(observation("change_left", +0.5, 0.0))
        final, provenance = adapt_metadrive_action(
            [0.1, 0.2], receipt, enabled=True, steering_sign=None
        )
        self.assertEqual(final, [0.1, 0.2])
        self.assertFalse(provenance["applied"])
        self.assertEqual(provenance["reason"], "steering_sign_not_calibrated")


if __name__ == "__main__":
    unittest.main()
