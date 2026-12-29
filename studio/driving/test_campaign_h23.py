"""Offline H release gates. Do not inspect the eventual blind draw here."""

import unittest

from campaign_h23 import cases
from cases_h23 import develop
from flow_h23 import free_speed
from interaction_metrics import coverage


class TestRoads(unittest.TestCase):
    def test_cohort_and_reproduction(self):
        trial = cases("blind", "test-only")
        self.assertEqual(trial, cases("blind", "test-only"))
        self.assertNotEqual(trial, cases("blind", "other-test"))
        self.assertTrue(trial.keys().isdisjoint(cases("regression", None)))
        for key, p in trial.items():
            if int(key) < 84012:
                self.assertEqual(int(key) < 84006, p["expected_m"] < 7500)
            for pos, car in enumerate(p["traffic"]):
                if car["dx"] >= 176:
                    self.assertTrue(
                        all(
                            other["lane"] != car["lane"]
                            or car["dx"] - other["dx"] >= 30
                            for other in p["traffic"][:pos]
                        )
                    )

    def test_catch_up_and_periodic_recovery(self):
        driver = develop()[83003]["traffic"][-1]
        tail = [free_speed(driver, k, 250) for k in range(driver["period"])]
        lead = [free_speed(driver, k, 0) for k in range(driver["period"])]
        self.assertGreater(min(lead), 0)
        self.assertGreater(min(tail), min(lead))
        self.assertGreater(sum(tail), sum(lead))
        self.assertLess(
            max(abs(a - b) for a, b in zip(tail, tail[1:] + tail[:1], strict=True)), 0.4
        )

    def test_many_cars_alone_do_not_count_as_interaction(self):
        item = {"moves": 0, "near_mean": 17}
        event = {"moves": 4, "near_mean": 6}
        report = {"thirds": [item, event, item], "late_actors": 1}
        self.assertEqual(
            coverage(report),
            {
                "sustained_density": True,
                "middle_move": True,
                "final_move": False,
                "distinct_drivers": False,
            },
        )
        report.update(thirds=[item, event, event], late_actors=2)
        self.assertTrue(all(coverage(report).values()))


if __name__ == "__main__":
    unittest.main()
