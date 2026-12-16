import unittest
from lane_change_controller import LC3Maneuver,LC3Config,adapt_v5_for_lc3,select_lc3_tracking_reference
from lane_change_diagnostics import lane_tracking_error

def obs(action="keep",lane="L0",target=None,available=True,gap=True,lat=0.,hdg=0.):
    return {"schema":"r1_lane_change_observation_v5","status":"measured",
            "current_lane":{"lane_id":lane},
            "lc2_reference":{"action":action},
            "left":{"availability":"candidate","route_compatible":available,"lane_id":"L1"},
            "right":{"availability":"candidate","route_compatible":available,"lane_id":"R1"},
            "target_lane":{"availability":"candidate" if available else "none",
                           "lane_id":lane,"route_compatible":available,"gap_acceptable":gap,
                           "gap_measurements_complete":available},
            "target_lateral_error_m":lat,"target_heading_error_rad":hdg}

class FakeLane:
    index=("road","section","lane")
    def __init__(self,lateral=0.4,heading=0.0):self.lateral=lateral;self.heading=heading
    def local_coordinates(self,position):return (12.0,self.lateral)
    def heading_theta_at(self,longitudinal):return self.heading

class FakeEgo:
    position=(1.0,2.0)
    def __init__(self,heading=0.1):self.heading_theta=heading

class NativeLaneTrackingTests(unittest.TestCase):
    def test_signed_lateral_and_heading_errors_use_target_lane_frame(self):
        result=lane_tracking_error(FakeEgo(0.1),FakeLane(0.4,0.0))
        self.assertEqual(result["status"],"measured")
        self.assertEqual(result["lane_id"],["road","section","lane"])
        self.assertAlmostEqual(result["lateral_error_m"],0.4)
        self.assertAlmostEqual(result["heading_error_rad"],0.1)
    def test_heading_error_wraps_across_pi(self):
        import math
        result=lane_tracking_error(FakeEgo(-math.pi+0.02),FakeLane(0.0,math.pi-0.02))
        self.assertAlmostEqual(result["heading_error_rad"],0.04,places=6)
    def test_missing_target_lane_is_unavailable_not_zero_error(self):
        result=lane_tracking_error(FakeEgo(),None)
        self.assertEqual(result["status"],"unavailable")
        self.assertNotIn("lateral_error_m",result)


class MirroredLaneCoordinateContractTests(unittest.TestCase):
    def test_lane_local_error_polarity_is_independent_of_world_heading(self):
        import math

        class MirroredLane:
            index=("road","section","lane")
            def __init__(self, heading, lateral):
                self.heading=heading
                self.lateral=lateral
            def local_coordinates(self, position):
                return (12.0,self.lateral)
            def heading_theta_at(self, longitudinal):
                return self.heading

        class MirroredEgo:
            position=(1.0,2.0)
            def __init__(self, heading):
                self.heading_theta=heading

        for lane_heading in (0.0, math.pi, math.pi/2, -math.pi/2):
            lane=MirroredLane(lane_heading,+0.4)
            ego=MirroredEgo(lane_heading)
            tracking=lane_tracking_error(ego,lane)
            self.assertEqual(tracking["status"],"measured")
            self.assertAlmostEqual(tracking["lateral_error_m"],+0.4)
            self.assertAlmostEqual(tracking["heading_error_rad"],0.0)
            candidate=LC3Maneuver().update(obs("change_left",lat=tracking["lateral_error_m"],
                                                  hdg=tracking["heading_error_rad"]))
            self.assertGreater(candidate["steering_candidate"],0.0)

    def test_mirrored_lane_negative_local_error_requires_negative_steering(self):
        import math

        class MirroredLane:
            index=("road","section","lane")
            def local_coordinates(self, position):
                return (12.0,-0.4)
            def heading_theta_at(self, longitudinal):
                return math.pi

        class MirroredEgo:
            position=(1.0,2.0)
            heading_theta=math.pi

        tracking=lane_tracking_error(MirroredEgo(),MirroredLane())
        self.assertAlmostEqual(tracking["lateral_error_m"],-0.4)
        candidate=LC3Maneuver().update(obs("change_right",lat=tracking["lateral_error_m"],
                                              hdg=tracking["heading_error_rad"]))
        self.assertLess(candidate["steering_candidate"],0.0)

