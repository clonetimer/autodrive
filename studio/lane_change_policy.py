"""Transparent LC-2 tactical reference decision; never emits vehicle controls.

This is an experimental gap-acceptance screen for simulation research. Its
thresholds are scenario-screening values, not safety limits or a deployment
safety case. AutoDrive R1 v4.2 remains frozen and is not modified here.
"""
from __future__ import annotations
import math

DEFAULT_SCREENING = {
    "min_speed_gain_mps": 2.0,
    "min_front_gap_m": 15.0,
    "min_rear_gap_m": 15.0,
    "min_front_ttc_s": 2.5,
    "min_rear_ttc_s": 4.0,
}


def decide_lane_change(observation: dict, screening: dict | None = None) -> dict:
    """Return keep/change_left/change_right plus evidence and rejection reasons."""
    if not isinstance(observation, dict) or observation.get("schema") != "r1_lane_change_observation_v5":
        raise ValueError("expected r1_lane_change_observation_v5")
    if observation.get("status") != "measured":
        return {"schema": "r1_lane_change_decision_lc2_v1", "action": "keep",
                "reason_codes": ["observation_unavailable"], "candidates": {},
                "execution": "not_executed"}
    limits = dict(DEFAULT_SCREENING)
    if screening:
        for key, value in screening.items():
            if key not in limits or type(value) not in (int, float) or not math.isfinite(value) or value < 0:
                raise ValueError("invalid lane-change screening threshold: " + str(key))
            limits[key] = float(value)
    current = observation.get("current_lane") or {}
    current_front_gap=current.get("front_gap_m")
    if current_front_gap is None:
        return {"schema": "r1_lane_change_decision_lc2_v1", "action": "keep",
                "reason_codes": ["no_observed_slow_lead_vehicle"],
                "candidates": {}, "screening": limits, "execution": "not_executed"}
    current_front_speed=current.get("front_speed_mps")
    current_front_ttc=current.get("front_ttc_s")
    if (type(current_front_gap) not in (int,float) or not math.isfinite(current_front_gap)
            or current_front_gap<0
            or type(current_front_speed) not in (int,float) or not math.isfinite(current_front_speed)
            or current_front_speed<0
            or (current_front_ttc is not None and
                (type(current_front_ttc) not in (int,float) or
                 not math.isfinite(current_front_ttc) or current_front_ttc<0))):
        return {"schema":"r1_lane_change_decision_lc2_v1","action":"keep",
                "reason_codes":["current_lane_front_measurement_invalid"],
                "candidates":{},"screening":limits,"execution":"not_executed"}
    candidates = {}
    eligible = []
    for side, action in (("left", "change_left"), ("right", "change_right")):
        item = observation.get(side) or {}
        reasons = []
        if item.get("availability") != "candidate":
            reasons.append("no_adjacent_reference_lane")
        if item.get("route_compatible") is not True:
            reasons.append("route_continuity_not_confirmed")
        # A missing actor measurement is not an empty lane. Require explicit
        # per-side presence metadata before gap acceptance can proceed.
        validity=item.get("field_validity")
        if not isinstance(validity,dict) or any(type(validity.get(key)) is not bool
                                                for key in ("front","rear")):
            reasons.append("actor_presence_unknown")
        else:
            for actor_side,gap_key,ttc_key in (
                ("front","front_gap_m","front_ttc_s"),
                ("rear","rear_gap_m","rear_ttc_s"),
            ):
                gap=item.get(gap_key)
                ttc=item.get(ttc_key)
                if validity[actor_side]:
                    if type(gap) not in (int,float) or not math.isfinite(gap) or gap<0:
                        reasons.append(actor_side+"_gap_measurement_unavailable")
                    if ttc is not None and (type(ttc) not in (int,float) or not math.isfinite(ttc) or ttc<0):
                        reasons.append(actor_side+"_ttc_measurement_invalid")
                elif gap is not None or ttc is not None:
                    reasons.append(actor_side+"_presence_measurement_inconsistent")
        gain = item.get("front_speed_gain_vs_current_mps")
        if gain is None:
            reasons.append("speed_gain_unavailable")
        elif type(gain) not in (int,float) or not math.isfinite(gain):
            reasons.append("speed_gain_invalid")
        elif gain < limits["min_speed_gain_mps"]:
            reasons.append("insufficient_speed_gain")
        front_gap = item.get("front_gap_m")
        if front_gap is not None and front_gap < limits["min_front_gap_m"]:
            reasons.append("front_gap_below_screening_threshold")
        front_ttc = item.get("front_ttc_s")
        if front_ttc is not None and front_ttc < limits["min_front_ttc_s"]:
            reasons.append("front_ttc_below_screening_threshold")
        rear_gap = item.get("rear_gap_m")
        if rear_gap is not None and rear_gap < limits["min_rear_gap_m"]:
            reasons.append("rear_gap_below_screening_threshold")
        rear_ttc = item.get("rear_ttc_s")
        if rear_ttc is not None and rear_ttc < limits["min_rear_ttc_s"]:
            reasons.append("rear_ttc_below_screening_threshold")
        candidates[side] = {"eligible": not reasons, "action": action,
                            "estimated_speed_gain_mps": gain,
                            "speed_gain_basis": item.get("front_speed_gain_basis"),
                            "reason_codes": reasons,
                            "lane_id": item.get("lane_id")}
        if not reasons:
            eligible.append((float(gain), side, action))
    if not eligible:
        reasons = sorted({reason for item in candidates.values() for reason in item["reason_codes"]})
        if not reasons:
            reasons = ["no_eligible_adjacent_lane"]
        action = "keep"
    else:
        eligible.sort(key=lambda row: (-row[0], row[1]))
        best_gain, best_side, action = eligible[0]
        reasons = ["highest_screened_speed_gain", best_side + "_candidate_passed_screening"]
        if len(eligible) > 1 and abs(eligible[0][0] - eligible[1][0]) < 1e-9:
            action = "keep"
            reasons = ["candidate_gains_tied_keep_current_lane"]
    selected_lane_id=None
    if action in ("change_left","change_right"):
        selected_lane_id=candidates[action.removeprefix("change_")]["lane_id"]
    return {"schema": "r1_lane_change_decision_lc2_v1", "action": action,
            "selected_lane_id":selected_lane_id,
            "reason_codes": reasons, "candidates": candidates,
            "screening": limits, "execution": "not_executed",
            "limitations": ["screening thresholds are not safety limits",
                            "exact-lane traffic assignment may omit connected predecessor/successor lane actors",
                            "no swept-path, lateral acceleration, or maneuver-completion risk model",
                            "decision is advisory only and does not send steering or throttle commands"]}

