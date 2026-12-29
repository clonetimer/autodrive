"""Guard the route-budget trial independently of the sealed H planner."""

import unittest

from nav_trial import InteractionPlanner, RouteBudgetPlanner


def events(planner, deadline, goal=2):
    route = {
        "source": 1,
        "n": 3,
        "origin": [0, 0, 0],
        "zones": [],
        "geometry": [[0, 1800, 0]],
        "finish": 1750,
        "goal_lane": goal,
        "goal_s": deadline,
    }
    driver = planner.from_map(route)
    for tick in range(20, 37):
        s = tick * 0.7
        driver.frame(tick, s, -3.5, 0, 7, [[s + 24, -3.5, 7, 0], [s - 1, -7, 7, 0]])
    return [e[:4] for e in driver.events]


class NavigationTrialTests(unittest.TestCase):
    def test_no_reward_detour_that_forces_an_immediate_return(self):
        self.assertEqual(events(InteractionPlanner, 525), [[33, "start", 1, 0]])
        self.assertEqual(events(RouteBudgetPlanner, 525), [])

    def test_keeps_early_passing_available(self):
        self.assertEqual(events(RouteBudgetPlanner, 1200), [[33, "start", 1, 0]])

    def test_does_not_delay_a_required_change(self):
        self.assertEqual(events(RouteBudgetPlanner, 350, 0), [[23, "start", 1, 0]])


if __name__ == "__main__":
    unittest.main()