class LC3AdapterTests(unittest.TestCase):
    def test_adapter_requires_measured_native_tracking(self):
        v5={"schema":"r1_lane_change_observation_v5","status":"measured",
            "ego":{"lane_id":["A","B","0"]},
            "left":{"availability":"candidate","lane_id":["A","B","1"],"route_compatible":True,
                    "front_gap_m":30.,"rear_gap_m":25.,"front_ttc_s":8.,"rear_ttc_s":7.}}
        decision={"schema":"r1_lane_change_decision_lc2_v1","action":"change_left"}
        out=adapt_v5_for_lc3(v5,decision,{"status":"unavailable"})
        self.assertEqual(out["target_lane"]["availability"],"unavailable")
        self.assertIsNone(out["target_lateral_error_m"])
    def test_adapter_returns_stable_unavailable_envelope_on_lane_id_mismatch(self):
        v5={"schema":"r1_lane_change_observation_v5","status":"measured",
            "ego":{"lane_id":["A","B","0"]},
            "left":{"availability":"candidate","lane_id":["A","B","1"],"route_compatible":True,
                    "front_gap_m":30.,"rear_gap_m":25.,"front_ttc_s":8.,"rear_ttc_s":7.}}
        decision={"schema":"r1_lane_change_decision_lc2_v1","action":"change_left"}
        tracking={"status":"measured","lane_id":["A","B","2"],"lateral_error_m":0.1,"heading_error_rad":0.0}
        out=adapt_v5_for_lc3(v5,decision,tracking)
        self.assertEqual(out["status"],"unavailable")
        self.assertEqual(out["target_lane"]["availability"],"unavailable")
        self.assertFalse(out["target_lane"]["gap_acceptable"])
        self.assertIsNone(out["target_lateral_error_m"])
    def test_adapter_preserves_measured_tracking_and_screening(self):
        v5={"schema":"r1_lane_change_observation_v5","status":"measured",
            "ego":{"lane_id":["A","B","0"]},
            "left":{"availability":"candidate","lane_id":["A","B","1"],"route_compatible":True,
                    "front_gap_m":30.,"rear_gap_m":25.,"front_ttc_s":8.,"rear_ttc_s":7.}}
        decision={"schema":"r1_lane_change_decision_lc2_v1","action":"change_left"}
        tracking={"status":"measured","lane_id":["A","B","1"],"lateral_error_m":-0.4,
                  "heading_error_rad":0.03,"source":"native_meta_drive_lane_local_coordinates"}
        out=adapt_v5_for_lc3(v5,decision,tracking)
        self.assertEqual(out["target_lane"]["lane_id"],["A","B","1"])
        self.assertTrue(out["target_lane"]["gap_acceptable"])
        self.assertEqual(out["target_lateral_error_m"],-0.4)
        self.assertEqual(out["tracking_source"],tracking["source"])
    def test_adapter_fails_closed_when_any_gap_ttc_missing(self):
        v5={"schema":"r1_lane_change_observation_v5","status":"measured",
            "ego":{"lane_id":["A","B","0"]},
            "left":{"availability":"candidate","lane_id":["A","B","1"],"route_compatible":True,
                    "front_gap_m":30.,"rear_gap_m":25.,"front_ttc_s":8.}}
        decision={"schema":"r1_lane_change_decision_lc2_v1","action":"change_left"}
        tracking={"status":"measured","lane_id":["A","B","1"],"lateral_error_m":0.1,"heading_error_rad":0.0}
        out=adapt_v5_for_lc3(v5,decision,tracking)
        self.assertFalse(out["target_lane"]["gap_acceptable"])
        self.assertFalse(out["target_lane"]["gap_measurements_complete"])
    def test_adapter_does_not_infer_missing_gap_as_safe(self):
        v5={"schema":"r1_lane_change_observation_v5","status":"measured",
            "ego":{"lane_id":["A","B","0"]},
            "right":{"availability":"candidate","lane_id":["A","B","2"],"route_compatible":True}}
        decision={"schema":"r1_lane_change_decision_lc2_v1","action":"change_right"}
        tracking={"status":"measured","lane_id":["A","B","2"],"lateral_error_m":0.2,"heading_error_rad":0.0}
        out=adapt_v5_for_lc3(v5,decision,tracking)
        self.assertFalse(out["target_lane"]["gap_acceptable"])

class LC3TrackingReferenceTests(unittest.TestCase):
    def test_active_change_tracks_target_even_when_lc2_recommends_keep(self):
        records={"current":{"lane_id":"L0"},"left":{"lane_id":"L1"},"right":{"lane_id":"R1"}}
        key,decision=select_lc3_tracking_reference("change_left","L1","L0","L0",records)
        self.assertEqual(key,"left")
        self.assertEqual(decision["action"],"change_left")
    def test_active_target_is_tracked_as_current_after_lane_transition(self):
        records={"current":{"lane_id":"L1"},"left":{"lane_id":"L0"},"right":{"lane_id":"R1"}}
        key,decision=select_lc3_tracking_reference("change_left","L1","L0","L1",records)
        self.assertEqual(key,"current")
        self.assertEqual(decision["action"],"keep")
    def test_current_lane_tracking_can_complete_active_target(self):
        v5={"schema":"r1_lane_change_observation_v5","status":"measured",
            "ego":{"lane_id":"L1"},"left":{"availability":"candidate","lane_id":"L0"},
            "right":{"availability":"candidate","lane_id":"R1"}}
        decision={"schema":"r1_lane_change_decision_lc2_v1","action":"keep"}
        tracking={"status":"measured","lane_id":"L1","lateral_error_m":0.05,"heading_error_rad":0.01}
        out=adapt_v5_for_lc3(v5,decision,tracking,active_target_lane_id="L1")
        self.assertEqual(out["target_lane"]["availability"],"candidate")
        self.assertTrue(out["target_lane"]["gap_acceptable"])
    def test_return_tracks_recorded_origin_lane(self):
        records={"current":{"lane_id":"L1"},"left":{"lane_id":"L0"},"right":{"lane_id":"R1"}}
        key,decision=select_lc3_tracking_reference("return","L1","L0","L1",records)
        self.assertEqual(key,"left")
        self.assertEqual(decision["action"],"change_left")
    def test_missing_target_reference_fails_closed(self):
        key,decision=select_lc3_tracking_reference("change_right","R1","L0","L0",{"current":{"lane_id":"L0"}})
        self.assertIsNone(key)
        self.assertEqual(decision["action"],"keep")

