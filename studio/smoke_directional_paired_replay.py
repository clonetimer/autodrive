"""Paired replay of predeclared directional discovery leads.

Selects at most one strongest eligible seed per direction, deterministically.
Runs same-seed frozen baseline and opt-in LC-3 arms; never forces a lane choice.
The report is exploratory and cannot certify maneuver safety.
"""
from __future__ import annotations
import argparse
import json
from pathlib import Path

from contract import write, require, check_source, check_models, custom_request
from smoke_lc3_pre_step import run_one, experiment_provenance


def select_directional_leads(discovery):
    require(discovery.get("schema")=="r1_stage_b_directional_scenario_discovery_v1",
            "unexpected directional discovery schema")
    runs=discovery.get("runs")
    require(isinstance(runs,list) and runs,"directional discovery contains no runs")
    selected={}
    for side in ("left","right"):
        eligible=[row for row in runs
                  if isinstance(row.get("summary"),dict)
                  and type(row["summary"].get(side+"_eligible_frames")) is int
                  and row["summary"][side+"_eligible_frames"]>0]
        eligible.sort(key=lambda row:(-row["summary"][side+"_eligible_frames"],
                                      row["scene"],row["seed"]))
        if eligible:
            selected[side]=eligible[0]
    return selected



PAIRED_REPLAY_MAX_STEPS = 420
# Predeclared midpoint sensitivity arm between the 0.25 underpowered and
# 0.65 high-authority observations. Same paired leads; not an optimized value.
DIRECTIONAL_STEERING_BLEND = 0.45
# Extend only the outbound maneuver window after the 0.45 arm reached the
# completion corridor at 8 s but missed heading tolerance by 0.011 rad.
DIRECTIONAL_MAX_DURATION_S = 10.0


def extend_replay_request(row, max_steps=PAIRED_REPLAY_MAX_STEPS):
    """Extend only the paired replay horizon; preserve scene, seed and all other parameters."""
    source = row["request"]
    params = dict(source["parameters"])
    require(type(max_steps) is int and max_steps > params["max_steps"] and max_steps <= 1500,
            "paired replay horizon must extend discovery without exceeding the request contract")
    params["max_steps"] = max_steps
    return custom_request(source["lineage"], row["scene"], **params)


def _control_trace_summary(applied, state):
    rows=[item for item in applied if item.get("lc3_state")==state]
    def values(path):
        result=[]
        for item in rows:
            value=item
            for key in path:
                if isinstance(value,dict):
                    value=value.get(key)
                elif isinstance(value,(list,tuple)) and type(key) is int and 0<=key<len(value):
                    value=value[key]
                else:
                    value=None
            if type(value) in (int,float):
                result.append(float(value))
        return result
    yaws=values(("ego","yaw"))
    speeds=values(("ego","speed"))
    steering=values(("applied_action",0))
    lateral=values(("tracking_errors","lateral_error_m"))
    offsets=values(("lane_offset_m",))
    blends=values(("steering_blend",))
    original=values(("original_longitudinal",))
    final=values(("final_longitudinal",))
    pedal_uplifts=[float(item["final_longitudinal"])-float(item["original_longitudinal"])
                   for item in rows if type(item.get("final_longitudinal")) in (int,float)
                   and type(item.get("original_longitudinal")) in (int,float)]
    assist_reasons={}
    for item in rows:
        reason=item.get("longitudinal_assist_reason") or "not_recorded"
        assist_reasons[reason]=assist_reasons.get(reason,0)+1
    return {
        "frames":len(rows),
        "steering_blend":blends[0] if blends and all(abs(x-blends[0])<1e-12 for x in blends) else None,
        "max_abs_yaw_rad":max((abs(x) for x in yaws),default=None),
        "min_speed_mps":min(speeds,default=None),
        "max_abs_applied_steering":max((abs(x) for x in steering),default=None),
        "lateral_error_start_m":lateral[0] if lateral else None,
        "lateral_error_end_m":lateral[-1] if lateral else None,
        "max_abs_lateral_error_m":max((abs(x) for x in lateral),default=None),
        "longitudinal_assist_steps":sum(bool(item.get("longitudinal_assist_applied")) for item in rows),
        "longitudinal_assist_reasons":assist_reasons,
        "original_pedal_range":[min(original),max(original)] if original else None,
        "final_pedal_range":[min(final),max(final)] if final else None,
        "max_longitudinal_pedal_uplift":max([0.0,*pedal_uplifts]),
        "lane_offset_start_m":offsets[0] if offsets else None,
        "lane_offset_end_m":offsets[-1] if offsets else None,
    }


