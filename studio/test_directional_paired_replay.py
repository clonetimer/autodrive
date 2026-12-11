import unittest

from smoke_directional_paired_replay import select_directional_leads


def row(scene,seed,left,right):
    return {"scene":scene,"seed":seed,"request":{"profile":{"seeds":[seed]}},
            "summary":{"left_eligible_frames":left,"right_eligible_frames":right}}


class DirectionalPairedReplayTests(unittest.TestCase):
    def test_selects_strongest_seed_per_direction_deterministically(self):
        discovery={"schema":"r1_stage_b_directional_scenario_discovery_v1",
                   "runs":[row("ramp_merge",58003,4,2),
                           row("dense_progress",58004,8,0),
                           row("intersection_yield",58005,1,9)]}
        selected=select_directional_leads(discovery)
        self.assertEqual(selected["left"]["scene"],"dense_progress")
        self.assertEqual(selected["right"]["scene"],"intersection_yield")

    def test_tie_breaks_by_scene_then_seed(self):
        discovery={"schema":"r1_stage_b_directional_scenario_discovery_v1",
                   "runs":[row("ramp_merge",58004,5,0),
                           row("dense_progress",58005,5,0),
                           row("dense_progress",58003,5,0)]}
        selected=select_directional_leads(discovery)
        self.assertEqual(selected["left"]["scene"],"dense_progress")
        self.assertEqual(selected["left"]["seed"],58003)
        self.assertNotIn("right",selected)

    def test_no_eligible_direction_returns_empty_selection(self):
        discovery={"schema":"r1_stage_b_directional_scenario_discovery_v1",
                   "runs":[row("ramp_merge",58003,0,0)]}
        self.assertEqual(select_directional_leads(discovery),{})

    def test_wrong_schema_and_empty_runs_rejected(self):
        with self.assertRaises(ValueError):
            select_directional_leads({"schema":"wrong","runs":[]})
        with self.assertRaises(ValueError):
            select_directional_leads({"schema":"r1_stage_b_directional_scenario_discovery_v1","runs":[]})


if __name__=="__main__":
    unittest.main()