class LC3Tests(unittest.TestCase):
    def test_default_maneuver_duration_remains_frozen(self):
        self.assertEqual(LC3Config().max_duration_s,8.0)

    def test_exploratory_extended_window_does_not_change_completion_thresholds(self):
        config=LC3Config(max_duration_s=10.0)
        self.assertEqual(config.max_duration_s,10.0)
        self.assertEqual(config.completion_lateral_error_m,0.35)
        self.assertEqual(config.completion_heading_error_rad,0.12)
        self.assertEqual(config.completion_stable_frames,8)
    def test_transition_receipt_is_emitted_once_not_repeated_each_frame(self):
        c=LC3Maneuver()
        first=c.update(obs("change_left"))
        second=c.update(obs("keep"))
        self.assertEqual(len(first["transitions"]),1)
        self.assertEqual(first["transitions"][0]["to"],"change_left")
        self.assertEqual(second["transitions"],[])
    def test_keep_when_no_reference_change(self):
        c=LC3Maneuver();r=c.update(obs());self.assertEqual(r["state"],"keep");self.assertEqual(r["actuator_execution"],"not_executed")
    def test_select_left_and_emit_bounded_candidate_only(self):
        c=LC3Maneuver();r=c.update(obs("change_left"));self.assertEqual(r["state"],"change_left");self.assertLessEqual(abs(r["steering_candidate"]),.35);self.assertEqual(r["actuator_execution"],"not_executed")
    def test_right_lane_negative_local_error_commands_negative_steering(self):
        c=LC3Maneuver()
        r=c.update(obs("change_right",lat=-0.5,hdg=0.0))
        self.assertEqual(r["state"],"change_right")
        self.assertLess(r["steering_candidate"],0)
        self.assertEqual(r["actuator_execution"],"not_executed")
    def test_left_lane_positive_local_error_commands_positive_steering(self):
        c=LC3Maneuver()
        r=c.update(obs("change_left",lat=0.5,hdg=0.0))
        self.assertEqual(r["state"],"change_left")
        self.assertGreater(r["steering_candidate"],0)
        self.assertEqual(r["actuator_execution"],"not_executed")
    def test_unavailable_target_aborts_to_keep(self):
        c=LC3Maneuver();c.update(obs("change_left"));r=c.update(obs(lane="L0",available=False));self.assertEqual(r["state"],"keep");self.assertEqual(r["reason"],"target_lane_no_longer_available")
    def test_gap_failure_aborts_to_keep(self):
        c=LC3Maneuver();c.update(obs("change_left"));r=c.update(obs(gap=False));self.assertEqual(r["state"],"keep");self.assertEqual(r["reason"],"target_gap_screen_failed")
    def test_exact_ten_and_five_second_windows_have_no_extra_action(self):
        c=LC3Maneuver(LC3Config(max_duration_s=10.0,return_max_duration_s=5.0))
        c.update(obs("change_left"))
        for _ in range(99):
            self.assertEqual(c.update(obs())["state"],"change_left")
        expired=c.update(obs())
        self.assertEqual(expired["reason"],"maneuver_timeout")
        self.assertIsNone(expired["steering_candidate"])
        for _ in range(49):
            self.assertEqual(c.update(obs(lat=.8))["state"],"return")
        self.assertEqual(c.update(obs(lat=.8))["reason"],"return_timeout")

    def test_eighth_stable_frame_at_exact_deadline_wins(self):
        c=LC3Maneuver(LC3Config(max_duration_s=10.0))
        c.update(obs("change_left"))
        for _ in range(92):
            c.update(obs())
        for _ in range(8):
            result=c.update(obs(lane="L1"))
        self.assertEqual(result["reason"],"target_lane_stable_completion")
        self.assertEqual(result["transitions"][0]["stable_frames"],8)

    def test_timeout_enters_return(self):
        c=LC3Maneuver(LC3Config(max_duration_s=.15));c.update(obs("change_left"));r=c.update(obs(),.1);r=c.update(obs(),.1);self.assertEqual(r["state"],"return");self.assertEqual(r["reason"],"maneuver_timeout")
    def test_timeout_does_not_apply_outbound_error_to_origin(self):
        from lane_change_action_adapter import LC3PreStepGate
        for side,target,lat in (("left","L1",2.01),("right","R1",-2.01)):
            with self.subTest(side=side):
                controller=LC3Maneuver(LC3Config(max_duration_s=.15))
                controller.update(obs("change_"+side,lat=lat))
                outbound=obs(lat=lat,hdg=-.019)
                outbound["target_lane"]["lane_id"]=target
                controller.update(outbound)
                timeout=controller.update(outbound)
                self.assertEqual(timeout["target_lane_id"],"L0")
                self.assertEqual(timeout["state"],"return")
                self.assertIsNone(timeout["steering_candidate"])
                self.assertIsNone(timeout["tracking_errors"])
                event=timeout["transitions"][0]
                self.assertEqual(event["reason"],"maneuver_timeout")
                self.assertEqual(event["target_lane_id"],target)
                self.assertEqual(event["tracking_errors"]["lateral_error_m"],lat)
                gate=LC3PreStepGate(enabled=True,steering_sign=1,steering_blend=.45)
                gate.observe(timeout)
                action,meta=gate.prepare([.2294,-.18])
                self.assertEqual(action,[.2294,-.18])
                self.assertFalse(meta["applied"])
                self.assertEqual(meta["reason"],"awaiting_origin_tracking")
                fresh=controller.update(obs(lane="L0",lat=-lat/2))
                gate.observe(fresh)
                _,meta=gate.prepare([.2294,-.18])
                self.assertTrue(meta["applied"])
                self.assertEqual(meta["receipt_target_lane_id"],"L0")
                self.assertLess(meta["candidate_steering"]*lat,0)

    def test_lane_exit_breaks_consecutive_hold_in_both_directions(self):
        c=LC3Maneuver(LC3Config(completion_stable_frames=2))
        c.update(obs("change_left"))
        c.update(obs(lane="L1"))
        away=obs(lane="L0")
        away["target_lane"]["lane_id"]="L1"
        self.assertEqual(c.update(away)["stable_frames"],0)
        self.assertEqual(c.update(obs(lane="L1"))["state"],"change_left")
        c.update(obs(lane="L1"))
        request=obs(lane="L1")
        request["right"]["lane_id"]="L0"
        request["target_lane"]["lane_id"]="L0"
        request["lc2_return_reference"]={"action":"return_to_origin","target_lane_id":"L0","side":"right"}
        self.assertEqual(c.update(request)["state"],"return")
        c.update(obs(lane="L0"))
        self.assertEqual(c.update(request)["stable_frames"],0)
        self.assertEqual(c.update(obs(lane="L0"))["state"],"return")
        self.assertEqual(c.update(obs(lane="L0"))["reason"],"returned_to_origin_lane")

    def test_stable_completion_on_deadline_frame_wins_over_timeout(self):
        c=LC3Maneuver(LC3Config(max_duration_s=.15,completion_stable_frames=2))
        c.update(obs("change_left"))
        c.update(obs(lane="L1",lat=0.0,hdg=0.0),.1)
        result=c.update(obs(lane="L1",lat=0.0,hdg=0.0),.1)
        self.assertEqual(result["state"],"keep")
        self.assertEqual(result["reason"],"target_lane_stable_completion")
        completed=[event for event in result["transitions"]
                   if event["reason"]=="target_lane_stable_completion"]
        self.assertEqual(len(completed),1)
        self.assertEqual(completed[0]["stable_frames"],2)
    def test_return_rejects_tracking_for_non_origin_lane(self):
        c=LC3Maneuver(LC3Config(max_duration_s=.15,completion_stable_frames=2))
        c.update(obs("change_left"))
        c.update(obs(),.1)
        c.update(obs(),.1)
        wrong=obs(lane="L1")
        wrong["target_lane"]["lane_id"]="R1"
        r=c.update(wrong,.1)
        self.assertEqual(r["state"],"keep")
        self.assertEqual(r["reason"],"origin_lane_tracking_unavailable")
    def test_return_has_independent_bounded_timeout(self):
        c=LC3Maneuver(LC3Config(max_duration_s=.15,return_max_duration_s=.25,completion_stable_frames=2))
        c.update(obs("change_left"))
        c.update(obs(),.1)
        c.update(obs(),.1)
        for _ in range(3):
            r=c.update(obs(lane="L0",lat=.8),.1)
        self.assertEqual(r["state"],"keep")
        self.assertEqual(r["reason"],"return_timeout")

    def test_return_requires_stable_origin_lane(self):
        c=LC3Maneuver(LC3Config(max_duration_s=.15,completion_stable_frames=2))
        c.update(obs("change_left"))
        c.update(obs(),.1)
        r=c.update(obs(),.1)
        self.assertEqual(r["state"],"return")
        r=c.update(obs(lane="L0",lat=.8),.1)
        self.assertEqual(r["state"],"return")
        r=c.update(obs(lane="L0",lat=0.0),.1)
        self.assertEqual(r["state"],"return")
        r=c.update(obs(lane="L0",lat=0.0),.1)
        self.assertEqual(r["state"],"keep")
        self.assertEqual(r["reason"],"returned_to_origin_lane")
        returned=[x for x in r["transitions"] if x["reason"]=="returned_to_origin_lane"]
        self.assertEqual(len(returned),1)
        self.assertEqual(returned[0]["stable_frames"],2)
        self.assertEqual(returned[0]["origin_lane_id"],"L0")
    def test_completion_transition_preserves_target_lane_id(self):
        c=LC3Maneuver(LC3Config(completion_stable_frames=1))
        c.update(obs("change_left"))
        r=c.update(obs(lane="L1"))
        self.assertEqual(r["state"],"keep")
        self.assertEqual(r["transitions"][0]["reason"],"target_lane_stable_completion")
        self.assertEqual(r["transitions"][0]["target_lane_id"],"L1")
    def test_stable_target_lane_completes(self):
        c=LC3Maneuver(LC3Config(completion_stable_frames=2));c.update(obs("change_left"));c.update(obs(lane="L1"));r=c.update(obs(lane="L1"));self.assertEqual(r["state"],"keep");self.assertEqual(r["reason"],"target_lane_stable_completion")
    def test_bad_dt_rejected(self):
        with self.assertRaises(ValueError):LC3Maneuver().update(obs(),2)

    def test_stable_completion_retains_origin_for_later_return(self):
        c=LC3Maneuver(LC3Config(completion_stable_frames=2))
        c.update(obs("change_left",lane="L0"))
        c.update(obs(lane="L1"))
        result=c.update(obs(lane="L1"))
        self.assertEqual(result["state"],"keep")
        self.assertTrue(c.return_available)
        self.assertEqual(c.last_completed_origin_lane_id,"L0")
        self.assertEqual(c.last_completed_target_lane_id,"L1")
        self.assertEqual(c.origin_lane_id,"L0")

    def test_explicit_safe_return_starts_after_completed_pass(self):
        c=LC3Maneuver(LC3Config(completion_stable_frames=2))
        c.update(obs("change_left",lane="L0"))
        c.update(obs(lane="L1"))
        c.update(obs(lane="L1"))
        return_obs=obs(lane="L1")
        return_obs["target_lane"]["lane_id"]="L0"
        return_obs["left"]={"availability":"candidate","route_compatible":True,"lane_id":"L0"}
        return_obs["lc2_return_reference"]={"action":"return_to_origin","side":"left",
                                             "target_lane_id":"L0"}
        result=c.update(return_obs)
        self.assertEqual(result["state"],"return")
        self.assertEqual(result["reason"],"lc2_return_candidate_selected")
        self.assertEqual(c.target_lane_id,"L0")
        self.assertFalse(c.return_available)

    def test_explicit_return_rejects_incomplete_target_gap_evidence(self):
        c=LC3Maneuver(LC3Config(completion_stable_frames=1))
        c.update(obs("change_left",lane="L0"))
        c.update(obs(lane="L1"))
        return_obs=obs(lane="L1")
        return_obs["target_lane"]["lane_id"]="L0"
        return_obs["left"]={"availability":"candidate","route_compatible":True,"lane_id":"L0"}
        return_obs["lc2_return_reference"]={"action":"return_to_origin","side":"left",
                                             "target_lane_id":"L0"}
        return_obs["target_lane"]["gap_measurements_complete"]=False
        result=c.update(return_obs)
        self.assertEqual(result["state"],"keep")
        self.assertTrue(c.return_available)

    def test_explicit_return_rejects_tracking_for_wrong_lane_id(self):
        c=LC3Maneuver(LC3Config(completion_stable_frames=1))
        c.update(obs("change_left",lane="L0"))
        c.update(obs(lane="L1"))
        return_obs=obs(lane="L1")
        return_obs["target_lane"]["lane_id"]="WRONG"
        return_obs["left"]={"availability":"candidate","route_compatible":True,"lane_id":"L0"}
        return_obs["lc2_return_reference"]={"action":"return_to_origin","side":"left",
                                             "target_lane_id":"L0"}
        result=c.update(return_obs)
        self.assertEqual(result["state"],"keep")
        self.assertTrue(c.return_available)

    def test_explicit_return_requires_recorded_origin_lane_identity(self):
        c=LC3Maneuver(LC3Config(completion_stable_frames=1))
        c.update(obs("change_left",lane="L0"))
        c.update(obs(lane="L1"))
        return_obs=obs(lane="L1")
        return_obs["left"]={"availability":"candidate","route_compatible":True,"lane_id":"WRONG"}
        return_obs["lc2_return_reference"]={"action":"return_to_origin","side":"left",
                                             "target_lane_id":"L0"}
        result=c.update(return_obs)
        self.assertEqual(result["state"],"keep")
        self.assertTrue(c.return_available)

    def test_explicit_return_completes_only_after_stable_origin_hold(self):
        c=LC3Maneuver(LC3Config(completion_stable_frames=2))
        c.update(obs("change_left",lane="L0"))
        c.update(obs(lane="L1"))
        c.update(obs(lane="L1"))
        return_obs=obs(lane="L1")
        return_obs["target_lane"]["lane_id"]="L0"
        return_obs["left"]={"availability":"candidate","route_compatible":True,"lane_id":"L0"}
        return_obs["lc2_return_reference"]={"action":"return_to_origin","side":"left",
                                             "target_lane_id":"L0"}
        c.update(return_obs)
        origin=obs(lane="L0")
        origin["target_lane"]={"availability":"candidate","lane_id":"L0",
                               "route_compatible":True,"gap_acceptable":True}
        c.update(origin)
        result=c.update(origin)
        self.assertEqual(result["state"],"keep")
        self.assertEqual(result["reason"],"returned_to_origin_lane")
        self.assertFalse(c.return_available)

