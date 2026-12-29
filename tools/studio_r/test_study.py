"""Small contract checks independent of the physics rollout files."""

import unittest
from pathlib import Path
import sys
from copy import deepcopy

sys.path.insert(0, str(Path(__file__).resolve().parent))
from episodes import conditions, history, check_partition
from learn import fit, transitions, GAMMA
from rollout import sample, action
import campaign as c


class TestStudy(unittest.TestCase):
    def test_no_repeated_roads_counted_as_support(self):
        data = [("one", "0000", a, float(a), 0.9, None) for a in (0, 1, 2)] * 30
        self.assertEqual(fit(data)[0]["0000"], 1)
        self.assertEqual(action({}, (1, 0, 1, 1)), 1)

    def test_credit_for_future_action(self):
        data = []
        for road in range(3):
            for a in (0, 1, 2):
                data.append(
                    (
                        road,
                        "0000",
                        a,
                        -0.1 if a == 0 else 0.0,
                        0.85,
                        "0001" if a == 0 else None,
                    )
                )
                data.append((road, "0001", a, float(a == 2), 0.9, None))
        policy, values, residual = fit(data)
        self.assertEqual(policy, {"0000": 0, "0001": 2})
        self.assertAlmostEqual(values["0000"]["values"][0], 0.75)
        self.assertEqual(residual[-1], 0)

    def test_discount_by_ticks(self):
        transitions_seen = list(
            transitions(
                "k",
                [(1, [0, 1, 0, 0], 1), (3, [1, 1, 0, 1], 0)],
                [1, 2, 3, 4],
                [1, 1, 1, 1],
            )
        )
        self.assertAlmostEqual(transitions_seen[0][3], 1 + GAMMA * 2)
        self.assertAlmostEqual(transitions_seen[0][4], GAMMA**2)
        self.assertEqual(transitions_seen[0][-1], "1101")
        self.assertIsNone(transitions_seen[1][-1])

    def test_disjoint_and_reject_reused_geometry(self):
        a, b = sample("A", 110000, 4), sample("B", 111000, 4)
        check_partition([*history(), a, b])
        bad = deepcopy(b)
        for k, p in bad.items():
            if k.startswith("111000-"):
                p["arcs"] = a["110000-enter"]["arcs"]
        with self.assertRaises(AssertionError):
            check_partition([a, bad])

    def test_identical_prefix_all_continuations(self):
        batch = sample("unit", 110000, 1)
        first = batch["110000-enter"]
        for p in batch.values():
            self.assertEqual(first | {"traffic": []}, p | {"traffic": []})
            for j, t in enumerate(p["traffic"]):
                ref = first["traffic"][j]
                if j == 1:
                    self.assertEqual(
                        ref | dict(moves=[], speeds=[]), t | dict(moves=[], speeds=[])
                    )
                    self.assertEqual(ref["moves"][0], t["moves"][0])
                    self.assertEqual(ref["speeds"][0], t["speeds"][0])
                else:
                    self.assertEqual(ref, t)

    def test_previously_disclosed_are_fixed(self):
        self.assertEqual(sum(map(len, c.fixed().values())), 204)
        self.assertIn("105008", c.fixed()["roads"])
        self.assertEqual(len(conditions()), 3)
        new = c.fresh("unittest", sample("trial", 112000, 12))
        self.assertEqual([len(v) for v in new.values()], [12, 16, 8])
        self.assertEqual(
            len({c.path(t) for t in c.jobs(Path("T"), new, "run", True)}), 72
        )
