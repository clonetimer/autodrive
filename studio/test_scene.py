import copy,tempfile,unittest
from pathlib import Path
from contract import *
from scene_record import *
def fixtures():
    req=request("101","curve_tracking")
    v={"id":"agent0","x":1.,"y":2.,"yaw":.1,"speed":3.,"length":4.,"width":1.8}
    m={"source":"MetaDrive.current_map.get_map_features","interval_m":2.,"raw_feature_count":2,"omitted_types":{},"features":[
       {"id":"lane","kind":"lane","type":"LANE","polygon":[[0.,0.],[10.,0.],[10.,4.],[0.,4.]],"polyline":[[0.,2.],[10.,2.]]},
       {"id":"line","kind":"marking","type":"LINE","polyline":[[0.,0.],[10.,0.]],"broken":False,"yellow":False}]}
    f={"step":1,"time":.1,"ego":v,"traffic":[dict(v,id="other",x=5.)],"route":[[1.,2.],[10.,2.]],
       "lane_index":0,"lane_count":2,"lane_width_m":3.6,"lane_offset_m":.1,"road_offset_m":-.2,
       "neighbor_geometry":{"schema":"r1_adjacent_gap_proxy_v1","lane_width_m":3.6,"ego_lane_center_lateral_m":-.1,
         "left":{"classification":"adjacent_lateral_band_proxy","observed_actor_count":1,"front_vehicle_id":"other","rear_vehicle_id":None,"front_gap_m":13.5,"rear_gap_m":None,"front_closing_speed_mps":5.0,"rear_closing_speed_mps":None,"front_ttc_s":2.7,"rear_ttc_s":None},
         "right":{"classification":"adjacent_lateral_band_proxy","observed_actor_count":0,"front_vehicle_id":None,"rear_vehicle_id":None,"front_gap_m":None,"rear_gap_m":None,"front_closing_speed_mps":None,"rear_closing_speed_mps":None,"front_ttc_s":None,"rear_ttc_s":None},
         "actors_in_ego_frame":[],"limitations":["not a connected lane","constant velocity projection","no recommendation"]}}
    ts=[{"seed":s,"agent":"agent0","step":1,"time":.1,**{k:v[k] for k in ("x","y","yaw","speed")}} for s in req["profile"]["seeds"]]
    d={"schema":SCHEMA,"source_commit":SOURCE_COMMIT,"request":req,"backend":"metadrive","training":False,"reserved_access":False,
       "vehicle_source":"post_step_snapshot_active_BaseVehicle","episodes":[{"seed":s,"map":copy.deepcopy(m),"frames":[copy.deepcopy(f)]} for s in req["profile"]["seeds"]]}
    return req,d,ts
class ResetObservationTest(unittest.TestCase):
    def test_model_input_and_tied_slots_are_recorded_without_mutation(self):
        from types import SimpleNamespace
        def actor(name,x,y):
            return SimpleNamespace(id=name,x=x,y=y,active=True)
        ego=actor("agent0",0.,0.)
        cars=[actor("b",10.,-2.),ego,actor("a",10.,2.),actor("c",5.,0.)]
        state=[0.]*62
        state[28]=.1
        observed=capture_reset_order(SimpleNamespace(ego=ego,vehicles=cars),state)
        self.assertEqual([v.id for v in cars],["b","agent0","a","c"])
        self.assertEqual([v["id"] for v in observed["neighbors"]],["c","a","b"])
        self.assertEqual(observed["tie_slots"],[[2,3]])
        self.assertEqual(observed["input"],state)
        state[28]=42.
        self.assertEqual(observed["input"][28],.1)

    def test_reset_input_has_exact_state_contract(self):
        from types import SimpleNamespace
        snap=SimpleNamespace(ego=SimpleNamespace(id="agent0"),vehicles=[])
        for state in ([],[0.]*61,[0.]*61+[float("nan")],[0.]*63):
            with self.assertRaisesRegex(ValueError,"reset"):
                capture_reset_order(snap,state)


