"""Contract tests for offline-only cut-in candidate evaluation."""
import math
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from audit_cut_in_shadow import candidate_warning, audit_pair_receipt


class CutInAuditTests(unittest.TestCase):
    def test_candidate_and_boundary(self):
        self.assertTrue(candidate_warning({
            "time_to_lateral_overlap_s": 2.0,
            "time_to_longitudinal_overlap_s": 0.0,
        }))
        self.assertFalse(candidate_warning({
            "time_to_lateral_overlap_s": 2.01,
            "time_to_longitudinal_overlap_s": 1.0,
        }))

    def test_missing_nonfinite_negative_and_bool_fail_closed(self):
        for value in (None, -0.1, float("nan"), float("inf"), True, "1"):
            self.assertFalse(candidate_warning({
                "time_to_lateral_overlap_s": value,
                "time_to_longitudinal_overlap_s": 1.0,
            }))
        self.assertFalse(candidate_warning({}))

    def test_pair_report_counts_actor_first_warning(self):
        trace = [
            {"step": 5, "vehicle_id": "actor-A", "time_to_lateral_overlap_s": 1.2,
             "time_to_longitudinal_overlap_s": 1.7},
            {"step": 6, "vehicle_id": "actor-A", "time_to_lateral_overlap_s": 0.9,
             "time_to_longitudinal_overlap_s": 0.5},
            {"step": 7, "vehicle_id": "actor-B", "time_to_lateral_overlap_s": None,
             "time_to_longitudinal_overlap_s": 0.5},
        ]
        receipt = {
            "schema": "r1_studio_lc3_pre_step_paired_smoke_v2",
            "pairs": [{
                "request": {"profile": {"seeds": [58001]}},
                "baseline": {"adjacent_cut_in_shadow_trace": [], "collisions": 0},
                "lc3_enabled": {"adjacent_cut_in_shadow_trace": trace, "collisions": 1},
            }],
        }
        audit = audit_pair_receipt(receipt)
        result = audit["scenes"][0]["runs"]["lc3_enabled"]
        self.assertEqual(result["warned_actor_count"], 1)\n        self.assertEqual(result["first_warning_step_any_actor"], 5)\n        self.assertEqual(result["total_warning_actor_frames"], 2)\n        self.assertEqual(audit["scenes"][0]["paired_warning_count_delta"], 1)
        self.assertEqual(result["warnings_by_actor"]["actor-A"],
                         {"first_warning_step": 5, "warning_frames": 2})
        self.assertFalse(audit["actuator_override"])

    def test_missing_trace_not_treated_as_safe(self):
        receipt = {
            "schema": "r1_studio_lc3_pre_step_paired_smoke_v2",
            "pairs": [{
                "request": {"profile": {"seeds": [58001]}},
                "baseline": {}, "lc3_enabled": {},
            }],
        }
        audit = audit_pair_receipt(receipt)
        self.assertEqual(audit["scenes"][0]["runs"]["lc3_enabled"]["status"], "unavailable")\n        self.assertIsNone(audit["scenes"][0]["paired_warning_count_delta"])

    def test_schema_and_horizon_validation(self):
        with self.assertRaises(ValueError):
            audit_pair_receipt({})
        with self.assertRaises(ValueError):
            candidate_warning({}, 0)


if __name__ == "__main__":
    unittest.main()
