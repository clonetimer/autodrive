import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from standstill import prevent_fade


class StaticLeadTests(unittest.TestCase):
    def test_only_when_already_braking(self):
        self.assertEqual(prevent_fade(0, -0.2, 1.0, 2.6, 0), -0.2)
        self.assertEqual(prevent_fade(-0.1, 0.1, 1.0, 2.6, 0), 0.1)
        self.assertEqual(prevent_fade(-0.1, -0.09, 1.0, 2.6, 1), -0.09)

    def test_release_at_rest_or_with_room(self):
        self.assertEqual(prevent_fade(-0.3, -0.25, 0.1, 2.4, 0), -0.25)
        self.assertEqual(prevent_fade(-0.3, -0.25, 1.2, 4.1, 0), -0.25)

    def test_limit_per_tick_and_keep_emergency(self):
        self.assertAlmostEqual(prevent_fade(-0.2, -0.17, 1.4, 2.4, 0), -0.265)
        self.assertEqual(prevent_fade(-0.2, -0.6, 1.4, 2.4, 0), -0.6)
        self.assertLess(prevent_fade(-0.4, -0.36, 1.6, 2.9, 0), -0.36)
