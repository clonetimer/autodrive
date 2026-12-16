"""LC-3 isolated lane-change maneuver state machine and lateral-control candidate.

This module is deliberately not wired to the production R1 v4.2 agent or live
vehicle actuator. It consumes measured simulator observations and emits a
bounded *candidate* steering request for offline evaluation only. Screening
thresholds are experiment parameters, not safety limits.
"""
from __future__ import annotations
from dataclasses import dataclass, asdict
import math

STATES={"keep","change_left","change_right","return"}

@dataclass(frozen=True)
class LC3Config:
    max_duration_s: float = 8.0
    completion_lateral_error_m: float = 0.35
    completion_heading_error_rad: float = 0.12
    completion_stable_frames: int = 8
    lateral_kp: float = 0.12
    heading_kp: float = 0.65
    max_steering_candidate: float = 0.35
    return_max_duration_s: float = 5.0

    def validate(self):
        values=asdict(self)
        if any(not math.isfinite(v) for v in values.values()):
            raise ValueError("LC-3 config values must be finite")
        if self.max_duration_s<=0 or self.return_max_duration_s<=0 or self.completion_lateral_error_m<=0 or self.completion_heading_error_rad<=0:
            raise ValueError("LC-3 timing and completion tolerances must be positive")
        if type(self.completion_stable_frames) is not int or self.completion_stable_frames<1:
            raise ValueError("completion_stable_frames must be a positive integer")
        if self.lateral_kp<0 or self.heading_kp<0 or not 0<self.max_steering_candidate<=1:
            raise ValueError("invalid LC-3 controller gains or steering bound")

