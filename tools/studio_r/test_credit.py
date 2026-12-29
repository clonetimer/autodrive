"""Training grid coverage, vote credit and physical veto contracts."""

import unittest
import sys
from pathlib import Path
from collections import Counter
from itertools import product

sys.path.insert(0, str(Path(__file__).resolve().parent))
from credit import pooled, table, backup
from rollout import action
from sequence import grid, spaced
from tools.studio_r.scenarios import BRANCHES


class CreditTests(unittest.TestCase):
    def test_grid(self):
        arms = grid()
        for s in product(range(2), repeat=3):
            self.assertEqual(
                {tuple(action(m, (*s, i)) for i in range(3)) for m in arms.values()},
                {(a, b, 1) for a, b in product(range(3), repeat=2)},
            )
            self.assertTrue(all(action(arms["q"], (*s, i)) == 1 for i in range(3)))

    def test_draw(self):
        keys = spaced().keys()
        self.assertEqual(len({k.split("-")[0] for k in keys}), 64)
        self.assertEqual(
            Counter(k.split("-")[1] for k in keys), {s: 16 for s in BRANCHES}
        )

    def test_later_vote_observations(self):
        self.assertEqual(pooled("0110"), "0110")
        self.assertEqual(pooled("0111"), pooled("0001"))
        self.assertNotEqual(pooled("0111"), pooled("1111"))
        self.assertNotEqual(pooled("0111"), pooled("0112"))
        self.assertEqual(
            table({"0**1": 2}), {k: 2 for k in ("0001", "0011", "0101", "0111")}
        )

    def test_propagation_requires_road_support(self):
        def example(n):
            events = []
            for i in range(n):
                for a in range(3):
                    events.append(
                        (
                            i,
                            "0010",
                            a,
                            -0.1 if a == 2 else 0.0,
                            0.91,
                            "0101" if a == 2 else None,
                        )
                    )
                    events.append((i, "0101", a, float(a == 0), 0.95, None))
            return events

        weak = backup(example(2) * 10)
        self.assertEqual(weak["backed_up"], 0)
        self.assertEqual(weak["policy"]["0010"], 1)
        got = backup(example(3))
        self.assertEqual(got["backed_up"], 3)
        self.assertEqual(got["nonzero"], 3)
        self.assertEqual(got["updated_choices"], ["0010"])
        self.assertEqual(got["policy"]["0010"], 2)