class LC3IdleDecisionHandoffTests(unittest.TestCase):
    def test_fresh_lc2_left_decision_initializes_tracking_target(self):
        decision={"schema":"r1_lane_change_decision_lc2_v1","action":"change_left",
                  "execution":"not_executed","reason_codes":["left_candidate_passed_screening"]}
        tracking={"left":{"lane_id":["road","section",0]},"current":{"lane_id":["road","section",1]}}
        key,selected=select_lc3_tracking_reference(
            "keep",None,["road","section",1],["road","section",1],tracking,
            lc2_decision=decision)
        self.assertEqual(key,"left")
        self.assertEqual(selected["action"],"change_left")

    def test_fresh_lc2_right_decision_initializes_tracking_target(self):
        decision={"schema":"r1_lane_change_decision_lc2_v1","action":"change_right"}
        tracking={"right":{"lane_id":["road","section",2]},"current":{"lane_id":["road","section",1]}}
        key,selected=select_lc3_tracking_reference(
            "keep",None,["road","section",1],["road","section",1],tracking,
            lc2_decision=decision)
        self.assertEqual(key,"right")
        self.assertEqual(selected["action"],"change_right")

    def test_pending_return_selects_recorded_origin_lane_for_tracking(self):
        decision={"schema":"r1_lane_change_decision_lc2_v1","action":"return_to_origin",
                  "target_lane_id":["road","section",0]}
        tracking={"current":{"lane_id":["road","section",1]},
                  "left":{"lane_id":["road","section",0]},
                  "right":{"lane_id":["road","section",2]}}
        key,selected=select_lc3_tracking_reference(
            "keep",None,["road","section",0],["road","section",1],
            tracking,lc2_decision=decision)
        self.assertEqual(key,"left")
        self.assertEqual(selected["action"],"change_left")
        self.assertEqual(selected["selected_lane_id"],["road","section",0])

    def test_pending_return_without_origin_lane_reference_fails_closed(self):
        decision={"schema":"r1_lane_change_decision_lc2_v1","action":"return_to_origin",
                  "target_lane_id":["road","section",0]}
        key,selected=select_lc3_tracking_reference(
            "keep",None,["road","section",0],["road","section",1],
            {"current":{"lane_id":["road","section",1]},
             "right":{"lane_id":["road","section",2]}},
            lc2_decision=decision)
        self.assertIsNone(key)
        self.assertEqual(selected["action"],"keep")

    def test_idle_keep_does_not_start_maneuver(self):
        decision={"schema":"r1_lane_change_decision_lc2_v1","action":"keep"}
        key,selected=select_lc3_tracking_reference("keep",None,None,["road","section",1],
            {"current":{"lane_id":["road","section",1]}},lc2_decision=decision)
        self.assertEqual(key,"current")
        self.assertEqual(selected["action"],"keep")

    def test_active_maneuver_ignores_fresh_opposite_lc2_advice(self):
        decision={"schema":"r1_lane_change_decision_lc2_v1","action":"change_right"}
        tracking={"left":{"lane_id":["road","section",0]},"right":{"lane_id":["road","section",2]}}
        key,selected=select_lc3_tracking_reference(
            "change_left",["road","section",0],["road","section",1],
            ["road","section",1],tracking,lc2_decision=decision)
        self.assertEqual(key,"left")
        self.assertEqual(selected["action"],"change_left")