def decide_return_to_origin(observation: dict, origin_lane_id, screening: dict | None = None) -> dict:
    """Advisory return screen for a previously completed pass maneuver.

    The original lane must be present as an adjacent native reference lane.
    Unknown actor presence, incomplete gaps, route uncertainty or close traffic
    keeps the vehicle in its current lane. Thresholds remain exploratory screens.
    """
    limits={"min_front_gap_m":15.0,"min_rear_gap_m":15.0,
            "min_front_ttc_s":2.5,"min_rear_ttc_s":4.0}
    if screening:
        for key,value in screening.items():
            if key not in limits or type(value) not in (int,float) or not math.isfinite(value) or value<0:
                raise ValueError("invalid return screening threshold: "+str(key))
            limits[key]=float(value)
    if (not isinstance(observation,dict)
            or observation.get("schema")!="r1_lane_change_observation_v5"
            or observation.get("status")!="measured"
            or origin_lane_id is None):
        return {"action":"keep","reason_codes":["return_observation_unavailable"],
                "target_lane_id":origin_lane_id,"side":None}
    for side in ("left","right"):
        item=observation.get(side) or {}
        if item.get("availability")!="candidate" or item.get("lane_id")!=origin_lane_id:
            continue
        reasons=[]
        if item.get("route_compatible") is not True:
            reasons.append("return_route_continuity_not_confirmed")
        validity=item.get("field_validity")
        if not isinstance(validity,dict) or any(type(validity.get(k)) is not bool for k in ("front","rear")):
            reasons.append("return_actor_presence_unknown")
        else:
            for actor_side in ("front","rear"):
                gap=item.get(actor_side+"_gap_m")
                ttc=item.get(actor_side+"_ttc_s")
                if validity[actor_side]:
                    if type(gap) not in (int,float) or not math.isfinite(gap) or gap<limits["min_"+actor_side+"_gap_m"]:
                        reasons.append(actor_side+"_gap_below_return_screen")
                    if ttc is not None and (type(ttc) not in (int,float) or
                                            not math.isfinite(ttc) or
                                            ttc<limits["min_"+actor_side+"_ttc_s"]):
                        reasons.append(actor_side+"_ttc_below_return_screen")
                elif gap is not None or ttc is not None:
                    reasons.append(actor_side+"_presence_measurement_inconsistent")
        if not reasons:
            return {"action":"return_to_origin","side":side,
                    "target_lane_id":origin_lane_id,"reason_codes":["origin_lane_gap_screen_passed"],
                    "screening":limits,"execution":"not_executed"}
        return {"action":"keep","side":side,"target_lane_id":origin_lane_id,
                "reason_codes":reasons,"screening":limits,"execution":"not_executed"}
    return {"action":"keep","side":None,"target_lane_id":origin_lane_id,
            "reason_codes":["origin_lane_not_adjacent"],"screening":limits,
            "execution":"not_executed"}

