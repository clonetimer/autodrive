"""Small, measured-only traces including failed and ambiguous transitions."""

import unittest

from interaction_metrics import summarize

# Two short returns over the boundary are one measured lane change.
MOVE = [0] * 8 + [-0.5, -1, -1.5, -1.8, -1.7, -1.9, -2.4, -2.9] + [-3.5] * 8
CROSS = 13


def trace(offsets=MOVE, gap=18, brake=None):
    rows = []
    for i, d in enumerate(offsets):
        pedal = -0.1 if brake is not None and i >= brake else 0
        rows.append([i, 10, pedal, -3.5, 0, 0, 0, 0, 1, [[gap, d, 9]]])
    return {"rows": rows, "route": {"n": 3, "finish": len(rows)}}


class InteractionTests(unittest.TestCase):
    def test_chatter_and_new_front_braking(self):
        result = summarize(trace(brake=CROSS - 2))
        self.assertEqual(len(result["events"]), 1)
        e = result["events"][0]
        self.assertEqual(e["frame"], CROSS)
        self.assertEqual(e["settled_frame"], len(MOVE) - 3)
        self.assertEqual(e["brake_frame"], CROSS - 2)
        self.assertEqual(result["thirds"][1]["front_entries"], 1)
        self.assertEqual(result["thirds"][1]["braking"], 1)
        self.assertEqual(result["late_moves"], 0)  # before 85 seconds

    def test_no_response_credit_for_existing_braking_or_rear_entry(self):
        for t in (trace(brake=0), trace(gap=-10, brake=CROSS)):
            e = summarize(t)["events"][0]
            self.assertTrue(e["into_ego"])
            self.assertIsNone(e["brake_frame"])

    def test_ego_in_transition(self):
        t = trace()
        t["rows"][CROSS][3] = -2.0
        e = summarize(t)["events"][0]
        self.assertFalse(e["into_ego"])
        self.assertFalse(e["out_of_ego"])

    def test_incomplete_jump_and_cancel(self):
        for offsets in (
            MOVE[:-3],
            MOVE[3:],
            [0] * 8 + [-3.5] * 8,
            MOVE[:15] + MOVE[:15][::-1],
        ):
            self.assertEqual(summarize(trace(offsets))["events"], [])

    def test_near_both_at_crossing_and_settlement(self):
        for i in [CROSS, len(MOVE) - 3]:
            t = trace()
            t["rows"][i][9][0][0] = 61
            self.assertEqual(summarize(t)["events"], [])

    def test_distinct_late_actors_across_route_thirds(self):
        t = trace([0] * 900 + MOVE + MOVE[::-1] + [0] * 900)
        t["route"]["finish"] = (900 + len(MOVE)) * 1.5
        result = summarize(t)
        self.assertEqual([q["actors"] for q in result["thirds"]], [0, 1, 1])
        self.assertEqual(result["late_actors"], 1)
        self.assertEqual(result["late_moves"], 2)
        self.assertEqual(result["thirds"][2]["out_of_ego"], 1)

    def test_measured_density_and_roster(self):
        t = trace(gap=-68)
        for row in t["rows"]:
            row[9].append([34, 0, 6])
        self.assertEqual([q["near_mean"] for q in summarize(t)["thirds"]], [1, 1, 1])
        t["rows"][-1][9].pop()
        with self.assertRaises(ValueError):
            summarize(t)