class LC3TargetGapSemanticsTests(unittest.TestCase):
    def _observation(self):
        return {
            "schema":"r1_lane_change_observation_v5","status":"measured",
            "ego":{"lane_id":["road","section",1]},
            "left":{"availability":"candidate","lane_id":["road","section",0],
                    "route_compatible":True,"front_gap_m":22.0,"front_ttc_s":None,
                    "rear_gap_m":None,"rear_ttc_s":None,
                    "field_validity":{"front":True,"rear":False}},
            "right":{"availability":"no_adjacent_reference_lane","lane_id":None},
        }

    def test_non_closing_ttc_and_absent_rear_actor_are_non_applicable(self):
        decision={"schema":"r1_lane_change_decision_lc2_v1","action":"change_left",
                  "selected_lane_id":["road","section",0],
                  "candidates":{"left":{"eligible":True}}}
        tracking={"status":"measured","lane_id":["road","section",0],
                  "lateral_error_m":0.2,"heading_error_rad":0.01}
        result=adapt_v5_for_lc3(self._observation(),decision,tracking)
        self.assertEqual(result["target_lane"]["availability"],"candidate")
        self.assertTrue(result["target_lane"]["gap_acceptable"])
        self.assertTrue(result["target_lane"]["gap_measurements_complete"])

    def test_present_actor_below_gap_gate_remains_rejected(self):
        observation=self._observation()
        observation["left"]["front_gap_m"]=14.9
        decision={"schema":"r1_lane_change_decision_lc2_v1","action":"change_left"}
        tracking={"status":"measured","lane_id":["road","section",0],
                  "lateral_error_m":0.2,"heading_error_rad":0.01}
        result=adapt_v5_for_lc3(observation,decision,tracking)
        self.assertFalse(result["target_lane"]["gap_acceptable"])