class LC3Maneuver:
    """One maneuver at a time; no actuator calls and no route/safety-assist use."""
    def __init__(self,config:LC3Config|None=None):
        self.config=config or LC3Config()
        self.config.validate()
        self.state="keep"
        self.elapsed_s=0.0
        self.stable_frames=0
        self.target_lane_id=None
        self.origin_lane_id=None
        self.last_completed_origin_lane_id=None
        self.last_completed_target_lane_id=None
        self._lane_a_successor_ids=[]
        self._lane_b_successor_ids=[]
        self.return_available=False
        self.reason="initial_keep"
        self.transitions=[]

    @staticmethod
    def _finite(value):
        return type(value) in (int,float) and math.isfinite(value)

    def reset(self,lane_id=None):
        self.state="keep";self.elapsed_s=0.;self.stable_frames=0
        self.target_lane_id=None;self.origin_lane_id=lane_id
        self.last_completed_origin_lane_id=None;self.last_completed_target_lane_id=None
        self._clear_lane_continuity()
        self.return_available=False
        self.reason="reset";self.transitions=[]

    def _transition(self,state,reason,lane_id=None):
        if state not in STATES:raise ValueError("unknown LC-3 state")
        previous=self.state
        previous_target=self.target_lane_id
        transition_target=lane_id if lane_id is not None else previous_target
        # Snapshot counters BEFORE resetting them for the next maneuver state.
        completed_stable_frames=self.stable_frames
        completed_elapsed_s=self.elapsed_s
        completed_origin_lane_id=self.origin_lane_id
        self.state=state;self.reason=reason;self.stable_frames=0;self.elapsed_s=0.
        if state in ("change_left","change_right"):
            self.target_lane_id=lane_id
        elif state=="return":
            self.target_lane_id=self.origin_lane_id
        elif state=="keep":
            self.target_lane_id=None
        # Preserve the evidence that caused a terminal transition before
        # resetting the maneuver counters. Without this snapshot, the receipt
        # reports stable_frames=0 after a successful N-frame completion and
        # downstream acceptance cannot independently verify the hold window.
        self.transitions.append({"from":previous,"to":state,"reason":reason,
                                 "target_lane_id":transition_target,
                                 "stable_frames":completed_stable_frames,
                                 "elapsed_s":completed_elapsed_s,
                                 "origin_lane_id":completed_origin_lane_id})

    def follow_connected_lane(self, current_lane_id):
        """Continue tracking only across an explicit native road-segment link.

        The old lane's downstream road node must equal the new lane's upstream
        node, and the lane ordinal must be identical. No index-only remapping.
        This operation is restricted to a physically occupied target lane.
        """
        old=self.target_lane_id
        new=current_lane_id
        if self.state not in ("change_left","change_right") or not (
            isinstance(old,list) and isinstance(new,list) and len(old)==len(new)==3
        ):
            return False
        if old==new or old[1]!=new[0] or old[2]!=new[2]:
            return False
        self.target_lane_id=list(new)
        self.reason="connected_target_lane_segment_continuation"
        return True

    @staticmethod
    def _successors_for_lane(observation,lane_id):
        """Return explicitly reported native successor IDs; None means lane not observed."""
        if lane_id is None or not isinstance(observation,dict):
            return None
        current=observation.get("current_lane") or {}
        if current.get("lane_id")==lane_id:
            value=current.get("connected_next_lane_ids")
            return [list(item) for item in value if isinstance(item,(list,tuple))] if isinstance(value,list) else []
        for side in ("left","right"):
            item=observation.get(side) or {}
            if item.get("lane_id")==lane_id:
                value=item.get("connected_next_lane_ids")
                return [list(entry) for entry in value if isinstance(entry,(list,tuple))] if isinstance(value,list) else []
        return None

    def _clear_lane_continuity(self):
        self._lane_a_successor_ids=[]
        self._lane_b_successor_ids=[]

    def follow_connected_lane_topology(self,current_lane_id,observation):
        """Remap both maneuver lanes only through observed native successor links.

        Lane A is the recorded origin/return lane; lane B is the lane occupied
        after the outbound change. The current ego lane may be either A or B.
        A segment transition is accepted only when the other lane's exact
        connected successor is present as a current adjacent reference lane.
        """
        if self.state in ("change_left","change_right"):
            lane_a=self.origin_lane_id
            lane_b=self.target_lane_id
            mode="outbound"
        elif self.state=="keep" and self.return_available:
            lane_a=self.last_completed_origin_lane_id
            lane_b=self.last_completed_target_lane_id
            mode="pending_return"
        elif self.state=="return":
            lane_a=self.origin_lane_id
            lane_b=self.last_completed_target_lane_id
            mode="returning"
        else:
            return False
        if lane_a is None or lane_b is None or current_lane_id is None:
            return False

        observed_a=self._successors_for_lane(observation,lane_a)
        observed_b=self._successors_for_lane(observation,lane_b)
        if observed_a is not None:
            self._lane_a_successor_ids=observed_a
        if observed_b is not None:
            self._lane_b_successor_ids=observed_b

        adjacent_ids=[]
        for side in ("left","right"):
            lane_id=(observation.get(side) or {}).get("lane_id")
            if lane_id is not None:
                adjacent_ids.append(lane_id)

        next_a=None
        next_b=None
        if current_lane_id in self._lane_a_successor_ids and current_lane_id not in self._lane_b_successor_ids:
            matches=[lane_id for lane_id in self._lane_b_successor_ids if lane_id in adjacent_ids]
            if len(matches)==1:
                next_a=current_lane_id
                next_b=matches[0]
        elif current_lane_id in self._lane_b_successor_ids and current_lane_id not in self._lane_a_successor_ids:
            matches=[lane_id for lane_id in self._lane_a_successor_ids if lane_id in adjacent_ids]
            if len(matches)==1:
                next_a=matches[0]
                next_b=current_lane_id
        if next_a is None or next_b is None:
            return False

        if mode=="outbound":
            self.origin_lane_id=next_a
            self.target_lane_id=next_b
        elif mode=="pending_return":
            self.last_completed_origin_lane_id=next_a
            self.last_completed_target_lane_id=next_b
            self.origin_lane_id=next_a
        else:
            self.origin_lane_id=next_a
            self.target_lane_id=next_a
            self.last_completed_origin_lane_id=next_a
            self.last_completed_target_lane_id=next_b

        self._lane_a_successor_ids=self._successors_for_lane(observation,next_a) or []
        self._lane_b_successor_ids=self._successors_for_lane(observation,next_b) or []
        self.reason="connected_lane_pair_segment_continuation"
        return True

    def _deadline_reached(self, limit):
        # 100 additions of 0.1 can yield 9.99999999999998. Do not schedule
        # an extra command after processing the final measured frame.
        return self.elapsed_s >= limit or math.isclose(
            self.elapsed_s, limit, rel_tol=0., abs_tol=1e-12)

    def update(self,observation,dt=0.1):
        if not isinstance(observation,dict) or observation.get("schema")!="r1_lane_change_observation_v5":
            raise ValueError("expected r1_lane_change_observation_v5")
        if not self._finite(dt) or dt<=0 or dt>1:
            raise ValueError("dt must be finite and in (0,1]")
        transition_start=len(self.transitions)
        status=observation.get("status")
        current=observation.get("current_lane") or {}
        current_id=current.get("lane_id")
        if self.state=="keep" and current_id is not None and self.origin_lane_id is None:
            self.origin_lane_id=current_id
        if status!="measured":
            if self.state!="keep":
                was_return=self.state=="return"
                self._transition("keep","observation_unavailable")
                self._clear_lane_continuity()
                if was_return:
                    self.origin_lane_id=current_id
                    self.return_available=False
                    self.last_completed_origin_lane_id=None
                    self.last_completed_target_lane_id=None
            return self.receipt(None,None,False,self.transitions[transition_start:])
        self.elapsed_s+=dt
        decision=observation.get("lc2_reference") or {}
        action=decision.get("action","keep")
        if self.state=="keep":
            return_reference=observation.get("lc2_return_reference") or {}
            if self.return_available:
                if return_reference.get("action")=="return_to_origin":
                    desired=self.last_completed_origin_lane_id
                    candidate_side=return_reference.get("side")
                    candidate=observation.get(candidate_side) if candidate_side in ("left","right") else None
                    if (desired is not None and desired==return_reference.get("target_lane_id")
                            and current_id==self.last_completed_target_lane_id
                            and isinstance(candidate,dict)
                            and candidate.get("availability")=="candidate"
                            and candidate.get("lane_id")==desired
                            and candidate.get("route_compatible") is True
                            and (observation.get("target_lane") or {}).get("availability")=="candidate"
                            and (observation.get("target_lane") or {}).get("lane_id")==desired
                            and (observation.get("target_lane") or {}).get("route_compatible") is True
                            and (observation.get("target_lane") or {}).get("gap_acceptable") is True
                            and (observation.get("target_lane") or {}).get("gap_measurements_complete") is True):
                        self.origin_lane_id=desired
                        self._transition("return","lc2_return_candidate_selected",desired)
                        self.return_available=False
                # While a completed pass still has a pending return obligation,
                # do not start an unrelated second lane change.
            elif action in ("change_left","change_right"):
                side=action.removeprefix("change_")
                candidate=observation.get(side) or {}
                if candidate.get("availability")=="candidate" and candidate.get("route_compatible") is True:
                    self.origin_lane_id=current_id
                    self.last_completed_origin_lane_id=None
                    self.last_completed_target_lane_id=None
                    self._clear_lane_continuity()
                    self._transition(action,"lc2_candidate_selected",candidate.get("lane_id"))
        else:
            target=observation.get("target_lane") or {}
            if self.state=="return" and target.get("lane_id")!=self.origin_lane_id:
                self._transition("keep","origin_lane_tracking_unavailable")
                self._clear_lane_continuity()
                self.origin_lane_id=current_id
                self.return_available=False
                self.last_completed_origin_lane_id=None
                self.last_completed_target_lane_id=None
            elif target.get("availability")!="candidate" or target.get("route_compatible") is not True:
                was_return=self.state=="return"
                self._transition("keep","target_lane_no_longer_available")
                self._clear_lane_continuity()
                if was_return:
                    self.origin_lane_id=current_id
                    self.return_available=False
                    self.last_completed_origin_lane_id=None
                    self.last_completed_target_lane_id=None
            elif target.get("gap_acceptable") is not True:
                was_return=self.state=="return"
                self._transition("keep","target_gap_screen_failed")
                self._clear_lane_continuity()
                if was_return:
                    self.origin_lane_id=current_id
                    self.return_available=False
                    self.last_completed_origin_lane_id=None
                    self.last_completed_target_lane_id=None
            elif current_id!=self.target_lane_id:
                # Occupancy must be consecutive even if the vehicle leaves and
                # re-enters the same lane with otherwise in-tolerance geometry.
                self.stable_frames=0
            elif self.state=="return" and current_id==self.origin_lane_id:
                lat=observation.get("target_lateral_error_m")
                hdg=observation.get("target_heading_error_rad")
                if self._finite(lat) and self._finite(hdg) and abs(lat)<=self.config.completion_lateral_error_m and abs(hdg)<=self.config.completion_heading_error_rad:
                    self.stable_frames+=1
                else:self.stable_frames=0
                if self.stable_frames>=self.config.completion_stable_frames:
                    self._transition("keep","returned_to_origin_lane")
                    self._clear_lane_continuity()
                    self.origin_lane_id=current_id
                    self.return_available=False
                    self.last_completed_origin_lane_id=None
                    self.last_completed_target_lane_id=None
            elif self.state in ("change_left","change_right") and current_id==self.target_lane_id:
                lat=observation.get("target_lateral_error_m")
                hdg=observation.get("target_heading_error_rad")
                if self._finite(lat) and self._finite(hdg) and abs(lat)<=self.config.completion_lateral_error_m and abs(hdg)<=self.config.completion_heading_error_rad:
                    self.stable_frames+=1
                else:self.stable_frames=0
                if self.stable_frames>=self.config.completion_stable_frames:
                    completed_origin=self.origin_lane_id
                    completed_target=self.target_lane_id
                    self._transition("keep","target_lane_stable_completion")
                    self.last_completed_origin_lane_id=completed_origin
                    self.last_completed_target_lane_id=completed_target
                    self.return_available=(completed_origin is not None
                                           and completed_target is not None
                                           and completed_origin!=completed_target)
        # Evaluate stable completion/return on the current measured frame before
        # expiring the maneuver. Otherwise the 8th consecutive in-tolerance
        # frame can be discarded at the deadline (observed at seed 58006).
        if self.state in ("change_left","change_right") and self._deadline_reached(self.config.max_duration_s):
            self._transition("return","maneuver_timeout")
            # This observation still measures the expired outbound lane. Retain
            # those errors on its event only. The next post-step observation
            # must independently measure the origin before LC-3 can resume.
            self.transitions[-1]["tracking_errors"]={
                "lateral_error_m":observation.get("target_lateral_error_m"),
                "heading_error_rad":observation.get("target_heading_error_rad"),
            }
            return self.receipt(None,None,False,self.transitions[transition_start:])
        elif self.state=="return" and self._deadline_reached(self.config.return_max_duration_s):
            self._transition("keep","return_timeout")
            self._clear_lane_continuity()
            self.origin_lane_id=current_id
            self.return_available=False
            self.last_completed_origin_lane_id=None
            self.last_completed_target_lane_id=None
        lateral=observation.get("target_lateral_error_m")
        heading=observation.get("target_heading_error_rad")
        steer=None
        if self.state in ("change_left","change_right","return") and self._finite(lateral) and self._finite(heading):
            # Real closed-loop trace (P2 48104244704, dense_progress/58001):
            # steering -0.35 moved ego y from +0.15 to -0.32 m and increased
            # target-lane lateral error from +3.35 to +3.82 m. The prior
            # negative lateral-feedback sign drove *away* from the target.
            # Positive lane-local lateral error therefore needs positive
            # steering; positive ego-minus-lane heading error needs negative
            # steering. Retain frozen gains and steering bound.
            raw=(self.config.lateral_kp*float(lateral)-self.config.heading_kp*float(heading))
            steer=max(-self.config.max_steering_candidate,min(self.config.max_steering_candidate,raw))
        return self.receipt(steer,{"lateral_error_m":lateral,"heading_error_rad":heading},False,
                            self.transitions[transition_start:])

    def receipt(self,steering,errors,executed,transitions=None):
        return {"schema":"r1_lane_change_lc3_candidate_v1","state":self.state,
                "origin_lane_id":self.origin_lane_id,"target_lane_id":self.target_lane_id,
                "elapsed_s":self.elapsed_s,"stable_frames":self.stable_frames,
                "reason":self.reason,"transitions":list(self.transitions if transitions is None else transitions),
                "steering_candidate":steering,"tracking_errors":errors,
                "actuator_execution":"not_executed" if not executed else "executed",
                "limitations":["offline candidate only; no vehicle actuator is called",
                               "steering sign and gains require simulator-specific calibration",
                               "gap/TTC screening is not a safety guarantee",
                               "no swept-path or lateral-acceleration safety proof"]}


