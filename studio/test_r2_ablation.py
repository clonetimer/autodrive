import unittest
from types import SimpleNamespace as Obj
from r2_ablation import centerline, triggers, EXTRA
from r2_timing import consider
from lane_change_controller import LC3Config


class AblationTests(unittest.TestCase):
    def setUp(self):
        self.key = ["b","c",1]
        self.a = Obj(index=["a","b",1], length=100., local_coordinates=lambda p:p,
                     heading_theta_at=lambda s:0., is_previous_lane_of=lambda n:True)
        self.b = Obj(index=self.key, length=80., local_coordinates=lambda p:p,
                     heading_theta_at=lambda s:1.)
        self.ego = Obj(navigation=Obj(current_ref_lanes=[self.a],next_ref_lanes=[self.b]),
                       position=(87.,0), heading_theta=0., speed=10., LENGTH=4.)
        self.car = Obj(id="id",lane=self.b,position=(14.,0), heading_theta=1.,speed=5.,LENGTH=6.)
        self.obs = dict(right=dict(lane_id=["a","b","1"],connected_next_lane_ids=[["b","c","1"]]))
        self.prev = dict(native_traffic_diagnostic=dict(native_traffic_lanes=[dict(vehicle_id="id",lane_id=self.key)]))

    def measure(self):
        return centerline(self.ego,[self.car],self.obs,self.prev)

    def test_arc_distance_and_tangents(self):
        row = self.measure()["right"]["actors"][0]
        self.assertEqual((row["gap_m"],row["closing_mps"],row["continuous"]), (22.,5.,True))

    def test_unverified_identity(self):
        self.car.id = "other"
        self.assertFalse(self.measure()["right"]["actors"][0]["continuous"])
        self.a.is_previous_lane_of = lambda n:False
        self.assertEqual(self.measure(),{})

    def test_ambiguous_successor(self):
        self.obs["right"]["connected_next_lane_ids"].append(["b","c","2"])
        self.assertEqual(self.measure(),{})

    def test_arc_only(self):
        flags, checks = triggers(dict(advice="both_cover"),dict(projections=[],duration_s=4.),
                                 dict(r2_centerline=self.measure()),"right",["a","b","1"])
        self.assertEqual(flags,["arc"])
        self.assertEqual(len(checks),1)

    def test_rear_and_crossing_independently(self):
        ctrl = Obj(state="keep",return_available=False,config=LC3Config(max_duration_s=10.))
        a = dict(lc2_reference=dict(action="change_right"),current_lane=dict(lane_id="A"),
                 target_lane=dict(availability="candidate",lane_id="B",route_compatible=True,
                                  gap_acceptable=True,gap_measurements_complete=True),
                 right=dict(lane_id="B"),status="measured",target_lateral_error_m=-3.5)
        obs = dict(status="measured",current_lane=dict(lane_id="A",front_gap_m=25.,front_speed_mps=5.),
                   right=dict(lane_id="B",field_validity=dict(front=False,rear=True)))
        lane = dict(status="measured",lane_id="B",front=None,ego_speed_along_lane_mps=6.,
                    rear=dict(net_gap_m=25.,closing_speed_mps=4.))
        actor = dict(lane_id="A",longitudinal_m=16.,lateral_m=-1.,lateral_closing_speed_mps=-1.,
                     longitudinal_clearance_m=11.,longitudinal_closing_speed_mps=1.)
        frame = dict(lane_change_candidates=dict(right=lane),lane_change_observation_v5=obs,
                     dynamic_cut_in_shadow=dict(actors=[actor]),native_traffic_diagnostic=dict(native_traffic_count=1))
        for mode in ("shadow","target","crossing","successor","arc","dual"):
            adapted, log = consider(ctrl,a,obs,6.,True,.1,frame=frame,mode=mode)
            self.assertEqual(log["triggers"],["crossing","target"])
            self.assertEqual(adapted is not a, mode in ("target","crossing"))
        self.assertEqual(len(set(EXTRA)),8)
