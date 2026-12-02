import math
import unittest
from lane_change_diagnostics import diagnose_neighbors

class LaneChangeDiagnosticTests(unittest.TestCase):
    def setUp(self):
        self.ego={"id":"ego","x":0.0,"y":0.0,"yaw":0.0,"speed":10.0,"length":4.5}
    def actor(self,id,x,y,speed,length=4.5,yaw=0.0):
        return {"id":id,"x":x,"y":y,"yaw":yaw,"speed":speed,"length":length,"width":1.8}
    def test_left_front_and_rear_gaps_and_ttc(self):
        result=diagnose_neighbors({**self.ego,"lane_offset_m":0.0},
            [self.actor("left-front",18,3.6,5),self.actor("left-rear",-16,3.6,15)],3.6)
        left=result["left"]
        self.assertEqual(left["classification"],"adjacent_lateral_band_proxy")
        self.assertAlmostEqual(left["front_gap_m"],13.5)
        self.assertAlmostEqual(left["rear_gap_m"],11.5)
        self.assertAlmostEqual(left["front_ttc_s"],2.7)
        self.assertAlmostEqual(left["rear_ttc_s"],2.3)
        self.assertIsNone(result["right"]["front_gap_m"])
    def test_right_lane_uses_ego_heading_frame(self):
        ego={**self.ego,"yaw":1.5707963267948966,"lane_offset_m":0.0}
        actor={"id":"right-front","x":3.6,"y":18.0,"yaw":1.5707963267948966,
               "speed":5.0,"length":4.5,"width":1.8}
        result=diagnose_neighbors(ego,[actor],3.6)
        self.assertEqual(result["right"]["front_vehicle_id"],"right-front")
    def test_no_actor_and_no_closing_speed_have_no_ttc(self):
        result=diagnose_neighbors({**self.ego,"lane_offset_m":0.0},
            [self.actor("left-front",20,3.6,12)],3.6)
        self.assertIsNone(result["left"]["front_ttc_s"])
        self.assertIsNone(result["right"]["front_vehicle_id"])
    def test_ttc_uses_ego_frame_velocity_projection_on_heading_mismatch(self):
        # Equal speed magnitudes do not imply zero closing speed when headings differ.
        actor=self.actor("left-front",20.0,3.6,10.0,yaw=0.2)
        result=diagnose_neighbors({**self.ego,"lane_offset_m":0.0},[actor],3.6)
        closing=10.0-10.0*math.cos(0.2)
        expected_gap=20.0-(4.5+4.5)/2
        self.assertAlmostEqual(result["left"]["front_closing_speed_mps"],closing)
        self.assertAlmostEqual(result["left"]["front_ttc_s"],expected_gap/closing)


    def test_native_lane_topology_exposes_real_left_right_and_route_connections(self):
        from lane_change_diagnostics import diagnose_lane_topology
        class Lane:
            def __init__(self,index): self.index=index
            def is_previous_lane_of(self,other): return False
        class Network:
            def has_connection(self,a,b): return a[1]==b[0]
        class Nav:
            def __init__(self,lanes,next_lanes):
                self.current_ref_lanes=lanes;self.next_ref_lanes=next_lanes
                self.map=type("Map",(),{"road_network":Network()})()
        class Vehicle:
            def __init__(self,ident,lane):self.id=ident;self.lane=lane
        left,ego_lane,right=Lane(("A","B",-1)),Lane(("A","B",0)),Lane(("A","B",1))
        next_lane=Lane(("B","C",0))
        ego=type("Ego",(),{"lane":ego_lane,"navigation":Nav([left,ego_lane,right],[next_lane])})()
        result=diagnose_lane_topology(ego,[Vehicle("left-car",left),Vehicle("right-car",right)])
        self.assertEqual(result["status"],"available")
        self.assertEqual(result["left"]["lane_id"],["A","B","-1"])
        self.assertEqual(result["right"]["lane_id"],["A","B","1"])
        self.assertTrue(result["left"]["connected_to_next_route"])
        self.assertEqual(result["left"]["assigned_vehicle_ids"],["left-car"])
        self.assertEqual(result["right"]["assigned_vehicle_ids"],["right-car"])

    def test_native_lane_topology_does_not_invent_missing_lane(self):
        from lane_change_diagnostics import diagnose_lane_topology
        class Lane:
            index=("A","B",0)
        class Nav:
            current_ref_lanes=[Lane()]
            next_ref_lanes=None
        ego=type("Ego",(),{"lane":Nav.current_ref_lanes[0],"navigation":Nav()})()
        result=diagnose_lane_topology(ego,[])
        self.assertIsNone(result["left"])
        self.assertIsNone(result["right"])
        self.assertTrue(result["route_end"])


    def test_lane_local_candidate_gaps_and_ttc_use_actual_lane_assignment(self):
        from lane_change_diagnostics import diagnose_lane_change_candidates
        class Lane:
            def __init__(self,index):self.index=index
            def local_coordinates(self,pos):return (pos[0],pos[1])
            def heading_theta_at(self,s):return 0.0
            def is_previous_lane_of(self,other):return False
        class Network:
            def has_connection(self,a,b):return True
        class Nav:
            def __init__(self,lanes):
                self.current_ref_lanes=lanes;self.next_ref_lanes=None
                self.map=type("Map",(),{"road_network":Network()})()
        class Vehicle:
            def __init__(self,ident,lane,x,speed):
                self.id=ident;self.lane=lane;self.position=(x,0.0);self.speed=speed
                self.heading_theta=0.0;self.LENGTH=4.0
        left,current,right=Lane(("A","B",-1)),Lane(("A","B",0)),Lane(("A","B",1))
        ego=Vehicle("ego",current,0.0,10.0);ego.navigation=Nav([left,current,right])
        traffic=[Vehicle("left-front",left,20.0,5.0),Vehicle("left-rear",left,-15.0,15.0),
                 Vehicle("right-front",right,30.0,12.0)]
        result=diagnose_lane_change_candidates(ego,traffic)
        self.assertEqual(result["left"]["front"]["vehicle_id"],"left-front")
        self.assertAlmostEqual(result["left"]["front"]["net_gap_m"],16.0)
        self.assertAlmostEqual(result["left"]["front"]["ttc_s"],16.0/5.0)
        self.assertEqual(result["left"]["rear"]["vehicle_id"],"left-rear")
        self.assertAlmostEqual(result["left"]["rear"]["ttc_s"],11.0/5.0)
        self.assertEqual(result["right"]["front"]["vehicle_id"],"right-front")
        self.assertIsNone(result["right"]["front"]["ttc_s"])


    def test_state_v5_observation_has_units_validity_and_no_action(self):
        from lane_change_diagnostics import build_lane_change_observation_v5
        class Lane:
            def __init__(self,index):self.index=index
            def local_coordinates(self,pos):return (pos[0],pos[1])
            def heading_theta_at(self,s):return 0.0
            def is_previous_lane_of(self,other):return False
        class Network:
            def has_connection(self,a,b):return True
        class Nav:
            def __init__(self,lanes):
                self.current_ref_lanes=lanes;self.next_ref_lanes=None
                self.map=type("Map",(),{"road_network":Network()})()
        class Vehicle:
            def __init__(self,ident,lane,x,speed):
                self.id=ident;self.lane=lane;self.position=(x,0.0);self.speed=speed
                self.heading_theta=0.0;self.LENGTH=4.0
        left,current,right=Lane(("A","B",-1)),Lane(("A","B",0)),Lane(("A","B",1))
        ego=Vehicle("ego",current,0.0,10.0);ego.navigation=Nav([left,current,right])
        traffic=[Vehicle("current-front",current,15.0,4.0),Vehicle("left-front",left,30.0,12.0)]
        obs=build_lane_change_observation_v5(ego,traffic,15.0)
        self.assertEqual(obs["schema"],"r1_lane_change_observation_v5")
        self.assertEqual(obs["units"],{"speed":"m/s","gap":"m","ttc":"s"})
        self.assertEqual(obs["left"]["front_speed_gain_vs_current_mps"],8.0)
        self.assertTrue(obs["left"]["field_validity"]["front"])
        self.assertFalse(obs["left"]["field_validity"]["rear"])
        self.assertNotIn("action",obs)
        with self.assertRaises(ValueError):
            build_lane_change_observation_v5(ego,traffic,float("nan"))


    def test_lane_local_candidate_ttc_uses_curved_lane_tangent_projection(self):
        from lane_change_diagnostics import diagnose_lane_change_candidates
        class Lane:
            def __init__(self,index):self.index=index
            def local_coordinates(self,pos):return (pos[1],pos[0])
            def heading_theta_at(self,s):return math.pi/2
            def is_previous_lane_of(self,other):return False
        class Network:
            def has_connection(self,a,b):return True
        class Nav:
            def __init__(self,lanes):
                self.current_ref_lanes=lanes;self.next_ref_lanes=None
                self.map=type("Map",(),{"road_network":Network()})()
        class Vehicle:
            def __init__(self,ident,lane,s,speed):
                self.id=ident;self.lane=lane;self.position=(0.0,s);self.speed=speed
                self.heading_theta=math.pi/2;self.LENGTH=4.0
        left,current,right=Lane(("A","B",-1)),Lane(("A","B",0)),Lane(("A","B",1))
        ego=Vehicle("ego",current,0.0,10.0);ego.navigation=Nav([left,current,right])
        front=Vehicle("left-front",left,20.0,5.0)
        result=diagnose_lane_change_candidates(ego,[front])
        self.assertEqual(result["left"]["front"]["vehicle_id"],"left-front")
        self.assertAlmostEqual(result["left"]["front"]["net_gap_m"],16.0)
        self.assertAlmostEqual(result["left"]["front"]["closing_speed_mps"],5.0)
        self.assertAlmostEqual(result["left"]["front"]["ttc_s"],3.2)


    def _decision_observation(self,left=None,right=None,current_gap=8.0):
        def candidate(gain,route=True,front=25.0,front_ttc=None,rear=25.0,rear_ttc=6.0):
            return {"availability":"candidate","lane_id":["A","B","1"],
                    "route_compatible":route,"front_speed_gain_vs_current_mps":gain,
                    "front_speed_gain_basis":"measured_front_vehicle_speed_difference",
                    "front_gap_m":front,"front_ttc_s":front_ttc,
                    "rear_gap_m":rear,"rear_ttc_s":rear_ttc}
        return {"schema":"r1_lane_change_observation_v5","status":"measured",
                "current_lane":{"front_gap_m":current_gap,"front_ttc_s":None,"front_speed_mps":4.0},
                "left":left if left is not None else candidate(3.0),
                "right":right if right is not None else candidate(1.0)}

    def test_lc2_reference_prefers_highest_eligible_speed_gain(self):
        from lane_change_policy import decide_lane_change
        obs=self._decision_observation()
        result=decide_lane_change(obs)
        self.assertEqual(result["action"],"change_left")
        self.assertEqual(result["selected_lane_id"],["A","B","1"])
        self.assertIn("highest_screened_speed_gain",result["reason_codes"])
        self.assertEqual(result["execution"],"not_executed")

    def test_lc2_reference_rejects_fast_closing_rear_vehicle(self):
        from lane_change_policy import decide_lane_change
        left={"availability":"candidate","lane_id":["A","B","1"],"route_compatible":True,
              "front_speed_gain_vs_current_mps":5.0,"front_speed_gain_basis":"measured",
              "front_gap_m":30.0,"front_ttc_s":None,"rear_gap_m":18.0,"rear_ttc_s":2.0}
        right={"availability":"candidate","lane_id":["A","B","2"],"route_compatible":True,
               "front_speed_gain_vs_current_mps":3.0,"front_speed_gain_basis":"measured",
               "front_gap_m":25.0,"front_ttc_s":None,"rear_gap_m":25.0,"rear_ttc_s":8.0}
        result=decide_lane_change(self._decision_observation(left,right))
        self.assertEqual(result["action"],"change_right")
        self.assertIn("rear_ttc_below_screening_threshold",result["candidates"]["left"]["reason_codes"])

    def test_lc2_reference_keeps_lane_when_route_or_gain_is_unknown(self):
        from lane_change_policy import decide_lane_change
        left={"availability":"candidate","lane_id":["A","B","1"],"route_compatible":False,
              "front_speed_gain_vs_current_mps":8.0,"front_gap_m":30.0,"front_ttc_s":None,
              "rear_gap_m":30.0,"rear_ttc_s":None}
        right={"availability":"candidate","lane_id":["A","B","2"],"route_compatible":True,
               "front_speed_gain_vs_current_mps":None,"front_gap_m":30.0,"front_ttc_s":None,
               "rear_gap_m":30.0,"rear_ttc_s":None}
        result=decide_lane_change(self._decision_observation(left,right))
        self.assertEqual(result["action"],"keep")
        self.assertIn("route_continuity_not_confirmed",result["candidates"]["left"]["reason_codes"])
        self.assertIn("speed_gain_unavailable",result["candidates"]["right"]["reason_codes"])

    def test_lc2_reference_keeps_lane_without_slow_lead(self):
        from lane_change_policy import decide_lane_change
        result=decide_lane_change(self._decision_observation(current_gap=None))
        self.assertEqual(result["action"],"keep")
        self.assertEqual(result["reason_codes"],["no_observed_slow_lead_vehicle"])

    def test_invalid_lane_width_rejected(self):
        with self.assertRaises(ValueError):
            diagnose_neighbors({**self.ego,"lane_offset_m":0.0},[],2.0)

if __name__=="__main__":unittest.main()