def adapt_v5_for_lc3(observation, decision, tracking, active_target_lane_id=None):
    """Join recorded v5 tactical data with measured native-lane tracking errors.

    tracking must be produced by the simulator adapter for the selected target
    lane; this function never guesses lateral/heading errors from lane indices.
    """
    if not isinstance(observation,dict) or observation.get("schema")!="r1_lane_change_observation_v5":
        raise ValueError("expected r1_lane_change_observation_v5")
    if not isinstance(decision,dict) or decision.get("schema")!="r1_lane_change_decision_lc2_v1":
        raise ValueError("expected r1_lane_change_decision_lc2_v1")
    if not isinstance(tracking,dict):
        raise ValueError("measured target-lane tracking is required")
    ego=observation.get("ego") or {}
    current_id=ego.get("lane_id")
    action=decision.get("action","keep")
    if action not in ("keep","change_left","change_right"):
        action="keep"
    side=action.removeprefix("change_") if action!="keep" else None
    candidate=(observation.get(side) or {}) if side else {}
    if observation.get("status")!="measured":
        return {"schema":"r1_lane_change_observation_v5","status":"unavailable",
                "current_lane":{"lane_id":current_id},
                "lc2_reference":{"action":"keep"},
                "left":observation.get("left") or {},
                "right":observation.get("right") or {},
                "target_lane":{"availability":"unavailable","lane_id":None,
                               "route_compatible":False,"gap_acceptable":False,
                               "gap_measurements_complete":False},
                "target_lateral_error_m":None,"target_heading_error_rad":None,
                "reason":"base lane-change observation unavailable"}
    if side and candidate.get("availability")!="candidate":
        action="keep";side=None;candidate={}
    target_id=tracking.get("lane_id") if side else current_id
    active_target_is_current=(side is None and active_target_lane_id is not None
                              and active_target_lane_id==current_id
                              and tracking.get("lane_id")==current_id)
    if side and target_id!=candidate.get("lane_id"):
        return {"schema":"r1_lane_change_observation_v5","status":"unavailable",
                "current_lane":{"lane_id":current_id},
                "lc2_reference":{"action":"keep"},
                "left":observation.get("left") or {},
                "right":observation.get("right") or {},
                "target_lane":{"availability":"unavailable","lane_id":target_id,
                               "route_compatible":False,"gap_acceptable":False,
                               "gap_measurements_complete":False},
                "target_lateral_error_m":None,"target_heading_error_rad":None,
                "reason":"measured tracking lane id does not match selected adjacent candidate"}
    lat=tracking.get("lateral_error_m")
    hdg=tracking.get("heading_error_rad")
    measured=(tracking.get("status")=="measured" and
              type(lat) in (int,float) and math.isfinite(lat) and
              type(hdg) in (int,float) and math.isfinite(hdg))
    # Match LC-2 screening semantics: absent actors and non-closing TTC=None
    # are non-applicable, not missing-data failures. If an actor is reported
    # present, its net gap must be finite and meet the unchanged gap threshold;
    # a finite TTC must meet the unchanged TTC threshold.
    validity=candidate.get("field_validity")
    gap_checks=(("front","front_gap_m","front_ttc_s",15.0,2.5),
                ("rear","rear_gap_m","rear_ttc_s",15.0,4.0))
    # Unknown actor-presence metadata is not equivalent to a measured empty lane.
    if isinstance(validity,dict) and all(type(validity.get(side)) is bool for side in ("front","rear")):
        gap_measurements_complete=True
    else:
        # Legacy fully populated observations remain verifiable. Partial legacy
        # records are ambiguous (absent actor vs missing measurement) and fail closed.
        legacy_fields=("front_gap_m","rear_gap_m","front_ttc_s","rear_ttc_s")
        gap_measurements_complete=all(
            type(candidate.get(key)) in (int,float) and math.isfinite(candidate[key])
            for key in legacy_fields
        )
        validity={"front":True,"rear":True} if gap_measurements_complete else {}
    gap_ok=gap_measurements_complete
    for actor_key,gap_key,ttc_key,min_gap,min_ttc in gap_checks:
        if not gap_measurements_complete:
            break
        actor_present=validity[actor_key]
        if not actor_present:
            continue
        gap_value=candidate.get(gap_key)
        if type(gap_value) not in (int,float) or not math.isfinite(gap_value):
            gap_measurements_complete=False
            gap_ok=False
            continue
        if gap_value<min_gap:
            gap_ok=False
        ttc_value=candidate.get(ttc_key)
        if ttc_value is not None:
            if type(ttc_value) not in (int,float) or not math.isfinite(ttc_value):
                gap_measurements_complete=False
                gap_ok=False
            elif ttc_value<min_ttc:
                gap_ok=False
    gap_measured=gap_measurements_complete
    target={"availability":"candidate" if (side and measured) or (active_target_is_current and measured) else "none",
            "lane_id":target_id,
            "route_compatible":True if active_target_is_current else candidate.get("route_compatible") is True,
            "gap_acceptable":True if active_target_is_current and measured else gap_ok,
            "gap_measurements_complete":True if active_target_is_current and measured else gap_measured}
    if not measured:
        target["availability"]="unavailable"
    return {"schema":"r1_lane_change_observation_v5","status":"measured",
            "current_lane":{"lane_id":current_id},
            "lc2_reference":{"action":action},
            "left":observation.get("left") or {},
            "right":observation.get("right") or {},
            "target_lane":target,
            "target_lateral_error_m":float(lat) if measured else None,
            "target_heading_error_rad":float(hdg) if measured else None,
            "tracking_source":tracking.get("source","native_meta_drive_lane_local_coordinates"),
            "limitations":["LC-3 output remains offline candidate only",
                           "gap thresholds are experiment screening values, not safety limits",
                           "tracking errors must come from the actual native target lane"]}