class ReturnTimingTest(unittest.TestCase):
    def setUp(self):
        self.origin=["a","b","2"]
        self.occupied=["a","b","1"]
        self.recorder=SceneRecorder(None,Path("."),{"profile":{"speed":10.0}},
                                    lc3_execution_enabled=True,steering_sign=1)
        c=self.recorder.lc3
        c.return_available=True
        c.last_completed_origin_lane_id=c.origin_lane_id=self.origin
        c.last_completed_target_lane_id=self.occupied

    def observe(self,gap=11.68,closing=1.92,successor=True,exact_rear=None,previous=None):
        c=self.recorder.lc3
        current=c.last_completed_target_lane_id
        origin=c.last_completed_origin_lane_id
        if previous is not None:
            current,origin=self.occupied,self.origin
        adj={"lane_id":origin,"availability":"candidate","route_compatible":True,
             "field_validity":{"front":False,"rear":exact_rear is not None},
             "rear_gap_m":exact_rear,"connected_next_lane_ids":[["b","c","2"]] if successor else None}
        frame={"ego":{"speed":4.0},
               "lane_change_observation_v5":{
                   "schema":"r1_lane_change_observation_v5","status":"measured",
                   "ego":{"lane_id":current},"route_end":False,
                   "current_lane":{"lane_id":current,"connected_next_lane_ids":[["b","c","1"]]},
                   "left":{},"right":adj},
               "lane_change_decision_lc2":{"action":"change_left"},
               "lane_change_candidates":{"current":{"status":"measured","lane_id":current,"front":None}},
               "native_traffic_diagnostic":{"native_traffic_count":1},
               "dynamic_cut_in_shadow":{"actors":[{"lane_id":["b","c",2],"longitudinal_m":gap+4.5,
                   "longitudinal_clearance_m":gap,"longitudinal_closing_speed_mps":closing}]},
               "lane_tracking_errors":{
                   "current":{"status":"measured","lane_id":current,"lateral_error_m":0.,"heading_error_rad":0.},
                   "right":{"status":"measured","lane_id":origin,"lateral_error_m":-3.5,"heading_error_rad":0.}}}
        if previous is not None:
            frame["dynamic_cut_in_shadow"]["actors"].append(previous)
            frame["native_traffic_diagnostic"]["native_traffic_count"]+=1
        self.recorder._observe_maneuver(frame,hazard_clear=True)
        action,meta=self.recorder.lc3_gate.prepare([.02,-.1])
        return frame["lc3_return_decision"],frame["lane_change_lc3_candidate"],meta

    def test_delay_preserves_obligation_without_spending_return_window(self):
        for _ in range(60):
            decision,receipt,meta=self.observe()
            self.assertEqual(decision["action"],"keep")
            self.assertEqual(decision["reason_codes"],["target_successor_gap"])
            self.assertEqual(receipt["state"],"keep")
            self.assertTrue(self.recorder.lc3.return_available)
            self.assertFalse(meta["applied"])
        decision,receipt,meta=self.observe(gap=15.,closing=6.)
        self.assertEqual(decision["action"],"return_to_origin")
        self.assertEqual(receipt["elapsed_s"],0.)
        self.assertEqual(receipt["target_lane_id"],self.origin)
        self.assertTrue(meta["applied"])
        self.assertFalse(self.recorder.lc3.return_available)

    def test_missing_link_short_ttc_and_exact_rear_gap_each_block_return(self):
        for opts,reason in (({"successor":False},"successor_identity_unavailable"),
                            ({"gap":20.,"closing":10.},"target_successor_ttc"),
                            ({"gap":20.,"exact_rear":14.9},"rear_gap_below_return_screen")):
            decision,receipt,meta=self.observe(**opts)
            self.assertIn(reason,decision["reason_codes"])
            self.assertFalse(meta["applied"])
            self.assertTrue(self.recorder.lc3.return_available)


    def test_previous_segment_actor_blocks_until_measured_clear(self):
        # Simulate a verified pending pair continuation with the rear car
        # still assigned to the previous segment.
        c=self.recorder.lc3
        predecessor=["prev","a","2"]
        c.origin_lane_id=c.last_completed_origin_lane_id=predecessor
        c.last_completed_target_lane_id=["prev","a","1"]
        c._lane_a_successor_ids=[self.origin]
        c._lane_b_successor_ids=[self.occupied]
        # observe() normally takes current lane IDs from c, so present the
        # new section as the measured pair for this observation.
        self.assertTrue(c.return_available)
        actor=dict(vehicle_id="behind",lane_id=["prev","a",2],longitudinal_m=-2.,
                   longitudinal_clearance_m=0.,longitudinal_closing_speed_mps=.3)
        for gap,rate,reason in [(0.,.3,"origin_predecessor_gap"),
                                 (16.,-5.,"origin_predecessor_ttc"),
                                 (16.,None,"origin_predecessor_unavailable")]:
            actor.update(longitudinal_clearance_m=gap,longitudinal_m=-gap-2.,
                         longitudinal_closing_speed_mps=rate)
            d,r,m=self.observe(gap=40.,previous=actor)
            self.assertEqual(d["reason_codes"],[reason])
            self.assertTrue(c.return_available)
            self.assertFalse(m["applied"])
        actor.update(longitudinal_closing_speed_mps=-4.)
        d,r,m=self.observe(gap=40.,previous=actor)
        self.assertEqual(r["state"],"return")
        self.assertEqual(r["elapsed_s"],0.)