class LC3ConnectedSegmentContinuationTests(unittest.TestCase):
    def test_same_ordinal_and_connected_road_nodes_continue(self):
        controller=LC3Maneuver()
        controller.state="change_left"
        controller.target_lane_id=[">>>","1S0_0_","1"]
        controller.origin_lane_id=[">>>","1S0_0_","2"]
        self.assertTrue(controller.follow_connected_lane(["1S0_0_","2S0_0_","1"]))
        self.assertEqual(controller.target_lane_id,["1S0_0_","2S0_0_","1"])
        self.assertEqual(controller.state,"change_left")

    def test_disconnected_road_segment_cannot_continue(self):
        controller=LC3Maneuver()
        controller.state="change_left"
        controller.target_lane_id=[">>>","1S0_0_","1"]
        self.assertFalse(controller.follow_connected_lane(["other","2S0_0_","1"]))
        self.assertEqual(controller.target_lane_id,[">>>","1S0_0_","1"])

    def test_wrong_lane_ordinal_cannot_continue(self):
        controller=LC3Maneuver()
        controller.state="change_left"
        controller.target_lane_id=[">>>","1S0_0_","1"]
        self.assertFalse(controller.follow_connected_lane(["1S0_0_","2S0_0_","2"]))

    def test_idle_or_return_cannot_remap_target(self):
        controller=LC3Maneuver()
        controller.target_lane_id=[">>>","1S0_0_","1"]
        for state in ("keep","return"):
            controller.state=state
            self.assertFalse(controller.follow_connected_lane(["1S0_0_","2S0_0_","1"]))