def select_lc3_tracking_reference(state, target_lane_id, origin_lane_id, current_lane_id,
                                   tracking_records, lc2_decision=None):
    """Select LC-2's fresh target while idle, then hold the active LC-3 target.

    In keep state a newly screened LC-2 change decision must be allowed to
    initialize LC-3. Once a maneuver is active, fresh LC-2 advice is ignored so
    the controller does not oscillate between targets.
    """
    if state=="keep":
        action=(lc2_decision or {}).get("action","keep")
        if action=="return_to_origin":
            desired=(lc2_decision or {}).get("target_lane_id")
            matches=[side for side in ("left","right")
                     if (tracking_records.get(side) or {}).get("lane_id")==desired]
            if desired is not None and len(matches)==1:
                side=matches[0]
                return side, {"schema":"r1_lane_change_decision_lc2_v1",
                              "action":"change_"+side,"selected_lane_id":desired,
                              "execution":"not_executed",
                              "reason_codes":["lc3_return_to_origin_tracking_target"]}
            return None, {"schema":"r1_lane_change_decision_lc2_v1","action":"keep",
                          "execution":"not_executed","reason_codes":["lc3_return_origin_lane_unavailable"]}
        if action in ("change_left","change_right"):
            side=action.removeprefix("change_")
            return side, lc2_decision
        return "current", {"schema":"r1_lane_change_decision_lc2_v1","action":"keep",
                           "execution":"not_executed","reason_codes":["lc3_keep_current_lane"]}
    desired=origin_lane_id if state=="return" else target_lane_id
    if desired is None:
        return None, {"schema":"r1_lane_change_decision_lc2_v1","action":"keep",
                      "execution":"not_executed","reason_codes":["lc3_target_lane_tracking_unavailable"]}
    if desired==current_lane_id and (tracking_records.get("current") or {}).get("lane_id")==desired:
        return "current", {"schema":"r1_lane_change_decision_lc2_v1","action":"keep",
                           "execution":"not_executed","reason_codes":["lc3_active_target_is_current_lane"]}
    matches=[side for side in ("left","right")
             if (tracking_records.get(side) or {}).get("lane_id")==desired]
    if len(matches)!=1:
        return None, {"schema":"r1_lane_change_decision_lc2_v1","action":"keep",
                      "execution":"not_executed","reason_codes":["lc3_target_lane_tracking_unavailable"]}
    side=matches[0]
    return side, {"schema":"r1_lane_change_decision_lc2_v1","action":"change_"+side,
                  "execution":"not_executed","reason_codes":["lc3_active_maneuver_target_tracking"]}
