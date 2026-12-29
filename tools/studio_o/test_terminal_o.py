"""The short-route study is isolated from official paired results."""

import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from tools.studio_o import terminal as t


class EndStudy(unittest.TestCase):
    def mask(self, left, v, **state):
        p = object.__new__(t.EndAwareShort)
        p.road = SimpleNamespace(route={"finish": 100 + left})
        p.lane = p.target = 1
        p.recover = p.required = False
        p.zones = []
        p.goal = None
        p.n = 3
        vars(p).update(state)
        mask = set()
        with patch.object(t.J, "decide") as parent:
            p.decide(12, 100, 0, 0, v, [], [], [], set(), mask, set())
            parent.assert_called_once()
        return mask

    def test_settling_space(self):
        self.assertEqual(self.mask(61, 4), {0, 2})
        self.assertFalse(self.mask(62, 4))
        self.assertEqual(self.mask(79, 10), {0, 2})
        self.assertFalse(self.mask(80, 10))

    def test_never_block_navigation_or_abort(self):
        for state in (
            {"goal": 0},
            {"target": 2},
            {"recover": True},
            {"required": True},
            {"zones": [{}]},
        ):
            self.assertFalse(self.mask(2, 9, **state))

    def test_original_entry_and_new_ids(self):
        self.assertIs(t.J, t.c.LegacyShort)
        self.assertIsNot(t.J, t.c.simulation.ShortPlanner)
        self.assertEqual(len(t.runs()), 56)
        samples = t.draw("terminal-test")
        self.assertEqual(len(samples), 16)
        self.assertFalse(set(samples) & set(t.runs()))
        self.assertEqual(samples, t.draw("terminal-test"))