class LC3ConnectedLanePairTopologyTests(unittest.TestCase):
    def _observation(self,current_id,current_next,left_id,left_next,right_id=None,right_next=None):
        return {
            "schema":"r1_lane_change_observation_v5","status":"measured",
            "ego":{"lane_id":current_id},
            "current_lane":{"lane_id":current_id,"connected_next_lane_ids":current_next},
            "left":{"availability":"candidate" if left_id is not None else "no_adjacent_reference_lane",
                    "lane_id":left_id,"connected_next_lane_ids":left_next},
            "right":{"availability":"candidate" if right_id is not None else "no_adjacent_reference_lane",
                     "lane_id":right_id,"connected_next_lane_ids":right_next},
        }

    def _old_and_next(self):
        return (["A","B","2"],["A","B","1"],["B","C","2"],["B","C","1"])

    def test_outbound_continuity_remaps_both_origin_and_target_by_native_links(self):
        origin,target,origin_next,target_next=self._old_and_next()
        controller=LC3Maneuver()
        controller.state="change_left"
        controller.origin_lane_id=origin
        controller.target_lane_id=target
        before=self._observation(origin,[origin_next],target,[target_next])
        self.assertFalse(controller.follow_connected_lane_topology(origin,before))
        after=self._observation(origin_next,[["C","D","2"]],target_next,[["C","D","1"]])
        self.assertTrue(controller.follow_connected_lane_topology(origin_next,after))
        self.assertEqual(controller.origin_lane_id,origin_next)
        self.assertEqual(controller.target_lane_id,target_next)

    def test_outbound_continuity_also_works_when_ego_enters_target_successor_first(self):
        origin,target,origin_next,target_next=self._old_and_next()
        controller=LC3Maneuver()
        controller.state="change_left"
        controller.origin_lane_id=origin
        controller.target_lane_id=target
        before=self._observation(origin,[origin_next],target,[target_next])
        controller.follow_connected_lane_topology(origin,before)
        after=self._observation(target_next,[["C","D","1"]],origin_next,[["C","D","2"]])
        self.assertTrue(controller.follow_connected_lane_topology(target_next,after))
        self.assertEqual(controller.origin_lane_id,origin_next)
        self.assertEqual(controller.target_lane_id,target_next)

    def test_pending_return_continuity_remaps_recorded_origin_and_occupied_lane(self):
        origin,target,origin_next,target_next=self._old_and_next()
        controller=LC3Maneuver()
        controller.state="keep"
        controller.return_available=True
        controller.origin_lane_id=origin
        controller.last_completed_origin_lane_id=origin
        controller.last_completed_target_lane_id=target
        before=self._observation(target,[target_next],origin,[origin_next])
        self.assertFalse(controller.follow_connected_lane_topology(target,before))
        after=self._observation(target_next,[["C","D","1"]],origin_next,[["C","D","2"]])
        self.assertTrue(controller.follow_connected_lane_topology(target_next,after))
        self.assertEqual(controller.last_completed_origin_lane_id,origin_next)
        self.assertEqual(controller.last_completed_target_lane_id,target_next)
        self.assertEqual(controller.origin_lane_id,origin_next)

    def test_active_return_continuity_remaps_return_target_and_occupied_lane(self):
        origin,target,origin_next,target_next=self._old_and_next()
        controller=LC3Maneuver()
        controller.state="return"
        controller.origin_lane_id=origin
        controller.target_lane_id=origin
        controller.last_completed_origin_lane_id=origin
        controller.last_completed_target_lane_id=target
        before=self._observation(target,[target_next],origin,[origin_next])
        controller.follow_connected_lane_topology(target,before)
        after=self._observation(target_next,[["C","D","1"]],origin_next,[["C","D","2"]])
        self.assertTrue(controller.follow_connected_lane_topology(target_next,after))
        self.assertEqual(controller.origin_lane_id,origin_next)
        self.assertEqual(controller.target_lane_id,origin_next)
        self.assertEqual(controller.last_completed_origin_lane_id,origin_next)
        self.assertEqual(controller.last_completed_target_lane_id,target_next)

    def test_ambiguous_or_unobserved_counterpart_fails_closed(self):
        origin,target,origin_next,target_next=self._old_and_next()
        controller=LC3Maneuver()
        controller.state="change_left"
        controller.origin_lane_id=origin
        controller.target_lane_id=target
        before=self._observation(origin,[origin_next],target,[target_next,["B","C","0"]])
        controller.follow_connected_lane_topology(origin,before)
        ambiguous=self._observation(origin_next,[],target_next,[],["B","C","0"],[])
        self.assertFalse(controller.follow_connected_lane_topology(origin_next,ambiguous))
        self.assertEqual(controller.origin_lane_id,origin)
        self.assertEqual(controller.target_lane_id,target)