class SceneTest(unittest.TestCase):
    def test_alignment(self):
        req,d,ts=fixtures();r=validate_scene(d,req,ts)
        self.assertEqual(r["frames"],3);self.assertEqual(r["traffic_actor_frames"],3)
        self.assertEqual(r["lane_diagnostics"][0]["lane_index_transitions"],0)
        self.assertEqual(r["adjacent_gap_diagnostics"][0]["sides"]["left"]["min_front_gap_m"],13.5)
        self.assertEqual(r["adjacent_gap_diagnostics"][0]["sides"]["left"]["min_front_ttc_s"],2.7)
    def test_ego_and_time_mismatch(self):
        for field,value in (("x",3.),("speed",2.)):
            req,d,ts=fixtures();d["episodes"][0]["frames"][0]["ego"][field]=value
            with self.assertRaises(Blocked):validate_scene(d,req,ts)
        req,d,ts=fixtures();d["episodes"][0]["frames"][0]["time"]=.2
        with self.assertRaises(Blocked):validate_scene(d,req,ts)
    def test_duplicate_actor_and_invalid_map(self):
        req,d,ts=fixtures();d["episodes"][0]["frames"][0]["traffic"][0]["id"]="agent0"
        with self.assertRaises(Blocked):validate_scene(d,req,ts)
        req,d,ts=fixtures();d["episodes"][0]["map"]["features"][0]["polygon"]=[]
        with self.assertRaises(Blocked):validate_scene(d,req,ts)
    def test_lane_index_transition_is_diagnostic_not_claimed_maneuver(self):
        req,d,ts=fixtures()
        frames=d["episodes"][0]["frames"]
        second=copy.deepcopy(frames[0]);second["step"]=2;second["time"]=.2;second["lane_index"]=1
        frames.append(second)
        ts[0]["step"]=1
        ts.append({"seed":req["profile"]["seeds"][0],"agent":"agent0","step":2,"time":.2,
                   "x":1.,"y":2.,"yaw":.1,"speed":3.})
        r=validate_scene(d,req,ts)
        self.assertEqual(r["lane_diagnostics"][0]["lane_index_transitions"],1)
        self.assertIn("not certified",r["lane_diagnostics"][0]["interpretation"])
    def test_lc3_event_summary_tracks_collision_gap_and_ttc_exposure(self):
        frames=[
            {"time":1.0,"collision":False,"out_of_road":False,
             "lane_change_candidates":{"left":{"front":{"net_gap_m":24.0,"ttc_s":6.0},"rear":{"net_gap_m":18.0,"ttc_s":5.0}}},
             "lane_change_lc3_candidate":{"state":"change_left","transitions":[{"from":"keep","to":"change_left","reason":"candidate","target_lane_id":"L1"}]}},
            {"time":1.2,"collision":True,"out_of_road":False,
             "lane_change_candidates":{"left":{"front":{"net_gap_m":12.0,"ttc_s":2.0},"rear":{"net_gap_m":15.0,"ttc_s":3.0}}},
             "lane_change_lc3_candidate":{"state":"change_left","transitions":[]}},
            {"time":1.4,"collision":False,"out_of_road":True,
             "lane_change_candidates":{"left":{"front":{"net_gap_m":16.0,"ttc_s":4.0},"rear":{"net_gap_m":14.0,"ttc_s":2.5}}},
             "lane_change_lc3_candidate":{"state":"keep","transitions":[{"from":"change_left","to":"keep","reason":"target_lane_stable_completion"}]}}
        ]
        event=summarize_lc3_maneuvers(frames)["events"][0]
        self.assertEqual(event["outcome"],"completed")
        self.assertTrue(event["collision_seen"])
        self.assertTrue(event["out_of_road_seen"])
        self.assertEqual(event["min_front_gap_m"],12.0)
        self.assertEqual(event["min_rear_gap_m"],14.0)
        self.assertEqual(event["min_front_ttc_s"],2.0)
        self.assertEqual(event["min_rear_ttc_s"],2.5)
    def test_lc3_event_summary_counts_completion_and_return_once(self):
        frames=[
            {"time":1.0,"lane_change_lc3_candidate":{"transitions":[{"from":"keep","to":"change_left","reason":"candidate","target_lane_id":"L1"}]}},
            {"time":2.0,"lane_change_lc3_candidate":{"transitions":[]}},
            {"time":3.0,"lane_change_lc3_candidate":{"transitions":[{"from":"change_left","to":"keep","reason":"target_lane_stable_completion"}]}},
            {"time":4.0,"lane_change_lc3_candidate":{"transitions":[{"from":"keep","to":"change_right","reason":"candidate","target_lane_id":"R1"}]}},
            {"time":5.0,"lane_change_lc3_candidate":{"transitions":[{"from":"change_right","to":"return","reason":"maneuver_timeout"}]}},
            {"time":7.0,"lane_change_lc3_candidate":{"transitions":[{"from":"return","to":"keep","reason":"returned_to_origin_lane"}]}}
        ]
        summary=summarize_lc3_maneuvers(frames)
        self.assertEqual(summary["counts"]["completed"],1)
        self.assertEqual(summary["counts"]["returned"],1)
        self.assertEqual(summary["events"][0]["duration_s"],2.0)
        self.assertEqual(summary["events"][1]["duration_s"],3.0)
    def test_lc3_offline_receipts_are_summarized_and_bounded(self):
        req,d,ts=fixtures()
        receipt={"schema":"r1_lane_change_lc3_candidate_v1","state":"change_left",
                 "steering_candidate":0.2,"actuator_execution":"not_executed",
                 "transitions":[{"from":"keep","to":"change_left","reason":"candidate"}],
                 "limitations":["offline candidate"]}
        for episode in d["episodes"]:
            episode["frames"][0]["lane_change_lc3_candidate"]=copy.deepcopy(receipt)
        summary=validate_scene(d,req,ts)
        item=summary["lane_change_lc3_candidate_diagnostics"][0]
        self.assertEqual(item["state_counts"]["change_left"],1)
        self.assertEqual(item["actuator_execution"],"not_executed")
    def test_lc3_receipt_rejects_actuator_execution_or_unbounded_steering(self):
        for field,value in (("actuator_execution","executed"),("steering_candidate",0.9)):
            req,d,ts=fixtures()
            receipt={"schema":"r1_lane_change_lc3_candidate_v1","state":"change_left",
                     "steering_candidate":0.2,"actuator_execution":"not_executed",
                     "transitions":[],"limitations":["offline candidate"]}
            receipt[field]=value
            for episode in d["episodes"]:
                episode["frames"][0]["lane_change_lc3_candidate"]=copy.deepcopy(receipt)
            with self.assertRaises(Blocked):validate_scene(d,req,ts)
    def test_invalid_lane_diagnostics_rejected(self):
        req,d,ts=fixtures();d["episodes"][0]["frames"][0]["lane_index"]=9
        with self.assertRaises(Blocked):validate_scene(d,req,ts)
    def test_archive_hash(self):
        req,d,ts=fixtures()
        with tempfile.TemporaryDirectory() as root:
            f=Path(root);write(f/SCENE_FILE,d);write(f/"request.json",req);write(f/"trajectories.json",ts)
            write(f/SCENE_MARKER,{"status":"complete","scene_sha256":sha(f/SCENE_FILE),
                "trajectory_sha256":sha(f/"trajectories.json"),"request_sha256":sha(f/"request.json"),"summary":validate_scene(d,req,ts)})
            self.assertEqual(load_scene(f,req)[1]["frames"],3)
            (f/SCENE_FILE).write_text("{}")
            with self.assertRaises(Blocked):load_scene(f,req)