def summarize_directional_evidence(side, events, applied, baseline, enabled):
    state="change_"+side
    change_steps=sum(1 for item in applied if item.get("lc3_state")==state)
    return_steps=sum(1 for item in applied if item.get("lc3_state")=="return")
    completions=[event for event in events
                 if event.get("reason")=="target_lane_stable_completion"
                 and type(event.get("stable_frames")) is int
                 and event["stable_frames"]>=8
                 and event.get("origin_lane_id") is not None
                 and event.get("target_lane_id") is not None
                 and event.get("target_lane_id")!=event.get("origin_lane_id")]
    returns=[event for event in events
             if event.get("reason")=="returned_to_origin_lane"
             and type(event.get("stable_frames")) is int
             and event["stable_frames"]>=8
             and event.get("from")=="return"
             and event.get("origin_lane_id") is not None
             and event.get("target_lane_id")==event.get("origin_lane_id")]
    directional_completions=[]
    directional_returns=[]
    pending_return=None
    pending_side=None
    for event in events:
        if event.get("to") in ("change_left","change_right"):
            pending_side=event["to"].removeprefix("change_")
            pending_return=None
        elif event in completions:
            if pending_side==side:
                directional_completions.append(event)
                pending_return=(side,event.get("origin_lane_id"))
            pending_side=None
        elif event in returns and pending_return is not None:
            pending_side_for_return,origin_id=pending_return
            if (pending_side_for_return==side
                    and event.get("origin_lane_id")==origin_id):
                directional_returns.append(event)
                pending_return=None
    regression=(enabled["collisions"]>baseline["collisions"]
                or enabled["out_of_road"]>baseline["out_of_road"])
    return {
        "evaluated_arm":"lc3_plus_hazard_response",
        "applied_hazard_response_steps":enabled.get("applied_hazard_response_steps"),
        "applied_direction_steps":change_steps,
        "applied_return_steps":return_steps,
        "verified_stable_completions":len(directional_completions),
        "verified_stable_returns":len(directional_returns),
        "directional_round_trip_candidate":bool(change_steps>0 and return_steps>0
            and directional_completions and directional_returns),
        "collisions_baseline":baseline["collisions"],
        "collisions_lc3":enabled["collisions"],
        "out_of_road_baseline":baseline["out_of_road"],
        "out_of_road_lc3":enabled["out_of_road"],
        "safety_regression_vs_baseline":regression,
        "direction_control_trace":_control_trace_summary(applied,state),
        "return_control_trace":_control_trace_summary(applied,"return"),
        "transitions":events,
    }


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--engine",type=Path,required=True)
    parser.add_argument("--models",type=Path,required=True)
    parser.add_argument("--workspace",type=Path,required=True)
    parser.add_argument("--discovery",type=Path,required=True)
    parser.add_argument("--output",type=Path,required=True)
    args=parser.parse_args()
    check_source(args.engine)
    model_hashes=check_models(args.models)
    discovery=json.loads(args.discovery.read_text(encoding="utf-8"))
    selected=select_directional_leads(discovery)
    require(bool(selected),"no eligible directional scenario lead found; retain discovery negatives")
    paired={}
    executed={}
    for side,row in selected.items():
        request=extend_replay_request(row)
        scene=row["scene"]
        seed=row["seed"]
        label=f"direction-paired-{side}-{scene}-{seed}"
        baseline=run_one(label+"-baseline",False,args,request)
        enabled=run_one(label+"-lc3-hazard",True,args,request,hazard_response=True,
                         steering_blend=DIRECTIONAL_STEERING_BLEND,
                         lc3_max_duration_s=DIRECTIONAL_MAX_DURATION_S,
                         lc3_longitudinal_assist=True)
        require(baseline["initial_ego"]==enabled["initial_ego"]
                and baseline["first_model_action"]==enabled["first_model_action"],
                "paired initial state mismatch: "+side)
        require(baseline["lc3_enabled"] is False and enabled["lc3_enabled"] is True,
                "paired execution mode mismatch: "+side)
        require(type(enabled.get("applied_hazard_response_steps")) is int,
                "hazard-response telemetry missing from integrated candidate: "+side)
        require(baseline["applied_lc3_steps"]==0,
                "frozen baseline unexpectedly applied LC-3: "+side)
        events=enabled.get("lc3_transitions") or []
        applied=enabled.get("applied_action_trace") or []
        evidence=summarize_directional_evidence(side,events,applied,baseline,enabled)
        executed[side]={
            "scene":scene,"seed":seed,"provenance":experiment_provenance(request),
            "arm_scene_sha256":{"baseline":baseline["scene_sha256"],"hazard_response":enabled["scene_sha256"]},
            "evaluated_arm":"lc3_plus_hazard_response",
            "applied_hazard_response_steps":enabled["applied_hazard_response_steps"],
            "discovery_eligible_frames":row["summary"][side+"_eligible_frames"],
            **evidence,
        }
        paired[side]={"baseline":baseline,"hazard_response":enabled}
    report={
        "schema":"r1_stage_b_directional_paired_replay_v1",
        "classification":"selected-seed exploratory paired replay of LC3 plus hazard response; not maneuver or release acceptance",
        "selection_rule":"maximum predeclared LC-2 eligible-frame count per direction; tie-break by scene then seed",
        "paired_replay_max_steps":PAIRED_REPLAY_MAX_STEPS,
        "directional_steering_blend":DIRECTIONAL_STEERING_BLEND,
        "directional_max_duration_s":DIRECTIONAL_MAX_DURATION_S,
        "directional_longitudinal_assist":True,
        "horizon_policy":"paired replay extends the discovered seed to allow a complete maneuver/return window; baseline and candidate use identical request; no acceptance threshold is relaxed",
        "model_hashes":model_hashes,
        "selected_leads":{side:{"scene":row["scene"],"seed":row["seed"],
                                "eligible_frames":row["summary"][side+"_eligible_frames"]}
                         for side,row in selected.items()},
        "directional_results":executed,
        "limitations":[
            "at most one seed selected per direction; no repeatability claim",
            "discovery uses its fixed 300-step horizon; paired replay extends to 420 steps solely to avoid truncating post-completion return evidence",
            "LC-2 eligibility at discovery time is not proof of safety",
            "LC-3 plus hazard response does not force the requested direction; zero applied steps is a valid negative result",
            "directional replay uses a predeclared 0.45 blend, 10 s outbound window and bounded longitudinal progress assist gated by target gap, occupied-lane front, verified successors and clear cut-in shadow; completion/gap thresholds remain unchanged",
            "transition labels must be cross-checked against applied-action traces and lane identities",
            "collision/off-road non-regression is necessary but not sufficient for safety"
        ],
        "training":False,"reserved_access":False,
    }
    write(args.output,report)
    print(json.dumps(report,ensure_ascii=False,indent=2,allow_nan=False))
    if any(row["safety_regression_vs_baseline"] for row in executed.values()):
        raise SystemExit("directional paired replay detected collision/off-road regression")


if __name__=="__main__":
    main()