class LC3ConnectedSegmentCompletionTests(unittest.TestCase):
    def test_connected_target_completes_after_eight_measured_stable_frames(self):
        controller=LC3Maneuver()
        old=[">>>","1S0_0_","1"]
        new=["1S0_0_","2S0_0_","1"]
        controller.state="change_left"
        controller.target_lane_id=old
        controller.origin_lane_id=[">>>","1S0_0_","2"]
        self.assertTrue(controller.follow_connected_lane(new))
        for step in range(8):
            observation=obs("keep",lane=new,lat=0.2,hdg=0.02)
            observation["target_lane"]["lane_id"]=new
            receipt=controller.update(observation,dt=0.1)
            if step<7:
                self.assertEqual(receipt["state"],"change_left")
                self.assertEqual(receipt["stable_frames"],step+1)
            else:
                self.assertEqual(receipt["state"],"keep")
                completed=[x for x in receipt["transitions"]
                           if x["reason"]=="target_lane_stable_completion"]
                self.assertEqual(len(completed),1)
                self.assertEqual(completed[0]["stable_frames"],8)
                self.assertAlmostEqual(completed[0]["elapsed_s"],0.8)

    def test_connected_target_outside_tolerance_does_not_complete(self):
        controller=LC3Maneuver()
        old=[">>>","1S0_0_","1"]
        new=["1S0_0_","2S0_0_","1"]
        controller.state="change_left"
        controller.target_lane_id=old
        controller.origin_lane_id=[">>>","1S0_0_","2"]
        self.assertTrue(controller.follow_connected_lane(new))
        for _ in range(12):
            observation=obs("keep",lane=new,lat=0.38,hdg=0.02)
            observation["target_lane"]["lane_id"]=new
            receipt=controller.update(observation,dt=0.1)
            self.assertEqual(receipt["state"],"change_left")
            self.assertEqual(receipt["stable_frames"],0)


if __name__=="__main__":unittest.main()