class PairedResetTest(unittest.TestCase):
    def test_opposite_uuid_orders_same_input_only_for_exact_ties(self):
        prefix = list(range(20))
        def fixture(a,b,tied):
            raw = prefix + [0]*14 + [a]*7 + [b]*7 + [0]*14
            record = dict(input=raw, tie_slots=[[3,4]] if tied else [])
            canonical_reset(record, raw)
            self.assertEqual(record["native_input"], raw)
            self.assertEqual(record["input"][:34], raw[:34])
            return record
        left, right = fixture(2,1,True), fixture(1,2,True)
        self.assertEqual(left["input"], right["input"])
        self.assertEqual(left["source_slots"], [1,2,4,3,5,6])
        self.assertNotEqual(fixture(2,1,False)["input"], right["input"])

    def test_sixth_slot_includes_all_boundary_peers(self):
        raw = [0]*55 + [3]*7
        record = dict(input=raw,tie_slots=[[6,7,8]])
        for bad in (raw, [1]+raw[1:]+[0]*14, raw+[float("nan")]*14):
            with self.assertRaises(ValueError):
                canonical_reset(record,bad)
        canonical_reset(record,raw+[2]*7+[1]*7)
        self.assertEqual(record["input"],[0]*55+[1]*7)
        self.assertEqual(record["source_slots"][-1],8)
