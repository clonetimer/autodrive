import unittest
from r2_replication import NEW, REGRESSION, breakdown, check_isolation


def frame(i):
    return dict(step=i, time=i*.1, ego=dict(speed=.1), action=[0.,.08],
                lane_change_lc3_candidate=dict(state="change_left"),
                hazard_response_pre_step=dict(applied=False),
                lc3_pre_step=dict(provenance=dict(longitudinal_assist_applied=True)))


class ReplicationTests(unittest.TestCase):
    def test_disjoint(self):
        self.assertEqual(len({x[1] for x in NEW}),12)
        self.assertFalse(set(REGRESSION).intersection(x[1] for x in NEW))

    def test_windows(self):
        f=[frame(i) for i in range(1,12)]
        f[2]["hazard_response_pre_step"]["applied"]=True
        rows=breakdown(f,[dict(selected=1,timeout_step=5,outbound="timeout"),
                          dict(selected=8,completed=10,outbound="stable"),
                          dict(selected=11,outbound="incomplete")])
        self.assertEqual([r["kind"] for r in rows],["first","retry","subsequent"])
        self.assertEqual([r["low"]["samples"] for r in rows],[4,2,0])
        self.assertEqual(rows[0]["longest_ceiling_frames"],2)

    def test_empty(self):
        self.assertEqual(breakdown([frame(1)],[]),[])

    def test_isolation(self):
        f=frame(1)
        f["lc3_pre_step"]["provenance"]["coordination"]=dict(
            mode="steering_only",original_pedal=.08,planned_pedal=.05)
        with self.assertRaises(ValueError):
            check_isolation([f])
