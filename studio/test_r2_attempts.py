import unittest

from r2_attempts import attempts


def trace(*names):
    return [dict(step=i, reason=name, stable_frames=8) for i, name in enumerate(names)]


SELECT = "lc2_candidate_selected"
DONE = "target_lane_stable_completion"
RETURN = "lc2_return_candidate_selected"
HOME = "returned_to_origin_lane"
TIMEOUT = "maneuver_timeout"


class AttemptTests(unittest.TestCase):
    def test_retry(self):
        first, second = attempts(trace(SELECT, TIMEOUT, HOME, SELECT, DONE, RETURN, HOME))
        self.assertEqual(first["outbound"], "timeout")
        self.assertEqual(first["recovery"], 2)
        self.assertNotIn("returned", first)
        self.assertEqual(second["returned"], 6)

    def test_pending(self):
        self.assertEqual(attempts(trace(SELECT, DONE))[0]["return_status"], "none")

    def test_return_timeout(self):
        row, = attempts(trace(SELECT, DONE, RETURN, TIMEOUT, HOME))
        self.assertEqual(row["return_status"], "timeout")
        self.assertEqual(row["outbound"], "stable")

    def test_invalid(self):
        short = trace(SELECT, DONE)
        short[-1]["stable_frames"] = 7
        for events in [short, trace(HOME), trace(SELECT, TIMEOUT, DONE),
                       trace(SELECT, RETURN), trace(SELECT, DONE)[::-1]]:
            with self.assertRaises(ValueError):
                attempts(events)