class ReturnCoastTest(unittest.TestCase):
    def setUp(self):
        self.frame=dict(lc3_return_decision=dict(action="keep",pending_return=True,side="right",
            reason_codes=["front_gap_below_return_screen"],target_lane_id="a"),
            lane_change_lc3_candidate=dict(state="keep",current_lane_id="b"),
            lane_change_candidates=dict(current=dict(status="measured",lane_id="b",rear=None),
                right=dict(status="measured",lane_id="a",rear=None,front=dict(net_gap_m=8.))))

    def test_only_trim_positive_throttle(self):
        self.assertAlmostEqual(return_coast(self.frame,.5,True),.42)
        self.assertEqual(return_coast(self.frame,.03,True),0.)
        for pedal in (0.,-.3,-1.):
            self.assertEqual(return_coast(self.frame,pedal,True),pedal)
        self.assertEqual(return_coast(self.frame,.5,False),.5)
        self.frame["lc3_return_decision"]["action"]="return_to_origin"
        self.assertEqual(return_coast(self.frame,.5,True),.5)

    def test_reject_unmeasured_or_unsafe_rear_and_wrong_lane(self):
        for key in ("right","current"):
            lane=self.frame["lane_change_candidates"][key]
            for rear in (dict(net_gap_m=14.,closing_speed_mps=0.),dict(net_gap_m=20.,closing_speed_mps=6.,ttc_s=3.33),{}):
                lane["rear"]=rear
                self.assertEqual(return_coast(self.frame,.5,True),.5)
            del lane["rear"]
            self.assertEqual(return_coast(self.frame,.5,True),.5)
            lane["rear"]=None
        self.frame["lane_change_candidates"]["right"]["lane_id"]="c"
        self.assertEqual(return_coast(self.frame,.5,True),.5)

if __name__=="__main__":unittest.main()
